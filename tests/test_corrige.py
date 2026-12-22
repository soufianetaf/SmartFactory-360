"""Compare Silver au corrigé, sur toutes les données générées (réglages par défaut)."""
from pathlib import Path

import pytest

from src.transformations import COLONNES_QUALITE, nettoyer_qualite

RACINE = Path(__file__).parents[1]


@pytest.mark.skipif(not (RACINE / "csv").exists(), reason="Lancer d'abord : python scripts/generer.py --sortie .")
def test_nombres_attendus(spark):
    fichiers = [str(f) for f in sorted((RACINE / "csv" / "qualite").glob("*/*.csv"))]
    fichiers_lots = [str(f) for f in sorted((RACINE / "erp").glob("**/lots_production.csv"))]
    # Tout en texte : si Spark devinait les types, « N/A » pourrait devenir NULL
    brut = spark.read.csv(fichiers, header=True, schema=", ".join(f"{c} string" for c in COLONNES_QUALITE))
    lots = spark.read.csv(fichiers_lots, header=True)

    valides, rejets = (df.cache() for df in nettoyer_qualite(brut.cache(), lots.cache()))
    motifs = {r["motif_rejet"]: r["count"] for r in rejets.groupBy("motif_rejet").count().collect()}

    assert brut.count() == 1267
    assert lots.select("lot_id").distinct().count() == 1242
    assert valides.count() == 1192
    assert motifs == {"NB_REJETS_ILLISIBLE": 20, "NB_REJETS_NEGATIF": 19, "LOT_INCONNU": 17}
    # Rien de perdu ni de mal converti
    assert valides.where("resistance_mpa IS NULL OR date_controle IS NULL").count() == 0
    assert valides.select("defaut_principal").distinct().count() == 5
