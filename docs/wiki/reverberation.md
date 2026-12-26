# Réverbération

[Wiki](README.md) · [API](api.md) · [Niveaux](niveaux.md)

Réverbération, ou SendCal dans le code, estime le rapport entre le retour d’effet et le son direct. L’outil propose une valeur d’envoi à reporter sur chaque piste.

## Enregistrer deux versions par instrument

| Fichier d’exemple | Contenu |
| --- | --- |
| `Clarinet Wet.wav` | W0, piste directe et retour, avec l’envoi à 0 dB. |
| `Clarinet -15 dB.wav` | W1, même piste et même retour, avec le seul envoi modifié à S1 = −15 dB. |

Les deux exports doivent contenir le son direct. Désactivez toute normalisation à l’export. Gardez les mêmes réglages de piste et de bus, le même départ, la même durée et les mêmes canaux. Laissez décroître la réverbération jusqu’au bout. Une modulation aléatoire du traitement peut réduire la précision de la soustraction.

Après l’analyse, **Choisir les références** ouvre la liste des envois. Marquez d’une étoile les instruments dont la réverbération vous convient. Vérifiez la cible avant de reporter les envois conseillés.

Utilisez de préférence WAV, AIF, AIFF ou FLAC. L’outil accepte aussi le M4A si la conversion est disponible sur le système. Un codage avec pertes peut modifier le résultat. La limite est de 2 Gio par fichier.

## Lire les recommandations

1. Importez les paires et contrôlez leur association. Une source déjà présente nécessite une confirmation avant remplacement. Corrigez S1 dans le tableau si le nom du fichier est ambigu.
2. Retenez une ou plusieurs pistes dont l’équilibre vous convient comme références. La cible correspond à la médiane de leurs rapports mesurés. Une cible manuelle prend la priorité.
3. Comparez l’envoi actuel et l’envoi applicable. Par exemple, passer de −15 à −19 dB demande une baisse de 4 dB. Reportez **−19 dB** si le séquenceur attend une valeur absolue.
4. Écoutez le résultat et exportez les mesures au format CSV ou JSON. Contrôlez en priorité les alertes de synchronisation, de crête et de fin de réverbération.

Un écart d’envoi inférieur à 6 dB entre les exports réduit la précision. Le seuil d’alerte sur les corrections proposées vaut 3 dB par défaut. La plage applicable est bornée entre −30 et 0 dB. Le rapport conserve aussi la valeur théorique hors limites.

## Méthode de calcul

[Le moteur](../../suite/sendcal/core.py) considère que W0 = A + R et W1 = A + g × R, où A est le signal direct, R le retour à 0 dB et `g = 10^(S1/20)`. Il en déduit `R = (W0 − W1)/(1 − g)` puis `A = W0 − R`. Les traitements s’effectuent par blocs en conservant l’état des filtres. Un décalage détecté est signalé, sans déplacement des fichiers.

Le rapport `r = 10 log₁₀(énergie de R / énergie de A)` se calcule en énergie brute (`energy`, valeur initiale) ou après pondération K (`k`). Le rapport à l’envoi actuel vaut `ρ = r + S1`. [La recommandation](../../suite/sendcal/report.py) vaut `ρ cible − r`. La dispersion affichée correspond à l’écart-type des rapports des références avec un plancher de 1 dB.

## Interface technique

Envoyez les fichiers dans les champs `files` de `POST /api/sendcal/upload`. `GET /api/sendcal/state` indique les paires complètes et les refus. `POST /api/sendcal/s1` reçoit par exemple `{"instrument":"Clarinet","s1":-15}`. La valeur `null` efface la correction manuelle. `POST /api/sendcal/anchor` accepte `{"instrument":"Clarinet","on":true}`. Les ajustements sont conservés dans le dossier de travail.

```sh
python -m suite.sendcal --pair Clarinet "Clarinet Wet.wav" "Clarinet -15 dB.wav" -15 --anchor --out mesures.csv --json mesures.json
```

Choisissez pour les rapports deux chemins distincts des sources audio. Les rapports existants à ces emplacements seront remplacés. Répétez `--pair` pour un autre instrument. `--anchor` désigne la paire précédente. Avec un troisième export, `--linearity NOM W2 S2` vérifie que le rapport reste cohérent à 1 dB près.

[Association des fichiers](../../suite/sendcal/pairing.py) · [Commandes](../../suite/sendcal/cli.py) · [Essais et cas limites](../../tests/test_sendcal.py)
