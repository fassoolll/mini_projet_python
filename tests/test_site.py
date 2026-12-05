# =====================================================================
#  test_site.py : tests automatiques du site (lancés par pytest)
#  Chaque fonction qui commence par test_ est un test.
#  assert = « je vérifie que… » : si c'est faux, le test échoue.
#  Rappel des comptes de test (conftest.py) : fazul (admin), lucas, emma.
#  Titres : Scream (id 1, film), Friends (id 2, série), dans la liste de fazul.
# =====================================================================
import app as m
from conftest import connecter


# ---------- Visiteur (non connecté) ----------

def test_visiteur_peut_lire(client):
    assert client.get("/").status_code == 200
    assert "Scream" in client.get("/catalogue/film").text
    assert client.get("/titre/1").status_code == 200
    assert "Scream" in client.get("/tirage/film").text      # tirage dans tout le catalogue


def test_visiteur_ne_peut_pas_modifier(client):
    reponse = client.post("/vu/1")
    assert reponse.status_code == 302                         # renvoyé…
    assert "/connexion" in reponse.headers["Location"]        # …vers la connexion
    assert client.post("/supprimer/1").status_code == 302
    assert client.get("/titre/1").status_code == 200          # Scream existe toujours


def test_pages_privees(client):
    assert client.get("/historique").status_code == 302
    assert client.get("/amis").status_code == 302


def test_sante(client):
    reponse = client.get("/sante")
    assert reponse.status_code == 200 and reponse.text == "ok"


# ---------- Inscription et connexion ----------

def test_inscription_avec_code(client):
    reponse = client.post("/inscription", data={"pseudo": "nouveau", "mot_de_passe": "12345678",
                                                "confirmation": "12345678", "code": "code-test"})
    assert reponse.status_code == 302                         # connecté puis redirigé
    with m.app.app_context():
        u = m.Utilisateur.query.filter_by(pseudo="nouveau").first()
        assert u is not None and not u.est_admin
        assert u.mot_de_passe_hash != "12345678"              # jamais stocké en clair


def test_inscription_mauvais_code(client):
    reponse = client.post("/inscription", data={"pseudo": "pirate", "mot_de_passe": "12345678",
                                                "confirmation": "12345678", "code": "faux"})
    assert "invitation incorrect" in reponse.text           # message d'erreur affiché
    with m.app.app_context():
        assert m.Utilisateur.query.filter_by(pseudo="pirate").first() is None


def test_inscription_pseudo_deja_pris(client):
    reponse = client.post("/inscription", data={"pseudo": "Fazul", "mot_de_passe": "12345678",
                                                "confirmation": "12345678", "code": "code-test"})
    assert "déjà pris" in reponse.text


def test_premier_inscrit_recupere_les_titres(client):
    with m.app.app_context():               # on repart d'une base sans aucun compte
        m.Envie.query.delete()
        m.Utilisateur.query.delete()
        m.db.session.get(m.Titre, 1).vu = True                # Scream était « vu » dans l'ancienne version
        m.db.session.commit()
    client.post("/inscription", data={"pseudo": "moi", "mot_de_passe": "12345678",
                                      "confirmation": "12345678", "code": "code-test"})
    with m.app.app_context():
        moi = m.Utilisateur.query.filter_by(pseudo="moi").first()
        assert moi.est_admin
        assert m.Visionnage.query.filter_by(utilisateur_id=moi.id, titre_id=1).count() == 1
        assert m.Envie.query.filter_by(utilisateur_id=moi.id, titre_id=2).count() == 1


def test_connexion_mauvais_mot_de_passe(client):
    reponse = connecter(client, "fazul", "faux")
    assert "incorrect" in reponse.text
    assert client.get("/historique").status_code == 302       # toujours pas connecté


def test_connexion_puis_deconnexion(client):
    assert connecter(client, "fazul").status_code == 302
    assert client.get("/historique").status_code == 200
    client.post("/deconnexion")
    assert client.get("/historique").status_code == 302


# ---------- Ma liste, tirage, historique ----------

def test_tirage_dans_ma_liste(client):
    connecter(client, "lucas")                                # lucas : liste vide
    assert "Plus aucun titre" in client.get("/tirage/film").text
    client.post("/ma-liste/ajouter/1")
    assert "Scream" in client.get("/tirage/film").text


def test_je_le_regarde_va_dans_historique(client):
    connecter(client, "fazul")
    client.post("/vu/1")
    assert "Scream" in client.get("/historique").text
    assert "Plus aucun titre" in client.get("/tirage/film").text   # plus tiré
    client.post("/remettre/1")                                # « je ne l'ai pas vu »
    assert "Scream" in client.get("/tirage/film").text


def test_historique_est_personnel(client):
    connecter(client, "fazul")
    client.post("/vu/1")
    client.post("/deconnexion")
    connecter(client, "lucas")
    assert "Rien pour l'instant" in client.get("/historique").text   # historique de lucas vide


def test_ajouter_un_titre(client):
    connecter(client, "lucas")
    client.post("/ajouter", data={"titre": "Alien", "genre": "Science-fiction",
                                  "annee": "1979", "type_": "film"})
    assert "Alien" in client.get("/catalogue/film?vue=liste").text
    # Le même titre ajouté par quelqu'un d'autre n'est pas créé en double
    client.post("/deconnexion")
    connecter(client, "emma")
    client.post("/ajouter", data={"titre": "alien", "genre": "Science-fiction",
                                  "annee": "1979", "type_": "film"})
    with m.app.app_context():
        assert m.Titre.query.filter(m.db.func.lower(m.Titre.titre) == "alien").count() == 1


def test_seul_admin_supprime(client):
    connecter(client, "lucas")
    assert client.post("/supprimer/1").status_code == 403    # 403 = interdit
    client.post("/deconnexion")
    connecter(client, "fazul")
    client.post("/supprimer/1")
    assert client.get("/titre/1").status_code == 404


# ---------- Amis ----------

def demande_puis_acceptation(client, de="fazul", a="lucas"):
    connecter(client, de)
    with m.app.app_context():
        id_dest = m.Utilisateur.query.filter_by(pseudo=a).first().id
    client.post(f"/amis/demander/{id_dest}")
    client.post("/deconnexion")
    connecter(client, a)
    with m.app.app_context():
        lien = m.Amitie.query.first()
        assert lien.statut == "attente"
        lien_id = lien.id
    client.post(f"/amis/accepter/{lien_id}")


def test_demande_et_acceptation(client):
    demande_puis_acceptation(client)
    assert "fazul" in client.get("/amis").text
    with m.app.app_context():
        assert m.Amitie.query.first().statut == "acceptee"


def test_profil_reserve_aux_amis(client):
    connecter(client, "emma")
    assert client.get("/profil/fazul").status_code == 403     # pas amie avec fazul
    client.post("/deconnexion")
    demande_puis_acceptation(client)                          # fazul et lucas deviennent amis
    assert client.get("/profil/fazul").status_code == 200     # lucas voit le profil de fazul


def test_ami_voit_qui_a_vu(client):
    demande_puis_acceptation(client)                          # lucas connecté, ami de fazul
    client.post("/deconnexion")
    connecter(client, "fazul")
    client.post("/vu/1")
    client.post("/deconnexion")
    connecter(client, "lucas")
    assert "Déjà vu par fazul" in client.get("/titre/1").text


def test_on_ne_peut_pas_accepter_a_la_place_d_un_autre(client):
    connecter(client, "fazul")
    with m.app.app_context():
        id_lucas = m.Utilisateur.query.filter_by(pseudo="lucas").first().id
    client.post(f"/amis/demander/{id_lucas}")
    with m.app.app_context():
        lien_id = m.Amitie.query.first().id
    assert client.post(f"/amis/accepter/{lien_id}").status_code == 403   # fazul ≠ destinataire


# ---------- Sécurité des formulaires ----------

def test_formulaire_venant_d_un_autre_site_refuse(client):
    connecter(client, "fazul")
    reponse = client.post("/vu/1", headers={"Origin": "https://site-pirate.example"})
    assert reponse.status_code == 403


# ---------- Soirée ----------

def ids_de(*pseudos):
    with m.app.app_context():
        return [m.Utilisateur.query.filter_by(pseudo=p).first().id for p in pseudos]


def mettre_dans_liste(pseudo, titre_id):
    with m.app.app_context():
        uid = ids_de(pseudo)[0]
        m.db.session.add(m.Envie(utilisateur_id=uid, titre_id=titre_id))
        m.db.session.commit()


def test_soiree_titres_que_tout_le_monde_veut(client):
    demande_puis_acceptation(client)                 # fazul et lucas amis, lucas connecté
    client.post("/deconnexion")
    connecter(client, "fazul")
    (id_lucas,) = ids_de("lucas")
    # fazul a Scream dans sa liste, lucas non : pas de titre commun
    page = client.get(f"/soiree?p={id_lucas}&mode=tous").text
    assert "Aucun titre en commun" in page
    # Mode « au moins une personne » : Scream apparaît
    assert "Scream" in client.get(f"/soiree?p={id_lucas}&mode=un").text
    # lucas l'ajoute aussi : il devient commun
    mettre_dans_liste("lucas", 1)
    assert "Scream" in client.get(f"/soiree?p={id_lucas}&mode=tous").text


def test_soiree_exclut_ce_qu_un_present_a_vu(client):
    demande_puis_acceptation(client)                 # lucas connecté
    client.post("/ma-liste/ajouter/1")
    client.post("/vu/1")                             # lucas a vu Scream
    client.post("/deconnexion")
    connecter(client, "fazul")
    (id_lucas,) = ids_de("lucas")
    assert "Scream" in client.get("/soiree?mode=un").text            # fazul seul : proposé
    assert "Scream" not in client.get(f"/soiree?p={id_lucas}&mode=un").text   # avec lucas : non


def test_soiree_tirage_et_on_le_regarde(client):
    demande_puis_acceptation(client)
    mettre_dans_liste("lucas", 1)
    client.post("/deconnexion")
    connecter(client, "fazul")
    (id_lucas,) = ids_de("lucas")
    assert "Ce soir, on regarde" in client.get(f"/soiree?p={id_lucas}&tirer=1").text
    client.post("/soiree/vu/1", data={"p": [str(id_lucas)], "mode": "tous"})
    with m.app.app_context():
        assert m.Visionnage.query.filter_by(titre_id=1).count() == 2   # fazul ET lucas
        assert m.Envie.query.filter_by(titre_id=1).count() == 0        # sorti des deux listes


def test_soiree_ignore_les_non_amis(client):
    connecter(client, "fazul")
    (id_emma,) = ids_de("emma")                      # emma n'est pas amie avec fazul
    client.post("/soiree/vu/1", data={"p": [str(id_emma)]})
    with m.app.app_context():
        assert m.Visionnage.query.filter_by(utilisateur_id=id_emma).count() == 0


# ---------------------------------------------------------------------
#  Catalogue personnel, actions rapides, sélection, import Letterboxd
# ---------------------------------------------------------------------
def test_catalogue_n_affiche_que_mes_titres(client):
    # lucas ajoute un film : il ne doit pas apparaître chez fazul
    with m.app.app_context():
        t = m.Titre(titre="Titanic", genre="Drame", annee=1997, type="film")
        m.db.session.add(t)
        m.db.session.commit()
        mettre_dans_liste("lucas", t.id)
    connecter(client, "fazul")
    page = client.get("/catalogue/film").get_data(as_text=True)
    assert "Scream" in page and "Titanic" not in page
    assert "Déjà vu" in page and "Tout le catalogue" not in page


def test_onglet_deja_vu(client):
    connecter(client, "fazul")
    client.post("/vu/1", follow_redirects=True)   # consomme le message « Bon visionnage »
    assert "Scream" not in client.get("/catalogue/film").get_data(as_text=True)
    assert "Scream" in client.get("/catalogue/film?vue=vus").get_data(as_text=True)


def test_action_rapide_renvoie_204(client):
    connecter(client, "fazul")
    rep = client.post("/ma-liste/retirer/1", headers={"X-Rapide": "1"})
    assert rep.status_code == 204
    with m.app.app_context():
        assert 1 not in m.ids_envies(m.Utilisateur.query.filter_by(pseudo="fazul").first())


def test_selection_multiple(client):
    connecter(client, "fazul")
    client.post("/selection", data={"action": "vu", "ids": ["1", "2"]})
    with m.app.app_context():
        fazul = m.Utilisateur.query.filter_by(pseudo="fazul").first()
        assert m.ids_vus(fazul) == {1, 2} and m.ids_envies(fazul) == set()


def test_selection_supprimer_reservee_admin(client):
    connecter(client, "lucas")
    assert client.post("/selection", data={"action": "supprimer", "ids": ["1"]}).status_code == 403


def test_import_letterboxd(client, monkeypatch):
    import io
    import zipfile
    # TMDB remplacé : renvoie toujours un genre « Drame »
    monkeypatch.setattr(m, "chercher_film_tmdb",
                        lambda nom, annee: {"titre_fr": nom, "genre": "Drame", "affiche": None})
    monkeypatch.setattr(m, "genres_tmdb", lambda type_: {})
    zip_memoire = io.BytesIO()
    with zipfile.ZipFile(zip_memoire, "w") as z:
        z.writestr("watchlist.csv", "Date,Name,Year,Letterboxd URI\n"
                                    "2025-01-01,Dune,2021,https://boxd.it/a\n"
                                    "2025-01-01,Scream,1996,https://boxd.it/b\n")
        z.writestr("diary.csv", "Date,Name,Year,Letterboxd URI,Rating,Rewatch,Tags,Watched Date\n"
                                "2025-03-02,Scream,1996,https://boxd.it/c,4,,,2025-03-01\n")
    zip_memoire.seek(0)
    connecter(client, "lucas")
    rep = client.post("/importer", data={"fichier": (zip_memoire, "letterboxd.zip")},
                      content_type="multipart/form-data")
    assert rep.status_code == 302
    with m.app.app_context():
        lucas = m.Utilisateur.query.filter_by(pseudo="lucas").first()
        dune = m.Titre.query.filter_by(titre="Dune").first()
        assert dune is not None and dune.id in m.ids_envies(lucas)
        # Scream existait déjà : réutilisé (pas de doublon), et classé en « vu » avec sa date
        assert m.Titre.query.filter_by(titre="Scream").count() == 1
        v = m.Visionnage.query.filter_by(utilisateur_id=lucas.id, titre_id=1).first()
        assert v is not None and v.date.strftime("%Y-%m-%d") == "2025-03-01"
        assert 1 not in m.ids_envies(lucas)


def test_import_fichier_invalide(client):
    import io
    connecter(client, "lucas")
    rep = client.post("/importer", data={"fichier": (io.BytesIO(b"pas un zip"), "x.zip")},
                      content_type="multipart/form-data", follow_redirects=True)
    assert "non reconnu" in rep.get_data(as_text=True)
