# Ce Soir On Regarde

[![Tests](https://github.com/fassoolll/mini_projet_python/actions/workflows/tests.yml/badge.svg)](https://github.com/fassoolll/mini_projet_python/actions/workflows/tests.yml)
[![Revue de code par Claude](https://github.com/fassoolll/mini_projet_python/actions/workflows/claude-review.yml/badge.svg)](https://github.com/fassoolll/mini_projet_python/actions/workflows/claude-review.yml)

Site Flask pour tirer au sort un film ou une série à regarder, seul ou entre amis.

**Site en ligne :** https://ce-soir-on-regarde.onrender.com

## Fonctionnalités

- **Tirage au sort** d'un film ou d'une série dans sa liste, filtrable par genre
- **Catalogue** enrichi avec l'API TMDB (affiches, genres, détails)
- **Comptes et amis** : demandes d'amis, historique des titres regardés
- **Mode soirée** : tirage parmi les titres que personne du groupe n'a encore vus
- **Import Letterboxd** : reprise de son historique depuis un export Letterboxd
- **Mode visiteur** : lecture libre, modifications réservées aux comptes

## Stack technique

| Domaine | Outils |
|---|---|
| Back-end | Python 3.13, Flask, Flask-SQLAlchemy, Flask-Login |
| Base de données | PostgreSQL (Neon) en production, SQLite en local |
| Front-end | HTML (Jinja), CSS |
| Données externes | API TMDB |
| Déploiement | Render (gunicorn) |
| CI/CD | GitHub Actions : tests pytest, revue de code par IA, réveil planifié du site |

## Revue de code automatique par IA

Chaque pull request est relue automatiquement par **Claude (Anthropic)** via GitHub Actions
([`claude-review.yml`](.github/workflows/claude-review.yml)) : bugs, sécurité, lisibilité.
Claude commente directement les lignes concernées et propose une correction.

- **Déclenchement :** ouverture ou mise à jour d'une pull request
- **Droits minimum :** lecture du code et commentaires sur la PR uniquement, aucune modification
- **Outils autorisés en liste blanche :** lecture du diff et commentaires, rien d'autre
- **Secret :** jeton stocké dans les secrets GitHub, jamais dans le code

### Test avec des bugs volontaires

Une PR de test contenant trois erreurs volontaires a été ouverte : Claude les a toutes détectées,
classées comme bloquantes, avec une correction proposée pour chacune.

**Injection SQL** (requête construite avec une f-string) :

![Revue Claude : injection SQL](docs/claude-review-injection-sql.png)

**Liste vide** (`IndexError` si aucun résultat) :

![Revue Claude : liste vide](docs/claude-review-liste-vide.png)

**Division par zéro** (`ZeroDivisionError` sur une liste vide) :

![Revue Claude : division par zéro](docs/claude-review-division-zero.png)

## Lancer le projet en local

```bash
git clone https://github.com/fassoolll/mini_projet_python.git
cd mini_projet_python
pip install -r requirements.txt
python Python/app.py
```

Puis ouvrir http://127.0.0.1:5000. Sans variable `DATABASE_URL`, le site utilise une base SQLite locale.

Variables d'environnement utiles (fichier `.env`) : `SECRET_KEY`, `DATABASE_URL`, `TMDB_API_KEY`.

## Tests

```bash
pytest -v
```

Les tests se lancent aussi automatiquement à chaque push et à chaque pull request.

## Auteur

**Fazuldine Moustoifa**, étudiant en Bachelor 3 SysOps à l'EPSI Bordeaux
Portfolio : https://fassoolll.github.io
