# Local HTTP reference

Use [OpenAPI](http://127.0.0.1:8770/openapi.json) for types and [interactive documentation](http://127.0.0.1:8770/api/docs) to try operations. Interactive requests affect the current session. Use JSON bodies or multipart fields `file` and `files` for uploads. Replace path parameters with returned identifiers.

Send `X-Orchestra-Language: en` to request the English manual and English AI explanations. The default is French. JSON keys, identifiers and enum values remain stable.

## [Common services](reglages.md)

Read settings and service status. Test prompts generate a billable request when OpenRouter is selected.

- `GET /api/version`
- `GET /api/manuel`
- `GET /api/prefs`
- `PUT /api/prefs/{section}`
- `DELETE /api/prefs/{section}`
- `GET /api/logs`
- `GET /api/logs/export`
- `DELETE /api/logs`
- `POST /api/logs/detail`
- `GET /api/tests`
- `POST /api/tests/run`
- `GET /api/llm/status`
- `PUT /api/llm/key`
- `GET /api/llm/models`
- `POST /api/llm/test`
- `POST /api/llm/try`

## [Articulations](articulations.md)

Keep the current revision when modifying a score. Poll the returned job ID until sorting finishes.

- `GET /api/articulations/spec`
- `GET /api/articulations/etat`
- `GET /api/articulations/catalogue`
- `GET /api/articulations/dispatch-config`
- `POST /api/articulations/upload`
- `GET /api/articulations/pistes`
- `POST /api/articulations/revert`
- `GET /api/articulations/download`
- `POST /api/articulations/merge`
- `POST /api/articulations/upload-articulations`
- `GET /api/articulations/articulations`
- `DELETE /api/articulations/articulations`
- `GET /api/articulations/roles`
- `POST /api/articulations/roles`
- `GET /api/articulations/roles/detection`
- `DELETE /api/articulations/roles/profiles`
- `GET /api/articulations/reglages`
- `POST /api/articulations/reglages`
- `DELETE /api/articulations/reglages`
- `POST /api/articulations/dispatch`
- `GET /api/articulations/dispatch/status/{job_id}`
- `POST /api/articulations/dispatch/cancel/{job_id}`
- `GET /api/articulations/rapport`
- `POST /api/articulations/validate`
- `POST /api/articulations/ia/profil`
- `GET /api/articulations/ia/profil-technique`

## [Humanizer](humanizer.md)

Use the source ID returned by upload. Humanization returns base64 MIDI and a processing report.

- `GET /api/humanizer/spec`
- `GET /api/humanizer/defaults`
- `GET /api/humanizer/state`
- `GET /api/humanizer/original`
- `POST /api/humanizer/upload`
- `POST /api/humanizer/humanize`
- `GET /api/humanizer/result`
- `POST /api/humanizer/curves`
- `GET /api/humanizer/technical-profile`
- `POST /api/humanizer/ai/profile`

## [Levels](niveaux.md)

Upload stems, confirm measurements and settings, then calibrate before requesting the archive.

- `GET /api/calibration/spec`
- `GET /api/calibration/state`
- `POST /api/calibration/settings`
- `POST /api/calibration/upload`
- `POST /api/calibration/mute`
- `POST /api/calibration/clear`
- `POST /api/calibration/calibrate`
- `GET /api/calibration/report`
- `GET /api/calibration/audio/{fid}`
- `GET /api/calibration/download/{fid}`
- `GET /api/calibration/mix`
- `GET /api/calibration/mix/download`
- `GET /api/calibration/mix/info`
- `GET /api/calibration/export/status`
- `POST /api/calibration/export/start`
- `GET /api/calibration/export/download`

## [Reverb](reverberation.md)

Prepare paired exports and review reference instruments before copying send levels.

- `POST /api/sendcal/upload`
- `GET /api/sendcal/state`
- `POST /api/sendcal/s1`
- `POST /api/sendcal/anchor`
- `POST /api/sendcal/config`
- `GET /api/sendcal/export.csv`
- `GET /api/sendcal/export.json`
- `POST /api/sendcal/clear`

## [Stage Calibrator](scene.md)

Select a layout and validate the plan before storing it.

- `GET /api/stagecal/projet`
- `PUT /api/stagecal/projet`
- `POST /api/stagecal/redistribuer`
- `GET /api/stagecal/profils`
- `GET /api/stagecal/profils/{profil_id}`
- `PUT /api/stagecal/profils/{profil_id}`
- `DELETE /api/stagecal/profils/{profil_id}`
- `GET /api/stagecal/layouts`
- `GET /api/stagecal/layouts/{type_id}`
- `POST /api/stagecal/analyse`
- `GET /api/stagecal/rapport`
- `GET /api/stagecal/rapport.txt`
- `GET /api/stagecal/rapport.csv`
- `GET /api/stagecal/rapport.json`
- `GET /api/stagecal/exemples/projet`

## [TonalMatch](tonalmatch.md)

Use the analysis identifiers returned by the server, then render and verify before downloading.

- `GET /api/tonalmatch/spec`
- `GET /api/tonalmatch/state`
- `POST /api/tonalmatch/analyze`
- `POST /api/tonalmatch/analyze/range`
- `POST /api/tonalmatch/analyze/mode`
- `GET /api/tonalmatch/analysis/{fid}`
- `POST /api/tonalmatch/eq/compute`
- `POST /api/tonalmatch/eq/eval`
- `POST /api/tonalmatch/eq/verify`
- `GET /api/tonalmatch/eq/export`
- `GET /api/tonalmatch/eq/wav`
- `GET /api/tonalmatch/eq/preview`
- `GET /api/tonalmatch/eq/solo`
- `GET /api/tonalmatch/audio/{fid}`
- `GET /api/tonalmatch/targets`
- `POST /api/tonalmatch/targets`
- `GET /api/tonalmatch/targets/{tid}`
- `DELETE /api/tonalmatch/targets/{tid}`
- `POST /api/tonalmatch/targets/blend`
- `POST /api/tonalmatch/clear`

## [PDF OCR](ocr.md)

Start a batch and poll for progress. Download completed text files by ID.

- `GET /api/ocr/status`
- `POST /api/ocr/jobs`
- `GET /api/ocr/jobs/{jid}`
- `POST /api/ocr/jobs/{jid}/cancel`
- `GET /api/ocr/download/{name}`
- `POST /api/ocr/reset`
