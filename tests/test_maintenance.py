"""Nettoyage des ordres de maintenance."""
from decimal import Decimal

from pyspark.sql import functions as F

from src.transformations import nettoyer_maintenance


def test_maintenance_typee_sans_doublon(spark):
    brut = spark.sql("""SELECT * FROM VALUES
        ('OT1', 'F02', 'correctif ', '2026-09-04 12:30:00', '200', '3063.91', 'a'),
        ('OT1', 'F02', 'correctif ', '2026-09-04 12:30:00', '200', '3063.91', 'a'),
        ('OT2', 'F03', 'PREVENTIF', '05/09/2026 08:00', '60', '100,5', 'b')
        AS t(ordre_id, four_id, type, date_ouverture, duree_min, cout_mad, commentaire)""")
    un, deux = (nettoyer_maintenance(brut).withColumn("date_ouverture", F.col("date_ouverture").cast("string"))
                .orderBy("ordre_id").collect())
    assert (un.type, un.duree_min, un.cout_mad) == ("CORRECTIF", 200, Decimal("3063.91"))
    assert (deux.date_ouverture, deux.cout_mad) == ("2026-09-05 08:00:00", Decimal("100.50"))
