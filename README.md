# Ce Soir On Regarde

Site Flask pour tirer au sort un film ou une série à regarder, à partir de listes par genre.

Site en ligne : https://ce-soir-on-regarde.onrender.com

## Stack
Python / Flask, PostgreSQL (Neon), déploiement sur Render, tests pytest via GitHub Actions.

## Revue de code automatique par IA
Chaque pull request est relue automatiquement par Claude (Anthropic) via GitHub Actions
(`.github/workflows/claude-review.yml`) : bugs, sécurité, lisibilité.

- Déclenchement : ouverture ou mise à jour d'une PR
- Droits minimum : lecture du code + commentaires sur la PR uniquement
- Jeton stocké dans les secrets GitHub, jamais dans le code