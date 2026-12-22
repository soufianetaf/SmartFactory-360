import pytest

from src.transformations import COLONNES_QUALITE, a_rejouer, nettoyer_qualite

BASE = {"controle_id": "Q1", "lot_id": "L1", "date_controle": "2026-12-14 02:46:22", "taille_echantillon": "500",
        "nb_rejets": "13", "defaut_principal": "FISSURE", "resistance_mpa": "9.94", "operateur": "OP05"}


def table(spark, colonnes, lignes):
    """Petite table de texte, écrite en SQL : bien plus rapide que createDataFrame sous Windows."""
    valeurs = ", ".join(
        "(" + ", ".join("CAST(NULL AS STRING)" if v is None else f"'{v}'" for v in ligne) + ")" for ligne in lignes)
    return spark.sql(f"SELECT * FROM VALUES {valeurs} AS t({', '.join(colonnes)})")


def brut(spark, *modifs):
    return table(spark, COLONNES_QUALITE, [[{**BASE, **m}[c] for c in COLONNES_QUALITE] for m in modifs])


@pytest.fixture(scope="module")
def lots(spark):
    return table(spark, ["lot_id"], [["L1"]])


def test_ligne_correcte_est_typee(spark, lots):
    valides, rejets = nettoyer_qualite(brut(spark, {}), lots)
    ligne = valides.selectExpr("*", "CAST(date_controle AS STRING) AS d").first()
    assert rejets.count() == 0
    assert (ligne.nb_rejets, ligne.taille_echantillon, ligne.resistance_mpa) == (13, 500, 9.94)
    assert ligne.d == "2026-12-14 02:46:22"


def test_quarantaine_avec_motif(spark, lots):
    # Un seul calcul Spark pour tous les cas : bien plus rapide qu'un test par cas
    cas = {
        "Q01": ({"nb_rejets": "N/A"}, "NB_REJETS_ILLISIBLE"),
        "Q02": ({"nb_rejets": None}, "NB_REJETS_ILLISIBLE"),
        "Q03": ({"nb_rejets": "-4"}, "NB_REJETS_NEGATIF"),
        "Q04": ({"nb_rejets": "501"}, "NB_REJETS_TROP_GRAND"),
        "Q05": ({"taille_echantillon": "?"}, "ECHANTILLON_ILLISIBLE"),
        "Q06": ({"date_controle": "hier"}, "DATE_ILLISIBLE"),
        "Q07": ({"date_controle": "32/13/2026 10:00"}, "DATE_ILLISIBLE"),
        "Q08": ({"lot_id": "L999999"}, "LOT_INCONNU"),
        None: ({}, "CONTROLE_ID_VIDE"),
    }
    donnees = brut(spark, *({**modif, "controle_id": cle} for cle, (modif, _) in cas.items()))
    valides, rejets = nettoyer_qualite(donnees, lots)
    assert valides.collect() == []
    assert {r.controle_id: r.motif_rejet for r in rejets.collect()} == {cle: motif for cle, (_, motif) in cas.items()}


def test_formats_corriges(spark, lots):
    valides, _ = nettoyer_qualite(brut(spark, {
        "resistance_mpa": "9,94", "date_controle": "14/12/2026 02:46", "defaut_principal": " fissure "}), lots)
    ligne = valides.selectExpr("*", "CAST(date_controle AS STRING) AS d").first()
    assert (ligne.resistance_mpa, ligne.d, ligne.defaut_principal) == (9.94, "2026-12-14 02:46:00", "FISSURE")


def test_doublon_garde_une_seule_ligne(spark, lots):
    valides, rejets = nettoyer_qualite(brut(spark, {}, {}), lots)
    assert (valides.count(), rejets.count()) == (1, 0)


def test_colonne_operateur_absente(spark, lots):
    valides, _ = nettoyer_qualite(brut(spark, {}).drop("operateur"), lots)
    assert valides.first().operateur is None


def test_rejeu_quand_le_lot_arrive(spark, lots):
    _, rejets = nettoyer_qualite(brut(spark, {"lot_id": "L2"}, {"controle_id": "Q2", "nb_rejets": "N/A"}), lots)
    lots_apres = table(spark, ["lot_id"], [["L1"], ["L2"]])
    valides, encore = nettoyer_qualite(a_rejouer(rejets), lots_apres)
    assert [r.controle_id for r in valides.collect()] == ["Q1"]
    assert encore.count() == 0
