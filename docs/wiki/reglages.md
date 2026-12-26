# Réglages et assistant IA

[Wiki](README.md) · [API](api.md) · [Cycle de vie des données](architecture.md) · [Sécurité](../../SECURITY.md)

Les préférences sont enregistrées dans `data/preferences.json` ou sous le dossier indiqué par `SUITE_DATA_DIR`. Le choix du thème, le séparateur décimal, l’ouverture des guides et les réglages propres aux outils sont accessibles depuis **Réglages**.

## Langue de travail

Choisissez **Français** ou **English** dans la barre latérale. Le menu compact contient le même sélecteur. Enregistrez les réglages et téléchargez les résultats avant de changer de langue. Le navigateur recharge l’écran courant et conserve la langue pour cette adresse locale. Le paramètre `?lang=en` ou `?lang=fr` placé avant le fragment `#/` permet aussi d’ouvrir un lien dans une langue précise.

Ce choix s’applique aux commandes, aux guides, au manuel et aux explications des prochaines demandes IA. Les noms de vos pistes, les identifiants des fichiers et les langues utilisées pour lire les PDF restent indépendants. Certains diagnostics des moteurs, journaux et rapports exportés restent en français.

## Démarrage

Le port par défaut est 8770. Le choix d’un autre port s’applique au prochain lancement. Le lanceur macOS respecte les préférences d’ouverture du navigateur et de nettoyage. L’option de nouvelle session est désactivée initialement. Une exécution ordinaire de `python run.py` conserve les données. `--fresh` demande explicitement leur nettoyage. [Détail des fichiers concernés](architecture.md)

## Utiliser OpenRouter

1. Ouvrez **Réglages → Assistant IA**, puis sélectionnez **OpenRouter**. Le modèle intégré est `mistralai/mistral-5-nano` et l’adresse du service est `https://openrouter.ai/api/v1`.
2. Saisissez votre clé dans le champ masqué et choisissez **Enregistrer**. Si la variable d’environnement `OPENROUTER_API_KEY` est définie, elle a priorité. Dans ce cas, gérez la clé dans l’environnement de lancement.
3. Cliquez sur **Tester la connexion**. Le contrôle utilise `/key` chez OpenRouter. Il vérifie l’accès sans génération. Il ne garantit ni la disponibilité d’un fournisseur de calcul pour le modèle, ni le solde nécessaire à une demande.
4. Activez les fonctions que vous souhaitez utiliser. Pour tester une génération, écrivez une question puis cliquez sur **Envoyer**. Cette action peut consommer des crédits.

La clé enregistrée dans l’interface se trouve dans `~/Library/Application Support/OrchestraSuite/openrouter.key` sur macOS et dans `~/.config/OrchestraSuite/openrouter.key` ailleurs. C’est un fichier **en clair** créé avec des droits privés sur les systèmes compatibles. Il n’est inclus ni dans le JSON des préférences ni dans l’archive des sources. L’effacer de l’application ne révoque pas la clé auprès du fournisseur.

Le budget de jetons comprend le raisonnement et la réponse du modèle. Pour Mistral 5 Nano, le client utilise le [niveau de raisonnement](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens) `low`. Une réponse interrompue par la limite est écartée. Si cela se produit, augmentez la longueur maximale ou raccourcissez la demande. Pour les courbes, vérifiez le nombre de phrases traitées par le modèle et la méthode indiquée pour chaque résultat.

## Données susceptibles d’être transmises

| Action | Données et traitement |
| --- | --- |
| Visite de l’accueil | L’application peut lire la présence d’une clé ou le dernier état de connexion en mémoire. Aucun appel de génération. |
| Enregistrement ou test de la clé | Vérification auprès du service, sans contenu musical. |
| Profil Humanizer | Demande et caractéristiques extraites du MIDI, dont les noms et statistiques des pistes. |
| Courbes Humanizer | Résumés des phrases et consignes de forme. Le mode `heuristic` reste local. |
| Profil et courbes d’Articulations | Intention musicale et informations nécessaires à la proposition. Une simulation du tri n’appelle pas le modèle pour les courbes. |
| Question d’essai | Texte saisi, avec une limite de 2 000 caractères, et instruction de réponse. |

Pour travailler sans appel musical distant, désactivez les trois fonctions IA et utilisez les réglages manuels ou heuristiques. Le bouton d’envoi d’une question reste une demande explicite. Les traitements audio et l’extraction PDF s’exécutent sur la machine.

## Utiliser Ollama

Sélectionnez **Ollama**, renseignez l’adresse locale, par exemple `http://127.0.0.1:11434`, puis choisissez un modèle disponible dans la liste. Vérifiez la connexion. L’application interroge `/api/tags` et peut lire `/api/version`. Elle ne télécharge aucun modèle. Seules les adresses de boucle locale et l’adresse OpenRouter intégrée sont admises.

## Configuration par API

`GET /api/prefs` retourne `prefs` et `defaults`. `PUT /api/prefs/{section}` fusionne les propriétés avec les valeurs actuelles. Le paramètre `replace=true` repart des valeurs initiales. `DELETE /api/prefs/{section}` réinitialise la section. Pour désactiver les propositions musicales, envoyez ce JSON à `PUT /api/prefs/llm`.

```json
{"features":{"humanizer_suggestions":false,"humanizer_curves":false,"articulations":false}}
```

`GET /api/llm/status` peut indiquer `configured=true` et `checked=false` lorsque la clé n’a pas encore été vérifiée. `POST /api/llm/test` déclenche le contrôle. Si la demande échoue, vérifiez la connexion, la validité de la clé, les crédits et les limites de requêtes. Les essais automatisés simulent les réponses du fournisseur.

## Journal et tests

Le journal est conservé en mémoire. Filtrez par outil, niveau ou mot et relisez l’extrait avant de le transmettre. Les chemins et les noms de pistes peuvent identifier un projet. Le mode détaillé augmente le volume de messages. Désactivez-le après le diagnostic.

L’onglet **Tests** démarre pytest dans un processus distinct, affiche les résultats par composant et indique les scénarios ignorés. Une seule exécution à la fois est autorisée. [Commandes et corpus d’essai](../../CONTRIBUTING.md)

[Préférences](../../suite/core/prefs.py) · [Client OpenRouter](../../suite/core/openrouter.py) · [Sélection et échanges](../../suite/core/llm.py) · [Tests du socle](../../tests/test_core_app.py)
