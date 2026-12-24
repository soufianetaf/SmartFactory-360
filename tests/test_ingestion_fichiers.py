from pathlib import Path

import pytest

from src.ingestion import SOURCES, lire_nouveaux

RACINE = Path(__file__).parents[1]
ENTETE = "controle_id,lot_id,date_controle,taille_echantillon,nb_rejets,defaut_principal,resistance_mpa"


def deposer(landing, nom, texte):
    fichier = landing / "qualite" / nom
    fichier.parent.mkdir(parents=True, exist_ok=True)
    fichier.write_text(texte, encoding="utf-8")


def test_seulement_les_nouveaux_fichiers(spark, tmp_path):
    deposer(tmp_path, "date=2026-10-30/a.csv", f"{ENTETE}\nQ1,L1,2026-10-30 01:00:00,500,N/A,FISSURE,9.94\n")
    premier = lire_nouveaux(spark, tmp_path.as_posix(), "controles_qualite").cache()
    ligne = premier.first()
    assert ligne.nb_rejets == "N/A"  # Bronze ne corrige rien
    assert ligne.operateur is None  # ancien fichier à 7 colonnes
    assert ligne._source_file == "qualite/date=2026-10-30/a.csv"

    # Relance sans nouveau fichier : rien à copier
    assert lire_nouveaux(spark, tmp_path.as_posix(), "controles_qualite", premier) is None

    deposer(tmp_path, "date=2026-10-31/b.csv", f"{ENTETE},operateur\nQ2,L2,2026-10-31 01:00:00,500,3,ECLAT,9.1,OP05\n")
    suivant = lire_nouveaux(spark, tmp_path.as_posix(), "controles_qualite", premier).collect()
    assert [(r.controle_id, r.operateur) for r in suivant] == [("Q2", "OP05")]


@pytest.mark.skipif(not (RACINE / "csv").exists(), reason="Lancer d'abord : python scripts/generer.py --sortie .")
@pytest.mark.parametrize("table, racine, fichiers, lignes", [
    ("controles_qualite", "csv", 315, 1267),
    ("maintenance", "csv", 4, 81),
    ("capteurs", ".", 104, 180520),
])
def test_volumes_du_corrige(spark, table, racine, fichiers, lignes):
    assert table in SOURCES
    df = lire_nouveaux(spark, (RACINE / racine).as_posix(), table)
    bilan = df.selectExpr("count(*) AS n", "count(DISTINCT _source_file) AS f").first()
    assert (bilan.n, bilan.f) == (lignes, fichiers)
