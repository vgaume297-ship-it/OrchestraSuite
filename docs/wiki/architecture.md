# Architecture et cycle de vie des données

[Wiki](README.md) · [Index du code](index-code.md) · [API](api.md)

## Vue d’ensemble

```mermaid
flowchart TD
    L["run.py ou lanceur macOS"] --> S["FastAPI sur 127.0.0.1"]
    B["Navigateur"] -->|"HTTP de même origine"| S
    S --> W["web/ — interface en modules ES"]
    S --> M["MIDI — Articulations, Humanizer"]
    S --> A["Audio — Niveaux, Réverbération, TonalMatch"]
    S --> G["Scène — Stage Calibrator"]
    S --> O["PDF — couche texte ou Vision"]
    S --> C["Services — préférences, journal, tests"]
    M -. "Demandes IA facultatives" .-> I["OpenRouter ou Ollama"]
    A --> D[("Dossier de travail")]
    G --> D
    O --> D
    C --> D
```

Le [lanceur](../../run.py) choisit le port et vérifie l’identité d’une instance existante. Il réutilise un serveur de la même version et du même dossier de données. Le [point d’entrée FastAPI](../../suite/app.py) initialise les préférences et crée les routeurs avant de servir les fichiers statiques de `web/`. Les dossiers de travail ne se trouvent pas dans ce répertoire statique.

L’[interface](../../web/js/app.js) utilise des routes comme `#/humanizer`. Elle charge chaque outil lors de sa première ouverture puis garde sa page en mémoire. Les composants de [ui.js](../../web/js/ui.js) fournissent les contrôles de formulaire, le dépôt, les retours d’erreur et le formatage. Les transitions entre outils transportent des fichiers sélectionnés par l’utilisateur. Le MIDI trié peut ainsi devenir la source de Humanizer sans passage par un dossier de téléchargements.

Le [module d’import](../../web/js/imports.js) retient les outils qui acceptent toutes les extensions du lot. Un seul MIDI ou projet est admis à la fois. Les lots de PDF arrivent directement dans la file de l’extracteur. Le choix du fichier n’entraîne aucun appel au fournisseur IA. Le serveur vérifie séparément le contenu des fichiers.

Le sommaire de chaque outil est reconstruit à l’ouverture du menu **Sections** à partir des titres de cartes et des réglages visibles. La sélection ouvre la rubrique si elle est repliée, puis déplace le focus sans changer la route. Sur les écrans de 1 120 pixels de large ou moins, le même menu est placé dans le bandeau de navigation.

## Où intervenir

| Couche | Fichiers principaux | Responsabilité |
| --- | --- | --- |
| Serveur | [suite/app.py](../../suite/app.py), [run.py](../../run.py) | Démarrage, hôte local, routes, erreurs et service de l’interface. |
| Échanges | [suite/core/files.py](../../suite/core/files.py), [web/js/ui.js](../../web/js/ui.js) | Nettoyage des noms, limites, écritures temporaires, formulaires et erreurs. |
| Son | [suite/core/audio.py](../../suite/core/audio.py) | Crêtes suréchantillonnées, blocs d’énergie et fichiers de préécoute. |
| MIDI | [suite/core/midi.py](../../suite/core/midi.py), [web/js/midi.js](../../web/js/midi.js) | Conversion des événements et visualisation dans le navigateur. Humanizer dispose aussi d’une réécriture spécialisée. |
| Documents | [suite/ocr/engine.py](../../suite/ocr/engine.py), [suite/ocr/output.py](../../suite/ocr/output.py) | Sélection des pages, extraction ou reconnaissance, noms de sortie sans écrasement. |
| Paramètres | [suite/core/prefs.py](../../suite/core/prefs.py), [suite/core/llm.py](../../suite/core/llm.py) | Valeurs initiales, validation et sélection du fournisseur. |
| Documentation | [suite/core/manual.py](../../suite/core/manual.py), [web/js/tools/manuel.js](../../web/js/tools/manuel.js), [web/js/swagger.js](../../web/js/swagger.js) | Rendu des chapitres du wiki, recherche locale et consultation du schéma HTTP. |
| Diagnostic | [suite/core/logbuffer.py](../../suite/core/logbuffer.py), [suite/core/testrunner.py](../../suite/core/testrunner.py) | Journal en mémoire, lancement de pytest et lecture du bilan JUnit. |

Chaque routeur réside dans `suite/<outil>/api.py`. Les règles du métier et les calculs sont répartis dans les modules voisins. Les composants spécifiques se trouvent sous `web/js/tools/`. [app.css](../../web/css/app.css) définit les contrôles partagés et [workspace.css](../../web/css/workspace.css) règle la navigation et la disposition adaptative.

## Sessions et concurrence

Le lanceur réserve le dossier de travail avec un verrou du système sur `.orchestra.lock` avant l’initialisation des outils. Deux instances de cette version sur une même machine ne peuvent pas ouvrir le même dossier, même sur des ports différents. La fermeture du serveur libère le verrou. Le fichier vide peut rester en place. Ce mécanisme local ne coordonne pas deux ordinateurs qui synchronisent leurs fichiers.

Une instance est prévue pour un seul poste de travail. Plusieurs onglets partagent les mêmes fichiers et le même résultat courant. Utilisez des processus avec des ports **et des dossiers distincts** pour travailler sur deux projets indépendants.

| Outil | Ce qui persiste après arrêt du serveur | Ce qu’il faut enregistrer |
| --- | --- | --- |
| Articulations | Seuils et profils de rôle dans les préférences. | Le fichier MIDI de travail, son original et les rapports de tri restent en mémoire. Téléchargez le résultat. |
| Humanizer | Valeurs par défaut dans les préférences et certains choix d’interface dans le navigateur. | Téléchargez le MIDI, conservez la graine et exportez les réglages. Le rechargement de page peut relire l’original tant que le serveur fonctionne. |
| Niveaux | Sources, ordre du lot, pistes muettes, mesures en cache et dernier ZIP terminé. | Recalibrez pour retrouver les écoutes et mesures de sortie de la session. Le ZIP précédent reste identifiable séparément jusqu’au prochain export réussi. |
| Stage Calibrator | Projet, disposition enregistrée, profils, ensembles personnels et dernier rapport. | Exportez un projet JSON avant de commencer un autre plan. |
| Réverbération | Exports importés, niveaux S1 corrigés, références et configuration. | Exportez le CSV ou le JSON pour conserver l’état d’un mix précis. |
| TonalMatch | Sources, sélection des portions, mode d’analyse et bibliothèque de cibles. | Exportez l’égalisation et le WAV vérifié. Au prochain accès, les sources sont réanalysées et les filtres doivent être recalculés. |
| PDF | Les documents temporaires sont retirés à la fin de la tâche. Les résultats restent sur disque jusqu’au nettoyage. | Téléchargez les sorties avant de vider la file. Les identifiants de tâche sont temporaires. |

Les tâches de tri et d’OCR possèdent un identifiant à interroger. Une annulation est coopérative et peut attendre la fin d’une opération en cours. Les calculs de niveau s’appuient sur un ensemble de paramètres figé et des versions distinctes du mix. Les fichiers d’export sont publiés après écriture complète. TonalMatch sérialise les modifications par session et contrôle l’identifiant de calcul avant la réévaluation, la vérification et les téléchargements.

## Séparer les données et le dépôt

`SUITE_DATA_DIR` désigne le répertoire de travail. Par défaut, il s’agit de `data/` à la racine du dépôt. Le motif `/data/` dans `.gitignore` exclut uniquement ce répertoire. Les fichiers [weights.json](../../suite/calibration/data/weights.json) et [stage_layouts.json](../../suite/stagecal/data/stage_layouts.json) font partie du programme.

La clé du fournisseur est gérée séparément par [openrouter.py](../../suite/core/openrouter.py). Les préférences du navigateur sont associées à l’origine du serveur. Changer de port peut donc modifier l’état visuel initial des écrans.

**Avant un nettoyage**, exportez les résultats nécessaires. `--fresh` vide les dossiers de session d’Articulations, Niveaux, Réverbération et PDF ainsi que les imports, rendus, préécoutes et index de session de TonalMatch. Les cibles, le projet de scène et les préférences restent disponibles. Les commandes de nettoyage propres aux outils sont documentées dans leurs guides.
