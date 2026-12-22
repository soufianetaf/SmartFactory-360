"""Générateur de données synthétiques SmartFactory 360 (entreprise fictive BriqAtlas).

Même graine + mêmes paramètres = mêmes données.
Exemple : python scripts/generer.py --sortie . --debut 2026-09-01 --jours 90 --increments 14
"""
import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

USINES = [("U01", "Usine Settat", "Settat"), ("U02", "Usine Meknès", "Meknès"), ("U03", "Usine Agadir", "Agadir")]
VILLES = ["Casablanca", "Rabat", "Tanger", "Fès", "Marrakech", "Agadir", "Meknès", "Oujda", "Kénitra", "Settat"]
# code, libellé, famille, température de consigne (°C), pièces par lot, coût matière/pièce, prix de vente
PRODUITS = [
    ("BR06", "Brique 6 trous", "Brique creuse", 900, 24000, 0.55, 1.35),
    ("BR08", "Brique 8 trous", "Brique creuse", 905, 20000, 0.70, 1.70),
    ("BR12", "Brique 12 trous", "Brique creuse", 910, 15000, 0.95, 2.30),
    ("BRPL", "Brique pleine", "Brique pleine", 950, 16000, 1.10, 2.60),
    ("BRPA", "Brique de parement", "Brique pleine", 980, 12000, 1.60, 4.20),
    ("HO16", "Hourdis 16", "Hourdis", 920, 8000, 2.10, 5.10),
    ("HO20", "Hourdis 20", "Hourdis", 925, 7000, 2.50, 5.90),
    ("TUCA", "Tuile canal", "Tuile", 990, 14000, 1.25, 3.60),
]
DEFAUTS = ["FISSURE", "SURCUISSON", "DEFORMATION", "ECLAT", "COULEUR"]
CAPACITE_CUISSON_H = 12
TARIF_KWH = 0.95


def secondes(df):
    """Arrondit toutes les dates à la seconde, avec un type unique (évite les conflits d'unités de pandas)."""
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].astype("datetime64[ns]").dt.floor("s")
    return df


def iso(ts):
    return pd.to_datetime(ts).dt.strftime("%Y-%m-%d %H:%M:%S")


def generer_referentiels(rng, debut, jours_total, increments):
    t0 = pd.Timestamp(debut) - pd.Timedelta(days=30)
    usines = pd.DataFrame(USINES, columns=["usine_id", "nom", "ville"])
    fours = pd.DataFrame(
        [(f"F{i:02d}", USINES[(i - 1) // 2][0], f"Four {i:02d}", 2008 + 2 * i) for i in range(1, 7)],
        columns=["four_id", "usine_id", "nom", "annee_mise_service"])
    for t in (usines, fours):
        t["updated_at"] = t0

    produits = pd.DataFrame(PRODUITS, columns=["produit_id", "libelle", "famille", "temp_consigne_c",
                                               "pieces_par_lot", "cout_matiere_mad", "prix_vente_mad"])
    produits["updated_at"] = t0
    n = 200
    clients = pd.DataFrame({
        "client_id": [f"C{i:04d}" for i in range(1, n + 1)],
        "raison_sociale": [f"Client fictif {i:04d}" for i in range(1, n + 1)],
        "segment": rng.choice(["Negoce", "Promoteur", "Artisan"], n, p=[.4, .25, .35]),
        "ville": rng.choice(VILLES, n),
        "email": [f"contact{i:04d}@example.com" for i in range(1, n + 1)],
        "telephone": [f"06{x:08d}" for x in rng.integers(0, 10**8, n)],
    })
    clients["updated_at"] = t0

    # Changements datés : ils servent à tester le SCD type 2.
    # Ils tombent pendant les incréments : le chargement initial ne contient que l'état final,
    # un changement antérieur y serait donc invisible.
    fenetre = increments or jours_total
    debut_fenetre = pd.Timestamp(debut) + pd.Timedelta(days=jours_total - fenetre)
    ev_clients, ev_produits = [], []
    for cid in rng.choice(clients.client_id, 30, replace=False):
        actuelle = clients.loc[clients.client_id == cid, "ville"].iloc[0]
        nouvelle = rng.choice([v for v in VILLES if v != actuelle])
        ts = debut_fenetre + pd.Timedelta(minutes=int(rng.integers(0, jours_total * 1440)) % (fenetre * 1440))
        ev_clients.append((cid, str(nouvelle), ts))
    for pid in ["BR08", "BRPA", "HO16"]:
        ancien = produits.loc[produits.produit_id == pid, "prix_vente_mad"].iloc[0]
        jour = int(rng.integers(jours_total // 3, jours_total)) % fenetre
        ev_produits.append((pid, round(ancien * 1.06, 2), debut_fenetre + pd.Timedelta(days=jour, hours=8)))
    return usines, fours, produits, clients, ev_clients, ev_produits


def generer_lots(rng, fours, produits, debut, jours_total):
    """Un lot par four toutes les 12 h. 7 % des lots subissent un incident de surchauffe."""
    lignes, n = [], 0
    p = produits.set_index("produit_id")
    for j in range(jours_total):
        for poste in range(2):
            for f in fours.itertuples():
                n += 1
                pid = rng.choice(p.index)
                debut_c = pd.Timestamp(debut) + pd.Timedelta(days=j, hours=poste * CAPACITE_CUISSON_H)
                incident = bool(rng.random() < 0.07)
                minutes = int(rng.integers(40, 181)) if incident else 0
                ecart = float(rng.uniform(40, 90)) if incident else 0.0
                qte = int(p.pieces_par_lot[pid] * rng.uniform(.95, 1.0))
                kwh = qte * 0.42 * (p.temp_consigne_c[pid] / 900) * rng.uniform(.94, 1.06) * (1 + minutes / 1500)
                lignes.append((f"L{n:06d}", f.four_id, pid, debut_c, debut_c + pd.Timedelta(hours=CAPACITE_CUISSON_H),
                               qte, round(kwh, 1), round(kwh * TARIF_KWH, 2), round(qte * p.cout_matiere_mad[pid], 2),
                               round(float(rng.normal(2400, 150)), 2), incident, minutes, ecart))
    lots = pd.DataFrame(lignes, columns=["lot_id", "four_id", "produit_id", "debut_cuisson", "fin_cuisson",
                                         "quantite_lancee", "energie_kwh", "cout_energie_mad", "cout_matiere_mad",
                                         "cout_main_oeuvre_mad", "_incident", "_min_surchauffe", "_ecart"])
    # Règle métier : le rebut dépend de la durée et de l'intensité de la surchauffe
    base = rng.beta(4, 130, len(lots))
    lots["_taux_rebut"] = np.clip(base + 0.0000135 * lots._min_surchauffe * lots._ecart, 0, .45)
    lots["updated_at"] = lots.fin_cuisson
    return lots


def generer_commandes(rng, clients, produits, ev_produits, debut, jours_total):
    cmd, lig, nc, nl = [], [], 0, 0
    for j in range(jours_total):
        jour = pd.Timestamp(debut) + pd.Timedelta(days=j)
        for _ in range(rng.poisson(40 if jour.dayofweek < 5 else 12)):
            nc += 1
            cree = jour + pd.Timedelta(minutes=int(rng.integers(8 * 60, 18 * 60)))
            expediee = cree + pd.Timedelta(hours=float(rng.uniform(12, 72)))
            livree = expediee + pd.Timedelta(hours=float(rng.uniform(6, 60)))
            annulee = bool(rng.random() < .03)
            cmd.append((f"CMD{nc:07d}", rng.choice(clients.client_id), cree, expediee, livree, annulee))
            for pid in rng.choice(produits.produit_id, int(rng.integers(1, 5)), replace=False):
                nl += 1
                prix = produits.loc[produits.produit_id == pid, "prix_vente_mad"].iloc[0]
                for epid, nouveau, ts in ev_produits:
                    if epid == pid and cree >= ts:
                        prix = nouveau
                lig.append((nl, f"CMD{nc:07d}", pid, int(rng.integers(1, 40)) * 250, prix, cree))
    commandes = pd.DataFrame(cmd, columns=["commande_id", "client_id", "date_commande", "_expediee", "_livree", "_annulee"])
    commandes = secondes(commandes)
    lignes = pd.DataFrame(lig, columns=["ligne_id", "commande_id", "produit_id", "quantite", "prix_unitaire_mad", "updated_at"])
    return commandes, lignes


def etat_commandes(commandes, fin):
    """État des commandes tel que l'ERP l'affiche à l'instant `fin`."""
    c = commandes[commandes.date_commande < fin].copy()
    c["statut"], c["updated_at"] = "CREEE", c.date_commande
    exp = c._expediee < fin
    c.loc[exp & ~c._annulee, "statut"] = "EXPEDIEE"
    c.loc[exp & c._annulee, "statut"] = "ANNULEE"
    c.loc[exp, "updated_at"] = c._expediee
    liv = (c._livree < fin) & ~c._annulee
    c.loc[liv, "statut"] = "LIVREE"
    c.loc[liv, "updated_at"] = c._livree
    return c[["commande_id", "client_id", "date_commande", "statut", "updated_at"]]


def etat_dimension(df, cle, colonne, evenements, fin):
    d = secondes(df.copy())
    for ident, valeur, ts in evenements:
        if ts < fin:
            m = d[cle] == ident
            d.loc[m, colonne] = valeur
            d.loc[m, "updated_at"] = ts
    return d


def ecrire(df, chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    d = df.copy()
    for c in d.columns:
        if pd.api.types.is_datetime64_any_dtype(d[c]):
            d[c] = iso(d[c])
    d.to_csv(chemin, index=False, encoding="utf-8")


def ecrire_qualite(rng, lots, fours, dossier, jour_schema, verite):
    """Un CSV par usine et par jour, avec des anomalies volontaires."""
    q = lots.merge(fours[["four_id", "usine_id"]], on="four_id").rename(
        columns={"_taux_rebut": "taux", "_incident": "incident"})
    n = 0
    for (jour, usine), g in q.groupby([q.fin_cuisson.dt.date, "usine_id"]):
        lignes = []
        for r in g.itertuples():
            n += 1
            taille = 500
            rejets = int(rng.binomial(taille, r.taux))
            incident = bool(r.incident)
            poids = [.15, .6, .15, .05, .05] if incident else [.35, .05, .2, .25, .15]
            lignes.append({
                "controle_id": f"Q{n:06d}", "lot_id": r.lot_id,
                "date_controle": (r.fin_cuisson + pd.Timedelta(hours=float(rng.uniform(1, 5)))).strftime("%Y-%m-%d %H:%M:%S"),
                "taille_echantillon": str(taille), "nb_rejets": str(rejets),
                "defaut_principal": str(rng.choice(DEFAUTS, p=poids)),
                "resistance_mpa": f"{rng.normal(9.5 if not incident else 7.8, .6):.2f}"})
        sales = []
        for l in lignes:
            x = rng.random()
            if x < .015:
                l["nb_rejets"] = "N/A"; verite["qualite_nb_rejets_illisible"] += 1
            elif x < .025:
                l["nb_rejets"] = "-" + str(max(1, int(l["nb_rejets"]))); verite["qualite_nb_rejets_negatif"] += 1
            elif x < .035:
                l["lot_id"] = "L999999"; verite["qualite_lot_inconnu"] += 1
            elif x < .065:
                l["resistance_mpa"] = l["resistance_mpa"].replace(".", ","); verite["qualite_virgule_decimale"] += 1
            elif x < .095:
                l["date_controle"] = datetime.strptime(l["date_controle"], "%Y-%m-%d %H:%M:%S").strftime("%d/%m/%Y %H:%M"); verite["qualite_date_francaise"] += 1
            elif x < .125:
                l["defaut_principal"] = f" {l['defaut_principal'].lower()} "; verite["qualite_defaut_mal_ecrit"] += 1
            sales.append(l)
            if rng.random() < .02:
                sales.append(dict(l)); verite["qualite_doublon"] += 1
        df = pd.DataFrame(sales)
        if jour >= jour_schema:  # évolution de schéma : une colonne apparaît
            df["operateur"] = [f"OP{x:02d}" for x in rng.integers(1, 16, len(df))]
        ecrire(df, dossier / f"date={jour}" / f"qualite_{usine}_{jour:%Y%m%d}.csv")
    verite["qualite_lignes_uniques"] = n


def ecrire_maintenance(rng, lots, dossier):
    inc = lots[lots._incident]
    lignes = []
    for i, r in enumerate(inc.itertuples(index=False), 1):
        ouvert = r.fin_cuisson + pd.Timedelta(minutes=int(rng.integers(10, 240)))
        lignes.append((f"OT{i:05d}", r.four_id, "CORRECTIF", ouvert, int(rng.integers(30, 300)),
                       round(float(rng.uniform(800, 9000)), 2), "Surchauffe détectée ; vérifier le brûleur"))
    df = pd.DataFrame(lignes, columns=["ordre_id", "four_id", "type", "date_ouverture", "duree_min", "cout_mad", "commentaire"])
    for mois, g in df.groupby(df.date_ouverture.dt.strftime("%Y%m")):
        ecrire(g, dossier / f"maintenance_{mois}.csv")
    return len(df)


def generer_capteurs(rng, lots, produits, pas_min):
    """Historique des capteurs : une mesure par four toutes les `pas_min` minutes."""
    consigne = produits.set_index("produit_id").temp_consigne_c
    k = CAPACITE_CUISSON_H * 60 // pas_min
    t = np.arange(k) * pas_min
    blocs = []
    for d in lots.to_dict("records"):
        temp = consigne[d["produit_id"]] + 6 * np.sin(t / 90) + rng.normal(0, 3, k)
        vib = rng.normal(2.2, .25, k)
        if d["_incident"]:
            deb = int(rng.integers(60, 720 - d["_min_surchauffe"]))
            m = (t >= deb) & (t < deb + d["_min_surchauffe"])
            temp[m] += d["_ecart"]
            avant = (t >= deb - 45) & (t < deb)  # signe avant-coureur : la vibration monte 45 min avant
            vib[avant | m] += 1.6
        blocs.append(pd.DataFrame({
            "four_id": d["four_id"], "event_time": d["debut_cuisson"] + pd.to_timedelta(t, unit="min"),
            "temperature_c": temp.round(1), "humidite_pct": np.clip(rng.normal(12, 1.5, k), 3, 30).round(1),
            "vibration_mm_s": vib.round(2)}))
    c = secondes(pd.concat(blocs, ignore_index=True))
    c.insert(0, "event_id", [f"E{i:09d}" for i in range(1, len(c) + 1)])
    return c


def salir_capteurs(rng, c, verite):
    c = c.copy()
    c["unite"] = "C"
    c["ingest_time"] = c.event_time + pd.to_timedelta(rng.integers(1, 6, len(c)), unit="s")
    tard = rng.random(len(c)) < .01
    c.loc[tard, "ingest_time"] = c.event_time[tard] + pd.to_timedelta(rng.integers(5, 31, tard.sum()), unit="min")
    verite["capteurs_en_retard"] = int(tard.sum())
    fahr = rng.random(len(c)) < .005
    c.loc[fahr, "temperature_c"] = (c.temperature_c[fahr] * 9 / 5 + 32).round(1)
    c.loc[fahr, "unite"] = "F"
    verite["capteurs_fahrenheit"] = int(fahr.sum())
    vide = (rng.random(len(c)) < .003) & ~fahr
    c.loc[vide, "temperature_c"] = np.nan
    verite["capteurs_temperature_vide"] = int(vide.sum())
    doubles = c[rng.random(len(c)) < .005]
    verite["capteurs_doublon"] = len(doubles)
    verite["capteurs_evenements_uniques"] = len(c)
    c = c.rename(columns={"temperature_c": "temperature"})
    return pd.concat([c, doubles.rename(columns={"temperature_c": "temperature"})]).sort_values("ingest_time", kind="stable")


def main(argv=None):
    a = argparse.ArgumentParser()
    a.add_argument("--sortie", default="data")
    a.add_argument("--debut", default="2026-09-01")
    a.add_argument("--jours", type=int, default=90, help="jours du chargement initial")
    a.add_argument("--increments", type=int, default=14, help="jours livrés ensuite, un dossier par jour")
    a.add_argument("--pas-capteurs", type=int, default=5, help="minutes entre deux mesures historiques")
    a.add_argument("--graine", type=int, default=42)
    o = a.parse_args(argv)
    if 720 % o.pas_capteurs:
        a.error("--pas-capteurs doit diviser 720")

    rng, sortie = np.random.default_rng(o.graine), Path(o.sortie)
    debut = date.fromisoformat(o.debut)
    total = o.jours + o.increments
    usines, fours, produits, clients, ev_c, ev_p = generer_referentiels(rng, debut, total, o.increments)
    lots = generer_lots(rng, fours, produits, debut, total)
    commandes, lignes = generer_commandes(rng, clients, produits, ev_p, debut, total)

    def etat(fin):
        publics = [c for c in lots.columns if not c.startswith("_")]
        return {"usines": usines, "fours": fours,
                "produits": etat_dimension(produits, "produit_id", "prix_vente_mad", ev_p, fin),
                "clients": etat_dimension(clients, "client_id", "ville", ev_c, fin),
                "commandes": etat_commandes(commandes, fin),
                "lignes_commande": lignes[lignes.updated_at < fin],
                "lots_production": lots.loc[lots.updated_at < fin, publics]}

    fin0 = pd.Timestamp(debut) + pd.Timedelta(days=o.jours)
    volumes = {}
    for nom, df in etat(fin0).items():
        ecrire(df, sortie / "erp" / "initial" / f"{nom}.csv")
        volumes[nom] = len(df)
    for j in range(o.increments):
        d1 = fin0 + pd.Timedelta(days=j)
        for nom, df in etat(d1 + pd.Timedelta(days=1)).items():
            delta = df[df.updated_at >= d1]
            if len(delta):
                ecrire(delta, sortie / "erp" / "increments" / f"{d1:%Y-%m-%d}" / f"{nom}.csv")

    verite = {k: 0 for k in ["qualite_nb_rejets_illisible", "qualite_nb_rejets_negatif", "qualite_lot_inconnu",
                             "qualite_virgule_decimale", "qualite_date_francaise", "qualite_defaut_mal_ecrit", "qualite_doublon"]}
    ecrire_qualite(rng, lots, fours, sortie / "csv" / "qualite", debut + timedelta(days=o.jours * 2 // 3), verite)
    verite["maintenance_ordres"] = ecrire_maintenance(rng, lots, sortie / "csv" / "maintenance")

    capteurs = salir_capteurs(rng, generer_capteurs(rng, lots, produits, o.pas_capteurs), verite)
    for jour, g in capteurs.groupby(capteurs.ingest_time.dt.date):
        g = g.assign(event_time=iso(g.event_time), ingest_time=iso(g.ingest_time))
        chemin = sortie / "eventstream_historique" / f"date={jour}" / "capteurs.jsonl"
        chemin.parent.mkdir(parents=True, exist_ok=True)
        g.to_json(chemin, orient="records", lines=True)

    verite.update({"lots_total": len(lots), "lots_avec_surchauffe": int(lots._incident.sum()),
                   "clients_ayant_change_de_ville": len(ev_c), "produits_ayant_change_de_prix": len(ev_p),
                   "taux_rebut_moyen_normal": round(float(lots.loc[~lots._incident, "_taux_rebut"].mean()), 4),
                   "taux_rebut_moyen_surchauffe": round(float(lots.loc[lots._incident, "_taux_rebut"].mean()), 4)})
    rapport = {"parametres": vars(o), "volumes_initiaux": volumes, "anomalies_et_controles": verite}
    ecrire(lots.loc[lots._incident, ["lot_id", "four_id", "_min_surchauffe", "_ecart"]].rename(
        columns={"_min_surchauffe": "minutes_surchauffe", "_ecart": "ecart_c"}), sortie / "verite_terrain" / "lots_surchauffe.csv")
    (sortie / "verite_terrain" / "rapport.json").write_text(json.dumps(rapport, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(rapport, indent=2, ensure_ascii=False))
    return rapport


if __name__ == "__main__":
    main()
