-- SQL database dans Fabric : schéma de l'ERP fictif BriqAtlas
-- Relançable : ce qui existe déjà est conservé. Exécuter tout le fichier, sans rien sélectionner.
IF SCHEMA_ID('erp') IS NULL EXEC('CREATE SCHEMA erp');
IF OBJECT_ID('erp.usines') IS NULL
CREATE TABLE erp.usines (
    usine_id CHAR(3) NOT NULL PRIMARY KEY, nom NVARCHAR(100) NOT NULL, ville NVARCHAR(50) NOT NULL, updated_at DATETIME2(0) NOT NULL);
IF OBJECT_ID('erp.fours') IS NULL
CREATE TABLE erp.fours (
    four_id CHAR(3) NOT NULL PRIMARY KEY, usine_id CHAR(3) NOT NULL REFERENCES erp.usines(usine_id),
    nom NVARCHAR(50) NOT NULL, annee_mise_service INT NOT NULL, updated_at DATETIME2(0) NOT NULL);
IF OBJECT_ID('erp.produits') IS NULL
CREATE TABLE erp.produits (
    produit_id CHAR(4) NOT NULL PRIMARY KEY, libelle NVARCHAR(100) NOT NULL, famille NVARCHAR(50) NOT NULL,
    temp_consigne_c INT NOT NULL, pieces_par_lot INT NOT NULL, cout_matiere_mad DECIMAL(10,2) NOT NULL,
    prix_vente_mad DECIMAL(10,2) NOT NULL, updated_at DATETIME2(0) NOT NULL);
IF OBJECT_ID('erp.clients') IS NULL
CREATE TABLE erp.clients (
    client_id CHAR(5) NOT NULL PRIMARY KEY, raison_sociale NVARCHAR(150) NOT NULL, segment NVARCHAR(30) NOT NULL,
    ville NVARCHAR(50) NOT NULL, email NVARCHAR(150) NOT NULL, telephone VARCHAR(20) NOT NULL, updated_at DATETIME2(0) NOT NULL);
IF OBJECT_ID('erp.commandes') IS NULL
CREATE TABLE erp.commandes (
    commande_id CHAR(10) NOT NULL PRIMARY KEY, client_id CHAR(5) NOT NULL REFERENCES erp.clients(client_id),
    date_commande DATETIME2(0) NOT NULL, statut VARCHAR(20) NOT NULL, updated_at DATETIME2(0) NOT NULL,
    CONSTRAINT ck_statut CHECK (statut IN ('CREEE','EXPEDIEE','LIVREE','ANNULEE')));
IF OBJECT_ID('erp.lignes_commande') IS NULL
CREATE TABLE erp.lignes_commande (
    ligne_id INT NOT NULL PRIMARY KEY, commande_id CHAR(10) NOT NULL REFERENCES erp.commandes(commande_id),
    produit_id CHAR(4) NOT NULL REFERENCES erp.produits(produit_id), quantite INT NOT NULL,
    prix_unitaire_mad DECIMAL(10,2) NOT NULL, updated_at DATETIME2(0) NOT NULL);
IF OBJECT_ID('erp.lots_production') IS NULL
CREATE TABLE erp.lots_production (
    lot_id CHAR(7) NOT NULL PRIMARY KEY, four_id CHAR(3) NOT NULL REFERENCES erp.fours(four_id),
    produit_id CHAR(4) NOT NULL REFERENCES erp.produits(produit_id), debut_cuisson DATETIME2(0) NOT NULL,
    fin_cuisson DATETIME2(0) NOT NULL, quantite_lancee INT NOT NULL, energie_kwh DECIMAL(12,1) NOT NULL,
    cout_energie_mad DECIMAL(12,2) NOT NULL, cout_matiere_mad DECIMAL(12,2) NOT NULL,
    cout_main_oeuvre_mad DECIMAL(12,2) NOT NULL, updated_at DATETIME2(0) NOT NULL);
-- Index sur les colonnes lues par le chargement incrémental
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_commandes_updated')
CREATE INDEX ix_commandes_updated ON erp.commandes(updated_at);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_lignes_updated')
CREATE INDEX ix_lignes_updated ON erp.lignes_commande(updated_at);
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'ix_lots_updated')
CREATE INDEX ix_lots_updated ON erp.lots_production(updated_at);
