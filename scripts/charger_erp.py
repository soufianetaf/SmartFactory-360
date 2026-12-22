"""Charge les CSV de l'ERP dans la SQL database Fabric, avec un upsert (relançable sans doublon).

Exemple : set ERP_SQL_SERVER=... & set ERP_SQL_DATABASE=...
          python generateur/charger_erp.py data/erp/initial
          python generateur/charger_erp.py data/erp/increments/2026-11-30
"""
import csv
import os
import sys
from pathlib import Path

# Ordre imposé par les clés étrangères
TABLES = {"usines": "usine_id", "fours": "four_id", "produits": "produit_id", "clients": "client_id",
          "commandes": "commande_id", "lignes_commande": "ligne_id", "lots_production": "lot_id"}


def requete_merge(table, cle, colonnes):
    maj = ", ".join(f"t.{c} = s.{c}" for c in colonnes if c != cle)
    cols = ", ".join(colonnes)
    return (f"MERGE erp.{table} AS t USING #src AS s ON t.{cle} = s.{cle} "
            f"WHEN MATCHED THEN UPDATE SET {maj} "
            f"WHEN NOT MATCHED THEN INSERT ({cols}) VALUES ({', '.join('s.' + c for c in colonnes)});")


def charger(dossier, connexion):
    cur = connexion.cursor()
    cur.fast_executemany = True
    for table, cle in TABLES.items():
        fichier = Path(dossier) / f"{table}.csv"
        if not fichier.exists():
            continue
        with fichier.open(encoding="utf-8", newline="") as f:
            lecteur = csv.reader(f)
            colonnes = next(lecteur)
            lignes = list(lecteur)
        cur.execute("DROP TABLE IF EXISTS #src;")
        cur.execute(f"SELECT TOP 0 {', '.join(colonnes)} INTO #src FROM erp.{table};")
        cur.executemany(f"INSERT INTO #src VALUES ({', '.join('?' * len(colonnes))})", lignes)
        cur.execute(requete_merge(table, cle, colonnes))
        connexion.commit()
        print(f"{table}: {len(lignes)} lignes")


if __name__ == "__main__":
    import pyodbc
    cnx = pyodbc.connect("Driver={ODBC Driver 18 for SQL Server};"
                         f"Server={os.environ['ERP_SQL_SERVER']};Database={os.environ['ERP_SQL_DATABASE']};"
                         "Authentication=ActiveDirectoryInteractive;Encrypt=yes;")
    charger(sys.argv[1], cnx)
