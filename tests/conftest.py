# =====================================================================
#  conftest.py : préparation commune à tous les tests (lu automatiquement par pytest)
# =====================================================================
import os
import sys
from pathlib import Path

import pytest

# 1) Avant d'importer app.py : base de test EN MÉMOIRE (rien n'est écrit sur le disque)
#    et pas de mot de passe (sauf dans le test qui le vérifie).
os.environ["DATABASE_URL"] = "sqlite://"
os.environ.pop("APP_MOT_DE_PASSE", None)

# 2) app.py est dans le dossier Python/ : on l'ajoute aux chemins de recherche de Python
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Python"))
import app as module_app  # noqa: E402  (import après la configuration, volontairement)


@pytest.fixture
def client(monkeypatch):
    """Une « fixture » = un objet préparé pour chaque test.
    Ici : un faux navigateur (test_client) avec une base propre contenant 2 titres."""
    # On remplace les appels à TMDB par des fausses fonctions : les tests ne dépendent
    # pas d'internet ni de la clé API (en CI, il n'y a pas de clé).
    monkeypatch.setattr(module_app, "details_tmdb", lambda titre: None)
    monkeypatch.setattr(module_app, "chercher_affiche", lambda *args: None)

    module_app.app.config["TESTING"] = True
    with module_app.app.app_context():
        module_app.db.drop_all()     # on repart de zéro à chaque test
        module_app.db.create_all()
        module_app.db.session.add_all([
            module_app.Titre(titre="Scream", genre="Horreur", annee=1996, type="film"),
            module_app.Titre(titre="Friends", genre="Comédie", annee=1994, type="serie"),
        ])
        module_app.db.session.commit()

    return module_app.app.test_client()
