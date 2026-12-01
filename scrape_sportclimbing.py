#!/usr/bin/env python3
"""Agente Sport Climbing – risultati World Climbing -> Notion (scheda 64)

Versione 0.3 (1/12/2026, sessione 2)
------------------------------------
Legge dal servizio risultati ufficiale di World Climbing (ifsc.results.info, lo stesso
a cui rimanda il calendario di worldclimbing.com) le gare SENIOR dal 1/1/2025 di:
  - World Climbing Series (fino al 2025 si chiamava "IFSC Climbing World Cup")
  - Campionati del Mondo (stessa "lega" della Coppa del Mondo)
  - Europe Series (fino al 2025 "IFSC Climbing European Cup") ed Europei senior
nelle tre discipline Boulder, Lead e Speed, uomini e donne, e le scrive nel database
Notion "🧗 Agente Sport Climbing", UNA RIGA PER ATLETA E PER TURNO (decisione D1):
  - Boulder e Lead: Qualifica, Semifinale, Finale
  - Speed: Qualifica ed Eliminatorie (il percorso nelle sfide a due va nel campo Dettaglio,
    es. "1/8 4.78 V #71029 · 1/4 4.81 V #71037 · 1/2 5.17 P #71041 · Finale 3° posto 5.04 P #71043";
    il numero dopo # è il codice della sfida, che serve a ritrovare l'avversario per l'ELO).

Novità della 0.3 (dopo la prova completa del 1/12/2026: 49 gare, 10.804 righe, 0 errori)
  - scrittura su Notion (solo righe nuove: nessuna modifica, nessuna cancellazione);
  - lettura degli "ID univoco" già presenti divisa per Disciplina e Gender (limite delle
    10.000 righe per ricerca, regola 11 del README);
  - tempi Speed con il segno di record ("4.67 (WR, PaR)"): in Score va solo il tempo, il
    record resta nel Dettaglio e nel rapporto non è più contato come anomalia;
  - codice della sfida (#) nel Dettaglio delle Eliminatorie Speed;
  - se nessuna gara viene scelta, il rapporto elenca le gare trovate nelle due leghe
    (diagnosi del filtro SOLO_GARA); il rapporto completo viene stampato anche nel log.

Come si accede ai dati
----------------------
Il sito chiede i dati a un'API JSON (/api/v1/...). L'API risponde 401 se la si chiama
"a freddo": il browser prima apre la pagina principale, riceve un cookie di sessione e un
codice "csrf-token" scritto nella pagina, e poi li rimanda con ogni richiesta.
Lo script fa la stessa cosa del browser di un qualsiasi visitatore anonimo
(nessun login, nessuna password). Verificato su GitHub il 1/12/2026.

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
DRY_RUN=true (predefinito) = solo prova: legge Notion se può, NON scrive, e salva
prova_sportclimbing.csv e rapporto_sportclimbing.txt.
Altre variabili facoltative: DATA_INIZIO (AAAA-MM-GG), SOLO_GARA (parte del nome di una gara),
TEMPO_MAX_MINUTI.
"""
import csv
import os
import re
import sys
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import requests

VERSIONE = "0.3"
CARTELLA = Path(__file__).resolve().parent
AVVIO = time.monotonic()

# ====================================================================== IMPOSTAZIONI
BASE = "https://ifsc.results.info"
DATA_INIZIO = os.getenv("DATA_INIZIO", "").strip() or "2025-01-01"
# Facoltativo: parte del nome di una gara. Se nel campo è stato scritto anche il nome
# del campo ("solo_gara = Keqiao") o ci sono le virgolette, lo script li toglie da solo.
SOLO_GARA = re.sub(r"^\s*solo_gara\s*[:=]\s*", "", os.getenv("SOLO_GARA", ""),
                   flags=re.I).strip().strip("'\"").strip()
PAUSA = 1.0                      # secondi tra una richiesta e l'altra al sito
PAUSA_NOTION = 0.35              # secondi tra una scrittura e l'altra su Notion
# Il primo caricamento (circa 11.000 righe) dura circa 1-2 ore: lo script si ferma da solo
# prima del limite di GitHub e il lancio successivo riprende da dove era arrivato.
TEMPO_MAX_MINUTI = float(os.getenv("TEMPO_MAX_MINUTI", "").strip() or 330)

NOTION_TOKEN = os.getenv("NOTION_TOKEN", "").strip()
_grezzo = os.getenv("NOTION_DATABASE_ID", "").strip().replace("-", "")
_trovato = re.search(r"[0-9a-fA-F]{32}", _grezzo)
DATABASE_ID = _trovato.group(0) if _trovato else _grezzo
DRY_RUN = os.getenv("DRY_RUN", "true").strip().lower() != "false"

FILE_RAPPORTO = CARTELLA / "rapporto_sportclimbing.txt"
FILE_CSV = CARTELLA / "prova_sportclimbing.csv"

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
TURNI = {"qualification": "Qualifica", "semi-final": "Semifinale", "final": "Finale"}
# Nomi delle fasi delle eliminatorie Speed (usati nel campo Dettaglio)
FASI_SPEED = {"1/16": "1/16", "1/8": "1/8", "1/4": "1/4", "1/2": "1/2",
              "small final": "Finale 3° posto", "final": "Finale"}

INTESTAZIONI_WEB = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
    "Accept-Language": "en",
}
NOTION_HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": "2022-06-28",            # stessa versione degli altri agenti
    "Content-Type": "application/json",
}

# Nomi ESATTI delle colonne del db "🧗 Agente Sport Climbing" (creato da Claude il 1/12/2026,
# scheda 64 §6)
COLONNE = {
    "titolo": "Riga", "player": "Player", "noc": "NOC", "id_wc": "ID WC",
    "disciplina": "Disciplina", "genere": "Gender", "turno": "Turno",
    "pos_turno": "Posizione turno", "punteggio": "Score", "dettaglio": "Dettaglio",
    "gruppo": "Gruppo", "piazzamento": "Piazzamento", "torneo": "Torneo",
    "livello": "Livello", "data": "Data", "fonte": "Fonte", "id": "ID univoco",
}

_righe_log = []
richieste_fatte = 0


def log(testo=""):
    """Stampa a video e conserva la riga per rapporto_sportclimbing.txt."""
    print(testo, flush=True)
    _righe_log.append(str(testo))


def minuti():
    return (time.monotonic() - AVVIO) / 60


# ====================================================================== UTILITÀ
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


RE_TEMPO_RECORD = re.compile(r"^(\d+(?:[.,]\d+)?)\s*\(([^)]*)\)$")


def separa_record(punteggio):
    """'4.67 (WR, PaR)' -> ('4.67', 'WR, PaR'); '4.78' -> ('4.78', '').
    WR = record del mondo, ER europeo, AsR asiatico, PaR panamericano."""
    m = RE_TEMPO_RECORD.match(pulisci(punteggio))
    if m:
        return m.group(1), m.group(2)
    return pulisci(punteggio), ""


def numero(v):
    """Numero per le colonne number di Notion (None se non è un numero)."""
    try:
        return int(v) if str(v).isdigit() else float(v)
    except (TypeError, ValueError):
        return None


# ====================================================================== SITO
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
            log("Sessione aperta (codice csrf trovato nella pagina).")
        else:
            log("ATTENZIONE: nella pagina principale non trovo il codice csrf.")
        time.sleep(PAUSA)

    def json(self, percorso):
        """GET di un indirizzo dell'API; se la sessione scade la riapre una volta."""
        global richieste_fatte
        for tentativo in range(3):
            try:
                r = self.s.get(BASE + percorso, timeout=40)
                richieste_fatte += 1
                if r.status_code == 401 and tentativo == 0:
                    log(f"  401 su {percorso}: riapro la sessione e riprovo.")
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


# ====================================================================== GARE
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


def gare_della_stagione(sito, anno, oggi, nelle_leghe):
    """Gare della stagione da leggere. In 'nelle_leghe' raccoglie tutte quelle delle due
    leghe (anche se scartate dal filtro), per la diagnosi quando non viene scelta nessuna gara."""
    sid = codice_stagione(sito, anno)
    if not sid:
        log(f"Stagione {anno}: codice non trovato, saltata.")
        return []
    dati = sito.json(f"/api/v1/seasons/{sid}") or {}
    leghe = {}
    for lg in dati.get("leagues", []):
        m = re.search(r"/season_leagues/(\d+)", lg.get("url", ""))
        if m and lg.get("name") in LEGHE:
            leghe[int(m.group(1))] = LEGHE[lg["name"]]
    log(f"Stagione {anno} (codice {sid}): leghe scelte {leghe}; "
        f"gare totali nell'elenco {len(dati.get('events', []))}")
    gare = []
    for ev in dati.get("events", []):
        nome = pulisci(ev.get("event"))
        inizio = ev.get("local_start_date") or solo_data(ev.get("starts_at"))
        if ev.get("league_season_id") not in leghe:
            # per decidere sulle gare "di confine" (Nations Grand Finale, Challenger...)
            if any(p in nome.lower() for p in ("grand finale", "challenger", "master")):
                log(f"  fuori dalle leghe scelte: {nome} (lega {ev.get('league_season_id')})")
            continue
        nelle_leghe.append(f"{inizio} {nome}")
        if "cancelled" in nome.lower():
            log(f"  annullata, saltata: {nome}")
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
        })
    return gare


# ====================================================================== RIGHE
def dettaglio_turno(disciplina, t, anomalie):
    """Riassunto leggibile del turno, diverso per disciplina.

    Boulder: quanti top e quante zone (es. "4T 5Z").
    Speed qualifica: i due tempi (es. "A 4.87 · B 5.23").
    Speed eliminatorie: le sfide fatte, V = vinta, P = persa, # = codice della sfida
        (es. "1/8 4.78 V #71029 · 1/4 4.81 V #71037 · 1/2 5.17 P #71041").
    Lead: vuoto per ora (scheda 64 §4).
    """
    fasi = t.get("speed_elimination_stages")
    if fasi:
        pezzi = []
        for f in fasi:
            nome = FASI_SPEED.get((f.get("name") or "").lower(), pulisci(f.get("name")))
            esito = "V" if f.get("winner") == 1 else "P"
            punteggio = pulisci(f.get("score"))
            tempo, record = separa_record(punteggio)
            if record:
                anomalie["Speed: tempi con record (WR, ER, AsR, PaR)"] += 1
            elif tempo.upper() == "WILDCARD":
                anomalie["Speed: WILDCARD (turno passato senza sfida)"] += 1
            elif tempo and not re.match(r"^\d+([.,]\d+)?$", tempo):
                anomalie[f"Speed: esito {tempo}"] += 1
            codice = f" #{f['heat_id']}" if f.get("heat_id") else ""
            pezzi.append(f"{nome} {punteggio} {esito}{codice}")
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
            punteggio, _ = separa_record(t.get("score"))   # il record resta nel Dettaglio
            atleta = nome_atleta(a)
            righe.append({
                "id": f"{gara['id']}|{dcat['dcat_id']}|{cr_id}|{a.get('athlete_id')}",
                "titolo": f"{atleta} · {turno}",
                "player": atleta, "noc": a.get("country") or "",
                "id_wc": a.get("athlete_id") or "",
                "disciplina": disciplina, "genere": genere,
                "turno": turno,
                "pos_turno": t.get("rank") if t.get("rank") is not None else "",
                "punteggio": punteggio,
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


# ====================================================================== NOTION
def notion(metodo, percorso, **kwargs):
    """Chiamata all'API di Notion; riprova se Notion è occupato (429) o in errore (5xx)."""
    r = None
    for tentativo in range(5):
        r = requests.request(metodo, "https://api.notion.com/v1" + percorso,
                             headers=NOTION_HEADERS, timeout=60, **kwargs)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(float(r.headers.get("Retry-After", 2)) + tentativo)
            continue
        break
    if r.status_code == 404:
        raise RuntimeError("Notion non trova il database: aprilo, ••• → Connessioni, "
                           "aggiungi la connessione «Agente Squash».")
    if not r.ok:
        raise RuntimeError(f"Notion ha risposto {r.status_code}: {r.text[:400]}")
    return r.json()


def controlla_colonne():
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 64."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API Notion restituisce al massimo 10.000 righe


def id_gia_presenti():
    """Tutti gli 'ID univoco' già in Notion.

    Per il limite delle 10.000 righe la lettura è divisa per Disciplina e Gender
    (6 ricerche da circa 2.000 righe). Se una arrivasse al limite, lo script si ferma
    invece di creare doppioni.
    """
    ids = set()
    for disciplina in DISCIPLINE.values():
        for genere in GENERI.values():
            n, cursore = 0, None
            while True:
                corpo = {"page_size": 100, "filter": {"and": [
                    {"property": COLONNE["disciplina"], "select": {"equals": disciplina}},
                    {"property": COLONNE["genere"], "select": {"equals": genere}}]}}
                if cursore:
                    corpo["start_cursor"] = cursore
                dati = notion("POST", f"/databases/{DATABASE_ID}/query", json=corpo)
                for pagina in dati["results"]:
                    parti = pagina["properties"].get(COLONNE["id"], {}).get("rich_text") or []
                    t = "".join(p.get("plain_text", "") for p in parti)
                    if t:
                        ids.add(t)
                    n += 1
                if not dati.get("has_more"):
                    break
                cursore = dati["next_cursor"]
            if n >= LIMITE_NOTION:
                sys.exit(f"ERRORE: {disciplina} {genere}: {n} righe, è il limite di Notion. "
                         f"Va divisa ancora la lettura.")
    return ids


def testo(v):
    return {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v not in ("", None) else []}


def scelta(v):
    return {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}


def crea_riga(r):
    """Scrive una riga nuova nel database (non modifica e non cancella mai righe esistenti)."""
    props = {
        COLONNE["titolo"]: {"title": [{"text": {"content": r["titolo"][:2000]}}]},
        COLONNE["player"]: testo(r["player"]), COLONNE["noc"]: testo(r["noc"]),
        COLONNE["id_wc"]: testo(r["id_wc"]),
        COLONNE["disciplina"]: scelta(r["disciplina"]), COLONNE["genere"]: scelta(r["genere"]),
        COLONNE["turno"]: scelta(r["turno"]),
        COLONNE["pos_turno"]: {"number": numero(r["pos_turno"])},
        COLONNE["punteggio"]: testo(r["punteggio"]), COLONNE["dettaglio"]: testo(r["dettaglio"]),
        COLONNE["gruppo"]: testo(r["gruppo"]),
        COLONNE["piazzamento"]: {"number": numero(r["piazzamento"])},
        COLONNE["torneo"]: scelta(r["torneo"]), COLONNE["livello"]: scelta(r["livello"]),
        COLONNE["data"]: {"date": {"start": r["data"]} if r["data"] else None},
        COLONNE["fonte"]: {"url": r["fonte"] or None},
        COLONNE["id"]: testo(r["id"]),
    }
    notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["id", "torneo", "livello", "disciplina", "genere", "turno", "data",
               "player", "noc", "id_wc", "pos_turno", "punteggio", "dettaglio",
               "piazzamento", "gruppo", "fonte"]


def esegui():
    oggi = date.today().isoformat()
    log(f"Agente Sport Climbing {VERSIONE} · "
        f"{'SOLO PROVA (non scrive su Notion)' if DRY_RUN else 'SCRITTURA su Notion'} · "
        f"{datetime.now():%d/%m/%Y %H:%M}")
    log(f"Dal {DATA_INIZIO} a oggi ({oggi}); filtro SOLO_GARA: {SOLO_GARA!r}\n")

    # --- Notion: righe già presenti
    gia = set()
    if not DRY_RUN:
        if not NOTION_TOKEN or not DATABASE_ID:
            sys.exit("ERRORE: mancano NOTION_TOKEN o NOTION_DATABASE_ID (Secrets del repository).")
        controlla_colonne()
        gia = id_gia_presenti()
        log(f"Righe già presenti in Notion: {len(gia)}")
    elif NOTION_TOKEN and DATABASE_ID:
        try:                                    # in prova leggo Notion solo per contare i nuovi
            controlla_colonne()
            gia = id_gia_presenti()
            log(f"(prova) Righe già presenti in Notion: {len(gia)}")
        except (RuntimeError, SystemExit) as e:
            log(f"(prova) Notion non letto: {e}")

    # --- sito: gare
    anomalie = Counter()
    try:
        sito = Sito()
    except requests.RequestException as e:
        sys.exit(f"ERRORE: il sito non risponde ({e})")
    gare, nelle_leghe = [], []
    for anno in range(int(DATA_INIZIO[:4]), date.today().year + 1):
        try:
            gare += gare_della_stagione(sito, anno, oggi, nelle_leghe)
        except requests.RequestException as e:
            log(f"Stagione {anno}: errore {e}")
    log(f"\nGare scelte: {len(gare)}")
    if not gare:
        log("ATTENZIONE: nessuna gara scelta. Gare presenti nelle due leghe "
            f"(il filtro SOLO_GARA {SOLO_GARA!r} deve essere un pezzo di uno di questi nomi):")
        for g in nelle_leghe[:80]:
            log(f"  · {g}")

    # --- lettura e scrittura
    tutte, errori, scritte, fermato = [], 0, 0, False
    for g in gare:
        try:
            righe, saltate = leggi_gara(sito, g, anomalie)
        except requests.RequestException as e:
            errori += 1
            log(f"  ERRORE su {g['nome']}: {e}")
            continue
        tutte += righe
        if not righe:
            anomalie["gara senza risultati leggibili"] += 1
        nuove = [r for r in righe if r["id"] not in gia]
        c = Counter((r["disciplina"], r["genere"]) for r in righe)
        dett = ", ".join(f"{d} {gen} {n}" for (d, gen), n in sorted(c.items()))
        log(f"  {g['inizio']} | {g['livello']:<22} | {g['nome']}: {len(righe)} righe, nuove {len(nuove)}"
            f" ({dett})" + (f" · categorie saltate: {', '.join(saltate)}" if saltate else ""))
        if DRY_RUN or fermato:
            continue
        for r in nuove:
            if minuti() > TEMPO_MAX_MINUTI:
                log(f"ATTENZIONE: fermo dopo {TEMPO_MAX_MINUTI:.0f} minuti; il prossimo lancio riprende da qui.")
                fermato = True
                errori += 1
                break
            try:
                crea_riga(r)
                gia.add(r["id"])
                scritte += 1
                time.sleep(PAUSA_NOTION)
            except RuntimeError as e:
                log(f"      Errore su {r['titolo']}: {e}")
                errori += 1

    # --- riepilogo
    doppi = [k for k, n in Counter(r["id"] for r in tutte).items() if n > 1]
    log(f"\nRighe totali lette: {len(tutte)}")
    for chiave, titolo in (("livello", "Per livello"), ("disciplina", "Per disciplina"),
                           ("genere", "Per genere"), ("turno", "Per turno")):
        log(f"{titolo}: " + " · ".join(
            f"{k} {n}" for k, n in Counter(r[chiave] for r in tutte).most_common()))
    log(f"Atleti diversi: {len({r['id_wc'] for r in tutte})}")
    log(f"ID univoci ripetuti: {len(doppi)} (deve essere 0)" + (f" es. {doppi[:3]}" if doppi else ""))
    log("Anomalie: " + ("; ".join(f"{k}: {n}" for k, n in anomalie.most_common())
                        if anomalie else "nessuna"))
    visti, podi = set(), []
    for r in tutte:                       # il piazzamento si ripete su ogni turno: una volta per gara
        chiave = (r["id_wc"], r["torneo"], r["disciplina"])
        if r["noc"] == "ITA" and str(r["piazzamento"]) in ("1", "2", "3") and chiave not in visti:
            visti.add(chiave)
            podi.append(f"{r['player']} {r['piazzamento']}° {r['disciplina']} {r['torneo']}")
    log(f"Podi italiani ({len(podi)}): " + ("; ".join(podi) or "nessuno"))
    log(f"Richieste al sito: {richieste_fatte}")

    with open(FILE_CSV, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(tutte)
    if DRY_RUN:
        nuove_tot = sum(1 for r in tutte if r["id"] not in gia)
        log(f"\nPROVA terminata: nessuna scrittura su Notion (righe nuove da scrivere: {nuove_tot}).")
    else:
        log(f"\nFatto. Righe scritte in Notion: {scritte}. Errori: {errori}. Minuti: {minuti():.0f}.")
    return 1 if errori or not gare else 0


if __name__ == "__main__":
    codice = 1
    try:
        codice = esegui()
    except SystemExit as e:
        codice = e.code if isinstance(e.code, int) else 1
        if not isinstance(e.code, int):
            log(str(e.code))
    except Exception:                       # qualsiasi errore finisce nel rapporto
        import traceback
        log(traceback.format_exc())
    finally:
        FILE_RAPPORTO.write_text("\n".join(_righe_log) + "\n", encoding="utf-8")
    sys.exit(codice)
