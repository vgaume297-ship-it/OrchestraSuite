# Provenance et dépendances

[Présentation](README.md) · [Préparer une diffusion](CONTRIBUTING.md)

## Projet

Cette distribution rassemble le code d’Orchestra Suite, les moteurs intégrés, l’interface, les tests et les données de référence utilisées par les calculs. Le choix de la licence générale revient au titulaire du projet. Les licences des bibliothèques et services cités ici restent propres à chacun.

## Humanisation MIDI

Les versions antérieures mentionnaient [midi-humanizer de Vincent Rubinetti](https://github.com/vincerubinetti/midi-humanizer) pour la dérive temporelle et l’espacement des notes. Leurs commentaires portaient l’indication « MIT 2023 ». La licence du code d’origine reste à confirmer avant toute reprise de ces anciennes sources.

Dans cette version, [drift.py](suite/humanizer/drift.py) calcule une interpolation vectorisée entre points de dérive et [gap_enforcement.py](suite/humanizer/gap_enforcement.py) suit les événements successifs par hauteur. Ces deux mises en œuvre ont été réécrites pour la suite.

Les sources antérieures citaient également [MusicManipulations.jl](https://github.com/JuliaMusic/MusicManipulations.jl) au sujet du placement et du swing. Le module [noise_models.py](suite/humanizer/noise_models.py) emploie les fonctions numériques de NumPy et SciPy pour les coefficients d’intégration fractionnaire, la convolution et le filtrage. La partie rythmique conserve comme référence bibliographique [Datseris et coll., *Microtiming Deviations and Swing Feel in Jazz*, Scientific Reports, 2019](https://www.nature.com/articles/s41598-019-55981-3). Les réglages de l’application relèvent du projet.

## Données de référence

Les [poids de calibration](suite/calibration/data/weights.json) distinguent valeurs documentées et estimations. Les [dispositions](suite/stagecal/data/stage_layouts.json) décrivent des positions de travail. Ces ressources sont nécessaires au fonctionnement du projet. Les exemples de [projets](suite/stagecal/exemples/projet_exemple.json), de [profils](suite/stagecal/exemples/profils.json) et de [catalogue](suite/articulations/catalogue_articulations_exemple.json) servent de modèles de données.

## Logiciels utilisés

| Usage | Dépendances principales |
| --- | --- |
| Serveur et validation | FastAPI, Starlette, Pydantic, Uvicorn, python-multipart, markdown-it-py |
| Documentation HTTP | [Swagger UI](https://github.com/swagger-api/swagger-ui) par [swagger-ui-bundle-v2](https://pypi.org/project/swagger-ui-bundle-v2/) |
| MIDI | pretty_midi, Mido |
| Audio et calcul | NumPy, SciPy, SoundFile, libsndfile, pyloudnorm |
| Documents | pypdfium2 et PDFium, Pillow, ocrmac sur macOS |
| Tests et développement | pytest, HTTPX ou httpx2, Node.js, ESLint, Espree, globals |

Les [dépendances Python](requirements.txt) et les [outils JavaScript](package-lock.json) sont installés séparément. L’archive de sources exclut les environnements, les paquets téléchargés et les bibliothèques binaires. Avant de distribuer une application embarquant ces composants, vérifiez les notices des versions effectivement intégrées.

Vision et afconvert sont utilisés sur macOS lorsqu’ils sont disponibles. OpenRouter, les modèles accessibles par son service, Ollama et les banques de sons sont fournis séparément. Les médias de travail et le corpus audio externe sont exclus de la distribution.
