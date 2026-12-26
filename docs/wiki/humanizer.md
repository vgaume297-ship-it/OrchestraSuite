# Humanizer

[Wiki](README.md) · [Articulations](articulations.md) · [API](api.md) · [Réglages IA](reglages.md)

Humanizer applique des variations de placement et de dynamique à un MIDI. Chaque calcul repart du fichier chargé. Deux essais successifs ne cumulent donc pas les écarts.

## Préserver l’intention musicale

1. Déposez un MIDI `.mid` ou `.midi` de 50 Mio au plus, ou envoyez le résultat depuis Articulations.
2. Dans **Familles et pistes**, vérifiez le registre à traiter. Les limites `exclude_below` et `exclude_above` protègent en particulier les notes utilisées pour changer de son. Pour laisser une piste entière intacte, désactivez-la.
3. Réglez d’abord la vélocité et le décalage temporel. Activez le regroupement si plusieurs pistes correspondent aux articulations d’un même instrument. Écoutez notamment les transitions entre notes tenues et notes courtes.
4. Choisissez une graine entière pour pouvoir retrouver un essai. Après calcul, examinez les statistiques, les exclusions et les ajustements automatiques. Téléchargez le MIDI et les réglages, puis vérifiez les contrôleurs dans le séquenceur.

La préécoute sert à contrôler le rythme et la hauteur. Pour juger des changements de timbre, écoutez le fichier avec sa banque d’origine.

## Réglages et priorité

`GET /api/humanizer/spec` énumère les types, bornes et unités. Le moteur part de ses valeurs initiales puis superpose `config.default`, `config.tracks.drums` pour la batterie et enfin les valeurs de `config.tracks["0"]` pour la première piste. Retirez une propriété d’un bloc de piste pour qu’elle suive à nouveau le réglage commun.

Après un dépôt dans `POST /api/humanizer/upload`, recopiez le champ `source_id` dans le corps envoyé à `POST /api/humanizer/humanize`.

```json
{
  "source_id": "identifiant fourni par le serveur",
  "seed": 42,
  "config": {
    "default": {"velocity_std": 5, "timing_std_ms": 8, "group_same_instrument": true},
    "tracks": {"0": {"exclude_below": 24}, "drums": {"enabled": false}}
  }
}
```

La réponse contient `graine`, `config_appliquee`, `corrections`, `stats` et le MIDI encodé dans `midi_b64`. Conservez ce dernier pour rattacher le fichier à la requête précise. `/result` désigne le dernier résultat de la session. En cas de conflit 409, vérifiez l’original chargé dans l’autre onglet.

## Traitement technique

| Paramètre | Fonction |
| --- | --- |
| `velocity_mode`, `velocity_std`, `velocity_walk` | Modifient les vélocités existantes ou repartent d’une valeur de base. La marche aléatoire lie les variations successives. |
| `timing_std_ms`, `timing_noise_model` | Règlent l’amplitude et la corrélation des décalages. Les modèles disponibles sont `random_walk` et `arfima`. |
| `swing`, `swing_unit`, `swing_ratio` | Déplacent la subdivision faible selon le tempo. |
| `drift_amount`, `drift_step_ms`, `drift_seed` | Construisent un décalage lent par interpolation entre valeurs pseudo-aléatoires. |
| `preserve_legato` et `gap_ms` | Règlent les liaisons et la séparation des attaques successives. |
| `humanize_cc` et `generate_cc` | Modifient ou créent les contrôleurs choisis. Le nettoyage préserve les CC 64, 120, 121 et 123. |

Le [moteur](../../suite/humanizer/humanize_midi.py) traite les groupes et applique les courbes de phrase. [midi_io.py](../../suite/humanizer/midi_io.py) tente une réécriture ciblée des événements, prévoit une autre méthode si la structure l’exige, puis valide la sortie. Les champs `writer` et `writer_detail` décrivent la méthode retenue.

### Courbes de phrase

`POST /api/humanizer/curves` accepte `method` égal à `heuristic` ou `llm`, `phrase_seconds` entre 1 et 90 et `max_phrases` entre 1 et 20. Gardez `phrase_seconds` identique à `ensemble_phrase_seconds` au moment du rendu. La méthode heuristique s’exécute localement.

Pour ajuster à la main, fournissez `curve_data` sous la forme `[[{"x":0,"y":64},{"x":1,"y":85}],[]]`. Chaque liste correspond à une phrase. L’abscisse va de 0 à 1 et la vélocité cible de 1 à 127. Une liste vide laisse cette phrase sans correction de courbe. L’influence dépend de `curve_target_strength`. Pour reproduire un essai avec des suggestions IA, enregistrez également les courbes obtenues.

```sh
python -m suite.humanizer.humanize_midi entree.mid --list-tracks
python -m suite.humanizer.humanize_midi entree.mid resultat.mid --seed 42 --velocity-std 5
```

En traitement par lot, `python -m suite.humanizer.humanize_midi "sources/*.mid" resultats --batch` crée un fichier `_humanise.mid` par entrée. Le programme contrôle toutes les destinations avant de commencer. Utilisez des noms distincts pour les sources et réservez un dossier séparé aux sorties. Un résultat existant à l’emplacement demandé peut être remplacé.

[Tests du moteur](../../tests/test_humanizer_engine.py) · [Courbes](../../tests/test_humanizer_curve_target.py) · [Interface HTTP](../../tests/test_humanizer_api.py)
