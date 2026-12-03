#!/usr/bin/env python3
"""Agente Archery – incontri del tiro con l'arco (API World Archery) -> Notion (scheda 68)

Versione 0.2 (03/12/2026, sessione 2)
-------------------------------------
Novità della 0.2 (dopo la prima prova su GitHub del 03/12/2026: 23 gare, 5.617 incontri)
  - Si saltano le categorie tirate con un formato NON "target outdoor": ai World Games 2025 il ricurvo
    era tiro di campagna (field: formati 12/148 e 14/151), con un tabellone diverso
    (25 incontri e 2 "incongruenze" nel controllo dei tabelloni). Il formato di ogni categoria
    arriva con gli incontri (campo "Format") e la sua disciplina con la chiamata COMPETITIONFORMATS.

Legge dall'API ufficiale di World Archery
    https://api.worldarchery.org/v4/   (documentazione: https://api.worldarchery.org/v4/API/)
gli scontri diretti (match play) delle gare senior OUTDOOR dal 1/1/2025 e li scrive nel database
Notion "🏹 Agente Archery", UNA RIGA PER INCONTRO, con il vincitore sempre come Player 1.

Perché l'API e non ianseo.net (scheda 68 §3-§4): stessi incontri, ma in JSON (niente HTML da
interpretare), con il vincitore indicato dall'API (WinLose), i forfait (Irm), i punti delle volée,
l'ID World Archery degli atleti e il livello ufficiale di ogni gara. Servono circa 10 richieste per gara.

Gare lette (decisioni di Gualtiero del 02/12/2026)
  - Giochi Olimpici, Campionati del Mondo, Coppa del Mondo (tappe e Finale);
  - Campionati continentali senior outdoor (Europa, Asia, Panamericani, Africa, Oceania);
  - Giochi multisport (Giochi asiatici, Mediterranei, Sudamericani, Centroamericani, Bolivariani,
    World Games...). NON si leggono Asia Cup, European Grand Prix e Grand Prix of the Americas.
  - Escluse per nome: giovanili, para, master, universitari.

Regole (scheda 68 §5)
  - 10 categorie senior: individuali ricurvo e compound M/F, squadre M/F, mixed team;
  - squadre: la nazione come Player, i componenti nel campo "Componenti 1/2";
  - forfait (Irm: DNS, DNF, DSQ...) scritti con la loro Decisione: l'ELO li escluderà;
  - "bye" (passaggio del turno senza avversario) e posti vuoti del tabellone: non sono incontri;
  - Data = ultimo giorno della gara.

Variabili (Secrets del repository): NOTION_TOKEN, NOTION_DATABASE_ID.
DRY_RUN=true (predefinito) = solo prova: legge Notion se può, NON scrive, e salva
prova_archery.csv e rapporto_archery.txt.
Altre variabili facoltative: DATA_INIZIO (AAAA-MM-GG), SOLO_GARA (ID World Archery della gara o un
pezzo del nome, es. 24448 oppure gwangju), TEMPO_MAX_MINUTI.

Uso
---
  DRY_RUN=true  python scrape_archery.py          prova
  DRY_RUN=false python scrape_archery.py          scrittura su Notion
  SOLO_GARA=24448 python scrape_archery.py        una sola gara (Mondiali 2025)
"""
import csv
import os
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime
from pathlib import Path

import requests

CARTELLA = Path(__file__).resolve().parent
AVVIO = time.monotonic()
VERSIONE = "0.2"

# ====================================================================== IMPOSTAZIONI
API = "https://api.worldarchery.org/v4"
DATA_INIZIO = os.getenv("DATA_INIZIO", "").strip() or "2025-01-01"
# ID della gara (es. "24448") o un pezzo del nome (es. "gwangju"). Se nel campo si scrive anche il
# nome del campo ("solo_gara = 24448") o si mettono le virgolette, lo script li toglie da solo
# (stesso problema visto con taekwondo e shooting, README §5).
SOLO_GARA = re.sub(r"^\s*solo_gara\s*[=:]\s*", "", os.getenv("SOLO_GARA", ""), flags=re.I)
SOLO_GARA = SOLO_GARA.strip().strip("'\"").strip().lower()
PAUSA = 1.0                          # secondi tra una richiesta e l'altra all'API di World Archery
PAUSA_NOTION = 0.35                  # secondi tra una scrittura e l'altra su Notion
TEMPO_MAX_MINUTI = float(os.getenv("TEMPO_MAX_MINUTI", "").strip() or 330)

NOTION_TOKEN = os.getenv("NOTION_TOKEN", "").strip()
_grezzo = os.getenv("NOTION_DATABASE_ID", "").strip().replace("-", "")
_trovato = re.search(r"[0-9a-fA-F]{32}", _grezzo)
DATABASE_ID = _trovato.group(0) if _trovato else _grezzo
DRY_RUN = os.getenv("DRY_RUN", "true").strip().lower() != "false"

INTESTAZIONI = {
    # Ci presentiamo per quello che siamo: un piccolo agente non commerciale del progetto LA28.
    "User-Agent": "LA28-agente-archery/0.2 (progetto personale non commerciale; github.com/vier80)",
    "Accept": "application/json",
}
NOTION_HEADERS = {
    "Authorization": f"Bearer {NOTION_TOKEN}",
    "Notion-Version": "2022-06-28",            # stessa versione degli altri agenti
    "Content-Type": "application/json",
}

# ---------------------------------------------------------------------- LIVELLI DELLE GARE
# Numeri ufficiali di World Archery (chiamata COMPETITIONLEVELS): (livello, sottolivello) -> nome
LIVELLI = {
    (1, 1): "Giochi Olimpici",
    (2, 4): "Campionati del Mondo",
    (3, 12): "Coppa del Mondo",
    (3, 13): "Finale Coppa del Mondo",
    # Campionati continentali outdoor senior: Europa, Asia, Panamericani, Africa, Oceania
    (6, 32): "Campionati continentali", (6, 39): "Campionati continentali",
    (6, 41): "Campionati continentali", (6, 43): "Campionati continentali",
    (6, 45): "Campionati continentali",
    # Giochi multisport mondiali: World Games (17), Commonwealth Games (20)
    (4, 17): "Giochi multisport", (4, 20): "Giochi multisport",
    # Giochi multisport continentali: Asiatici, Europei, Panamericani, Africani, Mediterranei,
    # SEA Games, Centroamericani e caraibici, Sudamericani, Pacifico, Bolivariani
    (5, 21): "Giochi multisport", (5, 22): "Giochi multisport", (5, 23): "Giochi multisport",
    (5, 51): "Giochi multisport", (5, 27): "Giochi multisport", (5, 28): "Giochi multisport",
    (5, 29): "Giochi multisport", (5, 30): "Giochi multisport", (5, 53): "Giochi multisport",
    (5, 50): "Giochi multisport",
}
# Esclusioni per nome (es. "Juegos Suramericanos de la Juventud" ha lo stesso livello dei Sudamericani)
ESCLUSE = re.compile(r"youth|juventud|junior|cadet|para\b|para |master|universit|fisu|u ?21|u ?18|u ?15",
                     re.I)

# ---------------------------------------------------------------------- CATEGORIE
# (chiamata dell'API, codice categoria) -> (Categoria in Notion, Divisione, Tipo, Gender)
CATEGORIE = [
    ("INDIVIDUALMATCHES", "RM", "Recurve Men", "Recurve", "Individuale", "Men"),
    ("INDIVIDUALMATCHES", "RW", "Recurve Women", "Recurve", "Individuale", "Women"),
    ("INDIVIDUALMATCHES", "CM", "Compound Men", "Compound", "Individuale", "Men"),
    ("INDIVIDUALMATCHES", "CW", "Compound Women", "Compound", "Individuale", "Women"),
    ("TEAMMATCHES", "RM", "Recurve Men Team", "Recurve", "Squadra", "Men"),
    ("TEAMMATCHES", "RW", "Recurve Women Team", "Recurve", "Squadra", "Women"),
    ("TEAMMATCHES", "RX", "Recurve Mixed Team", "Recurve", "Mixed", "Mixed"),
    ("TEAMMATCHES", "CM", "Compound Men Team", "Compound", "Squadra", "Men"),
    ("TEAMMATCHES", "CW", "Compound Women Team", "Compound", "Squadra", "Women"),
    ("TEAMMATCHES", "CX", "Compound Mixed Team", "Compound", "Mixed", "Mixed"),
]
# Categorie nel programma di LA28 (individuali e squadre ricurvo, mixed ricurvo e mixed compound)
# [DA VERIFICARE in 03_qualificazioni.md]: servono solo per un conteggio nel rapporto.
OLIMPICHE = {"Recurve Men", "Recurve Women", "Recurve Men Team", "Recurve Women Team",
             "Recurve Mixed Team", "Compound Mixed Team"}


def nome_turno(fase):
    """Il numero 'Phase' dell'API diventa il nome del turno (stessa convenzione del taekwondo).
    0 = finale per l'oro, 1 = finale per il bronzo, 2 = semifinali, 4 = quarti,
    8 = ottavi (tabellone da 16), 12 = 1/12 (tabellone da 24), 16, 24, 32, 48..."""
    fissi = {0: "Finale", 1: "Finale 3° posto", 2: "Semifinale", 4: "Quarti di finale"}
    return fissi.get(fase, f"Tabellone da {2 * fase}")


# Nomi ESATTI delle colonne del db "🏹 Agente Archery" (creato da Claude il 02/12/2026, scheda 68 §6)
COLONNE = {
    "titolo": "Incontro", "p1": "Player 1", "noc1": "NOC 1", "id1": "ID WA 1", "comp1": "Componenti 1",
    "p2": "Player 2", "noc2": "NOC 2", "id2": "ID WA 2", "comp2": "Componenti 2",
    "gender": "Gender", "divisione": "Divisione", "tipo": "Tipo", "categoria": "Categoria",
    "score": "Score", "set": "Set", "shootoff": "Shoot-off", "decisione": "Decisione",
    "turno": "Turno", "torneo": "Torneo", "livello": "Livello", "data": "Data",
    "fonte": "Fonte", "uid": "ID univoco",
}

_righe_log = []


def log(testo=""):
    """Stampa a video e conserva la riga per rapporto_archery.txt."""
    print(testo, flush=True)
    _righe_log.append(str(testo))


def minuti():
    return (time.monotonic() - AVVIO) / 60


# ====================================================================== API WORLD ARCHERY
_sessione = requests.Session()
_sessione.headers.update(INTESTAZIONI)
richieste = Counter()                  # ok, errori


def scarica_json(percorso):
    """Chiama l'API (es. '/COMPETITIONS/?...') e restituisce una LISTA di elementi.

    L'API a volte risponde con una lista [...] e a volte con {"items": [...]}: qui le due forme
    diventano sempre una lista. Riprova fino a 4 volte; None se l'API non risponde.
    """
    url = API + percorso
    for tentativo in range(4):
        try:
            r = _sessione.get(url, timeout=60)
            r.raise_for_status()
            dati = r.json()           # se il JSON arriva tagliato, qui c'è un errore e si riprova
            richieste["ok"] += 1
            if isinstance(dati, dict):
                if "error" in dati:
                    log(f"    l'API risponde con un errore: {dati['error']} ({url})")
                    return []
                return dati.get("items", [])
            return dati
        except (requests.RequestException, ValueError) as e:
            if tentativo == 3:
                log(f"    ERRORE su {url}: {e}")
            time.sleep(3 + 3 * tentativo)
        finally:
            time.sleep(PAUSA)
    richieste["errori"] += 1
    return None


def carica_formati():
    """Formati di gara che NON sono tiro con l'arco target outdoor (es. field, 3D, indoor).

    COMPETITIONFORMATS dà per ogni coppia (FmtId, FmtSubId) la disciplina, es. "Outdoor Archery"
    o "Field Archery". Attenzione: lo stesso FmtId può esistere in due discipline (es. 14),
    quindi la chiave è la COPPIA. Se la chiamata non riesce, l'insieme resta vuoto (nessun filtro).
    """
    formati = scarica_json("/COMPETITIONFORMATS/?RBP=All")
    if not formati:
        log("ATTENZIONE: elenco dei formati non letto: le categorie field non verranno riconosciute.")
        return set()
    return {(str(f.get("FmtId")), str(f.get("FmtSubId"))) for f in formati
            if "outdoor" not in (f.get("FmtDiscipline") or "").lower()}


def formato_non_target(blocco, non_target):
    """True se la categoria usa almeno un formato non outdoor (campo "Format" della risposta)."""
    return any((str(f.get("FmtId")), str(f.get("FmtSubId"))) in non_target
               for f in (blocco.get("Format") or []))


def livello_di(gara):
    """Livello della gara (es. 'Coppa del Mondo') oppure None se la gara non va letta."""
    if ESCLUSE.search(gara.get("Name") or ""):
        return None
    try:
        chiave = (int(gara.get("ComLevel")), int(gara.get("ComSubLevel")))
    except (TypeError, ValueError):
        return None
    return LIVELLI.get(chiave)


def elenco_gare(inizio, oggi):
    """Gare outdoor (disciplina 1) tra la data di inizio e oggi, come le dà l'API."""
    gare = scarica_json(f"/COMPETITIONS/?StartDate={inizio:%Y-%m-%d}&EndDate={oggi:%Y-%m-%d}"
                        f"&DisciplineId=1&RBP=All")
    if gare is None:
        sys.exit("ERRORE: l'elenco delle gare non è leggibile: l'API di World Archery non risponde.")
    return gare


def presente(concorrente, squadra):
    """True se nel posto del tabellone c'è davvero qualcuno (l'API mette Id '0' nei posti vuoti)."""
    if not concorrente:
        return False
    if squadra:
        return bool((concorrente.get("NOC") or "").strip())
    atleta = concorrente.get("Athlete") or {}
    return str(atleta.get("Id") or "0") not in ("", "0")


def nome_atleta(a):
    """'Temiño Mediel' + 'Andres' -> 'TEMIÑO MEDIEL Andres' (cognome in maiuscolo, come nel taekwondo)."""
    cognome = (a.get("FName") or "").strip()
    nome = (a.get("GName") or "").strip()
    return f"{cognome.upper()} {nome}".strip()


def dati_concorrente(c, squadra):
    """Nome, NOC, ID WA e componenti di un concorrente (atleta o squadra)."""
    if squadra:
        membri = c.get("Members") or []
        return {
            "nome": (c.get("Name") or "").strip() or c.get("NOC", ""),
            "noc": c.get("NOC") or "",
            # per le squadre l'ID WA è l'elenco degli ID dei componenti (utile per l'ELO)
            "id": ",".join(str(m.get("Id")) for m in membri if m.get("Id")),
            "componenti": " / ".join(nome_atleta(m) for m in membri),
        }
    a = c.get("Athlete") or {}
    return {"nome": nome_atleta(a), "noc": a.get("NOC") or "", "id": str(a.get("Id") or ""),
            "componenti": ""}


def leggi_incontri(matches, gara, livello, cat):
    """Trasforma gli incontri di una categoria dell'API in righe per Notion.

    Restituisce (incontri, scartati): scartati conta bye, posti vuoti e casi anomali.
    """
    endpoint, codice, categoria, divisione, tipo, gender = cat
    squadra = endpoint == "TEAMMATCHES"
    incontri, scartati = [], Counter()
    for m in matches:
        c1, c2 = m.get("Competitor1") or {}, m.get("Competitor2") or {}
        if not (presente(c1, squadra) and presente(c2, squadra)):
            scartati["bye o posto vuoto"] += 1
            continue
        if c1.get("Bye") or c2.get("Bye"):
            scartati["bye"] += 1
            continue
        v1, v2 = bool(c1.get("WinLose")), bool(c2.get("WinLose"))
        if v1 == v2:                      # nessun vincitore o due vincitori: incontro non concluso
            scartati["senza vincitore"] += 1
            continue
        vince, perde = (c1, c2) if v1 else (c2, c1)
        dv, dp = dati_concorrente(vince, squadra), dati_concorrente(perde, squadra)

        # Decisione: forfait (Irm) > shoot-off > set (ricurvo) / totale (compound)
        irm = (vince.get("Irm") or perde.get("Irm") or "").strip().upper()
        tb_v, tb_p = str(vince.get("TB") or "").strip(), str(perde.get("TB") or "").strip()
        if irm:
            decisione = irm
        elif tb_v or tb_p:
            decisione = "Shoot-off"
        elif m.get("MatchMode") == 1:
            decisione = "Set"
        else:
            decisione = "Totale"

        # Punti delle volée: "28|28|29" e "27|30|25" -> "28-27 · 28-30 · 29-25" (vincitore per primo)
        sp_v = [x for x in str(vince.get("SP") or "").split("|")]
        sp_p = [x for x in str(perde.get("SP") or "").split("|")]
        volee = [f"{a}-{b}" for a, b in zip(sp_v, sp_p) if a.strip() or b.strip()]

        fase = int(m.get("Phase", -1))
        numero = min(int(c1.get("MatchNo", 0) or 0), int(c2.get("MatchNo", 0) or 0))
        incontri.append({
            # chiave anti-doppioni: gara | I/T + categoria | turno | numero del primo posto. NON cambiarla.
            "ID univoco": f"{gara['ID']}|{'T' if squadra else 'I'}{codice}|{fase}|{numero}",
            "Torneo": (gara.get("Name") or "").strip(), "Livello": livello,
            "Data": (gara.get("DTo") or "")[:10],
            "Categoria": categoria, "Olimpica": "sì" if categoria in OLIMPICHE else "no",
            "Divisione": divisione, "Tipo": tipo, "Gender": gender,
            "Fase": fase, "Turno": nome_turno(fase),
            "Player 1": dv["nome"], "NOC 1": dv["noc"], "ID WA 1": dv["id"], "Componenti 1": dv["componenti"],
            "Player 2": dp["nome"], "NOC 2": dp["noc"], "ID WA 2": dp["id"], "Componenti 2": dp["componenti"],
            "Score": f"{vince.get('Score', '')}-{perde.get('Score', '')}",
            "Set": " · ".join(volee),
            "Shoot-off": f"{tb_v}-{tb_p}" if (tb_v or tb_p) else "",
            "Decisione": decisione,
            "Fonte": f"{API}/{endpoint}/?CompId={gara['ID']}&CatCode={codice}&RBP=All",
        })
    return incontri, scartati


def controlla_tabellone(incontri):
    """Controllo di coerenza: chi vince un turno deve comparire nel turno successivo.

    Restituisce il numero di vincitori che non si ritrovano (deve essere 0). I forfait contano
    come vittorie normali; i 'bye' non sono incontri e quindi non entrano nel controllo.
    """
    per_fase = defaultdict(list)
    for i in incontri:
        per_fase[i["Fase"]].append(i)
    fasi = sorted(f for f in per_fase if f >= 2)          # dalla semifinale in su (2, 4, 8, 12...)
    mancanti = 0
    for f in fasi:
        if f == 2:
            dopo = per_fase.get(0, []) + per_fase.get(1, [])   # dopo la semifinale: le due finali
        else:
            successive = [x for x in fasi if x < f]
            if not successive:
                continue
            dopo = per_fase[max(successive)]
        if not dopo:
            continue
        # atleti: ID WA; squadre: NOC (i componenti possono cambiare da un turno all'altro)
        chiave = (lambda i, n: i[f"ID WA {n}"]) if incontri[0]["Tipo"] == "Individuale" \
            else (lambda i, n: i[f"NOC {n}"])
        presenti = {chiave(i, 1) for i in dopo} | {chiave(i, 2) for i in dopo}
        mancanti += sum(1 for i in per_fase[f] if chiave(i, 1) not in presenti)
    return mancanti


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
    """Si ferma se nel database manca una colonna con il nome esatto della scheda 68."""
    props = notion("GET", f"/databases/{DATABASE_ID}")["properties"]
    mancanti = [c for c in COLONNE.values() if c not in props]
    if mancanti:
        sys.exit("ERRORE: nel database non trovo le colonne: " + ", ".join(mancanti)
                 + ". Colonne presenti: " + ", ".join(props))


LIMITE_NOTION = 10000   # una ricerca dell'API Notion restituisce al massimo 10.000 righe (regola 11 del README)


def id_gia_presenti():
    """Tutti gli 'ID univoco' già in Notion, letti Categoria per Categoria (10 ricerche) per stare
    lontani dal limite delle 10.000 righe. Se una ricerca arrivasse al limite, lo script si ferma."""
    ids = set()
    for _, _, categoria, *_ in CATEGORIE:
        n, cursore = 0, None
        while True:
            corpo = {"page_size": 100,
                     "filter": {"property": COLONNE["categoria"], "select": {"equals": categoria}}}
            if cursore:
                corpo["start_cursor"] = cursore
            dati = notion("POST", f"/databases/{DATABASE_ID}/query", json=corpo)
            for pagina in dati["results"]:
                parti = pagina["properties"].get(COLONNE["uid"], {}).get("rich_text") or []
                t = "".join(p.get("plain_text", "") for p in parti)
                if t:
                    ids.add(t)
                n += 1
            if not dati.get("has_more"):
                break
            cursore = dati["next_cursor"]
        if n >= LIMITE_NOTION:
            sys.exit(f"ERRORE: {categoria}: {n} righe, è il limite di Notion. Va divisa ancora la lettura.")
    return ids


def testo(v):
    return {"rich_text": [{"text": {"content": str(v)[:2000]}}] if v else []}


def scelta(v):
    # nei select di Notion le virgole non sono ammesse
    return {"select": {"name": str(v).replace(",", " ")[:100]} if v else None}


def crea_riga(r):
    """Scrive una riga nuova nel database (non modifica e non cancella mai righe esistenti)."""
    props = {
        COLONNE["titolo"]: {"title": [{"text": {"content": f"{r['Player 1']} vs {r['Player 2']}"[:2000]}}]},
        COLONNE["p1"]: testo(r["Player 1"]), COLONNE["noc1"]: testo(r["NOC 1"]),
        COLONNE["id1"]: testo(r["ID WA 1"]), COLONNE["comp1"]: testo(r["Componenti 1"]),
        COLONNE["p2"]: testo(r["Player 2"]), COLONNE["noc2"]: testo(r["NOC 2"]),
        COLONNE["id2"]: testo(r["ID WA 2"]), COLONNE["comp2"]: testo(r["Componenti 2"]),
        COLONNE["gender"]: scelta(r["Gender"]), COLONNE["divisione"]: scelta(r["Divisione"]),
        COLONNE["tipo"]: scelta(r["Tipo"]), COLONNE["categoria"]: scelta(r["Categoria"]),
        COLONNE["score"]: testo(r["Score"]), COLONNE["set"]: testo(r["Set"]),
        COLONNE["shootoff"]: testo(r["Shoot-off"]), COLONNE["decisione"]: scelta(r["Decisione"]),
        COLONNE["turno"]: scelta(r["Turno"]), COLONNE["torneo"]: scelta(r["Torneo"]),
        COLONNE["livello"]: scelta(r["Livello"]),
        COLONNE["data"]: {"date": {"start": r["Data"]} if r["Data"] else None},
        COLONNE["fonte"]: {"url": r["Fonte"] or None},
        COLONNE["uid"]: testo(r["ID univoco"]),
    }
    notion("POST", "/pages", json={"parent": {"database_id": DATABASE_ID}, "properties": props})


# ====================================================================== GIRO COMPLETO
COLONNE_CSV = ["ID univoco", "Torneo", "Livello", "Data", "Categoria", "Olimpica", "Divisione", "Tipo",
               "Gender", "Fase", "Turno", "Player 1", "NOC 1", "ID WA 1", "Componenti 1", "Player 2",
               "NOC 2", "ID WA 2", "Componenti 2", "Score", "Set", "Shoot-off", "Decisione", "Fonte"]
DECISIONI_GIOCATE = {"Set", "Totale", "Shoot-off"}     # tutto il resto è "a tavolino"
saltate_field = []                                     # categorie saltate perché non target outdoor


def scegli_gare(gare, inizio, oggi):
    """Applica livello, date, esclusioni e il filtro SOLO_GARA. Restituisce (scelte, scartate)."""
    scelte, scartate = [], Counter()
    for g in gare:
        try:
            dal = datetime.strptime((g.get("DFrom") or "")[:10], "%Y-%m-%d").date()
        except ValueError:
            scartate["senza data"] += 1
            continue
        if dal < inizio or dal > oggi or g.get("IsCancelled"):
            continue
        if SOLO_GARA and SOLO_GARA != str(g.get("ID")) and SOLO_GARA not in (g.get("Name") or "").lower():
            continue
        liv = livello_di(g)
        if liv is None:
            scartate["livello non richiesto"] += 1
            continue
        if not g.get("WithRes"):
            scartate["senza risultati (in corso o non pubblicati)"] += 1
            log(f"  · senza risultati: {g.get('Name')} ({g.get('DFrom')})")
            continue
        scelte.append((g, liv))
    return scelte, scartate


def esegui():
    inizio = datetime.strptime(DATA_INIZIO, "%Y-%m-%d").date()
    oggi = date.today()
    gia = set()
    if not DRY_RUN:
        if not NOTION_TOKEN or not DATABASE_ID:
            sys.exit("ERRORE: mancano NOTION_TOKEN o NOTION_DATABASE_ID (Secrets del repository).")
        controlla_colonne()
        gia = id_gia_presenti()
        log(f"Righe già presenti in Notion: {len(gia)}")
    elif NOTION_TOKEN and DATABASE_ID:
        try:                                            # in prova leggo Notion solo per contare i nuovi
            controlla_colonne()
            gia = id_gia_presenti()
            log(f"(prova) Righe già presenti in Notion: {len(gia)}")
        except (RuntimeError, SystemExit) as e:
            log(f"(prova) Notion non letto: {e}")

    non_target = carica_formati()
    gare = elenco_gare(inizio, oggi)
    log(f"Gare outdoor nell'API dal {inizio:%d/%m/%Y}: {len(gare)}")
    scelte, scartate = scegli_gare(gare, inizio, oggi)
    log(f"Gare da leggere: {len(scelte)} · scartate: {dict(scartate) or 'nessuna'}"
        f"{' · filtro SOLO_GARA: ' + SOLO_GARA if SOLO_GARA else ''}\n")

    uscita, scarti, incoerenze = [], Counter(), []
    saltate_field.clear()
    per_livello = defaultdict(lambda: [0, 0])
    scritte = errori = 0
    for g, liv in sorted(scelte, key=lambda x: (x[0].get("DFrom", ""), x[0].get("ID", 0))):
        tenuti_gara = []
        for cat in CATEGORIE:
            endpoint, codice = cat[0], cat[1]
            dati = scarica_json(f"/{endpoint}/?CompId={g['ID']}&CatCode={codice}&RBP=All")
            if dati is None:
                errori += 1
                continue
            matches = []
            for blocco in dati:                       # di solito un solo blocco {"Code", "Matches", "Format"}
                if formato_non_target(blocco, non_target):
                    # es. World Games 2025, ricurvo: tiro di campagna (field), non target
                    saltate_field.append(f"{g.get('Name')} · {cat[2]}")
                    continue
                matches.extend(blocco.get("Matches") or [])
            incontri, sc = leggi_incontri(matches, g, liv, cat)
            scarti.update(sc)
            mancanti = controlla_tabellone(incontri)
            if mancanti:
                incoerenze.append(f"{g.get('Name')} · {cat[2]}: {mancanti} vincitori non ritrovati nel turno dopo")
            tenuti_gara.extend(incontri)
        nuovi = [i for i in tenuti_gara if i["ID univoco"] not in gia]
        per_livello[liv][0] += 1
        per_livello[liv][1] += len(tenuti_gara)
        log(f"  {g.get('DFrom', '')[:10]} {liv:<24} {g.get('Name', '')[:58]:<58} "
            f"incontri {len(tenuti_gara):>4} · nuovi {len(nuovi):>4}")
        uscita.extend(tenuti_gara)

        if DRY_RUN:
            continue
        for n in nuovi:
            if minuti() > TEMPO_MAX_MINUTI:
                log(f"ATTENZIONE: fermo dopo {TEMPO_MAX_MINUTI:.0f} minuti; il prossimo lancio riprende da qui.")
                return chiudi(uscita, scarti, incoerenze, per_livello, scritte, errori + 1)
            try:
                crea_riga(n)
                gia.add(n["ID univoco"])
                scritte += 1
                time.sleep(PAUSA_NOTION)
            except RuntimeError as e:
                log(f"      Errore su {n['Player 1']} vs {n['Player 2']}: {e}")
                errori += 1
    return chiudi(uscita, scarti, incoerenze, per_livello, scritte, errori)


def chiudi(uscita, scarti, incoerenze, per_livello, scritte, errori):
    """CSV di controllo e riepilogo finale."""
    with open(CARTELLA / "prova_archery.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLONNE_CSV, delimiter=";", extrasaction="ignore")
        w.writeheader()
        w.writerows(uscita)
    log("\n" + "=" * 78)
    log("RIEPILOGO")
    log("=" * 78)
    for liv, (ng, ni) in sorted(per_livello.items(), key=lambda x: -x[1][1]):
        log(f"  {liv:<26} gare {ng:>3}   incontri {ni:>6}")
    log(f"  {'TOTALE':<26} gare {sum(v[0] for v in per_livello.values()):>3}   incontri {len(uscita):>6}")
    log(f"  di cui nelle categorie del programma LA28: {sum(1 for i in uscita if i['Olimpica'] == 'sì')}")
    log("Categorie: " + ", ".join(f"{k}={v}" for k, v in Counter(i["Categoria"] for i in uscita).most_common()))
    log("Turni: " + ", ".join(f"{k}={v}" for k, v in Counter(i["Turno"] for i in uscita).most_common()))
    log("Decisioni: " + ", ".join(f"{k}={v}" for k, v in Counter(i["Decisione"] for i in uscita).most_common()))
    log(f"  a tavolino: {sum(1 for i in uscita if i['Decisione'] not in DECISIONI_GIOCATE)} "
        f"(scritti, l'ELO li escluderà)")
    log(f"Posti del tabellone non scritti: {dict(scarti) or 'nessuno'}")
    log(f"Categorie saltate perché non target outdoor (es. field): {len(saltate_field)}")
    for c in saltate_field:
        log(f"  · {c}")
    log(f"ID univoci ripetuti: {len(uscita) - len({i['ID univoco'] for i in uscita})} (deve essere 0)")
    log(f"Controllo dei tabelloni (vincitori ritrovati nel turno dopo): "
        f"{'tutto a posto' if not incoerenze else str(len(incoerenze)) + ' categorie con differenze'}")
    for c in incoerenze[:30]:
        log(f"  · {c}")
    ita = [i for i in uscita if i["Turno"] in ("Finale", "Finale 3° posto") and "ITA" in (i["NOC 1"], i["NOC 2"])]
    log(f"\nControllo a campione · finali con italiani: {len(ita)}")
    for i in ita[:20]:
        log(f"  {i['Torneo'][:45]} | {i['Categoria']} {i['Turno']}: {i['Player 1']} ({i['NOC 1']}) b. "
            f"{i['Player 2']} ({i['NOC 2']}) {i['Score']} {('SO ' + i['Shoot-off']) if i['Shoot-off'] else ''}")
    log(f"\nRichieste all'API riuscite: {richieste['ok']} · fallite: {richieste['errori']}")
    if DRY_RUN:
        log("\nPROVA terminata: nessuna scrittura su Notion. File: prova_archery.csv, rapporto_archery.txt.")
    else:
        log(f"\nFatto. Righe scritte in Notion: {scritte}. Errori: {errori}. Minuti: {minuti():.0f}.")
    return 1 if errori or not uscita else 0


def main():
    log(f"Agente Archery {VERSIONE} · {'SOLO PROVA (non scrive su Notion)' if DRY_RUN else 'SCRITTURA su Notion'}"
        f" · {datetime.now():%d/%m/%Y %H:%M}")
    return esegui()


if __name__ == "__main__":
    codice = 1
    try:
        codice = main()
    except SystemExit as e:
        codice = e.code if isinstance(e.code, int) else 1
        if not isinstance(e.code, int):
            log(str(e.code))
    except Exception:                       # qualsiasi errore finisce nel rapporto
        import traceback
        log(traceback.format_exc())
    finally:
        (CARTELLA / "rapporto_archery.txt").write_text("\n".join(_righe_log) + "\n", encoding="utf-8")
    sys.exit(codice)
