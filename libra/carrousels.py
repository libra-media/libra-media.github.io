"""Carrousels prêts à publier (Instagram, TikTok…) pour les sujets les plus couverts.

Pour chaque grand sujet du moment, une série d'images au format portrait 4:5
(1080 × 1350) :
  1. la couverture : le sujet et le nombre de médias qui en parlent ;
  2. ce que disent les sources (le résumé, signalé comme rédigé par une IA) ;
  3. puis une image par famille de médias, avec leurs titres cités et attribués ;
  4. les différences de traitement, quand il y en a ;
  5. l'invitation à lire tous les articles sur le site.

Les images sont refaites à chaque mise à jour et listées sur la page partage.html,
avec un texte d'accompagnement prêt à copier. Libra ne publie rien lui-même sur
les réseaux : la publication reste une décision humaine.

Bloc facultatif : sans Pillow ou sans police lisible, aucun carrousel n'est produit
et le reste du site est généré normalement.
"""

import shutil
from pathlib import Path

LARGEUR, HAUTEUR = 1080, 1350
MARGE = 90
NB_SUJETS = 3
TITRES_PAR_IMAGE = 3
FAMILLES_MAX = 4
NOIR, BLANC, GRIS, JAUNE = (17, 17, 17), (255, 255, 255), (110, 110, 110), (232, 197, 71)
COUV = {"nat": (55, 65, 81), "reg": (156, 163, 175), "int": (147, 197, 253)}
ORDRE_FAMILLES = ["Média national privé", "Service public", "Média 100 % en ligne", "Presse régionale", "Média international"]
# Polices cherchées dans l'ordre : machines Linux de GitHub (DejaVu), puis Windows (pour les essais en local)
POLICES = {
    "gras": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/segoeuib.ttf", "C:/Windows/Fonts/arialbd.ttf"],
    "normal": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/arial.ttf"],
}


def _police(style, taille):
    from PIL import ImageFont
    for chemin in POLICES[style]:
        if Path(chemin).exists():
            return ImageFont.truetype(chemin, taille)
    raise OSError("aucune police TrueType disponible")


def _lignes(dessin, texte, police, largeur):
    """Coupe le texte en lignes qui tiennent dans la largeur donnée."""
    lignes, courante = [], ""
    for mot in (texte or "").split():
        essai = f"{courante} {mot}".strip()
        if dessin.textlength(essai, font=police) <= largeur or not courante:
            courante = essai
        else:
            lignes.append(courante)
            courante = mot
    if courante:
        lignes.append(courante)
    return lignes


def _bloc(dessin, xy, texte, style, taille, couleur, largeur, max_lignes, interligne=1.22, taille_min=34):
    """Écrit un paragraphe ; réduit la police s'il ne tient pas, coupe avec « … » en dernier recours.
    Renvoie la position verticale sous le bloc."""
    while True:
        police = _police(style, taille)
        lignes = _lignes(dessin, texte, police, largeur)
        if len(lignes) <= max_lignes or taille <= taille_min:
            break
        taille -= 4
    if len(lignes) > max_lignes:
        lignes = lignes[:max_lignes]
        while lignes[-1] and dessin.textlength(lignes[-1] + " …", font=police) > largeur:
            lignes[-1] = lignes[-1].rsplit(" ", 1)[0] if " " in lignes[-1] else lignes[-1][:-1]
        lignes[-1] += " …"
    x, y = xy
    for ligne in lignes:
        dessin.text((x, y), ligne, font=police, fill=couleur)
        y += int(taille * interligne)
    return y


def _cadre(fond, numero, total):
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (LARGEUR, HAUTEUR), fond)
    dessin = ImageDraw.Draw(image)
    texte = BLANC if fond == NOIR else NOIR
    dessin.text((MARGE, HAUTEUR - 110), "Libra", font=_police("gras", 44), fill=texte)
    x = MARGE + dessin.textlength("Libra", font=_police("gras", 44))
    dessin.text((x, HAUTEUR - 110), ".", font=_police("gras", 44), fill=(200, 30, 45))
    compteur = f"{numero}/{total}"
    dessin.text((LARGEUR - MARGE - dessin.textlength(compteur, font=_police("normal", 32)), HAUTEUR - 102),
                compteur, font=_police("normal", 32), fill=GRIS if fond != NOIR else (170, 170, 170))
    return image, dessin


def _etiquette(dessin, xy, texte, fond, couleur):
    police = _police("gras", 30)
    x, y = xy
    largeur = dessin.textlength(texte, font=police)
    dessin.rounded_rectangle((x, y, x + largeur + 40, y + 56), radius=28, fill=fond)
    dessin.text((x + 20, y + 10), texte, font=police, fill=couleur)
    return y + 56


def _familles(sujet):
    groupes = {}
    for a in sujet.get("articles", []):
        famille = a.get("type_media") or "Autres médias"
        if any(x["media"] == a["media"] for x in groupes.get(famille, [])):
            continue
        groupes.setdefault(famille, []).append(a)
    ordre = sorted(groupes, key=lambda f: ORDRE_FAMILLES.index(f) if f in ORDRE_FAMILLES else 99)
    return [(f, groupes[f][:TITRES_PAR_IMAGE]) for f in ordre][:FAMILLES_MAX]


def _images_sujet(sujet, site_url):
    syn = sujet.get("synthese") or {}
    titre = syn.get("titre") or sujet["titre"]
    familles = _familles(sujet)
    total = 2 + len(familles) + (1 if sujet.get("divergent") and syn.get("divergences") else 0) + 1
    images, n = [], 0
    largeur = LARGEUR - 2 * MARGE

    # 1. Couverture
    n += 1
    image, d = _cadre(NOIR, n, total)
    y = _etiquette(d, (MARGE, 150), f"{sujet['nb_medias']} MÉDIAS EN PARLENT", JAUNE, NOIR) + 60
    y = _bloc(d, (MARGE, y), titre, "gras", 84, BLANC, largeur, 7, interligne=1.15)
    # Barre de couverture : nationaux, régionaux, étrangers
    parts = [(sujet.get("nb_nationaux", 0), COUV["nat"]), (sujet.get("nb_regionaux", 0), COUV["reg"]), (sujet.get("nb_internationaux", 0), COUV["int"])]
    somme, x = sum(p for p, _ in parts) or 1, MARGE
    y = max(y + 50, 980)
    for p, couleur in parts:
        if p:
            w = largeur * p / somme
            d.rounded_rectangle((x, y, x + max(w - 6, 4), y + 18), radius=9, fill=couleur)
            x += w
    legende = f"{sujet.get('nb_nationaux', 0)} nationaux · {sujet.get('nb_regionaux', 0)} régionaux · {sujet.get('nb_internationaux', 0)} étrangers"
    d.text((MARGE, y + 40), legende, font=_police("normal", 32), fill=(200, 200, 200))
    d.text((MARGE, y + 100), "Comment chacun en parle  →", font=_police("gras", 36), fill=JAUNE)
    images.append(image)

    # 2. Ce que disent les sources
    n += 1
    image, d = _cadre(BLANC, n, total)
    y = _etiquette(d, (MARGE, 150), "CE QUE DISENT LES SOURCES", NOIR, BLANC) + 60
    y = _bloc(d, (MARGE, y), syn.get("resume") or titre, "normal", 50, NOIR, largeur, 15, interligne=1.35)
    d.text((MARGE, HAUTEUR - 200), "Résumé rédigé par une IA à partir des titres. Les articles d'origine font foi.",
           font=_police("normal", 26), fill=GRIS)
    images.append(image)

    # 3. Une image par famille de médias, titres cités et attribués
    for famille, articles in familles:
        n += 1
        image, d = _cadre(BLANC, n, total)
        y = _etiquette(d, (MARGE, 150), famille.upper(), JAUNE, NOIR) + 70
        for a in articles:
            d.text((MARGE, y), a["media"], font=_police("gras", 40), fill=NOIR)
            y += 62
            haut = y
            y = _bloc(d, (MARGE + 34, y), f"« {a['titre']} »", "normal", 52, NOIR, largeur - 34, 4, interligne=1.25, taille_min=38)
            d.rectangle((MARGE, haut + 6, MARGE + 8, y - 10), fill=JAUNE)  # barre à la hauteur exacte du titre cité
            y += 56
            if y > HAUTEUR - 300:
                break
        images.append(image)

    # 4. Différences de traitement
    if sujet.get("divergent") and syn.get("divergences"):
        n += 1
        image, d = _cadre(BLANC, n, total)
        y = _etiquette(d, (MARGE, 150), "CE QUI CHANGE D'UN MÉDIA À L'AUTRE", NOIR, BLANC) + 60
        _bloc(d, (MARGE, y), syn["divergences"], "normal", 48, NOIR, largeur, 15, interligne=1.35)
        images.append(image)

    # 5. Invitation à lire la suite
    n += 1
    image, d = _cadre(NOIR, n, total)
    y = _bloc(d, (MARGE, 300), "Tous les articles, média par média, et qui possède chaque média.", "gras", 72, BLANC, largeur, 6)
    adresse = (site_url or "libra-media.github.io/").replace("https://", "").rstrip("/")
    _etiquette(d, (MARGE, y + 60), adresse, JAUNE, NOIR)
    d.text((MARGE, y + 170), f"{sujet['nb_medias']} médias de toutes tendances, sans tri à la main.", font=_police("normal", 34), fill=(200, 200, 200))
    images.append(image)
    return images


def _texte(sujet, site_url):
    syn = sujet.get("synthese") or {}
    medias = ", ".join(sorted({a["media"] for a in sujet.get("articles", [])})[:6])
    return (f"{syn.get('titre') or sujet['titre']}\n\n"
            f"{sujet['nb_medias']} médias en parlent ({medias}…). Comment chacun présente l'info : glissez →\n\n"
            f"Tous les articles : {site_url}sujet/{sujet['id']}.html\n\n"
            "Résumé rédigé par une IA à partir des titres ; les articles d'origine font foi.\n"
            "#actualité #médias #info #libramedia")


def generer(sujets, dossier_site, site_url=""):
    """Écrit les images dans <site>/carrousels/<id>/ et renvoie la liste pour la page partage.html."""
    dossier = Path(dossier_site) / "carrousels"
    shutil.rmtree(dossier, ignore_errors=True)  # seuls les sujets du moment sont gardés
    try:
        import PIL  # noqa: F401
        _police("gras", 20)
    except Exception as e:
        print(f"[carrousels] non générés ({e.__class__.__name__}: {e})")
        return []
    choisis = [s for s in sujets if s.get("synthese") and s.get("nb_medias", 0) >= 3][:NB_SUJETS]
    resultat = []
    for s in choisis:
        try:
            images = _images_sujet(s, site_url)
        except Exception as e:  # un sujet illisible ne doit pas bloquer les autres
            print(f"[carrousels] sujet {s['id']} ignoré ({e.__class__.__name__}: {e})")
            continue
        (dossier / s["id"]).mkdir(parents=True, exist_ok=True)
        fichiers = []
        for i, image in enumerate(images, 1):
            nom = f"{i}.jpg"
            image.save(dossier / s["id"] / nom, "JPEG", quality=88, optimize=True)
            fichiers.append(f"carrousels/{s['id']}/{nom}")
        syn = s.get("synthese") or {}
        resultat.append({"id": s["id"], "titre": syn.get("titre") or s["titre"], "images": fichiers,
                         "texte": _texte(s, site_url), "nb_medias": s["nb_medias"]})
    print(f"[carrousels] {len(resultat)} carrousels, {sum(len(r['images']) for r in resultat)} images")
    return resultat


# ---------------------------------------------------------------- image de partage (réseaux sociaux)
PARTAGE_L, PARTAGE_H = 1200, 630
NB_IMAGES_PARTAGE = 60


def images_partage(sujets, dossier_site):
    """Une image 1200 × 630 par grand sujet, affichée quand un lien Libra est partagé (WhatsApp, X…).
    Renvoie {id du sujet: chemin de l'image dans le site}. Rien n'est produit sans Pillow ni police."""
    dossier = Path(dossier_site) / "partage"
    shutil.rmtree(dossier, ignore_errors=True)
    try:
        from PIL import Image, ImageDraw
        _police("gras", 20)
    except Exception as e:
        print(f"[partage] images non générées ({e.__class__.__name__}: {e})")
        return {}
    dossier.mkdir(parents=True, exist_ok=True)
    chemins = {}
    for s in sujets[:NB_IMAGES_PARTAGE]:
        try:
            syn = s.get("synthese") or {}
            image = Image.new("RGB", (PARTAGE_L, PARTAGE_H), NOIR)
            d = ImageDraw.Draw(image)
            m = 70
            y = _etiquette(d, (m, 60), f"{s['nb_medias']} MÉDIAS EN PARLENT", JAUNE, NOIR) + 34
            _bloc(d, (m, y), syn.get("titre") or s["titre"], "gras", 64, BLANC, PARTAGE_L - 2 * m, 4, interligne=1.15, taille_min=40)
            parts = [(s.get("nb_nationaux", 0), COUV["nat"]), (s.get("nb_regionaux", 0), COUV["reg"]), (s.get("nb_internationaux", 0), COUV["int"])]
            total, x, yb = sum(p for p, _ in parts) or 1, m, PARTAGE_H - 140
            for p, couleur in parts:
                if p:
                    w = (PARTAGE_L - 2 * m - 260) * p / total
                    d.rounded_rectangle((x, yb, x + max(w - 6, 4), yb + 14), radius=7, fill=couleur)
                    x += w
            d.text((m, PARTAGE_H - 100), "Libra", font=_police("gras", 46), fill=BLANC)
            d.text((m + d.textlength("Libra", font=_police("gras", 46)), PARTAGE_H - 100), ".", font=_police("gras", 46), fill=(200, 30, 45))
            texte = "Comment chaque média en parle →"
            d.text((PARTAGE_L - m - d.textlength(texte, font=_police("gras", 30)), PARTAGE_H - 92), texte, font=_police("gras", 30), fill=JAUNE)
            image.save(dossier / f"{s['id']}.jpg", "JPEG", quality=82, optimize=True)
            chemins[s["id"]] = f"partage/{s['id']}.jpg"
        except Exception as e:  # une image ratée ne bloque jamais le site
            print(f"[partage] sujet {s.get('id')} ignoré ({e.__class__.__name__})")
    print(f"[partage] {len(chemins)} images de partage")
    return chemins
