# Historique

[Présentation](README.md) · [Détail de la revue](docs/REVUE.md) · [Mise à jour des sources](CONTRIBUTING.md)

## 2.1.0

### Langue et assistant

- Le sélecteur français / anglais commande l’interface, les guides et les réponses textuelles de l’assistant. Le manuel anglais couvre les sept outils, les réglages et l’API.
- Mistral 5 Nano utilise un budget de raisonnement réduit. L’application écarte les réponses tronquées et les suggestions sans réglage applicable.
- Le contrôle des courbes distingue les résultats du modèle et les calculs locaux. Une phrase seule est acceptée et une courbe exige deux positions distinctes.

### Espace de travail

- Navigation commune par usage, accueil avec dépôt des sources et choix des outils compatibles, aide contextuelle et regroupement des commandes d’export.
- Menu des sections accessible au clavier et depuis le bandeau sur mobile. Vue agrandie de la scène, accès direct au choix des références de réverbération et commandes de reconnaissance près de l’état du lot PDF.
- Blocage du tri pendant le recalcul de l’aperçu. Un import MIDI ou audio refusé explique comment reprendre le travail. Le libellé **Médiane** correspond au calcul de Niveaux.
- Manuel hors ligne avec recherche dans les guides et liens vers les outils. Les pages sont produites depuis le wiki du dépôt.
- Intégration de Stage Calibrator et TonalMatch dans le même serveur et la même interface. Les anciens favoris ouvrent leur écran dans la suite.
- Transfert direct du résultat d’Articulations vers Humanizer et récupération de la source tant que le serveur fonctionne.
- Libellés des mesures et des réglages révisés, tableaux adaptés aux écrans étroits et contrôle des états de chargement.

### Traitements et reprise

- Protection contre les résultats MIDI périmés et les écritures concurrentes. Conservation des pistes ne contenant que des messages de contrôle. Correction de la lecture des événements SysEx et des variations sur une seule note.
- Crêtes interéchantillons et niveaux mesurés par blocs. Le dernier ZIP de calibration reste accessible après redémarrage jusqu’à son remplacement réussi ou au nettoyage du lot.
- Réverbération traitée par blocs. Les corrections S1 persistent et le remplacement des exports est explicite.
- Stage Calibrator retrouve le plan enregistré. L’aperçu d’une disposition laisse la sauvegarde en place.
- TonalMatch conserve les sources et portions, protège les modifications manuelles et contrôle le rendu avant export. La vérification réanalyse le WAV écrit.
- Fiche Logic Pro avec un emplacement par filtre, y compris les plateaux multiples. Le gain après égalisation de la source tient compte de l’atténuation de sécurité. Les quatre formats de rapport donnent la même consigne.
- Extraction de la couche texte des PDF sans Vision, annulation entre pages, ZIP des résultats séparés et conservation des sorties homonymes.

### Exploitation

- Le lanceur conserve les données par défaut. Les dossiers de travail sont distincts des sources à publier.
- Une session ouverte sur le poste réserve son dossier de travail. Les commandes de traitement MIDI et de réverbération contrôlent les chemins de sortie avant écriture.
- Documentation Swagger locale et test automatique des 117 opérations entre le serveur, le wiki et l’index des fonctions.
- Clé OpenRouter dans le compte système ou l’environnement, contrôle de connexion séparé de la génération et options IA par usage.
- Wiki technique, index du code, essais de non-régression, configuration GitHub Actions et fabrication d’une archive vérifiée.

### Migration depuis la version 2

1. Téléchargez les MIDI et résultats temporaires, puis arrêtez le serveur. Conservez une copie de `data/` et de vos catalogues personnels.
2. Remplacez les sources, conservez le dossier de données et mettez à jour les dépendances. Les ensembles de scène personnels se placent dans `data/stagecal/ensembles.json`.
3. Remplacez dans les clients HTTP les anciens préfixes `/stagecal/api/` et `/tonalmatch/api/` par `/api/stagecal/` et `/api/tonalmatch/`.
4. Redémarrez sans nettoyage. Les anciennes sources audio de TonalMatch dépourvues d’index de session peuvent nécessiter un nouvel import. Vérifiez le plan et les réglages avant de relancer les calculs.
