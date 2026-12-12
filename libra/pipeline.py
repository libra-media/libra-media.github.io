"""Chaîne complète : collecte → localisation → sujets → résumés → peines → site.

Usage :
    python -m libra.pipeline              # tout faire
    python -m libra.pipeline --sans-ia    # sans résumés (utile pour tester)
    python -m libra.pipeline --sans-collecte   # régénérer le site avec les données déjà stockées
"""

import argparse
import json
from datetime import datetime, timedelta, timezone

from .collecte import charger_articles, collecter
from .config import DOSSIER_DATA, HEURES_SUJETS
from .localisation import Localisateur
from .peines import detecter, extraire_peine
from .regroupement import regrouper
from .resume import resumer
from .site import generer


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--sans-ia", action="store_true")
    p.add_argument("--sans-collecte", action="store_true")
    p.add_argument("--max-resumes", type=int, default=45)
    args = p.parse_args(argv)

    if args.sans_collecte:
        rapport_f = DOSSIER_DATA / "rapport_flux.json"
        rapport = json.loads(rapport_f.read_text(encoding="utf-8"))["sources"] if rapport_f.exists() else []
    else:
        rapport = collecter()

    articles = charger_articles()
    loc = Localisateur()
    for a in articles:
        a["loc"] = loc.localiser(a)

    limite = (datetime.now(timezone.utc) - timedelta(hours=HEURES_SUJETS)).isoformat()
    # Titres cassés envoyés par certains flux (« $content.TitleNoTags », « {{ titre }} »...)
    recents = [a for a in articles if a["date"] >= limite and "$content" not in a["titre"] and "{{" not in a["titre"]]
    # Type de chaque média (national, régional, étranger...) : l'IA en tient compte pour comparer les traitements
    from .config import TYPES_MEDIA, charger_medias
    if not args.sans_collecte:
        from .icones import recuperer
        recuperer(charger_medias())
    types = {m["nom"]: TYPES_MEDIA.get(m.get("type", "national"), "") for m in charger_medias()}
    # Propriétaire final : des médias d'un même groupe reprennent souvent la même dépêche,
    # ils ne comptent pas comme des confirmations indépendantes d'un fait
    from .proprietaires import charger as charger_proprietaires, proprietaire
    table_prop = charger_proprietaires()
    groupes = {m["nom"]: proprietaire(m["nom"], table_prop) or m.get("proprietaire") or "" for m in charger_medias()}
    for a in recents:
        a["type_media"] = types.get(a["media"], "")
        a["groupe"] = groupes.get(a["media"], "")
    sujets = regrouper(recents)
    print(f"[sujets] {len(recents)} articles récents regroupés en {len(sujets)} sujets")

    if not args.sans_ia:
        resumer(sujets, maximum=args.max_resumes)

    peine_par_sujet, peines_prononcees = {}, {}
    for s in sujets:
        inf = detecter(s)
        if inf:
            peine_par_sujet[s["id"]] = inf
            p = extraire_peine(s)
            if p:
                peines_prononcees[s["id"]] = p

    # Pour les pages régions, on montre 7 jours d'articles
    semaine = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    generer(sujets, [a for a in articles if a["date"] >= semaine], rapport, peine_par_sujet, communes=loc.communes,
           tous_articles=articles,
            peines_prononcees=peines_prononcees)


if __name__ == "__main__":
    main()
