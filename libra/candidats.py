"""Liste des candidats à la présidentielle 2027.

Source : jeu de données « Candidatures à l'élection présidentielle 2027 — statuts
sourcés » publié sur data.gouv.fr par 2027etmoi. Chaque candidature y est liée à
un article de presse daté. On le télécharge à chaque mise à jour, avec une copie
locale en secours. Les faits judiciaires, eux, viennent de config/elections.yaml
(vérifiés à la main, même grille pour tous).
"""

import json
import re
import unicodedata

import requests

from .config import DOSSIER_DATA, charger_yaml

URL = "https://www.data.gouv.fr/api/1/datasets/r/06237c53-76bd-4224-9805-418e125f0493"
PAGE = "https://www.data.gouv.fr/datasets/candidatures-a-lelection-presidentielle-2027-statuts-sources"
CACHE = DOSSIER_DATA / "candidats.json"
# Noms de famille trop courants pour chercher les articles avec le seul nom
NOMS_AMBIGUS = {"philippe", "bertrand", "mathieu", "legendre", "durif", "markovic", "roussel", "dubuisson", "becht", "egger"}  # noms de famille trop courants : seul le nom complet compte


def _norm(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")


def _url_sure(u):
    """Garde un lien seulement s'il commence par http:// ou https://.

    Les liens viennent d'un jeu de données extérieur : un lien « javascript: »
    s'exécuterait sur le site au clic.
    """
    u = u.strip() if isinstance(u, str) else ""
    return u if u.lower().startswith(("https://", "http://")) else None


def telecharger():
    try:
        r = requests.get(URL, timeout=30, headers={"User-Agent": "LibraMediaBot/1.0"})
        r.raise_for_status()
        donnees = r.json()
        DOSSIER_DATA.mkdir(exist_ok=True)
        CACHE.write_text(json.dumps(donnees, ensure_ascii=False), encoding="utf-8")
        return donnees
    except Exception as e:
        print(f"[candidats] téléchargement impossible ({e.__class__.__name__}), copie locale utilisée")
        return json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}


def charger(donnees=None):
    """Renvoie (candidats déclarés triés par nom de famille, date de mise à jour)."""
    donnees = donnees if donnees is not None else telecharger()
    faits = {c.get("id") or c["nom"]: c for c in (charger_yaml("elections.yaml") or {}).get("candidats") or []}
    resultat = []
    for c in donnees.get("candidats", []):
        if c.get("statut") != "declare":
            continue
        nom = c["nom"]
        famille = nom.split(" ", 1)[1] if " " in nom else nom
        mots = [nom] + ([famille] if _norm(famille) not in NOMS_AMBIGUS and len(famille) > 3 else [])
        manuel = faits.get(c.get("id")) or faits.get(nom) or {}
        resultat.append({
            "id": c.get("id") or nom,
            "nom": nom,
            "parti": c.get("parti", ""),
            "statut_detail": c.get("statut_detail", ""),
            "source_statut": _url_sure((c.get("source") or {}).get("url")),
            "source_titre": (c.get("source") or {}).get("titre"),
            "propositions": c.get("propositions") or [],
            "programme": _url_sure((c.get("liens") or {}).get("programme")),
            "site": _url_sure((c.get("liens") or {}).get("campagne")),
            "verifie_le": c.get("verifie_le"),
            "mots_cles": manuel.get("mots_cles") or mots,
            "faits": manuel.get("faits") or [],
            "tri": _norm(famille),
        })
    resultat.sort(key=lambda c: c["tri"])
    return resultat, donnees.get("mise_a_jour")
