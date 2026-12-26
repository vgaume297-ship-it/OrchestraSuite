# Référence HTTP

[Wiki](README.md) · [Architecture](architecture.md) · [Exemples par outil](README.md)

L’adresse de base par défaut est `http://127.0.0.1:8770`. Après le démarrage, consultez [OpenAPI](http://127.0.0.1:8770/openapi.json) pour les types de champs et [Swagger UI](http://127.0.0.1:8770/api/docs) pour un essai interactif. Les schémas libres de certains corps JSON sont détaillés ici et dans les guides. Les actions interactives modifient la session ouverte.

L’en-tête facultatif `X-Orchestra-Language: en` sélectionne le manuel anglais et demande au modèle de rédiger les explications en anglais. Le français est utilisé par défaut. Les chemins, les clés JSON et les identifiants des instruments sont stables dans les deux langues. Les paramètres d’affichage des outils sont traduits côté navigateur.

Les requêtes ordinaires utilisent `application/json`. Les imports utilisent `multipart/form-data` avec un champ `file` pour un seul fichier, ou plusieurs champs nommés `files` pour un lot. Un nom entre accolades dans le chemin est un identifiant à remplacer par la valeur reçue. Les paramètres placés après `?` dans les exemples sont des paramètres de requête.

```sh
base=http://127.0.0.1:8770
curl -fsS "$base/api/version"
curl -fsS "$base/api/tonalmatch/spec"
curl -fsS "$base/api/ocr/status"
```

Le serveur est local et partagé entre onglets. Un client doit garder les identifiants de sa propre opération. Les routes de téléchargement retournent les octets du document indiqué. Vérifiez le statut HTTP avant de les enregistrer.

## [Services communs](reglages.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/version` | Version de l’application, interpréteur, plateforme et dossier de travail. Ces chemins sont privés. |
| `GET /api/manuel` | Fournit les chapitres du wiki consultables dans l’application. Chaque élément de `pages` contient `id`, `title` et `html`. |
| `GET /api/prefs` | Valeurs actives et valeurs initiales. |
| `PUT /api/prefs/{section}` | Fusionne le JSON avec une section. `replace=true` repart des valeurs initiales. |
| `DELETE /api/prefs/{section}` | Rétablit les paramètres de la section. |
| `GET /api/logs` | Filtre le journal en mémoire par `level`, `tool`, `q` et `after`. |
| `GET /api/logs/export` | Exporte le journal filtré en texte. |
| `DELETE /api/logs` | Vide le journal en mémoire. |
| `POST /api/logs/detail` | Règle la verbosité avec `detailed`. |
| `GET /api/tests` | Disponibilité du lanceur, progression, dernier bilan et erreurs. |
| `POST /api/tests/run` | Démarre pytest en arrière-plan. `slow` inclut les essais volumineux. |
| `GET /api/llm/status` | Indique le fournisseur et le modèle. Avec OpenRouter, `refresh=true` force la vérification. |
| `PUT /api/llm/key` | Enregistre ou efface la clé depuis l’interface de même origine. Le champ `key` vide demande l’effacement. |
| `GET /api/llm/models` | Modèle OpenRouter intégré ou modèles déclarés par Ollama. |
| `POST /api/llm/test` | Vérifie la connexion et mesure le délai sans génération. |
| `POST /api/llm/try` | Envoie `prompt` au fournisseur. Une génération distante peut être facturée. |

## [Articulations](articulations.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/articulations/spec` | Articulations, paramètres et limites acceptées. |
| `GET /api/articulations/etat` | Fichier, révision, présence du catalogue et tâches en cours. |
| `GET /api/articulations/catalogue` | Catalogue fourni (`exemple`), liste importée (`charge`) et nom de fichier (`fichier`). |
| `GET /api/articulations/dispatch-config` | Configuration de répartition fournie en exemple. |
| `POST /api/articulations/upload` | Remplace le MIDI de travail par `file` et garde son original en mémoire. |
| `GET /api/articulations/pistes` | Descripteurs des pistes et statistiques du MIDI. |
| `POST /api/articulations/revert` | Revient à l’original du dernier dépôt. |
| `GET /api/articulations/download` | Renvoie le MIDI courant. `original=true` demande la source. |
| `POST /api/articulations/merge` | Regroupe les fragments qui portent exactement le même nom. |
| `POST /api/articulations/upload-articulations` | Charge les noms autorisés depuis `file`. |
| `GET /api/articulations/articulations` | Liste des noms importés et état du catalogue. |
| `DELETE /api/articulations/articulations` | Retire le catalogue importé. |
| `GET /api/articulations/roles` | Affectations manuelles et profils associés. |
| `POST /api/articulations/roles` | Modifie `roles` et `role_profiles`. `replace` contrôle le remplacement. |
| `GET /api/articulations/roles/detection` | Calcule les rôles proposés, avec option `force`. |
| `DELETE /api/articulations/roles/profiles` | Réinitialise les profils de rôle personnalisés. |
| `GET /api/articulations/reglages` | Seuils et réglages du classement. |
| `POST /api/articulations/reglages` | Applique les paramètres transmis après validation. |
| `DELETE /api/articulations/reglages` | Rétablit les seuils initiaux. |
| `POST /api/articulations/dispatch` | Démarre un tri. Corps avec `dry_run`, `force_articulated`, `pistes`, `config` et `use_curves`. Renvoie `job_id`. |
| `GET /api/articulations/dispatch/status/{job_id}` | Avancement, état final et bilan de la tâche. |
| `POST /api/articulations/dispatch/cancel/{job_id}` | Demande l’arrêt d’un tri encore actif. |
| `GET /api/articulations/rapport` | Résultats par note. Filtres `review_only`, `instrument`, `offset` et `limit`. |
| `POST /api/articulations/validate` | Compare les noms au catalogue, à `catalogue` fourni dans le JSON ou à `source="exemple"`. |
| `POST /api/articulations/ia/profil` | Propose rôles et seuils selon `intention`. Peut faire appel au fournisseur configuré. |
| `GET /api/articulations/ia/profil-technique` | Calcule localement les informations musicales du profil. |

## [Humanizer](humanizer.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/humanizer/spec` | Paramètres, types, unités, options et bornes du moteur. |
| `GET /api/humanizer/defaults` | Valeurs par défaut du moteur. |
| `GET /api/humanizer/state` | État du MIDI chargé et identifiant `source_id`. |
| `GET /api/humanizer/original` | Relit les octets d’origine. Précisez `source_id` pour éviter une autre source. |
| `POST /api/humanizer/upload` | Charge `file` et décrit les instruments, les groupes et le tempo. |
| `POST /api/humanizer/humanize` | Applique `config`, `seed` et `curve_data` à `source_id`. Renvoie le MIDI en base64, les statistiques et les ajustements. |
| `GET /api/humanizer/result` | Dernier MIDI produit sur le serveur. Pour un résultat lié à une requête précise, utilisez son `midi_b64`. |
| `POST /api/humanizer/curves` | Génère les courbes avec `method`, `phrase_seconds` et `max_phrases`. |
| `GET /api/humanizer/technical-profile` | Décrit les caractéristiques musicales utilisées pour les propositions. |
| `POST /api/humanizer/ai/profile` | Soumet `prompt` et les caractéristiques du MIDI au fournisseur choisi. |

## [Niveaux](niveaux.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/calibration/spec` | Paramètres et tables de poids. |
| `GET /api/calibration/state` | Pistes, niveaux, cible, version du mix et état du ZIP. |
| `POST /api/calibration/settings` | Modifie les réglages du lot. Reprend les mesures si nécessaire. |
| `POST /api/calibration/upload` | Ajoute des pistes par `files` et sépare les fichiers acceptés des refus. |
| `POST /api/calibration/mute` | Change `muted` pour la piste `id` dans le tutti. |
| `POST /api/calibration/clear` | Retire le lot et les résultats enregistrés, y compris le dernier ZIP. |
| `POST /api/calibration/calibrate` | Applique les réglages transmis ou courants, calcule les gains et prépare le ZIP. |
| `GET /api/calibration/report` | Mesures par piste, gains pour le séquenceur et résumé. |
| `GET /api/calibration/audio/{fid}` | Écoute d’une piste. `which` vaut `original` ou `calibrated`. |
| `GET /api/calibration/download/{fid}` | Fichier individuel calibré. |
| `GET /api/calibration/mix` | Écoute du tutti. Précisez `which` et la version `v`. |
| `GET /api/calibration/mix/download` | Téléchargement du même tutti en WAV. |
| `GET /api/calibration/mix/info` | Disponibilité et métadonnées du mix demandé. |
| `GET /api/calibration/export/status` | Progression du ZIP, révision courante ou archive précédente. |
| `POST /api/calibration/export/start` | Prépare ou relance l’archive si nécessaire. |
| `GET /api/calibration/export/download` | Sert le ZIP de la `revision` demandée. Sans paramètre, attend la fin de l’export courant. |

## [Réverbération](reverberation.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `POST /api/sendcal/upload` | Importe `files`. Utilisez `replace=true` uniquement pour remplacer des exports de même nom. |
| `GET /api/sendcal/state` | Associe les fichiers, calcule les niveaux et liste les erreurs et les paires incomplètes. |
| `POST /api/sendcal/s1` | Corrige l’envoi `s1` de `instrument`. `null` rétablit la valeur détectée. |
| `POST /api/sendcal/anchor` | Marque `instrument` comme référence lorsque `on` vaut `true`. |
| `POST /api/sendcal/config` | Modifie `target`, `alert_threshold` et `base`. |
| `GET /api/sendcal/export.csv` | Tableau des rapports et envois. |
| `GET /api/sendcal/export.json` | Résultats structurés. |
| `POST /api/sendcal/clear` | Retire les exports et les corrections d’envoi du lot. |

## [Stage Calibrator](scene.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/stagecal/projet` | Charge le projet sauvegardé et sa disposition, le cas échéant. |
| `PUT /api/stagecal/projet` | Sauvegarde le document fourni sous la clé `projet`. |
| `POST /api/stagecal/redistribuer` | Propose des positions selon `disposition` et les valeurs facultatives de `pans_avant`. |
| `GET /api/stagecal/profils` | Liste les profils enregistrés. |
| `GET /api/stagecal/profils/{profil_id}` | Charge un profil. |
| `PUT /api/stagecal/profils/{profil_id}` | Valide et enregistre le champ `profil`. |
| `DELETE /api/stagecal/profils/{profil_id}` | Supprime le profil personnalisable indiqué. |
| `GET /api/stagecal/layouts` | Liste les familles d’ensembles et leurs variantes. |
| `GET /api/stagecal/layouts/{type_id}` | Retourne la disposition choisie par `variante`. |
| `POST /api/stagecal/analyse` | Évalue le projet courant ou `projet` avec `disposition`, `profil_id` ou `profil`. `apercu=true` évite l’enregistrement. `?fmt=txt`, `csv` ou `json` exporte directement le plan fourni sans le sauvegarder. |
| `GET /api/stagecal/rapport` | Dernier bilan enregistré. |
| `GET /api/stagecal/rapport.txt` | Bilan lisible. |
| `GET /api/stagecal/rapport.csv` | Tableau des pistes. |
| `GET /api/stagecal/rapport.json` | Analyse structurée. |
| `GET /api/stagecal/exemples/projet` | Exemple de projet, sans modification de la session. |

## [TonalMatch](tonalmatch.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/tonalmatch/spec` | Formats, limites de dépôt et grilles disponibles. |
| `GET /api/tonalmatch/state` | Fichiers, mode et dernière égalisation du processus. |
| `POST /api/tonalmatch/analyze` | Analyse les fichiers du lot `files`. |
| `POST /api/tonalmatch/analyze/range` | Crée une analyse de la source `id` entre `t0` et `t1` en secondes. |
| `POST /api/tonalmatch/analyze/mode` | Réanalyse selon `mode` et invalide l’égalisation courante. |
| `GET /api/tonalmatch/analysis/{fid}` | Détail des bandes pour `ratio=3` ou `ratio=12`. |
| `POST /api/tonalmatch/eq/compute` | Compare `a` à `b` ou `target` avec `profile`, `strength` et éventuellement `seed` et `optimize`. |
| `POST /api/tonalmatch/eq/eval` | Réévalue `filters` pour `eq_id`. Une liste vide évalue l’original. |
| `POST /api/tonalmatch/eq/verify` | Produit puis mesure le WAV pour `eq_id`, avec le plafond facultatif `target_tp_db`. |
| `GET /api/tonalmatch/eq/export` | Réglages pour `eq_id`. `fmt` accepte `txt`, `csv`, `json` et `logic`. |
| `GET /api/tonalmatch/eq/wav` | WAV vérifié associé à `eq_id`. |
| `GET /api/tonalmatch/eq/preview` | `which=a` désigne la source et `which=b` le rendu compensé pour l’écoute. Précisez `eq_id`. |
| `GET /api/tonalmatch/eq/solo` | Isole la fréquence `f` en Hz avec le facteur `q`. `which` accepte `a`, `b` ou `corrected`. Précisez `eq_id`. |
| `GET /api/tonalmatch/audio/{fid}` | Lit une source de la session. |
| `GET /api/tonalmatch/targets` | Liste les cibles de la bibliothèque. |
| `POST /api/tonalmatch/targets` | Enregistre une cible à partir de `ids`, `name` et `remarks`. |
| `GET /api/tonalmatch/targets/{tid}` | Spectre et informations de la cible. |
| `DELETE /api/tonalmatch/targets/{tid}` | Supprime la cible enregistrée. |
| `POST /api/tonalmatch/targets/blend` | Combine deux cibles `a` et `b` avec une proportion `p`. `save` et `name` permettent de l’enregistrer. |
| `POST /api/tonalmatch/clear` | Vide les fichiers de travail et les rendus en conservant la bibliothèque de cibles. |

## [OCR de PDF](ocr.md)

| Méthode et chemin | Utilisation |
| --- | --- |
| `GET /api/ocr/status` | Capacités disponibles, langues et paramètres par défaut. |
| `POST /api/ocr/jobs` | Envoie `files` et les options de traitement. Conservez la clé `job`. |
| `GET /api/ocr/jobs/{jid}` | Avancement et résultats du lot. |
| `POST /api/ocr/jobs/{jid}/cancel` | Demande l’arrêt après l’opération en cours. |
| `GET /api/ocr/download/{name}` | Télécharge le TXT ou le ZIP indiqué dans le résultat. |
| `POST /api/ocr/reset` | Supprime les résultats lorsque toutes les tâches sont terminées. |

## Réponses à traiter

| Code | Conduite à tenir |
| --- | --- |
| `400`, `415`, `422` | Lire `detail`, vérifier la source, le format, les paramètres et les bornes. TonalMatch signale aussi une égalisation périmée par `422`. |
| `403` | Revenir à l’adresse locale et vérifier l’activation de la fonction. |
| `404`, `410` | Relire l’état. Le fichier, la tâche ou la version demandée a pu expirer. |
| `409` | Vérifier le fichier actif, une éventuelle opération concurrente ou un remplacement d’export. |
| `413` | Réduire la taille du fichier. Les lots peuvent également contenir des refus individuels. |
| `503`, `507` | Vérifier le service, la disponibilité du moteur et l’espace disque. |

Même avec un statut HTTP de succès, contrôlez les listes de refus, les avertissements et les erreurs par fichier. Les opérations différées disposent de leur propre état final.
