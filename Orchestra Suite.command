#!/bin/bash
# Orchestra Suite — lanceur (double-clic dans le Finder)
# Premier lancement : crée l'environnement Python et installe les dépendances.
cd "$(dirname "$0")" || exit 1

PY=python3
if ! command -v "$PY" >/dev/null 2>&1; then
  echo "Python 3 est introuvable. Installez les outils de ligne de commande Xcode avec xcode-select --install"
  read -r -p "Appuyez sur Entrée pour fermer."
  exit 1
fi

if ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 9))'; then
  read -r -p "Python 3.9 ou plus récent est nécessaire. Entrée pour fermer."
  exit 1
fi

if [ ! -x ".venv/bin/python" ] || ! ./.venv/bin/python -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1; then
  echo "Création de l'environnement Python (une seule fois)…"
  "$PY" -m venv .venv || { read -r -p "Impossible de créer l'environnement Python. Entrée pour fermer."; exit 1; }
fi

# réinstalle les dépendances si requirements.txt a changé ou si l'environnement est cassé
# (mise à jour de Python / des outils Xcode)
STAMP=".venv/.requirements.sha"
SUM=$(shasum requirements.txt | cut -d' ' -f1)
if [ ! -f "$STAMP" ] || [ "$(cat "$STAMP")" != "$SUM" ] ||
   ! ./.venv/bin/python -c "import fastapi, uvicorn, multipart, markdown_it, swagger_ui_bundle, numpy, scipy, soundfile, pyloudnorm, pretty_midi, mido, pypdfium2, PIL, ocrmac" >/dev/null 2>&1; then
  echo "Installation des dépendances…"
  ./.venv/bin/python -m pip install -r requirements.txt || {
    read -r -p "Échec de l’installation. Entrée pour fermer."
    exit 1
  }
  printf '%s\n' "$SUM" > "$STAMP"
fi

# Les préférences du lanceur décident de la conservation des fichiers.
exec ./.venv/bin/python run.py --launcher "$@"
