# Données sources SmartFactory 360

Données synthétiques et **brutes** : aucune n'est nettoyée. Les CSV et les capteurs contiennent des erreurs volontaires.

| Dossier | Contenu | Destination dans Fabric |
| --- | --- | --- |
| `erp/initial` | 7 tables, état au 30 novembre 2026 à 00:00 | SQL database |
| `erp/increments` | 14 jours, un dossier par jour | SQL database, un jour à la fois |
| `csv/qualite` | Contrôles qualité, un fichier par usine et par jour | Lakehouse, `Files/landing/qualite` |
| `csv/maintenance` | Ordres de maintenance, un fichier par mois | Lakehouse, `Files/landing/maintenance` |
| `eventstream_historique` | Mesures passées des fours (JSON Lines) | Lakehouse, `Files/landing/eventstream_historique` |
| `scripts` | Tables SQL, chargement ERP, simulateur temps réel, générateur | Ton ordinateur |

## 0. Recréer les données
Les données ne sont pas dans Git. Même graine = mêmes fichiers. Depuis la racine du projet :

    pip install -r scripts/requirements-local.txt
    python scripts/generer.py --sortie .

30 clients changent de ville et 3 produits changent de prix pendant les 14 jours d'incréments (test du SCD 2).
Ne charge jamais `verite_terrain/` dans Fabric : ce dossier contient les réponses attendues.

## 1. ERP
Crée une SQL database dans Fabric et exécute `scripts/01_erp_tables.sql`. Installe « ODBC Driver 18 for SQL Server ». Puis, dans PowerShell :

    pip install -r scripts/requirements-local.txt
    $env:ERP_SQL_SERVER="..."      # SQL database > Settings > Connection strings
    $env:ERP_SQL_DATABASE="..."
    python scripts/charger_erp.py erp/initial
    python scripts/charger_erp.py erp/increments/2026-11-30

## 2. CSV et historique des capteurs
Dépose les dossiers dans `Files/landing/` du Lakehouse.

## 3. Eventstream en direct
Crée un Eventstream avec une source « custom endpoint ». Teste d'abord sans envoyer :

    python scripts/simuler_flux.py --dry-run --messages 12 --intervalle 0

Puis envoie (onglet Event Hub > SAS Key Authentication pour les deux valeurs) :

    $env:EVENTSTREAM_CONNECTION="..."
    $env:EVENTSTREAM_NAME="..."
    python scripts/simuler_flux.py
    python scripts/simuler_flux.py --incident F03 --incident-apres 120

Arrête avec Ctrl+C. Ne publie jamais ces valeurs sur GitHub.

## 4. Tests des règles Silver
Les règles sont dans `src/transformations.py`. Il faut Java 17. Depuis la racine du projet :

    python -m venv .venv
    .venv\Scripts\python -m pip install -r requirements-dev.txt
    .venv\Scripts\python -m pytest -q

GitHub Actions lance les mêmes tests à chaque pull request.
