# Niveaux

[Wiki](README.md) · [API](api.md) · [Réverbération](reverberation.md)

Niveaux calcule des gains à partir des pistes séparées d’un même arrangement. Il permet de choisir entre un alignement en LUFS et une pondération instrumentale supplémentaire.

## Préparer un lot

- Exportez les pistes depuis le même point de départ. Le tutti superpose leurs débuts sans chercher à les recaler. Nommez-les d’après leurs instruments pour faciliter la reconnaissance.
- Importez les WAV, AIFF, AIF, FLAC ou MP3 de 2 Gio au plus par fichier. Examinez les éventuels refus et les instruments non reconnus. Si tous les nouveaux fichiers sont refusés, les gains et le ZIP précédents restent disponibles. Dès qu’une piste est ajoutée, relancez la calibration du lot.
- Choisissez une référence, la médiane du groupe ou une cible fixe. L’interface présélectionne une articulation tenue si elle en reconnaît une. En l’absence de sélection, la première piste par ordre alphabétique sert de repère.
- Désactivez l’équilibre orchestral pour un simple alignement. Sinon, contrôlez la table, la provenance des poids et l’intensité choisie pour les estimations.
- Lancez la calibration puis comparez les écoutes et le tutti. Couper une piste la retire de la somme. Le fichier individuel reste disponible dans le lot.

**Appliquez le gain une seule fois.** Importez les fichiers corrigés à gain unitaire ou ajoutez le gain total du rapport aux faders des originaux. Ne cumulez pas ces deux opérations.

## Calcul des niveaux

1. [La mesure](../../suite/calibration/step1.py) lit le signal par blocs. Le niveau intégré utilise une pondération fréquentielle et des seuils d’énergie. Un repli est prévu pour les passages trop courts ou très silencieux. L’option `skip_ms` exclut le début de la mesure de niveau si au moins 50 ms restent disponibles. La mesure de crête couvre toute la source.
2. L’alignement calcule la différence entre le niveau cible et la mesure de chaque piste. Les modes du JSON sont `reference`, `mean` pour la **médiane** et `fixed` pour une valeur en LUFS.
3. [La pondération](../../suite/calibration/step2.py) ajoute `λ × 10 log₁₀(poids)`. Les tables `forte` et `piano` et les [poids](../../suite/calibration/data/weights.json) sont consultables. `lam_estimate` permet de réduire séparément l’effet des valeurs estimées. Les corrections de percussion et d’attaque sont facultatives. La compensation d’attaque est limitée à 6 dB.
4. Le plafond en dBTP s’appuie sur une estimation de crête par suréchantillonnage ×4. Le calcul peut abaisser la cible commune dans la limite choisie puis réduire les pistes encore trop fortes. Le gain total inclut déjà cette protection.
5. [Le tutti](../../suite/calibration/mix.py) harmonise les fréquences d’échantillonnage et additionne les pistes actives par blocs. Sa protection de crête est distincte de celle des fichiers individuels.

## Reproduire une mesure

Déposez plusieurs champs `files` sur `POST /api/calibration/upload`. Pour un alignement sans pondération, envoyez ce corps à `POST /api/calibration/calibrate`.

```json
{"mode":"fixed","fixed_lufs":-22.0,"step2":false,"skip_ms":0,"true_peak_limit":-1.0}
```

Les réglages, mesures et réductions figurent dans la réponse et dans `GET /api/calibration/report`. L’état fournit la version du mix à transmettre à `/mix?v=…`. Un nouveau lot ou une modification de la mise en sourdine peut rendre une ancienne écoute caduque.

## Récupérer les fichiers

Le ZIP contient les pistes corrigées, les rapports et le tutti lorsqu’il est disponible. La résolution et le conteneur des sources WAV, AIFF et FLAC sont conservés si l’encodeur le permet. Un MP3 est généralement rendu en WAV PCM 24 bits. La conversion ne restaure aucune information supprimée par la compression.

Suivez `GET /api/calibration/export/status` avant de télécharger `/export/download?revision=…`. Après un redémarrage, l’archive précédente reste accessible jusqu’au prochain export réussi. Vérifiez sa révision. L’action de nettoyage du lot supprime aussi cette archive.

[Tests du calcul](../../tests/test_calibration_pipeline.py) · [Validation numérique](../../tests/test_audio_integrity.py) · [Tests de session](../../tests/test_calibration_api.py)
