# Contribuer à Orchestra Suite

[Installation](README.md) · [Architecture](docs/wiki/architecture.md) · [API](docs/wiki/api.md) · [Sécurité](SECURITY.md)

## Préparer un environnement isolé

Travaillez à la racine du dépôt. Python exécute les outils et le serveur. Node.js sert à contrôler l’interface et à maintenir l’index du code.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
npm ci --ignore-scripts
SUITE_DATA_DIR="$HOME/Orchestra-dev" python run.py --port 8801 --no-browser
```

Utilisez Node.js 22 à jour pour les commandes npm. Deux serveurs indépendants ont besoin de ports et de répertoires de données différents. Ne lancez pas `--fresh` sur une session de production.

## Faire évoluer une fonction

- Placez les calculs dans `suite/<outil>/` et les échanges HTTP dans `api.py`. Réutilisez les fonctions de `suite/core/` pour les traitements communs.
- Gardez les entrées, unités et bornes dans les spécifications du moteur si elles existent. L’interface de `web/js/tools/` peut les interroger directement.
- Pour chaque correction, ajoutez un cas qui reproduit le défaut. Préférez un signal déterministe, une structure MIDI minimale ou un PDF de test créé sur place. Définissez une graine pour les scénarios aléatoires.
- Essayez le parcours utilisateur avec des fichiers valides et invalides. Vérifiez le clavier, un écran étroit, le thème sombre et les actions de remplacement ou d’annulation. Contrôlez le fichier produit en le rouvrant.
- Actualisez la page concernée du [wiki](docs/wiki/README.md), la [référence HTTP](docs/wiki/api.md) et l’[historique](CHANGELOG.md). Les documents restent lisibles directement sur GitHub.

## Vérifications

```sh
python -m pytest -ra --tb=short -W error::RuntimeWarning
python -m pytest -m "not slow"
npm run lint
npm test
python scripts/inventaire.py
python scripts/inventaire.py --check
python scripts/distribution.py --check
```

La première commande lance tous les scénarios disponibles. La seconde fournit une passe plus courte. Le lanceur accessible dans les réglages exécute les tests Python dans un processus distinct. Les tests web utilisent le lanceur de tests intégré à Node.js. L’index est généré par l’analyseur syntaxique de Python et par Espree. Exécutez sa génération après avoir déplacé des fonctions ou modifié leur numéro de ligne.

Pour obtenir un bilan de couverture Python dans un environnement de développement, installez aussi `coverage` puis utilisez les commandes suivantes.

```sh
python -m coverage run --source=suite,run -m pytest -W error::RuntimeWarning
python -m coverage report -m
```

La [configuration GitHub Actions](.github/workflows/tests.yml) prévoit Python 3.11 et 3.14 sous Linux, Python 3.14 sous macOS et une tâche Node.js 22. Elle limite les autorisations du dépôt à la lecture. Elle utilise [checkout](https://github.com/actions/checkout/releases/tag/v7.0.1), [setup-python](https://github.com/actions/setup-python/releases/tag/v7.1.0) et [setup-node](https://github.com/actions/setup-node/releases/tag/v7.2.0).

### Corpus facultatif

Les tests synthétiques ne nécessitent aucune clé ni aucun enregistrement externe. Les scénarios complémentaires recherchent les sources dans `SUITE_TEST_FILES` ou, par défaut, dans le dossier voisin `../fichiers test`. Le fichier facultatif `corpus.local.json` de ce dossier associe un nom relatif de test à un fichier du même corpus. Gardez ces éléments hors du dépôt. [Résolution des fichiers](tests/conftest.py)

Pour reproduire les conditions d’un clone sans corpus, pointez `SUITE_TEST_FILES` sur un dossier vide. Un scénario ignoré est signalé dans le bilan. Vérifiez les motifs d’exclusion avant de comparer deux bilans.

## Préparer une diffusion

1. Vérifiez les droits sur les sources, les tableaux de référence et les dépendances. Consultez les [indications de provenance](THIRD_PARTY_NOTICES.md) et décidez de la licence du projet.
2. Harmonisez la version de [suite](suite/__init__.py), les [métadonnées](pyproject.toml), le [README](README.md) et l’[historique](CHANGELOG.md).
3. Vérifiez `git status --short --untracked-files=all`, les différences préparées et l’historique à publier. Si vous partez d’une archive sans dépôt, initialisez Git dans le dossier extrait avec `git init -b main`.
4. Exécutez les contrôles ci-dessus puis `python scripts/distribution.py`. Le script lit les sources de travail suivies ou visibles par Git, y compris les nouveaux fichiers autorisés. Il vérifie leurs chemins et leur contenu puis compare chaque entrée du ZIP à sa source. Il affiche le nom du fichier et son empreinte SHA-256.
5. Extrayez l’archive dans un dossier vide. Refaites l’installation et les tests publics. Vérifiez l’ouverture de l’interface et du wiki avant diffusion.

Le contrôle automatique peut signaler certains secrets et chemins personnels. Relisez aussi les exemples, les journaux et tout l’historique prévu pour la publication. Le script n’effectue aucune publication.

## Signaler un problème

Indiquez le système, la version de Python et de l’application, les réglages utiles, le résultat attendu et le résultat observé. Joignez uniquement un exemple minimal que vous pouvez partager. Suivez la [procédure de sécurité](SECURITY.md) si le défaut expose des données.
