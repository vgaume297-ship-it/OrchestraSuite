# Wiki d’Orchestra Suite

[English guide](en/README.md) · [Installation et premier essai](../../README.md) · [Bilan de la revue](../REVUE.md) · [Historique](../../CHANGELOG.md)

Le wiki est versionné avec le code. Les liens fonctionnent dans un clone et sur la page du dépôt GitHub. Les exemples HTTP supposent le port `8770` et un dossier de données réservé aux essais.

## Parcours de production

| Étape | Guide | Contrôle essentiel |
| --- | --- | --- |
| Préparer la partition | [Articulations](articulations.md) | Vérifier les doublons de noms et les notes ambiguës avant d’appliquer le tri. |
| Donner du mouvement | [Humanizer](humanizer.md) | Protéger les touches de commande et conserver la graine retenue. |
| Préparer les exports audio | [Niveaux](niveaux.md) | Choisir le niveau cible et appliquer une seule fois les gains. |
| Répartir les pupitres | [Stage Calibrator](scene.md) | Vérifier le plan et verrouiller les positions imposées. |
| Ajuster le bus d’effets | [Réverbération](reverberation.md) | Conserver le même départ temporel et le même mix pour les deux exports. |
| Contrôler le timbre | [TonalMatch](tonalmatch.md) | Comparer la prédiction au WAV réellement filtré et écouter à niveau compensé. |
| Traiter les documents | [OCR de PDF](ocr.md) | Distinguer une couche texte existante d’un scan à reconnaître. |

## Services et développement

- [Réglages et assistant IA](reglages.md) décrit les paramètres persistants, la clé OpenRouter, les appels distants et le journal.
- [Architecture et données](architecture.md) explique le serveur, les traitements différés et ce que conserve chaque outil.
- [Référence HTTP](api.md) indique la méthode, le chemin et la fonction des 117 opérations.
- [Index du code](index-code.md) relie les signatures aux lignes du code et les routes à la référence HTTP.
- [Contribution et vérifications](../../CONTRIBUTING.md) explique comment reproduire les tests, actualiser l’index et préparer l’archive de sources.

## Repères de lecture

**LUFS** exprime un niveau sonore pondéré sur la durée retenue. **dBTP** exprime le niveau de crête estimé entre les échantillons. **dB RMS** désigne ici l’écart quadratique moyen entre les bandes spectrales comparées dans TonalMatch.

Un **CC** est un message de contrôleur continu MIDI. Un **keyswitch** est une note de commande que certaines banques utilisent pour changer d’articulation. Le **tutti** de Niveaux est la somme des pistes actives du lot.
