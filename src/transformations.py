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


def nettoyer_capteurs(brut: DataFrame) -> DataFrame:
    """Mesures des fours : une ligne par event_id, température en Celsius.

    Les températures vides (ou d'unité inconnue) sont écartées : elles restent visibles dans Bronze.
    Les messages en retard sont gardés, car on classe selon event_time et non selon l'heure d'arrivée.
    """
    celsius = (F.when(F.col("unite") == "C", F.col("temperature"))
                .when(F.col("unite") == "F", (F.col("temperature") - 32) * 5 / 9))
    techniques = [c for c in brut.columns if c.startswith("_")]
    return (_dedoublonner(brut, "event_id")
            .withColumn("temperature_c", F.round(celsius, 1))
            .where("temperature_c IS NOT NULL")
            .select("event_id", "four_id", F.expr("try_cast(event_time AS TIMESTAMP)").alias("event_time"),
                    "temperature_c", "humidite_pct", "vibration_mm_s",
                    F.expr("try_cast(ingest_time AS TIMESTAMP)").alias("ingest_time"), *techniques))


def surchauffe_par_lot(capteurs: DataFrame, lots: DataFrame, produits: DataFrame,
                       marge_c: float = 25, pas_min: int = 5) -> DataFrame:
    """Minutes passées au-dessus de la consigne du produit + marge, pour chaque lot.

    pas_min : minutes entre deux mesures d'un même four ; chaque mesure trop chaude compte pour ce temps.
    """
    # Silver garde toutes les versions d'un produit (SCD 2) ; seul le prix change, pas la consigne
    consignes = produits.dropDuplicates(["produit_id"]).selectExpr(
        "produit_id", "CAST(temp_consigne_c AS DOUBLE) AS consigne_c")
    cuissons = lots.selectExpr(
        "lot_id", "four_id", "produit_id",
        "CAST(debut_cuisson AS TIMESTAMP) AS debut", "CAST(fin_cuisson AS TIMESTAMP) AS fin"
    ).join(F.broadcast(consignes), "produit_id", "left")

    m, c = capteurs.alias("m"), cuissons.alias("c")
    # Début inclus, fin exclue : une mesure prise à 12 h 00 appartient au lot suivant
    pendant = ((F.col("m.four_id") == F.col("c.four_id"))
               & (F.col("m.event_time") >= F.col("c.debut")) & (F.col("m.event_time") < F.col("c.fin")))
    ecart = F.col("m.temperature_c") - F.col("c.consigne_c")
    return (c.join(m, pendant, "left")
            .groupBy("c.lot_id", "c.four_id")
            .agg(F.count("m.event_id").alias("nb_mesures"),
                 (F.count(F.when(ecart > marge_c, 1)) * pas_min).alias("minutes_surchauffe"),
                 F.round(F.max(ecart), 1).alias("ecart_max_c")))


def nettoyer_maintenance(brut: DataFrame) -> DataFrame:
    """Ordres de maintenance : une ligne par ordre, avec les bons types."""
    techniques = [c for c in brut.columns if c.startswith("_")]
    return _dedoublonner(brut, "ordre_id").select(
        F.trim("ordre_id").alias("ordre_id"), F.trim("four_id").alias("four_id"), F.upper(F.trim("type")).alias("type"),
        _date("date_ouverture").alias("date_ouverture"),
        F.expr("try_cast(trim(duree_min) AS INT)").alias("duree_min"),
        F.expr("try_cast(replace(trim(cout_mad), ',', '.') AS DECIMAL(12,2))").alias("cout_mad"),
        "commentaire", *techniques)
