"""
midi_io.py — Écriture du MIDI humanisé.

Deux écrivains :
  - write_surgical : repart des octets d'origine et ne touche qu'aux
    événements humanisés (position et vélocité des notes, CC modifiés).
    Tout le reste (méta-événements, sysex, canaux, ordre des pistes, noms)
    est conservé à l'identique. Les notes sont appariées par identité :
    la k-ième note fermée d'un instrument dans le fichier correspond à
    l'objet Note k de la liste capturée avant humanisation.
  - write_mido : réécriture complète depuis pretty_midi, utilisée en repli
    quand l'appariement n'est pas vérifiable.
"""

from __future__ import annotations

import collections
import io
import logging
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Set, Tuple

import mido
import numpy as np
import pretty_midi

from .param_spec import (
    CC_AFTER_NOTE_TRIM_S,
    CC_DEDUP_THRESHOLD_S,
    DEFAULT_TICKS_PER_BEAT,
    PROTECTED_CC,
    RDP_EPSILON,
)
from .tempo import TempoMap

log = logging.getLogger("suite.humanizer.midi_io")

InstKey = Tuple[int, int, int]  # (programme, canal, indice de piste mido) — clé interne de pretty_midi


class SurgicalWriteError(RuntimeError):
    """L'écriture chirurgicale ne peut pas garantir un résultat fidèle."""


class MidiValidationError(ValueError):
    """Le MIDI produit ne se relit pas correctement."""


# ---------------------------------------------------------------------------
# État d'origine (capturé AVANT l'humanisation)
# ---------------------------------------------------------------------------


@dataclass
class OriginalState:
    notes: List[List[pretty_midi.Note]]                    # objets Note, ordre de chargement pretty_midi
    note_values: List[List[Tuple[float, float, int]]]      # (début, fin, vélocité) d'origine
    ccs: List[List[Tuple[int, int, float]]]                # (numéro, valeur, temps) d'origine

    def values_by_id(self) -> Dict[int, Tuple[float, float, int]]:
        return {id(nt): vals for objs, values in zip(self.notes, self.note_values)
                for nt, vals in zip(objs, values)}


def capture_original(pm: pretty_midi.PrettyMIDI) -> OriginalState:
    """À appeler juste après le chargement, avant toute modification."""
    return OriginalState(
        notes=[list(inst.notes) for inst in pm.instruments],
        note_values=[[(n.start, n.end, n.velocity) for n in inst.notes] for inst in pm.instruments],
        ccs=[[(c.number, c.value, c.time) for c in inst.control_changes] for inst in pm.instruments],
    )


def display_name(name: Optional[str]) -> str:
    """Nom lisible : corrige l'UTF-8 lu comme du latin-1 par mido (« GÃ¼iro » → « Güiro »).

    Pour l'affichage uniquement : les octets réécrits dans le fichier ne changent pas.
    """
    if not name:
        return name or ""
    try:
        fixed = name.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return name
    return fixed


# ---------------------------------------------------------------------------
# Nettoyage des CC avant écriture
# ---------------------------------------------------------------------------


def _rdp_keep_indices(points: List[Tuple[float, float]], eps: float = RDP_EPSILON) -> List[int]:
    """Ramer-Douglas-Peucker : indices des points à garder (extrémités toujours gardées)."""
    n = len(points)
    if n <= 2:
        return list(range(n))
    arr = np.asarray(points, dtype=float)
    t, v = arr[:, 0], arr[:, 1]
    keep = np.zeros(n, dtype=bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        i, j = stack.pop()
        if j <= i + 1:
            continue
        tt, vv = t[i + 1:j], v[i + 1:j]
        if t[j] == t[i]:
            d = np.abs(vv - v[i])
        else:
            d = np.abs(v[i] + (v[j] - v[i]) * (tt - t[i]) / (t[j] - t[i]) - vv)
        k = int(np.argmax(d))
        if d[k] > eps:
            m = i + 1 + k
            keep[m] = True
            stack.append((i, m))
            stack.append((m, j))
    return [int(k) for k in np.nonzero(keep)[0]]


def sanitize_for_daw(pm: pretty_midi.PrettyMIDI, lanes: Optional[Dict[int, Iterable[int]]] = None,
                     groups: Optional[Iterable[Iterable[int]]] = None) -> int:
    """Allège les courbes de CC (RDP + doublons) et retire les points traînant après les notes.

    ``lanes`` : indice d'instrument → numéros de CC à nettoyer (ceux humanisés
    ou générés). None = tous les CC des pistes qui ont des notes. Ne touche
    jamais aux pistes sans note, aux CC protégés (64, 120, 121, 123) ni à la
    dernière valeur d'un CC. Retourne le nombre de points supprimés.

    ``groups`` : pistes humanisées ensemble (un instrument réparti sur plusieurs pistes
    d'articulation). Leurs courbes de CC sont identiques ; la fin des notes qui sert de limite
    est celle du GROUPE, sinon chaque piste couperait la queue de sa courbe à son propre endroit
    et les courbes cesseraient d'être identiques.
    """
    removed = 0
    group_end: Dict[int, float] = {}
    for g in groups or ():
        g = [i for i in g if 0 <= i < len(pm.instruments)]
        end = max((n.end for i in g for n in pm.instruments[i].notes), default=0.0)
        for i in g:
            group_end[i] = end
    for idx, inst in enumerate(pm.instruments):
        if not inst.notes or not inst.control_changes:
            continue
        wanted: Optional[Set[int]] = None
        if lanes is not None:
            wanted = set(lanes.get(idx) or ())
            if not wanted:
                continue
        cutoff = group_end.get(idx, max(n.end for n in inst.notes)) + CC_AFTER_NOTE_TRIM_S
        by_num: Dict[int, list] = collections.defaultdict(list)
        for c in inst.control_changes:
            by_num[c.number].append(c)
        cleaned: list = []
        for num, ccs in by_num.items():
            ccs.sort(key=lambda c: c.time)
            if num in PROTECTED_CC or (wanted is not None and num not in wanted):
                cleaned.extend(ccs)
                continue
            # points après la fin des notes : supprimés, sauf la valeur finale du CC
            while len(ccs) > 1 and ccs[-2].time > cutoff:
                ccs.pop(-2)
                removed += 1
            keep_idx = set(_rdp_keep_indices([(c.time, float(c.value)) for c in ccs]))
            last_t: Optional[float] = None
            last_v: Optional[int] = None
            for k, c in enumerate(ccs):
                is_last = k == len(ccs) - 1
                if k not in keep_idx:
                    removed += 1
                    continue
                if (not is_last and last_t is not None and abs(c.time - last_t) < CC_DEDUP_THRESHOLD_S
                        and c.value == last_v):
                    removed += 1
                    continue
                cleaned.append(c)
                last_t, last_v = c.time, c.value
        cleaned.sort(key=lambda c: c.time)
        inst.control_changes = cleaned
    return removed


# ---------------------------------------------------------------------------
# Écriture chirurgicale
# ---------------------------------------------------------------------------


def _abs_ticks(track: mido.MidiTrack) -> List[int]:
    out, t = [], 0
    for msg in track:
        t += msg.time
        out.append(t)
    return out


def _scan_instruments(mid: mido.MidiFile) -> "collections.OrderedDict[InstKey, List[Tuple[int, int, int]]]":
    """Rejoue l'appariement note_on/note_off de pretty_midi sur le fichier mido.

    Retourne {clé d'instrument: [(indice note_on, indice note_off, hauteur), ...]}
    dans l'ordre où pretty_midi crée les instruments et y ajoute les notes.
    """
    inst_map: "collections.OrderedDict[InstKey, List[Tuple[int, int, int]]]" = collections.OrderedDict()
    for ti, track in enumerate(mid.tracks):
        ticks = _abs_ticks(track)
        last_note_on: Dict[Tuple[int, int], List[Tuple[int, int]]] = {}
        program = [0] * 16
        for ei, msg in enumerate(track):
            kind = msg.type
            if kind == "program_change":
                program[msg.channel] = msg.program
            elif kind == "note_on" and msg.velocity > 0:
                last_note_on.setdefault((msg.channel, msg.note), []).append((ticks[ei], ei))
            elif kind == "note_off" or (kind == "note_on" and msg.velocity == 0):
                key = (msg.channel, msg.note)
                if key not in last_note_on:
                    continue
                end_tick = ticks[ei]
                to_close = [(t, e) for t, e in last_note_on[key] if t != end_tick]
                to_keep = [(t, e) for t, e in last_note_on[key] if t == end_tick]
                for _t, on_ei in to_close:
                    inst_map.setdefault((program[msg.channel], msg.channel, ti), []).append(
                        (on_ei, ei, msg.note))
                if to_close and to_keep:
                    last_note_on[key] = to_keep
                else:
                    del last_note_on[key]
    return inst_map


def _priority(msg: mido.Message, paired_on: bool) -> int:
    kind = msg.type
    if kind == "note_off" or (kind == "note_on" and msg.velocity == 0):
        return 1
    if kind == "control_change":
        return 2
    if kind == "note_on":
        return 3 if paired_on else 0
    return 0


def write_surgical(orig_bytes: bytes, hpm: pretty_midi.PrettyMIDI,
                   original: Optional[OriginalState] = None) -> bytes:
    """Réécrit ``orig_bytes`` avec les notes/CC humanisés de ``hpm``.

    ``original`` (capturé avant humanisation) fournit l'ordre d'origine des
    notes et permet de laisser intacts les événements non modifiés. Sans lui,
    l'ordre courant de ``inst.notes`` est supposé être celui du chargement.
    Lève SurgicalWriteError si la correspondance fichier ↔ instruments n'est
    pas vérifiable.
    """
    mid = mido.MidiFile(file=io.BytesIO(orig_bytes))
    inst_map = _scan_instruments(mid)
    keys = list(inst_map)
    if len(keys) != len(hpm.instruments):
        raise SurgicalWriteError(f"{len(keys)} instrument(s) dans le fichier contre {len(hpm.instruments)}")
    note_lists = original.notes if original else [list(inst.notes) for inst in hpm.instruments]

    for k, key in enumerate(keys):
        prog, ch, ti = key
        inst, pairs, objs = hpm.instruments[k], inst_map[key], note_lists[k]
        if inst.program != prog or inst.is_drum != (ch == 9):
            raise SurgicalWriteError(f"instrument {k} : programme/canal incohérents")
        if not (len(pairs) == len(objs) == len(inst.notes)):
            raise SurgicalWriteError(f"instrument {k} : {len(pairs)} notes dans le fichier, {len(inst.notes)} en mémoire")
        if any(p[2] != o.pitch for p, o in zip(pairs, objs)):
            raise SurgicalWriteError(f"instrument {k} : hauteurs des notes non appariables")
        if sorted(n.pitch for n in inst.notes) != sorted(p[2] for p in pairs):
            raise SurgicalWriteError(f"instrument {k} : les hauteurs des notes ont changé")
        if {id(n) for n in inst.notes} != {id(o) for o in objs}:
            raise SurgicalWriteError(f"instrument {k} : notes remplacées depuis le chargement")

    tempo_map = TempoMap(hpm)
    scale = mid.ticks_per_beat / tempo_map.resolution

    def to_tick(t: float) -> int:
        return max(0, int(round(float(tempo_map.time_to_tick(t)) * scale)))

    by_track: Dict[int, List[int]] = collections.defaultdict(list)
    for k, key in enumerate(keys):
        by_track[key[2]].append(k)

    total_moved = 0
    for ti, inst_indices in by_track.items():
        track = mid.tracks[ti]
        ticks = _abs_ticks(track)
        new_tick: Dict[int, int] = {}
        new_vel: Dict[int, int] = {}
        paired_on: Set[int] = set()
        used_off: Set[int] = set()
        # Un même note_off peut fermer plusieurs notes superposées de même hauteur :
        # la première garde l'événement, les suivantes reçoivent leur propre note_off.
        extra_offs: List[Tuple[int, mido.Message]] = []
        for k in inst_indices:
            values = original.note_values[k] if original else None
            for j, ((on_ei, off_ei, _pitch), note) in enumerate(zip(inst_map[keys[k]], note_lists[k])):
                paired_on.add(on_ei)
                before = values[j] if values else None
                shared_off = off_ei in used_off
                used_off.add(off_ei)
                moved = before is None or note.start != before[0] or note.end != before[1]
                if moved:
                    on_t = to_tick(note.start)
                    new_tick[on_ei] = on_t
                    off_t = max(on_t + 1, to_tick(note.end))
                    total_moved += 1
                else:
                    off_t = ticks[off_ei]
                if shared_off:
                    if moved or off_ei in new_tick:
                        extra_offs.append((off_t, track[off_ei].copy()))
                elif moved:
                    new_tick[off_ei] = off_t
                if before is None or note.velocity != before[2]:
                    new_vel[on_ei] = max(1, min(127, int(note.velocity)))

        # CC : réécrits seulement pour les instruments dont les CC ont changé
        rewrite: Dict[int, int] = {}
        for k in inst_indices:
            inst = hpm.instruments[k]
            current = sorted((c.number, c.value, c.time) for c in inst.control_changes)
            if original is not None and current == sorted(original.ccs[k]):
                continue
            ch = keys[k][1]
            if sum(1 for kk in inst_indices if keys[kk][1] == ch) > 1:
                raise SurgicalWriteError(f"piste {ti} : plusieurs instruments sur le canal {ch + 1}")
            if original is not None:
                n_events = sum(1 for m in track if m.type == "control_change" and m.channel == ch)
                if n_events != len(original.ccs[k]):
                    raise SurgicalWriteError(f"piste {ti} : CC du canal {ch + 1} non attribuables")
            rewrite[ch] = k

        if not (new_tick or new_vel or rewrite or extra_offs):
            continue  # piste inchangée : octets d'origine conservés
        merged: List[Tuple[int, int, int, mido.Message]] = []
        eot_tick = 0
        for ei, msg in enumerate(track):
            if msg.type == "end_of_track":
                eot_tick = max(eot_tick, ticks[ei])
                continue
            if msg.type == "control_change" and msg.channel in rewrite:
                continue
            if ei in new_vel:
                msg = msg.copy(velocity=new_vel[ei])
            merged.append((new_tick.get(ei, ticks[ei]), _priority(msg, ei in paired_on), ei, msg))
        serial = len(track)
        for tick, msg in extra_offs:
            serial += 1
            merged.append((tick, 1, serial, msg))
        for ch, k in rewrite.items():
            for c in hpm.instruments[k].control_changes:
                serial += 1
                merged.append((to_tick(c.time), 2, serial, mido.Message(
                    "control_change", channel=ch, control=max(0, min(127, int(c.number))),
                    value=max(0, min(127, int(c.value))))))
        merged.sort(key=lambda e: (e[0], e[1], e[2]))

        new_track = mido.MidiTrack()
        last = 0
        for abs_k, _prio, _ei, msg in merged:
            new_track.append(msg.copy(time=abs_k - last))
            last = abs_k
        new_track.append(mido.MetaMessage("end_of_track", time=max(0, eot_tick - last)))
        mid.tracks[ti] = new_track

    log.info("Écriture chirurgicale : %d note(s) déplacée(s)", total_moved)
    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Écriture complète (repli)
# ---------------------------------------------------------------------------

_MIDO_KEY_NAMES = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B",
                   "Cm", "C#m", "Dm", "D#m", "Em", "Fm", "F#m", "Gm", "G#m", "Am", "Bbm", "Bm"]


def _latin1_safe(text: Optional[str]) -> str:
    return (text or "").encode("latin-1", "replace").decode("latin-1")


def write_mido(pm: pretty_midi.PrettyMIDI, ticks_per_beat: int = DEFAULT_TICKS_PER_BEAT) -> bytes:
    """Réécrit entièrement ``pm`` : tempo, mesures, armures, textes puis une piste par instrument."""
    mid = mido.MidiFile(type=1, ticks_per_beat=ticks_per_beat)
    tempo_map = TempoMap(pm)
    scale = ticks_per_beat / tempo_map.resolution

    def t2k(t: float) -> int:
        return max(0, int(round(float(tempo_map.time_to_tick(t)) * scale)))

    meta: List[Tuple[int, int, mido.MetaMessage]] = []
    for tick, tick_scale in (getattr(pm, "_tick_scales", None) or [(0, 0.5 / tempo_map.resolution)]):
        tempo_us = int(round(tick_scale * tempo_map.resolution * 1e6))
        if tempo_us > 0:
            meta.append((int(round(tick * scale)), 0, mido.MetaMessage("set_tempo", tempo=tempo_us)))
    for ts in pm.time_signature_changes:
        try:
            meta.append((t2k(ts.time), 1, mido.MetaMessage(
                "time_signature", numerator=int(ts.numerator), denominator=int(ts.denominator))))
        except (ValueError, TypeError):
            log.warning("Signature rythmique %s ignorée", ts)
    for ks in pm.key_signature_changes:
        if 0 <= ks.key_number < len(_MIDO_KEY_NAMES):
            meta.append((t2k(ks.time), 2, mido.MetaMessage("key_signature", key=_MIDO_KEY_NAMES[ks.key_number])))
    for lyric in pm.lyrics:
        meta.append((t2k(lyric.time), 3, mido.MetaMessage("lyrics", text=_latin1_safe(lyric.text))))
    for text in pm.text_events:
        meta.append((t2k(text.time), 3, mido.MetaMessage("text", text=_latin1_safe(text.text))))
    if not any(m.type == "set_tempo" for _, _, m in meta):
        meta.append((0, 0, mido.MetaMessage("set_tempo", tempo=500000)))
    meta.sort(key=lambda e: (e[0], e[1]))
    tr = mido.MidiTrack()
    tr.append(mido.MetaMessage("track_name", name="tempo", time=0))
    last = 0
    for tick, _, msg in meta:
        tr.append(msg.copy(time=tick - last))
        last = tick
    tr.append(mido.MetaMessage("end_of_track", time=0))
    mid.tracks.append(tr)

    next_channel = 0
    for inst in pm.instruments:
        if inst.is_drum:
            channel = 9
        else:
            channel = next_channel % 16
            if channel == 9:
                channel = 10
            next_channel = channel + 1
        events: List[Tuple[int, int, mido.Message]] = [
            (0, -10, mido.Message("program_change", program=int(inst.program) & 0x7F, channel=channel))]
        for n in inst.notes:
            start_k = t2k(n.start)
            end_k = max(start_k + 1, t2k(n.end))
            pitch = max(0, min(127, int(n.pitch)))
            events.append((start_k, 5, mido.Message("note_on", note=pitch,
                                                    velocity=max(1, min(127, int(n.velocity))), channel=channel)))
            events.append((end_k, 1, mido.Message("note_off", note=pitch, velocity=64, channel=channel)))
        for c in inst.control_changes:
            events.append((t2k(c.time), 3, mido.Message(
                "control_change", control=max(0, min(127, int(c.number))),
                value=max(0, min(127, int(c.value))), channel=channel)))
        for pb in inst.pitch_bends:
            events.append((t2k(pb.time), 2, mido.Message(
                "pitchwheel", pitch=max(-8192, min(8191, int(pb.pitch))), channel=channel)))
        # à tick égal : programme, note_off, pitch bend, CC, puis note_on
        events.sort(key=lambda e: (e[0], e[1]))
        track = mido.MidiTrack()
        name = _latin1_safe(inst.name or pretty_midi.program_to_instrument_name(inst.program))
        track.append(mido.MetaMessage("track_name", name=name, time=0))
        last = 0
        for tick, _, msg in events:
            track.append(msg.copy(time=tick - last))
            last = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        mid.tracks.append(track)

    buf = io.BytesIO()
    mid.save(file=buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Point d'entrée et validation
# ---------------------------------------------------------------------------


@dataclass
class WriteResult:
    data: bytes
    writer: str                 # "surgical" | "fallback"
    detail: Optional[str] = None  # raison du repli


def _check_roundtrip(data: bytes, pm: pretty_midi.PrettyMIDI) -> None:
    """Le fichier écrit doit se relire avec les mêmes instruments et les mêmes notes."""
    re_pm = pretty_midi.PrettyMIDI(io.BytesIO(data))
    if len(re_pm.instruments) != len(pm.instruments):
        raise SurgicalWriteError(f"relecture : {len(re_pm.instruments)} instrument(s) au lieu de {len(pm.instruments)}")
    for k, (a, b) in enumerate(zip(re_pm.instruments, pm.instruments)):
        if sorted(n.pitch for n in a.notes) != sorted(n.pitch for n in b.notes):
            raise SurgicalWriteError(f"relecture : notes de l'instrument {k} modifiées")


def write_midi(orig_bytes: bytes, pm: pretty_midi.PrettyMIDI,
               original: Optional[OriginalState] = None) -> WriteResult:
    """Écriture chirurgicale vérifiée par relecture, sinon réécriture complète."""
    try:
        data = write_surgical(orig_bytes, pm, original)
        _check_roundtrip(data, pm)
        return WriteResult(data, "surgical")
    except SurgicalWriteError as exc:
        reason = str(exc)
    except Exception as exc:  # sécurité : tout imprévu de l'écriture fine bascule sur le repli
        log.exception("Écriture chirurgicale en échec")
        reason = f"erreur inattendue : {exc}"
    log.warning("Écriture chirurgicale impossible (%s) : repli sur la réécriture complète", reason)
    return WriteResult(write_mido(pm, ticks_per_beat=pm.resolution), "fallback", reason)


def validate_bytes(data: bytes) -> bytes:
    """Vérifie que le MIDI produit se relit (mido et pretty_midi). Lève MidiValidationError."""
    try:
        check = mido.MidiFile(file=io.BytesIO(data))
        if not check.tracks:
            raise ValueError("aucune piste")
        recheck = pretty_midi.PrettyMIDI(io.BytesIO(data))
        if not recheck.instruments:
            raise ValueError("aucun instrument relu")
    except Exception as exc:
        raise MidiValidationError(f"le MIDI généré ne se relit pas : {exc}") from exc
    return data
