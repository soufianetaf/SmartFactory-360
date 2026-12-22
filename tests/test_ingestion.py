"""Vérifie la configuration de l'ingestion et simule le chargement incrémental, sans Spark ni Fabric."""
import csv
import re
from pathlib import Path

import pytest

RACINE = Path(__file__).parents[1]
ERP = RACINE / "erp"


def lire(chemin):
    if not chemin.exists():
        return []
    with chemin.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


CONFIG = lire(RACINE / "config" / "ctl_tables.csv")


def test_config_correspond_a_l_erp():
    sql = (RACINE / "scripts" / "01_erp_tables.sql").read_text(encoding="utf-8")
    cles = dict(re.findall(r"CREATE TABLE erp\.(\w+) \(\s*(\w+) [^,]*PRIMARY KEY", sql))
    assert {t["table_source"]: t["cle"] for t in CONFIG} == cles
    assert {t["mode"] for t in CONFIG} <= {"complet", "incremental"}


def test_config_identique_dans_le_sql():
    sql = (RACINE / "scripts" / "02_controle.sql").read_text(encoding="utf-8")
    lignes = re.findall(r"^\('(\w+)', '(\w+)', '(\w+)', '(\w+)', (\d), (\d), '1900-01-01'\)", sql, re.M)
    assert lignes == [tuple(t.values()) for t in CONFIG]


@pytest.mark.skipif(not ERP.exists(), reason="Lancer d'abord : python scripts/generer.py --sortie .")
@pytest.mark.parametrize("table", [t for t in CONFIG if t["mode"] == "incremental"], ids=lambda t: t["table_source"])
def test_watermark_lit_exactement_les_lignes_modifiees(table):
    nom, cle = table["table_source"], table["cle"]
    source, watermark, lues = {}, "1900-01-01 00:00:00", {}

    for dossier in [ERP / "initial", *sorted((ERP / "increments").iterdir())]:
        arrivees = {r[cle]: r for r in lire(dossier / f"{nom}.csv")}
        source.update(arrivees)  # l'ERP ne garde que l'état actuel
        borne = max(r["updated_at"] for r in source.values())
        copiees = {k: r for k, r in source.items() if watermark < r["updated_at"] <= borne}
        assert copiees == arrivees, dossier.name
        watermark = borne
        # Relancer le même jour ne relit rien
        assert not [r for r in source.values() if watermark < r["updated_at"] <= borne]
        lues[dossier.name] = len(copiees)

    attendu = {"clients": 2, "commandes": 72, "lignes_commande": 69, "lots_production": 12, "produits": 0}
    assert lues["2026-11-30"] == attendu[nom]
