# =====================================================================
#  Ce Soir On Regarde — application Flask
#  Tire au sort un film ou une série dans ta liste, avec TMDB.
#  Comptes, amis et historique des titres regardés.
#  Lancer : python Python\app.py  puis ouvrir http://127.0.0.1:5000
#
#  SOMMAIRE DU FICHIER
#   0. Configuration : chemins, Flask, base de données, sécurité, TMDB
#      + Modèles (tables) : Utilisateur, Titre, Envie, Visionnage, Amitie
#      + importer_csv : remplit le catalogue vide au démarrage
#   1. Fonctions utilitaires : TMDB (liste_genres, genres_tmdb, rechercher_tmdb,
#      chercher_affiche, details_tmdb) et comptes (amis_de, sont_amis, ...)
#   2. Contrôles avant chaque requête : origine des formulaires (CSRF)
#   3. Routes (adresses du site) :
#        /                       accueil        -> index.html
#        /catalogue/<type_>      catalogue      -> catalogue.html
#        /ajouter                ajouter        (action)
#        /ma-liste/ajouter/<id>  ajouter_a_ma_liste (action)
#        /ma-liste/retirer/<id>  retirer_de_ma_liste (action)
#        /tirage/<type_>         tirage         -> tirage.html
#        /titre/<id>             detail         -> detail.html
#        /vu/<id>                marquer_vu     (action : ajoute à l'historique)
#        /remettre/<id>          remettre       (action : retire de l'historique)
#        /supprimer/<id>         supprimer      (action, administrateur)
#        /soiree                 soiree         -> soiree.html (films de tout le groupe)
#        /soiree/vu/<id>         soiree_vu      (action : historique de tous les présents)
#        /selection              selection      (action sur plusieurs titres cochés)
#        /importer               importer       -> importer.html (export Letterboxd)
#        /historique             historique     -> historique.html
#        /amis                   amis           -> amis.html
#        /amis/...               demander / accepter / refuser (actions)
#        /profil/<pseudo>        profil         -> profil.html
#        /inscription            inscription    -> inscription.html
#        /connexion              connexion      -> connexion.html
#        /deconnexion            deconnexion    (action)
#        /recherche              recherche      -> recherche.html
#        /suggestions            suggestions    (JSON pour l'autocomplétion)
#        /sante                  sante          (texte "ok" pour le réveil)
#   4. Lancement du serveur
#
#  Autres fichiers Python :
#   import_csv.py : remplit le catalogue avec CSV/films.csv et CSV/series.csv
#   affiches.py   : ajoute les affiches TMDB aux titres qui n'en ont pas
#   test_tmdb.py  : vérifie que la clé TMDB fonctionne
# =====================================================================

import os                       # chemins de fichiers et variables d'environnement
import csv                      # lecture des fichiers CSV (remplissage automatique)
import hmac                     # comparaison sûre du code d'invitation
import re                       # vérification du format des pseudos
import random                   # tirage au sort de la soirée
import io                       # lire un fichier envoyé directement en mémoire
import zipfile                  # ouvrir l'export Letterboxd (fichier .zip)
from concurrent.futures import ThreadPoolExecutor, wait   # appels TMDB en parallèle (import)
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests                 # appels HTTP vers l'API TMDB
from dotenv import load_dotenv  # lit le fichier .env
from flask import (Flask, render_template, request, redirect, url_for, flash,
                   jsonify, abort, g)
from flask_sqlalchemy import SQLAlchemy  # base de données en Python (sans écrire de SQL)
from flask_login import (LoginManager, UserMixin, login_user, logout_user,
                         login_required, current_user)
from sqlalchemy.orm import joinedload   # charger un lien (ex : le titre d'un visionnage) dans la même requête
from werkzeug.security import generate_password_hash, check_password_hash

# Charge les variables du fichier .env (ex : TMDB_API_KEY) dans l'environnement
load_dotenv()


# ---------------------------------------------------------------------
#  Emplacement de la base de données locale (SQLite)
# ---------------------------------------------------------------------
# Chemin ABSOLU du dossier Python/ : la base est toujours au même endroit,
# peu importe comment ou d'où on lance le script.
DOSSIER_PYTHON = os.path.dirname(os.path.abspath(__file__))
DOSSIER_BASE = os.path.join(DOSSIER_PYTHON, "instance")
os.makedirs(DOSSIER_BASE, exist_ok=True)
CHEMIN_BASE = os.path.join(DOSSIER_BASE, "database.db")


# ---------------------------------------------------------------------
#  Création de l'application
# ---------------------------------------------------------------------
app = Flask(__name__, template_folder="../HTML", static_folder="../CSS", static_url_path="/css")

# Clé secrète : signe le cookie de session (c'est lui qui garde l'utilisateur connecté).
# En ligne, une vraie valeur aléatoire est définie sur Render.
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-change-moi")

# Cookies de session plus sûrs :
#  - HttpOnly : le JavaScript de la page ne peut pas lire le cookie
#  - SameSite=Lax : le cookie n'est pas envoyé par les formulaires d'un AUTRE site (anti-CSRF)
#  - Secure (en ligne seulement) : le cookie ne circule qu'en HTTPS. Render définit la variable RENDER.
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = bool(os.getenv("RENDER"))
app.config["REMEMBER_COOKIE_HTTPONLY"] = True
app.config["REMEMBER_COOKIE_SAMESITE"] = "Lax"
app.config["REMEMBER_COOKIE_SECURE"] = bool(os.getenv("RENDER"))

# Adresse de la base : DATABASE_URL si elle existe (Neon, en ligne), sinon SQLite local
URL_BASE = os.getenv("DATABASE_URL", f"sqlite:///{CHEMIN_BASE}")
# Neon donne "postgresql://..." : on précise le pilote psycopg -> "postgresql+psycopg://..."
if URL_BASE.startswith("postgres://"):
    URL_BASE = URL_BASE.replace("postgres://", "postgresql+psycopg://", 1)
elif URL_BASE.startswith("postgresql://"):
    URL_BASE = URL_BASE.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = URL_BASE
# Vérifie que la connexion est vivante avant de s'en servir (Neon se met en veille)
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True}
db = SQLAlchemy(app)

# Taille maximum d'un fichier envoyé (import Letterboxd) : 10 Mo.
# Au-delà, Flask refuse la requête (erreur 413) avant même de la lire.
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

# Code d'invitation demandé à l'inscription : seuls tes amis à qui tu le donnes
# peuvent créer un compte. Variable CODE_INVITATION, ou à défaut APP_MOT_DE_PASSE
# (déjà définie sur Render). Sans aucune des deux (en local) : inscription libre.
CODE_INVITATION = os.getenv("CODE_INVITATION") or os.getenv("APP_MOT_DE_PASSE")

# Flask-Login : gère la connexion (qui est connecté, sur toutes les pages)
login_manager = LoginManager(app)
login_manager.login_view = "connexion"   # page vers laquelle on renvoie si non connecté
login_manager.login_message = "Connecte-toi pour faire ça."
login_manager.login_message_category = "erreur"

# Infos TMDB
TMDB_CLE = os.getenv("TMDB_API_KEY")
TMDB_URL = "https://api.themoviedb.org/3"
TMDB_IMAGES = "https://image.tmdb.org/t/p/w342"   # w342 = image de 342 pixels de large


def maintenant():
    """Date et heure actuelles (UTC), pour l'historique et les inscriptions."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


# #####################################################################
#
#   MODÈLES : les tables de la base de données
#   Une classe = une table. Chaque db.Column = une colonne.
#   db.ForeignKey = clé étrangère (lien vers une ligne d'une autre table).
#
# #####################################################################

# ---------------------------------------------------------------------
#  TABLE utilisateur : les comptes
#  UserMixin ajoute ce dont Flask-Login a besoin (is_authenticated, get_id...).
# ---------------------------------------------------------------------
class Utilisateur(UserMixin, db.Model):
    __tablename__ = "utilisateur"
    id = db.Column(db.Integer, primary_key=True)
    pseudo = db.Column(db.String(30), unique=True, nullable=False)   # unique : pas deux fois le même
    mot_de_passe_hash = db.Column(db.String(255), nullable=False)    # jamais le mot de passe en clair
    est_admin = db.Column(db.Boolean, default=False)                 # le 1er inscrit (toi)
    date_inscription = db.Column(db.DateTime, default=maintenant)

    def definir_mot_de_passe(self, mot_de_passe):
        # Hachage salé : même si la base fuit, on ne retrouve pas les mots de passe
        self.mot_de_passe_hash = generate_password_hash(mot_de_passe)

    def verifier_mot_de_passe(self, mot_de_passe):
        return check_password_hash(self.mot_de_passe_hash, mot_de_passe)


# ---------------------------------------------------------------------
#  TABLE titre : le catalogue commun (films et séries)
# ---------------------------------------------------------------------
class Titre(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titre = db.Column(db.String(200), nullable=False)
    genre = db.Column(db.String(50), nullable=False)
    annee = db.Column(db.Integer)
    type = db.Column(db.String(10), nullable=False)     # "film" ou "serie"
    # Ancienne colonne de la version sans comptes. Elle n'est plus utilisée pour
    # le tirage (c'est la table visionnage qui sait qui a vu quoi), mais on la garde
    # pour ne pas avoir à modifier la table existante sur Neon.
    vu = db.Column(db.Boolean, default=False)
    affiche = db.Column(db.String(300))                 # URL de l'affiche TMDB (facultatif)

    # cascade : si un titre est supprimé, ses envies et visionnages le sont aussi
    envies = db.relationship("Envie", back_populates="titre", cascade="all, delete-orphan")
    visionnages = db.relationship("Visionnage", back_populates="titre", cascade="all, delete-orphan")


# ---------------------------------------------------------------------
#  TABLE envie : « ma liste » (les titres que chacun veut regarder)
#  Table d'association entre utilisateur et titre (relation N-N).
# ---------------------------------------------------------------------
class Envie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    utilisateur_id = db.Column(db.Integer, db.ForeignKey("utilisateur.id"), nullable=False)
    titre_id = db.Column(db.Integer, db.ForeignKey("titre.id"), nullable=False)
    date_ajout = db.Column(db.DateTime, default=maintenant)
    titre = db.relationship("Titre", back_populates="envies")
    # Un même titre ne peut être qu'une fois dans la liste d'une personne
    __table_args__ = (db.UniqueConstraint("utilisateur_id", "titre_id"),)


# ---------------------------------------------------------------------
#  TABLE visionnage : l'historique (qui a vu quoi, et quand)
# ---------------------------------------------------------------------
class Visionnage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    utilisateur_id = db.Column(db.Integer, db.ForeignKey("utilisateur.id"), nullable=False)
    titre_id = db.Column(db.Integer, db.ForeignKey("titre.id"), nullable=False)
    date = db.Column(db.DateTime, default=maintenant)
    titre = db.relationship("Titre", back_populates="visionnages")
    utilisateur = db.relationship("Utilisateur")


# ---------------------------------------------------------------------
#  TABLE amitie : les liens entre amis
#  statut = "attente" (demande envoyée) ou "acceptee"
# ---------------------------------------------------------------------
class Amitie(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    demandeur_id = db.Column(db.Integer, db.ForeignKey("utilisateur.id"), nullable=False)
    destinataire_id = db.Column(db.Integer, db.ForeignKey("utilisateur.id"), nullable=False)
    statut = db.Column(db.String(10), default="attente", nullable=False)
    date = db.Column(db.DateTime, default=maintenant)
    demandeur = db.relationship("Utilisateur", foreign_keys=[demandeur_id])
    destinataire = db.relationship("Utilisateur", foreign_keys=[destinataire_id])
    __table_args__ = (db.UniqueConstraint("demandeur_id", "destinataire_id"),)


# Flask-Login demande comment retrouver un utilisateur à partir de l'id stocké
# dans le cookie de session
@login_manager.user_loader
def charger_utilisateur(utilisateur_id):
    return db.session.get(Utilisateur, int(utilisateur_id))


# ---------------------------------------------------------------------
#  FONCTION importer_csv()
#  Remplit le catalogue avec les CSV s'il est vide (au démarrage)
# ---------------------------------------------------------------------
DOSSIER_CSV = os.path.join(DOSSIER_PYTHON, "..", "CSV")

def importer_csv():
    """Importe films.csv et series.csv si le catalogue est vide. Renvoie le nombre importé."""
    if Titre.query.count() > 0:
        return 0
    total = 0
    for nom_fichier, type_ in [("films.csv", "film"), ("series.csv", "serie")]:
        chemin = os.path.join(DOSSIER_CSV, nom_fichier)
        if not os.path.exists(chemin):
            continue
        with open(chemin, encoding="utf-8") as f:
            for ligne in csv.DictReader(f):
                db.session.add(Titre(titre=ligne["titre"], genre=ligne["genre"],
                                     annee=int(ligne["annee"]) if ligne["annee"] else None,
                                     type=type_, vu=ligne["vu"] == "1"))
                total += 1
    db.session.commit()
    return total


# Au démarrage (en local comme sur Render) : créer les tables manquantes
# (create_all ne modifie ni n'efface les tables existantes), puis remplir le catalogue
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
#  FONCTIONS des comptes : amis, ma liste, historique
# ---------------------------------------------------------------------
def amis_de(utilisateur):
    """Liste des amis (amitiés acceptées, dans les deux sens)."""
    liens = Amitie.query.options(joinedload(Amitie.demandeur), joinedload(Amitie.destinataire)).filter(
        Amitie.statut == "acceptee",
        db.or_(Amitie.demandeur_id == utilisateur.id, Amitie.destinataire_id == utilisateur.id),
    ).all()
    amis = [l.destinataire if l.demandeur_id == utilisateur.id else l.demandeur for l in liens]
    return sorted(amis, key=lambda u: u.pseudo.lower())


def lien_amitie(a, b):
    """L'amitié (acceptée ou en attente) entre a et b, dans un sens ou dans l'autre, ou None."""
    return Amitie.query.filter(db.or_(
        db.and_(Amitie.demandeur_id == a.id, Amitie.destinataire_id == b.id),
        db.and_(Amitie.demandeur_id == b.id, Amitie.destinataire_id == a.id),
    )).first()


def sont_amis(a, b):
    lien = lien_amitie(a, b)
    return lien is not None and lien.statut == "acceptee"


def ids_vus(utilisateur):
    """Ensemble des id des titres déjà vus par cet utilisateur."""
    return {v.titre_id for v in Visionnage.query.filter_by(utilisateur_id=utilisateur.id)}


def ids_envies(utilisateur):
    """Ensemble des id des titres dans « ma liste » de cet utilisateur."""
    return {e.titre_id for e in Envie.query.filter_by(utilisateur_id=utilisateur.id)}


def rattacher_donnees_existantes(utilisateur):
    """Au 1er compte créé (toi) : les titres de l'ancienne version deviennent
    ta liste, et ceux marqués « vu » entrent dans ton historique."""
    for t in Titre.query.all():
        if t.vu:
            db.session.add(Visionnage(utilisateur_id=utilisateur.id, titre_id=t.id))
        else:
            db.session.add(Envie(utilisateur_id=utilisateur.id, titre_id=t.id))


def adresse_interne(cible):
    """Vrai si « cible » est une adresse de CE site (évite les redirections vers
    un site pirate via ?next=https://...)."""
    morceaux = urlparse(cible or "")
    return not morceaux.netloc and not morceaux.scheme and (cible or "").startswith("/")


# ---------------------------------------------------------------------
#  CONTEXTE  injecter_etat()
#  Rend disponibles dans TOUTES les pages HTML deux petites fonctions :
#  dans_ma_liste(titre) et deja_vu(titre), plus le nombre de demandes d'amis.
#  Les ensembles sont calculés une seule fois par page (rangés dans g).
# ---------------------------------------------------------------------
@app.context_processor
def injecter_etat():
    def _etat():
        if "etat" not in g:
            if current_user.is_authenticated:
                g.etat = (ids_envies(current_user), ids_vus(current_user))
            else:
                g.etat = (set(), set())
        return g.etat

    def dans_ma_liste(t):
        return t.id in _etat()[0]

    def deja_vu(t):
        return t.id in _etat()[1]

    def nb_demandes():
        if not current_user.is_authenticated:
            return 0
        return Amitie.query.filter_by(destinataire_id=current_user.id, statut="attente").count()

    return {"dans_ma_liste": dans_ma_liste, "deja_vu": deja_vu, "nb_demandes": nb_demandes}


# #####################################################################
#
#   PARTIE 2 — CONTRÔLES AVANT CHAQUE REQUÊTE
#
# #####################################################################

# ---------------------------------------------------------------------
#  CONTRÔLE  verifier_origine()  (anti-CSRF)
#  Un formulaire (POST) doit venir de CE site. Si le navigateur indique qu'il
#  vient d'un autre site (en-tête Origin ou Referer), on refuse (403).
#  Avec SameSite=Lax sur le cookie, c'est une double protection contre le CSRF :
#  un site piégé ne peut pas déclencher d'action en ton nom.
# ---------------------------------------------------------------------
@app.before_request
def verifier_origine():
    if request.method != "POST":
        return None
    provenance = request.headers.get("Origin") or request.headers.get("Referer")
    if provenance and urlparse(provenance).netloc != request.host:
        abort(403)
    return None


# #####################################################################
#
#   PARTIE 3 — ROUTES (les adresses du site)
#   PAGE    = affiche une page HTML (méthode GET) : ouverte aux visiteurs
#   ACTION  = modifie la base puis redirige (méthode POST) : compte requis
#             (@login_required renvoie vers la page de connexion sinon)
#   DONNÉES = renvoie du JSON ou du texte
#
# #####################################################################

# ---------------------------------------------------------------------
#  PAGE  /  -> index.html
#  Connecté : nombre de titres de MA liste pas encore vus.
#  Visiteur : taille du catalogue commun.
# ---------------------------------------------------------------------
@app.route("/")
def accueil():
    def compter(type_):
        requete = Titre.query.filter_by(type=type_)
        if current_user.is_authenticated:
            # UNE seule requête SQL (jointure + NOT EXISTS) au lieu d'une requête par titre :
            # avec une base distante, 200 petites requêtes = plusieurs secondes d'attente
            deja_vu = db.exists().where(Visionnage.titre_id == Titre.id,
                                        Visionnage.utilisateur_id == current_user.id)
            requete = (requete.join(Envie)
                       .filter(Envie.utilisateur_id == current_user.id, ~deja_vu))
        return requete.count()
    return render_template("index.html", nb_films=compter("film"), nb_series=compter("serie"))


# ---------------------------------------------------------------------
#  PAGE  /catalogue/<type_>  -> catalogue.html
#  Connecté : SEULEMENT mes titres, en deux onglets :
#   - « liste » : ma liste (ce que je veux voir)
#   - « vus »   : mon historique (ce que j'ai déjà vu)
#  Les titres ajoutés par mes amis n'apparaissent pas chez moi.
#  Visiteur : tout le catalogue du site (démonstration).
#  Filtre optionnel par genre : /catalogue/film?vue=vus&genre=Horreur
# ---------------------------------------------------------------------
@app.route("/catalogue/<type_>")
def catalogue(type_):
    genre_actif = request.args.get("genre")
    if current_user.is_authenticated:
        vue = request.args.get("vue", "liste")
        if vue not in ("liste", "vus"):
            vue = "liste"
    else:
        vue = "tout"

    requete = Titre.query.filter(Titre.type == type_)
    if vue == "liste":
        # Jointure avec la table envie : seulement les titres de MA liste
        requete = (requete.join(Envie).filter(Envie.utilisateur_id == current_user.id)
                   .order_by(Titre.titre))
    elif vue == "vus":
        # Jointure avec la table visionnage : mes titres vus, du plus récent au plus ancien
        requete = (requete.join(Visionnage).filter(Visionnage.utilisateur_id == current_user.id)
                   .order_by(Visionnage.date.desc()))
    else:
        requete = requete.order_by(Titre.titre)
    tous = requete.all()

    # Genres de CETTE vue (pas ceux des autres), puis filtre par genre
    genres = sorted({t.genre for t in tous})
    titres = [t for t in tous if not genre_actif or t.genre == genre_actif]

    return render_template("catalogue.html", type_=type_, titres=titres, vue=vue,
                           genres=genres, genre_actif=genre_actif)


# ---------------------------------------------------------------------
#  ACTION  POST /ajouter
#  Ajoute un titre au catalogue commun (s'il n'y est pas déjà) ET à ma liste.
# ---------------------------------------------------------------------
@app.route("/ajouter", methods=["POST"])
@login_required
def ajouter():
    titre = request.form.get("titre", "").strip()
    genre = request.form.get("genre", "").strip()
    type_ = request.form.get("type_", "film")
    annee = request.form.get("annee")
    affiche = request.form.get("affiche") or None

    # On revérifie côté serveur : le "required" du HTML se contourne facilement
    if not titre or not genre or type_ not in ("film", "serie"):
        flash("Le titre et le genre sont obligatoires.", "erreur")
        return redirect(url_for("catalogue", type_="film" if type_ not in ("film", "serie") else type_))

    annee = int(annee) if annee and annee.isdigit() else None

    # Le titre existe déjà dans le catalogue commun ? On le réutilise (pas de doublon)
    existant = Titre.query.filter(db.func.lower(Titre.titre) == titre.lower(),
                                  Titre.type == type_, Titre.annee == annee).first()
    if existant:
        nouveau = existant
    else:
        if not affiche:
            affiche = chercher_affiche(titre, annee, type_)   # affiche automatique
        nouveau = Titre(titre=titre, genre=genre, type=type_, annee=annee, affiche=affiche)
        db.session.add(nouveau)
        db.session.flush()   # flush : la base attribue l'id sans encore valider (commit)

    if nouveau.id not in ids_envies(current_user):
        db.session.add(Envie(utilisateur_id=current_user.id, titre_id=nouveau.id))
    db.session.commit()
    flash(f"« {nouveau.titre} » est dans ta liste.", "succes")
    # Post/Redirect/Get : après un POST on redirige, pour éviter un double ajout
    return redirect(url_for("catalogue", type_=type_, genre=nouveau.genre))


# ---------------------------------------------------------------------
#  ACTIONS  POST /ma-liste/ajouter/<id>  et  /ma-liste/retirer/<id>
#  Ajouter un titre du catalogue commun à ma liste, ou l'en retirer.
# ---------------------------------------------------------------------
@app.route("/ma-liste/ajouter/<int:id>", methods=["POST"])
@login_required
def ajouter_a_ma_liste(id):
    titre = db.get_or_404(Titre, id)
    if titre.id not in ids_envies(current_user):
        db.session.add(Envie(utilisateur_id=current_user.id, titre_id=titre.id))
        db.session.commit()
    if not appel_rapide():
        flash(f"« {titre.titre} » ajouté à ta liste.", "succes")
    return retour_apres_action(titre)


@app.route("/ma-liste/retirer/<int:id>", methods=["POST"])
@login_required
def retirer_de_ma_liste(id):
    titre = db.get_or_404(Titre, id)
    Envie.query.filter_by(utilisateur_id=current_user.id, titre_id=titre.id).delete()
    db.session.commit()
    if not appel_rapide():
        flash(f"« {titre.titre} » retiré de ta liste.", "succes")
    return retour_apres_action(titre)


# ---------------------------------------------------------------------
#  PAGE  /tirage/<type_>  -> tirage.html
#  Le cœur du projet. Connecté : tirage dans MA liste, parmi ce que je n'ai
#  pas vu. Visiteur : tirage dans tout le catalogue (démonstration).
# ---------------------------------------------------------------------
@app.route("/tirage/<type_>")
def tirage(type_):
    genre = request.args.get("genre")
    requete = Titre.query.filter_by(type=type_)
    if current_user.is_authenticated:
        # Dans ma liste…
        requete = requete.join(Envie).filter(Envie.utilisateur_id == current_user.id)
        # …et que je n'ai PAS vu (sous-requête NOT EXISTS)
        deja_vu = db.exists().where(Visionnage.titre_id == Titre.id,
                                    Visionnage.utilisateur_id == current_user.id)
        requete = requete.filter(~deja_vu)
    if genre:
        requete = requete.filter(Titre.genre == genre)
    # La base mélange les lignes au hasard (ORDER BY RANDOM()) et on prend la première
    titre = requete.order_by(db.func.random()).first()
    return render_template("tirage.html", titre=titre, type_=type_, genre=genre)


# ---------------------------------------------------------------------
#  PAGE  /titre/<id>  -> detail.html
#  Fiche détaillée + (connecté) lesquels de mes amis l'ont déjà vu.
# ---------------------------------------------------------------------
@app.route("/titre/<int:id>")
def detail(id):
    titre = db.get_or_404(Titre, id)
    infos = details_tmdb(titre)   # None si TMDB ne répond pas : la page s'affiche quand même

    # Bonus : si le titre n'avait pas d'affiche, on en profite pour l'enregistrer
    if infos and infos["affiche"] and not titre.affiche:
        titre.affiche = infos["affiche"]
        db.session.commit()

    amis_qui_ont_vu = []
    if current_user.is_authenticated:
        ids_amis = {a.id for a in amis_de(current_user)}
        amis_qui_ont_vu = sorted({v.utilisateur.pseudo for v in
                                  Visionnage.query.options(joinedload(Visionnage.utilisateur))
                                  .filter(Visionnage.titre_id == titre.id,
                                          Visionnage.utilisateur_id.in_(ids_amis))} if ids_amis else set())

    return render_template("detail.html", titre=titre, infos=infos, type_=titre.type,
                           amis_qui_ont_vu=amis_qui_ont_vu)


# ---------------------------------------------------------------------
#  FONCTION retour_apres_action(titre)
#  Après une action, on revient sur la page d'où vient le bouton
#  (champ caché « retour »), sinon sur le catalogue.
# ---------------------------------------------------------------------
def appel_rapide():
    """Vrai si le bouton a été cliqué en mode « rapide » : le JavaScript envoie
    le formulaire en arrière-plan (en-tête X-Rapide) et retire la carte de
    l'écran lui-même, sans recharger la page."""
    return request.headers.get("X-Rapide") == "1"


def retour_apres_action(titre):
    if appel_rapide():
        return "", 204   # 204 = « fait, rien à afficher »
    retour = request.form.get("retour")
    if retour == "detail":
        return redirect(url_for("detail", id=titre.id))
    if retour == "historique":
        return redirect(url_for("historique"))
    if adresse_interne(retour):
        return redirect(retour)
    return redirect(url_for("catalogue", type_=titre.type, genre=titre.genre))


# ---------------------------------------------------------------------
#  ACTION  POST /vu/<id>
#  « Je le regarde » : ajoute le titre à MON historique (avec la date)
#  et le retire de ma liste. Les autres utilisateurs ne sont pas concernés.
# ---------------------------------------------------------------------
@app.route("/vu/<int:id>", methods=["POST"])
@login_required
def marquer_vu(id):
    titre = db.get_or_404(Titre, id)
    if titre.id not in ids_vus(current_user):
        db.session.add(Visionnage(utilisateur_id=current_user.id, titre_id=titre.id))
    Envie.query.filter_by(utilisateur_id=current_user.id, titre_id=titre.id).delete()
    db.session.commit()
    if not appel_rapide():
        flash(f"Bon visionnage ! « {titre.titre} » est dans ton historique.", "succes")
    return retour_apres_action(titre)


# ---------------------------------------------------------------------
#  ACTION  POST /remettre/<id>
#  Retire le titre de MON historique et le remet dans ma liste.
# ---------------------------------------------------------------------
@app.route("/remettre/<int:id>", methods=["POST"])
@login_required
def remettre(id):
    titre = db.get_or_404(Titre, id)
    Visionnage.query.filter_by(utilisateur_id=current_user.id, titre_id=titre.id).delete()
    if titre.id not in ids_envies(current_user):
        db.session.add(Envie(utilisateur_id=current_user.id, titre_id=titre.id))
    db.session.commit()
    if not appel_rapide():
        flash(f"« {titre.titre} » est de retour dans ta liste.", "succes")
    return retour_apres_action(titre)


# ---------------------------------------------------------------------
#  ACTION  POST /supprimer/<id>
#  Supprime un titre du catalogue COMMUN : réservé à l'administrateur.
# ---------------------------------------------------------------------
@app.route("/supprimer/<int:id>", methods=["POST"])
@login_required
def supprimer(id):
    if not current_user.est_admin:
        abort(403)   # 403 = interdit : connecté, mais pas le droit
    titre = db.get_or_404(Titre, id)
    db.session.delete(titre)   # cascade : ses envies et visionnages partent avec
    db.session.commit()
    flash(f"« {titre.titre} » supprimé du catalogue.", "succes")
    return redirect(url_for("catalogue", type_=titre.type, vue="tout"))


# ---------------------------------------------------------------------
#  FONCTION participants_soiree(ids_demandes)
#  Transforme les id cochés dans le formulaire en liste d'utilisateurs,
#  en ne gardant QUE moi et mes amis (on ne peut pas inviter un inconnu
#  en modifiant l'adresse). Moi, je suis toujours présent.
# ---------------------------------------------------------------------
def participants_soiree(ids_demandes):
    amis = {a.id: a for a in amis_de(current_user)}
    presents = [current_user]
    for i in ids_demandes:
        if i in amis and amis[i] not in presents:
            presents.append(amis[i])
    return presents


def lire_ids(valeurs):
    """Convertit une liste de textes ("4", "7") en entiers, en ignorant le reste."""
    return [int(v) for v in valeurs if str(v).isdigit()]


# ---------------------------------------------------------------------
#  PAGE  /soiree  -> soiree.html
#  Le catalogue commun du groupe présent ce soir :
#   - mode « tous » : les titres que TOUS les présents ont dans leur liste
#   - mode « un »   : les titres qu'AU MOINS UN des présents a dans sa liste
#  …et qu'AUCUN des présents n'a déjà vus. Puis filtre par genre et tirage.
# ---------------------------------------------------------------------
@app.route("/soiree")
@login_required
def soiree():
    presents = participants_soiree(lire_ids(request.args.getlist("p")))
    ids = [u.id for u in presents]
    mode = request.args.get("mode", "tous")
    if mode not in ("tous", "un"):
        mode = "tous"
    type_ = request.args.get("type_", "film")
    if type_ not in ("film", "serie"):
        type_ = "film"
    genre = request.args.get("genre")

    # Sous-requête : les titres présents dans les listes des participants
    envies = db.session.query(Envie.titre_id).filter(Envie.utilisateur_id.in_(ids))
    if mode == "tous":
        # GROUP BY + HAVING : on garde un titre seulement si le nombre de
        # participants DIFFÉRENTS qui l'ont dans leur liste = nombre de présents
        envies = (envies.group_by(Envie.titre_id)
                  .having(db.func.count(db.distinct(Envie.utilisateur_id)) == len(ids)))

    # NOT EXISTS : aucun des présents ne l'a déjà vu
    deja_vu = db.exists().where(Visionnage.titre_id == Titre.id,
                                Visionnage.utilisateur_id.in_(ids))

    requete = Titre.query.filter(Titre.type == type_, Titre.id.in_(envies), ~deja_vu)
    catalogue_groupe = requete.order_by(Titre.titre).all()

    # Les genres disponibles ce soir (avant le filtre), pour les boutons
    genres = sorted({t.genre for t in catalogue_groupe})
    titres = [t for t in catalogue_groupe if not genre or t.genre == genre]

    # Tirage au sort parmi les titres affichés
    tire = random.choice(titres) if request.args.get("tirer") and titres else None

    return render_template("soiree.html", amis=amis_de(current_user), presents=presents,
                           ids_presents=ids, mode=mode, type_=type_, genre=genre,
                           genres=genres, titres=titres, tire=tire, page="soiree")


# ---------------------------------------------------------------------
#  ACTION  POST /soiree/vu/<id>
#  « On le regarde » : le titre entre dans l'historique de TOUS les
#  présents et sort de leurs listes. Il ne sera plus proposé au groupe.
# ---------------------------------------------------------------------
@app.route("/soiree/vu/<int:id>", methods=["POST"])
@login_required
def soiree_vu(id):
    titre = db.get_or_404(Titre, id)
    presents = participants_soiree(lire_ids(request.form.getlist("p")))
    for u in presents:
        if titre.id not in ids_vus(u):
            db.session.add(Visionnage(utilisateur_id=u.id, titre_id=titre.id))
        Envie.query.filter_by(utilisateur_id=u.id, titre_id=titre.id).delete()
    db.session.commit()
    noms = ", ".join(u.pseudo for u in presents)
    flash(f"Bonne soirée ! « {titre.titre} » ajouté à l'historique de : {noms}.", "succes")
    return redirect(url_for("soiree", p=[u.id for u in presents[1:]],
                            mode=request.form.get("mode", "tous"),
                            type_=titre.type))


# ---------------------------------------------------------------------
#  ACTION  POST /selection
#  Plusieurs titres cochés d'un coup (mode « Sélectionner » du catalogue) :
#   retirer -> retirer de ma liste      vu    -> marquer comme vus
#   pasvu   -> retirer de l'historique  supprimer -> supprimer du catalogue (admin)
# ---------------------------------------------------------------------
@app.route("/selection", methods=["POST"])
@login_required
def selection():
    action = request.form.get("action")
    ids = lire_ids(request.form.getlist("ids"))
    if action == "supprimer" and not current_user.est_admin:
        abort(403)
    titres = Titre.query.filter(Titre.id.in_(ids)).all() if ids else []
    vus = ids_vus(current_user)
    for t in titres:
        if action == "retirer":
            Envie.query.filter_by(utilisateur_id=current_user.id, titre_id=t.id).delete()
        elif action == "vu":
            if t.id not in vus:
                db.session.add(Visionnage(utilisateur_id=current_user.id, titre_id=t.id))
            Envie.query.filter_by(utilisateur_id=current_user.id, titre_id=t.id).delete()
        elif action == "pasvu":
            Visionnage.query.filter_by(utilisateur_id=current_user.id, titre_id=t.id).delete()
        elif action == "supprimer":
            db.session.delete(t)
    db.session.commit()
    if titres:
        textes = {"retirer": "retiré(s) de ta liste", "vu": "ajouté(s) à ton historique",
                  "pasvu": "retiré(s) de ton historique", "supprimer": "supprimé(s) du catalogue"}
        flash(f"{len(titres)} titre(s) {textes.get(action, 'traité(s)')}.", "succes")
    retour = request.form.get("retour")
    return redirect(retour if adresse_interne(retour) else url_for("catalogue", type_="film"))


# ---------------------------------------------------------------------
#  FONCTIONS de l'import Letterboxd
#  L'export Letterboxd (Settings > Data > Export your data) est un .zip
#  qui contient notamment :
#   watchlist.csv : les films à voir          -> Ma liste
#   watched.csv   : tous les films vus        -> historique
#   diary.csv     : le journal, avec la date réelle de visionnage (« Watched Date »)
#  Colonnes utiles : Name (titre), Year (année), Date, Watched Date.
# ---------------------------------------------------------------------
FICHIERS_LETTERBOXD = ("watchlist.csv", "watched.csv", "diary.csv")
TAILLE_MAX_CSV = 5 * 1024 * 1024   # 5 Mo par fichier, largement assez


def lire_export_letterboxd(fichier):
    """Renvoie {"watchlist.csv": texte, "watched.csv": texte, ...} à partir
    du .zip ou d'un .csv envoyé. Seuls les fichiers utiles sont lus."""
    nom = (fichier.filename or "").lower()
    donnees = fichier.read()
    contenus = {}
    if nom.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(donnees)) as archive:
            for info in archive.infolist():
                base = info.filename.rsplit("/", 1)[-1].lower()
                # On ne lit que les 3 fichiers utiles, et pas s'ils sont énormes
                # (protection contre une « bombe zip »)
                if base in FICHIERS_LETTERBOXD and info.file_size <= TAILLE_MAX_CSV:
                    contenus[base] = archive.read(info).decode("utf-8-sig")
    elif nom.endswith(".csv"):
        if "watchlist" in nom:
            base = "watchlist.csv"
        elif "diary" in nom:
            base = "diary.csv"
        else:
            base = "watched.csv"
        contenus[base] = donnees[:TAILLE_MAX_CSV].decode("utf-8-sig")
    return contenus


def lire_date(texte):
    """« 2025-05-01 » -> datetime, ou None si vide / mal écrit."""
    try:
        return datetime.strptime((texte or "").strip()[:10], "%Y-%m-%d")
    except ValueError:
        return None


def chercher_film_tmdb(nom, annee):
    """Cherche un film sur TMDB. Renvoie {"titre_fr", "genre", "affiche"} ou None."""
    try:
        params = {"query": nom}
        if annee:
            params["year"] = annee
        reponse = requests.get(f"{TMDB_URL}/search/movie",
                               params={"api_key": TMDB_CLE, "language": "fr-FR", **params},
                               timeout=8)
        reponse.raise_for_status()
        resultats = reponse.json().get("results", [])
        if not resultats:
            return None
        r = resultats[0]
        noms = CACHE_IMPORT_GENRES or {}
        ids = r.get("genre_ids", [])
        return {"titre_fr": r.get("title") or nom,
                "genre": noms.get(ids[0]) if ids else None,
                "affiche": TMDB_IMAGES + r["poster_path"] if r.get("poster_path") else None}
    except (requests.RequestException, ValueError):
        return None


CACHE_IMPORT_GENRES = {}


def importer_letterboxd(utilisateur, contenus):
    """Importe les films dans la liste et l'historique de l'utilisateur.
    Renvoie (nb_liste, nb_vus, nb_nouveaux_titres)."""
    # 1) Lecture des CSV : clé = (titre en minuscules, année)
    vus = {}        # clé -> (nom, année, date de visionnage)
    a_voir = {}     # clé -> (nom, année)
    for nom_fichier in ("watched.csv", "diary.csv"):
        for ligne in csv.DictReader(io.StringIO(contenus.get(nom_fichier, ""))):
            nom = (ligne.get("Name") or "").strip()
            annee = int(ligne["Year"]) if (ligne.get("Year") or "").strip().isdigit() else None
            if not nom:
                continue
            date = lire_date(ligne.get("Watched Date")) or lire_date(ligne.get("Date"))
            cle = (nom.lower(), annee)
            ancienne = vus.get(cle, (None, None, None))[2]
            # On garde la date de visionnage la plus récente
            if cle not in vus or (date and (ancienne is None or date > ancienne)):
                vus[cle] = (nom, annee, date)
    for ligne in csv.DictReader(io.StringIO(contenus.get("watchlist.csv", ""))):
        nom = (ligne.get("Name") or "").strip()
        annee = int(ligne["Year"]) if (ligne.get("Year") or "").strip().isdigit() else None
        if nom and (nom.lower(), annee) not in vus:
            a_voir[(nom.lower(), annee)] = (nom, annee)

    films = {cle: (v[0], v[1]) for cle, v in vus.items()}
    films.update(a_voir)

    # 2) TMDB : titre français, genre et affiche. Les appels sont faits EN PARALLÈLE
    #    (8 à la fois) et limités à 40 secondes au total pour ne pas bloquer le site.
    try:
        CACHE_IMPORT_GENRES.update(genres_tmdb("movie"))
    except (requests.RequestException, ValueError):
        pass
    infos = {}
    with ThreadPoolExecutor(max_workers=8) as executeur:
        taches = {executeur.submit(chercher_film_tmdb, nom, annee): cle
                  for cle, (nom, annee) in films.items()}
        termine, _ = wait(taches, timeout=40)
        for tache in termine:
            infos[taches[tache]] = tache.result()

    # 3) Création ou réutilisation des titres, puis liste / historique
    mes_vus, mes_envies = ids_vus(utilisateur), ids_envies(utilisateur)
    nb_liste = nb_vus = nb_nouveaux = 0
    for cle, (nom, annee) in films.items():
        info = infos.get(cle) or {}
        titre_fr = info.get("titre_fr") or nom
        titre = (Titre.query.filter(Titre.type == "film", Titre.annee == annee,
                                    db.func.lower(Titre.titre).in_([titre_fr.lower(), nom.lower()]))
                 .first())
        if titre is None:
            titre = Titre(titre=titre_fr, genre=info.get("genre") or "Autre", annee=annee,
                          type="film", affiche=info.get("affiche"))
            db.session.add(titre)
            db.session.flush()
            nb_nouveaux += 1
        if cle in vus:
            if titre.id not in mes_vus:
                db.session.add(Visionnage(utilisateur_id=utilisateur.id, titre_id=titre.id,
                                          date=vus[cle][2] or maintenant()))
                mes_vus.add(titre.id)
                nb_vus += 1
            Envie.query.filter_by(utilisateur_id=utilisateur.id, titre_id=titre.id).delete()
            mes_envies.discard(titre.id)
        elif titre.id not in mes_envies and titre.id not in mes_vus:
            db.session.add(Envie(utilisateur_id=utilisateur.id, titre_id=titre.id))
            mes_envies.add(titre.id)
            nb_liste += 1
    db.session.commit()
    return nb_liste, nb_vus, nb_nouveaux


# ---------------------------------------------------------------------
#  PAGE + ACTION  /importer  -> importer.html
#  Envoi de l'export Letterboxd (.zip, ou un .csv seul).
# ---------------------------------------------------------------------
@app.route("/importer", methods=["GET", "POST"])
@login_required
def importer():
    if request.method == "POST":
        fichier = request.files.get("fichier")
        if not fichier or not fichier.filename:
            flash("Choisis un fichier .zip ou .csv.", "erreur")
            return redirect(url_for("importer"))
        try:
            contenus = lire_export_letterboxd(fichier)
        except (zipfile.BadZipFile, UnicodeDecodeError):
            contenus = {}
        if not contenus:
            flash("Fichier non reconnu : envoie le .zip de l'export Letterboxd, "
                  "ou watchlist.csv / watched.csv / diary.csv.", "erreur")
            return redirect(url_for("importer"))
        nb_liste, nb_vus, nb_nouveaux = importer_letterboxd(current_user, contenus)
        flash(f"Import terminé : {nb_liste} film(s) ajouté(s) à ta liste, "
              f"{nb_vus} à ton historique ({nb_nouveaux} nouveau(x) titre(s) dans le catalogue).",
              "succes")
        return redirect(url_for("catalogue", type_="film"))
    return render_template("importer.html", page="importer")


# ---------------------------------------------------------------------
#  PAGE  /historique  -> historique.html
#  Mes titres vus, du plus récent au plus ancien.
# ---------------------------------------------------------------------
@app.route("/historique")
@login_required
def historique():
    # joinedload : récupère les titres dans la MÊME requête (sinon une requête par ligne)
    vus = (Visionnage.query.options(joinedload(Visionnage.titre))
           .filter_by(utilisateur_id=current_user.id)
           .order_by(Visionnage.date.desc()).all())
    return render_template("historique.html", visionnages=vus, page="historique",
                           personne=current_user)


# ---------------------------------------------------------------------
#  PAGE  /amis  -> amis.html
#  Mes amis, les demandes reçues et envoyées, et la recherche de pseudos.
# ---------------------------------------------------------------------
@app.route("/amis")
@login_required
def amis():
    q = request.args.get("q", "").strip()
    resultats = []
    if q:
        resultats = (Utilisateur.query
                     .filter(Utilisateur.pseudo.ilike(f"%{q}%"), Utilisateur.id != current_user.id)
                     .order_by(Utilisateur.pseudo).limit(20).all())
    recues = Amitie.query.filter_by(destinataire_id=current_user.id, statut="attente").all()
    envoyees = Amitie.query.filter_by(demandeur_id=current_user.id, statut="attente").all()
    liens = {}
    for u in resultats:
        liens[u.id] = lien_amitie(current_user, u)
    return render_template("amis.html", amis=amis_de(current_user), recues=recues,
                           envoyees=envoyees, q=q, resultats=resultats, liens=liens, page="amis")


# ---------------------------------------------------------------------
#  ACTIONS  amis : demander, accepter, refuser / annuler / supprimer
# ---------------------------------------------------------------------
@app.route("/amis/demander/<int:id>", methods=["POST"])
@login_required
def demander_ami(id):
    autre = db.get_or_404(Utilisateur, id)
    if autre.id == current_user.id:
        abort(400)
    lien = lien_amitie(current_user, autre)
    if lien is None:
        db.session.add(Amitie(demandeur_id=current_user.id, destinataire_id=autre.id))
        db.session.commit()
        flash(f"Demande envoyée à {autre.pseudo}.", "succes")
    elif lien.statut == "attente" and lien.destinataire_id == current_user.id:
        # Il m'avait déjà demandé : on accepte directement
        lien.statut = "acceptee"
        db.session.commit()
        flash(f"Toi et {autre.pseudo} êtes maintenant amis.", "succes")
    return redirect(url_for("amis", q=request.form.get("q", "")))


@app.route("/amis/accepter/<int:id>", methods=["POST"])
@login_required
def accepter_ami(id):
    lien = db.get_or_404(Amitie, id)
    if lien.destinataire_id != current_user.id:   # seul le destinataire peut accepter
        abort(403)
    lien.statut = "acceptee"
    db.session.commit()
    flash(f"Toi et {lien.demandeur.pseudo} êtes maintenant amis.", "succes")
    return redirect(url_for("amis"))


@app.route("/amis/refuser/<int:id>", methods=["POST"])
@login_required
def refuser_ami(id):
    """Refuser une demande, annuler la sienne, ou retirer un ami."""
    lien = db.get_or_404(Amitie, id)
    if current_user.id not in (lien.demandeur_id, lien.destinataire_id):
        abort(403)
    db.session.delete(lien)
    db.session.commit()
    flash("C'est fait.", "succes")
    return redirect(url_for("amis"))


# ---------------------------------------------------------------------
#  PAGE  /profil/<pseudo>  -> profil.html
#  L'historique d'un ami. Visible seulement par lui-même et ses amis.
# ---------------------------------------------------------------------
@app.route("/profil/<pseudo>")
@login_required
def profil(pseudo):
    personne = Utilisateur.query.filter_by(pseudo=pseudo).first_or_404()
    if personne.id != current_user.id and not sont_amis(current_user, personne):
        abort(403)   # pas ami : pas le droit de voir son historique
    vus = (Visionnage.query.options(joinedload(Visionnage.titre))
           .filter_by(utilisateur_id=personne.id)
           .order_by(Visionnage.date.desc()).limit(100).all())
    nb_liste = Envie.query.filter_by(utilisateur_id=personne.id).count()
    return render_template("profil.html", personne=personne, visionnages=vus, nb_liste=nb_liste)


# ---------------------------------------------------------------------
#  PAGE + ACTION  /inscription  -> inscription.html
#  Création de compte, avec code d'invitation. Le 1er compte devient
#  administrateur et récupère les titres de l'ancienne version.
# ---------------------------------------------------------------------
FORMAT_PSEUDO = re.compile(r"^[A-Za-z0-9_-]{3,30}$")   # lettres, chiffres, _ et -, 3 à 30

@app.route("/inscription", methods=["GET", "POST"])
def inscription():
    if current_user.is_authenticated:
        return redirect(url_for("accueil"))
    if request.method == "POST":
        pseudo = request.form.get("pseudo", "").strip()
        mdp = request.form.get("mot_de_passe", "")
        confirmation = request.form.get("confirmation", "")
        code = request.form.get("code", "")

        erreur = None
        if CODE_INVITATION and not hmac.compare_digest(code, CODE_INVITATION):
            erreur = "Code d'invitation incorrect."
        elif not FORMAT_PSEUDO.match(pseudo):
            erreur = "Pseudo : 3 à 30 caractères (lettres, chiffres, _ ou -)."
        elif len(mdp) < 8:
            erreur = "Le mot de passe doit faire au moins 8 caractères."
        elif mdp != confirmation:
            erreur = "Les deux mots de passe sont différents."
        elif Utilisateur.query.filter(db.func.lower(Utilisateur.pseudo) == pseudo.lower()).first():
            erreur = "Ce pseudo est déjà pris."

        if erreur:
            flash(erreur, "erreur")
            return render_template("inscription.html", pseudo=pseudo, page="inscription")

        premier = Utilisateur.query.count() == 0
        nouveau = Utilisateur(pseudo=pseudo, est_admin=premier)
        nouveau.definir_mot_de_passe(mdp)
        db.session.add(nouveau)
        db.session.flush()
        if premier:
            rattacher_donnees_existantes(nouveau)
        db.session.commit()
        login_user(nouveau, remember=True)
        flash(f"Bienvenue {pseudo} !", "succes")
        return redirect(url_for("accueil"))
    return render_template("inscription.html", page="inscription")


# ---------------------------------------------------------------------
#  PAGE + ACTION  /connexion  -> connexion.html
# ---------------------------------------------------------------------
@app.route("/connexion", methods=["GET", "POST"])
def connexion():
    if current_user.is_authenticated:
        return redirect(url_for("accueil"))
    if request.method == "POST":
        pseudo = request.form.get("pseudo", "").strip()
        mdp = request.form.get("mot_de_passe", "")
        utilisateur = Utilisateur.query.filter(db.func.lower(Utilisateur.pseudo) == pseudo.lower()).first()
        # Même message que le pseudo existe ou non : on ne révèle pas quels comptes existent
        if utilisateur is None or not utilisateur.verifier_mot_de_passe(mdp):
            flash("Pseudo ou mot de passe incorrect.", "erreur")
            return render_template("connexion.html", pseudo=pseudo, page="connexion")
        login_user(utilisateur, remember=True)   # remember : reste connecté plusieurs jours
        flash(f"Content de te revoir, {utilisateur.pseudo} !", "succes")
        suivant = request.args.get("next")
        return redirect(suivant if adresse_interne(suivant) else url_for("accueil"))
    return render_template("connexion.html", page="connexion")


@app.route("/deconnexion", methods=["POST"])
@login_required
def deconnexion():
    logout_user()
    flash("Tu es déconnecté.", "succes")
    return redirect(url_for("accueil"))


# ---------------------------------------------------------------------
#  PAGE  /recherche  -> recherche.html
#  Recherche sur TMDB avec affiches, et ajout à ma liste en un clic.
# ---------------------------------------------------------------------
@app.route("/recherche")
def recherche():
    q = request.args.get("q", "").strip()
    type_ = request.args.get("type_", "film")
    resultats = []
    if q:
        try:
            resultats = rechercher_tmdb(q, type_)
        except requests.RequestException:
            flash("Impossible de joindre TMDB. Vérifie ta connexion et ta clé API.", "erreur")
    return render_template("recherche.html", q=q, type_=type_, resultats=resultats,
                           genres=liste_genres(type_), page="recherche")


# ---------------------------------------------------------------------
#  DONNÉES  /suggestions  -> JSON (autocomplétion, JavaScript de base.html)
# ---------------------------------------------------------------------
@app.route("/suggestions")
def suggestions():
    q = request.args.get("q", "").strip()
    type_ = request.args.get("type_", "film")
    if len(q) < 2:
        return jsonify([])
    try:
        return jsonify(rechercher_tmdb(q, type_, limite=6))
    except requests.RequestException:
        return jsonify([])


# ---------------------------------------------------------------------
#  DONNÉES  /sante  -> "ok"
#  Page ultra légère pour le workflow de réveil (GitHub Actions) : elle ne
#  touche PAS à la base, donc la base Neon peut continuer à se mettre en veille.
# ---------------------------------------------------------------------
@app.route("/sante")
def sante():
    return "ok", 200, {"Content-Type": "text/plain; charset=utf-8"}


# #####################################################################
#
#   PARTIE 4 — LANCEMENT DU SERVEUR
#   En ligne, ce bloc n'est pas utilisé : c'est gunicorn qui lance l'application
#   (commande Render : gunicorn --chdir Python app:app).
#
# #####################################################################
if __name__ == "__main__":
    app.run(debug=True)   # debug=True : rechargement auto + erreurs détaillées (local uniquement)
