"""Rubrique d'un sujet : l'IA décide, sauf contradiction nette des mots-clés (python -X utf8 -m tests.test_rubriques)."""

from libra.config import charger_yaml
from libra.site import _rubrique

R = charger_yaml("rubriques.yaml")["rubriques"]


def _sujet(rubrique_ia, titres):
    return {"synthese": {"rubrique": rubrique_ia} if rubrique_ia else {}, "articles": [{"titre": t, "extrait": ""} for t in titres]}


def main():
    # L'IA se trompe nettement : une explosion en Serbie n'est pas de l'économie
    assert _rubrique(_sujet("economie", ["Serbie : explosion dans une usine d'explosifs près de Belgrade",
                                         "Explosions en Serbie : des morts et 700 blessés",
                                         "Serbie: une explosion dans une usine d'armement"]), R) == "international"
    # L'IA a raison et doit être suivie, même quand un pays étranger est cité
    assert _rubrique(_sujet("politique", ["Macron reçu en Algérie", "Le président Macron en visite d'État en Algérie"]), R) == "politique"
    assert _rubrique(_sujet("sport", ["Portugal - France : les Bleus s'imposent en match amical", "Football : victoire des Bleus au Portugal"]), R) == "sport"
    assert _rubrique(_sujet("justice", ["Procès en Belgique d'un réseau de trafic", "Belgique : verdict au tribunal de Bruxelles"]), R) == "justice"
    # Sans IA : mots-clés seuls
    assert _rubrique(_sujet("", ["Serbie : des milliers de manifestants à Belgrade"]), R) == "international"
    print("test_rubriques : OK")


if __name__ == "__main__":
    main()
