"""Article Libra : lecture de la réponse de l'IA et garde-fou des faits recoupés
(python -X utf8 -m tests.test_resume)."""

from libra.resume import _analyser, _complet, verifier_faits

A = lambda media, titre, extrait="": {"media": media, "titre": titre, "extrait": extrait}
SUJET = {"articles": [
    A("BFMTV", "Serbie : une explosion dans une usine d'armement fait au moins 700 blessés"),
    A("Le Parisien", "Explosions dans une usine d'explosifs près de Belgrade : des morts et des centaines de blessés"),
    A("France 24", "Serbie : l'usine Prva Iskra touchée par des explosions, 700 blessés"),
    A("Médiapart", "Serbie : explosion meurtrière dans une usine d'explosifs"),
    A("L'Indépendant", "Explosion en Serbie : une secousse de magnitude 2,8 enregistrée"),
]}


def main():
    # Puces en « * » et numérotées, titres de partie décorés : rien ne doit se coller
    rep = """**TITRE :** Serbie : explosion dans une usine
**Résumé** : Plusieurs explosions ont touché une usine près de Belgrade.
**Essentiel** : Une usine d'explosifs a explosé en Serbie.
**FAITS (recoupés)** :
* Environ 700 personnes ont été blessées (BFMTV, France 24)
* Une secousse de magnitude 2,8 a été enregistrée (L'Indépendant)
1. L'explosion a eu lieu dans une usine d'explosifs (Le Parisien, Mediapart)
2) Le président serbe s'est rendu sur place (BFMTV, Le Parisien)
INCONNUES : aucune
"""
    s = _analyser(rep)
    assert s["essentiel"] == "Une usine d'explosifs a explosé en Serbie.", s["essentiel"]
    assert len(s["faits"]) == 4 and s["inconnues"] == [], s
    s = verifier_faits(s, SUJET)
    faits = " | ".join(s["faits"])
    assert "700 personnes" in faits, "fait recoupé par deux médias qui le disent : gardé"
    assert "usine d'explosifs (Le Parisien, Mediapart)" in faits, "accents : « Mediapart » = « Médiapart »"
    assert "magnitude" not in faits, "un seul média : écarté"
    assert "président serbe" not in faits, "fait prêté à des médias qui ne le disent pas : écarté"

    # Un seul mot en commun (« usine ») ne suffit pas à prêter un fait à un média
    assert verifier_faits({"faits": ["Le président serbe s'est rendu sur place près de l'usine (BFMTV, Le Parisien)"]}, SUJET)["faits"] == []

    # « France 24 » ne compte pas en plus pour un média « France »
    sujet = {"articles": SUJET["articles"] + [A("France", "Serbie : 700 blessés dans une usine")]}
    s = verifier_faits({"faits": ["Environ 700 personnes ont été blessées dans l'usine (France 24)"]}, sujet)
    assert s["faits"] == [], s

    # Un média que l'IA n'a pas vu (au-delà des 20 premiers articles) ne compte pas
    loin = {"articles": [A(f"Média {i}", "Autre sujet sans rapport") for i in range(20)] + [A("BFMTV", "700 blessés en Serbie"), A("RTL", "700 blessés en Serbie")]}
    assert verifier_faits({"faits": ["700 blessés en Serbie (BFMTV, RTL)"]}, loin)["faits"] == []

    # Neuf journaux d'un même groupe ne font qu'une source ; deux groupes différents, si
    groupe = {"articles": [dict(A(m, "Serbie : état d'urgence déclaré après l'explosion de l'usine"), groupe="EBRA") for m in ("Le Progrès", "Le Dauphiné libéré", "L'Alsace")]
              + [A("Le Monde", "Serbie : état d'urgence déclaré après l'explosion")]}
    fait = "Les autorités serbes ont déclaré l'état d'urgence après l'explosion"
    assert verifier_faits({"faits": [fait + " (Le Progrès, Le Dauphiné libéré, L'Alsace)"]}, groupe)["faits"] == []
    assert verifier_faits({"faits": [fait + " (Le Progrès, Le Monde)"]}, groupe)["faits"] != []

    # Une liste dans DIVERGENCES devient un paragraphe, sans tirets
    d = _analyser("RÉSUMÉ: x\nDIVERGENCES:\n- Le Figaro parle de 8 morts.\n- Sud Ouest cite 700 blessés.")
    assert d["divergences"] == "Le Figaro parle de 8 morts. Sud Ouest cite 700 blessés.", d["divergences"]

    # Année devinée par l'IA (absente des sources, pas l'année en cours) : retirée
    from libra.resume import corriger_annees
    from datetime import datetime
    an = datetime.now().year
    s = corriger_annees({"resume": f"Il a démissionné le 12 décembre {an - 1}. Le procès de mars 2019 est cité.", "faits": [f"Vote le 3 mars {an}", f"Inscription avant le 12 mars {an + 1}"]},
                        {"articles": [A("X", "Procès de 2019 : rappel")]})
    assert s["resume"] == "Il a démissionné le 12 décembre. Le procès de mars 2019 est cité.", s["resume"]
    assert s["faits"] == [f"Vote le 3 mars {an}", f"Inscription avant le 12 mars {an + 1}"], "une année à venir reste"

    # Format : un sujet déjà demandé au nouveau format n'est pas redemandé, même si l'IA a omis une partie
    from libra.resume import FORMAT
    assert not _complet({"resume": "x"}) and not _complet({"resume": "x", "format": FORMAT - 1}) and _complet({"resume": "x", "format": FORMAT})
    print("test_resume : OK")


if __name__ == "__main__":
    main()
