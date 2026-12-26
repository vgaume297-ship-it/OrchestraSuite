# TonalMatch

[Wiki](README.md) · [API](api.md) · [Niveaux](niveaux.md)

TonalMatch mesure la répartition de l’énergie par bande de fréquences. Il propose des filtres pour rapprocher une source A d’une référence B, puis permet de mesurer et d’écouter le fichier corrigé.

## Choisir une comparaison utile

1. Déposez un mix et une référence WAV, AIF, AIFF, FLAC, MP3 ou OGG. La session accepte 32 sources de 2 Gio chacune au maximum et jusqu’à 32 extraits dérivés.
2. Choisissez des passages d’orchestration comparable. Comparez deux fichiers entiers ou deux portions de même durée. Une référence sans contrebasses donnera peu d’indications sur le grave d’un tutti.
3. Sélectionnez le mode de mesure, A et B, puis le profil de correction. Réduisez l’intensité pour conserver davantage de la couleur du mix initial.
4. Calculez la correction, puis examinez les fréquences, les gains et les facteurs Q. Pour juger une bande, écoutez-la isolément. Après une modification manuelle, appliquez les filtres avant de poursuivre.
5. Lancez la vérification. Comparez l’écart prédit à l’écart **mesuré** et écoutez l’original face au rendu à niveau compensé. Téléchargez le WAV vérifié ou la fiche des filtres pour le séquenceur.

L’écart RMS en dB résume les différences entre bandes. Une valeur plus faible indique un spectre plus proche de la référence. Une correction qui réduit cet écart peut affaiblir une intention musicale. Vérifiez le timbre en contexte.

## Mesure et profils

[L’analyse](../../suite/tonalmatch/analysis/spectrum.py) utilise une fenêtre de Hann d’une seconde et un recouvrement de 50 %. Chaque fenêtre est normalisée par son énergie propre. L’affichage propose les tiers et les douzièmes d’octave. Le calcul de l’égalisation utilise les douzièmes.

- `energy` donne davantage de poids aux fenêtres énergétiques et écarte les niveaux à plus de 20 LU du pic à court terme, mesuré sur trois secondes.
- `loud` se concentre sur les passages forts en prenant comme seuil le 90ᵉ percentile moins 6 LU.
- `median` calcule la médiane des fenêtres conservées avec un seuil relatif de −50 dB.
- `range` correspond à une portion créée avec `/analyze/range` et des bornes `t0`, `t1` en secondes.

| Profil du calcul automatique | Filtres au maximum | Gain par filtre | Facteur Q |
| --- | ---: | ---: | ---: |
| `doux` | 4 | ±4 dB | 0,5 à 1,5 |
| `standard` | 6 | ±6 dB | 0,5 à 2,5 |
| `precis` | 10 | ±9 dB | 0,5 à 4 |
| `legacy`, comparaison historique | 16 | ±40 dB | 0,3 à 18 |

[Le calcul](../../suite/tonalmatch/analysis/eq.py) recherche des filtres paramétriques, évalue leur réponse et peut affiner leurs paramètres. Les profils courants limitent les corrections sur des bandes peu représentées. [Le rendu](../../suite/tonalmatch/analysis/render.py) applique les filtres par blocs en virgule flottante. Le serveur réduit le gain si nécessaire avant l’écriture en WAV PCM 24 bits puis vérifie la crête et réanalyse le fichier. Le plafond initial est de −1 dBTP. Une analyse sur portion contrôle cette portion, tandis que le WAV contient la source entière corrigée.

## Reproduire le calcul

Déposez des champs `files` sur `POST /api/tonalmatch/analyze`. Relevez les identifiants dans `accepted` puis envoyez le corps suivant à `POST /api/tonalmatch/eq/compute`.

```json
{"a":"id du mix","b":"id de la référence","profile":"standard","strength":0.8,"optimize":true}
```

`strength` varie de 0 à 1. Recopiez `eq.id` dans `eq_id` pour toute action ultérieure. `POST /api/tonalmatch/eq/eval` accepte un tableau `filters` avec `type`, `freq` en Hz, `gain` en dB et `q`. Une liste vide évalue l’original. Reprenez l’identifiant retourné après chaque nouveau calcul.

`POST /api/tonalmatch/eq/verify` accepte `eq_id` et `target_tp_db`. La réponse contient `eq.verify` avec les crêtes, le gain de sécurité et les mesures. Les exports de réglages acceptent `fmt=txt`, `csv`, `json` ou `logic`. Si le serveur refuse une ancienne égalisation, rechargez l’état pour identifier le calcul actif.

### Reporter les gains dans le séquenceur

| Support utilisé | Gain à appliquer |
| --- | --- |
| Source originale et filtres recopiés | Après le dernier égaliseur, réglez une seule fois le gain `channel_gain_db` de l’analyse vérifiée. |
| WAV corrigé téléchargé | L’atténuation de sécurité est déjà intégrée. Pour reproduire le niveau de la préécoute, seul le gain `ab.preview_gain_db` reste à appliquer. |

La relation est `channel_gain_db = safety_gain_db + ab.preview_gain_db`. Avec une atténuation de −3 dB dans le WAV et une préécoute à −0,5 dB, le gain à saisir après égalisation de la source est de −3,5 dB. La valeur `makeup_gain_db` estime la compensation de niveau avant le contrôle des crêtes.

La fiche Logic Pro respecte les [bandes du module Channel EQ](https://support.apple.com/fr-fr/guide/logicpro/lgcef1edc1d7/mac). Elle utilise les bandes 3 à 6 pour les cloches, la bande 2 pour le plateau grave et la bande 7 pour le plateau aigu. Un cinquième filtre en cloche ou un second plateau du même type ouvre une nouvelle instance. Les réglages de filtres varient entre logiciels. Contrôlez les crêtes après export depuis le séquenceur.

## Bibliothèque de cibles

Créez une [cible](../../suite/tonalmatch/analysis/target.py) à partir des spectres sélectionnés. Dans la requête de calcul, remplacez `b` par `target` avec son identifiant ou `{"blend":["id1","id2"],"p":0.5}`. Une cible décrit des bandes et ne fournit aucun signal à écouter. Vider la session conserve cette bibliothèque. La suppression d’une cible est une action séparée.

[Tests des filtres](../../tests/tonalmatch/test_eq.py) · [Portions](../../tests/tonalmatch/test_portions.py) · [API et vérification](../../tests/tonalmatch/test_api.py)
