-- Warehouse wh_gold : les quatre tables de faits du modèle en étoile
-- À lancer après 03_gold_dimensions.sql. Relançable. Exécuter tout le fichier, sans rien sélectionner.
IF OBJECT_ID('gold.fact_ventes') IS NULL
CREATE TABLE gold.fact_ventes (
    ligne_id INT NOT NULL, commande_id VARCHAR(20) NOT NULL, date_key INT NOT NULL, client_key INT NOT NULL,
    produit_key INT NOT NULL, statut_key INT NOT NULL, quantite INT NOT NULL,
    prix_unitaire_mad DECIMAL(10,2) NOT NULL, montant_mad DECIMAL(18,2) NOT NULL);
GO
IF OBJECT_ID('gold.fact_production') IS NULL
CREATE TABLE gold.fact_production (
    lot_id VARCHAR(20) NOT NULL, date_key INT NOT NULL, four_key INT NOT NULL, produit_key INT NOT NULL,
    defaut_key INT NOT NULL, quantite_lancee INT NOT NULL, energie_kwh DECIMAL(12,1) NOT NULL,
    cout_energie_mad DECIMAL(12,2) NOT NULL, cout_matiere_mad DECIMAL(12,2) NOT NULL,
    cout_main_oeuvre_mad DECIMAL(12,2) NOT NULL,
    taux_rebut DECIMAL(9,6), minutes_surchauffe INT);  -- NULL = inconnu, à ne pas confondre avec 0
GO
IF OBJECT_ID('gold.fact_maintenance') IS NULL
CREATE TABLE gold.fact_maintenance (
    ordre_id VARCHAR(20) NOT NULL, date_key INT NOT NULL, four_key INT NOT NULL, type VARCHAR(50) NOT NULL,
    duree_min INT NOT NULL, cout_mad DECIMAL(12,2) NOT NULL);
GO
IF OBJECT_ID('gold.fact_four_heure') IS NULL
CREATE TABLE gold.fact_four_heure (
    date_key INT NOT NULL, heure INT NOT NULL, four_key INT NOT NULL, nb_mesures INT NOT NULL,
    temperature_moyenne_c DECIMAL(9,2) NOT NULL, temperature_max_c DECIMAL(9,2) NOT NULL, vibration_moyenne DECIMAL(9,3));
GO
-- Les faits sont recalculés en entier : un statut modifié, un contrôle rejoué ou une mesure en retard
-- sont donc toujours pris en compte. Si les volumes deviennent grands, passer à un chargement incrémental.
CREATE OR ALTER PROCEDURE gold.charger_faits
AS
BEGIN
    BEGIN TRY
        BEGIN TRANSACTION;

        DELETE FROM gold.fact_ventes;
        INSERT INTO gold.fact_ventes (ligne_id, commande_id, date_key, client_key, produit_key, statut_key,
                                      quantite, prix_unitaire_mad, montant_mad)
        SELECT l.ligne_id, l.commande_id,
               YEAR(c.date_commande) * 10000 + MONTH(c.date_commande) * 100 + DAY(c.date_commande),
               COALESCE(dc.client_key, -1), COALESCE(dp.produit_key, -1), COALESCE(ds.statut_key, -1),
               l.quantite, l.prix_unitaire_mad, l.quantite * l.prix_unitaire_mad
        FROM lh_sf360.silver.lignes_commande AS l
        JOIN lh_sf360.silver.commandes AS c ON c.commande_id = l.commande_id
        -- La version du client et du produit valable le jour de la vente
        LEFT JOIN gold.dim_client AS dc ON dc.client_id = c.client_id
             AND c.date_commande >= dc.valide_du AND c.date_commande < dc.valide_au
        LEFT JOIN gold.dim_produit AS dp ON dp.produit_id = l.produit_id
             AND c.date_commande >= dp.valide_du AND c.date_commande < dp.valide_au
        LEFT JOIN gold.dim_statut AS ds ON ds.statut = c.statut;

        DELETE FROM gold.fact_production;
        INSERT INTO gold.fact_production (lot_id, date_key, four_key, produit_key, defaut_key, quantite_lancee, energie_kwh,
                                          cout_energie_mad, cout_matiere_mad, cout_main_oeuvre_mad, taux_rebut, minutes_surchauffe)
        SELECT l.lot_id, YEAR(l.fin_cuisson) * 10000 + MONTH(l.fin_cuisson) * 100 + DAY(l.fin_cuisson),
               COALESCE(df.four_key, -1), COALESCE(dp.produit_key, -1), COALESCE(dd.defaut_key, -1),
               l.quantite_lancee, l.energie_kwh, l.cout_energie_mad, l.cout_matiere_mad, l.cout_main_oeuvre_mad,
               CAST(q.nb_rejets AS DECIMAL(9,2)) / NULLIF(q.taille_echantillon, 0), s.minutes_surchauffe
        FROM lh_sf360.silver.lots_production AS l
        LEFT JOIN lh_sf360.silver.controles_qualite AS q ON q.lot_id = l.lot_id
        LEFT JOIN lh_sf360.silver.surchauffe_lots AS s ON s.lot_id = l.lot_id
        LEFT JOIN gold.dim_four AS df ON df.four_id = l.four_id
        LEFT JOIN gold.dim_produit AS dp ON dp.produit_id = l.produit_id
             AND l.fin_cuisson >= dp.valide_du AND l.fin_cuisson < dp.valide_au
        LEFT JOIN gold.dim_defaut AS dd ON dd.defaut = q.defaut_principal;

        DELETE FROM gold.fact_maintenance;
        INSERT INTO gold.fact_maintenance (ordre_id, date_key, four_key, type, duree_min, cout_mad)
        SELECT m.ordre_id, YEAR(m.date_ouverture) * 10000 + MONTH(m.date_ouverture) * 100 + DAY(m.date_ouverture),
               COALESCE(df.four_key, -1), m.type, m.duree_min, m.cout_mad
        FROM lh_sf360.silver.maintenance AS m
        LEFT JOIN gold.dim_four AS df ON df.four_id = m.four_id;

        DELETE FROM gold.fact_four_heure;
        INSERT INTO gold.fact_four_heure (date_key, heure, four_key, nb_mesures, temperature_moyenne_c, temperature_max_c, vibration_moyenne)
        SELECT h.date_key, h.heure, COALESCE(df.four_key, -1), h.nb_mesures, h.t_moyenne, h.t_max, h.v_moyenne
        FROM (SELECT x.four_id, x.date_key, x.heure, COUNT(*) AS nb_mesures, AVG(x.temperature_c) AS t_moyenne,
                     MAX(x.temperature_c) AS t_max, AVG(x.vibration_mm_s) AS v_moyenne
              FROM (SELECT four_id, temperature_c, vibration_mm_s, DATEPART(HOUR, event_time) AS heure,
                           YEAR(event_time) * 10000 + MONTH(event_time) * 100 + DAY(event_time) AS date_key
                    FROM lh_sf360.silver.capteurs) AS x
              GROUP BY x.four_id, x.date_key, x.heure) AS h
        LEFT JOIN gold.dim_four AS df ON df.four_id = h.four_id;

        -- Une jointure ne doit ni perdre ni doubler une ligne : sinon, tout est annulé
        IF (SELECT COUNT(*) FROM gold.fact_ventes) <> (SELECT COUNT(*) FROM lh_sf360.silver.lignes_commande)
        BEGIN
            THROW 50001, 'fact_ventes : nombre de lignes différent de silver.lignes_commande', 1;
        END;
        IF (SELECT COUNT(*) FROM gold.fact_production) <> (SELECT COUNT(*) FROM lh_sf360.silver.lots_production)
        BEGIN
            THROW 50002, 'fact_production : nombre de lignes différent de silver.lots_production', 1;
        END;

        COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        THROW;
    END CATCH
END;
GO
EXEC gold.charger_faits;
