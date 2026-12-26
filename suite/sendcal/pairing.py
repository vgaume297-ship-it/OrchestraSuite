"""SendCal — appariement des exports par préfixe de nom.

Règles :
  - un fichier dont le nom contient un send (« X − 15 dB », « X -20dB », « X +1,7 dB »)
    est le W1 ;
  - un fichier « X Wet » (sans valeur de send) est le W0 (send à 0 dB) ;
  - le nom d'instrument est le préfixe commun, une fois le send / « Wet » retirés ;
  - si aucune correspondance exacte n'existe, un appariement approché (proportion de
    lettres communes) est proposé, signalé comme tel (ex. « Trrumpet » → « Trumpet »).
"""

from __future__ import annotations

import difflib
import os
import re
import unicodedata

# « -15 dB », « − 15 dB », « +1,7 dB », « -20db » — signe typographique ou ascii
SEND_RE = re.compile(
    r"(?P<sign>[-−–+])?\s*(?P<num>\d+(?:[.,]\d+)?)\s*dB\b", re.IGNORECASE
)
WET_RE = re.compile(r"\bwet\b", re.IGNORECASE)
FUZZY_MIN = 0.6


def stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def parse_send(name):
    """-15.0 si le nom contient « − 15 dB », None sinon."""
    m = SEND_RE.search(os.path.basename(name))
    if not m:
        return None
    sign = m.group("sign") or ""
    if sign in ("−", "–"):
        sign = "-"
    value = float(m.group("num").replace(",", "."))
    return -value if sign == "-" else value


def _clean_instrument(text):
    """Retire le send et « Wet », puis nettoie les séparateurs orphelins."""
    text = SEND_RE.sub(" ", text)
    text = WET_RE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"^[\s\-–—_:.]+|[\s\-–—_:.]+$", "", text)
    return text.strip() or text


def normalize_key(text):
    """Clé de comparaison : sans accents, sans ponctuation, en minuscules."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def classify(paths):
    """Répartit les fichiers en W0 (« Wet »), W1 (send en dB) et non appariés."""
    w0, w1, other = [], [], []
    for p in sorted(paths):
        s = stem(p)
        send = parse_send(p)
        if send is not None:
            w1.append((p, send))
        elif WET_RE.search(s):
            w0.append(p)
        else:
            other.append(p)
    return w0, w1, other


def pair_files(paths):
    """→ (paires, non_appariés).

    paire = {
      "instrument": nom affiché, "key", "w0", "w1", "s1", "s1_source": "nom",
      "w2": 3ᵉ export éventuel (validation de linéarité), "s2",
      "notes": [remarques d'appariement],
    }
    """
    w0_list, w1_list, others = classify(paths)
    pairs, used_w0, used_w1 = [], set(), set()

    # index des W0 par clé exacte
    by_key = {}
    for p in w0_list:
        key = normalize_key(_clean_instrument(stem(p)))
        by_key.setdefault(key, []).append(p)

    # W1 regroupés par instrument (le même instrument peut avoir plusieurs sends)
    w1_by_key = {}
    for p, send in w1_list:
        key = normalize_key(_clean_instrument(stem(p)))
        w1_by_key.setdefault(key, []).append((p, send))

    unpaired_w1 = []
    # correspondances exactes d'abord : un W0 déjà pris n'est jamais réutilisé
    # par l'appariement approché
    ordered = sorted(w1_by_key.items(), key=lambda kv: (kv[0] not in by_key, kv[0]))
    for key, w1_files in ordered:
        w1_files.sort(key=lambda t: -abs(t[1]))  # le send le plus éloigné d'abord
        cands = [p for p in by_key.get(key, []) if p not in used_w0]
        match_note = None
        if not cands:
            # appariement approché (ex. « Trrumpet » → « Trumpet »)
            free = [k for k, ps in by_key.items() if any(p not in used_w0 for p in ps)]
            close = difflib.get_close_matches(key, free, n=2, cutoff=FUZZY_MIN)
            if len(close) == 1:
                cands = [p for p in by_key[close[0]] if p not in used_w0]
                match_note = (
                    f"appariement approché : « {stem(cands[0])} » ↔ « {stem(w1_files[0][0])} » "
                    "(noms de fichier différents)"
                )
        if not cands:
            unpaired_w1.extend(p for p, _ in w1_files)
            continue

        w0_path = cands[0]
        used_w0.add(w0_path)
        primary = w1_files[0]
        used_w1.add(primary[0])
        control = None
        notes = [match_note] if match_note else []
        for p, send in w1_files[1:]:
            if control is None and send not in (0, primary[1]):
                control = (p, send)
                used_w1.add(p)
                continue
            unpaired_w1.append(p)
            reason = "niveau d’envoi déjà utilisé" if send in (0, primary[1]) else "contrôle déjà disponible"
            notes.append(f"Export « {stem(p)} » ignoré ({reason}).")
        # affichage : préfixe commun propre (« Clarinet Wet » → « Clarinet »)
        instrument = _clean_instrument(stem(w0_path)) or _clean_instrument(stem(primary[0]))
        pair = {
            "instrument": instrument,
            "key": key,
            "w0": w0_path,
            "w1": primary[0],
            "s1": primary[1],
            "s1_source": "nom",
            "w2": control[0] if control else None,
            "s2": control[1] if control else None,
            "notes": [n for n in notes if n],
        }
        pairs.append(pair)

    unpaired = [p for p in w0_list if p not in used_w0]
    unpaired += [p for p in unpaired_w1 if p not in used_w1]
    unpaired += others
    pairs.sort(key=lambda pr: pr["instrument"].lower())
    return pairs, sorted(unpaired)
