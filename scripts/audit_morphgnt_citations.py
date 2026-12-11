#!/usr/bin/env python3
"""Propose independently generated infinitival citations for MorphGNT verb lemmas."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import re
import subprocess
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "python"))

from morpheus_toolkit.api import Morpheus  # noqa: E402
from morpheus_toolkit.beta import from_beta, normalize_lemma, strip_homonym  # noqa: E402

STEM_FILES = ("lsj.vbs", "vbs.simp.ml", "vbs.cmp.ml", "vbs.cmp.lsj", "irreg.vbs.src")
GENERATOR_FORM = re.compile(r"^<G>([^<]+)</G>\s+(.*)")
NON_KOINE_DIALECTS = {"epic", "poetic", "doric", "aeolic", "ionic", "homeric", "boeotian"}
# Documented spelling families, kept separate from sense-changing lemma pairs.
ORTHOGRAPHIC_ALIASES = {
    "γίγνομαι": "γίνομαι", "παραγίγνομαι": "παραγίνομαι", "συγγίγνομαι": "συγγίνομαι",
    "γιγνώσκω": "γινώσκω", "ἀναγιγνώσκω": "ἀναγινώσκω", "ἐπιγιγνώσκω": "ἐπιγινώσκω",
    "ἐθέλω": "θέλω",
}


def canonical_beta(beta):
    return normalize_lemma(from_beta(strip_homonym(re.sub(r"[-^_]", "", beta))))


def lexical_key(lemma):
    return ORTHOGRAPHIC_ALIASES.get(lemma, lemma)


def target_lemmas(annotations):
    counts = Counter()
    with annotations.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            source = row["source"]
            if source["pos"] == "V-" and "target_lemma_candidate" not in row["features"]:
                counts[normalize_lemma(source["lemma"])] += 1
    return counts


def matching_stems(stemlib, wanted):
    stemsrc = stemlib / "Greek" / "stemsrc"
    for name in STEM_FILES:
        with (stemsrc / name).open(encoding="utf-8", errors="replace") as stream:
            block = []
            regular_stem = None
            for line in stream:
                if line.startswith(":le:"):
                    if len(block) > 1:
                        yield from block
                    key = line[4:].split()
                    block = [line] if key and lexical_key(canonical_beta(key[0].lstrip("!"))) in wanted else []
                    regular_stem = None
                elif block and line.lstrip("-").startswith((":vs:", ":vb:")):
                    block.append(line.lstrip("-"))
                    regular_stem = None
                elif block and line.lstrip("-").startswith(":de:"):
                    stem = line.lstrip("-")[4:].split()
                    regular_stem = stem[0] if len(stem) > 1 and stem[1] == "reg_conj" else None
                elif block and regular_stem and line.startswith(";pr"):
                    codes = set(line.split()[1:])
                    if not codes & NON_KOINE_DIALECTS:
                        block.append(f":vs:{regular_stem} w_stem\n")
                    regular_stem = None
            if len(block) > 1:
                yield from block


def generated_infinitives(morpheus_dir, wanted):
    stemlib = morpheus_dir / "stemlib"
    entries = "".join(matching_stems(stemlib, wanted))
    if not entries:
        return {}
    result = subprocess.run(
        [str(morpheus_dir / "bin" / "gener")], input=entries, capture_output=True,
        text=True, timeout=300, env={**os.environ, "MORPHLIB": str(stemlib)},
    )
    if result.returncode != 0:
        raise RuntimeError(f"gener exited with status {result.returncode}: {result.stderr[:400]}")
    forms = defaultdict(set)
    lemma = None
    for line in result.stdout.splitlines():
        if line.startswith(":le:"):
            lemma = lexical_key(canonical_beta(line[4:].split()[0]))
        elif lemma in wanted and (match := GENERATOR_FORM.match(line)):
            beta, raw = match.groups()
            codes = set(raw.split())
            if not {"pres", "inf"} <= codes:
                continue
            if codes & NON_KOINE_DIALECTS and not codes & {"attic", "koine"}:
                continue
            if "uncontr" in codes and lemma.endswith(("άω", "έω", "όω")):
                continue
            if lemma.endswith("μαι"):
                if not {"mid", "pass", "mp"} & codes:
                    continue
            elif "act" not in codes:
                continue
            form = canonical_beta(beta)
            if form:
                forms[lemma].add(form)
    return forms


def regular_infinitive_proposal(lemma):
    suffixes = {
        "άω": "ᾶν", "έω": "εῖν", "όω": "οῦν",
        "εύω": "εύειν", "ίζω": "ίζειν", "άζω": "άζειν",
        "εύομαι": "εύεσθαι",
    }
    for ending, infinitive_ending in suffixes.items():
        if lemma.endswith(ending):
            return lemma[:-len(ending)] + infinitive_ending
    if len(lemma) > 4 and lemma.endswith("ομαι") and lemma[-5] in "βγδζθκλμνξπρστφχψ":
        return lemma[:-4] + "εσθαι"
    return None


def verify_proposals(analyzer, proposals):
    by_form = defaultdict(set)
    for lemma, forms in proposals.items():
        for form in forms:
            by_form[form].add(lemma)
    supported = defaultdict(set)
    for result in analyzer.analyze_tokens(sorted(by_form)):
        for analysis in result.analyses:
            if (analysis.pos != "V" or analysis.proposed or "pres" not in analysis.features.get("tense", ())
                    or "inf" not in analysis.features.get("mood", ())):
                continue
            voice = set(analysis.features.get("voice", ()))
            lemma = lexical_key(normalize_lemma(analysis.lemma))
            if lemma not in by_form[result.token]:
                continue
            voice_matches = bool(voice & {"mid", "pass", "mp"}) if lemma.endswith("μαι") else "act" in voice
            if voice_matches:
                supported[lemma].add(result.token)
    return supported


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path, help="innovating converter annotations.jsonl")
    parser.add_argument("review_jsonl", type=Path, help="new file for independent citation proposals")
    parser.add_argument("--morpheus-dir", type=Path, default=REPO, help="directory with bin/gener, bin/cruncher, and stemlib")
    parser.add_argument("--jobs", type=int, default=1)
    args = parser.parse_args()
    try:
        root = args.morpheus_dir.resolve()
        wanted = target_lemmas(args.annotations)
        keys = {lexical_key(lemma) for lemma in wanted}
        forms = generated_infinitives(root, keys)
        combined = {lemma: set(forms.get(lemma, ())) for lemma in keys}
        for lemma in wanted:
            if proposal := regular_infinitive_proposal(lemma):
                combined[lexical_key(lemma)].add(proposal)
        analyzer = Morpheus(morpheus_dir=str(root), recovery=False, use_learned=False,
                            adaptive_tables=False, jobs=args.jobs)
        supported = verify_proposals(analyzer, combined)
        count_tokens = Counter()
        count_lemmas = Counter()
        with args.review_jsonl.open("x", encoding="utf-8") as stream:
            for lemma, tokens in wanted.most_common():
                key = lexical_key(lemma)
                candidates = sorted(supported.get(key, ()))
                status = "unique" if len(candidates) == 1 else "competing" if candidates else "unresolved"
                count_tokens[status] += tokens
                count_lemmas[status] += 1
                if candidates:
                    evidence = {form: "morpheus_stem_generation" if form in forms.get(key, ())
                                else "regular_class_ending_with_morpheus_reanalysis" for form in candidates}
                    item = {"source_lemma": lemma, "token_count": tokens, "infinitives": candidates,
                            "derivation": evidence, "status": status, "review_only": True}
                    if lemma == "δέω":
                        item["review_reason"] = "Distinguish bind, pray, and impersonal necessity before choosing a citation."
                    stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps({"missing_verb_citations": sum(wanted.values()), "lemmas": len(wanted),
                      "by_tokens": dict(count_tokens), "by_lemmas": dict(count_lemmas)}, indent=2))


if __name__ == "__main__":
    main()
