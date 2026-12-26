# Sécurité et confidentialité

[Configuration](docs/wiki/reglages.md) · [Gestion des données](docs/wiki/architecture.md) · [Contribution](CONTRIBUTING.md)

## Périmètre

Orchestra Suite est un outil mono-utilisateur pour un ordinateur de confiance. Le serveur se lie à `127.0.0.1`. Les onglets de même origine partagent la session. Le serveur contrôle l’hôte et l’origine des requêtes du navigateur. Les programmes locaux ayant accès au port peuvent interagir avec les routes sans mot de passe.

- Conservez le service sur la boucle locale. Évitez les tunnels publics, les redirections de port et les machines partagées sans isolation.
- Utilisez des fichiers provenant de sources de confiance. Les bibliothèques de décodage et les outils du système traitent ces fichiers sur votre ordinateur.
- Installez les dépendances dans un environnement virtuel. Ne lancez les tests intégrés que depuis une copie du code que vous avez vérifiée.
- Le manuel, le schéma `/openapi.json` et l’interface Swagger sont servis localement. Les requêtes exécutées depuis `/api/docs` agissent sur la session courante. Utilisez un dossier de données de test pour expérimenter.

## Fichiers et secrets

Les sources déposées, les sorties et les préférences sont privées. Définissez `SUITE_DATA_DIR` hors de tout répertoire synchronisé si la synchronisation est indésirable. Pensez aussi aux fichiers téléchargés par le navigateur, aux sauvegardes et au contenu des journaux.

La clé OpenRouter peut être fournie par `OPENROUTER_API_KEY` ou enregistrée dans le fichier privé du compte décrit dans les [réglages](docs/wiki/reglages.md). Ce fichier est en clair. N’insérez jamais de secret dans les préférences, les exemples, les commandes consignées, les captures d’écran ou les rapports de test.

Avant d’activer une fonction IA distante, relisez le texte envoyé et vérifiez que les noms et caractéristiques des pistes peuvent être transmis. La vérification d’une clé et l’envoi d’une consigne sont deux actions distinctes.

## Si un secret a été exposé

Révoquez la clé auprès du fournisseur et remplacez-la. Examinez les accès et les consommations. Repérez les copies présentes dans les archives, les journaux et l’historique Git avant toute nouvelle diffusion. Ajouter un fichier à `.gitignore` laisse intact le contenu précédemment enregistré dans Git.

## Signalement confidentiel

Utilisez le signalement privé de vulnérabilité du dépôt s’il est activé. À défaut, contactez directement le responsable par un canal privé vérifié. Évitez de publier des informations sensibles dans un ticket.

Décrivez la version, le système, le composant touché, le comportement observé et le risque associé. Utilisez des données fictives et retirez les clés, les chemins personnels, les messages d’IA et les fichiers de travail.
