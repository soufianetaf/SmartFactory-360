"""Versions gardées dans Silver, sur les vraies données : chargement initial + 30 novembre."""
from pathlib import Path

import pytest
from pyspark.sql import functions as F

from src.silver import TABLES_ERP, derniere_version
from src.transformations import nettoyer_qualite
from src.ingestion import lire_nouveaux

RACINE = Path(__file__).parents[1]
pytestmark = pytest.mark.skipif(not (RACINE / "erp").exists(), reason="lancer scripts/generer.py d'abord")


def bronze(spark, table):
    """Reproduit bronze.<table> après deux exécutions du pipeline."""
    jours = [RACINE / "erp/initial", RACINE / "erp/increments/2026-11-30"]
    chemins = [str(j / f"{table}.csv") for j in jours if (j / f"{table}.csv").exists()]
    return (spark.read.option("header", "true").csv(chemins)
            .withColumn("_ingested_at", F.input_file_name()))  # « initial » > « increments » : piège volontaire


def test_commandes_une_ligne_a_jour(spark):
    df = derniere_version(bronze(spark, "commandes"), TABLES_ERP["commandes"]).cache()
    assert df.count() == 2932  # 2 905 + 27 nouvelles ; les 45 modifiées ne s'ajoutent pas
    assert df.where("commande_id = 'CMD0002761'").first().statut == "LIVREE"


def test_clients_gardent_leurs_versions(spark):
    df = derniere_version(bronze(spark, "clients"), TABLES_ERP["clients"]).cache()
    assert df.count() == 202  # 200 clients + 2 déménagements
    villes = [r.ville for r in df.where("client_id = 'C0121'").orderBy("updated_at").collect()]
    assert villes == ["Fès", "Tanger"]


def test_qualite_sans_perte(spark):
    """Les fichiers qualité vont jusqu'au 13 décembre, mais l'ERP s'arrête au 30 novembre."""
    lots = derniere_version(bronze(spark, "lots_production"), TABLES_ERP["lots_production"])
    brut = lire_nouveaux(spark, str(RACINE / "csv"), "controles_qualite")
    valides, rejets = nettoyer_qualite(brut, lots)
    motifs = {r.motif_rejet: r["count"] for r in rejets.groupBy("motif_rejet").count().collect()}
    print("valides", valides.count(), motifs, "lots", lots.count())
    assert valides.count() + sum(motifs.values()) == 1248
    assert motifs["LOT_INCONNU"] > 17  # les lots de décembre ne sont pas encore arrivés
