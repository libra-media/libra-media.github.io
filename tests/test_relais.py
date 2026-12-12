"""Relais d'IA : une réponse illisible d'un fournisseur ne doit jamais faire échouer la mise à jour
(python -X utf8 -m tests.test_relais)."""

import os
from unittest import mock

from libra import relais_ia as R


class _Rep:
    def __init__(self, code, contenu):
        self.status_code, self._contenu, self.text = code, contenu, ""

    def json(self):
        if isinstance(self._contenu, Exception):
            raise self._contenu
        return self._contenu


def main():
    for cle in [f["cle"] for f in R.FOURNISSEURS if f["cle"]] + [f["modele"] for f in R.FOURNISSEURS]:
        os.environ.pop(cle, None)
    os.environ.update({"GROQ_API_KEY": "x", "GROQ_MODEL": "m"})
    R._en_pause_jusqua.clear()
    appels = []

    def faux_post(url, **kw):
        appels.append(url)
        if "groq" in url:
            return _Rep(200, ValueError("corps vide"))  # 200 mais rien de lisible
        return _Rep(200, {"choices": [{"message": {"content": "Résumé de secours"}}]})

    with mock.patch.object(R.requests, "post", faux_post):
        assert R.generer("test") == "Résumé de secours"
    assert "groq" in appels[0] and len(appels) == 2, appels
    assert R._en_pause_jusqua.get("Groq"), "le fournisseur illisible doit être mis en pause"
    print("test_relais : OK")


if __name__ == "__main__":
    main()
