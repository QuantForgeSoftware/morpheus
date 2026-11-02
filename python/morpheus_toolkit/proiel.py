"""PROIEL XML support for the SBLGNT/MorphGNT treebank.

This module converts MorphGNT token rows into a PROIEL XML 2.1 ``source``.  It
does not import PROIEL annotation: PROIEL is an external evaluation reference
(see ``docs/proiel-gnt-plan.md``).

The converter is deliberately conservative.  It produces schema-valid,
*unannotated* dependency sentences (tokens with lemma/POS/morphology but no
head/relation); syntax and information status are added by the annotation
pipeline.  It also exposes the mapping tables so the annotation layer can reuse
them.

Usage from Python::

    from morpheus_toolkit.proiel import read_morphgnt, build_source

    tokens = list(read_morphgnt("/path/to/morphgnt"))
    build_source(tokens, "out.xml", source_id="sblgnt")

Usage from the CLI::

    scripts/build_proiel_gnt.py --morphgnt-dir /path/to/morphgnt --out out.xml
"""
from __future__ import annotations

import os
import re
import subprocess
import unicodedata
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Dict, Iterable, Iterator, List, Optional, Sequence, Tuple

# ---------------------------------------------------------------------------
# Books
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Book:
    """One New Testament book in MorphGNT's file order."""

    code: str  # MorphGNT file prefix, e.g. "61"
    name: str  # "Matthew"
    abbr: str  # PROIEL citation abbreviation, e.g. "MATT"


BOOKS: Dict[str, Book] = {
    "61": Book("61", "Matthew", "MATT"),
    "62": Book("62", "Mark", "MARK"),
    "63": Book("63", "Luke", "LUKE"),
    "64": Book("64", "John", "JOHN"),
    "65": Book("65", "Acts", "ACTS"),
    "66": Book("66", "Romans", "ROM"),
    "67": Book("67", "1 Corinthians", "1COR"),
    "68": Book("68", "2 Corinthians", "2COR"),
    "69": Book("69", "Galatians", "GAL"),
    "70": Book("70", "Ephesians", "EPH"),
    "71": Book("71", "Philippians", "PHIL"),
    "72": Book("72", "Colossians", "COL"),
    "73": Book("73", "1 Thessalonians", "1THESS"),
    "74": Book("74", "2 Thessalonians", "2THESS"),
    "75": Book("75", "1 Timothy", "1TIM"),
    "76": Book("76", "2 Timothy", "2TIM"),
    "77": Book("77", "Titus", "TITUS"),
    "78": Book("78", "Philemon", "PHLM"),
    "79": Book("79", "Hebrews", "HEB"),
    "80": Book("80", "James", "JAS"),
    "81": Book("81", "1 Peter", "1PET"),
    "82": Book("82", "2 Peter", "2PET"),
    "83": Book("83", "1 John", "1JOHN"),
    "84": Book("84", "2 John", "2JOHN"),
    "85": Book("85", "3 John", "3JOHN"),
    "86": Book("86", "Jude", "JUDE"),
    "87": Book("87", "Revelation", "REV"),
}

# ---------------------------------------------------------------------------
# MorphGNT rows and sentence segmentation
# ---------------------------------------------------------------------------

# Editorial markers are not part of the text.  They are removed from the form
# and from the presentation suffix; punctuation is kept in presentation-after.
_EDITORIAL = "⸀⸁⸂⸃⸄⸅⸆⸇⸈⸉⸊⸋⸌⸍⸎⸏⸐⸑⸒⸓⸔⸕⸖⸗⸘⸙⸚"
_APOSTROPHES = "'ʼ’\u1fbd"
_SENTENCE_END = re.compile(r"[.;!·…]\s*$")
_TRAILING = re.compile(r"([^\w\u0370-\u03ff\u1f00-\u1fff]*)$", re.UNICODE)


def _nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value or "")


def strip_editorial(value: str) -> str:
    """Remove PROIEL/MorphGNT editorial marks, keeping letters and punctuation."""
    return _nfc(value).translate({ord(ch): None for ch in _EDITORIAL}).strip()


def token_form(raw: str) -> str:
    """The bare surface form: letters plus apostrophes, no punctuation/marks."""
    value = strip_editorial(raw)
    return "".join(ch for ch in value if ch.isalpha() or ch in _APOSTROPHES)


def presentation_after(raw: str, form: str) -> str:
    """Punctuation and spacing after ``form`` in a MorphGNT ``text`` field.

    MorphGNT's ``text`` column keeps punctuation (and sometimes leading
    editorial marks) while ``word`` keeps punctuation.  We find the form in the
    text and return everything after it, minus editorial marks.  The returned
    string always ends with a single space so the XML text tokenises cleanly.
    """
    text = strip_editorial(raw)
    index = text.find(form)
    if index < 0:
        # Accent/orthography mismatch: fall back to the trailing punctuation.
        match = _TRAILING.search(text)
        suffix = match.group(1) if match else ""
    else:
        suffix = text[index + len(form) :]
    suffix = "".join(ch for ch in suffix if ch not in _EDITORIAL)
    suffix = suffix.strip()
    return f"{suffix} " if suffix else " "


@dataclass(frozen=True)
class MorphToken:
    """One MorphGNT token row."""

    book: Book
    chapter: int
    verse: int
    pos: str
    parse: str
    text: str
    word: str
    normalized: str
    lemma: str
    canonical_id: Optional[int] = None

    @property
    def form(self) -> str:
        return token_form(self.word)

    @property
    def citation(self) -> str:
        return f"{self.book.abbr} {self.chapter}.{self.verse}"

    @property
    def key(self) -> Tuple[str, int, int]:
        return (self.book.code, self.chapter, self.verse)


@dataclass
class Sentence:
    """A sentence to be written as a PROIEL ``sentence`` element."""

    book: Book
    chapter: int
    tokens: List[MorphToken]
    canonical_id: Optional[int] = None
    canonical_div_id: Optional[int] = None

    @property
    def title(self) -> str:
        return f"{self.book.name} {self.chapter}"


def read_morphgnt(path: str) -> Iterator[MorphToken]:
    """Read one MorphGNT ``*-morphgnt.txt`` file.

    Columns: ref, POS, parse, text, word, normalized, lemma.  ``ref`` is
    ``BBCCVV`` (two-digit book, chapter, verse).
    """
    filename = os.path.basename(path)
    code = filename[:2]
    book = BOOKS.get(code)
    if book is None:
        raise ValueError(f"unknown MorphGNT book code {code!r} in {filename}")
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            fields = line.split()
            if len(fields) < 7:
                continue
            ref, pos, parse, text, word, normalized, lemma = fields[:7]
            if not ref.isdigit() or len(ref) < 6:
                continue
            chapter = int(ref[2:4])
            verse = int(ref[4:6])
            yield MorphToken(
                book=book,
                chapter=chapter,
                verse=verse,
                pos=pos,
                parse=parse,
                text=text,
                word=word,
                normalized=normalized,
                lemma=lemma,
            )


def read_morphgnt_dir(directory: str) -> Iterator[MorphToken]:
    """Read all ``*-morphgnt.txt`` files in a directory, in canonical order."""
    ordinal = 0
    for code in sorted(BOOKS):
        matches = [
            name
            for name in os.listdir(directory)
            if name.startswith(f"{code}-") and name.endswith("-morphgnt.txt")
        ]
        for name in sorted(matches):
            for token in read_morphgnt(os.path.join(directory, name)):
                if token.form:
                    ordinal += 1
                yield replace(token, canonical_id=ordinal if token.form else None)


def segment_sentences(
    tokens: Iterable[MorphToken], mode: str = "punctuation"
) -> List[Sentence]:
    """Group tokens into sentences.

    ``mode="punctuation"`` closes a sentence after Greek sentence punctuation
    (``.``, ``;``, ``!``, ``·``, ``…``).  ``mode="verse"`` closes at every verse
    boundary.  The punctuation mode is the default; it is the closest
    deterministic approximation to PROIEL's syntactic sentences without a
    parser.
    """
    if mode not in {"punctuation", "verse"}:
        raise ValueError(f"unknown sentence mode {mode!r}")
    sentences: List[Sentence] = []
    current: List[MorphToken] = []
    current_key: Optional[Tuple[str, int]] = None
    token_ordinal = 0
    div_ordinal = 0

    def flush() -> None:
        nonlocal current
        if current:
            sentences.append(
                Sentence(
                    book=current[0].book, chapter=current[0].chapter, tokens=current,
                    canonical_id=len(sentences) + 1, canonical_div_id=div_ordinal,
                )
            )
            current = []

    for token in tokens:
        key = (token.book.code, token.chapter)
        if current_key is not None and key != current_key:
            flush()
        elif (
            mode == "verse"
            and current
            and (token.book.code, token.chapter, token.verse)
            != (current[-1].book.code, current[-1].chapter, current[-1].verse)
        ):
            flush()
        if key != current_key:
            div_ordinal += 1
        current_key = key
        if token.form:
            token_ordinal += 1
            if token.canonical_id is None:
                token = replace(token, canonical_id=token_ordinal)
        current.append(token)
        if mode == "punctuation" and _SENTENCE_END.search(strip_editorial(token.text)):
            flush()
    flush()
    return sentences


def group_by_chapter(tokens: Iterable[MorphToken]) -> List[Tuple[Book, int, List[MorphToken]]]:
    """Group tokens by (book, chapter), preserving canonical order."""
    groups: List[Tuple[Book, int, List[MorphToken]]] = []
    current: List[MorphToken] = []
    current_key: Optional[Tuple[str, int]] = None
    for token in tokens:
        key = (token.book.code, token.chapter)
        if current_key is not None and key != current_key:
            groups.append((current[0].book, current[0].chapter, current))
            current = []
        current_key = key
        current.append(token)
    if current:
        groups.append((current[0].book, current[0].chapter, current))
    return groups


# ---------------------------------------------------------------------------
# POS and morphology mapping
# ---------------------------------------------------------------------------

# MorphGNT POS -> PROIEL POS.  Several PROIEL distinctions are not present in
# MorphGNT (proper/common noun, conjunction/subjunction, pronoun subtypes), so
# these are intentionally conservative defaults plus a few lemma heuristics.
_POS_MAP = {
    "N-": "Nb",
    "A-": "A-",
    "V-": "V-",
    "P-": "R-",
    "D-": "Df",
    "C-": "C-",
    "X-": "X-",
    "I-": "I-",
    "RA": "S-",
    "RD": "Pd",
    "RI": "Pi",
    "RP": "Pp",
    "RR": "Pr",
}

_REFLEXIVE_LEMMAS = ("ἑαυτ", "σεαυτ", "ἐμαυτ")
_POSSESSIVE_LEMMAS = ("ἐμός", "σός", "ἡμέτερος", "ὑμέτερος", "ἐμαυτοῦ")


def map_pos(token: MorphToken) -> str:
    """Map a MorphGNT POS tag to a PROIEL part-of-speech tag.

    MorphGNT does not distinguish common from proper nouns.  Dictionary-form
    lemmas for New Testament proper names are capitalised (Ἰησοῦς, Παῦλος),
    while common-noun lemmas are normally lower-case, so capitalisation is a
    useful first-pass heuristic.  It is still corrected where the mapping is
    wrong.
    """
    pos = _POS_MAP.get(token.pos, "X-")
    lemma = _nfc(token.lemma)
    if token.pos == "N-" and lemma and lemma[0].isupper():
        return "Ne"
    if token.pos == "RP":
        if lemma.startswith(_REFLEXIVE_LEMMAS):
            return "Pk"
        if lemma.startswith(_POSSESSIVE_LEMMAS):
            return "Ps"
    return pos


_TENSE = {"P": "p", "I": "i", "F": "f", "A": "a", "X": "r", "Y": "l", "-": "-"}
_VOICE = {"A": "a", "M": "m", "P": "p", "-": "-"}
_MOOD = {"I": "i", "D": "m", "S": "s", "O": "o", "N": "n", "P": "p", "-": "-"}
_CASE = {"N": "n", "G": "g", "D": "d", "A": "a", "V": "v", "-": "-"}
_NUMBER = {"S": "s", "P": "p", "D": "d", "-": "-"}
_GENDER = {"M": "m", "F": "f", "N": "n", "-": "-"}
_DEGREE = {"C": "c", "S": "s", "-": "-"}

_NON_INFLECTING = {"Df", "Dq", "Du", "C-", "G-", "R-", "I-", "X-", "F-", "Ma", "Mo"}


def _person_for_pronoun(token: MorphToken) -> str:
    lemma = _nfc(token.lemma)
    if lemma.startswith(("ἐγώ", "ἐμός", "ἐμαυτ", "ἡμεῖς", "ἡμέτερος")):
        return "1"
    if lemma.startswith(("σύ", "σός", "σεαυτ", "ὑμεῖς", "ὑμέτερος")):
        return "2"
    if lemma.startswith(("αὐτός", "οὗτος", "ἐκεῖνος", "ὅς", "ὅδε", "ἄλλος", "τις", "τίς")):
        return "3"
    return "-"


def map_morphology(token: MorphToken, pos: Optional[str] = None) -> str:
    """Map MorphGNT's 8-character parse to PROIEL's 10-field morphology.

    MorphGNT order: person, tense, voice, mood, case, number, gender, degree.
    PROIEL order: person, number, tense, mood, voice, gender, case, degree,
    strength, inflection.
    """
    pos = pos or map_pos(token)
    parse = (token.parse or "").ljust(8, "-")[:8]
    person, tense, voice, mood, case, number, gender, degree = parse

    person = person if person in {"1", "2", "3"} else "-"
    if person == "-" and pos in {"Pp", "Pk", "Ps", "Pt", "Pc"}:
        person = _person_for_pronoun(token)

    number = _NUMBER.get(number, "-")
    tense = _TENSE.get(tense, "-")
    mood = _MOOD.get(mood, "-")
    voice = _VOICE.get(voice, "-")
    gender = _GENDER.get(gender, "-")
    case = _CASE.get(case, "-")
    degree = _DEGREE.get(degree, "-")

    # PROIEL marks positive adjectives with p; MorphGNT uses - for positive.
    if pos == "A-" and degree == "-":
        degree = "p"

    # First/second-person pronouns carry a default gender in PROIEL even though
    # MorphGNT leaves it unspecified: first person is treated as masculine,
    # second person as masculine-or-feminine (p).
    if pos in {"Pp", "Pk", "Ps", "Pt"} and person in {"1", "2"} and gender == "-":
        gender = "m" if person == "1" else "p"

    # Articles use combined gender o (m/n) in genitive/dative because the form
    # is syncretic.  Pronouns have a known referent gender, so keep m/f/n.
    if pos == "S-" and case in {"g", "d"} and gender in {"m", "n"}:
        gender = "o"

    # Indeclinable nouns/names/adverbs have no inflectional morphology.
    inflecting = pos not in _NON_INFLECTING and any(
        value != "-"
        for value in (person, tense, mood, voice, gender, case, number, degree)
    )
    inflection = "i" if inflecting else "n"
    return "".join((person, number, tense, mood, voice, gender, case, degree, "-", inflection))


# ---------------------------------------------------------------------------
# PROIEL annotation schema
# ---------------------------------------------------------------------------

RELATIONS: Sequence[Tuple[str, str, bool, bool]] = (
    ("adnom", "adnominal", True, True),
    ("adv", "adverbial", True, True),
    ("ag", "agens", True, True),
    ("apos", "apposition", True, True),
    ("arg", "argument (object or oblique)", True, True),
    ("atr", "attribute", True, True),
    ("aux", "auxiliary", True, True),
    ("comp", "complement", True, True),
    ("expl", "expletive", True, True),
    ("narg", "adnominal argument", True, True),
    ("nonsub", "non-subject (object, oblique or adverbial)", True, True),
    ("obj", "object", True, True),
    ("obl", "oblique", True, True),
    ("parpred", "parenthetical predication", True, True),
    ("part", "partitive", True, True),
    ("per", "peripheral (oblique or adverbial)", True, True),
    ("pid", "predicate identity", False, True),
    ("pred", "predicate", True, True),
    ("rel", "apposition or attribute", True, True),
    ("sub", "subject", True, True),
    ("voc", "vocative", True, True),
    ("xadv", "open adverbial complement", True, True),
    ("xobj", "open objective complement", True, True),
    ("xsub", "external subject", False, True),
)

PARTS_OF_SPEECH: Sequence[Tuple[str, str]] = (
    ("A-", "adjective"),
    ("C-", "conjunction"),
    ("Df", "adverb"),
    ("Dq", "relative adverb"),
    ("Du", "interrogative adverb"),
    ("F-", "foreign word"),
    ("G-", "subjunction"),
    ("I-", "interjection"),
    ("Ma", "cardinal numeral"),
    ("Mo", "ordinal numeral"),
    ("N-", "infinitive marker"),
    ("Nb", "common noun"),
    ("Ne", "proper noun"),
    ("Pc", "reciprocal pronoun"),
    ("Pd", "demonstrative pronoun"),
    ("Pi", "interrogative pronoun"),
    ("Pk", "personal reflexive pronoun"),
    ("Pp", "personal pronoun"),
    ("Pr", "relative pronoun"),
    ("Ps", "possessive pronoun"),
    ("Pt", "possessive reflexive pronoun"),
    ("Px", "indefinite pronoun"),
    ("Py", "quantifier"),
    ("R-", "preposition"),
    ("S-", "article"),
    ("V-", "verb"),
    ("X-", "unassigned"),
)

MORPHOLOGY_FIELDS: Sequence[Tuple[str, Sequence[Tuple[str, str]]]] = (
    ("person", (("1", "first"), ("2", "second"), ("3", "third"))),
    ("number", (("d", "dual"), ("e", "singular or plural"), ("p", "plural"), ("s", "singular"), ("x", "uncertain"))),
    ("tense", (("a", "aorist"), ("f", "future"), ("i", "imperfect"), ("l", "pluperfect"), ("p", "present"), ("r", "perfect"), ("s", "resultative"), ("t", "future perfect"), ("u", "past"), ("x", "uncertain"))),
    ("mood", (("d", "gerund"), ("g", "gerundive"), ("i", "indicative"), ("m", "imperative"), ("n", "infinitive"), ("o", "optative"), ("p", "participle"), ("s", "subjunctive"), ("u", "supine"), ("x", "uncertain"))),
    ("voice", (("a", "active"), ("e", "middle or passive"), ("m", "middle"), ("p", "passive"), ("x", "uncertain"))),
    ("gender", (("f", "feminine"), ("m", "masculine"), ("n", "neuter"), ("o", "masculine or neuter"), ("p", "masculine or feminine"), ("q", "masculine, feminine or neuter"), ("r", "feminine or neuter"), ("x", "uncertain"))),
    ("case", (("a", "accusative"), ("b", "ablative"), ("c", "genitive or dative"), ("d", "dative"), ("e", "accusative or dative"), ("g", "genitive"), ("i", "instrumental"), ("k", "nominative or accusative"), ("l", "locative"), ("n", "nominative"), ("o", "oblique"), ("v", "vocative"), ("x", "uncertain"), ("z", "no case"))),
    ("degree", (("c", "comparative"), ("p", "positive"), ("s", "superlative"), ("x", "uncertain"), ("z", "no degree"))),
    ("strength", (("s", "strong"), ("t", "weak or strong"), ("w", "weak"))),
    ("inflection", (("i", "inflecting"), ("n", "non-inflecting"))),
)

INFORMATION_STATUSES: Sequence[Tuple[str, str]] = (
    ("acc_gen", "acc-gen"),
    ("acc_inf", "acc-inf"),
    ("acc_sit", "acc-sit"),
    ("info_unannotatable", "unannotatable"),
    ("kind", "kind"),
    ("new", "new"),
    ("no_info_status", "annotatable (undecided)"),
    ("non_spec_inf", "inferred from non-specific"),
    ("non_spec_old", "non-specific old"),
    ("non_spec", "non-specific"),
    ("old_inact", "old-inact"),
    ("old", "old"),
    ("quant", "quantifier restriction"),
)

VALID_POS = {tag for tag, _ in PARTS_OF_SPEECH}
VALID_RELATIONS = {tag for tag, *_ in RELATIONS}
PRIMARY_RELATIONS = {tag for tag, _, primary, _ in RELATIONS if primary}
SECONDARY_RELATIONS = {tag for tag, _, _, secondary in RELATIONS if secondary}
VALID_INFO = {tag for tag, _ in INFORMATION_STATUSES}
VALID_MORPH = {field: {tag for tag, _ in values} for field, values in MORPHOLOGY_FIELDS}


# ---------------------------------------------------------------------------
# XML writing
# ---------------------------------------------------------------------------


def _add_annotation(root: ET.Element) -> None:
    annotation = ET.SubElement(root, "annotation")

    relations = ET.SubElement(annotation, "relations")
    for tag, summary, primary, secondary in RELATIONS:
        ET.SubElement(
            relations,
            "value",
            {
                "tag": tag,
                "summary": summary,
                "primary": "true" if primary else "false",
                "secondary": "true" if secondary else "false",
            },
        )

    pos = ET.SubElement(annotation, "parts-of-speech")
    for tag, summary in PARTS_OF_SPEECH:
        ET.SubElement(pos, "value", {"tag": tag, "summary": summary})

    morphology = ET.SubElement(annotation, "morphology")
    for field, values in MORPHOLOGY_FIELDS:
        node = ET.SubElement(morphology, "field", {"tag": field})
        for tag, summary in values:
            ET.SubElement(node, "value", {"tag": tag, "summary": summary})

    info = ET.SubElement(annotation, "information-statuses")
    for tag, summary in INFORMATION_STATUSES:
        ET.SubElement(info, "value", {"tag": tag, "summary": summary})


def _add_source_metadata(
    source: ET.Element,
    *,
    title: str,
    source_id: str,
    author: str = "SBLGNT / MorphGNT",
    principal: str = "Morpheus project",
    license_name: str = (
        "CC BY-SA 4.0 (annotation); SBLGNT text CC BY 4.0; "
        "MorphGNT tags CC BY-SA 3.0"
    ),
    license_url: str = "https://creativecommons.org/licenses/by-sa/4.0/",
    editor: str = "MorphGNT 6.12",
    electronic_text_title: str = "SBLGNT with MorphGNT morphology",
    electronic_text_url: str = "https://github.com/MorphGNT/sblgnt",
    source_date: Optional[str] = None,
) -> None:
    ET.SubElement(source, "title").text = title
    ET.SubElement(source, "author").text = author
    ET.SubElement(source, "citation-part").text = "SBLGNT"
    ET.SubElement(source, "principal").text = principal
    ET.SubElement(source, "date").text = source_date or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    ET.SubElement(source, "license").text = license_name
    ET.SubElement(source, "license-url").text = license_url
    ET.SubElement(source, "reference-system").text = "Standard biblical reference system"
    ET.SubElement(source, "editor").text = editor
    ET.SubElement(source, "electronic-text-title").text = electronic_text_title
    ET.SubElement(source, "electronic-text-original-url").text = electronic_text_url


def build_source(
    sentences: Sequence[Sentence],
    out_path: str,
    *,
    source_id: str = "sblgnt",
    title: str = "The Greek New Testament (SBLGNT)",
    status: str = "unannotated",
    author: str = "SBLGNT / MorphGNT",
    principal: str = "Morpheus project",
    license_name: str = (
        "CC BY-SA 4.0 (annotation); SBLGNT text CC BY 4.0; "
        "MorphGNT tags CC BY-SA 3.0"
    ),
    license_url: str = "https://creativecommons.org/licenses/by-sa/4.0/",
    editor: str = "MorphGNT 6.12",
    electronic_text_title: str = "SBLGNT with MorphGNT morphology",
    electronic_text_url: str = "https://github.com/MorphGNT/sblgnt",
    export_time: Optional[str] = None,
    source_date: Optional[str] = None,
) -> dict:
    """Write PROIEL XML, retaining IDs allocated by full-corpus segmentation.

    Segment the entire versioned input before selecting passages. These initial
    IDs remain stable for slices and rebuilds of that input/segmentation version;
    boundary edits and input revisions require a separate persistent registry.
    """
    if not sentences:
        raise ValueError("no sentences to write")
    root = ET.Element(
        "proiel",
        {
            "export-time": export_time
            or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00"),
            "schema-version": "2.1",
        },
    )
    _add_annotation(root)
    source = ET.SubElement(root, "source", {"id": source_id, "language": "grc"})
    _add_source_metadata(
        source,
        title=title,
        source_id=source_id,
        author=author,
        principal=principal,
        license_name=license_name,
        license_url=license_url,
        editor=editor,
        electronic_text_title=electronic_text_title,
        electronic_text_url=electronic_text_url,
        source_date=source_date,
    )

    div_id = 0
    sentence_id = 0
    token_id = 0
    counts = {"divs": 0, "sentences": 0, "tokens": 0, "empty": 0}
    current_key: Optional[Tuple[str, int]] = None
    current_div: Optional[ET.Element] = None
    allocated_sentences: set[int] = set()
    allocated_tokens: set[int] = set()

    for sentence in sentences:
        key = (sentence.book.code, sentence.chapter)
        if key != current_key:
            div_id += 1
            current_div = ET.SubElement(source, "div", {"id": str(sentence.canonical_div_id or div_id)})
            ET.SubElement(current_div, "title").text = sentence.title
            counts["divs"] += 1
            current_key = key
        assert current_div is not None
        sentence_id += 1
        sid = sentence.canonical_id or sentence_id
        if sid in allocated_sentences:
            raise ValueError(f"duplicate canonical sentence id {sid}")
        allocated_sentences.add(sid)
        sent_el = ET.SubElement(
            current_div,
            "sentence",
            {"id": str(sid), "status": status},
        )
        counts["sentences"] += 1
        for token in sentence.tokens:
            form = token.form
            if not form:
                continue
            token_id += 1
            tid = token.canonical_id or token_id
            if tid in allocated_tokens:
                raise ValueError(f"duplicate canonical token id {tid}")
            allocated_tokens.add(tid)
            attrs = {
                "id": str(tid),
                "form": form,
                "lemma": strip_editorial(token.lemma),
                "part-of-speech": map_pos(token),
                "morphology": map_morphology(token),
                "citation-part": token.citation,
                "presentation-after": presentation_after(token.text, form),
            }
            ET.SubElement(sent_el, "token", attrs)
            counts["tokens"] += 1

    ET.indent(root, space="  ")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)) or ".", exist_ok=True)
    ET.ElementTree(root).write(out_path, encoding="utf-8", xml_declaration=True)
    return counts


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def _xml_validate(path: str, xsd_path: str) -> Optional[str]:
    """Validate with xmllint when available.  Returns an error string or None."""
    try:
        proc = subprocess.run(
            ["xmllint", "--noout", "--schema", xsd_path, path],
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        return f"cannot run xmllint: {exc}"
    if proc.returncode != 0:
        return (proc.stderr or proc.stdout).strip()
    return None


def validate_source(path: str, xsd_path: Optional[str] = None) -> List[str]:
    """Check PROIEL XML structure, IDs, tags and (if annotated) graph integrity.

    This is intentionally stricter than the XSD where the schema leaves
    semantic checks to the PROIEL validator.
    """
    errors: List[str] = []
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as exc:
        return [f"XML parse error: {exc}"]
    except OSError as exc:
        return [f"cannot read XML: {exc}"]

    if root.tag != "proiel":
        errors.append(f"root element is {root.tag!r}, expected 'proiel'")
        return errors
    parents = {child: parent for parent in root.iter() for child in parent}
    expected_parents = {"div": "source", "sentence": "div", "token": "sentence"}
    for node in root.iter():
        if node.tag == "source" and parents.get(node) is not root:
            errors.append("source outside root/direct source hierarchy")
        elif node.tag in expected_parents and (
            parents.get(node) is None or parents[node].tag != expected_parents[node.tag]
        ):
            errors.append(f"{node.tag} outside supported direct source/div/sentence/token hierarchy")
    version = root.get("schema-version")
    if version not in {"2.0", "2.1", "3.0"}:
        errors.append(f"unsupported schema-version {version!r}")

    sources = root.findall("source")
    if not sources:
        errors.append("no source elements")

    source_ids = set()
    for source in sources:
        source_id = source.get("id") or "<no-id>"
        if not source.get("id"):
            errors.append("source missing id")
        if source_id in source_ids:
            errors.append(f"duplicate source id {source_id}")
        source_ids.add(source_id)
        if not source.get("language"):
            errors.append(f"source {source_id}: missing language")
        for required in ("title", "citation-part"):
            if source.find(required) is None:
                errors.append(f"source {source_id}: missing {required}")
        div_ids = set()
        sentence_ids = set()
        token_ids = set()
        for div in source.findall("div"):
            div_id = div.get("id")
            if div_id is None or re.fullmatch(r"[0-9]+", div_id) is None:
                errors.append(f"source {source_id}: div has missing or non-numeric id {div_id!r}")
            if div_id is not None:
                if div_id in div_ids:
                    errors.append(f"source {source_id}: duplicate div id {div_id}")
                div_ids.add(div_id)
            if div.find("title") is None:
                errors.append(f"source {source_id}: div {div_id} missing title")
            for sentence in div.findall("sentence"):
                sid = sentence.get("id")
                if sid is None or re.fullmatch(r"[0-9]+", sid) is None:
                    errors.append(f"source {source_id}: sentence has missing or non-numeric id {sid!r}")
                if sid is not None:
                    if sid in sentence_ids:
                        errors.append(f"source {source_id}: duplicate sentence id {sid}")
                    sentence_ids.add(sid)
                status = sentence.get("status")
                if status not in {None, "unannotated", "annotated", "reviewed"}:
                    errors.append(f"source {source_id}: sentence {sid} bad status {status!r}")
                if not sentence.findall("token"):
                    errors.append(f"source {source_id}: sentence {sid} has no tokens")
                heads = []
                for token in sentence.findall("token"):
                    tid = token.get("id")
                    if tid is None or re.fullmatch(r"[0-9]+", tid) is None:
                        errors.append(f"source {source_id}: token has missing or non-numeric id {tid!r}")
                    if tid is not None:
                        if tid in token_ids:
                            errors.append(f"source {source_id}: duplicate token id {tid}")
                        token_ids.add(tid)
                    empty_sort = token.get("empty-token-sort")
                    if empty_sort is not None and empty_sort not in {"P", "V", "C"}:
                        errors.append(f"source {source_id}: token {tid} bad empty-token-sort {empty_sort!r}")
                    form = token.get("form")
                    if form is not None and empty_sort is not None:
                        errors.append(f"source {source_id}: token {tid} has both form and empty-token-sort")
                    if form is not None and (not form.strip() or not any(ch.isalnum() for ch in form)):
                        errors.append(f"source {source_id}: token {tid} has empty or punctuation-only form")
                    if form is None and token.get("empty-token-sort") is None:
                        errors.append(f"source {source_id}: token {tid} has neither form nor empty-token-sort")
                    if form is not None and not (token.get("lemma") or "").strip():
                        errors.append(f"source {source_id}: token {tid} missing lemma")
                    elif "lemma" in token.attrib and not token.get("lemma", "").strip():
                        errors.append(f"source {source_id}: token {tid} empty lemma")
                    if form is not None or "part-of-speech" in token.attrib:
                        pos = token.get("part-of-speech")
                        if pos not in VALID_POS:
                            errors.append(f"source {source_id}: token {tid} bad POS {pos!r}")
                    if form is not None or "morphology" in token.attrib:
                        morph = token.get("morphology") or ""
                        if len(morph) != 10:
                            errors.append(f"source {source_id}: token {tid} morphology length {len(morph)} != 10")
                        else:
                            for index, (field, _) in enumerate(MORPHOLOGY_FIELDS):
                                if morph[index] != "-" and morph[index] not in VALID_MORPH[field]:
                                    errors.append(f"source {source_id}: token {tid} bad {field} {morph[index]!r}")
                    if form is not None and not token.get("citation-part"):
                        errors.append(f"source {source_id}: token {tid} missing citation-part")
                    for child in token:
                        if child.tag != "slash":
                            errors.append(f"source {source_id}: token {tid} unsupported child {child.tag!r}")
                    head = token.get("head-id")
                    relation = token.get("relation")
                    if status in {"annotated", "reviewed"}:
                        if not relation:
                            errors.append(f"source {source_id}: token {tid} missing relation")
                        elif relation not in PRIMARY_RELATIONS:
                            errors.append(f"source {source_id}: token {tid} bad relation {relation!r}")
                        if head is not None:
                            if re.fullmatch(r"[0-9]+", head) is None:
                                errors.append(f"source {source_id}: token {tid} non-numeric head {head!r}")
                            else:
                                heads.append((tid, head))
                    elif head is not None or relation is not None:
                        errors.append(f"source {source_id}: unannotated token {tid} has head/relation")
                    info = token.get("information-status")
                    if info is not None and info not in VALID_INFO:
                        errors.append(f"source {source_id}: token {tid} bad information-status {info!r}")
                    secondary_seen = set()
                    for slash in token.findall("slash"):
                        if (set(slash.attrib) != {"target-id", "relation"} or len(slash)
                                or (slash.text and slash.text.strip())
                                or (slash.tail and slash.tail.strip())):
                            errors.append(f"source {source_id}: token {tid} malformed secondary edge")
                        target = slash.get("target-id")
                        secondary_relation = slash.get("relation")
                        if status not in {"annotated", "reviewed"}:
                            errors.append(f"source {source_id}: unannotated token {tid} has secondary edge")
                        if target not in {other.get("id") for other in sentence.findall("token")}:
                            errors.append(f"source {source_id}: token {tid} secondary target {target!r} not in sentence")
                        if target == tid:
                            errors.append(f"source {source_id}: token {tid} has self secondary edge")
                        if secondary_relation not in SECONDARY_RELATIONS:
                            errors.append(f"source {source_id}: token {tid} bad secondary relation {secondary_relation!r}")
                        edge = (target, secondary_relation)
                        if edge in secondary_seen:
                            errors.append(f"source {source_id}: token {tid} duplicate secondary edge {edge}")
                        secondary_seen.add(edge)
                if status in {"annotated", "reviewed"}:
                    errors.extend(_graph_errors(source_id, sid, sentence, heads))

        # Information-status antecedents are source-local and may cross sentences.
        for token in source.findall(".//token"):
            antecedent = token.get("antecedent-id")
            if antecedent is not None and (re.fullmatch(r"[0-9]+", antecedent) is None or antecedent not in token_ids):
                errors.append(f"source {source_id}: token {token.get('id')} unknown antecedent-id {antecedent!r}")

    if xsd_path:
        schema_error = _xml_validate(path, xsd_path)
        if schema_error:
            errors.append(f"schema validation failed: {schema_error}")
    return errors


def _graph_errors(
    source_id: str, sid: Optional[str], sentence: ET.Element,
    heads: List[Tuple[Optional[str], str]],
) -> List[str]:
    """Every primary head chain must terminate at the implicit virtual root.

    Several tokens may attach directly to that root (absent head-id). Secondary
    edges are checked separately and do not participate in primary cycle checks.
    """
    errors: List[str] = []
    ids = {token.get("id") for token in sentence.findall("token")}
    parent = {tid: head for tid, head in heads if tid is not None}
    for tid, head in heads:
        if head not in ids:
            errors.append(f"source {source_id}: sentence {sid} token {tid} head {head} not in sentence")
    # Keep identity types consistent throughout the walk. Mark completed paths
    # to avoid quadratic traversal on long (or malicious) chains.
    finished: set[str] = set()
    for start in parent:
        path: set[str] = set()
        node = start
        while node in parent and node not in finished:
            if node in path:
                errors.append(f"source {source_id}: sentence {sid} cycle at token {node}")
                break
            path.add(node)
            node = parent[node]
        finished.update(path)
    return errors


# ---------------------------------------------------------------------------
# CoNLL-U export
# ---------------------------------------------------------------------------

_UPOS = {
    "A-": "ADJ",
    "C-": "CCONJ",
    "Df": "ADV",
    "Dq": "ADV",
    "Du": "ADV",
    "F-": "X",
    "G-": "SCONJ",
    "I-": "INTJ",
    "Ma": "NUM",
    "Mo": "NUM",
    "N-": "PART",
    "Nb": "NOUN",
    "Ne": "PROPN",
    "Pc": "PRON",
    "Pd": "PRON",
    "Pi": "PRON",
    "Pk": "PRON",
    "Pp": "PRON",
    "Pr": "PRON",
    "Ps": "PRON",
    "Pt": "PRON",
    "Px": "PRON",
    "Py": "DET",
    "R-": "ADP",
    "S-": "DET",
    "V-": "VERB",
    "X-": "X",
}

_FEATS = (
    ("person", "Person"),
    ("number", "Number"),
    ("tense", "Tense"),
    ("mood", "Mood"),
    ("voice", "Voice"),
    ("gender", "Gender"),
    ("case", "Case"),
    ("degree", "Degree"),
    ("strength", "Strength"),
    ("inflection", "Inflection"),
)
_FEAT_VALUES = {
    "Person": {"1": "1", "2": "2", "3": "3"},
    "Number": {"s": "Sing", "p": "Plur", "d": "Dual", "e": "Sing,Plur"},
    "Tense": {"p": "Pres", "i": "Imp", "f": "Fut", "a": "Aor", "r": "Perf", "l": "Plup"},
    "Mood": {"i": "Ind", "m": "Imp", "s": "Sub", "o": "Opt", "n": "Inf", "p": "Part"},
    "Voice": {"a": "Act", "m": "Mid", "p": "Pass", "e": "Mid,Pass"},
    "Gender": {"m": "Masc", "f": "Fem", "n": "Neut", "o": "Masc,Neut", "p": "Masc,Fem", "q": "Masc,Fem,Neut", "r": "Fem,Neut"},
    "Case": {"n": "Nom", "g": "Gen", "d": "Dat", "a": "Acc", "v": "Voc"},
    "Degree": {"c": "Cmp", "p": "Pos", "s": "Sup"},
    "Strength": {"s": "Strong", "w": "Weak", "t": "Weak,Strong"},
    "Inflection": {"i": "Infl", "n": "NonInfl"},
}


def upos_for_pos(pos: str) -> str:
    """A conservative PROIEL POS -> UD UPOS mapping for CoNLL-U views."""
    return _UPOS.get(pos, "X")


def feats_for_morphology(morphology: str) -> str:
    """Render PROIEL's 10-field morphology as CoNLL-U FEATS."""
    morph = (morphology or "").ljust(10, "-")[:10]
    feats = []
    for index, (_, name) in enumerate(_FEATS):
        value = morph[index]
        if value != "-" and value in _FEAT_VALUES[name]:
            feats.append(f"{name}={_FEAT_VALUES[name][value]}")
    return "|".join(feats) or "_"


def to_conllu(sentences: Sequence[Sentence]) -> str:
    """Export unannotated sentences to CoNLL-U (HEAD/DEPREL are ``_``)."""
    lines: List[str] = []
    for sentence in sentences:
        for index, token in enumerate(sentence.tokens, start=1):
            form = token.form
            if not form:
                continue
            pos = map_pos(token)
            morph = map_morphology(token, pos)
            lines.append(
                "\t".join(
                    [
                        str(index),
                        form,
                        strip_editorial(token.lemma),
                        upos_for_pos(pos),
                        pos,
                        feats_for_morphology(morph),
                        "_",
                        "_",
                        "_",
                        f"Citation={token.citation}",
                    ]
                )
            )
        lines.append("")
    return "\n".join(lines)
