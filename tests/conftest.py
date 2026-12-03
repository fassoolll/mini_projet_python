# =====================================================================
#  conftest.py : préparation commune à tous les tests (lu automatiquement par pytest)
# =====================================================================
import os
import sys
from pathlib import Path

import pytest

# 1) Avant d'importer app.py : base de test EN MÉMOIRE (rien n'est écrit sur le disque)
#    et un code d'invitation connu des tests.
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["CODE_INVITATION"] = "code-test"
os.environ.pop("APP_MOT_DE_PASSE", None)

# 2) app.py est dans le dossier Python/ : on l'ajoute aux chemins de recherche de Python
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Python"))
import app as module_app  # noqa: E402  (import après la configuration, volontairement)


@pytest.fixture
def client(monkeypatch):
    """Un faux navigateur (test_client) avec une base propre :
    2 titres (Scream, Friends) et 3 comptes : fazul (admin), lucas, emma."""
    # Les appels à TMDB sont remplacés : les tests ne dépendent pas d'internet
    monkeypatch.setattr(module_app, "details_tmdb", lambda titre: None)
    monkeypatch.setattr(module_app, "chercher_affiche", lambda *args: None)

    m = module_app
    m.app.config["TESTING"] = True
    with m.app.app_context():
        m.db.drop_all()
        m.db.create_all()
        scream = m.Titre(titre="Scream", genre="Horreur", annee=1996, type="film")
        friends = m.Titre(titre="Friends", genre="Comédie", annee=1994, type="serie")
        m.db.session.add_all([scream, friends])
        for pseudo, admin in [("fazul", True), ("lucas", False), ("emma", False)]:
            u = m.Utilisateur(pseudo=pseudo, est_admin=admin)
            u.definir_mot_de_passe("motdepasse")
            m.db.session.add(u)
        m.db.session.flush()
        # fazul a Scream et Friends dans sa liste
        fazul = m.Utilisateur.query.filter_by(pseudo="fazul").first()
        m.db.session.add_all([m.Envie(utilisateur_id=fazul.id, titre_id=scream.id),
                              m.Envie(utilisateur_id=fazul.id, titre_id=friends.id)])
        m.db.session.commit()

    return m.app.test_client()


def connecter(client, pseudo, mot_de_passe="motdepasse"):
    """Se connecte comme le ferait un navigateur (formulaire de connexion)."""
    return client.post("/connexion", data={"pseudo": pseudo, "mot_de_passe": mot_de_passe})
