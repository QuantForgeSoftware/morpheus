"""Review queue candidates and immutable source bindings; synthetic inputs only."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "review_proiel_mapping.py"
SPEC = importlib.util.spec_from_file_location("proiel_review_queue_test", SCRIPT)
QUEUE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(QUEUE)


def corpus(tmp_path, rows=None):
    directory = tmp_path / "source"
    directory.mkdir()
    (directory / "61-test-morphgnt.txt").write_text(rows or
        "010101 N- ----NSM- Δάμων. Δάμων. Δάμων Δάμων\n"
        "010201 P- -------- ἐν ἐν ἐν ἐν\n", encoding="utf-8")
    (directory / "62-test-morphgnt.txt").write_text(
        "020101 C- -------- καί καί καί καί\n", encoding="utf-8")
    return directory


def records(out):
    return [json.loads(line) for line in (out / "queue.jsonl").read_text().splitlines()]


def test_deterministic_bundle_and_candidate_meaning(tmp_path):
    source = corpus(tmp_path)
    out, duplicate = tmp_path / "queue", tmp_path / "same"
    manifest = QUEUE.prepare(source, out)
    QUEUE.prepare(source, duplicate)
    assert (out / "manifest.json").read_bytes() == (duplicate / "manifest.json").read_bytes()
    assert (out / "queue.jsonl").read_bytes() == (duplicate / "queue.jsonl").read_bytes()
    assert manifest["summary"] == {"source_tokens": 3, "selected_tokens": 3,
                                    "flagged_tokens": 2, "unflagged_tokens": 1,
                                    "by_reason": {"conjunction_category": 1, "noun_name_category": 1,
                                                  "proper_name_heuristic": 1}}
    assert manifest["mapping_origin_audit"] == "pending"
    assert manifest["licensing_approval"] is False
    assert manifest["annotation_approval"] is False
    first = records(out)[0]
    assert first["review_status"] == "pending"
    assert first["mapped"]["part-of-speech"] == "Ne"
    assert first["input"]["pos"] == "N-"
    assert "confidence" not in first
    assert QUEUE.verify(source, out) == manifest


def test_full_and_filtered_ids_match(tmp_path):
    source = corpus(tmp_path)
    full, book, passage = [tmp_path / name for name in ("full", "book", "passage")]
    QUEUE.prepare(source, full)
    QUEUE.prepare(source, book, books=["62"])
    QUEUE.prepare(source, passage, passages=[("62", 1)])
    selected = records(book)
    assert selected == records(passage)
    assert selected[0]["token_id"] == "3"
    assert selected[0]["sentence_id"] == "3"
    assert selected[0] in records(full)


def test_unknown_tags_remain_review_candidates_not_silently_mapped_away(tmp_path):
    source = corpus(tmp_path, "010101 ZZ 9ZZZZZZZ α α α α\n")
    out = tmp_path / "queue"
    QUEUE.prepare(source, out)
    row = records(out)[0]
    assert row["input"]["parse"] == "9ZZZZZZZ"
    assert row["mapped"]["part-of-speech"] == "X-"
    assert "unknown_source_pos" in row["reasons"]
    assert "unassigned_mapped_pos" in row["reasons"]
    assert len([reason for reason in row["reasons"] if reason.startswith("unknown_parse_")]) == 8


@pytest.mark.parametrize("row", [
    "010101 N- ----NSM- too few fields\n",
    "010101 N- ----NSM- α α α α extra\n",
    "020101 N- ----NSM- α α α α\n",
    "010001 N- ----NSM- α α α α\n",
    "010100 N- ----NSM- α α α α\n",
    "badref N- ----NSM- α α α α\n",
    "010101 N ----NSM- α α α α\n",
    "010101 N- short α α α α\n",
    "010101 N- ----NSM- . . . α\n",
    "# a comment is not a source token\n",
])
def test_malformed_rows_fail_before_output(tmp_path, row):
    source = corpus(tmp_path, row)
    out = tmp_path / "queue"
    with pytest.raises(ValueError):
        QUEUE.prepare(source, out)
    assert not out.exists()


def test_inferred_morphology_and_categories_are_transparent(tmp_path):
    source = corpus(tmp_path,
        "010101 RP ----GS-- ἐγώ ἐγώ ἐγώ ἐγώ\n"
        "010101 RA ----GSM- τοῦ τοῦ τοῦ ὁ\n"
        "010101 A- ----NSM- σοφός σοφός σοφός σοφός\n"
        "010101 D- -------- νῦν νῦν νῦν νῦν\n")
    out = tmp_path / "queue"
    QUEUE.prepare(source, out)
    rows = records(out)
    assert {"pronoun_subtype", "inferred_person", "inferred_gender"} <= set(rows[0]["reasons"])
    assert {"article_function", "combined_article_gender"} <= set(rows[1]["reasons"])
    assert {"adjective_category", "inferred_positive_degree"} <= set(rows[2]["reasons"])
    assert "adverb_category" in rows[3]["reasons"]


def test_empty_selected_queue_valid(tmp_path):
    source = corpus(tmp_path)
    out = tmp_path / "queue"
    manifest = QUEUE.prepare(source, out, passages=[("61", 2)])
    assert (out / "queue.jsonl").read_bytes() == b""
    assert manifest["summary"]["selected_tokens"] == 1
    assert manifest["summary"]["flagged_tokens"] == 0
    assert QUEUE.verify(source, out) == manifest


def test_immutable_same_rerun_and_source_hash_drift(tmp_path):
    source = corpus(tmp_path)
    out = tmp_path / "queue"
    QUEUE.prepare(source, out)
    before = {file.name: file.read_bytes() for file in out.iterdir()}
    assert QUEUE.prepare(source, out) == QUEUE.verify(source, out)
    (source / "61-test-morphgnt.txt").write_bytes((source / "61-test-morphgnt.txt").read_bytes() + b"\n")
    with pytest.raises(ValueError, match="differs"):
        QUEUE.prepare(source, out)
    with pytest.raises(ValueError, match="changed"):
        QUEUE.verify(source, out)
    assert before == {file.name: file.read_bytes() for file in out.iterdir()}


def test_tampered_queue_and_manifest_rejected(tmp_path):
    source = corpus(tmp_path)
    out = tmp_path / "queue"
    QUEUE.prepare(source, out)
    (out / "queue.jsonl").write_bytes(b"")
    with pytest.raises(ValueError, match="changed"):
        QUEUE.verify(source, out)


def test_unknown_filename_and_duplicate_book_refused(tmp_path):
    source = corpus(tmp_path)
    (source / "99-test-morphgnt.txt").write_text("990101 P- -------- α α α α\n")
    with pytest.raises(ValueError, match="filename"):
        QUEUE.prepare(source, tmp_path / "queue")
    (source / "99-test-morphgnt.txt").unlink()
    (source / "61-other-morphgnt.txt").write_text("010101 P- -------- α α α α\n")
    with pytest.raises(ValueError, match="multiple source files"):
        QUEUE.prepare(source, tmp_path / "queue")


def test_publication_failure_cleans_partial_bundle(tmp_path, monkeypatch):
    source = corpus(tmp_path)
    out = tmp_path / "queue"
    original_link = QUEUE.os.link
    def fail_manifest(a, b):
        if Path(b).name == "manifest.json":
            raise OSError("synthetic publication failure")
        return original_link(a, b)
    monkeypatch.setattr(QUEUE.os, "link", fail_manifest)
    with pytest.raises(OSError, match="publication failure"):
        QUEUE.prepare(source, out)
    assert not out.exists()


def test_source_inventory_drift_during_preparation_refused(tmp_path, monkeypatch):
    source = corpus(tmp_path)
    original = QUEUE._strict_source
    def drift(path):
        result = original(path)
        (path / "61-test-morphgnt.txt").write_bytes((path / "61-test-morphgnt.txt").read_bytes() + b"\n")
        return result
    monkeypatch.setattr(QUEUE, "_strict_source", drift)
    with pytest.raises(ValueError, match="inventory changed"):
        QUEUE.prepare(source, tmp_path / "queue")
    assert not (tmp_path / "queue").exists()


def test_cli_prepare_verify_and_invalid_filter(tmp_path):
    source = corpus(tmp_path)
    out = tmp_path / "queue"
    assert QUEUE.main(["prepare", "--morphgnt-dir", str(source), "--out", str(out), "--books", "62"]) == 0
    assert QUEUE.main(["verify", "--morphgnt-dir", str(source), str(out)]) == 0
    assert QUEUE.main(["prepare", "--morphgnt-dir", str(source), "--out", str(out), "--books", "99"]) == 1


def test_rule_implementation_hash_drift_invalidates_bundle(tmp_path, monkeypatch):
    source = corpus(tmp_path)
    out = tmp_path / "queue"
    QUEUE.prepare(source, out)
    changed_rule = tmp_path / "rule-version.py"
    changed_rule.write_text("synthetic changed implementation\n")
    monkeypatch.setattr(QUEUE, "__file__", str(changed_rule))
    with pytest.raises(ValueError, match="changed"):
        QUEUE.verify(source, out)
