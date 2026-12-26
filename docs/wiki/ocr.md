# OCR de PDF

[Wiki](README.md) · [API](api.md) · [Réglages](reglages.md)

L’outil extrait le texte des PDF. Lorsqu’une page ne contient que des images, le moteur Vision de macOS peut en reconnaître le contenu. La sortie est un texte UTF-8. La mise en page, les tableaux et la notation musicale demandent un contrôle manuel.

## Traiter un lot

1. Déposez les PDF dans l’ordre souhaité. La limite est de 100 Mio par fichier. Les documents refusés sont identifiés individuellement.
2. Sélectionnez si besoin les pages, par exemple `1-3,5`. La numérotation commence à 1. Une sélection vide couvre tout le document.
3. Choisissez les langues présentes dans le document. Sur un scan de travers, réglez la rotation ou activez le redressement. Commencez à 300 DPI puis réduisez cette valeur si la page est trop grande.
4. Choisissez un fichier par document ou un texte fusionné. Lancez le traitement dans la barre du bas, sélectionnez **Voir le résultat** et vérifiez les noms propres, les accents et l’ordre des colonnes.
5. Téléchargez les TXT ou le ZIP des fichiers séparés. La commande **Arrêter après cette page** conserve les documents terminés. Téléchargez les résultats avant de modifier la liste ou de relancer le traitement. Un changement de liste retire les liens du lot précédent de l’écran.

## Sélection du moteur

[Le lecteur PDF](../../suite/ocr/engine.py) cherche une couche texte pour chaque page demandée. Une page qui contient déjà du texte utilise cette couche, même si d’autres zones sont des images. Sous macOS, activez la reconnaissance forcée pour relire entièrement une telle page. Sans Vision, sélectionnez les pages disposant d’une couche texte.

Quand une image est nécessaire, le moteur limite le rendu à 64 millions de pixels par page. Il applique les traitements choisis avant la reconnaissance. La file sérialise les traitements PDF et vérifie les demandes d’arrêt entre les pages. Une opération système en cours peut donc retarder l’arrêt.

## Paramètres du lot

`GET /api/ocr/status` distingue `text_layer` et `available`, ce dernier indiquant l’accès à Vision. Les langues et leurs codes proviennent du système. La requête de traitement est un formulaire multipart.

```sh
curl -fsS -F 'files=@document.pdf' -F 'langs=fr-FR,en-US' -F 'pages=1-3,5' -F 'dpi=300' -F 'output=single' http://127.0.0.1:8770/api/ocr/jobs
```

| Option | Effet |
| --- | --- |
| `files` | Un champ par PDF. |
| `output` | `single` pour les textes séparés, `merge` pour un seul texte. |
| `rotate`, `deskew` | Rotation de 0, 90, 180 ou 270 degrés et redressement automatique. |
| `clean`, `bg` | Nettoyage de l’image et traitement du fond. |
| `force` | Reconnaissance de l’image même si du texte est présent. |
| `dpi` | Résolution d’image, de 72 à 600 DPI. |

Conservez `job` puis interrogez `GET /api/ocr/jobs/{jid}`. Les états sont `running`, `done`, `cancelled` et `error`. Même à l’état `done`, vérifiez les erreurs de chaque entrée de `results`. Le champ `download` désigne le fichier TXT et `archive` indique le ZIP lorsqu’au moins deux fichiers distincts ont été produits. `POST /api/ocr/jobs/{jid}/cancel` demande l’arrêt.

Les PDF temporaires sont retirés en fin de tâche. [L’écriture des résultats](../../suite/ocr/output.py) réserve un nom distinct si la destination existe. Les résultats restent sur disque jusqu’au nettoyage. La liste en mémoire est temporaire.

## Depuis un terminal

```sh
python -m suite.ocr document.pdf -l fr en --pages 1-3 --per-page --deskew
python -m suite.ocr dossier_pdf -o textes --dpi 240
```

L’option `--per-page` génère un texte par page. Sans `-o`, les sorties sont écrites à côté du PDF.

[Commande](../../suite/ocr/__main__.py) · [Gestion des tâches](../../suite/ocr/api.py) · [Tests d’extraction et de concurrence](../../tests/test_ocr.py)
