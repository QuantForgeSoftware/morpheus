"""Tests for the PROIEL XML converter (Phase 2)."""
from __future__ import annotations

import os
import tempfile
import xml.etree.ElementTree as ET

import pytest

from morpheus_toolkit.proiel import (
    Book,
    MorphToken,
    build_source,
    map_morphology,
    map_pos,
    presentation_after,
    segment_sentences,
    to_conllu,
    token_form,
    validate_source,
)

BOOK = Book("61", "Matthew", "MATT")


def tok(
    *,
    chapter: int = 1,
    verse: int = 1,
    pos: str = "N-",
    parse: str = "----NSM-",
    text: str = "λόγος.",
    word: str = "λόγος.",
    normalized: str = "λόγος",
    lemma: str = "λόγος",
) -> MorphToken:
    return MorphToken(
        book=BOOK,
        chapter=chapter,
        verse=verse,
        pos=pos,
        parse=parse,
        text=text,
        word=word,
        normalized=normalized,
        lemma=lemma,
    )


def test_token_form_strips_editorial_and_punctuation():
    assert token_form("⸀χριστοῦ.") == "χριστοῦ"
    assert token_form("προφήτῃ⸃·") == "προφήτῃ"
    assert token_form("ἀλλʼ") == "ἀλλʼ"


def test_presentation_after_keeps_punctuation():
    assert presentation_after("⸀χριστοῦ.", "χριστοῦ") == ". "
    assert presentation_after("προφήτῃ⸃·", "προφήτῃ") == "· "
    assert presentation_after("λόγος", "λόγος") == " "


def test_map_pos_basics():
    assert map_pos(tok(pos="N-")) == "Nb"
    assert map_pos(tok(pos="N-", lemma="Ἰησοῦς")) == "Ne"
    assert map_pos(tok(pos="RA")) == "S-"
    assert map_pos(tok(pos="RP", lemma="ἐγώ")) == "Pp"
    assert map_pos(tok(pos="RP", lemma="ἐμαυτοῦ")) == "Pk"
    assert map_pos(tok(pos="RP", lemma="ἐμός")) == "Ps"
    assert map_pos(tok(pos="RI")) == "Pi"
    assert map_pos(tok(pos="P-")) == "R-"
    assert map_pos(tok(pos="D-")) == "Df"


def test_map_morphology_noun():
    assert map_morphology(tok(pos="N-", parse="----NSM-")) == "-s---mn--i"


def test_map_morphology_verb():
    assert map_morphology(tok(pos="V-", parse="3AAI-S--")) == "3saia----i"


def test_map_morphology_article_combined_gender():
    assert map_morphology(tok(pos="RA", parse="----GSM-")) == "-s---og--i"


def test_map_morphology_adjective_positive_degree():
    assert map_morphology(tok(pos="A-", parse="----NSM-")) == "-s---mnp-i"


def test_map_morphology_pronoun_person():
    assert map_morphology(tok(pos="RP", parse="----GS--", lemma="ἐγώ")) == "1s---mg--i"
    assert map_morphology(tok(pos="RP", parse="----GS--", lemma="σύ")) == "2s---pg--i"


def test_map_morphology_non_inflecting():
    assert map_morphology(tok(pos="P-", parse="--------")) == "---------n"
    assert map_morphology(tok(pos="C-", parse="--------")) == "---------n"


def test_segment_punctuation():
    tokens = [
        tok(text="λόγος.", word="λόγος.", verse=1),
        tok(text="καί", word="καί", verse=1),
        tok(text="ἄνθρωπος.", word="ἄνθρωπος.", verse=2),
    ]
    sentences = segment_sentences(tokens, mode="punctuation")
    assert len(sentences) == 2
    assert [len(s.tokens) for s in sentences] == [1, 2]


def test_segment_verse():
    tokens = [
        tok(text="λόγος", word="λόγος", verse=1),
        tok(text="καί", word="καί", verse=2),
    ]
    sentences = segment_sentences(tokens, mode="verse")
    assert len(sentences) == 2


def test_build_source_roundtrip_and_validate():
    tokens = [
        tok(text="λόγος", word="λόγος", verse=1),
        tok(
            text="τοῦ.",
            word="τοῦ.",
            pos="RA",
            parse="----GSM-",
            lemma="ὁ",
            verse=1,
        ),
    ]
    sentences = segment_sentences(tokens)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "test.xml")
        counts = build_source(sentences, path, source_id="test")
        assert counts == {"divs": 1, "sentences": 1, "tokens": 2, "empty": 0}
        root = ET.parse(path).getroot()
        assert root.get("schema-version") == "2.1"
        source = root.find("source")
        assert source is not None and source.get("id") == "test"
        assert len(source.findall(".//token")) == 2
        assert validate_source(path) == []


def test_conllu_columns():
    sentences = segment_sentences([tok(text="λόγος.", word="λόγος.")])
    conllu = to_conllu(sentences)
    line = conllu.splitlines()[0]
    assert len(line.split("\t")) == 10
    assert line.split("\t")[1] == "λόγος"


def test_validator_accepts_annotated_graph():
    tokens = [
        tok(text="λόγος", word="λόγος", verse=1),
        tok(text="ἐστίν.", word="ἐστίν.", pos="V-", parse="3PAI-S--", lemma="εἰμί", verse=1),
    ]
    sentences = segment_sentences(tokens)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "annotated.xml")
        build_source(sentences, path, source_id="test", status="annotated")
        tree = ET.parse(path)
        root = tree.getroot()
        sentence = root.find(".//sentence")
        assert sentence is not None
        sentence.set("status", "reviewed")
        first, second = sentence.findall("token")
        first.set("relation", "pred")
        second.set("head-id", first.get("id"))
        second.set("relation", "sub")
        tree.write(path, encoding="utf-8", xml_declaration=True)
        assert validate_source(path) == []


def test_validator_rejects_cycle():
    tokens = [
        tok(text="λόγος", word="λόγος", verse=1),
        tok(text="ἐστίν.", word="ἐστίν.", pos="V-", parse="3PAI-S--", lemma="εἰμί", verse=1),
    ]
    sentences = segment_sentences(tokens)
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "cycle.xml")
        build_source(sentences, path, source_id="test", status="annotated")
        tree = ET.parse(path)
        root = tree.getroot()
        sentence = root.find(".//sentence")
        assert sentence is not None
        first, second = sentence.findall("token")
        first.set("head-id", second.get("id"))
        first.set("relation", "sub")
        second.set("head-id", first.get("id"))
        second.set("relation", "sub")
        tree.write(path, encoding="utf-8", xml_declaration=True)
        errors = validate_source(path)
        assert any("cycle" in error or "roots" in error for error in errors)
