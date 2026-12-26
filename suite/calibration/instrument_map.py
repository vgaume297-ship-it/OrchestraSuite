"""Table de correspondance : nom de fichier → clé de weights.json.

Le libellé nettoyé d'un fichier (« Alto saxophones Legato », « Horns
Staccatissimo »…) ne correspond à aucune clé de weights.json (« trumpet »,
« horn », « clarinet »…). Ce module fournit la correspondance explicite, avec
un poids par défaut assumé (1.0, missing_instruments) pour tout nom non
reconnu.

Politique : rien n'est deviné. Un motif non reconnu reste « neutre — hors
table » et l'UI l'affiche ; il n'est jamais rattaché à une clé « proche ».

Chaque règle porte des **exemples** : le test d'accessibilité vérifie que
chaque alternative de chaque motif est réellement atteinte par au moins un
exemple (aucun motif masqué par une règle précédente — « code mort »).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import List, Optional, Tuple

FAMILY_TABLE = "table"          # korsakov_forte / korsakov_piano
FAMILY_SPECIAL = "special"      # korsakov_special_cases (estimate)
FAMILY_NEUTRAL = "neutral"      # missing_instruments (défaut 1.0)


@dataclass(frozen=True)
class Rule:
    """Motif (minuscules, sans accent) → clé weights.json (None = neutre)."""

    pattern: str
    key: Optional[str]
    label: str
    examples: Tuple[str, ...]


# --------------------------------------------------------------------------
# 0. Exclusions testées AVANT tout le reste : noms qui contiennent un mot de
#    la table mais désignent un autre instrument. Résultat neutre.
EXCLUDE_RULES: List[Rule] = [
    # Piano électrique / Rhodes / Wurlitzer : ce n'est pas le piano
    # d'orchestre de Koechlin (piano_orchestral = 0.2) — neutre.
    Rule(r"\belectric\s+pianos?\b|\be\s*pianos?\b|\bpianos?\s+electriques?\b"
         r"|\brhodes\b|\bwurlitzers?\b|\bwurli\b",
         None, "piano électrique",
         ("Electric Piano", "E-Piano", "EPiano", "Piano électrique", "Rhodes", "Wurlitzer", "Wurli")),
]

# --------------------------------------------------------------------------
# 1. Table Korsakov forte/piano (cordes, bois, cuivres classiques).
TABLE_RULES: List[Rule] = [
    # AVANT le motif cuivres : « cor anglais » = hautbois anglais, sinon
    # « cor » tombait sur horn (0.5) au lieu de oboe (0.25).
    Rule(r"\bcor\s+anglais\b|\benglish\s+horns?\b", "oboe", "bois — hautbois anglais",
         ("Cor anglais", "English Horn")),
    # AVANT « horns » : baryton de cuivre / euphonium / saxhorn / althorn ne
    # sont PAS des cors d'harmonie. « (baritone|baryton) sax » est exclu.
    Rule(r"\b(?:baritone|baryton)s?\b(?!\s*sax)|\b(?:alto|alt|tenor)\s*horns?\b|\baltorns?\b"
         r"|\beuphoniums?\b|\bsaxhorns?\b",
         "tuba", "cuivre — tuba / euphonium",
         ("Baritone Horn", "Baryton", "Alto horn", "Althorn", "Tenor Horn", "Tenorhorn", "Altorn",
          "Euphonium", "Saxhorn basse")),
    # bugle / flugelhorn = famille trompette (AVANT « horns »).
    Rule(r"\bflugel\s*horns?\b|\bbugles?\b", "trumpet", "cuivre — bugle (≈ trompette)",
         ("Flugelhorn", "Flügelhorn", "Flugel Horn", "Bugle")),
    Rule(r"\bfrench\s+horns?\b|\bhorns?\b|\bcors?\b|\bcorni\b|\bhorner\b|\bhns?\d*\b",
         "horn", "cuivre — cor",
         ("French Horns", "Horns", "Cor", "Cors", "Corni", "Hörner", "Hn", "Hns", "Hn1")),
    Rule(r"\bcornets?\b", "trumpet", "cuivre — cornet (≈ trompette)",
         ("Cornet", "Cornet a pistons")),
    Rule(r"\btrumpets?\b|\btrompettes?\b|\btrompeten?\b|\btrombe\b|\b(?:trp|tpt)s?\d*\b",
         "trumpet", "cuivre — trompette",
         ("Trumpets", "Trompettes", "Trompete", "Trompeten", "Trombe", "Trp", "Tpt", "Tpt2")),
    Rule(r"\btrombones?\b|\btromboni\b|\bposaunen?\b|\btbns?\d*\b",
         "trombone", "cuivre — trombone",
         ("Trombones", "Tromboni", "Posaune", "Posaunen", "Tbn", "Tbns")),
    Rule(r"\btubas?\b|\btuben\b|\bcontretubas?\b|\bcontrabass\s+tubas?\b|\bdouble\s+bass\s+tubas?\b"
         r"|\bcimbassos?\b|\bsousaphones?\b",
         "tuba", "cuivre — tuba",
         ("Tuba", "Tuben", "Contretuba", "Contrabass Tuba", "Double Bass Tuba", "Cimbasso",
          "Sousaphone")),
    Rule(r"\bclarinets?\b|\bclarinettes?\b|\bclarinetti\b|\bklarinetten?\b|\bcls?\d*\b",
         "clarinet", "bois — clarinette",
         ("Clarinet", "Clarinette", "Clarinetti", "Klarinette", "Cl", "Cl2")),
    Rule(r"\boboes?\b|\boboen\b|\boboi\b|\bhautbois\b|\bobs?\d*\b",
         "oboe", "bois — hautbois",
         ("Oboe", "Oboen", "Oboi", "Hautbois", "Ob", "Ob1")),
    # piccolo = une flûte (Korsakov ne le distingue pas)
    Rule(r"\bflutes?\b|\bpiccolos?\b|\bfloten?\b|\bflauti?\b|\bflauto\b|\bfls?\d*\b",
         "flute", "bois — flûte",
         ("Flute", "Piccolo", "Flöte", "Flöten", "Flauti", "Flauto", "Fl", "Fl1")),
    Rule(r"\bbassoons?\b|\bbassons?\b|\bcontrabassoons?\b|\bcontrebassons?\b"
         r"|\b(?:kontra)?fagott(?:e|i|o)?\b|\bbsns?\d*\b",
         "bassoon", "bois — basson",
         ("Bassoon", "Basson", "Contrabassoon", "Contrebasson", "Fagott", "Kontrafagott", "Fagotti",
          "Bsn")),
    # « Alto saxophones » n'est pas un alto de pupitre (lookahead) — « Altos »
    # seul, si, c'est une section de cordes.
    Rule(r"\bviolins?\b|\bviolinen?\b|\bviolons?\b|\bviolas?\b|\bcellis?\b|\bcellos?\b"
         r"|\bvioloncell(?:o|os|i|e|es)\b|\bcontrabass(?:es)?\b|\bcontrebasses?\b"
         r"|\bdouble\s+bass(?:es)?\b|\bkontrabass(?:e)?\b|\bstrings?\b|\bcordes?\b"
         r"|\baltos?\b(?!\s*sax)|\bgeigen?\b|\bbratschen?\b|\b(?:vln|vla|vcl|vc|cb)s?\d*\b",
         "strings_section_full", "cordes — pupitre complet",
         ("Violins", "Violine", "Violons", "Viola", "Celli", "Cello", "Violoncello", "Violoncelli",
          "Violoncelles", "Contrabass", "Contrebasses", "Double Bass", "Kontrabässe", "Strings",
          "Cordes", "Altos", "Geigen", "Bratsche", "Vln", "Vln1", "Vla", "Vc", "Vcl", "Cb")),
]

# --------------------------------------------------------------------------
# 2. Cas particuliers (korsakov_special_cases) — poids estimés, testés AVANT
#    la table (« Violins Pizzicato » n'est pas un pupitre de cordes normal).
SPECIAL_RULES: List[Rule] = [
    Rule(r"\bpizzicato\b|\bpizz\b", "strings_pizzicato", "cordes — pizzicato (estimé)",
         ("Violins Pizzicato", "Celli pizz")),
    Rule(r"\bcol\s+legno\b", "strings_col_legno", "cordes — col legno (estimé)",
         ("Violin Col legno",)),
    Rule(r"\bglock(?:s|en|enspiel|enspiele)?\b", "glockenspiel", "percussion — glockenspiel (estimé)",
         ("Glockenspiel", "Glock", "Glocken")),
    Rule(r"\bxylophones?\b|\bxylo\b", "xylophone", "percussion — xylophone (estimé)",
         ("Xylophone", "Xylo")),
    # cowbell AVANT cloches : « Cow Bell » n'est pas une cloche.
    Rule(r"\bcow\s?bells?\b", "cowbell", "percussions latines — cowbell (estimé)",
         ("Cowbell", "Cow Bell")),
    Rule(r"\bbells?\b|\bcloches?\b", "bells", "percussion — cloches (estimé)",
         ("Bells", "Cloches")),
    # Timpani d'orchestre : seulement si le nom le dit (timpani, pauken,
    # timbales d'orchestre). AVANT les timbales latines.
    Rule(r"\btimpani\b|\btympani\b|\btimpano\b|\bpauken?\b|\btimbales?\s+d\s*orchestre\b",
         "timpani", "percussion — timpani (estimé)",
         ("Timpani", "Tympani", "Timpano", "Pauken", "Timbales d'orchestre")),
    # Un qualificatif explicite distingue les timbales latines.
    Rule(r"\btimbalitos?\b"
         r"|\btimbales?\s+(?:lat\w*|cubain\w*|cuba\w*|afro\w*|salsas?)\b"
         r"|\b(?:lat\w*|cubain\w*|afros?|salsas?)\s+timbales?\b",
         "timbales_latines", "percussions latines — timbales (estimé)",
         ("Timbales Latin", "Timbales Latines", "Latin Timbales", "Timbales (Latin)",
          "Timbales Cubaines", "Latino Timbales", "Timbales Afro", "Afro Timbales",
          "Timbales Salsa", "Salsa Timbales", "Timbalitos", "Timbalito")),
    # Le nom seul désigne les timbales d’orchestre.
    Rule(r"\btimbales?\b", "timpani", "percussion — timbales (rattachées aux timpani, estimé)",
         ("Timbales", "Timbale")),
    Rule(r"\bcelestas?\b", "celesta", "clavier — célesta (estimé)", ("Celesta",)),
    # vibraphone APRÈS célesta, AVANT cloches : « Vibes » désigne le vibraphone
    # dans les noms de fichiers (et cloches ≥ cymbales portent leur propre règle).
    Rule(r"\bvibraphones?\b|\bvibes?\b|\bvibras?\b", "vibraphone",
         "percussion — vibraphone (estimé)", ("Vibraphone", "Vibes", "Vibra")),
    Rule(r"\bsoft\s+piano\b|\bpiano\s+soft\b", "piano_soft", "clavier — piano doux (estimé)",
         ("Soft Piano", "Piano Soft")),
    # Koechlin, Traité de l'orchestration, Vol. 1 — citations dans weights.json.
    Rule(r"\b(?:baryton|baritone|basse|bass)\s+sax|\bsax\s+(?:baryton|baritone|basse|bass)\b",
         "saxophone_baryton_basse", "sax — baryton/basse (estimé)",
         ("Baryton saxophone", "Sax Baritone")),
    Rule(r"\b(?:alto|tenor|alt)\s+sax|\bsax\s+(?:alto|tenor)\b",
         "saxophone_alto_tenor", "sax — alto/ténor (estimé)",
         ("Alto saxophones", "Sax Tenor")),
    # soprano explicite seulement — « Sax » seul reste neutre.
    Rule(r"\b(?:soprano|sopranino)s?\s+sax|\bsax\s+(?:sopranos?|sopraninos?)\b"
         r"|\bsaxophones?\s+sopranos?\b",
         "saxophone_soprano", "sax — soprano (estimé)",
         ("Soprano Saxophone", "Sax Soprano", "Saxophone soprano")),
    Rule(r"\bpianos?\b", "piano_orchestral", "clavier — piano d'orchestre (estimé)",
         ("Piano", "Pianos")),
    Rule(r"\bharpes?\b|\bharps?\b|\bharfen?\b", "harp", "cordes — harpe (estimé)",
         ("Harpe", "Harp", "Harfe")),
    Rule(r"\borgues?\b|\borgans?\b|\borgeln?\b", "organ", "orgue — estimation (analogie)",
         ("Orgue", "Pump Organ", "Orgel")),
    # SYSTÈME VOCAL : formations qualifiées AVANT le chœur mixte non qualifié.
    Rule(r"\bchoirs?\s+(?:female|women)\b|\bwom[ae]n(?:\s*s)?\s+choirs?\b|\bchoeurs?\s+de\s+femmes\b",
         "choir_female", "chœur — femmes (analogie)",
         ("Choir female", "Women's Choir", "Chœur de femmes")),
    Rule(r"\bchoirs?\s+(?:male|men)\b|\bmen(?:\s*s)?\s+choirs?\b|\bchoeurs?\s+d\s+hommes\b",
         "choir_male", "chœur — d'hommes (analogie)",
         ("Choir Male Bass", "Men's Choir", "Chœur d'hommes")),
    Rule(r"\bchoeurs?\b|\bchoirs?\b|\bchorus\b|\bchorale\b|\bchor\b",
         "choir_mixed", "chœur — mixte (analogie)",
         ("Choeurs", "Choir", "Chorus", "Chorale", "Chor")),
    # voix APRÈS chœur : « Choir Voices » est un chœur.
    Rule(r"\bvoix\b|\bvoices?\b|\bvocals?\b", "voice_solo", "voix — soliste (analogie)",
         ("Voix", "Voices", "Vocals")),
    # crotales AVANT cymbales : le motif plus spécifique passe en premier.
    Rule(r"\bcrotales?\b|\bcymbales?\s+antiques?\b|\bantique\s+cymbals?\b",
         "crotales_cymbales_antiques", "percussion — crotales (estimé)",
         ("Crotales", "Cymbales antiques", "Antique Cymbals")),
    Rule(r"\bcymbales?\b|\bcymbals?\b", "cymbals", "percussion — cymbales (estimé)",
         ("Cymbales", "Cymbals")),
    Rule(r"\bgongs?\b", "gong", "percussion — gong (estimé)", ("Gong",)),
    Rule(r"\btamtams?\b|\btam\s+tams?\b", "tam_tam", "percussion — tam-tam (estimé)",
         ("Tamtam", "Tam-tam")),
    Rule(r"\bbass\s+drums?\b|\bbassdrums?\b|\bgrosses?\s+caisses?\b",
         "bass_drum", "percussion — grosse caisse (estimé)",
         ("Bass Drum", "Bassdrum", "Grosse caisse")),
    Rule(r"\btriangles?\b", "triangle", "percussion — triangle (estimé)", ("Triangle",)),
    # tambourin AVANT tambour militaire.
    Rule(r"\btambourines?\b|\btambourin\b|\btambours?\s+de\s+basque\b",
         "tambourine", "percussion — tambourin (estimé)",
         ("Tambourine", "Tambourin", "Tambour de basque")),
    Rule(r"\btambours?\b|\bmilitary\s+drums?\b|\bwar\s+drums?\b",
         "tambour_militaire", "percussion — tambour militaire (estimé)",
         ("Tambour", "Military Drum", "War Drums")),
    Rule(r"\bcastagnettes?\b|\bcastanets?\b", "castagnettes", "percussion — castagnettes (estimé)",
         ("Castagnettes", "Castanets")),
    Rule(r"\bwood\s+blocks?\b|\bwoodblocks?\b", "wood_block", "percussion — wood-block (estimé)",
         ("Wood Block", "Woodblock")),
    Rule(r"\bmarimbas?\b", "marimba", "percussion — marimba (estimé)", ("Marimba",)),
    Rule(r"\bfouets?\b|\bwhips?\b", "fouet", "percussion — fouet (estimé)", ("Fouet", "Whip")),
    Rule(r"\bguitares?\s+classiques?\b|\bclassical\s+guitars?\b",
         "guitar_classique_soliste", "guitare — classique (analogie)",
         ("Guitare classique", "Classical Guitar")),
    # Archtop / guitare amplifiée : le QUALIFIANT est obligatoire.
    Rule(r"\barchtop\b|\bguitare?s?\s+electriques?\b|\belectric\s+guitars?\b"
         r"|\bjazz\s+guitars?\b|\bamplified\s+guitars?\b",
         "guitar_archtop_amplifiee", "guitare — archtop/amplifiée (estimé)",
         ("Archtop guitar", "Guitare electrique", "Electric Guitar", "Jazz Guitar",
          "Amplified Guitar")),
    Rule(r"\bmandolines?\b|\bmandolins?\b", "mandoline", "cordes — mandoline (estimé)",
         ("Mandoline", "Mandolin")),
    Rule(r"\bcaisses?\s+claires?\b|\bsnare\s*drums?\b|\bsnares?\b|\bside\s+drums?\b",
         "caisse_claire", "percussion — caisse claire (estimé)",
         ("Caisse claire", "Snare Drum", "Snaredrum", "Snare", "Side Drum")),
    Rule(r"\btom\s*toms?\b|\btoms?\b", "toms", "percussion — toms (estimé)",
         ("Tom-Toms", "Tomtom", "Toms")),
    Rule(r"\bclaves?\b", "claves", "percussions latines — claves (estimé)", ("Claves",)),
    Rule(r"\bcongas?\b", "congas", "percussions latines — congas (estimé)", ("Congas",)),
    Rule(r"\bbongos?\b", "bongos", "percussions latines — bongos (estimé)", ("Bongos",)),
    Rule(r"\bguiros?\b", "guiro", "percussions latines — güiro (estimé)", ("Güiro", "Guiro")),
    Rule(r"\bmaracas?\b", "maracas", "percussions latines — maracas (estimé)", ("Maracas",)),
    Rule(r"\bjawbones?\b", "jawbone", "percussions latines — jawbone (estimé)", ("Jawbone",)),
    Rule(r"\btemple\s+blocks?\b", "temple_blocks", "percussions latines — temple blocks (estimé)",
         ("Temple Blocks",)),
]

# --------------------------------------------------------------------------
# 3. Familles hors table : affichées comme telles, poids neutre 1.0 assumé.
NEUTRAL_RULES: List[Rule] = [
    Rule(r"\bsaxophones?\b|\bsax\b|\bsaxes\b", None, "saxophone", ("Sax", "Saxophones", "Saxes")),
    # basse AVANT guitare : « Bass Guitar » est une basse.
    Rule(r"\bbass\b|\bbasses\b|\bbasse\b", None, "basse", ("Bass", "Basses", "Basse")),
    Rule(r"\bguitare?s?\b", None, "guitare", ("Guitars", "Guitare")),
    # sections mixtes d'orchestre — Korsakov n'a pas de ratio pour elles
    Rule(r"\bbois\b|\bwoodwinds?\b", None, "bois", ("Bois", "Woodwinds")),
    Rule(r"\bcuivres?\b|\bbrass\b", None, "cuivre", ("Cuivres", "Brass")),
    Rule(r"\bclaviers?\b|\bkeys\b|\bkeyboards?\b", None, "piano / clavier",
         ("Claviers", "Keys", "Keyboard")),
    Rule(r"\blatin\s+(?:instruments?|percussions?)\b", None, "percussions latines",
         ("Latin Instruments", "Latin Percussion")),
    Rule(r"\bpercussions?\b|\btenor\s*drums?\b|\bdrums?\b|\bbatterie\b", None, "percussion",
         ("Percussion", "Tenordrum", "Tenor Drum", "Drums", "Batterie")),
    Rule(r"\btrap\b", None, "trap", ("Trap Group",)),
    Rule(r"\belectronic\b|\belectronique\b|\bsynths?\b|\bpads?\b", None, "électronique",
         ("Electronic", "Électronique", "Synth", "Pad")),
]

ALL_RULE_GROUPS = (
    ("exclude", EXCLUDE_RULES),
    ("special", SPECIAL_RULES),
    ("table", TABLE_RULES),
    ("neutral", NEUTRAL_RULES),
)

_COMPILED = {id(rule): re.compile(rule.pattern) for _, rules in ALL_RULE_GROUPS for rule in rules}


@dataclass(frozen=True)
class Match:
    """Résultat de la correspondance nom → clé de table."""

    key: Optional[str]       # clé dans weights.json, ou None (neutre)
    family: str              # table | special | neutral
    matched: str             # texte réellement matché ("—" si aucun)
    label: str               # libellé affichable
    reason: str              # phrase courte pour l'UI / le rapport
    rule: Optional[Rule] = None


def normalize(name) -> str:
    """Libellé en minuscules, sans accent, ponctuation réduite à des espaces.

    NFKD puis suppression des diacritiques : « Güiro » (NFC ou NFD) → « guiro ».
    """
    s = str(name).lower()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = s.replace("œ", "oe").replace("æ", "ae")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def first_rule(rules: List[Rule], text: str):
    """(règle, match) de la première règle dont le motif trouve ``text``."""
    for rule in rules:
        m = _COMPILED[id(rule)].search(text)
        if m:
            return rule, m
    return None, None


def match_instrument(name) -> Match:
    """Nom de fichier → Match (clé table, famille, libellé, raison).

    Ordre de résolution :
      0. exclusions (piano électrique…) → neutre ;
      1. cas spéciaux (poids estimés) — ils priment sur la table ;
      2. table forte/piano (cordes, bois, cuivres classiques) ;
      3. familles hors table (sax, guitare, basse…) ;
      4. défaut : poids neutre 1.0, affiché comme tel.
    """
    text = normalize(name)

    rule, m = first_rule(EXCLUDE_RULES, text)
    if rule:
        return Match(None, FAMILY_NEUTRAL, m.group(0), f"{rule.label} — hors table",
                     "pas de ratio Korsakov/Lange → poids neutre 1.0", rule)

    rule, m = first_rule(SPECIAL_RULES, text)
    if rule:
        return Match(rule.key, FAMILY_SPECIAL, m.group(0), rule.label,
                     "poids estimé — à ajuster à l'oreille", rule)

    rule, m = first_rule(TABLE_RULES, text)
    if rule:
        return Match(rule.key, FAMILY_TABLE, m.group(0), rule.label, "table Korsakov", rule)

    rule, m = first_rule(NEUTRAL_RULES, text)
    if rule:
        return Match(None, FAMILY_NEUTRAL, m.group(0), f"{rule.label} — hors table",
                     "pas de ratio Korsakov/Lange → poids neutre 1.0", rule)

    return Match(None, FAMILY_NEUTRAL, "—", "non reconnu — hors table",
                 "aucun motif correspondant → poids neutre 1.0", None)


def split_alternatives(pattern: str) -> List[str]:
    """Découpe un motif sur ses ``|`` de premier niveau (hors groupes et classes)."""
    parts, depth, in_class, escaped, start = [], 0, False, False, 0
    for i, c in enumerate(pattern):
        if escaped:
            escaped = False
            continue
        if c == "\\":
            escaped = True
        elif in_class:
            if c == "]":
                in_class = False
        elif c == "[":
            in_class = True
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        elif c == "|" and depth == 0:
            parts.append(pattern[start:i])
            start = i + 1
    parts.append(pattern[start:])
    return parts
