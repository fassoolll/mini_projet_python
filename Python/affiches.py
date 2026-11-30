# =====================================================================
#  Script affiches.py : ajoute l'affiche TMDB à tous les titres
#  qui n'en ont pas encore (par exemple ceux importés depuis les CSV).
#  À lancer une fois : python Python\affiches.py
#  (on peut le relancer sans risque : il ne traite que les titres sans affiche)
# =====================================================================
from app import app, db, Titre, chercher_affiche

# app_context() : nécessaire pour utiliser la base en dehors du serveur
with app.app_context():
    sans_affiche = Titre.query.filter(Titre.affiche.is_(None)).all()
    print(f"{len(sans_affiche)} titres sans affiche, recherche sur TMDB…")

    trouvees = 0
    # Pour chaque titre, on demande son affiche à TMDB
    for t in sans_affiche:
        affiche = chercher_affiche(t.titre, t.annee, t.type)
        if affiche:
            t.affiche = affiche
            trouvees += 1
            print(f"  OK   {t.titre}")
        else:
            print(f"  ---  {t.titre} (pas trouvée)")

    db.session.commit()   # on enregistre toutes les affiches trouvées d'un coup
    print(f"Terminé : {trouvees} affiches ajoutées.")
