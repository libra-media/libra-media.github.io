"""
Module de relais entre fournisseurs d'IA gratuits pour Libra Média.

Le script essaie les fournisseurs dans l'ordre. Quand l'un renvoie une erreur
de quota (429) ou tombe en panne, il est mis en pause un moment et le suivant
prend le relais. Ollama (modèle local sur le PC) sert de dernier recours.

Tous ces fournisseurs acceptent le même format de requête (compatible OpenAI),
donc un seul code suffit.

Configuration : mettre les clés et les noms de modèles dans des variables
d'environnement (ou dans les "Secrets" de GitHub Actions), jamais dans le code.
Les noms de modèles gratuits changent souvent : vérifier la liste à jour sur
le site de chaque fournisseur avant de les renseigner.

    GEMINI_API_KEY, GEMINI_MODEL
    GROQ_API_KEY, GROQ_MODEL
    MISTRAL_API_KEY, MISTRAL_MODEL
    OPENROUTER_API_KEY, OPENROUTER_MODEL
    NVIDIA_API_KEY, CLOUDFLARE_ACCOUNT_ID + CLOUDFLARE_API_TOKEN, ZAI_API_KEY, COHERE_API_KEY
    Kilo Code et OVHcloud   (sans clé)
    OLLAMA_MODEL            (ex. le nom du modèle installé avec "ollama pull")

Dépendance : pip install requests
"""

import os as _os
import re
import time
import requests


class _Env:
    """Lecture des variables d'environnement sans les espaces ni retours à la ligne copiés par erreur
    avec une clé (cause fréquente de « clé incorrecte »)."""
    environ = _os.environ

    @staticmethod
    def getenv(nom, defaut=None):
        v = _os.getenv(nom, defaut)
        return v.strip() if isinstance(v, str) else v


os = _Env()

FOURNISSEURS = [
    # Ordre d'essai. Chaque fournisseur sans clé configurée est simplement sauté.
    {"nom": "Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     "cle": "GEMINI_API_KEY", "modele": "GEMINI_MODEL"},
    {"nom": "Groq", "url": "https://api.groq.com/openai/v1/chat/completions",
     "cle": "GROQ_API_KEY", "modele": "GROQ_MODEL"},
    # OVHcloud (France) : offre gratuite utilisable sans clé, avec un débit limité ; une clé (facultative) l'augmente
    {"nom": "OVHcloud", "url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions",
     "cle": "OVH_AI_ENDPOINTS_KEY", "cle_facultative": True, "modele": "OVH_MODEL", "defaut": "gpt-oss-120b",
     "pause_quota": 65},  # limite par minute (2 requêtes) : une minute d'attente suffit
    # Kilo Code : modèles gratuits sans clé ni compte (200 requêtes par heure) ; une clé facultative existe
    {"nom": "Kilo Code", "url": "https://api.kilo.ai/api/gateway/chat/completions",
     "cle": "KILO_API_KEY", "cle_facultative": True, "modele": "KILO_MODEL", "defaut": "kilo-auto/free",
     "pause_quota": 120, "delai": 45},  # souvent lent : on n'attend pas deux minutes pour rien
    {"nom": "OpenRouter", "url": "https://openrouter.ai/api/v1/chat/completions",
     "cle": "OPENROUTER_API_KEY", "modele": "OPENROUTER_MODEL"},
    {"nom": "NVIDIA", "url": "https://integrate.api.nvidia.com/v1/chat/completions",
     "cle": "NVIDIA_API_KEY", "modele": "NVIDIA_MODEL"},
    {"nom": "Cloudflare", "url": "https://api.cloudflare.com/client/v4/accounts/{CLOUDFLARE_ACCOUNT_ID}/ai/v1/chat/completions",
     "cle": "CLOUDFLARE_API_TOKEN", "modele": "CLOUDFLARE_MODEL", "defaut": "@cf/meta/llama-3.3-70b-instruct-fp8-fast"},
    {"nom": "Mistral", "url": "https://api.mistral.ai/v1/chat/completions",
     "cle": "MISTRAL_API_KEY", "modele": "MISTRAL_MODEL"},
    # Z AI (GLM) : modèles gratuits, compte avec numéro de téléphone
    {"nom": "Z AI", "url": "https://api.z.ai/api/paas/v4/chat/completions",
     "cle": "ZAI_API_KEY", "modele": "ZAI_MODEL", "defaut": "glm-4.7-flash"},
    # Cohere : clé d'essai gratuite, 1 000 appels par mois, usage non commercial (Libra est gratuit et sans publicité)
    {"nom": "Cohere", "url": "https://api.cohere.ai/compatibility/v1/chat/completions",
     "cle": "COHERE_API_KEY", "modele": "COHERE_MODEL", "defaut": "command-a-03-2025"},
    {"nom": "Ollama (PC local)", "url": "http://localhost:11434/v1/chat/completions",
     "cle": None, "modele": "OLLAMA_MODEL"},
]

# Temps de pause d'un fournisseur après une erreur de quota, en secondes
PAUSE_QUOTA = 15 * 60
PAUSE_PANNE = 5 * 60

# Moment jusqu'auquel chaque fournisseur est en pause
_en_pause_jusqua = {}


class AucunFournisseurDisponible(Exception):
    pass


_modeles_auto = {}


def _trier(nom, ids):
    """Ordre de préférence des modèles gratuits, fournisseur par fournisseur."""
    if nom == "Gemini":
        exclus = ("image", "tts", "audio", "live", "embedding", "thinking", "exp", "preview")
        # Anciennes versions (2.x, 1.x) : retirées pour les nouveaux comptes, chaque essai serait perdu
        c = [i for i in ids if "flash" in i and not any(x in i for x in exclus) and not re.search(r"gemini-[12]\.", i)]
        c.sort(key=lambda i: (not i.startswith("gemini-"), "lite" in i, [-int(n) for n in re.findall(r"\d+", i)]))
        return c
    if nom == "Groq":
        # Modèles de texte généralistes, du plus capable au plus léger ; on écarte la voix, l'audio et les petits modèles
        exclus = ("whisper", "guard", "tts", "orpheus", "allam", "embed", "vision", "compound", "playai", "safeguard")
        pref = ("gpt-oss-120b", "llama-3.3-70b", "llama-4", "qwen", "kimi", "gpt-oss-20b", "llama-3.1-8b")
        c = [i for i in ids if not any(x in i for x in exclus)]
        c.sort(key=lambda i: next((n for n, p in enumerate(pref) if p in i), len(pref)))
        return c
    if nom == "Mistral":
        pref = ["mistral-small-latest", "mistral-medium-latest", "open-mistral-nemo", "mistral-large-latest"]
        return [m for m in pref if m in ids] + [i for i in ids if i.endswith("-latest") and i not in pref and "embed" not in i]
    if nom == "NVIDIA":
        exclus = ("embed", "vision", "reward", "guard", "parse", "clip", "rerank", "safety", "vlm", "coder", "audio")
        pref = ("deepseek", "llama-3.3-70b", "qwen3", "gpt-oss-120b", "nemotron", "mistral")
        c = [i for i in ids if not any(x in i.lower() for x in exclus)]
        c.sort(key=lambda i: next((n for n, p in enumerate(pref) if p in i.lower()), len(pref)))
        return c
    if nom == "OpenRouter":
        c = [i for i in ids if i.endswith(":free")]
        c.sort(key=lambda i: (not any(x in i for x in ("llama", "mistral", "gemma", "qwen", "deepseek")), i))
        return c
    return ids


def _modele(f):
    """Nom du modèle : variable d'environnement, sinon choix automatique dans la liste du fournisseur."""
    if os.getenv(f["modele"]):
        return os.getenv(f["modele"])
    if f.get("defaut"):
        return f["defaut"]
    if not f["cle"] or not os.getenv(f["cle"]):
        return None
    nom = f["nom"]
    if nom not in _modeles_auto:
        _modeles_auto[nom] = None
        try:
            r = requests.get(f["url"].replace("/chat/completions", "/models"),
                             headers={"Authorization": f"Bearer {os.getenv(f['cle'])}"}, timeout=30)
            ids = [m["id"].split("/")[-1] if nom == "Gemini" else m["id"] for m in r.json().get("data", [])]
            candidats = _trier(nom, ids)
            _modeles_auto[nom] = candidats[0] if candidats else None
            _modeles_auto[nom + "_suivants"] = candidats[1:6]
            print(f"[relais] modèles {nom} disponibles : {candidats[:6]}, choisi : {_modeles_auto[nom]}")
        except Exception as e:
            print(f"[relais] impossible de lister les modèles {nom} ({e.__class__.__name__})")
    return _modeles_auto[nom]


def _url(f):
    return f["url"].replace("{CLOUDFLARE_ACCOUNT_ID}", os.getenv("CLOUDFLARE_ACCOUNT_ID", ""))


def _disponible(f):
    if "{CLOUDFLARE_ACCOUNT_ID}" in f["url"] and not os.getenv("CLOUDFLARE_ACCOUNT_ID"):
        return False
    if f["cle"] and not f.get("cle_facultative") and not os.getenv(f["cle"]):
        return False  # clé non renseignée : on saute ce fournisseur
    if not _modele(f):
        return False
    return time.time() >= _en_pause_jusqua.get(f["nom"], 0)


def attente_minimale():
    """Secondes avant qu'un fournisseur utilisable sorte de pause (None s'il n'y en a aucun)."""
    maintenant, attentes = time.time(), []
    for f in FOURNISSEURS:
        if "{CLOUDFLARE_ACCOUNT_ID}" in f["url"] and not os.getenv("CLOUDFLARE_ACCOUNT_ID"):
            continue
        if f["cle"] and not f.get("cle_facultative") and not os.getenv(f["cle"]):
            continue
        if f["nom"].startswith("Ollama"):
            continue
        attentes.append(max(0, _en_pause_jusqua.get(f["nom"], 0) - maintenant))
    return min(attentes) if attentes else None


def generer(prompt, systeme="Tu es un rédacteur neutre et factuel.", max_tokens=600, essai=0):
    """Envoie le prompt au premier fournisseur disponible et renvoie le texte."""
    erreurs = []
    for f in FOURNISSEURS:
        if not _disponible(f):
            continue

        entetes = {"Content-Type": "application/json"}
        if f["cle"] and os.getenv(f["cle"]):
            entetes["Authorization"] = f"Bearer {os.getenv(f['cle'])}"

        corps = {
            "model": _modele(f),
            "messages": [
                {"role": "system", "content": systeme},
                {"role": "user", "content": prompt},
            ],
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }

        try:
            r = requests.post(_url(f), headers=entetes, json=corps, timeout=f.get("delai", 120))
        except requests.RequestException as e:
            _en_pause_jusqua[f["nom"]] = time.time() + PAUSE_PANNE
            print(f"[relais] {f['nom']} : injoignable ({e.__class__.__name__}), mis en pause")
            erreurs.append(f"{f['nom']} : injoignable ({e.__class__.__name__})")
            continue

        if r.status_code >= 500 and essai == 0:
            # Surcharge passagère : on réessaie une fois après une courte pause
            time.sleep(10)
            return generer(prompt, systeme, max_tokens, essai=1)
        suivants = _modeles_auto.get(f["nom"] + "_suivants")
        if r.status_code in (400, 403, 404, 429, 500, 502, 503, 504) and not os.getenv(f["modele"]) and suivants:
            # Quota épuisé, modèle surchargé ou retiré : on essaie le modèle suivant du même fournisseur
            _modeles_auto[f["nom"]] = suivants.pop(0)
            print(f"[relais] {f['nom']} : erreur {r.status_code}, passage au modèle {_modeles_auto[f['nom']]}")
            return generer(prompt, systeme, max_tokens)
        if r.status_code == 429:
            _en_pause_jusqua[f["nom"]] = time.time() + f.get("pause_quota", PAUSE_QUOTA)
            print(f"[relais] {f['nom']} : quota atteint, pause {f.get('pause_quota', PAUSE_QUOTA)} s")
            erreurs.append(f"{f['nom']} : quota atteint")
            continue
        if r.status_code >= 500:
            _en_pause_jusqua[f["nom"]] = time.time() + PAUSE_PANNE
            erreurs.append(f"{f['nom']} : erreur serveur {r.status_code}")
            continue
        if r.status_code != 200:
            print(f"[relais] {f['nom']} : erreur {r.status_code} {r.text[:150]!r}, mis en pause")
            _en_pause_jusqua[f["nom"]] = time.time() + PAUSE_PANNE
            erreurs.append(f"{f['nom']} : erreur {r.status_code} {r.text[:200]}")
            continue

        try:
            texte = (r.json().get("choices") or [{}])[0].get("message", {}).get("content") or ""
        except (ValueError, AttributeError, IndexError, TypeError):
            # Réponse illisible (vide, page HTML, format inattendu) : ce fournisseur passe la main
            _en_pause_jusqua[f["nom"]] = time.time() + PAUSE_PANNE
            print(f"[relais] {f['nom']} : réponse illisible, mis en pause")
            erreurs.append(f"{f['nom']} : réponse illisible")
            continue
        if not texte.strip():
            if suivants and not os.getenv(f["modele"]):
                _modeles_auto[f["nom"]] = suivants.pop(0)
                print(f"[relais] {f['nom']} : réponse vide, passage au modèle {_modeles_auto[f['nom']]}")
                return generer(prompt, systeme, max_tokens)
            erreurs.append(f"{f['nom']} : réponse vide")
            continue
        print(f"[relais] résumé produit par {f['nom']}")
        return texte

    raise AucunFournisseurDisponible(" | ".join(erreurs) or "aucune clé configurée")


if __name__ == "__main__":
    # Petit test : python relais_ia.py
    print(generer("Résume en une phrase : la mairie d'Perpignan inaugure un nouveau parc."))
