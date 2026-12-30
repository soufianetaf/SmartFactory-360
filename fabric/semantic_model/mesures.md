# Modèle Power BI `sm_sf360`

Modèle Direct Lake sur `wh_gold`. Les calculs sont écrits une seule fois, ici et dans le modèle.

## Relations

Toutes sont de type plusieurs à un (`*:1`), avec un filtre simple, de la dimension vers le fait.

| Fait | Colonnes reliées à la dimension du même nom |
|---|---|
| `fact_ventes` | `date_key`, `client_key`, `produit_key`, `statut_key` |
| `fact_production` | `date_key`, `four_key`, `produit_key`, `defaut_key` |
| `fact_maintenance` | `date_key`, `four_key` |
| `fact_four_heure` | `date_key`, `four_key` |

## Mesures de `fact_ventes`

Seules les commandes livrées comptent : une commande annulée n'est pas un revenu.

```dax
CA livré = CALCULATE(SUM(fact_ventes[montant_mad]), dim_statut[statut] = "LIVREE")
```

## Mesures de `fact_production`

```dax
Lots produits = COUNTROWS(fact_production)
```

```dax
Lots en surchauffe = CALCULATE([Lots produits], fact_production[minutes_surchauffe] > 0)
```

```dax
Coût total = SUM(fact_production[cout_matiere_mad]) + SUM(fact_production[cout_energie_mad]) + SUM(fact_production[cout_main_oeuvre_mad])
```

Le taux est pondéré par la quantité : un gros lot compte plus qu'un petit. Les lots sans contrôle valide sont exclus, pas comptés à 0 %.

```dax
Taux de rebut =
VAR lots_controles = FILTER(fact_production, NOT ISBLANK(fact_production[taux_rebut]))
RETURN
    DIVIDE(
        SUMX(lots_controles, fact_production[quantite_lancee] * fact_production[taux_rebut]),
        SUMX(lots_controles, fact_production[quantite_lancee])
    )
```

```dax
Coût pièce conforme =
VAR lots_controles = FILTER(fact_production, NOT ISBLANK(fact_production[taux_rebut]))
RETURN
    DIVIDE(
        SUMX(lots_controles, fact_production[cout_matiere_mad] + fact_production[cout_energie_mad] + fact_production[cout_main_oeuvre_mad]),
        SUMX(lots_controles, fact_production[quantite_lancee] * (1 - fact_production[taux_rebut]))
    )
```

Coût du rebut en trop dans les lots en surchauffe, comparé au taux moyen de tous les lots normaux.

```dax
Coût de la surchauffe =
VAR taux_normal =
    CALCULATE(AVERAGE(fact_production[taux_rebut]), ALL(fact_production), fact_production[minutes_surchauffe] = 0)
RETURN
    SUMX(
        FILTER(fact_production, fact_production[minutes_surchauffe] > 0 && NOT ISBLANK(fact_production[taux_rebut])),
        (fact_production[cout_matiere_mad] + fact_production[cout_energie_mad] + fact_production[cout_main_oeuvre_mad])
            * (fact_production[taux_rebut] - taux_normal)
    )
```

Les deux mesures suivantes comparent les lots normaux et les lots en surchauffe dans un même graphique.

```dax
Rebut lots normaux = CALCULATE([Taux de rebut], fact_production[minutes_surchauffe] = 0)
```

```dax
Rebut lots en surchauffe = CALCULATE([Taux de rebut], fact_production[minutes_surchauffe] > 0)
```

## Sécurité par usine (RLS)

Un rôle par usine. Le filtre sur `dim_four` se propage à la production, à la maintenance et aux mesures horaires. Les ventes ne sont liées à aucune usine : elles sont donc cachées aux responsables d'usine.

| Rôle | Règle sur `dim_four` | Règle sur `fact_ventes` |
|---|---|---|
| `usine_settat` | `[usine_id] = "U01"` | `FALSE()` |
| `usine_meknes` | `[usine_id] = "U02"` | `FALSE()` |
| `usine_agadir` | `[usine_id] = "U03"` | `FALSE()` |

Les rôles ne filtrent que les personnes en lecture (Viewer). La règle est dans le modèle, et non en SQL, pour ne pas faire basculer Direct Lake vers DirectQuery. Le masquage de `dim_client` provoque ce basculement pour les requêtes sur les clients : c'est accepté, car la table est petite.
