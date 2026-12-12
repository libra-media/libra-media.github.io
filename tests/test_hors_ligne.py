"""Test complet de la chaîne sans accès réseau.

Simule des flux RSS, le référentiel des communes et un fournisseur d'IA,
puis génère le site dans un dossier temporaire.
Usage : python -m tests.test_hors_ligne
"""

import json
import shutil
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import libra.collecte as collecte
import libra.config as config
import libra.localisation as localisation
import libra.resume as resume
import libra.site as site

MAINTENANT = datetime.now(timezone.utc)


def _rss(items):
    corps = "".join(
        f"<item><title>{t}</title><link>{l}</link><description>{d}</description>"
        f"<pubDate>{(MAINTENANT - timedelta(hours=h)).strftime('%a, %d %b %Y %H:%M:%S +0000')}</pubDate></item>"
        for t, l, d, h in items)
    return f'<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{corps}</channel></rss>'.encode()


FLUX = {
    "https://a.test/rss": _rss([
        ("Incendie à Perpignan : un entrepôt détruit dans la nuit", "https://a.test/1", "Les pompiers des Pyrénées-Orientales sont intervenus à Perpignan.", 2),
        ("Réforme des retraites : le gouvernement présente son texte au Conseil des ministres", "https://a.test/2", "Le texte prévoit un report de l'âge légal.", 3),
        ("Meurtre à Béziers : l'accusé condamné à 25 ans de réclusion criminelle", "https://a.test/3", "La cour d'assises de l'Hérault a rendu son verdict.", 5),
    ]),
    "https://b.test/rss": _rss([
        ("Perpignan : un violent incendie ravage un entrepôt, pas de blessé", "https://b.test/1", "Incendie dans un entrepôt à Perpignan cette nuit.", 1),
        ("Retraites : le gouvernement dévoile son texte de réforme en Conseil des ministres", "https://b.test/2", "Report de l'âge légal au menu de la réforme.", 2),
        ("Béziers : 25 ans de réclusion pour le meurtre de son voisin, l'accusé condamné", "https://b.test/3", "Verdict de la cour d'assises de l'Hérault pour ce meurtre.", 6),
    ]),
    "https://c.test/rss": _rss([
        ("Réforme des retraites : ce que contient le texte du gouvernement", "https://c.test/2", "Conseil des ministres, âge légal, réforme.", 4),
        ("Lyon : ouverture d'une nouvelle ligne de tramway", "https://c.test/4", "La métropole de Lyon inaugure la ligne.", 8),
    ]),
}

MEDIAS = [
    {"nom": "Journal A", "type": "national", "flux": "https://a.test/rss", "site": "https://a.test"},
    {"nom": "Journal B", "type": "regional", "region": "76", "flux": "https://b.test/rss", "site": "https://b.test"},
    {"nom": "Journal C", "type": "public", "flux": "https://c.test/rss", "site": "https://c.test"},
    {"nom": "Journal mort", "type": "national", "flux": "https://mort.test/rss", "site": "https://mort.test"},
]

REFERENTIEL = {
    "communes": [
        {"nom": "Perpignan", "code": "66136", "codeDepartement": "66", "codeRegion": "76", "population": 120000, "lat": 42.70, "lon": 2.90},
        {"nom": "Béziers", "code": "34032", "codeDepartement": "34", "codeRegion": "76", "population": 79000, "lat": 43.34, "lon": 3.22},
        {"nom": "Lyon", "code": "69123", "codeDepartement": "69", "codeRegion": "84", "population": 520000, "lat": 45.76, "lon": 4.83},
        {"nom": "Tours", "code": "37261", "codeDepartement": "37", "codeRegion": "24", "population": 136000, "lat": 47.39, "lon": 0.69},
    ],
    "departements": {"66": "Pyrénées-Orientales", "34": "Hérault", "69": "Rhône", "37": "Indre-et-Loire"},
}


class Reponse:
    def __init__(self, contenu, code=200):
        self.content, self.status_code, self.text = contenu, code, contenu.decode(errors="ignore")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise collecte.requests.HTTPError(str(self.status_code))


# Vérifications de faits : un flux valide, un lien hors rubrique écarté, les autres sources en panne
FLUX["https://www.lemonde.fr/les-decodeurs/rss_full.xml"] = _rss([
    ("Ce chiffre sur le chômage est-il exact ?", "https://www.lemonde.fr/les-decodeurs/article/x", "", 4),
    ("Article ordinaire hors vérification", "https://www.lemonde.fr/societe/article/y", "", 4),
])


# Sondages : les quatre fichiers du jeu Repère 2027, à leurs adresses de secours (l'API répond 404)
from tests import test_sondages as _ts
from libra import sondages as _sondages
for _cle, _contenu in (("liste", _ts.LISTE), ("reference", _ts.REFERENCE), ("duels", _ts.DUELS), ("evolution", _ts.EVOLUTION)):
    FLUX[_sondages.RESSOURCE + _sondages.FICHIERS[_cle][1]] = _contenu.encode("utf-8")

# Comparateur : une position établie, une absente, un lien piégé parmi les sources
from libra import positions as _positions
FLUX[_positions.RESSOURCE + _positions.IDENT] = """theme_id;theme;candidat;parti;position_etablie;resume;detail;date_position;date_position_iso;note_de_datation;citation;sources;source_premiere_main_a_consulter;url_repere2027
retraites;Retraites;Jean Test;Parti A;oui;Retour à 62 ans;Il propose de revenir à 62 ans.;27 août 2026;2026-08-27;;Travailler moins longtemps;https://x.test/retraites | javascript:alert(3);;https://repere2027.fr/programmes/retraites/#jean-test
retraites;Retraites;Anne Autre;Parti B;non;Aucune position publiée pour 2027 à ce jour;Nous avons consulté son site.;;;;;;https://x.test/site-anne;
immigration;Immigration;Jean Test;Parti A;oui;Quotas annuels votés au Parlement;Détail.;1er septembre 2026;;;;https://x.test/immigration;;
""".encode("utf-8")

# Calendrier : une étape passée, une à venir (statut du fichier volontairement périmé), une sans date
from libra import calendrier as _calendrier
FLUX[_calendrier.RESSOURCE + _calendrier.IDENT] = """date;date_iso;evenement;description;statut;echeance_majeure
1er mars 2020;2020-03-01;Étape ancienne de test;Déjà passée.;à venir;non
18 avril 2040;2040-04-18;PREMIER TOUR DE TEST;Scrutin.;à venir;oui
;;Décision sans date;Pas reprise.;à venir;non
""".encode("utf-8")


def faux_get(url, **kw):
    if url in FLUX:
        return Reponse(FLUX[url])
    return Reponse(b"", 404)


def faux_generer(prompt, systeme="", max_tokens=0):
    return ("TITRE: Titre neutre de test\nRÉSUMÉ: Résumé factuel de test.\nDIVERGENCES: Le Journal A insiste sur un point.\n"
            "ESSENTIEL: L'essentiel de test.\nFAITS:\n- Le gouvernement présente son texte de réforme des retraites (Journal A, Journal B)\n"
            "- Fait d'une seule source, à écarter (Journal A)\nINCONNUES:\n- Point encore inconnu de test")


ELECTIONS = {
    "election": {"nom": "Test", "premier_tour": "2027-04-18", "second_tour": "2027-05-02", "fin_parrainages": "2027-03-12", "source_dates": "https://x.test"},
    "candidats": [{"id": "test", "nom": "Jean Test", "mots_cles": ["gouvernement"], "parti": "Parti A", "statut": "declare",
                   "faits": [{"categorie": "enquete", "date": "2026-01-01", "resume": "Fait de test.", "source": "https://x.test", "reponse": "Conteste."}]}],
}
_vrai_yaml = site.charger_yaml


def faux_yaml(nom):
    return ELECTIONS if nom == "elections.yaml" else _vrai_yaml(nom)


CANDIDATS = {"mise_a_jour": "2026-12-01", "candidats": [
    {"id": "test", "nom": "Jean Test", "parti": "Parti A", "statut": "declare", "statut_detail": "Candidature annoncée.",
     "source": {"titre": "Article", "url": "https://x.test/a", "date": "2026-11-01"},
     "propositions": ["Proposition une.", "Proposition deux."], "liens": {"programme": "https://x.test/prog", "campagne": "https://x.test/campagne"}},
    # Liens piégés : ils ne doivent jamais apparaître sur le site
    {"id": "piege", "nom": "Paul Piege", "parti": "Parti C", "statut": "declare", "statut_detail": "Candidature piégée.",
     "source": {"titre": "Article", "url": " JaVaScRiPt:alert(1)", "date": "2026-11-02"},
     "propositions": [], "liens": {"programme": "javascript:alert(2)", "campagne": "data:text/html,x"}},
    {"id": "autre", "nom": "Anne Autre", "parti": "Parti B", "statut": "pressenti", "propositions": []},
]}


def main():
    tmp = Path(tempfile.mkdtemp())
    data, public = tmp / "data", tmp / "public"
    with mock.patch.object(config, "DOSSIER_DATA", data), \
         mock.patch.object(collecte, "DOSSIER_DATA", data), \
         mock.patch.object(collecte, "DOSSIER_ARTICLES", data / "articles"), \
         mock.patch.object(resume, "CACHE", data / "resumes.json"), \
         mock.patch.object(resume, "DOSSIER_DATA", data), \
         mock.patch.object(resume, "PAUSE_ENTRE_APPELS", 0), \
         mock.patch.object(resume, "generer", faux_generer), \
         mock.patch.object(site, "DOSSIER_SITE", public), \
         mock.patch.object(site, "charger_medias", lambda: MEDIAS), \
         mock.patch.object(site, "charger_yaml", faux_yaml), \
         mock.patch("libra.candidats.charger_yaml", faux_yaml), \
         mock.patch("libra.candidats.telecharger", lambda: CANDIDATS), \
         mock.patch.object(localisation, "charger_referentiel", lambda: REFERENTIEL), \
         mock.patch.object(collecte.requests, "get", faux_get):
        from libra import pipeline
        with mock.patch.object(pipeline, "collecter", lambda: collecte.collecter(MEDIAS, threads=2)):
            pipeline.main([])

    rapport = json.loads((data / "rapport_flux.json").read_text())
    assert sum(1 for r in rapport["sources"] if r["articles"]) == 3, rapport
    sujets = list((public / "sujet").glob("*.html"))
    assert len(sujets) >= 3, sujets
    index = (public / "index.html").read_text()
    assert "Titre neutre de test" in index
    assert "issues/new" in index, "lien de signalement absent du pied de page"
    assert index.count('class="menu-deroulant') == 4 and "Près de chez vous" in index and 'href="voter-2027.html">Voter en 2027' in index
    assert 'class="menu-rubriques"' in index and 'class="raccourcis"' in index and 'href="comparateur.html">Qui propose quoi ?' in index
    occitanie = (public / "region" / "occitanie.html").read_text()
    assert "Perpignan" in occitanie and "66 Pyrénées-Orientales" in occitanie
    justice = [p for p in sujets if "La peine dans cette affaire" in p.read_text()]
    assert justice, "le sujet meurtre doit afficher le comparatif des peines"
    assert all("À lire ensuite" in p.read_text() for p in sujets), "chaque sujet doit proposer la suite (pas de page sans issue)"
    avec_image = [p.read_text() for p in sujets if 'twitter:card" content="summary_large_image' in p.read_text()]
    if list((public / "partage").glob("*.jpg")):
        assert avec_image and 'og:image" content="https://libra-media.github.io/partage/' in avec_image[0]
        from PIL import Image
        assert Image.open(next((public / "partage").glob("*.jpg"))).size == (1200, 630)
    assert '"@type": "NewsArticle"' in sujets[0].read_text() and '"@type": "WebSite"' in index
    sans_resume = [p.read_text() for p in sujets if "En bref" in p.read_text()]
    assert sans_resume and all("titre le plus représentatif" in t for t in sans_resume), "un sujet sans résumé IA doit avoir son « En bref »"
    avec_faits = [p.read_text() for p in sujets if "présente son texte de réforme des retraites (Journal A, Journal B)" in p.read_text()]
    assert avec_faits and "essentiel de test." in avec_faits[0] and "Point encore inconnu de test" in avec_faits[0]
    assert not any("Fait d'une seule source" in p.read_text() for p in sujets), "un fait non recoupé ne doit jamais être affiché"
    assert 'class="partager"' in justice[0].read_text() and 'id="articles"' in justice[0].read_text() and "titre-article" in justice[0].read_text()
    t = justice[0].read_text(); assert "30 ans de réclusion criminelle" in t and "25 ans de réclusion" in t and "83 %" in t and "Fausse monnaie" in t
    assert "Lyon" in (public / "region" / "auvergne-rhone-alpes.html").read_text()
    assert "indisponible" in (public / "sources.html").read_text()
    import json as j
    dep30 = j.loads((public / "donnees" / "dep" / "66.json").read_text())
    assert any(a[4] == "Perpignan" and a[6] == 42.70 for a in dep30)
    assert sum(len(j.loads((public / "donnees" / f"recherche-{n}.json").read_text())) for n in (1, 2, 3)) == 8
    sujets_json = j.loads((public / "donnees" / "sujets.json").read_text())
    assert len(sujets_json) == len(sujets) and sujets_json[0][1] == "Titre neutre de test", sujets_json[:1]
    assert (public / "donnees" / "communes.json").exists() and (public / "donnees" / "region" / "76.json").exists()
    cand = (public / "candidat" / "jean-test.html").read_text()
    assert "Enquête ou information judiciaire" in cand and "Conteste." in cand and "Retraites" in cand
    assert "Proposition une." in cand and "Programme complet publié par la campagne, sur x.test" in cand
    assert 'href="https://x.test' not in cand, "aucun lien ne doit sortir du site"
    piege = (public / "candidat" / "paul-piege.html").read_text()
    assert "Candidature piégée." in piege, "le détail du statut doit rester affiché"
    assert "javascript:" not in piege.lower() and "data:text/html" not in piege, "lien piégé publié"
    assert "Lire le programme complet" not in piege and "Site de campagne" not in piege
    vof = (public / "vrai-ou-faux.html").read_text()
    assert "Ce chiffre sur le chômage est-il exact ?" in vof and "Article ordinaire" not in vof
    assert "vrai-ou-faux.html" in index and "Ce chiffre sur le chômage" in index
    assert "Vrai ou faux du moment" in index and index.index("Vrai ou faux du moment") < index.index('id="essentiel"')
    plan = (public / "sitemap.xml").read_text()
    assert "<loc>https://libra-media.github.io/</loc>" in plan and "index.html" not in plan and "newsletter/" not in plan
    assert "Sitemap: https://libra-media.github.io/sitemap.xml" in (public / "robots.txt").read_text()
    assert (public / "sw.js").exists() and 'class="installer' in index, "appli installable : service worker à la racine"
    assert 'class="suivre"' in index and 'id="progres-essentiel"' in index and 'data-id="' in index
    partage = (public / "partage.html").read_text()
    images_c = list((public / "carrousels").rglob("*.jpg"))
    assert "partage.html" not in plan, "la page de partage n'a pas à être indexée"
    if images_c:  # Pillow et une police présents : carrousel complet, couverture puis fin
        assert len(images_c) >= 4 and 'download="libra-' in partage and "Copier le texte" in partage
        from PIL import Image
        assert Image.open(images_c[0]).size == (1080, 1350)
    else:
        assert "Aucun carrousel" in partage
    assert '<meta property="og:title" content="Jean Test">' in cand
    pres = (public / "presidentielle-2027.html").read_text()
    assert "2 candidatures" in pres and "Anne Autre" not in pres
    assert "Qui occupe les médias ?" in pres and 'href="candidat/jean-test.html">Jean Test' in pres and "L'actu de la campagne" in pres.replace("&#39;", "'")
    assert "Ses sujets de la semaine" in cand and "Voir les 3 titres" in cand
    voter = (public / "voter-2027.html").read_text()
    assert "12 mars 2027" in voter and "8 avril 2027" in voter and 'href="https://www.service-public.gouv.fr/particuliers/vosdroits/R58939"' in voter
    assert "Premier tour de test" in pres and "Ce qui s'est déjà passé (1 étape)" in pres and "Décision sans date" not in pres
    assert pres.index("Premier tour de test") < pres.index("Étape ancienne de test")
    assert "Occitanie" in (public / "newsletter" / "occitanie.html").read_text()
    # Le lecteur reste sur Libra : seuls les articles (nouvel onglet) et « Signaler une erreur » sortent du site
    import re as _re
    from libra.config import SIGNALER
    from libra.site import _url_gouv
    for piege in ("https://evil.com\\@x.gouv.fr/", "https://evil.com/?x=.gouv.fr/", "https://x.gouv.fr.evil.com/", "http://x.gouv.fr/", "https://a@x.gouv.fr/"):
        assert not _url_gouv(piege), piege
    assert _url_gouv("https://www.service-public.gouv.fr/particuliers/vosdroits/F1604")
    nb_articles = 0
    for page in public.rglob("*.html"):
        for balise, url in _re.findall(r'(<a\b[^>]*href="(https?://[^"]+)"[^>]*>)', page.read_text()):
            if url.startswith((SIGNALER, "https://libra-media.github.io/")):
                continue
            if 'lien-officiel' in balise:
                assert _url_gouv(url), f"lien officiel hors .gouv.fr dans {page.name} : {url}"
                continue
            assert 'class="lien-source"' in balise and 'target="_blank"' in balise, f"lien externe hors « source » dans {page.name} : {url}"
            nb_articles += 1
    assert nb_articles > 0, "chaque article doit garder son petit lien « source » pour vérifier"
    sond = (public / "sondages.html").read_text()
    assert "Premier tour : le sondage de référence" in sond and "32,5 %" in sond and "± 2,3" in sond
    assert "notice n° 10324" in sond and "Second tour : les duels testés" in sond and "Jean-Luc Mélenchon" in sond
    assert "javascript:" not in sond.lower(), "lien piégé publié dans les sondages"
    comp = (public / "comparateur.html").read_text()
    assert "Face-à-face" in comp and 'id="faf-donnees"' in comp and "Quotas annuels votés au Parlement" in comp.split('id="faf-donnees"')[1]
    assert "Retour à 62 ans" in comp and "Aucune position publiée" in comp and "sans-position" in comp
    assert ">x.test</span>" in comp and 'href="https://x.test' not in comp and "javascript:" not in comp.lower(), "source citée sans lien, aucun lien piégé"
    assert 'href="candidat/jean-test.html"' in comp and "1 candidat sur 2 a une position" in comp
    assert "Ses positions, thème par thème" in cand and "comparateur.html#t-retraites" in cand and "Quotas annuels" in cand
    assert "bientôt" in (public / "newsletter.html").read_text()
    print(f"\nTEST OK — site généré dans {public}")
    return public


if __name__ == "__main__":
    main()
