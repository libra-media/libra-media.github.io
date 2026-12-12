"""Regroupe les articles qui parlent du même événement.

Sans IA payante : on compare les titres et extraits (TF-IDF + similarité cosinus).
Un article rejoint un sujet existant si sa ressemblance moyenne avec les
articles du sujet dépasse un seuil et s'il a été publié à moins de 36 h d'écart.
"""

import hashlib
import re
import unicodedata
from collections import Counter
from datetime import datetime

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

STOPWORDS = sorted(set("""
a au aux avec ce ces cet cette dans de des du elle en et eux il ils je la le les leur lui ma mais me même mes moi mon
ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre vous
été être avoir ont est sont fait faire plus après avant contre entre sans sous selon depuis comme alors aussi
encore très tout tous toute toutes déjà ans an jour jours hier aujourd demain via vidéo direct info infos
""".split()))
STOPWORDS = sorted({"".join(c for c in unicodedata.normalize("NFD", m) if unicodedata.category(c) != "Mn") for m in STOPWORDS})

SEUIL = 0.35
ECART_MAX_H = 36


def _id_sujet(articles):
    base = "|".join(sorted(a["id"] for a in articles[:5]))
    return hashlib.sha1(base.encode()).hexdigest()[:12]


def regrouper(articles):
    """Renvoie une liste de sujets triés du plus couvert au moins couvert."""
    if not articles:
        return []
    textes = [f"{a['titre']} {a['titre']} {a.get('extrait', '')}" for a in articles]
    vect = TfidfVectorizer(stop_words=STOPWORDS, ngram_range=(1, 1), max_df=0.5 if len(articles) > 20 else 1.0,
                           sublinear_tf=True, strip_accents="unicode", lowercase=True)
    try:
        X = vect.fit_transform(textes).astype(np.float32)
    except ValueError:
        return []
    S = (X @ X.T).toarray()
    dates = np.array([datetime.fromisoformat(a["date"]).timestamp() for a in articles])

    n = len(articles)
    etiquettes = np.full(n, -1)
    nb_sujets = 0
    for i in np.argsort(-dates):  # du plus récent au plus ancien
        deja = etiquettes >= 0
        proches = deja & (np.abs(dates - dates[i]) <= ECART_MAX_H * 3600)
        if proches.any():
            sommes = np.bincount(etiquettes[proches], weights=S[i, proches], minlength=nb_sujets)
            comptes = np.bincount(etiquettes[proches], minlength=nb_sujets)
            moyennes = np.divide(sommes, comptes, out=np.zeros_like(sommes), where=comptes > 0)
            k = int(np.argmax(moyennes))
            if moyennes[k] >= SEUIL:
                etiquettes[i] = k
                continue
        etiquettes[i] = nb_sujets
        nb_sujets += 1

    resultat = []
    for k in range(nb_sujets):
        arts = sorted((articles[i] for i in np.where(etiquettes == k)[0]), key=lambda a: a["date"], reverse=True)
        medias = sorted({a["media"] for a in arts})
        resultat.append({
            "id": _id_sujet(arts),
            "titre": arts[-1]["titre"],
            "articles": arts,
            "medias": medias,
            "nb_medias": len(medias),
            "date": arts[0]["date"],
        })
    resultat = _fusionner_doublons(resultat, articles)
    resultat.sort(key=lambda s: (s["nb_medias"], len(s["articles"]), s["date"]), reverse=True)
    return resultat


# ---------- Fusion des doublons ----------
# Le regroupement article par article coupe parfois un gros événement en plusieurs sujets
# (« Gadi Eisenkot devient Premier ministre » / « Séisme politique en Israël : Gadi Eisenkot… »).
# Deux sujets sont réunis seulement si leurs titres se ressemblent ET s'ils partagent un nom
# propre rare : un nom cité partout (le Premier ministre, Trump) ne suffit pas, sinon des
# événements différents seraient mélangés. Les directs (« en direct ») ne sont jamais fusionnés.
SEUIL_FUSION = 0.45
PART_MAX_NOM_RARE = 0.006  # un nom propre est « rare » s'il apparaît dans au plus 0,6 % des titres
MOT = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ][A-Za-zÀ-ÖØ-öø-ÿ'’-]{3,}")
DIRECT = re.compile(r"\b(en direct|direct)\b|🔴", re.I)


def _noms_propres_rares(articles):
    maj, tous = Counter(), Counter()
    for a in articles:
        for m in set(MOT.findall(a["titre"])):
            tous[m.lower()] += 1
            if m[0].isupper():
                maj[m.lower()] += 1
    limite = max(3, PART_MAX_NOM_RARE * len(articles))
    return {m for m, n in tous.items() if 2 <= n <= limite and maj[m] >= 0.9 * n}


def _fusionner_doublons(sujets, articles):
    candidats = [i for i, s in enumerate(sujets) if s["nb_medias"] >= 2
                 and sum(1 for a in s["articles"] if DIRECT.search(a["titre"])) * 2 < len(s["articles"])]
    if len(candidats) < 2:
        return sujets
    rares = _noms_propres_rares(articles)
    textes = [" ".join(a["titre"] for a in sujets[i]["articles"]) for i in candidats]
    try:
        X = TfidfVectorizer(stop_words=STOPWORDS, strip_accents="unicode", sublinear_tf=True).fit_transform(textes)
    except ValueError:
        return sujets
    S = (X @ X.T).toarray()
    noms = [{m.lower() for a in sujets[i]["articles"] for m in MOT.findall(a["titre"])} & rares for i in candidats]
    fin = [datetime.fromisoformat(sujets[i]["date"]).timestamp() for i in candidats]
    parent = list(range(len(candidats)))

    def racine(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a in range(len(candidats)):
        for b in np.where(S[a, a + 1:] >= SEUIL_FUSION)[0] + a + 1:
            if noms[a] & noms[b] and abs(fin[a] - fin[b]) <= ECART_MAX_H * 3600:
                parent[racine(b)] = racine(a)
    groupes = {}
    for k, i in enumerate(candidats):
        groupes.setdefault(racine(k), []).append(i)
    fusionnes = {i for g in groupes.values() if len(g) > 1 for i in g}
    if not fusionnes:
        return sujets
    resultat = [s for i, s in enumerate(sujets) if i not in fusionnes]
    for g in groupes.values():
        if len(g) < 2:
            continue
        arts = sorted((a for i in g for a in sujets[i]["articles"]), key=lambda a: a["date"], reverse=True)
        medias = sorted({a["media"] for a in arts})
        resultat.append({"id": _id_sujet(arts), "titre": arts[-1]["titre"], "articles": arts,
                         "medias": medias, "nb_medias": len(medias), "date": arts[0]["date"]})
    print(f"[sujets] {len(fusionnes)} sujets en double réunis en {sum(1 for g in groupes.values() if len(g) > 1)}")
    return resultat
