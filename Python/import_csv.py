# =====================================================================
#  Import des CSV dans la base (à lancer UNE seule fois)
#  python Python\import_csv.py
# =====================================================================
import csv
import os
from app import app, db, Titre   # on réutilise l'application et le modèle de app.py

# Dossier CSV/ calculé depuis l'emplacement de ce script (fonctionne d'où qu'on le lance)
DOSSIER_CSV = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "CSV")

# Liste de tuples : (nom du fichier, type à enregistrer)
FICHIERS = [("films.csv", "film"), ("series.csv", "serie")]

# app_context() : SQLAlchemy a besoin de savoir à quelle application il appartient
with app.app_context():
    db.create_all()   # crée la table si besoin

    # Sécurité : si la base contient déjà des titres, on n'importe pas une 2e fois
    if Titre.query.count() > 0:
        print("La base contient déjà des titres : import annulé (pour éviter les doublons).")
    else:
        total = 0
        for nom_fichier, type_ in FICHIERS:
            chemin = os.path.join(DOSSIER_CSV, nom_fichier)
            with open(chemin, encoding="utf-8") as f:
                # DictReader : chaque ligne devient un dictionnaire {"titre": ..., "genre": ...}
                for ligne in csv.DictReader(f):
                    db.session.add(Titre(
                        titre=ligne["titre"],
                        genre=ligne["genre"],
                        # tout ce qui sort d'un CSV est du texte : on convertit
                        annee=int(ligne["annee"]) if ligne["annee"] else None,
                        type=type_,
                        vu=ligne["vu"] == "1",   # "1" -> True, "0" -> False
                    ))
                    total += 1
        db.session.commit()   # enregistre tout d'un coup
        print(f"{total} titres importés.")
