# Revue technique de la version 2.1.0

[Présentation](../README.md) · [Architecture](wiki/architecture.md) · [Fonctions](wiki/index-code.md) · [Protocole des tests](../CONTRIBUTING.md)

## Organisation

Une application FastAPI sert les modules JavaScript et les sept outils depuis un seul processus. Les moteurs de calcul sont séparés des formulaires et des routes. L’interface échange des fichiers et des objets JSON avec le serveur. Les services partagés prennent en charge le stockage, les préférences, les conversions audio, la lecture MIDI, la connexion au fournisseur et le diagnostic.

Les anciennes applications intégrées dans des cadres indépendants, leurs lanceurs et les copies de fichiers communs sont retirés des sources actives. Les modèles et tables utilisés par les calculs restent dans chaque moteur. Les sessions, ensembles personnels, clés et fichiers d’essai externes sont exclus de la distribution.

## Examens et corrections

| Périmètre | Défaut ou risque observé | Modification et contrôle |
| --- | --- | --- |
| [Articulations](wiki/articulations.md) | Un ancien tri pouvait finir après un nouvel import. Une piste de contrôleurs seule faisait échouer une conversion MIDI. | Révision du fichier, un seul tri avec écriture, annulation des aperçus périmés, conservation des contrôleurs sur deux conversions successives. |
| [Humanizer](wiki/humanizer.md) | Une page rechargée perdait l’original et une note isolée pouvait bouger même à variation nulle. | Identifiant de source, relecture de l’original, contrôle du résultat et test des notes et contrôleurs isolés sur douze graines. |
| [Niveaux](wiki/niveaux.md) | Les crêtes aux frontières de blocs, les noms de pistes et l’accès à une archive antérieure exigeaient des contrôles supplémentaires. | Suréchantillonnage avec recouvrement, noms uniques, rapport de gain total, ZIP versionné et relance après incident. |
| [Stage Calibrator](wiki/scene.md) | L’ouverture de l’outil pouvait remplacer un plan existant. Les formations personnelles étaient mêlées aux sources. | Lecture au démarrage, aperçu séparé de la sauvegarde, réouverture de la disposition et catalogue utilisateur distinct. |
| [Réverbération](wiki/reverberation.md) | De longs fichiers consommaient beaucoup de mémoire. Un nom identique pouvait remplacer une source. | Filtres par blocs, détection des collisions, confirmation et conservation des envois corrigés. |
| [TonalMatch](wiki/tonalmatch.md) | Des filtres modifiés pouvaient laisser un résultat ancien accessible. Une conversion prématurée risquait d’écrêter le signal. | Identifiant de calcul, validation des filtres, rendu flottant, contrôle du plafond avant PCM, réanalyse et récupération de session. |
| [OCR](wiki/ocr.md) | Une page numérisée et une page avec texte n’ont pas les mêmes besoins. Des sorties homonymes pouvaient entrer en concurrence. | Sélection par page, bornes de rendu, annulation, écriture exclusive, résultat ZIP et essais de concurrence. |
| [Réglages et IA](wiki/reglages.md) | L’état de connexion et la présence d’une clé pouvaient être confondus. Des données privées risquaient de rejoindre le dépôt. | Vérification explicite, clé hors du projet, contrôle des paramètres, modèles de test simulés et inspection de l’archive. |
| [Interface](../web/js/app.js) | Navigation fragmentée, libellés de laboratoire et actions indisponibles mal expliquées. | Accueil commun, liens directs, aides réécrites, contrôle des transferts et du rendu sur écran étroit. |
| [Commandes](../tests/test_commandes.py) | Un chemin de sortie pouvait remplacer une des sources du lot. | Contrôle des chemins et des liens avant traitement, puis écriture dans un fichier temporaire avant remplacement. |
| [Lanceur](../tests/test_launcher.py) | Changer de port permettait à un second serveur de nettoyer le même dossier. | Réservation du dossier par le système avant l’ouverture ou le nettoyage. |
| [Distribution](../scripts/distribution.py) | Une exclusion globale des dossiers de données pouvait retirer les poids et la géométrie de scène. | Exclusions à la racine, liste de ressources requises, contrôle Git et relecture intégrale du ZIP. |

## Mesures et scénarios

Le test de mémoire de Réverbération compare deux exécutions séparées sur le même Mac. Il traite successivement cinq triplets WAV synthétiques en virgule flottante, aux fréquences de 16 à 96 kHz, en mono et stéréo, avec des décalages de −195 à +577 échantillons. Le plus long dure 50,13 secondes à 48 kHz. Les envois valent 0, −15 et −24 dB.

| Mesure du processus Python sur cette série | Avant | Après |
| --- | ---: | ---: |
| Mémoire résidente maximale | 667 828 224 octets | 148 029 440 octets |
| Durée observée | 1,26 s | 1,26 s |

La réduction mesurée de mémoire est de **77,8 %** pour cette série. Les valeurs numériques arrondies ont été comparées champ par champ, en excluant les messages d’avertissement. Ce résultat ne prédit pas la durée ni la mémoire requise pour un autre arrangement.

Les essais numériques comparent les crêtes à un suréchantillonnage du signal entier, les niveaux intégrés à une mesure de référence, et le bruit corrélé à une convolution directe. Les 64 coefficients de calibration ont été comparés avant et après la révision des textes. Les positions et effectifs du catalogue de scène ont aussi été conservés.

### Transfert des réglages dans le séquenceur

Un essai avec deux plateaux graves à 100 et 300 Hz et un plafond de contrôle volontairement bas de −24 dBTP a révélé deux défauts dans la fiche Logic Pro. Le second filtre était absent et le gain conseillé sur la source valait 0 dB. La fiche révisée contient deux instances, avec un gain total de −22 dB après les filtres pour ce cas particulier. Les [tests du rendu et des rapports](../tests/tonalmatch/test_api.py) comparent les quatre formats et la préécoute au calcul numérique sur la source. Une écoute dans Logic Pro reste nécessaire pour tenir compte des différences entre égaliseurs.

## Contrôles dans le navigateur

- Tri d’un exemple MIDI à deux pistes vers quatre pistes, avec les 81 notes conservées au transfert dans Humanizer. Le filtrage des notes de commande explique les exclusions au moment de l’humanisation.
- Calibration de deux sources, écoute du mix et préparation du ZIP. Comparaison de deux paires de réverbération, avec une correction attendue de −4 dB.
- Calcul et vérification d’une égalisation sur un exemple synthétique. L’écart mesuré est passé de 5,51 à 2,25 dB RMS. Une modification manuelle des filtres a conduit à une nouvelle vérification distincte.
- Extraction de deux documents d’essai, accès aux résultats, navigation vers les réglages et contrôle de la mise en page sur des écrans de 1 280 et 390 pixels de large.
- Recherche sans accents, ouverture du paragraphe correspondant dans TonalMatch et lecture de la version de l’application depuis Swagger sur un port personnalisé.

### Contrôles complémentaires de l’interface

- Import d’un MIDI de 96 notes puis tentative de remplacement par un fichier tronqué. La source est restée disponible dans les deux outils. Dans Articulations, le retrait d’une piste du tri a bloqué l’application pendant le recalcul. Le fichier final contient six pistes et les 96 notes initiales. Dans Humanizer, 84 notes ont été traitées et 12 ont été protégées par le filtre de registre.
- Calibration de deux sources avec l’option **Médiane**, puis rejet d’un WAV incomplet. Les deux gains et le ZIP sont restés disponibles. Dans Réverbération, les six exports ont donné trois paires. Le choix du violoncelle a fixé la cible à −25,4 dB.
- Nouvelle comparaison dans TonalMatch avec deux filtres. Sur ces fichiers synthétiques, l’écart initial de 2,51 dB RMS passe à 1,26 dB RMS dans la simulation et 1,25 dB RMS dans le rendu vérifié.
- Reconnaissance de deux scans de 18 caractères, retrait d’un PDF et relance. La sortie passe du ZIP à un TXT. Une annulation sur la première page laisse le premier résultat accessible. Le rejet d’un PDF invalide permet une nouvelle tentative.
- Contrôle des menus, du focus au clavier et des commandes sur écrans étroits. À 320 pixels, les valeurs des instruments passent sous leur nom et les avertissements de TonalMatch se replient dans leur colonne. L’agrandissement du plan reste limité à la carte.

### Génération réelle avec OpenRouter

Les essais manuels et les appels HTTP ont utilisé `mistralai/mistral-5-nano` avec des MIDI synthétiques. Les appels instrumentés ont confirmé le fournisseur Mistral et la fin normale des réponses. Les tests automatisés du dépôt utilisent des réponses simulées et ne consomment aucun crédit.

| Fonction | Contrôle effectué |
| --- | --- |
| Réglages | Vérification de la connexion puis réponse à une question sur le CC11 en français et en anglais. |
| Humanizer, profil | Lecture des propositions et application du premier profil à une piste de douze notes. |
| Humanizer, courbes | Génération explicite et automatique. Sur le fichier à quatre pistes, la limite de deux phrases a produit deux courbes IA et une courbe locale. |
| Articulations, profil | Application des rôles et des seuils. Vérification du nom accentué de la piste Flûte. |
| Articulations, courbes | Deux phrases sur deux pour la piste seule et dix-huit sur dix-huit pour les trois pupitres mélodiques du fichier avec batterie. |

Les deux exports à quatre pistes contiennent les 144 notes initiales avec le même nombre de notes par hauteur. Dans le navigateur, le transfert du tri vers Humanizer a conservé les douze notes du petit fichier. La vérification porte sur les données musicales et le fonctionnement des commandes. Elle ne juge pas la pertinence artistique de chaque proposition.

Les neuf écrans ont été parcourus en anglais. Le changement de langue a également été vérifié dans les deux sens depuis le manuel, y compris l’annulation de la confirmation.

## Résultats de la version 2.1.0

| Environnement | Tests réussis | Ignorés | Échecs |
| --- | ---: | ---: | ---: |
| macOS, Python 3.9.6, corpus local | 1 233 | 0 | 0 |
| macOS, Python 3.9.6, sources publiques | 1 188 | 45 | 0 |
| macOS, Python 3.14.6, sources publiques | 1 174 | 45 | 0 |
| Linux, Python 3.11.18, sources publiques | 1 171 | 48 | 0 |
| Linux, Python 3.14.11, sources publiques | 1 171 | 48 | 0 |
| Node.js 22, tests JavaScript | 24 | 0 | 0 |

Les deux mesures sous Python 3.9.6 et les tests Node.js incluent la version bilingue. Les résultats sous Python 3.14 sur Mac et sous Linux correspondent aux versions précédant la traduction et les trois contrôles de refus d’import. Les essais de l’archive publique utilisent un dossier de corpus vide. Les écarts sous Linux tiennent aussi à l’absence des services de conversion et de reconnaissance de macOS. Les contrôles JavaScript couvrent le décodage MIDI, les formats d’affichage, la lecture des projets de scène, la recherche du manuel, le catalogue anglais, la conservation des identifiants, l’orientation des fichiers, la déduplication des PDF et les erreurs d’import. La [procédure de contribution](../CONTRIBUTING.md) explique comment reproduire les contrôles.

### Couverture des lignes Python

Mesure avec le corpus local, sur `run.py` et `suite/`. Les 883 lignes non exécutées indiquent que certains chemins, notamment des erreurs, n’ont pas été exercés. L’analyse syntaxique recense 543 fonctions JavaScript. Leur couverture d’exécution globale reste à mesurer.

| Partie | Lignes exécutées | Lignes mesurables | Couverture |
| --- | ---: | ---: | ---: |
| Lancement et services communs | 1 279 | 1 383 | 92,5 % |
| Articulations | 2 169 | 2 362 | 91,8 % |
| Humanizer | 1 814 | 1 949 | 93,1 % |
| Niveaux | 1 502 | 1 609 | 93,3 % |
| Stage Calibrator | 1 037 | 1 115 | 93,0 % |
| Réverbération | 817 | 859 | 95,1 % |
| TonalMatch | 2 285 | 2 452 | 93,2 % |
| OCR de PDF | 459 | 516 | 89,0 % |
| **Ensemble** | **11 362** | **12 245** | **92,8 %** |

## Portée de la validation

Le [contrôle de la documentation](../tests/test_public_contract.py) rapproche le schéma HTTP, les exemples JSON, les liens locaux et les versions publiées. L’[index](wiki/index-code.md) recense les fonctions nommées du lanceur, des moteurs et de l’interface. Il facilite la revue et la recherche d’un point d’entrée. Un symbole présent dans l’index ne constitue pas une preuve d’exécution de toutes ses branches.

Les essais ont été réalisés sur macOS et dans un conteneur Linux isolé. Les résultats d’écoute dépendent des banques de sons et du séquenceur. Les scénarios automatisés ne couvrent pas chaque combinaison de contrôles, chaque navigateur ou chaque système d’exploitation.
