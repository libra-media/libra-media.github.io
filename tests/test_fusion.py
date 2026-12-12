"""Test de la fusion des sujets en double (python -m tests.test_fusion)."""

from datetime import datetime, timedelta, timezone

from libra.regroupement import _fusionner_doublons

T0 = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)


def _sujet(titres, medias, h=0):
    arts = [{"id": f"{m}-{t}", "titre": t, "media": m, "date": (T0 - timedelta(hours=h)).isoformat()} for t, m in zip(titres, medias)]
    return {"id": titres[0], "titre": titres[0], "articles": arts, "medias": sorted(set(medias)),
            "nb_medias": len(set(medias)), "date": arts[0]["date"]}


def main():
    # Corpus : « Lecornu » est partout (nom courant), « Kolinka » est rare
    bruit = [_sujet([f"Lecornu annonce la mesure numéro {i} sur le sujet {i}"], [f"N{i}"]) for i in range(600)]
    a = _sujet(["Mort de Ginette Kolinka, rescapée de la Shoah", "Ginette Kolinka est morte à 101 ans"], ["A", "B"])
    b = _sujet(["Ginette Kolinka : hommage national pour la rescapée de la Shoah", "Hommage à Ginette Kolinka"], ["C", "D"])
    c = _sujet(["Budget : Lecornu déclenche le 49.3 à l'Assemblée", "Lecornu engage le 49.3 sur le budget"], ["A", "B"])
    d = _sujet(["Budget : Lecornu échappe à la censure à l'Assemblée", "Censure rejetée, Lecornu sauve le budget"], ["C", "D"])
    e = _sujet(["EN DIRECT - Ginette Kolinka : suivez l'hommage", "En direct : hommage à Ginette Kolinka"], ["E", "F"])
    sujets = [a, b, c, d, e] + bruit
    articles = [x for s in sujets for x in s["articles"]]
    res = _fusionner_doublons(sujets, articles)
    kolinka = [s for s in res if any("Kolinka" in x["titre"] for x in s["articles"]) and not any("DIRECT" in x["titre"] for x in s["articles"])]
    assert len(kolinka) == 1 and kolinka[0]["nb_medias"] == 4, "les deux sujets Kolinka doivent être réunis"
    assert any(s is e for s in res), "un direct ne doit jamais être fusionné"
    assert any(s is c for s in res) and any(s is d for s in res), "deux événements liés par un nom courant ne doivent pas être fusionnés"
    print("TEST FUSION OK")


if __name__ == "__main__":
    main()
