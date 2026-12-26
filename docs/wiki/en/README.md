# Orchestra Suite · English guide

Orchestra Suite runs on your computer. It prepares MIDI parts, measures audio, suggests stage placement and extracts text from PDFs.

## Getting started

From the repository root on macOS or Linux, start the local server with the following commands.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python run.py
```

Open [Orchestra Suite in English](http://127.0.0.1:8770/?lang=en). To save the preference, choose **English** under **Langue** in the sidebar or the compact Menu. Save edits and downloads before switching languages. Keep the server running while you work and stop it with Ctrl+C.

## Workflow

1. [Articulations](articulations.md) checks track names and splits notes into articulation tracks.
2. [Humanizer](humanizer.md) varies timing, velocities and phrasing. Compare versions and keep the seed, settings and curves for repeatability.
3. [Levels](niveaux.md) matches loudness across stems and optionally balances orchestral sections.
4. [Stage Calibrator](scene.md) suggests pan and width from a stage layout.
5. [Reverb](reverberation.md) compares paired exports to calculate send levels.
6. [TonalMatch](tonalmatch.md) estimates EQ filters and verifies the rendered audio against a reference.
7. [PDF OCR](ocr.md) extracts embedded text and uses macOS Vision for scans.

## Settings and privacy

[Settings and AI](reglages.md) describes the optional OpenRouter and Ollama integrations. OpenRouter requests can incur charges and transmit prompts and derived musical data. Use the local tools without a key if the material must stay on this computer. Keep working files, logs and keys outside published sources.

[Local HTTP reference](api.md) · [French documentation](../README.md) · [Project README](../../../README.md)
