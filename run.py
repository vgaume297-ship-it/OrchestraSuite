#!/usr/bin/env python3
"""Point d'entrée d'Orchestra Suite : démarre le serveur local et ouvre le navigateur.

    python3 run.py              # session conservée
    python3 run.py --fresh      # nouvelle session : fichiers de travail vidés
    python3 run.py --port 8800 --no-browser
"""

from __future__ import annotations

import argparse
import errno
from http.client import HTTPConnection, HTTPException
import json
import logging
import os
from pathlib import Path
import socket
import sys
import threading
import time
import webbrowser

DEFAULT_PORT = 8770


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def is_suite(port: int, data_dir: Path) -> bool:
    """Reconnaître le serveur local sans proxy ni redirection."""
    from suite import __version__

    connection = HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        connection.request("GET", "/api/version")
        with connection.getresponse() as response:
            if response.status != 200:
                return False
            info = json.loads(response.read(8192))
        return (isinstance(info, dict) and info.get("application") == "orchestra-suite"
                and info.get("version") == __version__ and isinstance(info.get("data_dir"), str)
                and bool(info["data_dir"]) and Path(info["data_dir"]).resolve() == data_dir.resolve())
    except (HTTPException, OSError, ValueError, RuntimeError):
        return False
    finally:
        connection.close()


def reserve_workspace(data: Path):
    """Prendre le verrou local avant toute suppression ou ouverture d'une session.

    La fermeture du descripteur libère le verrou, même en cas d'arrêt brutal.
    Le fichier reste en place pour que tous les processus ouvrent le même inode.
    """
    data.mkdir(parents=True, exist_ok=True)
    stream = (data / ".orchestra.lock").open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        stream.close()
        if exc.errno in (errno.EACCES, errno.EAGAIN):
            raise BlockingIOError("Ce dossier de travail est déjà ouvert dans une autre instance.") from exc
        raise
    return stream


def open_when_ready(url: str, port: int) -> None:
    for _ in range(450):
        if port_in_use(port):
            webbrowser.open(url)
            return
        time.sleep(0.1)


def main() -> int:
    ap = argparse.ArgumentParser(description="Orchestra Suite — serveur local")
    ap.add_argument("--port", type=int, help=f"port (défaut : réglage de l'application, sinon {DEFAULT_PORT})")
    ap.add_argument("--launcher", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--fresh", action="store_true", help="vider les fichiers de la session précédente")
    ap.add_argument("--no-browser", action="store_true", help="ne pas ouvrir le navigateur")
    ap.set_defaults(port=None)
    args = ap.parse_args()
    # préférences de l'onglet Réglages (port, navigateur, nouvelle session)
    from suite.core.prefs import read_file_prefs
    data = Path(os.environ.get("SUITE_DATA_DIR") or Path(__file__).resolve().parent / "data")
    general = read_file_prefs(data / "preferences.json")["general"]
    if args.port is None:
        args.port = int(general.get("port") or DEFAULT_PORT)
    if not 1024 <= args.port <= 65535:
        ap.error("Le port doit être compris entre 1024 et 65535.")
    if args.launcher and not args.fresh:
        args.fresh = bool(general.get("fresh_session", False))
    if general.get("open_browser") is False:
        args.no_browser = True
    url = f"http://127.0.0.1:{args.port}"

    if port_in_use(args.port):
        if is_suite(args.port, data):
            if args.fresh:
                print("Une session est ouverte. Aucun fichier n’a été effacé.")
            print(f"Orchestra Suite tourne déjà : {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return 0
        print(f"Le port {args.port} est occupé. Fermez l’ancienne instance ou utilisez python3 run.py --port 8800.")
        return 1

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s",
                        datefmt="%H:%M:%S")
    import uvicorn

    from suite.app import create_app

    try:
        reservation = reserve_workspace(data)
    except BlockingIOError as exc:
        print(f"{exc} Fermez-la ou indiquez un autre dossier avec SUITE_DATA_DIR. Aucun fichier n’a été effacé.")
        return 1
    except OSError as exc:
        print(f"Impossible d’ouvrir le dossier de travail. {exc}")
        return 1
    with reservation:
        app = create_app(fresh_session=args.fresh)
        if not args.no_browser:
            threading.Thread(target=open_when_ready, args=(url, args.port), daemon=True).start()
        print(f"Orchestra Suite — {url}  (Ctrl+C pour arrêter)")
        uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
