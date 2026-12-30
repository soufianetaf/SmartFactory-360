-- Sécurité de wh_gold : masquage des coordonnées clients et rôle en lecture seule
-- Relançable sans risque. À exécuter après 03_gold_dimensions.sql.

-- 1. Masquer l'e-mail et le téléphone. Les données ne changent pas : seul l'affichage est caché.
-- Les rôles Admin, Member et Contributor du workspace voient toujours les vraies valeurs.
IF NOT EXISTS (SELECT 1 FROM sys.masked_columns WHERE object_id = OBJECT_ID('gold.dim_client') AND name = 'email')
    ALTER TABLE gold.dim_client ALTER COLUMN email ADD MASKED WITH (FUNCTION = 'email()');
GO
IF NOT EXISTS (SELECT 1 FROM sys.masked_columns WHERE object_id = OBJECT_ID('gold.dim_client') AND name = 'telephone')
    ALTER TABLE gold.dim_client ALTER COLUMN telephone ADD MASKED WITH (FUNCTION = 'partial(2,"XXXXXX",2)');
GO

-- 2. Rôle analyste : lire le schéma gold, rien d'autre (ni ctl, ni stg)
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = 'role_analyste' AND type = 'R')
    CREATE ROLE role_analyste;
GO
GRANT SELECT ON SCHEMA::gold TO role_analyste;
GO

-- Pour ajouter une personne (ne pas écrire d'adresse réelle dans ce fichier public) :
-- ALTER ROLE role_analyste ADD MEMBER [adresse de la personne];
