# =====================================================================
#  Ce Soir On Regarde — application Flask
#  Tire au sort un film ou une série dans tes listes, avec TMDB.
#  Lancer : python Python\app.py  puis ouvrir http://127.0.0.1:5000
#
#  SOMMAIRE DU FICHIER
#   0. Configuration : chemins, Flask, base de données, TMDB
#      + Modèle Titre : la table qui stocke les films et séries
#      + importer_csv : remplit la base vide au démarrage
#      + est_admin / verifier_mot_de_passe : mode visiteur (lecture libre,
#        modifications réservées au propriétaire)
#   1. Fonctions utilitaires : liste_genres, genres_tmdb, rechercher_tmdb,
#      chercher_affiche, details_tmdb, redirection_apres_action
#   2. Routes (adresses du site) :
#        /                  accueil       -> index.html
#        /catalogue/<type_> catalogue     -> catalogue.html
#        /ajouter           ajouter       (action)
#        /tirage/<type_>    tirage        -> tirage.html
#        /titre/<id>        detail        -> detail.html
#        /vu/<id>           marquer_vu    (action)
#        /remettre/<id>     remettre      (action)
#        /supprimer/<id>    supprimer     (action)
#        /recherche         recherche     -> recherche.html
#        /suggestions       suggestions   (JSON pour l'autocomplétion)
#        /connexion         connexion     (demande le mot de passe du propriétaire)
#   3. Lancement du serveur
#
#  Autres fichiers Python :
#   import_csv.py : remplit la base avec CSV/films.csv et CSV/series.csv (une fois)
#   affiches.py   : ajoute les affiches TMDB aux titres qui n'en ont pas (une fois)
#   test_tmdb.py  : vérifie que la clé TMDB fonctionne
# =====================================================================

import os                       # chemins de fichiers et variables d'environnement
import csv                      # lecture des fichiers CSV (remplissage automatique)
import hmac                     # comparaison sûre du mot de passe
import requests                 # appels HTTP vers l'API TMDB
from dotenv import load_dotenv  # lit le fichier .env
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, Response
from flask_sqlalchemy import SQLAlchemy  # base de données en Python (sans écrire de SQL)

# Charge les variables du fichier .env (ex : TMDB_API_KEY) dans l'environnement
load_dotenv()


# ---------------------------------------------------------------------
#  Emplacement de la base de données
# ---------------------------------------------------------------------
# __file__ = le chemin de CE fichier (app.py). abspath le rend absolu
# (C:\...\Python\app.py) et dirname garde seulement le dossier (C:\...\Python).
# Grâce au chemin absolu, la base est TOUJOURS au même endroit, que l'on
# lance app.py directement ou qu'il soit importé par import_csv.py.
DOSSIER_PYTHON = os.path.dirname(os.path.abspath(__file__))
DOSSIER_BASE = os.path.join(DOSSIER_PYTHON, "instance")
os.makedirs(DOSSIER_BASE, exist_ok=True)   # crée le dossier s'il n'existe pas (sans erreur s'il existe)
CHEMIN_BASE = os.path.join(DOSSIER_BASE, "database.db")


# ---------------------------------------------------------------------
#  Création de l'application
# ---------------------------------------------------------------------
# On indique à Flask d'utiliser nos dossiers HTML/ et CSS/ au lieu de
# templates/ et static/ (".." = remonter d'un dossier depuis Python/).
app = Flask(__name__, template_folder="../HTML", static_folder="../CSS", static_url_path="/css")

# Clé secrète : nécessaire pour les messages flash. En ligne, on mettra une vraie valeur.
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-change-moi")

# Adresse de la base : DATABASE_URL si elle existe (PostgreSQL Neon, en ligne),
# sinon le fichier SQLite local.
URL_BASE = os.getenv("DATABASE_URL", f"sqlite:///{CHEMIN_BASE}")
# Neon donne une adresse "postgresql://..." : on précise à SQLAlchemy d'utiliser
# le pilote psycopg (version 3) en écrivant "postgresql+psycopg://..."
if URL_BASE.startswith("postgres://"):
    URL_BASE = URL_BASE.replace("postgres://", "postgresql+psycopg://", 1)
elif URL_BASE.startswith("postgresql://"):
    URL_BASE = URL_BASE.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = URL_BASE
# pool_pre_ping : vérifie que la connexion est encore vivante avant de s'en servir
# (Neon met la base en veille après quelques minutes sans activité)
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
db = SQLAlchemy(app)

# Mot de passe du site : défini seulement en ligne (variable APP_MOT_DE_PASSE sur Render).
# En local, sans cette variable, le site reste ouvert.
MOT_DE_PASSE = os.getenv("APP_MOT_DE_PASSE")

# Infos TMDB
TMDB_CLE = os.getenv("TMDB_API_KEY")
TMDB_URL = "https://api.themoviedb.org/3"
TMDB_IMAGES = "https://image.tmdb.org/t/p/w342"   # w342 = image de 342 pixels de large


# ---------------------------------------------------------------------
#  Modèle : la table "titre"
# ---------------------------------------------------------------------
# Une classe = une table. Chaque attribut db.Column = une colonne.
# Chaque objet Titre(...) = une ligne de la table.
class Titre(db.Model):
    id = db.Column(db.Integer, primary_key=True)        # identifiant unique, auto-incrémenté
    titre = db.Column(db.String(200), nullable=False)   # nullable=False = obligatoire
    genre = db.Column(db.String(50), nullable=False)
    annee = db.Column(db.Integer)                       # facultatif
    type = db.Column(db.String(10), nullable=False)     # "film" ou "serie"
    vu = db.Column(db.Boolean, default=False)           # True une fois regardé (suppression logique)
    affiche = db.Column(db.String(300))                 # URL de l'affiche TMDB (facultatif)


# ---------------------------------------------------------------------
#  FONCTION importer_csv()
#  Remplit la base avec CSV/films.csv et CSV/series.csv si elle est vide.
#  Appelée au démarrage : en ligne, la base Neon se remplit toute seule.
# ---------------------------------------------------------------------
DOSSIER_CSV = os.path.join(DOSSIER_PYTHON, "..", "CSV")

def importer_csv():
    """Importe les CSV dans la base, seulement si elle ne contient aucun titre.
    Renvoie le nombre de titres importés (0 si la base était déjà remplie)."""
    if Titre.query.count() > 0:
        return 0
    total = 0
    for nom_fichier, type_ in [("films.csv", "film"), ("series.csv", "serie")]:
        chemin = os.path.join(DOSSIER_CSV, nom_fichier)
        if not os.path.exists(chemin):
            continue
        with open(chemin, encoding="utf-8") as f:
            for ligne in csv.DictReader(f):
                db.session.add(Titre(
                    titre=ligne["titre"],
                    genre=ligne["genre"],
                    annee=int(ligne["annee"]) if ligne["annee"] else None,
                    type=type_,
                    vu=ligne["vu"] == "1",
                ))
                total += 1
    db.session.commit()
    return total


# Au démarrage (en local comme sur Render) : on crée la table si besoin,
# puis on la remplit avec les CSV si elle est vide.
with app.app_context():
    db.create_all()
    importer_csv()


# #####################################################################
#
#   PARTIE 1 — FONCTIONS UTILITAIRES
#   Des outils réutilisés par plusieurs pages (DRY : Don't Repeat Yourself).
#   Elles n'ont pas d'adresse : on les appelle depuis les routes.
#
# #####################################################################

# ---------------------------------------------------------------------
#  FONCTION liste_genres(type_)
#  Donne la liste des genres (Action, Horreur…) déjà présents dans la base,
#  pour les boutons de filtre et les suggestions du champ « Genre ».
# ---------------------------------------------------------------------
def liste_genres(type_):
    """Renvoie la liste triée des genres existants pour les films ou les séries."""
    # distinct() = sans doublon. Chaque résultat est un tuple d'un élément, d'où ligne[0].
    lignes = db.session.query(Titre.genre).filter_by(type=type_).distinct().all()
    return sorted(ligne[0] for ligne in lignes)


# ---------------------------------------------------------------------
#  FONCTION genres_tmdb(type_tmdb)
#  Traduit les numéros de genres de TMDB en noms (28 -> « Action »).
# ---------------------------------------------------------------------
def genres_tmdb(type_tmdb):
    """TMDB donne les genres sous forme de numéros : on récupère la correspondance
    numéro -> nom, sous forme de dictionnaire {28: "Action", 27: "Horreur", ...}."""
    reponse = requests.get(f"{TMDB_URL}/genre/{type_tmdb}/list",
                           params={"api_key": TMDB_CLE, "language": "fr-FR"}, timeout=10)
    return {g["id"]: g["name"] for g in reponse.json().get("genres", [])}


# ---------------------------------------------------------------------
#  FONCTION rechercher_tmdb(q, type_, ...)
#  Cherche un film ou une série sur TMDB et renvoie une liste simple
#  (titre, année, affiche, genre). Utilisée par Rechercher, l'autocomplétion
#  et la recherche d'affiches.
# ---------------------------------------------------------------------
def rechercher_tmdb(q, type_, limite=12, avec_genres=True):
    """Cherche un titre sur TMDB et renvoie une liste de dictionnaires simples :
    [{"titre": ..., "annee": ..., "affiche": ..., "genre": ...}, ...]
    Utilisée par la page Rechercher, l'autocomplétion et la recherche d'affiches.
    Lève requests.RequestException si TMDB ne répond pas (gérée par l'appelant)."""
    type_tmdb = "movie" if type_ == "film" else "tv"   # TMDB dit "movie" et "tv"

    # params : requests construit lui-même "?api_key=...&query=..." et encode les accents
    # timeout : on n'attend pas plus de 10 secondes une réponse
    reponse = requests.get(f"{TMDB_URL}/search/{type_tmdb}",
                           params={"api_key": TMDB_CLE, "query": q, "language": "fr-FR"},
                           timeout=10)
    reponse.raise_for_status()   # déclenche une erreur si TMDB répond 401, 404, 500…

    noms_genres = genres_tmdb(type_tmdb) if avec_genres else {}

    resultats = []
    for r in reponse.json().get("results", [])[:limite]:   # [:limite] = les N premiers
        # Les films ont "title"/"release_date", les séries "name"/"first_air_date"
        date = r.get("release_date") or r.get("first_air_date") or ""
        ids = r.get("genre_ids", [])
        resultats.append({
            "titre": r.get("title") or r.get("name"),
            "annee": date[:4],   # "2021-09-15"[:4] -> "2021"
            "affiche": TMDB_IMAGES + r["poster_path"] if r.get("poster_path") else None,
            "genre": noms_genres.get(ids[0], "") if ids else "",   # on garde le 1er genre
        })
    return resultats


# ---------------------------------------------------------------------
#  FONCTION chercher_affiche(titre, annee, type_)
#  Trouve l'URL de l'affiche d'un titre (utilisée à l'ajout et par affiches.py).
# ---------------------------------------------------------------------
def chercher_affiche(titre, annee, type_):
    """Renvoie l'URL de l'affiche TMDB d'un titre, ou None si rien n'est trouvé."""
    try:
        resultats = rechercher_tmdb(titre, type_, limite=10, avec_genres=False)
    except requests.RequestException:
        return None   # pas de connexion : on ajoute le titre sans affiche, sans planter

    # 1er choix : un résultat de la même année (évite de confondre un remake)
    for r in resultats:
        if annee and r["annee"] == str(annee) and r["affiche"]:
            return r["affiche"]
    # Sinon : le premier résultat qui a une affiche
    for r in resultats:
        if r["affiche"]:
            return r["affiche"]
    return None


# ---------------------------------------------------------------------
#  FONCTION details_tmdb(titre)
#  Récupère la fiche complète d'un titre sur TMDB : résumé, note, durée,
#  acteurs, plateformes en France, bande-annonce. Utilisée par la page détail.
# ---------------------------------------------------------------------
def details_tmdb(titre):
    """Récupère les infos détaillées d'un titre sur TMDB (résumé, note, durée,
    acteurs, plateformes en France, bande-annonce).
    Renvoie un dictionnaire, ou None si TMDB est injoignable ou ne trouve rien."""
    type_tmdb = "movie" if titre.type == "film" else "tv"
    try:
        # 1) On cherche le titre pour obtenir son identifiant TMDB
        reponse = requests.get(f"{TMDB_URL}/search/{type_tmdb}",
                               params={"api_key": TMDB_CLE, "query": titre.titre, "language": "fr-FR"},
                               timeout=10)
        reponse.raise_for_status()
        candidats = reponse.json().get("results", [])
        if not candidats:
            return None

        # On prend celui de la bonne année si possible (ex : Dune 1984 ou 2021)
        choix = candidats[0]
        if titre.annee:
            for c in candidats:
                date = c.get("release_date") or c.get("first_air_date") or ""
                if date[:4] == str(titre.annee):
                    choix = c
                    break

        # 2) On demande la fiche complète. append_to_response permet de récupérer
        #    en UN seul appel : le casting, les vidéos et les plateformes.
        reponse = requests.get(f"{TMDB_URL}/{type_tmdb}/{choix['id']}",
                               params={"api_key": TMDB_CLE, "language": "fr-FR",
                                       "append_to_response": "credits,videos,watch/providers",
                                       "include_video_language": "fr,en"},
                               timeout=10)
        reponse.raise_for_status()
        d = reponse.json()
    except requests.RequestException:
        return None

    # Plateformes d'abonnement ("flatrate") en France. Données JustWatch : à citer (pied de page).
    plateformes = d.get("watch/providers", {}).get("results", {}).get("FR", {}).get("flatrate", [])

    # Bande-annonce : la première vidéo YouTube de type "Trailer"
    # next(..., None) renvoie le premier élément trouvé, ou None s'il n'y en a pas
    videos = d.get("videos", {}).get("results", [])
    cle_video = next((v["key"] for v in videos if v.get("site") == "YouTube" and v.get("type") == "Trailer"), None)

    # Réalisation : le réalisateur pour un film, les créateurs pour une série
    if titre.type == "film":
        realisation = [p["name"] for p in d.get("credits", {}).get("crew", []) if p.get("job") == "Director"]
    else:
        realisation = [p["name"] for p in d.get("created_by", [])]

    return {
        "synopsis": d.get("overview") or "Pas de résumé disponible en français.",
        "note": round(d.get("vote_average") or 0, 1),          # note sur 10
        "nb_votes": d.get("vote_count") or 0,
        "duree": d.get("runtime"),                              # films : minutes
        "saisons": d.get("number_of_seasons"),                  # séries
        "episodes": d.get("number_of_episodes"),
        "genres": [g["name"] for g in d.get("genres", [])],
        "realisation": realisation,
        "acteurs": [a["name"] for a in d.get("credits", {}).get("cast", [])[:6]],   # 6 premiers
        "plateformes": [{"nom": p["provider_name"], "logo": "https://image.tmdb.org/t/p/w92" + p["logo_path"]}
                        for p in plateformes if p.get("logo_path")],
        "bande_annonce": f"https://www.youtube.com/watch?v={cle_video}" if cle_video else None,
        "affiche": TMDB_IMAGES + d["poster_path"] if d.get("poster_path") else None,
        "lien_tmdb": f"https://www.themoviedb.org/{type_tmdb}/{d['id']}",
    }


# ---------------------------------------------------------------------
#  FONCTION est_admin()
#  Vrai si la personne a donné le bon mot de passe (ou s'il n'y a pas de
#  mot de passe défini, en local). Faux pour un simple visiteur.
# ---------------------------------------------------------------------
def est_admin():
    if not MOT_DE_PASSE:
        return True   # en local, pas de mot de passe : tous les droits
    auth = request.authorization   # identifiants envoyés par le navigateur
    # compare_digest compare sans laisser deviner le mot de passe par le temps de réponse
    return bool(auth and auth.password and hmac.compare_digest(auth.password, MOT_DE_PASSE))


def demander_mot_de_passe():
    """Réponse 401 : le navigateur affiche sa fenêtre identifiant / mot de passe."""
    return Response("Accès réservé : mot de passe requis.", 401,
                    {"WWW-Authenticate": 'Basic realm="Ce Soir On Regarde"'})


# ---------------------------------------------------------------------
#  CONTRÔLE  verifier_mot_de_passe()  (avant CHAQUE page)
#  MODE VISITEUR : tout le monde peut LIRE (méthode GET : pages, tirages,
#  fiches, recherche). Seules les ACTIONS qui modifient la base (méthode
#  POST : ajouter, je le regarde, remettre, supprimer) demandent le mot
#  de passe. C'est le principe du moindre privilège.
# ---------------------------------------------------------------------
@app.before_request
def verifier_mot_de_passe():
    """@app.before_request : Flask exécute cette fonction avant chaque route."""
    if request.method in ("GET", "HEAD"):
        return None   # lecture : autorisée pour tout le monde
    if est_admin():
        return None   # modification avec le bon mot de passe : autorisée
    return demander_mot_de_passe()


# ---------------------------------------------------------------------
#  CONTEXTE  injecter_admin()
#  Rend la variable « admin » disponible dans TOUTES les pages HTML,
#  pour n'afficher les boutons de modification qu'au propriétaire.
# ---------------------------------------------------------------------
@app.context_processor
def injecter_admin():
    return {"admin": est_admin()}


# #####################################################################
#
#   PARTIE 2 — ROUTES (les adresses du site)
#   Une route = une adresse = une fonction.
#   PAGE    = affiche une page HTML (méthode GET)
#   ACTION  = modifie la base puis redirige (méthode POST, via un bouton)
#   DONNÉES = renvoie du JSON pour le JavaScript
#
# #####################################################################

# ---------------------------------------------------------------------
#  PAGE  /  -> index.html
#  Page d'accueil : compteurs de films et séries à voir + boutons de tirage.
# ---------------------------------------------------------------------
@app.route("/")
def accueil():
    """Page d'accueil : nombre de films et de séries pas encore vus."""
    nb_films = Titre.query.filter_by(type="film", vu=False).count()
    nb_series = Titre.query.filter_by(type="serie", vu=False).count()
    # render_template remplit HTML/index.html avec ces variables ({{ nb_films }}…)
    return render_template("index.html", nb_films=nb_films, nb_series=nb_series)


# ---------------------------------------------------------------------
#  PAGE  /catalogue/<type_>  -> catalogue.html
#  Liste des films ou des séries, filtrable par genre, avec le formulaire d'ajout.
# ---------------------------------------------------------------------
@app.route("/catalogue/<type_>")
def catalogue(type_):
    """Liste des films ou des séries (<type_> = "film" ou "serie" dans l'adresse),
    avec un filtre optionnel par genre : /catalogue/film?genre=Horreur"""
    genre_actif = request.args.get("genre")   # None s'il n'y a pas de ?genre=
    requete = Titre.query.filter_by(type=type_)
    if genre_actif:
        requete = requete.filter_by(genre=genre_actif)
    # Non vus d'abord (False avant True), puis ordre alphabétique
    titres = requete.order_by(Titre.vu, Titre.titre).all()
    return render_template("catalogue.html", type_=type_, titres=titres,
                           genres=liste_genres(type_), genre_actif=genre_actif)


# ---------------------------------------------------------------------
#  ACTION  POST /ajouter
#  Enregistre un nouveau titre (formulaire du catalogue ou bouton « + Ajouter »
#  de la recherche), avec recherche automatique de l'affiche.
# ---------------------------------------------------------------------
@app.route("/ajouter", methods=["POST"])
def ajouter():
    """Ajoute un titre envoyé par un formulaire (catalogue ou recherche)."""
    # request.form = les champs du formulaire (attribut name="..." des <input>)
    titre = request.form.get("titre", "").strip()   # strip() enlève les espaces autour
    genre = request.form.get("genre", "").strip()
    type_ = request.form.get("type_", "film")
    annee = request.form.get("annee")
    affiche = request.form.get("affiche") or None

    # On revérifie côté serveur : le "required" du HTML se contourne facilement
    if not titre or not genre:
        flash("Le titre et le genre sont obligatoires.", "erreur")
        return redirect(url_for("catalogue", type_=type_))

    annee = int(annee) if annee else None

    # Pas d'affiche fournie (ajout manuel) : on la cherche automatiquement sur TMDB
    if not affiche:
        affiche = chercher_affiche(titre, annee, type_)

    nouveau = Titre(titre=titre, genre=genre, type=type_, annee=annee, affiche=affiche)
    db.session.add(nouveau)   # prépare l'ajout
    db.session.commit()       # enregistre vraiment dans la base
    flash(f"« {titre} » ajouté à {genre}.", "succes")

    # Post/Redirect/Get : après un POST on redirige, pour éviter un double ajout si on actualise
    return redirect(url_for("catalogue", type_=type_, genre=genre))


# ---------------------------------------------------------------------
#  PAGE  /tirage/<type_>  -> tirage.html
#  Le cœur du projet : tire au sort un titre pas encore vu.
# ---------------------------------------------------------------------
@app.route("/tirage/<type_>")
def tirage(type_):
    """Le cœur du projet : choisit un titre non vu au hasard (dans un genre ou partout)."""
    genre = request.args.get("genre")
    requete = Titre.query.filter_by(type=type_, vu=False)
    if genre:
        requete = requete.filter_by(genre=genre)
    # La base mélange les lignes au hasard (ORDER BY RANDOM()) et on prend la première.
    # S'il ne reste rien, first() renvoie None et la page affiche "Plus rien à tirer !"
    titre = requete.order_by(db.func.random()).first()
    return render_template("tirage.html", titre=titre, type_=type_, genre=genre)


# ---------------------------------------------------------------------
#  PAGE  /titre/<id>  -> detail.html
#  Fiche détaillée d'un titre (clic sur une carte du catalogue).
# ---------------------------------------------------------------------
@app.route("/titre/<int:id>")
def detail(id):
    """Page de détails d'un film ou d'une série (clic sur une carte du catalogue)."""
    titre = db.get_or_404(Titre, id)
    infos = details_tmdb(titre)   # None si TMDB ne répond pas : la page s'affiche quand même

    # Bonus : si le titre n'avait pas d'affiche, on en profite pour l'enregistrer
    if infos and infos["affiche"] and not titre.affiche:
        titre.affiche = infos["affiche"]
        db.session.commit()

    return render_template("detail.html", titre=titre, infos=infos, type_=titre.type)


# ---------------------------------------------------------------------
#  FONCTION redirection_apres_action(titre)
#  Choisit où revenir après « Je le regarde » / « Remettre » :
#  sur la fiche détaillée ou sur le catalogue.
# ---------------------------------------------------------------------
def redirection_apres_action(titre):
    """Après « Je le regarde » ou « Remettre » : on revient sur la fiche si le bouton
    était sur la fiche (champ caché retour=detail), sinon sur le catalogue."""
    if request.form.get("retour") == "detail":
        return redirect(url_for("detail", id=titre.id))
    return redirect(url_for("catalogue", type_=titre.type, genre=titre.genre))


# ---------------------------------------------------------------------
#  ACTION  POST /vu/<id>
#  Bouton « Je le regarde » : marque le titre comme vu (il ne sera plus tiré).
# ---------------------------------------------------------------------
@app.route("/vu/<int:id>", methods=["POST"])
def marquer_vu(id):
    """Bouton « Je le regarde » : retire le titre de la liste (sans le supprimer)."""
    titre = db.get_or_404(Titre, id)   # page 404 propre si l'id n'existe pas
    titre.vu = True                    # modifier l'attribut suffit…
    db.session.commit()                # …puis commit() fait l'UPDATE
    flash(f"Bon visionnage ! « {titre.titre} » est retiré de la liste.", "succes")
    return redirection_apres_action(titre)


# ---------------------------------------------------------------------
#  ACTION  POST /remettre/<id>
#  Bouton « Remettre » : le titre redevient tirable.
# ---------------------------------------------------------------------
@app.route("/remettre/<int:id>", methods=["POST"])
def remettre(id):
    """Bouton « Remettre » : le titre redevient tirable."""
    titre = db.get_or_404(Titre, id)
    titre.vu = False
    db.session.commit()
    return redirection_apres_action(titre)


# ---------------------------------------------------------------------
#  ACTION  POST /supprimer/<id>
#  Bouton « Supprimer » : efface le titre de la base, définitivement.
# ---------------------------------------------------------------------
@app.route("/supprimer/<int:id>", methods=["POST"])
def supprimer(id):
    """Suppression définitive (DELETE), irréversible."""
    titre = db.get_or_404(Titre, id)
    db.session.delete(titre)
    db.session.commit()
    flash(f"« {titre.titre} » supprimé.", "succes")
    return redirect(url_for("catalogue", type_=titre.type))


# ---------------------------------------------------------------------
#  PAGE  /recherche  -> recherche.html
#  Recherche sur TMDB avec affiches, et ajout en un clic.
# ---------------------------------------------------------------------
@app.route("/recherche")
def recherche():
    """Page Rechercher : résultats TMDB avec affiche, ajoutables en un clic."""
    q = request.args.get("q", "").strip()
    type_ = request.args.get("type_", "film")
    resultats = []

    if q:
        try:
            resultats = rechercher_tmdb(q, type_)
        except requests.RequestException:
            # Mauvaise clé, pas d'internet… : message rouge au lieu d'un plantage
            flash("Impossible de joindre TMDB. Vérifie ta connexion et ta clé API.", "erreur")

    return render_template("recherche.html", q=q, type_=type_, resultats=resultats,
                           genres=liste_genres(type_), page="recherche")


# ---------------------------------------------------------------------
#  ACTION  /connexion
#  Le propriétaire clique sur « Connexion » : le navigateur demande le mot
#  de passe, puis l'envoie automatiquement sur toutes les pages suivantes.
# ---------------------------------------------------------------------
@app.route("/connexion")
def connexion():
    if not est_admin():
        return demander_mot_de_passe()
    flash("Connecté : tu peux ajouter, retirer et supprimer des titres.", "succes")
    return redirect(url_for("accueil"))


# ---------------------------------------------------------------------
#  DONNÉES  /suggestions  -> JSON
#  Utilisée par l'autocomplétion (JavaScript de base.html) pendant la frappe.
#  Renvoie des données JSON, pas une page HTML.
# ---------------------------------------------------------------------
@app.route("/suggestions")
def suggestions():
    """Autocomplétion : renvoie du JSON (des données, pas une page HTML).
    Le JavaScript de base.html l'appelle pendant que tu tapes : /suggestions?q=dun&type_=film"""
    q = request.args.get("q", "").strip()
    type_ = request.args.get("type_", "film")
    if len(q) < 2:              # inutile d'interroger TMDB pour 1 seule lettre
        return jsonify([])
    try:
        return jsonify(rechercher_tmdb(q, type_, limite=6))
    except requests.RequestException:
        return jsonify([])      # en cas d'erreur, simplement aucune suggestion


# #####################################################################
#
#   PARTIE 3 — LANCEMENT DU SERVEUR
#   Seulement si on exécute CE fichier directement (python Python\app.py),
#   pas quand il est importé par import_csv.py ou affiches.py.
#
# #####################################################################
# En ligne, ce bloc n'est PAS utilisé : c'est gunicorn qui lance l'application
# (commande de démarrage sur Render : gunicorn --chdir Python app:app).
if __name__ == "__main__":
    app.run(debug=True)   # debug=True : rechargement auto + erreurs détaillées (local uniquement)   # debug=True : rechargement auto + erreurs détaillées (local uniquement)
