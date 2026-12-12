"""Tests de la lecture des sondages (python -X utf8 -m tests.test_sondages).

Données au format exact du jeu Repère 2027 sur data.gouv.fr : un chiffre ne doit
être affiché que s'il passe tous les contrôles, jamais « à peu près ».
"""

import copy

from libra.sondages import _lignes, assembler, marge

LISTE = """﻿date_publication;date_publication_iso;institut;commanditaire;numero_notice;nb_hypotheses_1er_tour;vague_de_reference;principaux_enseignements;url_source
17 oct. 2026;2026-10-17;Elabe;BFMTV et La Tribune Dimanche;10324;6;oui;Terrain 14-16 octobre, 1 701 personnes dont 1 553 inscrits · Le Pen 32,5 · Philippe 16,5 · Glucksmann 15,5 · Mélenchon 15 · Retailleau 7 · Zemmour 3,5 · Tondelier 3 · Dupont-Aignan 2,5 · Villepin 2 · Roussel 1,5 · Arthaud 1 (hyp. 1 sur 6) · les six hypothèses totalisent 100;http://www.commission-des-sondages.fr/notices/10324.pdf
18 oct. 2026;2026-10-18;Cluster17;Le Point;10325;5;non;Terrain 14-15 octobre, 1 187 inscrits · Le Pen 31 à 35,5 · Mélenchon 18 à 20,5 · Inconnu Total 12 · Attal 17 (hyp. 5) — les cinq hypothèses totalisent 100;http://www.commission-des-sondages.fr/notices/10325.pdf
18 oct. 2026;2026-10-18;YouGov;Le HuffPost;10323;5;non;Terrain 12-15 octobre, 1 094 personnes dont 976 inscrites · chiffres non repris ici : Le Pen 40 · Mélenchon 20;http://www.commission-des-sondages.fr/notices/10323.pdf
15 oct. 2026;2026-10-15;Piège;Média X;1;1;non;Terrain 13-14 octobre, 978 inscrits · Le Pen 90 · Mélenchon 15;javascript:alert(1)
29 août 2026;2026-08-29;Elabe;BFMTV;;6;non;Le Pen 34 · Philippe 17 (hyp. 1 sur 6 testées);https://elabe.fr/x
"""
REFERENCE = """candidat;parti;intentions_vote_pct;institut;commanditaire;date_publication;date_publication_iso;terrain;echantillon;numero_notice;url_source
Marine Le Pen;RN;32,5;Elabe;BFMTV et La Tribune Dimanche;17 octobre 2026;2026-10-17;terrain 14-16 octobre 2026;1 553 inscrits;10324;http://www.commission-des-sondages.fr/notices/10324.pdf
Édouard Philippe;Horizons;16,5;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;http://www.commission-des-sondages.fr/notices/10324.pdf
Raphaël Glucksmann;Place publique;15,5;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Jean-Luc Mélenchon;LFI;15;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Bruno Retailleau;LR;7;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Gabriel Attal;Renaissance;4,5;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Éric Zemmour;Reconquête;3,5;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Marine Tondelier;Les Écologistes;3;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Nicolas Dupont-Aignan;DLF;2,5;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Dominique de Villepin;La France humaniste;2;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Fabien Roussel;PCF;1,5;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
Nathalie Arthaud;LO;1;Elabe;x;;2026-10-17;t;1 553 inscrits;10324;h
"""
DUELS = """candidat_a;score_a_pct;candidat_b;score_b_pct;institut;commanditaire;date_publication;date_publication_iso;numero_notice;url_source
M. Le Pen;52,5;É. Philippe;47,5;Elabe;BFMTV et La Tribune Dimanche;17 oct. 2026;2026-10-17;10324;http://www.commission-des-sondages.fr/notices/10324.pdf
J.-L. Mélenchon;31;M. Le Pen;69;Elabe;BFMTV;17 oct. 2026;2026-10-17;10324;http://www.commission-des-sondages.fr/notices/10324.pdf
M. Le Pen;60;R. Glucksmann;45;Elabe;BFMTV;17 oct. 2026;2026-10-17;10324;http://www.commission-des-sondages.fr/notices/10324.pdf
M. Le Pen;55;R. Glucksmann;45;Inconnu;X;17 oct. 2026;2026-10-17;99999;http://www.commission-des-sondages.fr/notices/99999.pdf
"""
EVOLUTION = """mois;candidat;parti;intentions_vote_pct;institut
Sept. 2026;J. Bardella;RN;35;Ifop
"""


def _donnees():
    return {"liste": _lignes(LISTE), "reference": _lignes(REFERENCE), "duels": _lignes(DUELS), "evolution": _lignes(EVOLUTION)}


def main():
    s = assembler(_donnees())
    r = s["reference"]
    assert r, "la vague de référence doit être affichée"
    assert [c["nom"] for c in r["candidats"][:2]] == ["Marine Le Pen", "Édouard Philippe"]
    assert sum(c["score"] for c in r["candidats"]) == 100 and len(r["candidats"]) == 11
    assert "Gabriel Attal" not in [c["nom"] for c in r["candidats"]], "Attal n'est pas dans l'hypothèse 1"
    assert r["n"] == 1553 and r["marge_max"] == 2.5 and r["candidats"][0]["marge"] == marge(32.5, 1553) == 2.3
    assert r["hypothese"] == "hyp. 1 sur 6" and r["candidats"][0]["parti"] == "RN"

    # Duels : sens remis dans l'ordre, noms complets, total faux ou mentions absentes écartés
    assert [(d["a"], d["score_a"], d["b"]) for d in s["duels"]] == [("Marine Le Pen", 69.0, "Jean-Luc Mélenchon"), ("Marine Le Pen", 52.5, "Édouard Philippe")], s["duels"]
    assert all(d["terrain"] == "14-16 octobre" for d in s["duels"])

    par_institut = {}
    for p in s["liste"]:  # le plus récent de chaque institut
        par_institut.setdefault(p["institut"], p)
    assert par_institut["YouGov"]["chiffres"] == [], "« chiffres non repris » doit être respecté"
    assert par_institut["Piège"]["lien"] == "" and par_institut["Piège"]["chiffres"] == [], "lien piégé ou mentions incomplètes"
    assert par_institut["Elabe"]["date"].month == 10
    aout = [p for p in s["liste"] if p["date"].month == 8][0]
    assert aout["chiffres"] == [], "sans terrain ni échantillon, aucun chiffre n'est repris"
    cluster = {c["nom"]: (c["min"], c["max"]) for c in par_institut["Cluster17"]["chiffres"]}
    assert cluster == {"Marine Le Pen": (31.0, 35.5), "Jean-Luc Mélenchon": (18.0, 20.5), "Gabriel Attal": (17.0, 17.0)}, cluster

    f = {c["nom"]: (c["min"], c["max"], c["nb"]) for c in s["fourchettes"]}
    assert f["Marine Le Pen"] == (31.0, 35.5, 2) and "Édouard Philippe" not in f, f  # un seul sondage : pas de fourchette
    # Mentions incomplètes : les chiffres disparaissent aussi du résumé affiché
    assert "90" not in par_institut["Piège"]["resume"] and "Terrain 13-14 octobre" in par_institut["Piège"]["resume"]
    assert "34" not in aout["resume"] and not aout["mentions_completes"]
    # La source dit que les hypothèses ne sont pas comparables : hors fourchette
    d = _donnees()
    d["liste"][1]["principaux_enseignements"] = d["liste"][1]["principaux_enseignements"].replace("Terrain 14-15 octobre, 1 187 inscrits", "Terrain 14-15 octobre, 1 187 inscrits · ce qui interdit de comparer les scores")
    assert assembler(d)["fourchettes"] == []
    # Duels : valeurs absurdes écartées
    d = _donnees()
    d["duels"][0]["score_a_pct"], d["duels"][0]["score_b_pct"] = "nan", "nan"
    d["duels"][1]["score_a_pct"], d["duels"][1]["score_b_pct"] = "-5", "105"
    assert assembler(d)["duels"] == []

    # Le résumé dit 32,5, le tableau dit 33 : la vague de référence disparaît
    d = _donnees()
    d["reference"][0]["intentions_vote_pct"] = "33"
    assert assembler(d)["reference"] is None
    # Une hypothèse qui ne totalise pas 100 n'est pas présentée comme complète
    d = _donnees()
    d["liste"][0]["principaux_enseignements"] = d["liste"][0]["principaux_enseignements"].replace("Arthaud 1 ", "Arthaud 3 ")
    assert assembler(d)["reference"] is None
    # Sources vides ou illisibles : rien, sans erreur
    assert assembler({"liste": [], "reference": [], "duels": [], "evolution": []}) is None
    assert assembler(copy.deepcopy({"liste": _lignes("n'importe quoi\n"), "reference": [], "duels": []})) is None
    print("test_sondages : OK")


if __name__ == "__main__":
    main()
