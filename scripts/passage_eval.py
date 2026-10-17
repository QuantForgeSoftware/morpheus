#!/usr/bin/env python3
"""Round 20 evaluation — passage-constrained alignment of uncial manuscripts.

Run:
    MORPHGNT_DIR=/path/to/morphgnt .venv/bin/python scripts/passage_eval.py [OUTFILE]
(needs the built analyzer for the morphological payoff, section 4: scripts/build.sh).
The report is aggregates only. EVAL_DEBUG=1 adds diagnostics (identification
offsets, lacuna mismatches); EVAL_DEBUG=2 also dumps raw record windows. The
debug output prints page text, so keep it out of committed files.

Simulated pages are cut from MorphGNT (read at $MORPHGNT_DIR; nothing is
committed). Each page is converted to uncial letters, damaged in controlled
ways, and fed to morpheus_toolkit.passage *blind* — the edition is used only as
the aligner's base text, exactly as an edition-in-the-loop workflow would.

Measured:
  1. passage identification: exact region, refusals, scrambled-text refusal,
     synoptic-parallel confusion for Mark pages;
  2. alignment classes vs injected ground truth: nomina sacra, itacism,
     partials, substantive divergences, dittography, lacunae, scriptio continua;
     plus the safety properties (nothing substantive silently replaced, nothing
     untouched silently altered);
  3. morphological payoff with --ignore-accents: damaged page as-is vs the
     aligner's restored forms (a substantive divergence is always analysed as
     the manuscript wrote it). Adaptive tables are pinned off so the as-is and
     restored batches use the same table.

Known limits: the pages are synthetic (no real transcription was available
with a checked licence); nomina sacra detection is by the shipped abbreviation
table; in continua mode one record is produced per manuscript stretch, so a
merged group can claim several base tokens in one record.
"""
import os
import random
import sys
import time
import unicodedata
from bisect import bisect_right
from collections import Counter, defaultdict
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "python"))

from morpheus_toolkit import Morpheus
from morpheus_toolkit.passage import (
    BaseText, RefusedAlignment, _window_ratio, align, identify, letters, orth_equal,
)

MORPHGNT_DIR = os.environ.get("MORPHGNT_DIR")
if not MORPHGNT_DIR or not os.path.isdir(MORPHGNT_DIR):
    sys.exit("set MORPHGNT_DIR to a MorphGNT checkout, e.g. https://github.com/morphgnt/sblgnt")
SEED = 20
TRIALS = {"light": 14, "heavy": 14, "continua": 14}
CONDITIONS = {
    "light": {"partial": 0.15, "orth": 0.06, "sacrum": 0.00, "substantive": 0.02, "lacuna": 0.02, "extra": 0.01},
    "heavy": {"partial": 0.25, "orth": 0.12, "sacrum": 0.03, "substantive": 0.04, "lacuna": 0.05, "extra": 0.02},
    "continua": {"partial": 0.15, "orth": 0.08, "sacrum": 0.03, "substantive": 0.02, "lacuna": 0.04, "extra": 0.01},
}
MIN_CONFIDENCE = 0.6
JOBS = 4
DEBUG = bool(os.environ.get("EVAL_DEBUG"))
DUMP = os.environ.get("EVAL_DEBUG") == "2"
dumped = False

# Itacism / movable-nu / gemination rewrites a real uncial page might show.
ITACISM = [("αι", "ε"), ("ε", "αι"), ("ει", "ι"), ("ι", "ει"), ("η", "ι"), ("ι", "η"),
           ("ο", "ω"), ("ω", "ο"), ("υ", "οι"), ("οι", "υ"), ("ει", "η"), ("η", "ει")]

# Nomina sacra forms injected by case (all from the standard Traube scheme; the
# aligner's shipped NOMINA_SACRA table covers these exact forms).
SACRUM = {
    "θεοσ": {"N": "θσ", "G": "θυ", "D": "θω", "A": "θν"},
    "κυριοσ": {"N": "κσ", "G": "κυ", "D": "κω", "A": "κν"},
    "ιησουσ": {"N": "ισ", "G": "ιυ", "D": "ιω", "A": "ιν"},
    "χριστοσ": {"N": "χσ", "G": "χυ", "D": "χω", "A": "χν"},
    "πνευμα": {"N": "πνα", "G": "πνσ", "D": "πνι", "A": "πνα"},
    "υιοσ": {"N": "υσ", "G": "υυ", "D": "υω", "A": "υν"},
    "ανθρωποσ": {"N": "ανσ", "G": "ανου", "D": "ανω", "A": "ανον"},
    "δαυιδ": {"N": "δαδ", "G": "δαδ", "D": "δαδ", "A": "δαδ"},
    "ισραηλ": {"N": "ιηλ", "G": "ιηλ", "D": "ιηλ", "A": "ιηλ"},
}


def strip(text):
    decomposed = unicodedata.normalize("NFD", text or "")
    plain = "".join(ch for ch in decomposed if not 0x0300 <= ord(ch) <= 0x036F)
    return plain.lower().replace("ς", "σ")


def load_base():
    rows, parses = [], []
    for filename in sorted(os.listdir(MORPHGNT_DIR)):
        path = os.path.join(MORPHGNT_DIR, filename)
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                fields = line.split()
                if len(fields) > 6 and letters(fields[3]):
                    rows.append((fields[0], fields[3], fields[6]))
                    parses.append(fields[2])
    base = BaseText.build(rows)
    assert len(base.tokens) == len(rows), "token filter mismatch"
    return base, parses


def itacism_variant(rng, form):
    if rng.random() < 0.25:  # movable nu
        variant = form[:-1] if len(form) > 1 and form.endswith("ν") else form + "ν"
        if orth_equal(form, variant):
            return variant
    if rng.random() < 0.25:  # gemination
        for cluster in ("σ", "λ", "μ", "ν", "ρ", "κ"):
            position = form.find(cluster)
            if position >= 0 and not form.startswith(cluster, position + 1):
                variant = form[:position] + cluster + form[position:]
                if orth_equal(form, variant):
                    return variant
        return None
    patterns = [pattern for pattern in ITACISM if pattern[0] in form]
    rng.shuffle(patterns)
    for old, new in patterns:
        variant = form.replace(old, new, 1)
        if variant != form and orth_equal(form, variant):
            return variant
    return None


def sacrum_variant(token, parse):
    forms = SACRUM.get(letters(token.lemma or ""))
    if not forms:
        return None
    case = parse[4] if len(parse) > 4 and parse[4] in "NGDA" else "N"
    return forms[case]


def get_replacement(rng, pool, original, forbidden):
    for _ in range(12):
        text, lemma = rng.choice(pool)
        candidate = letters(text)
        if not candidate or candidate == original:
            continue
        if candidate.startswith(original) or original.startswith(candidate):
            continue
        if orth_equal(candidate, original):
            continue
        # Keep the substitution distinguishable from every word of the page,
        # otherwise a faithful token aligner is *right* to pair the intruder
        # with its twin and flag the displaced word instead.
        if any(candidate == word or word.startswith(candidate) or candidate.startswith(word)
               for word in forbidden):
            continue
        if candidate[0] == original[0] or rng.random() < 0.3:
            return candidate, lemma
    return None


def damage(rng, base, parses, indices, params, pool):
    written, lacunae = [], []
    event = 0
    slice_words = {base.tokens[index].letters for index in indices}
    for index in indices:
        token = base.tokens[index]
        form = token.letters
        if rng.random() < params["lacuna"]:
            lacunae.append(index)
            continue
        expected, gold = "equal", token.lemma or token.text
        if len(form) >= 4 and rng.random() < params["partial"]:
            form = form[: max(2, len(form) // 2)]
            expected = "partial"
        elif rng.random() < params["orth"]:
            variant = itacism_variant(rng, form)
            if variant:
                form, expected = variant, "orthographic"
        elif rng.random() < params["sacrum"]:
            variant = sacrum_variant(token, parses[index])
            if variant:
                form, expected = variant, "orthographic"
        elif rng.random() < params["substantive"]:
            variant = get_replacement(rng, pool, form, slice_words)
            if variant:
                form, gold, expected = variant[0], variant[1], "substantive"
        written.append(SimpleNamespace(index=index, token=token, text=form, expected=expected,
                                       gold=gold, event=None))
        if written and rng.random() < params["extra"]:  # dittography
            event += 1
            previous = written[-1]
            previous.event = event
            written.append(SimpleNamespace(index=previous.index, token=previous.token,
                                           text=previous.text, expected="extra",
                                           gold=previous.gold, event=event))
    return written, lacunae


def sample_indices(rng, mark_indices, length=170, mark=False):
    start = rng.choice(mark_indices) if mark else rng.randrange(len(base.tokens))
    book = base.tokens[start].ref[:2]
    indices, index = [], start
    while index < len(base.tokens) and len(indices) < length and base.tokens[index].ref[:2] == book:
        indices.append(index)
        index += 1
    return indices


def lemma_hit(result, gold, depth):
    target = strip(gold)
    for analysis in result.analyses[:depth]:
        candidates = [analysis.lemma] + list(getattr(analysis, "lemma_variants", None) or [])
        if any(strip(candidate) == target for candidate in candidates):
            return True
    return False


rng = random.Random(SEED)
started = time.time()
base, parses = load_base()
starts = base.letter_starts()
mark_indices = [i for i, token in enumerate(base.tokens) if token.ref[:2] == "02"]
pool = [ (base.tokens[i].text, base.tokens[i].lemma) for i in rng.sample(range(len(base.tokens)), 4000) ]
print(f"base: {len(base.tokens)} tokens, {len(base.stream)} letters, seed {SEED}")

report = []
report.append("Round 20 evaluation — passage-constrained alignment")
report.append(f"base: MorphGNT ({len(base.tokens)} tokens, {len(base.stream)} letters), seed {SEED}")
report.append("synthetic pages; k=8; min-confidence=0.6; analysis with ignore-accents, adaptive tables pinned off")
report.append("")

id_stats = defaultdict(Counter)
confusion = defaultdict(Counter)
lacuna_stats = defaultdict(Counter)
safety = defaultdict(Counter)
dittography = defaultdict(Counter)
continua_stats = defaultdict(Counter)
mismatches = Counter()
analysis_buckets = defaultdict(list)  # bucket -> list of (form, gold, expected, condition)
refusal_examples = []
debug_examples = []
lacuna_debug = []
id_debug = []

for condition, params in CONDITIONS.items():
    mode = "continua" if condition == "continua" else "text"
    for trial in range(TRIALS[condition]):
        mark = trial % 3 == 0
        indices = sample_indices(rng, mark_indices, mark=mark)
        written, lacunae = damage(rng, base, parses, indices, params, pool)
        transcript = (" ".join(w.text for w in written) if mode == "text"
                      else "".join(w.text for w in written))
        true_lo = starts[written[0].index]
        true_hi = starts[written[-1].index] + len(written[-1].token.letters)

        try:
            candidate = identify(base, "".join(w.text for w in written))
        except RefusedAlignment:
            id_stats[condition]["unlocatable"] += 1
            continue
        found = candidate.position
        book_found = base.tokens[bisect_right(starts, found) - 1].ref[:2]
        book_true = base.tokens[written[0].index].ref[:2]
        if abs(found - true_lo) <= 40:
            id_stats[condition]["exact"] += 1
        elif true_lo < found <= true_hi:
            id_stats[condition]["inside"] += 1
        elif true_lo - 250 <= found < true_lo:
            id_stats[condition]["context"] += 1
        elif book_found == book_true:
            id_stats[condition]["same_book"] += 1
        else:
            id_stats[condition]["other"] += 1
        if DEBUG and abs(found - true_lo) > 40 and len(id_debug) < 12:
            stream = "".join(w.text for w in written)
            index = base.gram_index(8)
            votes = Counter()
            for position_index in range(len(stream) - 8 + 1):
                for position in index.get(stream[position_index:position_index + 8], ()):
                    votes[position - position_index] += 1
            common = 0
            while (common < len(stream) and true_lo + common < len(base.stream)
                   and stream[common] == base.stream[true_lo + common]):
                common += 1
            id_debug.append((
                condition, trial, found - true_lo, votes[true_lo], votes[found],
                round(_window_ratio(base.stream, stream, true_lo), 4), round(candidate.ratio, 4),
                written[0].text, written[0].expected,
                stream[:16], base.stream[true_lo:true_lo + 16], base.stream[found:found + 16],
                f"len {len(stream)} common {common} top {votes.most_common(3)} "
                f"idx {written[0].index}..{written[-1].index}",
            ))
        if mark:
            id_stats["mark"]["syncoptic_correct" if book_found == "02" else
                              "syncoptic_neighbor" if book_found in ("01", "03") else "syncoptic_other"] += 1
        id_stats[condition]["confidence_sum"] += candidate.ratio
        id_stats[condition]["trials"] += 1

        try:
            result = align(base, transcript, mode=mode, k=8, min_confidence=MIN_CONFIDENCE)
        except RefusedAlignment as exc:
            id_stats[condition]["refused_at_threshold"] += 1
            if len(refusal_examples) < 3:
                refusal_examples.append((condition, found, round(exc.confidence, 3)))
            continue

        detected = [r for r in result.tokens if r.cls == "lacuna"]
        lacuna_stats[condition]["expected"] += len(lacunae)
        lacuna_stats[condition]["detected"] += len(detected)
        expected_texts = Counter(letters(base.tokens[i].text) for i in lacunae)
        detected_texts = Counter(letters(r.base_text) for r in detected)
        lacuna_stats[condition]["matched"] += sum((expected_texts & detected_texts).values())
        if DEBUG:
            for text, count in list((detected_texts - expected_texts).items())[:2]:
                if len(debug_examples) < 30:
                    context = None
                    for n, record in enumerate(result.tokens):
                        if record.cls == "lacuna" and letters(record.base_text) == text:
                            window_records = result.tokens[max(0, n - 3):min(len(result.tokens), n + 3)]
                            context = [
                                (item.cls, item.token, item.base_text, item.base_ref) for item in window_records
                            ]
                            break
                    debug_examples.append((condition, "spurious-lacuna", text, count, context))
            for text, count in list((expected_texts - detected_texts).items())[:2]:
                if len(debug_examples) < 30:
                    debug_examples.append((condition, "missed-lacuna", text, count))
            if len(detected) != len(lacunae) and len(lacuna_debug) < 6:
                lacuna_debug.append((
                    condition, trial, len(lacunae), len(detected),
                    [f"{base.tokens[i].ref}:{letters(base.tokens[i].text)}" for i in lacunae],
                    [f"{r.base_ref}:{letters(r.base_text)}" for r in detected],
                ))
                if DUMP:
                    print(f"\nDUMP-LACUNA {condition} trial {trial}: records tail")
                    for record in result.tokens[-30:]:
                        print(f"    {record.cls:12} tok={record.token!r:12} base={record.base_text!r:16} ref={record.base_ref}")
                    print("  written tail:")
                    for item in written[-16:]:
                        print(f"    base={item.token.letters:16} w={item.text:12} exp={item.expected:12} idx={item.index}")

        if mode == "text":
            pair_records = [r for r in result.tokens if r.token is not None]
            if len(pair_records) != len(written):
                mismatches[condition] += abs(len(pair_records) - len(written))
            position = 0
            while position < len(written):
                item = written[position]
                record = pair_records[position]
                if item.event is not None:
                    # Dittography: which of the two identical copies is the
                    # "extra" is arbitrary; require one extra and one match.
                    partner = pair_records[position + 1] if position + 1 < len(pair_records) else None
                    classes = (record.cls, partner.cls if partner is not None else None)
                    dittography[condition]["expected"] += 1
                    if "extra" in classes and any(
                        cls in ("equal", "orthographic", "partial") for cls in classes
                    ):
                        dittography[condition]["detected"] += 1
                    position += 2
                    continue
                confusion[condition][(item.expected, record.cls)] += 1
                if item.expected == "equal" and record.cls in ("substantive", "extra"):
                    safety[condition]["untouched_invented_variant"] += 1
                if item.expected == "substantive" and record.cls in ("equal", "orthographic", "partial"):
                    safety[condition]["substantive_hidden"] += 1
                if DEBUG and len(debug_examples) < 30 and (
                    (item.expected == "equal" and record.cls in ("substantive", "extra"))
                    or (item.expected == "substantive" and record.cls != "substantive")
                    or (item.expected == "orthographic" and record.cls != "orthographic")
                ):
                    debug_examples.append((condition, item.expected, item.text, record.cls, record.base_text))
                if DUMP and not dumped and item.expected == "equal" and record.cls in ("extra", "substantive"):
                    dumped = True
                    print(f"\nDUMP {condition} trial {trial}: written {len(written)} position {position} "
                          f"true_lo {true_lo} found_delta {candidate.position - true_lo} ratio {candidate.ratio:.3f}")
                    window_lo = max(0, candidate.position - 40)
                    window_start = max(0, bisect_right(starts, window_lo) - 1)
                    print("  window head:", [(base.tokens[i].ref, base.tokens[i].letters)
                                             for i in range(window_start, window_start + 6)])
                    from morpheus_toolkit.passage import _window_ratio
                    stream = "".join(w.text for w in written)
                    index = base.gram_index(8)
                    votes = Counter()
                    for i in range(len(stream) - 8 + 1):
                        for position in index.get(stream[i:i + 8], ()):
                            votes[position - i] += 1
                    print("  top vote positions:", votes.most_common(6))
                    print(f"  votes: true_lo {votes[true_lo]}  found {votes[candidate.position]}")
                    import difflib as _difflib
                    for position in (true_lo, candidate.position):
                        lo = max(0, position - 30)
                        hi = min(len(base.stream), position + len(stream) + 30)
                        window = base.stream[lo:hi]
                        matcher = _difflib.SequenceMatcher(None, stream, window, autojunk=False)
                        blocks = matcher.get_matching_blocks()
                        total = sum(block.size for block in blocks)
                        print(f"  at {position}: ratio {_window_ratio(base.stream, stream, position):.4f} "
                              f"matched {total} blocks {len(blocks)} first_block {blocks[:3]}")
                    for k in range(max(0, position - 10), min(len(written), position + 12)):
                        rec = pair_records[k]
                        marker = " <<<" if k == position else ""
                        print(f"  w{k:3} base={written[k].token.letters:18} w={written[k].text:14} "
                              f"exp={written[k].expected:12} | rec={rec.token!r:14} cls={rec.cls:12} "
                              f"rbase={rec.base_text}{marker}")
                    seen = 0
                    center = 0
                    for n, rec in enumerate(result.tokens):
                        if rec.token is not None:
                            if seen == position:
                                center = n
                                break
                            seen += 1
                    print("  raw records:")
                    for n in range(max(0, center - 6), min(len(result.tokens), center + 10)):
                        rec = result.tokens[n]
                        print(f"    {n:3} {rec.cls:12} tok={rec.token!r:14} base={rec.base_text!r:16} ref={rec.base_ref}")
                if item.expected != "extra":
                    analysis_buckets[f"{condition}_as-is"].append((item.text, item.gold, item.expected))
                    analysis_buckets[f"{condition}_restored"].append((record.restored, item.gold, record.cls))
                position += 1
        else:
            # Attribute each written form to the record covering its letters.
            # With scriptio continua the aligner's pieces are the only
            # boundaries: an exact-span record can be scored, a wider record
            # means the piece merged neighbours, and an item crossing record
            # boundaries is split (a boundary the aligner guessed elsewhere).
            record_spans = []
            offset = 0
            for record in result.tokens:
                if record.token is None:
                    continue
                width = len(letters(record.token))
                record_spans.append((offset, offset + width, record))
                offset += width
            cursor = 0
            item_spans = []
            for item in written:
                item_spans.append((cursor, cursor + len(item.text)))
                cursor += len(item.text)
            if abs(cursor - offset) > 0:
                mismatches[condition] += abs(cursor - offset)
            seen_events = set()
            for index, item in enumerate(written):
                item_start, item_end = item_spans[index]
                if item.event is not None:
                    if item.event in seen_events:
                        continue
                    seen_events.add(item.event)
                    # Both copies of the duplication: one should be extra, the
                    # other still matched to the base token.
                    classes = set()
                    for partner in (index, min(index + 1, len(written) - 1)):
                        start, end = item_spans[partner]
                        for record_start, record_end, record in record_spans:
                            if record_start < end and record_end > start:
                                classes.add(record.cls)
                    dittography[condition]["expected"] += 1
                    if "extra" in classes and classes & {"equal", "orthographic", "partial"}:
                        dittography[condition]["detected"] += 1
                    continue
                covering = [
                    (start, end, record) for start, end, record in record_spans
                    if start < item_end and end > item_start
                ]
                classes = {record.cls for _, _, record in covering}
                if not (len(covering) == 1 and covering[0][0] == item_start and covering[0][1] == item_end):
                    continua_stats[condition]["span_shifted"] += 1
                if item.expected == "equal":
                    outcome = "same-class" if classes == {"equal"} else "over-flag"
                elif classes == {item.expected}:
                    outcome = "same-class"
                elif classes <= {"equal"}:
                    outcome = "silent"
                else:
                    outcome = "detected-other"
                continua_stats[condition][(item.expected, outcome)] += 1
                best_record, best_overlap = None, 0
                for start, end, record in covering:
                    overlap = min(end, item_end) - max(start, item_start)
                    if overlap > best_overlap:
                        best_record, best_overlap = record, overlap
                if best_record is not None and 2 * best_overlap >= item_end - item_start:
                    analysis_buckets[f"{condition}_restored"].append(
                        (best_record.restored, item.gold, best_record.cls)
                    )
                if item.expected == "equal" and classes & {"substantive", "extra"}:
                    safety[condition]["untouched_invented_variant"] += 1
                if item.expected == "substantive" and outcome == "silent":
                    safety[condition]["substantive_hidden"] += 1

report.append("1. passage identification")
for condition in CONDITIONS:
    stats = id_stats[condition]
    trials = stats["trials"] or 1
    mean_conf = stats["confidence_sum"] / trials
    report.append(
        f"   {condition:9} trials {stats['trials']:2}  exact {stats['exact']:2}  inside {stats['inside']:2}  "
        f"context {stats['context']:2}  same-book {stats['same_book']:2}  elsewhere {stats['other']:2}  "
        f"unlocatable {stats['unlocatable']}  refused@0.6 {stats['refused_at_threshold']}  "
        f"mean confidence {mean_conf:.3f}"
    )
syncoptic = id_stats["mark"]
report.append(
    f"   Mark-forced pages: correct {syncoptic['syncoptic_correct']}  synoptic-neighbour {syncoptic['syncoptic_neighbor']}  "
    f"elsewhere {syncoptic['syncoptic_other']}"
)

report.append("")
report.append("2. alignment classes (text modes: expected -> predicted, positionally matched;")
report.append("   continua: scored over the records covering each written form)")
labels = ["equal", "orthographic", "partial", "substantive", "extra"]
for condition in CONDITIONS:
    report.append(f"   [{condition}]")
    if condition == "continua":
        report.append(f"     boundary-shifted written forms: {continua_stats[condition]['span_shifted']}")
        for expected in ("equal", "orthographic", "partial", "substantive"):
            same = continua_stats[condition][(expected, "same-class")]
            other = continua_stats[condition][(expected, "detected-other")]
            silent = continua_stats[condition][(expected, "silent")]
            flagged = continua_stats[condition][(expected, "over-flag")]
            total = same + other + silent + flagged
            if not total:
                continue
            if expected == "equal":
                report.append(f"     expected equal n {total:4}  class-correct {same:4}  over-flag {flagged:3}")
            else:
                report.append(f"     expected {expected:12} n {total:4}  class-correct {same:4}  "
                              f"flagged-other {other:4}  silent {silent:3}")
    else:
        for expected in ["equal", "orthographic", "partial", "substantive"]:
            row = {label: confusion[condition][(expected, label)] for label in labels}
            total = sum(row.values())
            if total == 0:
                continue
            report.append(
                f"     expected {expected:12} n {total:4}  equal {row['equal']:4}  orth {row['orthographic']:4}  "
                f"partial {row['partial']:4}  subst {row['substantive']:4}  extra {row['extra']:4}"
            )
    stats = lacuna_stats[condition]
    report.append(f"     expected lacuna  {stats['expected']:3}  detected {stats['detected']:3}  text-matched {stats['matched']:3}")
    dit = dittography[condition]
    report.append(f"     dittography      {dit['expected']:3}  flagged with one extra copy {dit['detected']:3}")
    if mismatches[condition]:
        report.append(f"     record/written count mismatch: {mismatches[condition]}")
    stats = safety[condition]
    report.append(
        f"     safety: untouched flagged substantive/extra {stats['untouched_invented_variant']}; "
        f"substantive hidden as equal/orth/partial {stats['substantive_hidden']}"
    )

# Scrambled-text refusal check.
scrambled_refused = 0
for _ in range(8):
    indices = sample_indices(rng, mark_indices)
    written, _lac = damage(rng, base, parses, indices, CONDITIONS["heavy"], pool)
    stream = list("".join(w.text for w in written))
    rng.shuffle(stream)
    try:
        align(base, " ".join(stream), mode="text", min_confidence=MIN_CONFIDENCE)
    except RefusedAlignment:
        scrambled_refused += 1
report.append("")
report.append(f"3. scrambled-letter pages refused: {scrambled_refused}/8")
if refusal_examples:
    report.append(f"   located-but-refused examples: {refusal_examples}")

report.append("")
report.append("4. morphological payoff (top-1 top-3 accent-insensitive lemma, ignore-accents, same table)")
analyzer = Morpheus(ignore_accents=True, adaptive_tables=False, jobs=JOBS)
buckets = {}
for bucket, items in analysis_buckets.items():
    if not items:
        continue
    results = analyzer.analyze_tokens([form for form, _, _ in items])
    hits1 = [lemma_hit(result, gold, 1) for result, (_, gold, _) in zip(results, items)]
    hits3 = [lemma_hit(result, gold, 3) for result, (_, gold, _) in zip(results, items)]
    buckets[bucket] = (len(items), sum(hits1), sum(hits3))
    by_class = Counter()
    class_hits = Counter()
    for hit, (_, _, label) in zip(hits1, items):
        by_class[label] += 1
        class_hits[label] += int(hit)
    detail = "  ".join(
        f"{label} {class_hits[label]}/{by_class[label]}" for label in sorted(by_class)
    )
    report.append(f"   {bucket:24} n {len(items):5}  top-1 {100 * sum(hits1) / len(items):5.1f}%  top-3 {100 * sum(hits3) / len(items):5.1f}%")
    report.append(f"       by class: {detail}")

report.append("")
report.append(f"wall time: {time.time() - started:.0f}s")
report.append("notes: synthetic pages only (no real transcription with a checked licence was available);")
report.append("       nomina sacra are matched against the shipped abbreviation table (in-table forms injected);")
report.append("       continua records are scored by the classes of the records covering each written form:")
report.append("       a piece boundary inside a form moves its class to a neighbour (flagged, never silent).")

text = "\n".join(report)
print(text)
if len(sys.argv) > 1:
    with open(sys.argv[1], "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    print(f"\nwrote {sys.argv[1]}")
if DEBUG:
    print("\nDEBUG examples:")
    for example in debug_examples:
        print("  ", example)
    print("\nDEBUG identification offsets > 40 letters:")
    for example in id_debug:
        print("  ", example)
    print("\nDEBUG lacuna mismatches:")
    for example in lacuna_debug:
        print("  ", example[0], "trial", example[1], f"expected {example[2]} detected {example[3]}")
        print("     dropped :", example[4])
        print("     detected:", example[5])
