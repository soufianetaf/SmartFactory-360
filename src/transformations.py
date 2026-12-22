"""Règles de nettoyage Silver de SmartFactory 360.

Les notebooks Fabric lisent les données, appellent ces fonctions, puis écrivent le résultat.
"""
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

COLONNES_QUALITE = ["controle_id", "lot_id", "date_controle", "taille_echantillon", "nb_rejets",
                    "defaut_principal", "resistance_mpa", "operateur"]


def _date(colonne):
    """Lit une date ISO ou française ; renvoie NULL si elle est illisible."""
    c = F.trim(F.col(colonne))
    iso = F.expr(f"try_to_timestamp(trim({colonne}), 'yyyy-MM-dd HH:mm:ss')")
    francaise = F.expr(f"try_to_timestamp(trim({colonne}), 'dd/MM/yyyy HH:mm')")
    return (F.when(c.rlike(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$"), iso)
            .when(c.rlike(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$"), francaise))


def _dedoublonner(df, cle):
    """Garde une ligne par clé, la plus récente si la date de chargement est connue."""
    # Sans clé, on compare la ligne entière : deux lignes différentes ne doivent pas se confondre
    groupe = F.coalesce(F.col(cle), F.to_json(F.struct(*df.columns)))
    ordre = [F.col("_ingested_at").desc()] if "_ingested_at" in df.columns else []
    ordre.append(F.to_json(F.struct(*df.columns)))
    fenetre = Window.partitionBy(groupe).orderBy(*ordre)
    return df.withColumn("_rang", F.row_number().over(fenetre)).where("_rang = 1").drop("_rang")


def nettoyer_qualite(brut: DataFrame, lots: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Sépare les contrôles qualité en (valides, rejets).

    - valides : colonnes typées et corrigées ;
    - rejets : valeurs brutes inchangées + motif_rejet, pour pouvoir rejouer la ligne plus tard.
    """
    if "operateur" not in brut.columns:  # colonne absente des premiers fichiers
        brut = brut.withColumn("operateur", F.lit(None).cast("string"))

    connus = lots.select(F.col("lot_id").alias("_lot_connu")).distinct()
    df = (_dedoublonner(brut, "controle_id")
          .withColumn("_date", _date("date_controle"))
          .withColumn("_taille", F.expr("try_cast(trim(taille_echantillon) AS INT)"))
          .withColumn("_rejets", F.expr("try_cast(trim(nb_rejets) AS INT)"))
          .join(connus, F.trim("lot_id") == F.col("_lot_connu"), "left"))

    motif = (F.when(F.col("controle_id").isNull(), "CONTROLE_ID_VIDE")
             .when(F.col("_rejets").isNull(), "NB_REJETS_ILLISIBLE")
             .when(F.col("_rejets") < 0, "NB_REJETS_NEGATIF")
             .when(F.col("_taille").isNull(), "ECHANTILLON_ILLISIBLE")
             .when(F.col("_rejets") > F.col("_taille"), "NB_REJETS_TROP_GRAND")
             .when(F.col("_date").isNull(), "DATE_ILLISIBLE")
             # En dernier : seul ce motif est rejoué, la ligne doit donc être correcte par ailleurs
             .when(F.col("_lot_connu").isNull(), "LOT_INCONNU"))
    df = df.withColumn("motif_rejet", motif)

    techniques = [c for c in brut.columns if c.startswith("_")]
    valides = df.where("motif_rejet IS NULL").select(
        "controle_id",
        F.trim("lot_id").alias("lot_id"),
        F.col("_date").alias("date_controle"),
        F.col("_taille").alias("taille_echantillon"),
        F.col("_rejets").alias("nb_rejets"),
        F.upper(F.trim("defaut_principal")).alias("defaut_principal"),
        F.expr("try_cast(replace(trim(resistance_mpa), ',', '.') AS DOUBLE)").alias("resistance_mpa"),
        "operateur",
        *techniques)
    rejets = df.where("motif_rejet IS NOT NULL").select(*COLONNES_QUALITE, *techniques, "motif_rejet")
    return valides, rejets


def a_rejouer(quarantaine: DataFrame) -> DataFrame:
    """Lignes à retester à chaque exécution : leur lot est peut-être arrivé depuis."""
    return quarantaine.where("motif_rejet = 'LOT_INCONNU'").drop("motif_rejet")
