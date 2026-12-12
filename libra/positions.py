"""Comparateur « Qui propose quoi » : la position de chaque candidat, thème par thème.

Source : fichier « positions-candidats-par-theme.csv » du jeu de données ouvert
« Présidentielle 2027 : sondages, candidatures et projection départementale »
(association Repère 2027, data.gouv.fr, Licence Ouverte 2.0). Chaque position y
est datée et sourcée ; quand un candidat n'a rien publié sur un thème, la source
le dit et indique ce qui a été cherché. Libra reprend ces textes sans les réécrire.
"""

import re

from . import config
from .sondages import PAGE, RESSOURCE, _adresses, _lien, _lignes, _n, _texte

TITRE = "positions-candidats-par-theme.csv"
IDENT = "5aa253c8-1f8e-4c0b-9edf-82198eeba59c"
MAX_SOURCES = 4


def _famille(nom):
    """Clé de tri par nom de famille, comme la liste des candidatures."""
    return _n(nom.split(" ", 1)[1] if " " in nom else nom)


def charger():
    """Renvoie {"themes": [...], "par_candidat": {nom: [...]}, "source": ...} ou None."""
    try:
        adresse = _adresses().get(TITRE) or RESSOURCE + IDENT
        return assembler(_lignes(_texte(adresse, config.DOSSIER_DATA / "positions.csv")))
    except Exception as e:
        print(f"[positions] source illisible ({e.__class__.__name__}: {e}), comparateur non affiché")
        return None


def assembler(lignes):
    themes, par_candidat = {}, {}
    for l in lignes:
        nom, theme, resume = l.get("candidat", ""), l.get("theme", ""), l.get("resume", "")
        if not (nom and theme and resume):
            continue
        sources = [u for u in (_lien(x) for x in re.split(r"\s*\|\s*", l.get("sources", ""))) if u]
        ident = _n(l.get("theme_id") or theme)
        p = {
            "candidat": nom, "theme_id": ident, "parti": l.get("parti", ""), "theme": theme,
            "etablie": _n(l.get("position_etablie")) == "oui",
            "resume": resume, "detail": l.get("detail", ""),
            "date": l.get("date_position", ""), "note": l.get("note_de_datation", ""),
            "citation": l.get("citation", ""),
            "sources": sources[:MAX_SOURCES],
            "premiere_main": _lien(l.get("source_premiere_main_a_consulter")),
            "repere": _lien(l.get("url_repere2027")),
        }
        themes.setdefault(ident, {"id": ident, "nom": theme, "positions": []})["positions"].append(p)
        par_candidat.setdefault(nom, []).append(p)
    if not themes:
        return None
    for t in themes.values():
        t["positions"].sort(key=lambda p: _famille(p["candidat"]))
        t["nb_etablies"] = sum(p["etablie"] for p in t["positions"])
    candidats = sorted(par_candidat, key=_famille)
    # Face-à-face : {candidat: {thème: [résumé, position établie, date]}} pour le comparateur côte à côte
    faf = {nom: {p["theme_id"]: [p["resume"], p["etablie"], p["date"]] for p in ps} for nom, ps in par_candidat.items()}
    print(f"[positions] {len(themes)} thèmes, {len(candidats)} candidats")
    return {"themes": list(themes.values()), "par_candidat": par_candidat, "candidats": candidats, "faf": faf,
            "themes_faf": [[t["id"], t["nom"]] for t in themes.values()],
            "source": PAGE}
