# =====================================================================
#  test_site.py : tests automatiques du site (lancés par pytest)
#  Chaque fonction qui commence par test_ est un test.
#  assert = « je vérifie que… » : si c'est faux, le test échoue.
# =====================================================================
import app as module_app


def test_accueil(client):
    reponse = client.get("/")
    assert reponse.status_code == 200          # 200 = la page s'affiche
    assert "Ce Soir" in reponse.text


def test_catalogue_films(client):
    reponse = client.get("/catalogue/film")
    assert reponse.status_code == 200
    assert "Scream" in reponse.text
    assert "Friends" not in reponse.text       # une série ne doit pas être dans les films


def test_tirage_trouve_le_seul_film(client):
    reponse = client.get("/tirage/film")
    assert "Scream" in reponse.text


def test_tirage_genre_vide(client):
    reponse = client.get("/tirage/film?genre=Western")
    assert "Plus rien" in reponse.text


def test_ajouter_un_titre(client):
    reponse = client.post("/ajouter", data={"titre": "Alien", "genre": "Science-fiction",
                                             "annee": "1979", "type_": "film"},
                          follow_redirects=True)
    assert reponse.status_code == 200
    assert "Alien" in reponse.text


def test_ajouter_sans_titre_refuse(client):
    reponse = client.post("/ajouter", data={"titre": "", "genre": "Horreur", "type_": "film"},
                          follow_redirects=True)
    assert "obligatoires" in reponse.text


def test_je_le_regarde_puis_plus_rien(client):
    client.post("/vu/1")                       # Scream (id 1) est marqué comme vu
    reponse = client.get("/tirage/film")
    assert "Plus rien" in reponse.text         # il ne doit plus être tiré


def test_fiche_detail(client):
    reponse = client.get("/titre/1")
    assert reponse.status_code == 200
    assert "Scream" in reponse.text


def test_supprimer(client):
    client.post("/supprimer/1")
    assert client.get("/titre/1").status_code == 404   # 404 = n'existe plus


def test_mot_de_passe(client, monkeypatch):
    monkeypatch.setattr(module_app, "MOT_DE_PASSE", "secret")
    assert client.get("/").status_code == 401                       # sans mot de passe
    assert client.get("/", auth=("moi", "mauvais")).status_code == 401
    assert client.get("/", auth=("moi", "secret")).status_code == 200
