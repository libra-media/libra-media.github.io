"""Intentions de vote à la présidentielle 2027, d'après les sondages publiés.

Source : jeu de données ouvert « Présidentielle 2027 : sondages, candidatures et
projection départementale » (association Repère 2027, data.gouv.fr, Licence
Ouverte 2.0), construit à partir des notices de la Commission des sondages.
Quatre fichiers sont lus : la liste des sondages, la vague de référence (tableau
structuré), les duels de second tour et l'évolution (pour les noms abrégés).
Chaque fichier est téléchargé à chaque mise à jour, copie locale en secours.

Les chiffres tirés du résumé écrit de chaque sondage ne sont repris que s'ils
passent des contrôles stricts (nom de candidat reconnu, score plausible, total
de 100 pour une hypothèse complète, concordance avec le tableau structuré pour
la vague de référence). Au moindre doute, le chiffre n'est pas affiché : le
résumé de la source reste lisible tel quel, avec le lien vers la notice.

Loi n° 77-808 du 19 juillet 1977 : chaque sondage dont un chiffre est affiché
l'est avec l'institut, le commanditaire, les dates de terrain, l'échantillon, la
marge d'erreur et le droit de consulter la notice ; aucun sondage n'est publié
la veille ni le jour d'un tour de scrutin.
"""

import csv
import io
import math
import re
import unicodedata
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from . import config

PAGE = "https://www.data.gouv.fr/datasets/presidentielle-2027-sondages-candidatures-et-projection-departementale"
API = "https://www.data.gouv.fr/api/1/datasets/presidentielle-2027-sondages-candidatures-et-projection-departementale/"
RESSOURCE = "https://www.data.gouv.fr/api/1/datasets/r/"
# Le producteur republie parfois ses fichiers sous un nouvel identifiant : on prend
# d'abord, par l'API, la version la plus récente de chaque titre ; l'identifiant
# connu ne sert qu'en secours.
FICHIERS = {
    "liste": ("sondages-presidentielle-2027.csv", "54d50b8c-828d-472e-9685-d658790e5558"),
    "reference": ("intentions-vote-vague-reference.csv", "bd46b513-9b2b-474c-98e6-7e0bf18de7a3"),
    "duels": ("duels-second-tour.csv", "3153ebc1-14c9-46f2-9978-438ad77ed336"),
    "evolution": ("evolution-intentions-vote.csv", "6d0ee112-165e-4bd7-a7c2-b3e162cb2cae"),
}
URL = RESSOURCE + FICHIERS["liste"][1]
PARIS = ZoneInfo("Europe/Paris")
JOURS_FOURCHETTE = 30
# Périodes sans aucun sondage : du vendredi 22 h (marge pour la mise à jour horaire)
# jusqu'à la fermeture des derniers bureaux de vote le dimanche à 20 h, heure de Paris.
SILENCE = [(datetime(2027, 4, 16, 22, tzinfo=PARIS), datetime(2027, 4, 18, 20, 30, tzinfo=PARIS)),
           (datetime(2027, 4, 30, 22, tzinfo=PARIS), datetime(2027, 5, 2, 20, 30, tzinfo=PARIS))]

ESPACES = "   "
_NB = r"\d{1,2}(?:[.,]\d{1,2})?"
SEGMENT = re.compile(rf"^(?P<nom>[^\d·()]+?) (?P<a>{_NB})(?: à (?P<b>{_NB}))?(?: ?%)?(?: \((?P<note>[^)]*)\))?(?: [—–-] .*)?$")
TERRAIN = re.compile(r"Terrain (?P<terrain>[^,·]+?), (?P<echantillon>[^·]+?)\s*(?:·|$)")


def periode_de_silence(maintenant=None):
    m = maintenant or datetime.now(PARIS)
    return any(debut <= m <= fin for debut, fin in SILENCE)


def _n(t):
    t = "".join(c for c in unicodedata.normalize("NFD", (t or "").lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def _nombre(v):
    try:
        x = float(str(v).replace(",", ".").replace("%", "").strip())
    except ValueError:
        return None
    return x if math.isfinite(x) else None  # « nan », « inf » : jamais un score


def _date(v):
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", v or "")
    try:
        return datetime(int(m[1]), int(m[2]), int(m[3])).date() if m else None
    except ValueError:
        return None


def _lien(u):
    u = (u or "").strip()
    return u if u.lower().startswith(("https://", "http://")) else ""


def _espaces(t):
    for e in ESPACES:
        t = (t or "").replace(e, " ")
    return re.sub(r"\s+", " ", t).strip()


def _effectif(echantillon):
    """Nombre d'inscrits interrogés (sinon de personnes), pour le calcul de la marge."""
    t = _espaces(echantillon)
    for motif in (r"(\d{1,3}(?: \d{3})*|\d+) inscrit", r"(\d{1,3}(?: \d{3})*|\d+) personne"):
        m = re.search(motif, t)
        if m:
            n = int(m[1].replace(" ", ""))
            if 100 <= n <= 100000:
                return n
    return None


def marge(score, n):
    """Demi-largeur de l'intervalle de confiance à 95 %, en points, par référence
    à un sondage aléatoire simple (méthode citée par la loi de 1977)."""
    p = max(min(score, 99.0), 1.0) / 100
    return round(1.96 * math.sqrt(p * (1 - p) / n) * 100, 1)


def _texte(url, cache):
    try:
        r = requests.get(url, timeout=30, headers={"User-Agent": "LibraMediaBot/1.0"})
        r.raise_for_status()
        texte = r.content.decode("utf-8-sig")
        if texte.lstrip().startswith("<"):
            raise ValueError("page HTML reçue au lieu du CSV")  # ne pas écraser la bonne copie locale
        cache.parent.mkdir(exist_ok=True)
        cache.write_text(texte, encoding="utf-8")
        return texte
    except Exception as e:
        print(f"[sondages] {cache.name} : téléchargement impossible ({e.__class__.__name__}), copie locale utilisée")
        return cache.read_text(encoding="utf-8") if cache.exists() else ""


def _dialecte(texte):
    """Dialecte CSV : d'abord le détecteur de Python, puis, s'il échoue (textes
    pleins de virgules comme « 32,5 »), le séparateur le plus fréquent dans la
    ligne d'en-tête, hors des champs entre guillemets."""
    try:
        return csv.Sniffer().sniff(texte[:4000], delimiters=",;\t")
    except csv.Error:
        pass
    entete = texte.splitlines()[0] if texte.strip() else ""
    hors_guillemets = "".join(morceau for i, morceau in enumerate(entete.split('"')) if i % 2 == 0)
    compte = {s: hors_guillemets.count(s) for s in (";", ",", "\t")}
    meilleur = max(compte, key=compte.get)
    if not compte[meilleur]:
        return None

    class Dialecte(csv.excel):
        delimiter = meilleur
        skipinitialspace = True
    return Dialecte


def _lignes(texte):
    texte = (texte or "").lstrip("﻿")
    if not texte.strip():
        return []
    dialecte = _dialecte(texte)
    if not dialecte:
        return []
    lignes = []
    for l in csv.DictReader(io.StringIO(texte), dialect=dialecte):
        lignes.append({_n(k): (v or "").strip() for k, v in l.items() if k})
    return lignes


def _adresses():
    """Adresse de la version la plus récente de chaque fichier, d'après l'API."""
    try:
        r = requests.get(API, timeout=30, headers={"User-Agent": "LibraMediaBot/1.0"})
        r.raise_for_status()
        dernieres = {}
        for res in r.json().get("resources", []):
            titre, quand, url = res.get("title"), res.get("last_modified") or "", _lien(res.get("url"))
            if titre and url and quand >= dernieres.get(titre, ("", ""))[0]:
                dernieres[titre] = (quand, url)
        return {t: u for t, (_, u) in dernieres.items()}
    except Exception as e:
        print(f"[sondages] liste des fichiers indisponible ({e.__class__.__name__}), adresses connues utilisées")
        return {}


def _telecharger():
    adresses = _adresses()
    donnees = {}
    for cle, (titre, ident) in FICHIERS.items():
        # dossier lu à l'appel (et non à l'import) : les tests le redirigent vers un dossier temporaire
        cache = config.DOSSIER_DATA / ("sondages.csv" if cle == "liste" else f"sondages-{cle}.csv")
        donnees[cle] = _lignes(_texte(adresses.get(titre) or RESSOURCE + ident, cache))
    return donnees


# ---------------------------------------------------------------- noms
def _variantes(nom):
    """« Marine Le Pen », « M. Le Pen » -> {le_pen, marine_le_pen} ;
    « Dominique de Villepin » -> {..., de_villepin, villepin}."""
    mots = _espaces(nom).split(" ")
    v = {_n(nom)}
    if len(mots) > 1:
        reste = " ".join(mots[1:])
        v.add(_n(reste))
        v.add(_n(re.sub(r"^(de|du|d')\s*", "", reste, flags=re.I)))
    return {x for x in v if x}


def _annuaire(reference, evolution, noms_connus):
    """Variante normalisée -> (nom affiché, parti). Les noms complets passent avant les abrégés."""
    annuaire = {}
    sources = [(l.get("candidat", ""), l.get("parti", "")) for l in reference]
    sources += [(nom, "") for nom in noms_connus]
    sources += [(l.get("candidat", ""), l.get("parti", "")) for l in evolution]
    for nom, parti in sources:
        if not nom:
            continue
        for v in _variantes(nom):
            if v not in annuaire:
                annuaire[v] = (nom, parti)
            elif not annuaire[v][1] and parti:
                annuaire[v] = (annuaire[v][0], parti)
    return annuaire


# ---------------------------------------------------------------- lecture du résumé
def _chiffres(resume, annuaire):
    """Scores lisibles dans le résumé : [(nom, parti, min, max, note)].
    Un segment n'est retenu que s'il a la forme exacte « Nom 32,5 » ou
    « Nom 31 à 35,5 » et que le nom est celui d'un candidat connu."""
    if re.search(r"non repris", resume or "", re.I):
        return []
    trouves, vus = [], set()
    for segment in _espaces(resume).split(" · "):
        m = SEGMENT.match(segment.strip())
        if not m:
            continue
        connu = annuaire.get(_n(m["nom"]))
        a, b = _nombre(m["a"]), _nombre(m["b"]) if m["b"] else None
        if not connu or a is None:
            continue
        b = a if b is None else b
        if not (0 <= a <= b <= 70) or connu[0] in vus:
            continue
        vus.add(connu[0])
        trouves.append({"nom": connu[0], "parti": connu[1], "min": a, "max": b, "note": (m["note"] or "").strip()})
    return trouves


NON_COMPARABLE = re.compile(r"interdit de comparer|pas comparables?|non comparables?|ne sont pas comparables", re.I)


def _sans_chiffres(resume):
    """Résumé privé de ses segments chiffrés « Nom 32 », pour un sondage dont les
    mentions légales sont incomplètes : ses chiffres ne doivent pas être publiés."""
    garde = [s for s in _espaces(resume).split(" · ") if not SEGMENT.match(s.strip())]
    return " · ".join(garde)


def _hypothese_complete(chiffres):
    """Une seule hypothèse, entièrement citée : scores simples dont le total vaut 100."""
    if len(chiffres) < 5 or any(c["min"] != c["max"] for c in chiffres):
        return False
    return abs(sum(c["min"] for c in chiffres) - 100) <= 0.5


# ---------------------------------------------------------------- assemblage
def charger(noms_connus=()):
    """Renvoie un dictionnaire prêt pour la page, ou None si rien d'exploitable.

    Les sondages sont un bloc facultatif : une source illisible ne doit jamais
    empêcher la mise à jour du reste du site.
    """
    try:
        return assembler(_telecharger(), noms_connus)
    except Exception as e:
        print(f"[sondages] source illisible ({e.__class__.__name__}: {e}), bloc non affiché")
        return None


def assembler(donnees, noms_connus=()):
    liste_brute, reference_brute = donnees.get("liste") or [], donnees.get("reference") or []
    annuaire = _annuaire(reference_brute, donnees.get("evolution") or [], noms_connus)

    liste = []
    for l in liste_brute:
        date, institut = _date(l.get("date_publication_iso")), l.get("institut", "")
        if not (date and institut):
            continue
        resume = _espaces(l.get("principaux_enseignements"))
        t = TERRAIN.search(resume)
        terrain, echantillon = (t["terrain"].strip(), t["echantillon"].strip()) if t else ("", "")
        n = _effectif(echantillon)
        p = {"date": date, "institut": institut, "commanditaire": l.get("commanditaire", ""),
             "numero": l.get("numero_notice", ""), "nb_hypotheses": l.get("nb_hypotheses_1er_tour", ""),
             "reference": _n(l.get("vague_de_reference")) == "oui", "resume": resume,
             "lien": _lien(l.get("url_source")), "terrain": terrain, "echantillon": echantillon, "n": n,
             "marge_max": marge(50, n) if n else None, "chiffres": [],
             "comparable": not NON_COMPARABLE.search(resume)}
        # Les chiffres d'un sondage ne sont repris, même dans le résumé, que si toutes
        # ses mentions légales sont connues
        p["mentions_completes"] = bool(p["commanditaire"] and terrain and n and p["lien"])
        if p["mentions_completes"]:
            p["chiffres"] = _chiffres(resume, annuaire)
        else:
            p["resume"] = _sans_chiffres(resume)
        liste.append(p)
    liste.sort(key=lambda p: (p["date"], p["institut"]), reverse=True)

    reference = _reference(liste, reference_brute)
    duels = _duels(donnees.get("duels") or [], liste, annuaire)
    fourchettes, periode = _fourchettes(liste)
    if not (liste or reference or duels):
        return None
    print(f"[sondages] {len(liste)} sondages, référence {'oui' if reference else 'non'}, "
          f"{len(duels)} duels, {len(fourchettes)} candidats en fourchette")
    return {"liste": liste, "reference": reference, "duels": duels, "fourchettes": fourchettes,
            "periode": periode, "source": PAGE}


def _reference(liste, lignes):
    """Vague de référence : première hypothèse citée dans le résumé, vérifiée
    chiffre par chiffre contre le tableau structuré du même sondage."""
    p = next((x for x in liste if x["reference"]), None)
    if not p or not _hypothese_complete(p["chiffres"]):
        return None
    lignes = [l for l in lignes if l.get("numero_notice") == p["numero"] and p["numero"]]
    tableau = {l.get("candidat"): _nombre(l.get("intentions_vote_pct")) for l in lignes}
    if not lignes or any(tableau.get(c["nom"]) != c["min"] for c in p["chiffres"]):
        print("[sondages] vague de référence écartée : le résumé et le tableau ne concordent pas")
        return None
    premiere = lignes[0]
    n = _effectif(premiere.get("echantillon")) or p["n"]
    if not n:
        return None
    candidats = [{**c, "score": c["min"], "marge": marge(c["min"], n)} for c in sorted(p["chiffres"], key=lambda c: -c["min"])]
    hyp = next((c["note"] for c in p["chiffres"] if c["note"]), "")
    return {**p, "candidats": candidats, "hypothese": hyp, "n": n,
            "terrain_complet": premiere.get("terrain") or p["terrain"],
            "echantillon_complet": premiere.get("echantillon") or p["echantillon"],
            "lien": _lien(premiere.get("url_source")) or p["lien"], "marge_max": marge(50, n)}


def _duels(lignes, liste, annuaire):
    """Duels de second tour, rattachés au sondage de la liste qui en donne les
    mentions légales (même numéro de notice) ; sans elles, le duel n'est pas affiché."""
    par_numero = {p["numero"]: p for p in liste if p["numero"] and p["terrain"] and p["n"] and p["commanditaire"]}

    def nom(x):  # « M. Le Pen » -> « Marine Le Pen » : nom de famille d'abord, forme abrégée en dernier
        for v in sorted(_variantes(x) - {_n(x)}, key=len) + [_n(x)]:
            if v in annuaire:
                return annuaire[v][0]
        return x
    duels = []
    for l in lignes:
        p = par_numero.get(l.get("numero_notice", ""))
        a, b = _nombre(l.get("score_a_pct")), _nombre(l.get("score_b_pct"))
        date, lien = _date(l.get("date_publication_iso")), _lien(l.get("url_source"))
        if not p or None in (a, b) or not (date and lien and l.get("institut") and l.get("candidat_a") and l.get("candidat_b")):
            continue
        if not (0 <= a <= 100 and 0 <= b <= 100):
            continue
        if abs(a + b - 100) > 0.5:
            continue
        if b > a:
            a, b = b, a
            l = {**l, "candidat_a": l["candidat_b"], "candidat_b": l["candidat_a"]}
        duels.append({"a": nom(l["candidat_a"]), "score_a": a, "b": nom(l["candidat_b"]), "score_b": b,
                      "institut": l["institut"], "commanditaire": l.get("commanditaire") or p["commanditaire"],
                      "date": date, "numero": l.get("numero_notice", ""), "lien": lien, "terrain": p["terrain"],
                      "echantillon": p["echantillon"], "n": p["n"], "marge_max": p["marge_max"]})
    duels.sort(key=lambda d: (d["date"], d["score_a"]), reverse=True)
    return duels


def _fourchettes(liste):
    """Score le plus bas et le plus haut de chaque candidat, sur les sondages des
    30 jours précédant le plus récent dont les chiffres ont pu être repris."""
    avec = [p for p in liste if p["chiffres"] and p["comparable"]]
    if not avec:
        return [], None
    dernier = max(p["date"] for p in avec)
    recents = [p for p in avec if p["date"] >= dernier - timedelta(days=JOURS_FOURCHETTE)]
    par_nom = {}
    for p in recents:
        for c in p["chiffres"]:
            f = par_nom.setdefault(c["nom"], {"nom": c["nom"], "parti": c["parti"], "min": c["min"], "max": c["max"], "sondages": set()})
            f["min"], f["max"] = min(f["min"], c["min"]), max(f["max"], c["max"])
            f["sondages"].add((p["institut"], p["date"]))
    fourchettes = [{k: v for k, v in f.items() if k != "sondages"} | {"nb": len(f["sondages"])} for f in par_nom.values()]
    fourchettes = [f for f in fourchettes if f["nb"] >= 2]
    fourchettes.sort(key=lambda f: (-(f["min"] + f["max"]), f["nom"]))
    periode = {"debut": min(p["date"] for p in recents), "fin": dernier, "nb": len(recents),
               "instituts": sorted({p["institut"] for p in recents})}
    return fourchettes, periode
