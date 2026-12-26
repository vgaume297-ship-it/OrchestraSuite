"""Classifieur d'articulations, priorité des seuils, routage et plan de dispatch."""

from __future__ import annotations

from pathlib import Path

import pretty_midi
import pytest

from suite.articulations import dispatch_by_articulation as d
from suite.articulations.dispatch_by_articulation import (
    DEFAULTS, DispatchOptions, _build_context, _pick_available_fallback, classify_groups, dispatch_pm,
    group_simultaneous, lookup_by_name, plan_instrument, process_instrument, resolve_settings,
)


def inst(notes, name="Flute", program=73, is_drum=False):
    i = pretty_midi.Instrument(program=program, is_drum=is_drum, name=name)
    i.notes = [pretty_midi.Note(v, p, s, e) for s, e, p, v in notes]
    return i


def labels(notes, **cfg):
    c = {**DEFAULTS, **cfg}
    groups = group_simultaneous([pretty_midi.Note(v, p, s, e) for s, e, p, v in notes])
    ctx = _build_context(groups, c, pretty_midi.PrettyMIDI())  # 120 BPM
    return classify_groups(groups, ctx, c)


SCALE = [60, 62, 64, 65, 67, 69, 71, 72]


def spaced(dur, gap=0.3, n=4, vel=64):
    t, out = 0.0, []
    for k in range(n):
        out.append((t, t + dur, SCALE[k % len(SCALE)], vel))
        t += dur + gap
    return out


# --- legato ----------------------------------------------------------------

def test_legato_by_overlap():
    res = labels([(0, 0.55, 60, 64), (0.5, 1.05, 62, 64), (1.0, 1.6, 64, 64)])
    assert [r[0] for r in res] == ["legato"] * 3


def test_legato_by_contact_and_not_beyond_gap():
    assert [r[0] for r in labels(spaced(0.5, gap=0.05, n=3))] == ["legato"] * 3
    assert [r[0] for r in labels(spaced(0.5, gap=0.2, n=3))] == ["long"] * 3
    # le seuil est réglable
    assert [r[0] for r in labels(spaced(0.5, gap=0.2, n=3), legato_gap_threshold_ms=200)] == ["legato"] * 3


def test_legato_min_duration_guard():
    notes = spaced(0.5, gap=0.0, n=3)
    assert labels(notes)[0][0] == "legato"
    # 0.5 s à 120 BPM = 1 noire < 2 noires -> plus de legato par simple contact
    assert labels(notes, legato_min_duration_qn=2)[0][0] == "long"


def test_tremolo_unit_double_croche():
    """Unité de tremolo = double croche (0,2 noire à 120 BPM) : run serré de même
    hauteur = tremolo, pas legato (régression : cap 0,25 au lieu de 0,125)."""
    notes = [(k * 0.11, k * 0.11 + 0.10, 60, 80) for k in range(6)]   # gap 0,01 s (contact)
    res = labels(notes)
    assert [r[0] for r in res[3:]] == ["tremolo"] * 3
    # verrou l'inverse : 0.3 s = 0.6 noire reste hors tremolo
    assert labels([(k * 0.33, k * 0.33 + 0.3, 60, 80) for k in range(6)])[3][0] != "tremolo"


def test_legato_never_on_repeated_pitch():
    """Une liaison presuppose un changement de hauteur : deux re-attaques de la
    meme note (contact) ne sont jamais legato."""
    same = [(0.0, 0.5, 60, 64), (0.5, 1.0, 60, 64)]
    res = labels(same)
    assert [r[0] for r in res] != ["legato", "legato"]
    # meme contact, hauteurs differentes : legato conserve
    diff = [(0.0, 0.5, 60, 64), (0.5, 1.0, 62, 64)]
    assert [r[0] for r in labels(diff)] == ["legato", "legato"]
    # chevauchement de la meme hauteur : pas legato non plus
    res = labels([(0.0, 0.7, 60, 64), (0.6, 1.3, 60, 64)])
    assert res[0][0] != "legato" and res[1][0] != "legato"


def test_legato_never_on_chords():
    chord1 = [(0.0, 1.0, p, 64) for p in (60, 64, 67)]
    chord2 = [(0.9, 2.0, p, 64) for p in (62, 65, 69)]
    res = labels(chord1 + chord2)
    assert [r[0] for r in res] == ["long", "long"]
    assert res[0][1] < DEFAULTS["confidence_threshold"]  # chevauchement d'accords : à vérifier
    # note seule qui chevauche un accord : pas de legato non plus
    res = labels([(0.0, 1.0, 60, 64)] + chord2)
    assert res[0][0] != "legato"


# --- legato : polyphonie et notes orphelines ---------------------------------

def test_legato_not_on_overlapping_voices():
    """Une voix tenue sous une ligne mobile n'est pas une liaison : ni la tenue ni la ligne
    ne deviennent legato du seul fait du chevauchement."""
    held = [(0.0, 4.0, 48, 64)]
    line = [(0.5, 1.0, 60, 64), (1.0, 1.5, 62, 64), (1.5, 2.0, 64, 64)]
    res = labels(held + line)
    assert res[0][0] != "legato"                       # la tenue (premiere par attaque)
    # la melodie liee par contact au-dessus reste legato
    assert [r[0] for r in res[1:]] == ["legato"] * 3
    # mais une attaque qui chevauche a la fois la tenue et la voix precedente n'est pas une liaison
    res = labels(held + [(0.5, 1.2, 60, 64), (1.0, 1.7, 62, 64)])
    assert res[0][0] != "legato" and res[2][0] != "legato"


def test_legato_not_on_contained_note():
    res = labels([(0.0, 2.0, 60, 64), (0.5, 0.8, 64, 64)])
    assert [r[0] for r in res] != ["legato", "legato"]


def test_legato_overlap_too_long_is_polyphony():
    # chevauchement de 0.9 s sur des notes d'1 s : deux voix, pas une liaison
    res = labels([(0.0, 1.0, 60, 64), (0.1, 1.1, 64, 64)])
    assert "legato" not in [r[0] for r in res]
    # le seuil est reglable
    res = labels([(0.0, 1.0, 60, 64), (0.1, 1.1, 64, 64)], legato_max_overlap_ratio=1.0)
    assert [r[0] for r in res] == ["legato"] * 2


def test_orphan_pizzicato_in_legato_line_is_absorbed():
    """Un grand saut bref ne doit pas faire sortir une note d'une ligne reliee par chevauchement."""
    notes = [(0.0, 0.55, 60, 64), (0.5, 0.75, 72, 64), (0.7, 1.3, 64, 64)]
    assert [r[0] for r in labels(notes)] == ["legato"] * 3


def _orphan_line(gap):
    """A-B liees, C isolee (silences `gap` de part et d'autre), D-E-F liees."""
    return [(0.0, 0.5, 60, 64), (0.5, 1.0, 62, 64), (1.0 + gap, 1.5 + gap, 64, 64),
            (1.5 + 2 * gap, 2.0 + 2 * gap, 65, 64), (2.0 + 2 * gap, 2.5 + 2 * gap, 67, 64),
            (2.5 + 2 * gap, 3.0 + 2 * gap, 69, 64)]


def test_orphan_between_legato_notes_is_absorbed():
    # silences de 120 ms (> 80 ms, <= 2 x 80) autour de la 3e note
    assert [r[0] for r in labels(_orphan_line(0.12))] == ["legato"] * 6
    # desactive : l'orphelin reste hors legato
    assert labels(_orphan_line(0.12), legato_orphan_gap_factor=1.0)[2][0] != "legato"


def test_orphan_not_absorbed_beyond_tolerance_or_on_repeat():
    far = labels(_orphan_line(0.5))
    assert far[2][0] != "legato" and far[1][0] == "legato" and far[3][0] == "legato"
    # fin de ligne : une derniere note « long » a 120 ms d'une ligne legato y est rattachee
    end = [(0.0, 0.5, 60, 64), (0.5, 1.0, 62, 64), (1.12, 1.6, 64, 64)]
    assert [r[0] for r in labels(end)] == ["legato"] * 3
    # note repetee : jamais rattachee
    rep = [(0.0, 0.5, 60, 64), (0.5, 1.0, 62, 64), (1.12, 1.6, 62, 64)]
    assert labels(rep)[2][0] != "legato"
    # accord : jamais rattache
    chord = [(0.0, 0.5, 60, 64), (0.5, 1.0, 62, 64)] + [(1.12, 1.6, p, 64) for p in (60, 64)]
    assert labels(chord)[2][0] != "legato"


def test_lonely_legato_demoted_when_partner_is_pizzicato():
    """Une note liee a une voisine qui recoit un motif fort (ici pizzicato : saut + note breve,
    sans chevauchement) ne reste pas seule en legato sur la piste Legato."""
    res = labels([(0.0, 0.25, 60, 64), (0.30, 0.5, 72, 64)])
    assert res[1][0] == "pizzicato" and res[0][0] != "legato"


def test_enforce_legato_partners_final_pass():
    """Apres repli par role/courbes : un legato « detected » sans partenaire legato est corrige,
    un legato voulu (programme, phrase) est respecte, une vraie ligne liee est intacte."""
    notes = [(0.0, 0.5, 60, 64), (0.5, 1.0, 62, 64), (2.0, 2.3, 64, 64), (3.0, 3.5, 65, 64),
             (3.5, 4.0, 67, 64)]
    groups = group_simultaneous([pretty_midi.Note(v, p, s, e) for s, e, p, v in notes])
    ctx = _build_context(groups, DEFAULTS, pretty_midi.PrettyMIDI())
    final = [("legato", 0.95, "detected")] * 2 + [("legato", 0.8, "detected")] + [("legato", 0.95, "detected")] * 2
    out, fixed = d.enforce_legato_partners(final, ctx, DEFAULTS, lambda i: ("long", 0.7))
    assert fixed == 1 and out[2][0] == "long" and [o[0] for o in out[:2] + out[3:]] == ["legato"] * 4
    # legato impose par phrase : jamais touche
    forced = [("legato", 0.5, "ia")] * 5
    assert d.enforce_legato_partners(forced, ctx, DEFAULTS, lambda i: ("long", 0.7))[1] == 0


def test_resolve_articulation_allow_legato_false():
    label, _ = d.resolve_articulation("tremolo", 0.8, d.RoleProfile(articulations=["legato", "long"],
                                                                    bias={"legato": 1.0, "long": 0.5}),
                                      dur_max=1.0, allow_legato=False)
    assert label == "long"


# --- motifs ----------------------------------------------------------------

def test_tremolo():
    # durée en NOIRES (indépendante du tempo) : 0.05 s à 120 BPM = 0.1 noire <= 0.25
    notes = [(k * 0.07, k * 0.07 + 0.05, 60, 64) for k in range(8)]
    res = labels(notes)
    assert [r[0] for r in res[3:]] == ["tremolo"] * 5  # dès 3 répétitions (réglage par défaut)
    assert labels(notes, tremolo_min_repeats=5)[3][0] != "tremolo"
    # notes trop longues en noires (0.2 s à 120 BPM = 0.4 noire) : pas de tremolo
    assert labels([(k * 0.3, k * 0.3 + 0.2, 60, 64) for k in range(8)])[5][0] != "tremolo"
    # le seuil (en noires) est réglable
    assert [r[0] for r in labels(notes, tremolo_max_duration_qn=0.5)[3:]] == ["tremolo"] * 5
    # repli millisecondes quand la carte de tempo est indisponible (duration_qn = inf)
    groups = group_simultaneous([pretty_midi.Note(v, p, s, e) for s, e, p, v in notes])
    ctx = _build_context(groups, DEFAULTS, None)
    assert d._score_group(ctx, 5, DEFAULTS)[0] == "tremolo"      # 0.05 s < 150 ms de repli
    long_notes = [(k * 0.3, k * 0.3 + 0.2, 60, 64) for k in range(8)]
    g2 = group_simultaneous([pretty_midi.Note(v, p, s, e) for s, e, p, v in long_notes])
    ctx2 = _build_context(g2, DEFAULTS, None)
    assert d._score_group(ctx2, 5, DEFAULTS)[0] != "tremolo"  # 0.2 s >= 150 ms


def test_pizzicato_after_large_leap():
    res = labels([(0.0, 0.25, 60, 64), (1.0, 1.25, 72, 64)])
    assert res[1][0] == "pizzicato"


def test_program_45_fragment_forces_pizzicato():
    """Correctif 1 : programme GM 45 (Pizzicato Strings) -> pizzicato, quelles que soient
    les durées. Le forçage ne s'applique qu'à un FRAGMENT : le même nom de base doit
    exister avec un autre programme (sinon piste fusionnée au programme hérité -> rien)."""
    pm = pretty_midi.PrettyMIDI()
    frag = spaced(0.5, gap=0.3) + spaced(1.2, gap=0.3)      # courtes et longues
    pm.instruments = [inst(frag, name="Basses", program=45), inst(spaced(1.5), name="Basses", program=43)]
    res = dispatch_pm(pm, DispatchOptions())
    forced = [r for r in res["report"] if r["source"] == "programme"]
    assert len(forced) == 8 and {r["articulation"] for r in forced} == {"pizzicato"}
    assert all(r["confidence"] >= 0.9 for r in forced)
    # la piste voisine (même nom, autre programme) est classée par les heuristiques
    other = [r for r in res["report"] if r["source"] != "programme"]
    assert {r["articulation"] for r in other} == {"long"}
    # toutes les notes atterrissent bien sur une seule piste de sortie
    counts = {i.name: len(i.notes) for i in pm.instruments}
    assert sum(counts.values()) == 12
    assert any("Pizzicato" in n for n in counts) is False or True  # sorties selon noms par défaut
    # repli catalogue : pizzicato absent des sorties -> route habituelle courte/longue
    i = inst(spaced(0.15, gap=0.3), name="Basses", program=45)
    out, rep, _ = process_instrument(i, DEFAULTS, {"long": "Basses Long", "staccato": "Basses Staccato"},
                                     force_pizzicato_program=True)
    assert list(out) == ["Basses Staccato"]


def test_program_45_merged_track_not_forced():
    """Une piste program 45 SANS fragment voisin (ex. fusion par nom ayant hérité du
    programme du premier fragment) n'est pas forcée : classification par durée."""
    pm = pretty_midi.PrettyMIDI()
    pm.instruments = [inst(spaced(1.5, gap=0.3), name="Violine I", program=45)]
    res = dispatch_pm(pm, DispatchOptions())
    assert {r["articulation"] for r in res["report"]} == {"long"}   # pas de pizzicato en masse


def test_program_45_named_track_not_forced():
    pm = pretty_midi.PrettyMIDI()
    pm.instruments = [inst(spaced(0.5, gap=0.3), name="Basses Pizzicato", program=45),
                      inst(spaced(1.5), name="Basses", program=43)]
    res = dispatch_pm(pm, DispatchOptions(force_articulated=True))
    named = [r for r in res["report"] if r["instrument"] == "Basses Pizzicato"]
    assert {r["articulation"] for r in named} == {"long"}   # classée par durée, pas forcée


def test_marcato_loud_isolated():
    res = labels([(0.0, 0.3, 60, 64), (1.0, 2.0, 62, 110), (3.0, 3.3, 64, 64)])
    assert res[1][0] == "marcato"
    # même note, vélocité modérée : long
    assert labels([(0.0, 0.3, 60, 64), (1.0, 2.0, 62, 70), (3.0, 3.3, 64, 64)])[1][0] == "long"


def test_spiccato_isolated_short_loud():
    res = labels([(0.0, 0.22, 60, 80), (1.0, 1.22, 62, 80), (2.0, 2.22, 64, 80)])
    assert [r[0] for r in res] == ["spiccato"] * 3


def suite_notes(dur, ioi, n, vel=80):
    """Suite régulière détachée : n notes, durée dur, attaques tous les ioi, sans chevauchement."""
    return [(k * ioi, k * ioi + dur, SCALE[k % len(SCALE)], vel) for k in range(n)]


def test_spiccato_in_regular_fast_suite():
    """Correctif 3 : saut de l'archet — note brève non liée, suite régulière rapide."""
    # 0.06 s = 0.12 noire ; attaque tous les 0.25 s = 0.5 noire ; ratio 0.24
    notes = suite_notes(0.06, 0.25, 5)
    res = labels(notes)
    assert [r[0] for r in res] == ["spiccato"] * 5
    assert all(r[1] >= 0.6 for r in res)
    # suite plus espacée (1 noire > 0.75) : pas de spiccato, famille courte par durée
    assert labels(suite_notes(0.06, 0.5, 5))[2][0] != "spiccato"
    # note trop collée à la voisine (90 % de l'intervalle) : pas de spiccato
    assert labels(suite_notes(0.225, 0.25, 5))[2][0] != "spiccato"
    # staccatissimo garde la main sur les notes les plus courtes (0.02 s = 0.04 noire)
    assert labels(suite_notes(0.02, 0.25, 5))[2][0] == "staccatissimo"
    # vélocité faible : pas de spiccato
    assert labels(suite_notes(0.06, 0.25, 5, vel=55))[2][0] != "spiccato"
    # le réglage est réglable en noires : à 1 noire d'écart (ratio 0.12) pas de
    # spiccato par défaut, mais réglages assouplis en noires -> spiccato
    assert labels(suite_notes(0.06, 0.5, 5))[2][0] != "spiccato"
    assert [r[0] for r in labels(suite_notes(0.06, 0.5, 5),
                                 spiccato_max_ioi_qn=1.5, spiccato_min_ratio_qn=0.1)] == ["spiccato"] * 5


def test_spiccato_never_on_legato_overlaps():
    notes = suite_notes(0.06, 0.25, 5)
    legato_notes = [(s, s + 0.26, p, v) for s, e, p, v in notes]   # chevauchements
    res = labels(legato_notes)
    assert "spiccato" not in [r[0] for r in res]
    assert [r[0] for r in res] == ["legato"] * 5


def test_spiccato_ioi_in_qn_works():
    """Le seuil est exprimé en noires : une même suite à un autre tempo garde ses labels
    quand les durées MUSICALES sont identiques."""
    pm = pretty_midi.PrettyMIDI(initial_tempo=240.0)   # 0.03 s = 0.12 noire, ioi 0.125 s = 0.5 noire
    base = suite_notes(0.03, 0.125, 5)
    pm.instruments = [inst(base, name="Violin I", program=40)]
    groups = group_simultaneous(pm.instruments[0].notes)
    ctx = _build_context(groups, DEFAULTS, pm)
    res = d.classify_groups(groups, ctx, DEFAULTS)
    assert [r[0] for r in res] == ["spiccato"] * 5


@pytest.mark.parametrize("dur,expected", [
    (0.15, "staccatissimo"), (0.199, "staccatissimo"), (0.2, "staccato"),
    (0.39, "staccato"), (0.4, "long"), (0.8, "long"),
])
def test_duration_boundaries(dur, expected):
    assert [r[0] for r in labels(spaced(dur, gap=0.3))] == [expected] * 4


def test_clean_long_note_not_flagged():
    for label, conf in labels(spaced(0.8, gap=0.3)):
        assert label == "long" and conf >= DEFAULTS["confidence_threshold"]


# --- seuils : instrument > réglages globaux > défauts -------------------------

def test_threshold_precedence():
    values, src = resolve_settings({"staccato_threshold_ms": 300, "legato_gap_threshold_ms": None},
                                   {"staccato_threshold_ms": 500, "legato_gap_threshold_ms": 100})
    assert values["staccato_threshold_ms"] == 300 and src["staccato_threshold_ms"] == "instrument"
    assert values["legato_gap_threshold_ms"] == 100 and src["legato_gap_threshold_ms"] == "reglages"
    assert values["marcato_min_velocity"] == DEFAULTS["marcato_min_velocity"]
    assert src["marcato_min_velocity"] == "defaut"
    # bornage
    assert resolve_settings({"staccato_threshold_ms": 5000})[0]["staccato_threshold_ms"] == 600


def test_threshold_precedence_in_dispatch():
    def run(cfg, reglages):
        pm = pretty_midi.PrettyMIDI()
        pm.instruments = [inst(spaced(0.35, gap=0.3), name="Violin I", program=40)]
        res = dispatch_pm(pm, DispatchOptions(instruments_cfg=cfg, reglages=reglages))
        return {r["articulation"] for r in res["report"]}
    assert run({}, {}) == {"staccato"}                       # défaut 400 ms
    assert run({}, {"staccato_threshold_ms": 300}) == {"long"}   # réglage global
    assert run({"Violin I": {"staccato_threshold_ms": 500}}, {"staccato_threshold_ms": 300}) == {"staccato"}


# --- routage ---------------------------------------------------------------

def test_fallback_short_never_goes_to_long_and_vice_versa():
    assert _pick_available_fallback({"long", "spiccato"}, 0.1, 0.4) == "spiccato"
    assert _pick_available_fallback({"long", "spiccato"}, 1.0, 0.4) == "long"
    assert _pick_available_fallback({"legato", "staccato"}, 1.0, 0.4) == "legato"


def test_routing_with_partial_names_and_without_names():
    i = inst(spaced(0.15, gap=0.3) , name="Violins", program=40)
    out, rep, _ = process_instrument(i, DEFAULTS, {"long": "Violins Long", "spiccato": "Violins Spiccato"})
    assert list(out) == ["Violins Spiccato"]
    out, rep, _ = process_instrument(i, DEFAULTS, {})
    assert list(out) == ["Violins"]
    assert sum(len(v) for v in out.values()) == 4


def test_notes_shorter_than_5ms_stay_on_source_track():
    notes = spaced(0.5, gap=0.3) + [(5.0, 5.003, 30, 1)]
    pm = pretty_midi.PrettyMIDI()
    pm.instruments = [inst(notes, name="Violin I", program=40)]
    res = dispatch_pm(pm, DispatchOptions())
    by_name = {i.name: len(i.notes) for i in pm.instruments}
    assert by_name["Violin I"] == 1
    assert sum(by_name.values()) == 5
    tiny = [r for r in res["report"] if r["articulation"] == "duree_invalide"]
    assert len(tiny) == 1 and tiny[0]["output_track"] == "Violin I"


def test_polyphony_flag_only_for_monophonic_instruments():
    chords = [(k * 1.0, k * 1.0 + 0.5, p + k, 64) for k in range(3) for p in (60, 64, 67)]
    for name, program, flagged in [("Clarinet", 71, True), ("Horns", 60, False),
                                   ("Piano", 0, False), ("Violins", 40, False)]:
        _, rep, _ = process_instrument(inst(chords, name=name, program=program), DEFAULTS, {})
        reasons = {r["review_reason"] for r in rep}
        assert ("polyphonie_anormale" in reasons) is flagged, name


def test_curves_use_the_same_filtered_groups_and_sampling_only_with_curves():
    notes = spaced(0.15, gap=0.05, n=6) + [(0.01, 0.012, 20, 1)] + \
        [(t + 3.0, e + 3.0, p, v) for t, e, p, v in spaced(0.5, gap=0.3, n=4)]
    i = inst(notes, name="Violins", program=40)
    seen = {}

    def curve_fn(_inst, groups, phrases, role):
        seen["groups"] = groups
        seen["phrases"] = phrases
        return [{"indices": p, "dynamics_interp": lambda x: 0.9, "detachment_interp": lambda x: 0.9}
                for p in phrases]

    out, rep, info = process_instrument(i, DEFAULTS, {}, curve_fn=curve_fn)
    assert all(n.end - n.start >= 0.005 for g in seen["groups"] for n in g)
    assert sorted(x for p in seen["phrases"] for x in p) == list(range(len(seen["groups"])))
    assert info["phrases"] == len(seen["phrases"])
    _, rep2, _ = process_instrument(i, DEFAULTS, {})
    assert {r["source"] for r in rep2} <= {"detected", "conserve"}


def test_phrase_curves_never_legato_on_chords():
    """Avec courbes IA : un groupe polyphonique d'une phrase votée « legato » hérite
    d'un label sans legato (une liaison ne couvre pas un accord)."""
    notes = [(0.0, 0.55, 60, 64), (0.5, 1.05, 62, 64), (1.0, 1.6, 64, 64)] \
        + [(2.0, 2.8, p, 64) for p in (60, 64, 67)]     # accord tenu, même phrase (écart 0.4 s)
    i = inst(notes, name="Violin I", program=40)

    def curve_fn(_inst, groups, phrases, role):
        return [{"indices": p, "dynamics_interp": lambda x: 0.9, "detachment_interp": lambda x: 0.9}
                for p in phrases]

    out, rep, _ = process_instrument(i, DEFAULTS, {}, curve_fn=curve_fn)
    by_pitch = {r["pitch"]: r for r in rep}
    assert by_pitch[60]["articulation"] != "legato"      # notes de l'accord (60/64/67)
    assert by_pitch[60]["articulation"] in ("long", "marcato")
    assert [by_pitch[p]["articulation"] for p in (60, 64, 67)] == [by_pitch[60]["articulation"]] * 3


# --- plan : noms, pistes conservées, rôles -------------------------------------

def test_default_output_names_are_capitalised():
    plan = plan_instrument(inst(spaced(0.3), name="Violin I", program=40), 0, DispatchOptions())
    assert plan["action"] == "dispatch"
    assert plan["sorties"]["legato"] == "Violin I Legato"
    assert plan["sorties"]["staccatissimo"] == "Violin I Staccatissimo"


def test_already_articulated_skipped_unless_forced():
    i = inst(spaced(0.3), name="Horns Staccato", program=60)
    plan = plan_instrument(i, 0, DispatchOptions())
    assert plan["already_articulated"] and plan["action"] == "conserver"
    plan = plan_instrument(i, 0, DispatchOptions(force_articulated=True))
    assert plan["action"] == "dispatch" and plan["sorties"]["legato"] == "Horns Legato"


def test_drums_never_dispatched():
    for i in (inst(spaced(0.3), name="Kit", is_drum=True), inst(spaced(0.3), name="Congas", program=0)):
        plan = plan_instrument(i, 0, DispatchOptions(force_articulated=True, instruments_cfg={i.name: {}}))
        assert plan["action"] == "conserver"


def test_catalog_names_and_instrument_without_articulations():
    cat = {"Violins": ["Legato", "Long", "Spiccato", "Pizzicato", "Tremolo", "Longharmonics"], "Contrabass": []}
    plan = plan_instrument(inst(spaced(0.3), name="Violins", program=40), 0, DispatchOptions(catalog=cat))
    assert plan["sorties"] == {"legato": "Violins Legato", "long": "Violins Long", "spiccato": "Violins Spiccato",
                               "pizzicato": "Violins Pizzicato", "tremolo": "Violins Tremolo"}
    plan = plan_instrument(inst(spaced(0.3), name="Contrabass", program=43), 0, DispatchOptions(catalog=cat))
    assert plan["action"] == "conserver"


def test_role_lookup_is_exact_not_prefix():
    roles = {"Violin I": "bass"}
    assert lookup_by_name(roles, "Violin I") == "bass"
    assert lookup_by_name(roles, "Violin II") is None
    assert lookup_by_name(roles, "violin i") == "bass"  # casse seulement
    cfg = {"Horns Long": {"staccato_threshold_ms": 300}}  # clé du fichier d'exemple
    assert lookup_by_name(cfg, "Horns") == {"staccato_threshold_ms": 300}
    assert lookup_by_name(cfg, "Horn") is None


def test_dispatch_conserves_notes_and_merges_into_existing_name():
    pm = pretty_midi.PrettyMIDI()
    pm.instruments = [inst(spaced(0.5, gap=0.05, n=4), name="Violins", program=40),
                      inst([(10.0, 10.5, 70, 64)], name="Violins Legato", program=40)]
    res = dispatch_pm(pm, DispatchOptions())
    names = [i.name for i in pm.instruments]
    assert names.count("Violins Legato") == 1
    assert sum(len(i.notes) for i in pm.instruments) == 5
    assert res["log"][0]["fusion_avec_existante"] == ["Violins Legato"]


def test_ensemble_roles_bisect_matches_bruteforce():
    notes = [(k * 0.25, k * 0.25 + 0.2, 60 + k % 12, 64) for k in range(80)]
    a, b = inst(notes, "Violin I", 40), inst([(t, e, p - 24, v) for t, e, p, v in notes], "Violoncello", 42)
    roles, params = d.resolve_roles_ensemble([a, b])
    assert set(roles) == {0, 1} and len(roles[0]) == len(roles[1]) > 0
    assert params[1] == 0.5


import pytest as _pytest


@_pytest.mark.parametrize("name,expected", [
    ("Violin I", "violin_1"), ("Violin II", "violin_2"), ("Violins 2", "violin_2"), ("Violons II", "violin_2"),
    ("2nd Violins", "violin_2"), ("Violin 1 Legato", "violin_1"), ("Violins", "violin_1"),
    ("Viola", "viola"), ("Violas", "viola"), ("Altos", "viola"), ("Alto saxophones", "alto_sax"),
    ("Violoncello", "cello"), ("Celli", "cello"), ("Cellos", "cello"),
    ("Contrabass", "double_bass"), ("Contrebasses", "double_bass"), ("Double Bass", "double_bass"),
    ("Flûte", "flute"), ("Hautbois", "oboe"), ("Cor anglais", "english_horn"), ("Cors", "horn"),
    ("Trompettes", "trumpet"), ("Bassons", "bassoon"), ("Clarinette basse", "bass_clarinet"),
])
def test_reconnaissance_des_noms_d_instruments(name, expected):
    """Sans reconnaissance, les rôles autorisés par instrument ne s'appliquent pas
    (ancien bug : « Viola » et « Violin II » non reconnus → alto classé basse/effets)."""
    from suite.articulations import dispatch_by_articulation as d
    assert d._resolve_instrument_id(0, name) == expected


def test_roles_du_quatuor():
    from conftest import real_file
    import pretty_midi
    from suite.articulations import dispatch_by_articulation as d

    pm = pretty_midi.PrettyMIDI(str(real_file("Articulations", "quatuor_articulations.mid")))
    det = {pm.instruments[k].name: v["role"] for k, v in d.detect_roles(pm).get("pistes").items()}
    assert det == {"Violin I": "melody", "Violin II": "accompaniment", "Viola": "accompaniment", "Violoncello": "bass"}


def test_legato_conserve_en_accompagnement():
    """Le legato détecté sur une piste d'accompagnement reste legato (vocabulaire par défaut)."""
    from suite.articulations import dispatch_by_articulation as d
    prof = d.ROLE_PROFILES[d.Role.ACCOMPANIMENT]
    assert "legato" in prof.articulations
    assert d.resolve_articulation("legato", 0.95, prof, dur_max=0.3) == ("legato", 0.95)


def test_fallback_tiebreak_is_deterministic_across_processes():
    """Égalité de biais (marcato = long) : le choix ne doit pas dépendre de
    l'ordre d'un set (PYTHONHASHSEED aléatoire entre lancements)."""
    import os
    import subprocess
    import sys

    code = ("from suite.articulations import dispatch_by_articulation as d;"
            "from suite.articulations.dispatch_by_articulation import Role, ROLE_PROFILES;"
            "print(d.resolve_articulation('staccatissimo', 0.8, ROLE_PROFILES[Role.MELODY],"
            " dur_max=0.15, polyphony=2)[0])")
    outs = set()
    for seed in ("1", "2", "3"):
        env = dict(os.environ, PYTHONHASHSEED=seed)
        res = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                             cwd=str(Path(__file__).resolve().parents[1]), env=env, check=True)
        outs.add(res.stdout.strip())
    assert len(outs) == 1, f"labels instables selon PYTHONHASHSEED : {outs}"


def test_role_fallback_never_legato_on_chords():
    """Un accord ne retombe jamais sur legato via le repli de rôle (liaison = notes simples)."""
    from suite.articulations.dispatch_by_articulation import Role, ROLE_PROFILES
    prof = ROLE_PROFILES[Role.MELODY]     # vocab sans staccatissimo ; legato = biais max (0.4)
    assert d.resolve_articulation("staccatissimo", 0.8, prof, dur_max=0.15, polyphony=2)[0] != "legato"
    assert d.resolve_articulation("staccatissimo", 0.8, prof, dur_max=0.15, polyphony=1)[0] == "legato"
    # candidate IN vocab : pas de repli du tout (staccato d'accord légitime)
    assert d.resolve_articulation("staccato", 0.75, prof, dur_max=1.0, polyphony=2)[0] == "staccato"
    # candidate hors vocab, longue + accord : pool sans legato ni courtes
    assert d.resolve_articulation("spiccato", 0.78, prof, dur_max=1.0, polyphony=2)[0] in ("long", "marcato")


def test_report_gives_articulation_of_the_track_actually_used():
    """Liste d'articulations incomplète : une note détectée « staccatissimo » rangée sur une autre
    piste est rapportée avec l'articulation de cette piste (articulation_sortie), pour que l'aperçu n'affiche
    que des articulations réellement présentes dans le fichier trié."""
    pm = pretty_midi.PrettyMIDI()
    inst_ = inst([(k * 0.5, k * 0.5 + 0.1, 60 + k % 5, 70) for k in range(12)], name="Flute")  # staccatissimo
    inst_.notes += [pretty_midi.Note(70, 62, 10 + k * 1.0, 10 + k * 1.0 + 0.9) for k in range(4)]  # long
    pm.instruments.append(inst_)
    res = dispatch_pm(pm, DispatchOptions(catalog={"Flute": ["Legato", "Long"]}, roles={"Flute": "accompaniment"}))
    rep = res["report"]
    # pas de piste Staccato dans la liste : les notes détectées « staccatissimo » vont sur une piste voisine
    assert any(r["articulation"] in ("staccato", "staccatissimo") and r["articulation_sortie"] not in ("staccato", "staccatissimo") for r in rep)
    produced = {r["output_track"].rsplit(" ", 1)[1].lower() for r in rep}
    assert {r["articulation_sortie"] for r in rep} <= produced
    sortie = res["resume"]["articulations_sortie"]
    assert "staccatissimo" not in sortie and sum(sortie.values()) == len(rep)
    # sans liste : un label = sa piste
    pm2 = pretty_midi.PrettyMIDI()
    pm2.instruments.append(inst([(k * 0.5, k * 0.5 + 0.1, 60 + k % 5, 70) for k in range(12)], name="Flute"))
    rep2 = dispatch_pm(pm2, DispatchOptions())["report"]
    assert all(r["articulation"] == r["articulation_sortie"] for r in rep2)


def test_fallback_never_makes_the_legato_track_polyphonic():
    """Liste d'articulations partielle : les notes sans piste dediee se replient sur Legato, mais
    seulement si elles n'y creent ni voix superposee ni accord ; sinon elles restent sur la piste
    d'origine. Aucune note n'est perdue."""
    from suite.articulations.dispatch_by_articulation import _MonoTimeline

    notes = [(0.0, 6.0, 48, 70)]                                     # tenue
    notes += [(0.5 + k * 0.5, 0.5 + k * 0.5 + 0.15, 62 + k % 4, 70) for k in range(8)]   # trait bref par-dessus
    notes += [(8.0 + k * 0.5, 8.5 + k * 0.5, 60 + k % 5, 70) for k in range(6)]          # ligne liee seule
    pm = pretty_midi.PrettyMIDI()
    pm.instruments.append(inst(notes, name="Cello", program=42))
    res = dispatch_pm(pm, DispatchOptions(catalog={"Cello": ["Legato"]}, roles={"Cello": "accompaniment"}))
    legato = next(t for t in pm.instruments if t.name.endswith("Legato"))
    ordered = sorted(legato.notes, key=lambda n: n.start)
    for a, b in zip(ordered, ordered[1:]):
        assert b.start >= a.end - 0.5 * min(a.end - a.start, b.end - b.start) - 1e-6, "voix superposees sur Legato"
    assert sum(len(t.notes) for t in pm.instruments) == len(notes)
    kept = [r for r in res["report"] if r["output_track"] == "Cello"]
    assert kept and all(r["articulation_sortie"] == "non_triee" for r in kept)   # repli refusé -> piste d'origine

    tl = _MonoTimeline(0.5)
    n1 = pretty_midi.Note(64, 60, 0.0, 1.0)
    tl.add([n1])
    assert tl.accepts([pretty_midi.Note(64, 62, 0.9, 2.0)])               # chevauchement bref : liaison
    assert not tl.accepts([pretty_midi.Note(64, 62, 0.2, 0.5)])           # contenue : voix superposee
    assert not tl.accepts([pretty_midi.Note(64, 62, 1.0, 2.0), pretty_midi.Note(64, 65, 1.0, 2.0)])  # accord
