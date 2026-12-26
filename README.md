# Orchestra Suite

Orchestra Suite prépare les fichiers d’un projet orchestral avant leur retour dans un séquenceur. Elle regroupe deux outils MIDI, quatre outils de mixage et un extracteur de texte PDF dans une interface locale en français.

**Version 2.1.0** · [Guide des outils](docs/wiki/README.md) · [Architecture](docs/wiki/architecture.md) · [API](docs/wiki/api.md) · [Index du code](docs/wiki/index-code.md) · [Historique](CHANGELOG.md)

[English guide](docs/wiki/en/README.md) · [Open the interface in English](http://127.0.0.1:8770/?lang=en) after starting the local server.

![Plan de scène stylisé d’Orchestra Suite](web/stage.svg)

## Choisir un outil

| Besoin | Outil et guide | Entrées | Résultat |
| --- | --- | --- | --- |
| Regrouper les fragments, vérifier les noms et répartir les notes | [Articulations](docs/wiki/articulations.md) | MIDI et catalogue facultatif | MIDI trié, notes à vérifier |
| Régler le placement et les nuances d’un arrangement | [Humanizer](docs/wiki/humanizer.md) | MIDI, réglages ou courbes au choix | MIDI modifié, statistiques et graine |
| Aligner les niveaux de plusieurs pistes | [Niveaux](docs/wiki/niveaux.md) | WAV, AIFF, FLAC, MP3 | Gains, fichiers corrigés, tutti et rapports |
| Préparer un placement stéréo cohérent | [Stage Calibrator](docs/wiki/scene.md) | Liste de pistes ou projet JSON | Disposition, panoramiques et rapports |
| Régler les envois vers un bus de réverbération | [Réverbération](docs/wiki/reverberation.md) | Deux exports par piste | Envois en dB, CSV et JSON |
| Comparer un mix à une référence | [TonalMatch](docs/wiki/tonalmatch.md) | Audio et référence ou cible | Filtres, fiche Logic Pro et WAV vérifié |
| Lire ou transcrire des documents | [OCR de PDF](docs/wiki/ocr.md) | Un ou plusieurs PDF | Texte UTF-8 séparé ou fusionné, ZIP |

Le dépôt ne fournit aucun morceau, aucune banque d’instruments et aucune clé de service. Les sept outils disposent d’un parcours local. Les suggestions musicales par IA sont facultatives.

## Installation

### Sur Mac

Le lanceur nécessite Python 3.9 ou ultérieur et un accès au registre Python lors de la première installation. Pour une nouvelle installation, utilisez de préférence Python 3.11 à 3.14. Depuis le dossier extrait, ouvrez **Orchestra Suite.command**. Le lanceur crée `.venv`, installe les dépendances puis ouvre le navigateur. Si l’archive a perdu les droits d’exécution, lancez `bash "Orchestra Suite.command"` dans ce dossier.

### Depuis un terminal

Exécutez ces commandes à la racine du dépôt, sur macOS ou Linux.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Sur un système dont les bibliothèques audio ne sont pas incluses dans les paquets Python, installez aussi libsndfile. Sous Windows, l’interpréteur d’un environnement virtuel se trouve dans `.venv\Scripts\python.exe`. Les tests de cette version ont été exécutés sur macOS et sous Linux. La procédure Windows reste à vérifier.

L’adresse par défaut est [127.0.0.1:8770](http://127.0.0.1:8770). Gardez le terminal du serveur ouvert pendant le travail. Utilisez `Ctrl+C` dans ce terminal pour l’arrêter. Les modules JavaScript sont servis directement. L’installation de Node.js est réservée au développement.

| Commande | Effet |
| --- | --- |
| `python run.py` | Ouvre les données de travail conservées et lit le port des préférences. |
| `python run.py --port 8800 --no-browser` | Démarre sur un autre port sans ouvrir d’onglet. |
| `SUITE_DATA_DIR="$HOME/Orchestra-essai" python run.py --port 8801` | Isole les fichiers, les projets et les préférences dans un autre dossier. La clé OpenRouter reste celle du compte système. |
| `python run.py --fresh` | **Efface les fichiers de travail** de la session au démarrage du serveur. Le projet de scène, les profils, les cibles enregistrées et les préférences générales restent disponibles. |

Le lanceur réserve le dossier de données pour une seule instance sur le poste, y compris si vous changez de port. Avant une mise à jour, fermez le serveur après avoir téléchargé les résultats en mémoire et sauvegardez le dossier `data/`. Remplacez les sources, réinstallez les dépendances et redémarrez. Une instance déjà ouverte doit être arrêtée pour changer de version.

## Premier essai

Le sélecteur **Langue** de la barre latérale permet de passer du français à l’anglais. Sur petit écran, ouvrez **Menu**. Le navigateur mémorise le choix. Téléchargez les résultats en cours avant de changer de langue, car cette action recharge la page. L’interface, le manuel et les explications demandées au modèle suivent ce choix. Les langues de l’OCR se règlent séparément.

Le **Manuel** de la barre latérale permet de rechercher un terme dans les guides, les réglages et la référence HTTP. Le bouton **Guide** de chaque outil mène directement à son chapitre. Ces pages sont disponibles hors ligne.

Dans chaque outil, **Sections** donne accès aux rubriques visibles et aux réglages fins. Sur écran étroit, ouvrez ce menu en touchant le nom de l’outil dans le bandeau. Le bouton à droite permet de changer d’outil. Le passage d’une page à l’autre conserve les fichiers de la session et interrompt la préécoute.

1. Déposez un fichier MIDI sur l’accueil et ouvrez **Articulations**. Vérifiez que les pistes de même nom correspondent bien à des fragments d’une même partie.
2. Contrôlez l’aperçu, appliquez le tri et ouvrez directement le résultat dans **Humanizer**. Notez la graine si vous souhaitez reproduire la même variante.
3. Importez le MIDI dans votre séquenceur, affectez les instruments puis exportez une piste audio par instrument ou articulation. La préécoute MIDI intégrée utilise une synthèse simple.
4. Dans **Niveaux**, choisissez une référence et calibrez les fichiers. Utilisez les fichiers corrigés ou ajoutez les gains du rapport aux pistes originales. Appliquez la correction une seule fois.
5. Pour le mixage, utilisez le plan de **Stage Calibrator**, les mesures de **Réverbération** et la comparaison de **TonalMatch**. Ces outils peuvent aussi s’utiliser séparément.

Sans fichiers musicaux, sélectionnez **Stage Calibrator → Ouvrir l’exemple** pour essayer le [projet de démonstration](suite/stagecal/exemples/projet_exemple.json) à dix pistes. Exportez votre projet courant avant de charger un autre plan.

## OpenRouter et traitement local

Dans **Réglages → Assistant IA**, choisissez OpenRouter, saisissez la clé dans le champ prévu puis vérifiez la connexion. Le modèle sélectionné par défaut est `mistralai/mistral-5-nano`. La variable d’environnement `OPENROUTER_API_KEY` est prioritaire. La clé enregistrée dans l’application est conservée dans un fichier privé du compte système, hors du dossier de travail.

La vérification de connexion contrôle la clé sans lancer de génération. L’essai par question, les suggestions et les courbes IA peuvent consommer des crédits. Le service reçoit les consignes et les informations musicales nécessaires à l’opération, notamment des noms de pistes et des descriptions de phrases. Désactivez ces fonctions dans les réglages pour un travail strictement local. Ollama peut aussi être sélectionné sur la boucle locale. [Configuration et données transmises](docs/wiki/reglages.md)

Les PDF disposant d’une couche texte sont lisibles sur les plateformes prises en charge. La reconnaissance des scans repose sur Vision sous macOS. La lecture des exports M4A de réverbération utilise un convertisseur disponible sur le système. WAV et AIFF facilitent les comparaisons entre machines.

## Données, confidentialité et limites

- Le serveur écoute sur `127.0.0.1`. Il est conçu pour une personne sur son poste, avec une session partagée entre les onglets. Ne l’exposez pas sur Internet.
- Les fichiers MIDI chargés dans les deux éditeurs sont liés au processus du serveur. Téléchargez les résultats avant son arrêt. Les fichiers de mixage, PDF et rapports peuvent demeurer sous `data/`. Consultez le [cycle de vie des données](docs/wiki/architecture.md).
- Un dossier synchronisé peut être recopié par un autre logiciel. Définissez `SUITE_DATA_DIR` hors de ce dossier si vos sources doivent rester sur le seul ordinateur.
- Une recommandation de mixage doit être validée à l’écoute. Une mesure de crête sur des pistes séparées ne garantit pas la marge de leur somme.
- Les détails techniques du journal peuvent contenir des chemins et des noms de fichiers. Relisez tout extrait avant de le partager. [Sécurité et signalement](SECURITY.md)

## API, automatisation et tests

Le serveur fournit hors ligne [la documentation interactive](http://127.0.0.1:8770/api/docs) et [le schéma OpenAPI](http://127.0.0.1:8770/openapi.json). Le [wiki de référence](docs/wiki/api.md) détaille les routes, les formats et les erreurs. Les pages des outils indiquent les commandes disponibles hors navigateur.

```sh
python -m pytest -ra --tb=short -W error::RuntimeWarning
python -m pytest -m "not slow"
```

La suite publique crée ses propres échantillons de test. Les scénarios qui nécessitent un corpus externe ou un service système absent sont ignorés explicitement. Les appels au fournisseur distant sont simulés. Pour les tests de l’interface et la préparation d’une archive, voir [Contribuer](CONTRIBUTING.md).

## Dépannage

| Symptôme | Vérification |
| --- | --- |
| Le port est déjà utilisé | Fermez l’ancienne instance ou choisissez un autre port et un autre dossier de travail. |
| L’application ne s’ouvre pas | Lancez `python run.py --no-browser` depuis l’environnement activé et consultez le message du terminal. |
| Une piste reste inchangée | Vérifiez les exclusions, les limites de hauteur et les noms d’articulation déjà présents. |
| Le WAV est indisponible dans TonalMatch | Réappliquez les filtres modifiés puis lancez la vérification par réanalyse. |
| Le PDF ne donne aucun texte | Vérifiez la présence d’une couche texte ou utilisez la reconnaissance Vision sur Mac. |
| Une analyse échoue | Consultez **Réglages → Journal** puis **Tests**. Vérifiez le format, la taille et l’espace disque restant. |

## Publication et droits

Le dépôt inclut le [bilan de revue](docs/REVUE.md), le [wiki versionné](docs/wiki/README.md) et les [indications de provenance](THIRD_PARTY_NOTICES.md). Aucune licence générale de redistribution n’est attribuée dans cette version. Le titulaire du projet choisit la licence avant toute diffusion sous licence libre.
