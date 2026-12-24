"""Passage de Bronze à Silver : garder les bonnes versions, puis fusionner sans créer de doublons."""
from functools import reduce

from pyspark.sql import DataFrame, SparkSession, Window
from pyspark.sql import functions as F

# table ERP : colonnes qui identifient une ligne dans Silver
# clients et produits gardent toutes leurs versions : Gold en a besoin pour l'historique (SCD 2)
TABLES_ERP = {
    "usines": ["usine_id"],
    "fours": ["four_id"],
    "commandes": ["commande_id"],
    "lignes_commande": ["ligne_id"],
    "lots_production": ["lot_id"],
    "clients": ["client_id", "updated_at"],
    "produits": ["produit_id", "updated_at"],
}


def derniere_version(brut: DataFrame, cle: list[str]) -> DataFrame:
    """Une ligne par clé : la dernière modifiée dans l'ERP, puis la dernière copiée."""
    fenetre = Window.partitionBy(*cle).orderBy(F.col("updated_at").desc(), F.col("_ingested_at").desc())
    return brut.withColumn("_rang", F.row_number().over(fenetre)).where("_rang = 1").drop("_rang")


def fusionner(spark: SparkSession, source: DataFrame, table: str, cle: list[str],
              mettre_a_jour: bool = True) -> int:
    """MERGE : met à jour les lignes connues, ajoute les nouvelles. Renvoie le nombre de lignes de la table.

    mettre_a_jour=False : ajoute seulement les nouvelles, pour des mesures qui ne changent jamais.
    """
    if not spark.catalog.tableExists(table):
        source.write.format("delta").saveAsTable(table)
    else:
        from delta.tables import DeltaTable  # fourni par Fabric, absent des tests locaux

        meme_ligne = reduce(lambda a, b: a & b, [F.col(f"t.{c}") == F.col(f"s.{c}") for c in cle])
        # Une version plus ancienne ne doit jamais remplacer une version plus récente
        plus_recent = F.expr("s.updated_at >= t.updated_at") if "updated_at" in source.columns else None
        fusion = DeltaTable.forName(spark, table).alias("t").merge(source.alias("s"), meme_ligne)
        if mettre_a_jour:
            fusion = fusion.whenMatchedUpdateAll(plus_recent)
        fusion.whenNotMatchedInsertAll().execute()

    resultat = spark.read.table(table)
    lignes = resultat.count()
    if resultat.select(*cle).distinct().count() != lignes:
        raise ValueError(f"{table} : la clé {cle} n'est pas unique")
    return lignes
