"""Rattache chaque article à une commune, un département et une région.

Méthode : on cherche dans le titre (et l'extrait) le nom d'une commune française.
Pour éviter les faux positifs (« Bar », « Vitré » dans une autre phrase...),
on ne retient que les communes d'au moins 2 000 habitants et dont le nom
n'est pas un mot courant. Si aucune commune n'est trouvée, l'article garde la
région du média qui l'a publié (pour la presse régionale).

Le référentiel des communes vient de l'API officielle geo.api.gouv.fr
(données INSEE), téléchargé une fois puis gardé en cache.
"""

import json
import re
import unicodedata

import requests

from .config import REGIONS

from .config import DOSSIER_DATA

URL_COMMUNES = "https://geo.api.gouv.fr/communes?fields=nom,code,codeDepartement,codeRegion,population,centre&format=json"
URL_DEPARTEMENTS = "https://geo.api.gouv.fr/departements?fields=nom,code,codeRegion"
CACHE = DOSSIER_DATA / "communes.json"
POPULATION_MIN = 2000

# Noms de communes qui sont aussi des mots courants ou des prénoms
AMBIGUS = {
    "aire", "bar", "belle", "bon", "cours", "digne", "eu", "fort", "gap", "laval",
    "lens", "luce", "marie", "mars", "mont", "nancy", "orange", "pau", "plus", "quint",
    "riom", "saint", "sainte", "salon", "sens", "sete", "tours", "vertou", "vienne",
    "villiers", "france", "paris-saclay", "charlie", "monaco", "lourdes", "nice",
    "royan", "condom", "agen", "foix", "albi", "auch", "dax", "die", "ham", "uz",
}
# Ces villes sont gardées malgré l'ambiguïté si elles sont précédées de « à », « de », « près de »...
CONTEXTE = r"(?:\bà|\bde|\bd'|\bprès de|\bdans|\bsur|\bvers|\bmaire de|\bpréfecture de)\s+"


def _sans_accents(s):
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").lower()


def charger_referentiel():
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    print("[localisation] téléchargement du référentiel des communes (geo.api.gouv.fr)")
    try:
        communes = requests.get(URL_COMMUNES, timeout=60).json()
        deps = requests.get(URL_DEPARTEMENTS, timeout=60).json()
        if not (isinstance(communes, list) and isinstance(deps, list)):
            raise ValueError("réponse inattendue du service")
    except (requests.RequestException, ValueError) as e:
        # Sans référentiel, le site est publié sans localisation plutôt que pas du tout ;
        # rien n'est mis en cache, le téléchargement sera retenté à la mise à jour suivante.
        print(f"[localisation] référentiel indisponible ({e.__class__.__name__}), articles non localisés cette fois")
        return {"communes": [], "departements": {}}
    ref = {
        "communes": [
            {**{k: c[k] for k in ("nom", "code", "codeDepartement", "codeRegion", "population")},
             "lat": round(c["centre"]["coordinates"][1], 4), "lon": round(c["centre"]["coordinates"][0], 4)}
            for c in communes if (c.get("population") or 0) >= POPULATION_MIN and c.get("centre")
        ],
        "departements": {d["code"]: d["nom"] for d in deps},
    }
    DOSSIER_DATA.mkdir(exist_ok=True)
    CACHE.write_text(json.dumps(ref, ensure_ascii=False), encoding="utf-8")
    return ref


class Localisateur:
    def __init__(self, referentiel=None):
        ref = referentiel or charger_referentiel()
        self.departements = ref["departements"]
        self.communes = [c for c in ref["communes"] if c["codeRegion"] in REGIONS]
        # Les plus grandes communes d'abord : en cas d'homonymie on garde la plus peuplée
        # Seules les communes des régions gérées par le site (les collectivités d'outre-mer
        # comme Saint-Martin ou la Polynésie ont des codes à part)
        communes = sorted((c for c in ref["communes"] if c["codeRegion"] in REGIONS),
                          key=lambda c: -(c.get("population") or 0))
        self.index = {}
        self.homonymes = {}
        for c in communes:
            cle = _sans_accents(c["nom"])
            self.index.setdefault(cle, c)
            self.homonymes.setdefault(cle, []).append(c)
        noms = sorted(self.index, key=len, reverse=True)
        self.motif = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in noms) + r")(?![\w-])")

    def _choisir(self, nom, texte_norm, region_source):
        """Communes homonymes (Saint-Denis en Seine-Saint-Denis et à La Réunion...) :
        1) celle de la région du journal, 2) celle dont le département ou la région est cité,
        3) sinon celle de métropole, la plus peuplée."""
        cands = self.homonymes.get(nom) or [self.index[nom]]
        if len(cands) == 1:
            return cands[0]
        for c in cands:
            if region_source and c["codeRegion"] == region_source:
                return c
        for c in cands:
            dep = _sans_accents(self.departements.get(c["codeDepartement"], ""))
            reg = _sans_accents(REGIONS.get(c["codeRegion"], ("",))[0])
            if (dep and dep in texte_norm) or (reg and reg in texte_norm):
                return c
        metropole = [c for c in cands if c["codeRegion"] not in ("01", "02", "03", "04", "06")]
        return (metropole or cands)[0]

    def localiser(self, article):
        texte = f"{article['titre']} {article.get('extrait', '')}"
        texte_norm = _sans_accents(texte)
        trouvees = []
        for m in self.motif.finditer(texte_norm):
            nom = m.group(1)
            if nom in AMBIGUS:
                avant = texte_norm[max(0, m.start() - 20):m.start()]
                if not re.search(CONTEXTE + r"$", avant):
                    continue
            # Le nom doit commencer par une majuscule dans le texte d'origine
            if not texte[m.start():m.start() + 1].isupper():
                continue
            trouvees.append(self._choisir(nom, texte_norm, article.get("region_source")))
        if trouvees:
            c = max(trouvees, key=lambda c: c.get("population") or 0)
            return {
                "commune": c["nom"],
                "code_insee": c["code"],
                "departement": c["codeDepartement"],
                "nom_departement": self.departements.get(c["codeDepartement"], ""),
                "region": c["codeRegion"],
                "lat": c.get("lat"),
                "lon": c.get("lon"),
            }
        if article.get("region_source"):
            return {"commune": "", "code_insee": "", "departement": "", "nom_departement": "", "region": article["region_source"]}
        return None
