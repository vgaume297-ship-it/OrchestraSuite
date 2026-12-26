# Stage Calibrator

[Wiki](README.md) · [API](api.md) · [Projet d’exemple](../../suite/stagecal/exemples/projet_exemple.json)

Stage Calibrator compare les panoramiques saisis à une disposition de référence. Le plan aide à préparer les réglages du séquenceur. Il ne mesure pas la position acoustique réelle des pupitres d’une banque enregistrée en stéréo.

## Préparer et contrôler le plan

1. Choisissez une formation, une variante et la tolérance. Pour une première visite, choisissez **Ouvrir l’exemple** après avoir exporté votre plan actuel.
2. Saisissez les pistes ou importez le JSON d’un projet. Associez chaque partie à l’instrument de la disposition. Les identifiants doivent être stables et uniques.
3. Reprenez les panoramiques du séquenceur. `L64` désigne la gauche extrême, `C` le centre et `R64` la droite extrême. Les valeurs numériques de −64 à 64 sont aussi acceptées. La largeur, de 0 à 100, reste indicative.
4. Verrouillez les positions à conserver avant de changer l’effectif. Lisez les déplacements proposés et les conflits de verrous avant d’accepter une redistribution.
5. Utilisez **Exporter en JSON** pour garder une copie du projet que vous pourrez rouvrir. Les bilans TXT, CSV et JSON correspondent au plan affiché. L’export utilise `POST /api/stagecal/analyse?fmt=csv` ou les variantes `txt` et `json` sans écriture sur le projet.

Dans **Carte de la scène**, choisissez **Agrandir** pour lire les étiquettes. Faites défiler la carte horizontalement pour examiner les côtés. **Vue entière** rétablit la vue d’ensemble. Le changement d’échelle ne modifie aucun panoramique.

## Exemple d’analyse en lecture seule

Envoyez ce document à `POST /api/stagecal/analyse`. Avec `apercu` à `true`, le calcul laisse intacts le projet et le dernier rapport enregistrés.

```json
{
  "apercu": true,
  "disposition": {"type": "symphonic_orchestra", "variante": "standard_us", "tolerance": 10},
  "projet": {
    "schema_version": "1.0",
    "nom": "Cordes",
    "pistes": [
      {"id":"p1","nom":"Violons I","instrument":"violin_1","famille":"strings","pan":"L38","largeur":60,"verrou":true},
      {"id":"p2","nom":"Altos","instrument":"viola","famille":"strings","pan":18}
    ]
  }
}
```

L’accueil et le bouton **Importer un projet** acceptent un projet JSON de 2 Mio au plus. Ouvrez l’objet `projet` seul avec la disposition sélectionnée, ou fournissez `projet` et `disposition` dans le même document pour retrouver les deux. Pour conserver une analyse et sa disposition, soumettez le projet avec `apercu` à `false`. `PUT /api/stagecal/projet` enregistre uniquement le projet et invalide le rapport précédent. `GET /api/stagecal/projet` relit le projet et le choix de disposition disponible.

## Interpréter le bilan

Le [modèle](../../suite/stagecal/model.py) contrôle unités et types. Les [dispositions](../../suite/stagecal/data/stage_layouts.json) décrivent des positions en mètres dans le repère du chef. L’axe horizontal fournit une cible de panoramique. La [redistribution](../../suite/stagecal/redistribution.py) raisonne par section, tient compte de l’espace occupé et préserve les positions verrouillées. Elle renvoie une proposition.

Un [profil](../../suite/stagecal/profile.py) peut aussi définir des cibles par nom exact, par instrument ou par famille, dans cet ordre de priorité. La tolérance par défaut vaut 10 unités. Les contrôles de groupe comparent les pistes entre elles.

| Résultat | Interprétation |
| --- | --- |
| `OK` | Le panoramique se trouve dans la tolérance. |
| `ECART_PROFIL` | Le réglage s’écarte de la cible. Écoutez avant de le déplacer. |
| `NON_VERIFIABLE` | Une valeur nécessaire au contrôle manque. |
| `HORS_PROFIL` | Aucune cible ne correspond à la piste. |
| `ERREUR_DONNEES` | Corrigez la valeur ou son unité. |
| `INCOHERENCE_GROUPE` | L’écart entre les pistes du groupe excède le seuil choisi. |

Pour des formations personnelles, placez un fichier conforme au [catalogue](../../suite/stagecal/layouts.py) dans `data/stagecal/ensembles.json`, ou définissez `STAGECAL_ENSEMBLES_USER` avec son chemin. Conservez des identifiants distincts des formations fournies.

[Contrôles du modèle](../../tests/stagecal/test_model.py) · [Calcul des positions](../../tests/stagecal/test_redistribution.py) · [Sauvegarde et API](../../tests/stagecal/test_api.py)
