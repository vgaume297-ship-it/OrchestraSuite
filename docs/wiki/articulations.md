# Articulations

[Wiki](README.md) · [API](api.md) · [Étape suivante, Humanizer](humanizer.md)

Le tri crée des pistes par articulation à partir des notes d’un arrangement. La validation sert à contrôler un arrangement dont les pistes sont déjà nommées pour une banque de sons.

## Préparer le MIDI

1. Déposez un fichier `.mid`, `.midi` ou `.smf` de 50 Mio au plus. Conservez une copie de l’export original. Les indices du tableau désignent les pistes reconnues par le moteur.
2. Relisez les noms avant de fusionner les fragments. Deux parties indépendantes portant exactement le même nom doivent être renommées dans le séquenceur avant cette opération.
3. Chargez si besoin le catalogue de la banque au format TXT, TEXT, RTF, CSV ou JSON, dans la limite de 5 Mio. Utilisez le [catalogue d’exemple](../../suite/articulations/catalogue_articulations_exemple.json) pour vérifier la structure.
4. Dans **Mode de traitement**, passez d’une option à l’autre avec les flèches du clavier. Si les noms contiennent déjà des articulations, choisissez **Vérifier les noms seulement**. Le rapport permet de repérer une orthographe différente de celle du catalogue. La validation laisse le MIDI intact.
5. Pour des pistes à répartir, examinez les rôles et les seuils, simulez puis ouvrez le détail des notes à vérifier. Appliquez le tri et comparez le nombre de notes avant et après. Téléchargez le résultat ou ouvrez-le dans Humanizer.

Une modification de la sélection invalide immédiatement l’aperçu. Attendez la fin du calcul avant d’appliquer le tri. Le retour à l’original rétablit le dernier fichier importé avec succès. Un MIDI illisible laisse le fichier de travail en place.

## Décisions du moteur

Le [classement](../../suite/articulations/dispatch_by_articulation.py) examine la durée, la proximité des attaques, les liaisons et le contexte musical. La détection automatique des rôles s’appuie notamment sur le registre, la polyphonie et la densité par fenêtres de deux secondes. On peut affecter manuellement une mélodie, une basse, un accompagnement, une nappe ou des effets. Le profil de chaque rôle limite les articulations disponibles.

- Les percussions sont exclues du tri. Les pistes déjà articulées sont conservées sauf demande explicite via `force_articulated`.
- Un réglage explicite d’instrument permet d’inclure une partie habituellement préservée, par exemple un piano. La valeur `"pas_de_dispatch"` conserve une partie.
- Les seuils de l’instrument priment sur les réglages globaux, qui priment sur les valeurs initiales. Le [fichier d’exemple](../../suite/articulations/exemple_dispatch_articulation.json) illustre la configuration.
- Les notes de moins de 5 ms restent sous le nom de la source. Une piste de destination déjà présente peut recevoir les nouvelles notes. Les [fonctions MIDI](../../suite/core/midi.py) conservent notamment les événements de tempo, les contrôleurs et les variations de hauteur.

## Piloter un tri

`POST /api/articulations/upload` avec le champ `file` renvoie une `revision`. Passez-la dans la requête `POST /api/articulations/dispatch?revision=…`. Exemple de simulation sur les deux premières pistes d’un arrangement.

```json
{
  "dry_run": true,
  "pistes": [0, 1],
  "force_articulated": false,
  "use_curves": false,
  "config": {"instruments": {"Violin I": {"staccato_threshold_ms": 300}}}
}
```

Interrogez `GET /api/articulations/dispatch/status/{job_id}`. Les états intermédiaires sont `queued`, `running` et `cancelling`. À l’état `done`, lisez `result.resume`, `result.plan` et `result.review_total`. Les autres issues sont `cancelled` et `error`. La simulation conserve le MIDI et désactive les courbes IA. Pour modifier le fichier, soumettez le même choix avec `dry_run` à `false` puis utilisez la révision du résultat.

Une simulation plus récente peut remplacer un aperçu en cours. Un second tri avec écriture ou une révision périmée entraîne un conflit HTTP 409. Relisez `/etat` et contrôlez la source avant de poursuivre. Le détail du rapport accepte `review_only=true`, `instrument`, `offset` et `limit`.

## Depuis un terminal

```sh
python -m suite.articulations.merge_tracks_by_name entree.mid groupes.mid
python -m suite.articulations.dispatch_by_articulation groupes.mid resultat.mid --report bilan.json
python -m suite.articulations.validate_articulations resultat.mid --catalog catalogue.txt --json
```

Choisissez des sorties distinctes des originaux. La validation renvoie 0 si tous les noms correspondent, 1 pour un écart et 2 en cas d’erreur de lecture.

Réservez des chemins différents au MIDI de sortie, au rapport et aux fichiers d’entrée. Utilisez `--dry-run` pour une simulation. Si vous indiquez aussi `--report`, la simulation enregistre son rapport JSON.

[Contrôles du classement](../../tests/test_articulations_classifier.py) · [Tests des transferts MIDI](../../tests/test_articulations_midi.py) · [Tests HTTP](../../tests/test_articulations_api.py)
