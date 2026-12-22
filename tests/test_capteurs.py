import pytest

from src.transformations import nettoyer_capteurs, surchauffe_par_lot


@pytest.fixture(scope="module")
def brut(spark):
    return spark.sql("""SELECT * FROM VALUES
        ('E1', 'F01', '2026-09-01 11:50:00', 950.0D, 12.0D, 2.2D, 'C', '2026-09-01 12:15:00'),
        ('E1', 'F01', '2026-09-01 11:50:00', 950.0D, 12.0D, 2.2D, 'C', '2026-09-01 12:15:00'),
        ('E2', 'F01', '2026-09-01 12:00:00', 1652.0D, 12.0D, 2.2D, 'F', '2026-09-01 12:00:03'),
        ('E3', 'F01', '2026-09-01 12:05:00', CAST(NULL AS DOUBLE), 12.0D, 2.2D, 'C', '2026-09-01 12:05:02'),
        ('E4', 'F01', '2026-09-01 11:45:00', 925.0D, 12.0D, 2.2D, 'C', '2026-09-01 11:45:02')
        AS t(event_id, four_id, event_time, temperature, humidite_pct, vibration_mm_s, unite, ingest_time)""")


def test_nettoyage(brut):
    # E1 en double : gardé une fois ; E2 converti ; E3 vide : écarté
    lignes = [(r.event_id, r.temperature_c) for r in nettoyer_capteurs(brut).collect()]
    assert sorted(lignes) == [("E1", 950.0), ("E2", 900.0), ("E4", 925.0)]


def test_surchauffe_selon_heure_de_mesure(spark, brut):
    lots = spark.sql("""SELECT * FROM VALUES
        ('L1', 'F01', 'BR06', '2026-09-01 00:00:00', '2026-09-01 12:00:00'),
        ('L2', 'F01', 'BR06', '2026-09-01 12:00:00', '2026-09-02 00:00:00'),
        ('L3', 'F02', 'BR06', '2026-09-01 00:00:00', '2026-09-01 12:00:00')
        AS t(lot_id, four_id, produit_id, debut_cuisson, fin_cuisson)""")
    # Deux versions du même produit : les mesures ne doivent pas être comptées deux fois
    produits = spark.sql("SELECT * FROM VALUES ('BR06', '900'), ('BR06', '900') AS t(produit_id, temp_consigne_c)")

    resultat = {r.lot_id: (r.nb_mesures, r.minutes_surchauffe)
                for r in surchauffe_par_lot(nettoyer_capteurs(brut), lots, produits).collect()}
    # L1 : la mesure de 11 h 50, arrivée à 12 h 15, compte ici ; 925 °C est pile au seuil, donc normal
    # L3 : aucun capteur, mais le lot reste visible
    assert resultat == {"L1": (2, 5), "L2": (1, 0), "L3": (0, 0)}
