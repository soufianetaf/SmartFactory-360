"""Lecture des fichiers de landing vers Bronze : seulement les nouveaux fichiers, sans rien corriger."""
from pathlib import Path

from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

# table Bronze : (dossier dans landing, format, colonnes)
# CSV entièrement en texte : si Spark devinait les types, « N/A » deviendrait NULL et l'anomalie serait invisible
SOURCES = {
    "controles_qualite": ("qualite", "csv",
                          "controle_id string, lot_id string, date_controle string, taille_echantillon string, "
                          "nb_rejets string, defaut_principal string, resistance_mpa string, operateur string"),
    "maintenance": ("maintenance", "csv",
                    "ordre_id string, four_id string, type string, date_ouverture string, duree_min string, "
                    "cout_mad string, commentaire string"),
    "capteurs": ("eventstream_historique", "json",
                 "event_id string, four_id string, event_time string, temperature double, humidite_pct double, "
                 "vibration_mm_s double, unite string, ingest_time string"),
}
EXTENSIONS = {"csv": {".csv"}, "json": {".json", ".jsonl"}}


def lire_nouveaux(spark: SparkSession, landing: str, table: str, deja_lus: DataFrame | None = None,
                  landing_spark: str | None = None) -> DataFrame | None:
    """Lignes des fichiers jamais lus, ou None s'il n'y a aucun nouveau fichier.

    landing : chemin local, pour lister les fichiers (dans Fabric : /lakehouse/default/Files/landing).
    landing_spark : le même dossier vu par Spark (dans Fabric : Files/landing), si le chemin est différent.
    deja_lus : la table Bronze existante ; sa colonne _source_file donne les fichiers déjà copiés.
    Un fichier modifié sans changer de nom n'est donc pas relu.
    """
    dossier, format_, schema = SOURCES[table]
    racine = Path(landing)
    # Nom relatif, par exemple qualite/date=2026-09-01/x.csv : le même dans tous les workspaces
    noms = {f.relative_to(racine).as_posix() for f in (racine / dossier).rglob("*") if f.suffix in EXTENSIONS[format_]}
    if deja_lus is not None:
        noms -= {r._source_file for r in deja_lus.select("_source_file").distinct().collect()}
    if not noms:
        return None

    chemins = [f"{landing_spark or racine.as_posix()}/{nom}" for nom in sorted(noms)]
    # Les anciens fichiers qualité n'ont pas la 8e colonne : operateur y est vide
    lecteur = spark.read.schema(schema)
    df = lecteur.option("header", "true").csv(chemins) if format_ == "csv" else lecteur.json(chemins)
    return df.select("*", F.regexp_extract("_metadata.file_path", f"/({dossier}/.*)$", 1).alias("_source_file"),
                     F.current_timestamp().alias("_ingested_at"))
