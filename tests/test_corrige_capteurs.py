"""Compare les capteurs et la surchauffe au corrigé, sur toutes les données générées (réglages par défaut)."""
import csv
import json
from pathlib import Path

import pytest

from src.transformations import nettoyer_capteurs, surchauffe_par_lot

RACINE = Path(__file__).parents[1]
VERITE = RACINE / "verite_terrain"
SCHEMA = ("event_id string, four_id string, event_time string, temperature double, humidite_pct double, "
          "vibration_mm_s double, unite string, ingest_time string")


@pytest.mark.skipif(not VERITE.exists(), reason="Lancer d'abord : python scripts/generer.py --sortie .")
def test_surchauffes_du_corrige(spark):
    controles = json.loads((VERITE / "rapport.json").read_text(encoding="utf-8"))["anomalies_et_controles"]
    with (VERITE / "lots_surchauffe.csv").open(encoding="utf-8") as f:
        verite = {r["lot_id"]: int(r["minutes_surchauffe"]) for r in csv.DictReader(f)}

    fichiers = [str(f) for f in sorted((RACINE / "eventstream_historique").glob("*/*.jsonl"))]
    lots = spark.read.csv([str(f) for f in sorted((RACINE / "erp").glob("**/lots_production.csv"))], header=True)
    produits = spark.read.csv(str(RACINE / "erp" / "initial" / "produits.csv"), header=True)

    capteurs = nettoyer_capteurs(spark.read.schema(SCHEMA).json(fichiers)).cache()
    bilan = capteurs.selectExpr("count(*) AS n", "max(temperature_c) AS maxi",
                                "count_if(event_time IS NULL OR ingest_time IS NULL) AS sans_date").first()
    assert bilan.n == controles["capteurs_evenements_uniques"] - controles["capteurs_temperature_vide"]
    assert bilan.maxi < 1200  # plus aucun Fahrenheit
    assert bilan.sans_date == 0

    lignes = surchauffe_par_lot(capteurs, lots, produits).collect()
    connus = {r.lot_id for r in lignes}
    detectes = {r.lot_id: r.minutes_surchauffe for r in lignes if r.minutes_surchauffe > 0}
    attendus = {lot: minutes for lot, minutes in verite.items() if lot in connus}
    assert len(connus) == 1242
    assert detectes.keys() == attendus.keys()
    assert len(detectes) == 80
    # Une mesure toutes les 5 minutes : la durée est approchée, à quelques mesures près
    assert max(abs(detectes[lot] - attendus[lot]) for lot in attendus) <= 15
