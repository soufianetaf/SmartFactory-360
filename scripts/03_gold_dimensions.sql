-- Warehouse wh_gold : les six dimensions du modèle en étoile
-- Relançable : ce qui existe déjà est conservé. Exécuter tout le fichier, sans rien sélectionner.
IF SCHEMA_ID('gold') IS NULL EXEC('CREATE SCHEMA gold');
GO
IF SCHEMA_ID('stg') IS NULL EXEC('CREATE SCHEMA stg');
GO
-- 1. Tables
IF OBJECT_ID('gold.dim_client') IS NULL
CREATE TABLE gold.dim_client (
    client_key INT NOT NULL, client_id VARCHAR(10) NOT NULL, raison_sociale VARCHAR(200) NOT NULL,
    segment VARCHAR(50) NOT NULL, ville VARCHAR(100) NOT NULL, email VARCHAR(200), telephone VARCHAR(20),
    valide_du DATETIME2(0) NOT NULL, valide_au DATETIME2(0) NOT NULL, est_actif INT NOT NULL);
GO
IF OBJECT_ID('gold.dim_produit') IS NULL
CREATE TABLE gold.dim_produit (
    produit_key INT NOT NULL, produit_id VARCHAR(10) NOT NULL, libelle VARCHAR(200) NOT NULL,
    famille VARCHAR(100) NOT NULL, temp_consigne_c INT, prix_vente_mad DECIMAL(10,2),
    valide_du DATETIME2(0) NOT NULL, valide_au DATETIME2(0) NOT NULL, est_actif INT NOT NULL);
GO
IF OBJECT_ID('gold.dim_four') IS NULL
CREATE TABLE gold.dim_four (
    four_key INT NOT NULL, four_id VARCHAR(10) NOT NULL, four VARCHAR(100) NOT NULL, annee_mise_service INT,
    usine_id VARCHAR(10) NOT NULL, usine VARCHAR(200) NOT NULL, ville_usine VARCHAR(100) NOT NULL);
GO
IF OBJECT_ID('gold.dim_defaut') IS NULL
CREATE TABLE gold.dim_defaut (defaut_key INT NOT NULL, defaut VARCHAR(50) NOT NULL);
GO
IF OBJECT_ID('gold.dim_statut') IS NULL
CREATE TABLE gold.dim_statut (statut_key INT NOT NULL, statut VARCHAR(20) NOT NULL);
GO
IF OBJECT_ID('gold.dim_date') IS NULL
CREATE TABLE gold.dim_date (
    date_key INT NOT NULL, date_jour DATE NOT NULL, annee INT NOT NULL, trimestre INT NOT NULL, mois INT NOT NULL,
    nom_mois VARCHAR(20) NOT NULL, jour_semaine INT NOT NULL, nom_jour VARCHAR(20) NOT NULL, est_weekend INT NOT NULL);
GO
-- 2. Lignes fixes. Le numéro -1 veut dire « Inconnu » : un fait sans correspondance n'est jamais perdu.
IF NOT EXISTS (SELECT 1 FROM gold.dim_client WHERE client_key = -1)
INSERT INTO gold.dim_client (client_key, client_id, raison_sociale, segment, ville, valide_du, valide_au, est_actif)
VALUES (-1, 'INCONNU', 'Inconnu', 'Inconnu', 'Inconnu', '1900-01-01', '9999-12-31', 1);
GO
IF NOT EXISTS (SELECT 1 FROM gold.dim_produit WHERE produit_key = -1)
INSERT INTO gold.dim_produit (produit_key, produit_id, libelle, famille, valide_du, valide_au, est_actif)
VALUES (-1, 'INCONNU', 'Inconnu', 'Inconnu', '1900-01-01', '9999-12-31', 1);
GO
IF NOT EXISTS (SELECT 1 FROM gold.dim_four WHERE four_key = -1)
INSERT INTO gold.dim_four (four_key, four_id, four, usine_id, usine, ville_usine)
VALUES (-1, 'INCONNU', 'Inconnu', 'INCONNU', 'Inconnu', 'Inconnu');
GO
IF NOT EXISTS (SELECT 1 FROM gold.dim_defaut)
INSERT INTO gold.dim_defaut (defaut_key, defaut) VALUES
(-1, 'Inconnu'), (1, 'FISSURE'), (2, 'ECLAT'), (3, 'DEFORMATION'), (4, 'COULEUR'), (5, 'SURCUISSON');
GO
IF NOT EXISTS (SELECT 1 FROM gold.dim_statut)
INSERT INTO gold.dim_statut (statut_key, statut) VALUES
(-1, 'Inconnu'), (1, 'CREEE'), (2, 'EXPEDIEE'), (3, 'LIVREE'), (4, 'ANNULEE');
GO
-- Tous les jours de 2026 et 2027
IF NOT EXISTS (SELECT 1 FROM gold.dim_date)
INSERT INTO gold.dim_date (date_key, date_jour, annee, trimestre, mois, nom_mois, jour_semaine, nom_jour, est_weekend)
SELECT YEAR(j.d) * 10000 + MONTH(j.d) * 100 + DAY(j.d), j.d, YEAR(j.d), DATEPART(QUARTER, j.d), MONTH(j.d),
       CASE MONTH(j.d) WHEN 1 THEN 'janvier' WHEN 2 THEN 'février' WHEN 3 THEN 'mars' WHEN 4 THEN 'avril'
            WHEN 5 THEN 'mai' WHEN 6 THEN 'juin' WHEN 7 THEN 'juillet' WHEN 8 THEN 'août' WHEN 9 THEN 'septembre'
            WHEN 10 THEN 'octobre' WHEN 11 THEN 'novembre' ELSE 'décembre' END,
       j.n % 7 + 1,
       CASE j.n % 7 WHEN 0 THEN 'lundi' WHEN 1 THEN 'mardi' WHEN 2 THEN 'mercredi' WHEN 3 THEN 'jeudi'
            WHEN 4 THEN 'vendredi' WHEN 5 THEN 'samedi' ELSE 'dimanche' END,
       CASE WHEN j.n % 7 >= 5 THEN 1 ELSE 0 END
FROM (SELECT DATEADD(DAY, x.i, CAST('2026-01-01' AS DATE)) AS d,
             x.i + 3 AS n  -- le 1er janvier 2026 est un jeudi ; n % 7 = 0 pour un lundi
      FROM (SELECT a.v + 10 * b.v + 100 * c.v AS i
            FROM (SELECT 0 AS v UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
                  UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9) AS a
            CROSS JOIN (SELECT 0 AS v UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
                  UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7 UNION ALL SELECT 8 UNION ALL SELECT 9) AS b
            CROSS JOIN (SELECT 0 AS v UNION ALL SELECT 1 UNION ALL SELECT 2 UNION ALL SELECT 3 UNION ALL SELECT 4
                  UNION ALL SELECT 5 UNION ALL SELECT 6 UNION ALL SELECT 7) AS c) AS x
      WHERE x.i < 730) AS j;
GO
-- 3. Versions calculées depuis Silver
-- SCD 2 sur la ville : une ligne par ville successive. SCD 1 sur le reste : la dernière valeur connue partout.
CREATE OR ALTER VIEW stg.client_versions AS
WITH source AS (
    SELECT client_id, ville, updated_at,
           FIRST_VALUE(raison_sociale) OVER (PARTITION BY client_id ORDER BY updated_at DESC) AS raison_sociale,
           FIRST_VALUE(segment) OVER (PARTITION BY client_id ORDER BY updated_at DESC) AS segment,
           FIRST_VALUE(email) OVER (PARTITION BY client_id ORDER BY updated_at DESC) AS email,
           FIRST_VALUE(telephone) OVER (PARTITION BY client_id ORDER BY updated_at DESC) AS telephone,
           LAG(ville) OVER (PARTITION BY client_id ORDER BY updated_at) AS ville_avant
    FROM lh_sf360.silver.clients),
changements AS (
    SELECT * FROM source WHERE ville_avant IS NULL OR ville_avant <> ville)
SELECT client_id, raison_sociale, segment, ville, email, telephone,
       -- La première version commence en 1900 : chaque vente trouve toujours un client
       CASE WHEN ville_avant IS NULL THEN CAST('1900-01-01' AS DATETIME2(0)) ELSE CAST(updated_at AS DATETIME2(0)) END AS valide_du,
       COALESCE(CAST(LEAD(updated_at) OVER (PARTITION BY client_id ORDER BY updated_at) AS DATETIME2(0)),
                CAST('9999-12-31' AS DATETIME2(0))) AS valide_au
FROM changements;
GO
-- Même principe pour les produits, avec le prix de vente
CREATE OR ALTER VIEW stg.produit_versions AS
WITH source AS (
    SELECT produit_id, prix_vente_mad, updated_at,
           FIRST_VALUE(libelle) OVER (PARTITION BY produit_id ORDER BY updated_at DESC) AS libelle,
           FIRST_VALUE(famille) OVER (PARTITION BY produit_id ORDER BY updated_at DESC) AS famille,
           FIRST_VALUE(temp_consigne_c) OVER (PARTITION BY produit_id ORDER BY updated_at DESC) AS temp_consigne_c,
           LAG(prix_vente_mad) OVER (PARTITION BY produit_id ORDER BY updated_at) AS prix_avant
    FROM lh_sf360.silver.produits),
changements AS (
    SELECT * FROM source WHERE prix_avant IS NULL OR prix_avant <> prix_vente_mad)
SELECT produit_id, libelle, famille, temp_consigne_c, prix_vente_mad,
       CASE WHEN prix_avant IS NULL THEN CAST('1900-01-01' AS DATETIME2(0)) ELSE CAST(updated_at AS DATETIME2(0)) END AS valide_du,
       COALESCE(CAST(LEAD(updated_at) OVER (PARTITION BY produit_id ORDER BY updated_at) AS DATETIME2(0)),
                CAST('9999-12-31' AS DATETIME2(0))) AS valide_au
FROM changements;
GO
-- 4. Chargement : mettre à jour les versions connues (dont la fermeture), puis ajouter les nouvelles
CREATE OR ALTER PROCEDURE gold.charger_dimensions
AS
BEGIN
    BEGIN TRY
        BEGIN TRANSACTION;

        UPDATE d
        SET raison_sociale = s.raison_sociale, segment = s.segment, email = s.email, telephone = s.telephone,
            valide_au = s.valide_au, est_actif = CASE WHEN s.valide_au = '9999-12-31' THEN 1 ELSE 0 END
        FROM gold.dim_client AS d
        JOIN stg.client_versions AS s ON s.client_id = d.client_id AND s.valide_du = d.valide_du;

        INSERT INTO gold.dim_client (client_key, client_id, raison_sociale, segment, ville, email, telephone,
                                     valide_du, valide_au, est_actif)
        SELECT m.cle_max + ROW_NUMBER() OVER (ORDER BY s.client_id, s.valide_du),
               s.client_id, s.raison_sociale, s.segment, s.ville, s.email, s.telephone,
               s.valide_du, s.valide_au, CASE WHEN s.valide_au = '9999-12-31' THEN 1 ELSE 0 END
        FROM stg.client_versions AS s
        CROSS JOIN (SELECT COALESCE(MAX(client_key), 0) AS cle_max FROM gold.dim_client WHERE client_key > 0) AS m
        WHERE NOT EXISTS (SELECT 1 FROM gold.dim_client AS d
                          WHERE d.client_id = s.client_id AND d.valide_du = s.valide_du);

        UPDATE d
        SET libelle = s.libelle, famille = s.famille, temp_consigne_c = s.temp_consigne_c,
            valide_au = s.valide_au, est_actif = CASE WHEN s.valide_au = '9999-12-31' THEN 1 ELSE 0 END
        FROM gold.dim_produit AS d
        JOIN stg.produit_versions AS s ON s.produit_id = d.produit_id AND s.valide_du = d.valide_du;

        INSERT INTO gold.dim_produit (produit_key, produit_id, libelle, famille, temp_consigne_c, prix_vente_mad,
                                      valide_du, valide_au, est_actif)
        SELECT m.cle_max + ROW_NUMBER() OVER (ORDER BY s.produit_id, s.valide_du),
               s.produit_id, s.libelle, s.famille, s.temp_consigne_c, s.prix_vente_mad,
               s.valide_du, s.valide_au, CASE WHEN s.valide_au = '9999-12-31' THEN 1 ELSE 0 END
        FROM stg.produit_versions AS s
        CROSS JOIN (SELECT COALESCE(MAX(produit_key), 0) AS cle_max FROM gold.dim_produit WHERE produit_key > 0) AS m
        WHERE NOT EXISTS (SELECT 1 FROM gold.dim_produit AS d
                          WHERE d.produit_id = s.produit_id AND d.valide_du = s.valide_du);

        -- SCD 1 : une seule ligne par four, toujours à jour
        UPDATE d
        SET four = f.nom, annee_mise_service = f.annee_mise_service, usine_id = u.usine_id, usine = u.nom, ville_usine = u.ville
        FROM gold.dim_four AS d
        JOIN lh_sf360.silver.fours AS f ON f.four_id = d.four_id
        JOIN lh_sf360.silver.usines AS u ON u.usine_id = f.usine_id;

        INSERT INTO gold.dim_four (four_key, four_id, four, annee_mise_service, usine_id, usine, ville_usine)
        SELECT m.cle_max + ROW_NUMBER() OVER (ORDER BY f.four_id), f.four_id, f.nom, f.annee_mise_service, u.usine_id, u.nom, u.ville
        FROM lh_sf360.silver.fours AS f
        JOIN lh_sf360.silver.usines AS u ON u.usine_id = f.usine_id
        CROSS JOIN (SELECT COALESCE(MAX(four_key), 0) AS cle_max FROM gold.dim_four WHERE four_key > 0) AS m
        WHERE NOT EXISTS (SELECT 1 FROM gold.dim_four AS d WHERE d.four_id = f.four_id);

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;  -- l'erreur reste visible dans le pipeline
    END CATCH
END;
GO
EXEC gold.charger_dimensions;
