"""Agente Sport Climbing risultati - versione 0.2 (SOLO PROVA, non scrive su Notion)

Cosa fa
-------
Legge dal servizio risultati ufficiale di World Climbing (ifsc.results.info, lo stesso
a cui rimanda il calendario di worldclimbing.com) le gare SENIOR dal 1/1/2025 di:
  - World Climbing Series (fino al 2025 si chiamava "IFSC Climbing World Cup")
  - Campionati del Mondo (stessa "lega" della Coppa del Mondo)
  - Europe Series (fino al 2025 "IFSC Climbing European Cup") ed Europei senior
nelle tre discipline Boulder, Lead e Speed, uomini e donne.

Una riga per ATLETA e per TURNO (decisione di Gualtiero del 1/12/2026):
  - Boulder e Lead: Qualifica, Semifinale, Finale
  - Speed: Qualifica ed Eliminatorie (il percorso nelle sfide a due finisce nel
    campo "dettaglio", es. "1/8 4.78 V · 1/4 4.81 V · 1/2 5.17 P · Finale 3° posto 5.04 P")
Ogni riga ha la posizione nel turno, il punteggio e il piazzamento finale nella gara.

In questa versione NON scrive su Notion: crea
  - rapporto_sportclimbing.txt  (conteggi, anomalie, esempi)
  - prova_sportclimbing.csv     (tutte le righe, separate da punto e virgola, per Excel)

Come si accede ai dati
----------------------
Il sito chiede i dati a un'API JSON (/api/v1/...). L'API risponde 401 se la si chiama
"a freddo": il browser prima apre la pagina principale, riceve un cookie di sessione e un
codice "csrf-token" scritto nella pagina, e poi li rimanda con ogni richiesta.
Lo script fa la stessa cosa del browser di un qualsiasi visitatore anonimo
(nessun login, nessuna password).
[DA VERIFICARE] alla prima prova su GitHub che il meccanismo sia proprio questo.
"""
import csv
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime

import requests

VERSIONE = "0.2"

# ------------------------------------------------------------------ impostazioni
BASE = "https://ifsc.results.info"
DATA_INIZIO = os.getenv("DATA_INIZIO", "").strip() or "2025-01-01"
# Facoltativo: parte del nome di una gara. Se nel campo è stato scritto anche il nome
# del campo ("solo_gara = Keqiao") lo tolgo, come nell'agente taekwondo.
SOLO_GARA = re.sub(r"^\s*solo_gara\s*[:=]\s*", "", os.getenv("SOLO_GARA", ""),
                   flags=re.I).strip().strip("'\"")
PAUSA = 1.0                                             # secondi tra una richiesta e l'altra
FILE_RAPPORTO = "rapporto_sportclimbing.txt"
FILE_CSV = "prova_sportclimbing.csv"

# Nomi delle "leghe" del sito che ci interessano (uguali nel 2025 e nel 2026).
LEGHE = {
    "World Cups and World Championships": "Mondo",
    "IFSC Europe Adults": "Europa",
}
DISCIPLINE = {"boulder": "Boulder", "lead": "Lead", "speed": "Speed"}
GENERI = {"men": "Men", "women": "Women"}

# Codici stagione già visti sul sito (servono solo se la ricerca automatica non li trova).
STAGIONI_NOTE = {2025: 37, 2026: 38}

# Nomi dei turni in italiano
TURNI = {
    "qualification": "Qualifica",
    "semi-final": "Semifinale",
    "final": "Finale",
}
# Nomi delle fasi delle eliminatorie Speed (usati nel campo "dettaglio")
FASI_SPEED = {
    "1/16": "1/16",
    "1/8": "1/8",
    "1/4": "1/4",
    "1/2": "1/2",
    "small final": "Finale 3° posto",
    "final": "Finale",
}

INTESTAZIONI_WEB = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "en",
}

richieste_fatte = 0


# ------------------------------------------------------------------ utilità
def pulisci(testo):
    """Toglie spazi doppi e spazi all'inizio e alla fine."""
    return re.sub(r"\s+", " ", str(testo or "")).strip()


def nome_atleta(a):
    """Restituisce sempre 'COGNOME Nome' (il sito a volte scrive 'Nome COGNOME')."""
    cognome, nome = pulisci(a.get("lastname")), pulisci(a.get("firstname"))
    if cognome or nome:
        return pulisci(f"{cognome.upper()} {nome}")
    return pulisci(a.get("name"))


def solo_data(testo):
    """Da '2025-04-18 11:53:36 UTC' ricava '2025-04-18' (o '' se non è una data)."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})", str(testo or ""))
    return m.group(1) if m else ""


# ------------------------------------------------------------------ sito
class Sito:
    """Apre una 'sessione' come farebbe il browser e poi legge l'API JSON."""

    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update(INTESTAZIONI_WEB)
        self.apri_sessione()

    def apri_sessione(self):
        global richieste_fatte
        r = self.s.get(BASE + "/", timeout=40)
        richieste_fatte += 1
        r.raise_for_status()
        # Il codice csrf è scritto nella pagina: <meta name="csrf-token" content="...">
        m = re.search(r'<meta[^>]+name="csrf-token"[^>]+content="([^"]+)"', r.text) or \
            re.search(r'<meta[^>]+content="([^"]+)"[^>]+name="csrf-token"', r.text)
        self.s.headers.update({
            "Accept": "application/json",
            "Referer": BASE + "/",
            "X-Requested-With": "XMLHttpRequest",
        })
        if m:
            self.s.headers["X-Csrf-Token"] = m.group(1)
            print("Sessione aperta (codice csrf trovato nella pagina).")
        else:
            print("ATTENZIONE: nella pagina principale non trovo il codice csrf.")
        time.sleep(PAUSA)

    def json(self, percorso):
        """GET di un indirizzo dell'API; se la sessione scade la riapre una volta."""
        global richieste_fatte
        for tentativo in range(3):
            try:
                r = self.s.get(BASE + percorso, timeout=40)
                richieste_fatte += 1
                if r.status_code == 401 and tentativo == 0:
                    print(f"  401 su {percorso}: riapro la sessione e riprovo.")
                    self.apri_sessione()
                    continue
                if r.status_code == 404:
                    return None
                r.raise_for_status()
                return r.json()
            except (requests.RequestException, ValueError):
                if tentativo == 2:
                    raise
                time.sleep(3 + tentativo * 3)
            finally:
                time.sleep(PAUSA)
        return None


# ------------------------------------------------------------------ gare
def codice_stagione(sito, anno):
    """Cerca il codice interno della stagione (2025 -> 37); se non lo trova usa la tabella."""
    try:
        radice = sito.json("/api/v1/") or {}
    except requests.RequestException:
        radice = {}
    trovati = []

    def cerca(x):
        if isinstance(x, dict):
            if str(x.get("name") or x.get("season") or "") == str(anno):
                url = str(x.get("url") or "")
                m = re.search(r"/seasons/(\d+)", url)
                if m:
                    trovati.append(int(m.group(1)))
                elif isinstance(x.get("id"), int):
                    trovati.append(x["id"])
            for v in x.values():
                cerca(v)
        elif isinstance(x, list):
            for v in x:
                cerca(v)

    cerca(radice)
    return trovati[0] if trovati else STAGIONI_NOTE.get(anno)


def livello(nome_gara, area):
    """Livello leggibile della gara, dal nome e dalla lega."""
    campionato = "championship" in nome_gara.lower()
    if area == "Mondo":
        return "Campionati del Mondo" if campionato else "World Climbing Series"
    return "Campionati Europei" if campionato else "Europe Series"


def gare_della_stagione(sito, anno, oggi, rapporto):
    sid = codice_stagione(sito, anno)
    if not sid:
        rapporto.append(f"Stagione {anno}: codice non trovato, saltata.")
        return []
    dati = sito.json(f"/api/v1/seasons/{sid}") or {}
    # lega -> area (Mondo / Europa)
    leghe = {}
    for lg in dati.get("leagues", []):
        m = re.search(r"/season_leagues/(\d+)", lg.get("url", ""))
        if m and lg.get("name") in LEGHE:
            leghe[int(m.group(1))] = LEGHE[lg["name"]]
    rapporto.append(f"Stagione {anno} (codice {sid}): leghe scelte {leghe}; "
                    f"gare totali nell'elenco {len(dati.get('events', []))}")
    gare = []
    for ev in dati.get("events", []):
        nome = pulisci(ev.get("event"))
        inizio = ev.get("local_start_date") or solo_data(ev.get("starts_at"))
        if ev.get("league_season_id") not in leghe:
            # per decidere sulle gare "di confine" (Nations Grand Finale, Challenger...)
            if any(p in nome.lower() for p in ("grand finale", "challenger", "master")):
                rapporto.append(f"  fuori dalle leghe scelte: {nome} (lega {ev.get('league_season_id')})")
            continue
        if "cancelled" in nome.lower():
            rapporto.append(f"  annullata, saltata: {nome}")
            continue
        if not inizio or inizio < DATA_INIZIO or inizio > oggi:
            continue
        if SOLO_GARA and SOLO_GARA.lower() not in nome.lower():
            continue
        area = leghe[ev["league_season_id"]]
        gare.append({
            "id": ev["event_id"], "nome": nome, "area": area,
            "livello": livello(nome, area),
            "inizio": inizio,
            "fine": ev.get("local_end_date") or inizio,
            "luogo": pulisci(ev.get("location")),
            "paese": ev.get("country") or "",
        })
    return gare


# ------------------------------------------------------------------ dettaglio del turno
def dettaglio_turno(disciplina, t, anomalie):
    """Riassunto leggibile del turno, diverso per disciplina.

    Boulder: quanti top e quante zone (es. "4T 5Z").
    Speed qualifica: i due tempi (es. "A 4.87 · B 5.23").
    Speed eliminatorie: le sfide fatte, V = vinta, P = persa
        (es. "1/8 4.78 V · 1/4 4.81 V · 1/2 5.17 P · Finale 3° posto 5.04 P").
    Lead: vuoto per ora [DA VERIFICARE la struttura delle vie].
    """
    fasi = t.get("speed_elimination_stages")
    if fasi:
        pezzi = []
        for f in fasi:
            nome = FASI_SPEED.get((f.get("name") or "").lower(), pulisci(f.get("name")))
            esito = "V" if f.get("winner") == 1 else "P"
            punteggio = pulisci(f.get("score"))
            if punteggio.upper() == "WILDCARD":
                anomalie["Speed: WILDCARD (turno passato senza sfida)"] += 1
            elif punteggio and not re.match(r"^\d+([.,]\d+)?$", punteggio):
                anomalie[f"Speed: esito speciale {punteggio}"] += 1
            pezzi.append(f"{nome} {punteggio} {esito}")
        return " · ".join(pezzi)
    salite = t.get("ascents") or []
    if disciplina == "Boulder" and salite:
        top = sum(1 for s in salite if s.get("top"))
        zone = sum(1 for s in salite if s.get("zone"))
        return f"{top}T {zone}Z"
    if disciplina == "Speed" and salite:
        return " · ".join(f"{s.get('route_name')} {pulisci(s.get('time_score') or s.get('formatted_ascent_score'))}"
                          for s in salite)
    return ""


# ------------------------------------------------------------------ righe
def righe_turni(gara, dcat, classifica, info_turni, anomalie):
    """Una riga per atleta e per turno, dalla classifica completa della categoria."""
    disciplina = DISCIPLINE[dcat["discipline_kind"]]
    genere = GENERI.get((dcat.get("category_name") or "").lower(), dcat.get("category_name"))
    righe = []
    for a in classifica.get("ranking") or []:
        for t in a.get("rounds") or []:
            cr_id = t.get("category_round_id")
            info = info_turni.get(cr_id, {})
            if info.get("eliminatorie"):
                turno = "Eliminatorie"          # Speed: tabellone a sfide dirette
            else:
                turno = TURNI.get((t.get("round_name") or "").lower(), pulisci(t.get("round_name")))
            righe.append({
                "id": f"{gara['id']}|{dcat['dcat_id']}|{cr_id}|{a.get('athlete_id')}",
                "atleta": nome_atleta(a), "noc": a.get("country") or "",
                "id_wc": a.get("athlete_id") or "",
                "disciplina": disciplina, "genere": genere,
                "turno": turno,
                "pos_turno": t.get("rank") if t.get("rank") is not None else "",
                "punteggio": pulisci(t.get("score")),
                "dettaglio": dettaglio_turno(disciplina, t, anomalie),
                "piazzamento": a.get("rank") if a.get("rank") is not None else "",
                "gruppo": pulisci(t.get("starting_group")),
                "torneo": gara["nome"], "livello": gara["livello"],
                "data": info.get("data") or gara["fine"],
                "fonte": f"{BASE}/event/{gara['id']}/cr/{cr_id}",
            })
    return righe


def leggi_gara(sito, gara, anomalie):
    ev = sito.json(f"/api/v1/events/{gara['id']}") or {}
    righe, saltate = [], []
    for dcat in ev.get("d_cats") or ev.get("dcats") or []:
        tipo = (dcat.get("discipline_kind") or "").lower()
        genere = (dcat.get("category_name") or "").lower()
        if tipo not in DISCIPLINE or genere not in GENERI:
            saltate.append(pulisci(dcat.get("dcat_name")))
            continue
        # informazioni su ogni turno: data e se è un tabellone a eliminazione (Speed)
        info_turni = {}
        for cr in dcat.get("category_rounds") or []:
            d = solo_data(cr.get("status_as_of"))
            if not (d and gara["inizio"] <= d <= gara["fine"]):
                anomalie["data del turno fuori dai giorni della gara (uso l'ultimo giorno)"] += 1
                d = ""
            info_turni[cr["category_round_id"]] = {
                "data": d,
                "eliminatorie": "elimination" in (cr.get("format_identifier") or "").lower(),
            }
        if not dcat.get("full_results_url"):
            anomalie["categoria senza classifica"] += 1
            continue
        classifica = sito.json(dcat["full_results_url"]) or {}
        nuove = righe_turni(gara, dcat, classifica, info_turni, anomalie)
        if not nuove:
            anomalie["categoria senza classifica"] += 1
        righe += nuove
        # ex aequo: due atleti con lo stesso piazzamento finale sul podio
        pos = Counter(a.get("rank") for a in classifica.get("ranking") or [] if a.get("rank"))
        for p, n in pos.items():
            if n > 1 and p <= 3:
                anomalie[f"ex aequo sul podio ({DISCIPLINE[tipo]})"] += 1
    return righe, saltate


# ------------------------------------------------------------------ main
COLONNE_CSV = ["id", "torneo", "livello", "disciplina", "genere", "turno", "data",
               "atleta", "noc", "id_wc", "pos_turno", "punteggio", "dettaglio",
               "piazzamento", "gruppo", "fonte"]


def main():
    oggi = date.today().isoformat()
    rapporto = [f"Agente Sport Climbing {VERSIONE} - prova del {datetime.now():%d/%m/%Y %H:%M}",
                f"Dal {DATA_INIZIO} a oggi ({oggi}); filtro SOLO_GARA: {SOLO_GARA!r}", ""]
    anomalie = Counter()
    try:
        sito = Sito()
    except requests.RequestException as e:
        print(f"ERRORE: il sito non risponde ({e})")
        sys.exit(1)

    anno_inizio, anno_fine = int(DATA_INIZIO[:4]), date.today().year
    gare = []
    for anno in range(anno_inizio, anno_fine + 1):
        try:
            gare += gare_della_stagione(sito, anno, oggi, rapporto)
        except requests.RequestException as e:
            rapporto.append(f"Stagione {anno}: errore {e}")
    rapporto.append(f"\nGare scelte: {len(gare)}")

    tutte, per_gara, errori = [], [], 0
    for g in gare:
        try:
            righe, saltate = leggi_gara(sito, g, anomalie)
        except requests.RequestException as e:
            errori += 1
            rapporto.append(f"  ERRORE su {g['nome']}: {e}")
            continue
        tutte += righe
        if not righe:
            anomalie["gara senza risultati leggibili"] += 1
        c = Counter((r["disciplina"], r["genere"]) for r in righe)
        dett = ", ".join(f"{d} {gen} {n}" for (d, gen), n in sorted(c.items()))
        per_gara.append(f"  {g['inizio']} | {g['livello']:<22} | {g['nome']}: {len(righe)} righe ({dett})"
                        + (f" · categorie saltate: {', '.join(saltate)}" if saltate else ""))
        print(per_gara[-1])

    # controllo doppioni sull'ID univoco
    doppi = [k for k, n in Counter(r["id"] for r in tutte).items() if n > 1]

    rapporto += per_gara
    rapporto.append(f"\nRighe totali: {len(tutte)}")
    for chiave, titolo in (("livello", "Per livello"), ("disciplina", "Per disciplina"),
                           ("genere", "Per genere"), ("turno", "Per turno")):
        rapporto.append(f"{titolo}: " + " · ".join(
            f"{k} {n}" for k, n in Counter(r[chiave] for r in tutte).most_common()))
    rapporto.append(f"Atleti diversi: {len({r['id_wc'] for r in tutte})}")
    rapporto.append(f"ID univoci ripetuti: {len(doppi)}" + (f" (es. {doppi[:3]})" if doppi else ""))
    rapporto.append("Anomalie: " + ("; ".join(f"{k}: {n}" for k, n in anomalie.most_common())
                                    if anomalie else "nessuna"))
    # podi italiani: il piazzamento finale si ripete su ogni turno, lo conto una volta per gara
    visti, podi = set(), []
    for r in tutte:
        chiave = (r["id_wc"], r["torneo"], r["disciplina"])
        if r["noc"] == "ITA" and str(r["piazzamento"]) in ("1", "2", "3") and chiave not in visti:
            visti.add(chiave)
            podi.append(f"{r['atleta']} {r['piazzamento']}° {r['disciplina']} {r['torneo']}")
    rapporto.append("Podi italiani: " + ("; ".join(podi) or "nessuno"))
    rapporto.append(f"Richieste al sito: {richieste_fatte} · errori: {errori}")

    with open(FILE_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)
    with open(FILE_RAPPORTO, "w", encoding="utf-8") as f:
        f.write("\n".join(rapporto) + "\n")
    print("\n" + "\n".join(rapporto[-12:]))
    if errori or not gare:
        sys.exit(1)


if __name__ == "__main__":
    main()
