"""Frise de la campagne présidentielle 2027 : les étapes datées, passées et à venir.

Source : fichier « calendrier-presidentielle-2027.csv » du jeu de données ouvert
de l'association Repère 2027 (data.gouv.fr, Licence Ouverte 2.0). Seuls les
événements à date précise sont repris, et « passé » ou « à venir » est recalculé
à chaque mise à jour d'après la date du jour : le statut écrit dans le fichier
peut avoir vieilli entre deux publications de la source.
"""

from datetime import datetime

from . import config
from .sondages import PAGE, PARIS, RESSOURCE, _adresses, _date, _lignes, _n, _texte

TITRE = "calendrier-presidentielle-2027.csv"
IDENT = "02ff5003-6582-4b59-924f-971433037800"


def charger(aujourd_hui=None):
    try:
        adresse = _adresses().get(TITRE) or RESSOURCE + IDENT
        return assembler(_lignes(_texte(adresse, config.DOSSIER_DATA / "calendrier.csv")), aujourd_hui)
    except Exception as e:
        print(f"[calendrier] source illisible ({e.__class__.__name__}: {e}), frise non affichée")
        return None


def assembler(lignes, aujourd_hui=None):
    jour = aujourd_hui or datetime.now(PARIS).date()
    evenements = []
    for l in lignes:
        date, titre = _date(l.get("date_iso")), l.get("evenement", "").strip()
        if not (date and titre):
            continue
        evenements.append({"date": date, "titre": titre[:1] + titre[1:].lower() if titre.isupper() else titre,
                           "description": l.get("description", "").strip(),
                           "majeur": _n(l.get("echeance_majeure")) == "oui", "passe": date < jour})
    if not evenements:
        return None
    evenements.sort(key=lambda e: e["date"])
    a_venir = [e for e in evenements if not e["passe"]]
    passes = [e for e in evenements if e["passe"]][::-1]
    return {"a_venir": a_venir, "passes": passes, "source": PAGE}
