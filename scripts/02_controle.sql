-- Warehouse wh_gold : pilotage de l'ingestion et suivi des exécutions
-- Relançable : ce qui existe déjà est conservé. Exécuter tout le fichier, sans rien sélectionner.
IF SCHEMA_ID('ctl') IS NULL EXEC('CREATE SCHEMA ctl');
GO
-- Une ligne par table à copier : ajouter une table = ajouter une ligne
IF OBJECT_ID('ctl.tables') IS NULL
CREATE TABLE ctl.tables (
    table_source VARCHAR(50) NOT NULL, cle VARCHAR(50) NOT NULL, colonne_watermark VARCHAR(50) NOT NULL,
    mode VARCHAR(20) NOT NULL, ordre INT NOT NULL, actif BIT NOT NULL, dernier_watermark DATETIME2(0) NOT NULL);
GO
-- Une ligne par étape exécutée
IF OBJECT_ID('ctl.audit') IS NULL
CREATE TABLE ctl.audit (
    run_id VARCHAR(50) NOT NULL, objet VARCHAR(100) NOT NULL, debut DATETIME2(0) NOT NULL, fin DATETIME2(0) NOT NULL,
    lignes_lues BIGINT, lignes_ecrites BIGINT, lignes_rejetees BIGINT,
    statut VARCHAR(10) NOT NULL, message_erreur VARCHAR(4000));
GO
-- Mêmes lignes que config/ctl_tables.csv (vérifié par les tests). Première copie : tout depuis 1900.
-- Seulement si la table est vide, pour ne jamais remettre les watermarks à zéro.
IF NOT EXISTS (SELECT 1 FROM ctl.tables)
INSERT INTO ctl.tables (table_source, cle, colonne_watermark, mode, ordre, actif, dernier_watermark) VALUES
('usines', 'usine_id', 'updated_at', 'complet', 1, 1, '1900-01-01'),
('fours', 'four_id', 'updated_at', 'complet', 1, 1, '1900-01-01'),
('produits', 'produit_id', 'updated_at', 'incremental', 1, 1, '1900-01-01'),
('clients', 'client_id', 'updated_at', 'incremental', 1, 1, '1900-01-01'),
('commandes', 'commande_id', 'updated_at', 'incremental', 2, 1, '1900-01-01'),
('lignes_commande', 'ligne_id', 'updated_at', 'incremental', 2, 1, '1900-01-01'),
('lots_production', 'lot_id', 'updated_at', 'incremental', 2, 1, '1900-01-01');
GO
-- Appelée seulement si la copie a réussi. Le watermark ne recule jamais ; un maximum vide (NULL) est ignoré.
CREATE OR ALTER PROCEDURE ctl.maj_watermark @table_source VARCHAR(50), @watermark DATETIME2(0)
AS
BEGIN
    UPDATE ctl.tables SET dernier_watermark = @watermark
    WHERE table_source = @table_source AND @watermark > dernier_watermark;
END;
GO
CREATE OR ALTER PROCEDURE ctl.ecrire_audit
    @run_id VARCHAR(50), @objet VARCHAR(100), @debut DATETIME2(0), @fin DATETIME2(0),
    @lignes_lues BIGINT, @lignes_ecrites BIGINT, @lignes_rejetees BIGINT,
    @statut VARCHAR(10), @message_erreur VARCHAR(4000)
AS
BEGIN
    INSERT INTO ctl.audit (run_id, objet, debut, fin, lignes_lues, lignes_ecrites, lignes_rejetees, statut, message_erreur)
    VALUES (@run_id, @objet, @debut, @fin, @lignes_lues, @lignes_ecrites, @lignes_rejetees, @statut, @message_erreur);
END;
