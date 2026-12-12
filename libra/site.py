"""Génère le site statique (dossier public/) à partir des données."""

import hashlib
import json
import os
import re
import shutil
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from jinja2 import Environment, FileSystemLoader, select_autoescape

from .config import (JOURS_CONSERVATION, DOSSIER_SITE, DOSSIER_STATIC, DOSSIER_TEMPLATES, NOM_SITE, REGIONS, SIGNALER, SLOGAN, TYPES_MEDIA,
                     charger_medias, charger_yaml)
from .peines import contexte, tableau

PARIS = ZoneInfo("Europe/Paris")
MOIS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]
JOURS_RECHERCHE = 3

CATEGORIES_FAITS = {
    "condamnation_definitive": "Condamnation définitive",
    "condamnation_non_definitive": "Condamnation non définitive (appel ou pourvoi en cours)",
    "mise_en_examen": "Mise en examen",
    "enquete": "Enquête ou information judiciaire en cours",
    "accusation": "Accusations, polémiques et rapports (sans procédure judiciaire)",
}


def _date_fr(iso):
    d = datetime.fromisoformat(iso).astimezone(PARIS) if "T" in iso else datetime.fromisoformat(iso)
    if "T" not in iso:
        return f"{d.day} {MOIS[d.month-1]} {d.year}"
    return f"{d.day} {MOIS[d.month-1]} à {d:%H:%M}"


def _slug(s):
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _images():
    conf = charger_yaml("images.yaml") or {}
    base = conf.get("base", "")
    return {k: {**v, "url": base + v["id"]} for k, v in (conf.get("images") or {}).items()}


def _img(images, cle, largeur=1200, hauteur=None):
    im = images.get(cle) or images.get("autre") or {}
    if not im:
        return ""
    taille = f"&w={largeur}" + (f"&h={hauteur}" if hauteur else "")
    return f"{im['url']}?auto=format&fit=crop&q=70{taille}"


def _env():
    env = Environment(loader=FileSystemLoader(DOSSIER_TEMPLATES), autoescape=select_autoescape(["html"]))
    images = _images()
    env.globals["IMAGES"] = images
    env.globals["img"] = lambda cle, l=1200, h=None: _img(images, cle, l, h)
    # Version des fichiers statiques tirée de leur contenu : un changement force le rechargement chez les lecteurs
    env.globals["VERSION"] = {f: hashlib.sha1((DOSSIER_STATIC / f).read_bytes()).hexdigest()[:8]
                              for f in ("style.css", "app.js") if (DOSSIER_STATIC / f).exists()}
    env.filters["date_fr"] = _date_fr
    env.filters["slug"] = _slug
    env.filters["domaine"] = lambda u: re.sub(r"^www\.", "", urlparse(u).netloc) or u
    env.filters["nombre_fr"] = lambda x: f"{x:g}".replace(".", ",") if isinstance(x, (int, float)) else x
    env.globals.update(DEMO=bool(os.environ.get("LIBRA_DEMO")), RUBRIQUES=(charger_yaml("rubriques.yaml") or {}).get("rubriques", {}), NOM_SITE=NOM_SITE, SLOGAN=SLOGAN, SIGNALER=SIGNALER, REGIONS=REGIONS, TYPES_MEDIA=TYPES_MEDIA,
                       CATEGORIES_FAITS=CATEGORIES_FAITS)
    return env


def _ecrire_json(chemin, donnees):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    chemin.write_text(json.dumps(donnees, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def _region_majoritaire(sujet):
    # Seuls les articles où une commune est vraiment citée comptent : un sujet national repris
    # par un journal régional ne devient pas « régional » pour autant.
    regions = Counter(a["loc"]["region"] for a in sujet["articles"]
                      if a.get("loc") and a["loc"].get("commune") and a["loc"].get("region") in REGIONS)
    if not regions:
        return None
    region, n = regions.most_common(1)[0]
    return region if n >= max(1, len(sujet["articles"]) // 2) else None


def _norm(t):
    return "".join(c for c in unicodedata.normalize("NFD", t.lower()) if unicodedata.category(c) != "Mn")


def _rubrique(sujet, rubriques):
    """Rubrique donnée par l'IA, sauf si les mots-clés la contredisent nettement (une autre rubrique
    au moins deux fois plus citée, et largement) ; sans IA, les mots-clés seuls (titre compté triple, mots entiers)."""
    ia = _norm(((sujet.get("synthese") or {}).get("rubrique") or "")).strip(" .")
    titres = " " + _norm(" ".join(a["titre"] for a in sujet["articles"][:8])) + " "
    extraits = " " + _norm(" ".join(a.get("extrait", "") for a in sujet["articles"][:8])) + " "
    scores = {}
    for cle, r in rubriques.items():
        n = 0
        for m in r["mots"]:
            motif = r"\b" + re.escape(_norm(str(m))) + r"(s|x|es)?\b"
            n += 3 * len(re.findall(motif, titres)) + len(re.findall(motif, extraits))
        scores[cle] = n
    meilleure = max(scores, key=scores.get) if scores else None
    if ia in rubriques:
        # ex. une explosion d'usine en Serbie classée « économie » par l'IA : les mots-clés disent international
        if meilleure and meilleure != ia and scores[meilleure] >= 9 and scores[meilleure] >= 2 * scores.get(ia, 0):
            return meilleure
        return ia
    return meilleure if meilleure and scores[meilleure] >= 2 else "autre"


def _en_bref(s):
    """Résumé sans IA d'un sujet pas encore résumé : qui en parle, depuis quand, et le titre le plus
    représentatif (celui qui partage le plus de mots avec les autres titres)."""
    articles = s.get("articles") or []
    if not articles:
        return None
    mots = [set(m for m in re.findall(r"\w{4,}", _norm(a["titre"]))) for a in articles]
    def centralite(i):
        return sum(len(mots[i] & mots[j]) for j in range(len(articles)) if j != i)
    rep = articles[max(range(len(articles)), key=centralite)] if len(articles) > 1 else articles[0]
    dates = sorted(a["date"] for a in articles if a.get("date"))
    familles = Counter(a.get("type_media") or "Autre" for a in articles)
    return {"titre": rep["titre"], "media": rep["media"], "debut": dates[0] if dates else None,
            "familles": familles.most_common(), "nb_titres": len({a["titre"] for a in articles})}


def _carte(s):
    syn = s.get("synthese") or {}
    return {"id": s["id"], "titre": syn.get("titre") or s["titre"], "resume": (syn.get("resume") or "")[:280],
            "nb": s["nb_medias"], "n": len(s["articles"]), "date": s["date"], "medias": s["medias"][:6],
            "justice": bool(s.get("peine")), "rubrique": s.get("rubrique", "autre")}


def _article_compact(a):
    loc = a.get("loc") or {}
    return [a["titre"], a["lien"], a["media"], a["date"][:16], loc.get("commune", ""), loc.get("departement", ""),
            loc.get("lat"), loc.get("lon")]


def _cite(article, mots):
    texte = f" {article['titre']} {article.get('extrait', '')} "
    return any(re.search(r"\b" + re.escape(m) + r"\b", texte) for m in mots)


def generer(sujets, articles, rapport, peine_par_sujet, communes=None, peines_prononcees=None, tous_articles=None):
    peines_prononcees = peines_prononcees or {}
    env = _env()
    if DOSSIER_SITE.exists():
        shutil.rmtree(DOSSIER_SITE)
    for d in ("sujet", "region", "candidat", "newsletter", "donnees/region", "donnees/dep"):
        (DOSSIER_SITE / d).mkdir(parents=True, exist_ok=True)
    shutil.copytree(DOSSIER_STATIC, DOSSIER_SITE / "static")
    # iOS cherche aussi l'icône à la racine du site
    shutil.copy(DOSSIER_STATIC / "icone-180.png", DOSSIER_SITE / "apple-touch-icon.png")
    # Service worker à la racine : il ne couvre que les pages de son dossier et en dessous
    shutil.copy(DOSSIER_STATIC / "sw.js", DOSSIER_SITE / "sw.js")
    from .icones import DOSSIER as DOSSIER_ICONES, existante
    if DOSSIER_ICONES.exists():
        shutil.copytree(DOSSIER_ICONES, DOSSIER_SITE / "static" / "icones")
    env.globals["icone"] = lambda nom: existante(nom)

    medias = charger_medias()
    reglages = charger_yaml("site.yaml") or {}
    url = (reglages.get("site_url") or "").strip()
    env.globals["SITE_URL"] = url.rstrip("/") + "/" if url.startswith("https://") else ""
    elections = charger_yaml("elections.yaml") or {}
    rubriques = (charger_yaml("rubriques.yaml") or {}).get("rubriques", {})
    type_media = {m["nom"]: m.get("type", "national") for m in medias}
    from .proprietaires import PAGE as SOURCE_PROPRIETAIRES, charger as charger_proprietaires, proprietaire
    table_prop = charger_proprietaires()
    # Jeu de données d'abord ; à défaut, le propriétaire indiqué dans config/medias.yaml (médias étrangers surtout)
    proprio = {m["nom"]: proprietaire(m["nom"], table_prop) or m.get("proprietaire") for m in medias}
    for m in medias:
        m["proprietaire"] = proprio[m["nom"]]
    actifs = {r["media"] for r in rapport if r.get("articles")}
    nationaux_actifs = sorted(m["nom"] for m in medias
                              if m.get("type") in ("national", "public", "pure_player") and not m.get("region")
                              and m["nom"] in actifs)
    peines = tableau()
    peines_index = {p["id"]: p for p in peines}
    commun = {"maj": datetime.now(timezone.utc).isoformat(), "base": ""}
    sous = {**commun, "base": "../"}

    for s in sujets:
        s["couverture"] = [{"type": TYPES_MEDIA.get(t, t), "n": n}
                           for t, n in Counter(type_media.get(m, "national") for m in s["medias"]).most_common()]
        s["region"] = _region_majoritaire(s)
        for a in s["articles"]:
            a["type_media"] = TYPES_MEDIA.get(type_media.get(a["media"], "national"), "Autre")
            a["proprietaire"] = proprio.get(a["media"])
        props = [proprio.get(m) for m in s["medias"] if proprio.get(m)]
        s["nb_proprietaires"] = len(set(props))
        s["nb_medias_prop"] = len(props)
        div = _norm(((s.get("synthese") or {}).get("divergences") or "")).strip(" .")
        s["divergent"] = bool(div) and not div.startswith("aucune")
        s["nb_nationaux"] = sum(1 for m in s["medias"] if type_media.get(m) not in ("regional", "international"))
        s["nb_internationaux"] = sum(1 for m in s["medias"] if type_media.get(m) == "international")
        s["nb_regionaux"] = sum(1 for m in s["medias"] if type_media.get(m) == "regional")
        s["rubrique"] = _rubrique(s, rubriques)
        # Angle mort : sujet traité par plusieurs sources mais presque pas par les grands médias français
        # (un fait divers local que la presse nationale ne reprend pas n'est pas un angle mort)
        # Les journaux d'un même groupe publient souvent le même article : on compte les titres différents
        s["nb_titres"] = len({_norm(a["titre"])[:80] for a in s["articles"]})
        s["angle_mort"] = s["nb_medias"] >= 3 and s["nb_titres"] >= 3 and s["nb_nationaux"] <= 1 and not s["region"]
        s["absents"] = [m for m in nationaux_actifs if m not in s["medias"]] if s["nb_medias"] >= 3 else []
        s["peine"] = peines_index.get(peine_par_sujet.get(s["id"]))
        s["justice"] = contexte(peine_par_sujet[s["id"]], peines_prononcees.get(s["id"])) if s["id"] in peine_par_sujet else None
        # Garde-fou : une peine supérieure au maximum légal veut dire que l'infraction a été mal reconnue
        j = s["justice"]
        if j and j.get("prononcee") and j["fr"].get("annees") and j["prononcee"]["annees"] > j["fr"]["annees"]:
            s["peine"], s["justice"] = None, None

    # National : sujets repris par au moins 2 médias non régionaux, ou sans ancrage régional
    nationaux = [s for s in sujets if s["nb_medias"] >= 2 and (s["nb_nationaux"] >= 2 or not s["region"])][:40]
    angles_morts = [s for s in sujets if s["angle_mort"]][:40]
    # Rubriques : les sujets repris par au moins 2 médias, rangés par thème
    par_rubrique = {cle: [s for s in sujets if s["nb_medias"] >= 2 and s["rubrique"] == cle][:30] for cle in rubriques}
    (DOSSIER_SITE / "rubrique").mkdir(exist_ok=True)
    for cle, liste in par_rubrique.items():
        html = env.get_template("rubrique.html").render(**sous, cle=cle, rubrique=rubriques[cle], sujets=liste)
        (DOSSIER_SITE / "rubrique" / f"{cle}.html").write_text(html, encoding="utf-8")
    a_rendre = {s["id"]: s for s in nationaux + angles_morts}
    for liste in par_rubrique.values():
        a_rendre.update({s["id"]: s for s in liste})

    # Niveaux géographiques : international, national (régional, départemental et local sont calculés dans le navigateur)
    def _est_inter(s):
        return s["rubrique"] == "international" or 2 * s["nb_internationaux"] >= s["nb_medias"]
    internationaux = [s for s in sujets if s["nb_medias"] >= 2 and _est_inter(s)][:60]
    nationaux_purs = [s for s in sujets if s["nb_medias"] >= 2 and not _est_inter(s)
                      and (s["nb_nationaux"] >= 2 or not s["region"])][:80]
    a_rendre.update({s["id"]: s for s in internationaux + nationaux_purs})

    def _par_rub(liste):
        groupes = defaultdict(list)
        for s in liste:
            groupes[s["rubrique"]].append(s)
        ordre = [c for c in rubriques if c in groupes] + (["autre"] if "autre" in groupes else [])
        return [(c, groupes[c]) for c in ordre]
    deps_noms = {}
    for a in articles:
        loc = a.get("loc") or {}
        if loc.get("departement"):
            deps_noms[loc["departement"]] = loc.get("nom_departement", "")
    departements = sorted(deps_noms.items())
    niveaux = {
        "international.html": ("niveau-liste.html", {"niveau": "international", "niveau_nom": "International",
            "niveau_texte": "Ce qui se passe dans le monde, vu par les médias français et étrangers.",
            "sujets": internationaux, "par_rub": []}),
        "national.html": ("niveau-liste.html", {"niveau": "national", "niveau_nom": "National",
            "niveau_texte": "Les sujets français repris par plusieurs médias nationaux, classés par nombre de médias.",
            "sujets": nationaux_purs, "par_rub": _par_rub(nationaux_purs[8:])}),
        "regional.html": ("niveau-proche.html", {"niveau": "regional", "niveau_nom": "Régional",
            "niveau_texte": "Les sujets de votre région repris par plusieurs médias.", "departements": departements, "deps_dict": deps_noms}),
        "departemental.html": ("niveau-proche.html", {"niveau": "departemental", "niveau_nom": "Départemental",
            "niveau_texte": "Tous les articles qui citent une commune du département, sur 7 jours, rangés par commune.",
            "departements": departements, "deps_dict": deps_noms}),
        "local.html": ("niveau-proche.html", {"niveau": "local", "niveau_nom": "Local",
            "niveau_texte": "Les articles qui citent votre commune ou une commune à moins de 15 km.",
            "departements": departements, "deps_dict": deps_noms}),
    }
    for fichier, (gabarit, ctx) in niveaux.items():
        (DOSSIER_SITE / fichier).write_text(env.get_template(gabarit).render(**commun, **ctx), encoding="utf-8")

    par_region = defaultdict(list)
    for s in sujets:
        if s["region"]:
            par_region[s["region"]].append(s)

    articles_tries = sorted(articles, key=lambda a: a["date"], reverse=True)
    articles_region = defaultdict(lambda: defaultdict(list))
    par_dep = defaultdict(list)
    for a in articles_tries:
        loc = a.get("loc")
        if loc and loc.get("region"):
            dep = f"{loc['departement']} {loc['nom_departement']}".strip() or "Toute la région"
            articles_region[loc["region"]][dep].append(a)
            if loc.get("departement"):
                par_dep[loc["departement"]].append(_article_compact(a))

    # Données chargées par le navigateur (section « Près de chez moi » et recherche)
    for dep, liste in par_dep.items():
        _ecrire_json(DOSSIER_SITE / "donnees" / "dep" / f"{dep}.json", liste[:1500])
    # Recherche sur toute la durée de conservation, en trois tranches : le navigateur charge d'abord
    # les 3 derniers jours, puis le reste seulement si le lecteur le demande (pages légères sur mobile)
    maintenant = datetime.now(timezone.utc)
    tous = sorted(tous_articles or articles, key=lambda a: a["date"], reverse=True)
    bornes = [(0, 3), (3, 10), (10, JOURS_CONSERVATION)]
    for n, (debut, fin) in enumerate(bornes, 1):
        haut = (maintenant - timedelta(days=debut)).isoformat()
        bas = (maintenant - timedelta(days=fin)).isoformat()
        _ecrire_json(DOSSIER_SITE / "donnees" / f"recherche-{n}.json",
                     [_article_compact(a)[:6] for a in tous if bas <= a["date"] < haut or (n == 1 and a["date"] >= haut)])
    if communes:
        _ecrire_json(DOSSIER_SITE / "donnees" / "communes.json",
                     [[c["nom"], c["codeDepartement"], c["codeRegion"], c.get("lat"), c.get("lon")]
                      for c in sorted(communes, key=lambda c: -(c.get("population") or 0))])

    resume_regions = []
    for code, (nom, slug) in REGIONS.items():
        sujets_r = par_region.get(code, [])[:30]
        for s in sujets_r:
            a_rendre[s["id"]] = s
        _ecrire_json(DOSSIER_SITE / "donnees" / "region" / f"{code}.json", [_carte(s) for s in sujets_r[:15]])
        deps = dict(sorted(articles_region[code].items(), key=lambda kv: (kv[0] == "Toute la région", kv[0])))
        total = sum(len(v) for v in deps.values())
        resume_regions.append({"code": code, "nom": nom, "slug": slug, "nb": total})
        html = env.get_template("region.html").render(**sous, region_nom=nom, region_code=code, sujets=sujets_r,
                                                      departements=deps, total=total)
        (DOSSIER_SITE / "region" / f"{slug}.html").write_text(html, encoding="utf-8")

        # Lettre d'information prête à envoyer pour la région
        lettre = env.get_template("lettre.html").render(**sous, site_url=reglages.get("site_url") or "../", region_nom=nom, nationaux=nationaux[:8],
                                                        regionaux=sujets_r[:8])
        (DOSSIER_SITE / "newsletter" / f"{slug}.html").write_text(lettre, encoding="utf-8")

    # Image de partage (réseaux sociaux) pour les grands sujets : la une d'abord, puis les plus couverts
    from .carrousels import images_partage
    ordre_partage = list({s["id"]: s for s in nationaux + sorted(a_rendre.values(), key=lambda x: -x["nb_medias"])
                          if s["id"] in a_rendre}.values())
    for sid, chemin in images_partage(ordre_partage, DOSSIER_SITE).items():
        a_rendre[sid]["image_partage"] = chemin
    # Pas de page sans issue : chaque sujet propose les suivants (même rubrique d'abord, puis la une)
    par_couverture = sorted(a_rendre.values(), key=lambda x: -x["nb_medias"])
    une_ids = [x["id"] for x in nationaux[:10]]
    for s in a_rendre.values():
        dates = [a["date"] for a in s.get("articles", []) if a.get("date")]
        s["debut"] = min(dates) if dates else s.get("date")
        if not s.get("synthese"):
            s["en_bref"] = _en_bref(s)
        meme = [x for x in par_couverture if x["rubrique"] == s["rubrique"] and x["id"] != s["id"]]
        autres = [a_rendre[i] for i in une_ids if i in a_rendre and i != s["id"]]
        reste = [x for x in par_couverture if x["id"] != s["id"]]
        suivants = list({x["id"]: x for x in meme[:3] + autres + meme[3:] + reste}.values())[:5]
        html = env.get_template("sujet.html").render(**sous, s=s, suivants=suivants)
        (DOSSIER_SITE / "sujet" / f"{s['id']}.html").write_text(html, encoding="utf-8")
    # Carrousels à publier sur les réseaux (page partage.html) : les grands sujets nationaux du moment
    from .carrousels import generer as generer_carrousels
    carrousels = generer_carrousels(nationaux, DOSSIER_SITE, env.globals["SITE_URL"])
    # Sujets cherchables : la recherche propose d'abord la page sujet, avec son résumé, avant les articles bruts
    _ecrire_json(DOSSIER_SITE / "donnees" / "sujets.json",
                 [[c["id"], c["titre"], c["nb"], c["date"], c["resume"][:160]]
                  for c in sorted(sorted((_carte(s) for s in a_rendre.values()), key=lambda c: c["date"], reverse=True),
                                  key=lambda c: -c["nb"])])  # plus de médias d'abord, puis le plus récent

    # Présidentielle : même fiche pour chaque candidat
    candidats = []
    from .candidats import PAGE as SOURCE_CANDIDATS, charger as charger_candidats
    liste_candidats, maj_candidats = charger_candidats()
    from .positions import charger as charger_positions
    from .calendrier import charger as charger_calendrier
    positions = charger_positions()
    from .verifications import SOURCES as SOURCES_VERIF, charger as charger_verifications
    verifications = charger_verifications()
    # Sujets (articles Libra) classés par couverture, pour l'actualité de la campagne et les fiches candidats
    sujets_libra = sorted((s for s in a_rendre.values() if s.get("synthese")), key=lambda s: -s["nb_medias"])
    campagne = {}
    for c in liste_candidats:
        mots = c.get("mots_cles") or [c["nom"]]
        cites = [a for a in articles_tries if _cite(a, mots)]
        ses_sujets = [s for s in sujets_libra if any(_cite(a, mots) for a in s["articles"])]
        for s in ses_sujets:
            campagne.setdefault(s["id"], {"sujet": s, "candidats": []})["candidats"].append({"nom": c["nom"], "slug": _slug(c["nom"])})
        familles = Counter(a.get("type_media") or "Autre" for a in cites)
        faits = defaultdict(list)
        for f in c.get("faits") or []:
            faits[f.get("categorie", "accusation")].append(f)
        fiche = {**c, "slug": _slug(c["nom"]), "articles": cites[:150], "nb_articles": len(cites),
                 "nb_medias": len({a["media"] for a in cites}), "faits_par_categorie": faits,
                 "sujets": ses_sujets[:6], "familles": familles.most_common(),
                 "toutes_verifications": [v for v in verifications if _cite({"titre": v["titre"]}, mots)]}
        fiche["verifications"] = fiche["toutes_verifications"][:6]
        candidats.append(fiche)
        fiche["positions"] = (positions or {}).get("par_candidat", {}).get(c["nom"], [])
        html = env.get_template("candidat.html").render(**sous, c=fiche, election=elections.get("election", {}))
        (DOSSIER_SITE / "candidat" / f"{fiche['slug']}.html").write_text(html, encoding="utf-8")

    from .sondages import charger as charger_sondages, periode_de_silence
    _silence = periode_de_silence()
    _sondages = None if _silence else charger_sondages([c["nom"] for c in liste_candidats])
    if _sondages:  # lien vers la fiche du candidat quand elle existe
        fiches = {c["nom"]: c["slug"] for c in candidats}
        for f in _sondages["fourchettes"] + (_sondages["reference"] or {}).get("candidats", []):
            f["slug"] = fiches.get(f["nom"])
    # Baromètre : qui occupe l'espace médiatique (articles qui citent chaque candidat, 7 jours)
    barometre = sorted(({"nom": c["nom"], "slug": c["slug"], "parti": c.get("parti", ""), "n": c["nb_articles"],
                         "nb_medias": c["nb_medias"], "familles": c["familles"]} for c in candidats if c["nb_articles"]),
                       key=lambda b: -b["n"])
    actu_campagne = sorted(campagne.values(), key=lambda x: -x["sujet"]["nb_medias"])[:9]
    # Vrai ou faux de la campagne : vérifications qui citent un candidat ou parlent de la présidentielle
    cites_cand = {v["lien"]: [c["nom"] for c in candidats if v in c["toutes_verifications"]] for v in verifications}
    verifs_2027 = [{**v, "candidats": cites_cand.get(v["lien"], [])} for v in verifications
                   if cites_cand.get(v["lien"]) or re.search(r"pr[ée]sidentielle|\b2027\b", v["titre"], re.I)]
    # Compte à rebours jusqu'au premier tour (date officielle de config/elections.yaml)
    try:
        jours_scrutin = (datetime.fromisoformat(str((elections.get("election") or {}).get("premier_tour"))).date()
                         - datetime.now(ZoneInfo("Europe/Paris")).date()).days
    except (TypeError, ValueError, AttributeError):
        jours_scrutin = None
    jours_inscription = (datetime(2027, 3, 12).date() - datetime.now(ZoneInfo("Europe/Paris")).date()).days  # date limite officielle
    pages = {
        "angles-morts.html": {"angles_morts": angles_morts},
        "vrai-ou-faux.html": {"verifications": verifications, "sources": SOURCES_VERIF, "verifs_2027": verifs_2027},
        "index.html": {"barometre": barometre[:5], "jours_scrutin": jours_scrutin, "rubriques": rubriques, "nationaux": nationaux, "par_rubrique": par_rubrique, "regions": resume_regions, "nb_articles": len(articles),
                       "nb_sources": len(actifs), "angles_morts": angles_morts, "verifications": verifications[:4]},
        "recherche.html": {},
        "sondages.html": {"s": _sondages, "silence": _silence},
        "partage.html": {"carrousels": carrousels},
        "voter-2027.html": {"jours_inscription": jours_inscription},
        "comparateur.html": {"p": positions, "fiches": {c["nom"]: c["slug"] for c in candidats}},
        "presidentielle-2027.html": {"election": elections.get("election", {}), "candidats": candidats, "calendrier": charger_calendrier(),
                                     "barometre": barometre, "actu_campagne": actu_campagne, "jours_scrutin": jours_scrutin,
                                     "nb_sources": len(actifs),
                                     "maj_candidats": maj_candidats, "source_candidats": SOURCE_CANDIDATS},
        "newsletter.html": {"newsletter_url": reglages.get("newsletter_url") or ""},
        "peines.html": {"peines": peines, "pays": list(peines[0]["cases"]) if peines else []},
        "sources.html": {"medias": medias, "rapport": {r["media"]: r for r in rapport}, "source_proprietaires": SOURCE_PROPRIETAIRES},
        "methode.html": {},
        "credits.html": {},
        "mentions-legales.html": {},
        "confidentialite.html": {},
    }
    for fichier, ctx in pages.items():
        html = env.get_template(fichier).render(**commun, **ctx)
        (DOSSIER_SITE / fichier).write_text(html, encoding="utf-8")

    _sans_liens_externes(DOSSIER_SITE, env.globals["SITE_URL"])
    _plan_du_site(env.globals["SITE_URL"])
    print(f"[site] {len(a_rendre)} pages sujets, {len(REGIONS)} régions, {len(par_dep)} départements, "
          f"{len(candidats)} candidats")


LIEN_EXTERNE = re.compile(r'<a\b([^>]*?)\bhref="(https?://[^"]+)"([^>]*)>(.*?)</a>', re.S | re.I)


def _url_gouv(url):
    """Adresse officielle en .gouv.fr, sans astuce d'écriture qui tromperait le navigateur (« \\ », « @ »)."""
    try:
        p = urlparse(url)
        return (p.scheme == "https" and "\\" not in url and "@" not in p.netloc
                and (p.hostname or "").endswith(".gouv.fr") and p.port in (None, 443))
    except ValueError:
        return False


def _sans_liens_externes(dossier, site_url):
    """Le lecteur reste sur Libra : tout lien vers un autre site devient une citation en texte
    (titre, média, source restent écrits, avec la même mise en forme). Sont gardés : le petit lien
    « source » de chaque article (classe « lien-source », nouvel onglet, pour vérifier),
    les démarches officielles en .gouv.fr (classe « lien-officiel » : s'inscrire, procuration)
    et « Signaler une erreur », moyen de contact et de correction du site."""
    gardes = tuple(x for x in (SIGNALER, site_url) if x)

    def remplacer(m):
        avant, url, apres, texte = m.groups()
        classes = avant + apres
        officiel = re.search(r'\bclass="[^"]*\blien-officiel\b', classes) and _url_gouv(url)
        if url.startswith(gardes) or officiel or re.search(r'\bclass="[^"]*\blien-source\b', classes):
            return m.group(0)
        classe = re.search(r'\bclass="([^"]*)"', avant + apres)
        return f'<span class="cite{(" " + classe.group(1)) if classe else ""}">{texte}</span>'

    for page in Path(dossier).rglob("*.html"):
        html = page.read_text(encoding="utf-8")
        nouveau = LIEN_EXTERNE.sub(remplacer, html)
        if nouveau != html:
            page.write_text(nouveau, encoding="utf-8")


def _plan_du_site(site_url):
    """robots.txt et sitemap.xml (toutes les pages sauf les lettres d'information et la page de partage)."""
    robots = "User-agent: *\nAllow: /\n"
    if site_url:
        from xml.sax.saxutils import escape
        pages = sorted(p.relative_to(DOSSIER_SITE).as_posix() for p in DOSSIER_SITE.rglob("*.html")
                       if p.relative_to(DOSSIER_SITE).parts[0] != "newsletter" and p.name != "partage.html")
        lignes = "".join(f"<url><loc>{escape(site_url + ("" if p == "index.html" else p))}</loc></url>\n" for p in pages)
        (DOSSIER_SITE / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + lignes + "</urlset>\n", encoding="utf-8")
        robots += f"Sitemap: {site_url}sitemap.xml\n"
    (DOSSIER_SITE / "robots.txt").write_text(robots, encoding="utf-8")
