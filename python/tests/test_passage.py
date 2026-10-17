"""Tests for passage-constrained alignment (Round 20)."""
import json
import random

import pytest

from morpheus_toolkit import cli
from morpheus_toolkit.passage import (
    EQUAL,
    EXTRA,
    LACUNA,
    ORTHOGRAPHIC,
    PARTIAL,
    SUBSTANTIVE,
    BaseText,
    RefusedAlignment,
    align,
    letters,
    load_base_text,
    orth_equal,
)

# A fabricated snippet (John 1:1 plus an invented continuation): the words are
# ordinary Greek, the sequence exists only for these tests.
VERSE_ROWS = [
    ("010101", "Ἐν", "ἐν"),
    ("010101", "ἀρχῇ", "ἀρχή"),
    ("010101", "ἦν", "εἰμί"),
    ("010101", "ὁ", "ὁ"),
    ("010101", "λόγος", "λόγος"),
    ("010101", "καὶ", "καί"),
    ("010101", "ὁ", "ὁ"),
    ("010101", "λόγος", "λόγος"),
    ("010101", "ἦν", "εἰμί"),
    ("010101", "πρὸς", "πρός"),
    ("010101", "τὸν", "ὁ"),
    ("010101", "θεόν", "θεός"),
    ("010102", "δέ", "δέ"),
    ("010102", "ἀπεκρίθη", "ἀποκρίνομαι"),
    ("010102", "ἐγένετο", "γίνομαι"),
    ("010102", "οὐκ", "οὐ"),
    ("010102", "ἔστιν", "εἰμί"),
    ("010102", "φῶς", "φῶς"),
    ("010102", "καὶ", "καί"),
    ("010102", "τὸ", "ὁ"),
    ("010102", "σκότος", "σκότος"),
    ("010102", "αὐτὸ", "αὐτός"),
    ("010102", "οὐ", "οὐ"),
    ("010102", "κατέλαβεν", "καταλαμβάνω"),
]

# Uncial transcription of the rows above with six deliberate differences:
# καὶ omitted, θεόν abbreviated, δέ elided, ἀπεκρίθη truncated, ἐγένετο and
# καὶ spelled with itacisms, φῶς replaced, and λεγω inserted.
TRANSCRIPT = (
    "εν αρχη ην ο λογος ο λογος ην προσ τον θσ δʼ απ εγενητο ουκ εστιν λεγω "
    "σκοτια κε το σκοτοσ αυτο ου κατελαβεν"
)


def verse_base() -> BaseText:
    return BaseText.build(VERSE_ROWS)


def test_letters_normalizes_uncial_text():
    assert letters("Νῶε") == "νωε"
    assert letters("ΧΡΙϹΤΟϹ") == "χριστοσ"
    assert letters("λόγος! 1:1") == "λογοσ"
    assert letters("Σὺν") == "συν"
    assert letters("") == ""


def test_fold_and_orth_equal():
    assert orth_equal("λυτρον", "λοιτρον")
    assert orth_equal("εστιν", "εστι")
    assert orth_equal("θαλασσα", "θαλαττα")
    assert orth_equal("φως", "φος")
    assert not orth_equal("θεος", "αγγελος")


def test_text_alignment_classifies_differences():
    result = align(verse_base(), TRANSCRIPT, mode="text")
    counts = result.counts()
    assert counts[EQUAL] == 17
    assert counts[ORTHOGRAPHIC] == 4
    assert counts[PARTIAL] == 1
    assert counts[SUBSTANTIVE] == 1
    assert counts[LACUNA] == 1
    assert counts[EXTRA] == 1

    abbreviations = [m for m in result.tokens if m.subclass == "abbreviation"]
    assert [(m.token, m.restored) for m in abbreviations] == [("θσ", "θεόν")]
    elisions = [m for m in result.tokens if m.subclass == "elision"]
    assert [(m.token, m.restored) for m in elisions] == [("δʼ", "δέ")]

    partial = [m for m in result.tokens if m.cls == PARTIAL][0]
    assert (partial.token, partial.restored) == ("απ", "ἀπεκρίθη")

    substantive = [m for m in result.tokens if m.cls == SUBSTANTIVE][0]
    assert (substantive.token, substantive.restored) == ("σκοτια", "σκοτια")
    assert substantive.base_text == "φῶς"

    lacuna = [m for m in result.tokens if m.cls == LACUNA][0]
    assert lacuna.token is None and lacuna.base_text == "καὶ"

    extra = [m for m in result.tokens if m.cls == EXTRA][0]
    assert extra.token == "λεγω" and extra.base_ref is None

    equal = [m for m in result.tokens if m.cls == EQUAL]
    assert equal[4].restored == "λόγος"  # diacritics are restored from the base
    assert result.start_ref == "010101" and result.end_ref == "010102"


def test_continua_derives_word_boundaries_from_base():
    base = BaseText.build(
        [
            ("v1", "θεὸς", "θεός"),
            ("v1", "ἀγάπη", "ἀγάπη"),
            ("v1", "ἐστίν", "εἰμί"),
            ("v1", "καὶ", "καί"),
            ("v1", "ὁ", "ὁ"),
            ("v1", "λόγος", "λόγος"),
            ("v1", "ἦν", "εἰμί"),
            ("v1", "πρὸς", "πρός"),
            ("v1", "τὸν", "ὁ"),
            ("v1", "θεόν", "θεός"),
        ]
    )
    clean = "".join(token.letters for token in base.tokens)
    result = align(base, clean, mode="continua")
    assert result.counts() == {EQUAL: 10}
    assert [m.token for m in result.tokens] == [token.letters for token in base.tokens]

    # Drop καὶ, drop the movable nu of ἐστίν, abbreviate the last θεόν.
    damaged = "θεοσαγαπηεστιολογοσηνπροστονθσ"
    result = align(base, damaged, mode="continua")
    counts = result.counts()
    assert counts.get(EQUAL) == 7
    assert counts.get(ORTHOGRAPHIC) == 2
    assert counts.get(LACUNA) == 1
    lacuna = [m for m in result.tokens if m.cls == LACUNA][0]
    assert lacuna.token is None and lacuna.base_text == "καὶ"
    abbreviation = [m for m in result.tokens if m.subclass == "abbreviation"][0]
    assert (abbreviation.token, abbreviation.restored) == ("θσ", "θεόν")


def _fabricated_base(count: int = 240, seed: int = 7) -> BaseText:
    """Distinct generated words, so a slice is genuinely unique in the text."""
    syllables = ["βα", "γε", "δη", "θο", "κα", "λε", "μη", "νο", "ξο", "πε",
                 "ρα", "σο", "τυ", "φι", "χαι", "ψα", "ω", "αρ", "ελ", "ιν",
                 "ον", "υρ"]
    rng = random.Random(seed)
    rows = []
    seen = set()
    while len(rows) < count:
        word = "".join(rng.choice(syllables) for _ in range(rng.randint(2, 4)))
        if word in seen:
            continue
        seen.add(word)
        rows.append((f"t{len(rows) + 1}", word, None))
    return BaseText.build(rows)


def test_identify_finds_the_true_region():
    base = _fabricated_base()
    start = 90
    slice_tokens = [token.letters for token in base.tokens[start:start + 40]]
    result = align(base, " ".join(slice_tokens), mode="text")
    assert result.start_ref == f"t{start + 1}"
    assert result.counts() == {EQUAL: 40}
    assert result.confidence == pytest.approx(1.0)


def test_identify_and_align_survive_damage():
    base = _fabricated_base()
    start = 90
    slice_tokens = [token.letters for token in base.tokens[start:start + 40]]
    for index in range(5, 35, 9):  # interior truncations only
        slice_tokens[index] = slice_tokens[index][:2]
    result = align(base, " ".join(slice_tokens), mode="text")
    assert result.start_ref == f"t{start + 1}"
    assert result.tokens[0].cls == EQUAL
    assert result.counts().get(PARTIAL, 0) >= 2
    assert result.confidence > 0.6


def test_align_refuses_unrelated_transcript():
    with pytest.raises(RefusedAlignment):
        align(verse_base(), "ξ" * 40, mode="text")


def test_load_base_text_morphgnt_and_plain(tmp_path):
    columnar = tmp_path / "020101.txt"
    columnar.write_text(
        "020101 N- -----NSN- λόγος λόγος λογος λόγος\n"
        "020101 V- -------- ἐστίν ἐστίν εστιν εἰμί\n",
        encoding="utf-8",
    )
    base = load_base_text(str(columnar))
    assert [token.ref for token in base.tokens] == ["020101", "020101"]
    assert base.tokens[0].text == "λόγος"
    assert base.tokens[1].lemma == "εἰμί"

    plain = tmp_path / "base.txt"
    plain.write_text("λόγος ἐστίν\n", encoding="utf-8")
    base = load_base_text(str(plain))
    assert [token.ref for token in base.tokens] == ["w1", "w2"]
    assert base.stream == "λογοσεστιν"


def test_cli_align_writes_jsonl_and_variants(tmp_path):
    rows = [
        ("010101", "θεὸς", "θεός"),
        ("010101", "ἀγάπη", "ἀγάπη"),
        ("010101", "ἐστίν", "εἰμί"),
        ("010101", "καὶ", "καί"),
        ("010101", "ὁ", "ὁ"),
        ("010101", "λόγος", "λόγος"),
        ("010101", "ἦν", "εἰμί"),
        ("010101", "πρὸς", "πρός"),
        ("010101", "τὸν", "ὁ"),
        ("010101", "θεόν", "θεός"),
    ]
    base_path = tmp_path / "base.txt"
    base_path.write_text(
        "\n".join(f"{ref} N- -----NSN- {text} {text} x {lemma}" for ref, text, lemma in rows) + "\n",
        encoding="utf-8",
    )
    transcript = tmp_path / "transcript.txt"
    transcript.write_text("θεοσ αγαπη εστιν κε ο λογοσ ην προσ τον θσ\n", encoding="utf-8")
    out = tmp_path / "out.jsonl"
    variants = tmp_path / "variants.tsv"

    code = cli.main(
        [
            "align",
            str(transcript),
            "--base-text",
            str(base_path),
            "--json",
            str(out),
            "--variants",
            str(variants),
            "--no-analysis",
        ]
    )
    assert code == 0
    records = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 10
    assert records[0]["alignment"]["class"] == EQUAL
    assert records[0]["analyses"] == []
    orthographic = [r for r in records if r["alignment"]["class"] == ORTHOGRAPHIC]
    assert len(orthographic) == 2
    assert records[-1]["token"] == "θσ"
    assert records[-1]["alignment"]["subclass"] == "abbreviation"
    assert records[-1]["alignment"]["restored"] == "θεόν"
    assert records[-1]["alignment"]["aligned_to"] == "010101"
    assert records[-1]["alignment"]["passage_confidence"] > 0.6

    lines = variants.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "manuscript\tbase\tref\tclass\tsubclass\trestored"
    assert len(lines) == 3
    assert any("abbreviation" in line for line in lines[1:])


def test_cli_align_refuses_below_threshold(tmp_path, capsys):
    base_path = tmp_path / "base.txt"
    base_path.write_text(
        "\n".join(
            f"{ref} N- -----NSN- {text} {text} x {lemma}"
            for ref, text, lemma in VERSE_ROWS
        )
        + "\n",
        encoding="utf-8",
    )
    transcript = tmp_path / "transcript.txt"
    transcript.write_text("ξ" * 40 + "\n", encoding="utf-8")
    code = cli.main(["align", str(transcript), "--base-text", str(base_path), "--no-analysis"])
    assert code == 2
    assert "refused" in capsys.readouterr().err
