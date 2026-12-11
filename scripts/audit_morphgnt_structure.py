#!/usr/bin/env python3
"""Check selected converter links against independently supplied MACULA syntax."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import unicodedata
import xml.etree.ElementTree as ET


TOKEN_REF = re.compile(r"\S+ (\d+):(\d+)!(\d+)")


def normalized(word):
    return unicodedata.normalize("NFC", word.replace("ʼ", "’").replace("'", "’")).lower()


def syntax_words(path):
    """Read word identity and structural paths, ignoring morphology attributes."""
    tree = ET.parse(path).getroot()
    book = path.name[:2]
    verses = defaultdict(dict)
    node_number = 0

    def walk(node, parents):
        nonlocal node_number
        if node.tag in {"w", "wg"}:
            node_number += 1
            kind = node.get("class") if node.tag == "wg" else None
            rule = node.get("rule", node.get("Rule", "")) if node.tag == "wg" else ""
            parents = (*parents, (node_number, kind, node.get("role"), rule))
        if node.tag == "w":
            ref = TOKEN_REF.fullmatch(node.get("ref", ""))
            if ref and node.text:
                chapter, verse, ordinal = map(int, ref.groups())
                verses[f"{book}{chapter:02}{verse:02}"][ordinal] = normalized(node.text), parents
        for child in node:
            walk(child, parents)

    for sentence in tree.findall("sentence"):
        walk(sentence, ())
    return verses


def phrase_ids(path, kind):
    for identifier, category, _, _ in reversed(path):
        if category == "cl":
            break
        if category == kind:
            yield identifier


def grammatical_clause(path):
    return next((node for node in reversed(path) if node[1] == "cl"), None)


def shared_phrase(left, right, kind):
    return bool(set(phrase_ids(left, kind)) & set(phrase_ids(right, kind)))


def anchored_tokens(tokens, rows, aligned, category, agreement=None):
    return [j for j in tokens if j in aligned and rows[j]["source"]["pos"] in category
            and (agreement is None or agreement == rows[j]["source"]["parsing"][4:7])]


def controller_subject_in_clause(participle, subject):
    clause = grammatical_clause(participle)
    if not clause or clause not in subject:
        return False
    branch = branch_below(subject, clause)
    return branch is not None and branch[2] == "s"


def controller_in_nominal_scope(path, other):
    return any(node[1] == "np" and node in other for node in path)


def classify_link(feature, finding, row, rows, aligned):
    path = aligned[row["id"]]
    tokens = finding["tokens"]
    if feature == "adjective_role" and row["features"][feature] == "attributive":
        nouns = anchored_tokens(tokens, rows, aligned, {"N-"}, row["source"]["parsing"][4:7])
        if len(nouns) == 1:
            return "shared_noun_phrase" if shared_phrase(path, aligned[nouns[0]], "np") else "no_shared_noun_phrase"
    elif feature == "article_scope" and row["features"][feature] in {"overt_noun", "resumptive_modifier_article"}:
        nouns = anchored_tokens(tokens, rows, aligned, {"N-"}, row["source"]["parsing"][4:7])
        if len(nouns) == 1:
            return "article_and_noun_share_phrase" if shared_phrase(path, aligned[nouns[0]], "np") else "no_shared_noun_phrase"
    elif feature == "article_scope" and row["features"][feature] == "infinitive":
        verbs = [j for j in anchored_tokens(tokens, rows, aligned, {"V-"}) if rows[j]["source"]["parsing"][3] == "N"]
        if len(verbs) == 1:
            group = next((node for node in reversed(path) if node[1] == "cl" and node[3] == "DetCL"), None)
            if group:
                return "article_and_infinitive_share_clause" if group in aligned[verbs[0]] else "different_articular_clause"
            return "no_independent_articular_clause_for_source"
    elif feature == "governed_case" and all(j in aligned for j in tokens):
        candidates = [j for j in tokens if rows[j]["source"]["parsing"][4] == row["features"][feature]]
        if not candidates:
            return None
        group = next((n for n in reversed(path) if n[1] == "pp" or (n[1] == "cl" and n[3].startswith("Prep"))), None)
        if group:
            return "shared_prepositional_group" if all(group in aligned[j] for j in candidates) else "different_prepositional_group"
        return "no_prepositional_group_for_source"
    elif feature == "relative_antecedent":
        antecedent = row["features"][feature]
        if antecedent in aligned:
            clause = grammatical_clause(path)
            if clause and clause not in aligned[antecedent]:
                groups = {node[0] for node in path[:path.index(clause)] if node[1] == "np"}
                if groups.intersection(phrase_ids(aligned[antecedent], "np")):
                    return "relative_clause_inside_antecedent_phrase"
            return "no_shared_antecedent_phrase"
    elif feature == "conjunctive_type" and finding["pattern"] in {
        "finite_subordinate_clause", "hina_with_subjunctive", "overt_clausal_complement",
        "finite_comparative_or_causal_clause", "finite_temporal_or_causal_clause",
    }:
        verb = tokens[-1]
        if verb in aligned:
            group = next((n for n in reversed(path) if n[1] == "cl" and n[3] in {"sub-CL", "that-VP"}), None)
            if group:
                return "marker_and_verb_share_subordinate_group" if group in aligned[verb] else "different_subordinate_group"
            return "no_independent_subordinate_group_for_source"
    elif feature == "controller_person":
        return classify_controller(row, finding, path, rows, aligned)
    elif feature == "periphrastic_partner":
        partner = row["features"][feature]
        if partner in aligned:
            other = aligned[partner]
            left, right = grammatical_clause(path), grammatical_clause(other)
            related = (left is not None and left in other) or (right is not None and right in path)
            return "partners_share_or_nest_in_clause" if related else "different_periphrastic_clause"
    return None


def classify_controller(row, finding, path, rows, aligned):
    pattern = finding["pattern"]
    tokens = finding["tokens"]
    if pattern in {"object_controlled_participle", "object_participle_across_nominal_gap",
                   "dative_or_genitive_object_participle", "genitive_absolute"}:
        if pattern == "genitive_absolute":
            subject, verb = tokens[:2]
        else:
            verb = tokens[0]
            matching = [j for j in tokens[1:] if j in rows and rows[j]["source"]["pos"] in {"N-", "RP", "RI"}
                        and rows[j]["source"]["parsing"][4:6] == row["source"]["parsing"][4:6]]
            if len(matching) != 1:
                return None
            subject = matching[0]
        if subject not in aligned or verb not in aligned:
            return None
        subject_path = aligned[subject]
        if controller_subject_in_clause(path, subject_path) and grammatical_clause(path) not in aligned[verb]:
            return "participle_and_subject_share_clause"
        if shared_phrase(path, subject_path, "np"):
            return "participle_and_controller_share_noun_phrase"
        return "different_or_unmarked_structure"
    if pattern in {"postposed_articular_participle", "articular_participle_modifies_noun",
                   "repeated_article_with_nominal_head", "oblique_participle_with_agreeing_noun",
                   "articular_modifier_chain_participle", "articular_participle_with_embedded_object"}:
        case_number = row["source"]["parsing"][4:6]
        heads = [j for j in anchored_tokens(tokens, rows, aligned, {"N-", "A-"})
                 if rows[j]["source"]["parsing"][4:6] == case_number]
        if len(heads) == 1:
            head = aligned[heads[0]]
            if controller_subject_in_clause(path, head):
                return "controller_is_participial_clause_subject"
            return ("controller_shares_nominal_scope" if controller_in_nominal_scope(path, head)
                    else "no_shared_nominal_or_subject_scope")
        return None
    verbs = [j for j in anchored_tokens(tokens, rows, aligned, {"V-"})
             if rows[j]["source"]["parsing"][3] in "IDSO"]
    if len(verbs) != 1:
        return None
    matrix = grammatical_clause(aligned[verbs[0]])
    if matrix and matrix in path:
        return "participle_is_in_or_under_matrix_clause"
    return "different_or_unmarked_matrix_clause"


def branch_below(path, phrase):
    index = path.index(phrase)
    return path[index + 1] if index + 1 < len(path) else None


def collect_hints(rows, aligned, syntax):
    """Offer syntax evidence for unassigned roles without copying a tag."""
    xml_sizes = Counter(n[0] for verse in syntax.values() for _, path in verse.values()
                        for n in path if n[1] in {"np", "pp", "cl"})
    members = defaultdict(list)
    for token, path in aligned.items():
        for n in path:
            if n[1] in {"np", "pp", "cl"}:
                members[n[0]].append(token)

    def nearest_complete(path, category):
        return next((n for n in reversed(path) if n[1] == category
                     and len(members[n[0]]) == xml_sizes[n[0]]), None)

    def parse(token):
        return rows[token]["source"]["parsing"]

    def pos(token):
        return rows[token]["source"]["pos"]

    def agreement(token):
        return parse(token)[4:7]

    def hint(token, feature, value, pattern, evidence):
        return {"id": token, "feature": feature, "value": value, "evidence_ids": evidence,
                "pattern": pattern, "status": "review_only", "syntax_source": "MACULA Greek SBLGNT Lowfat"}

    for token, path in aligned.items():
        row = rows[token]
        source = row["source"]
        review = row["review"]
        clause = nearest_complete(path, "cl")
        noun_phrase = nearest_complete(path, "np")
        if source["pos"] in {"A-", "RD", "RI", "RR"} and "adjective_role" in review:
            branch = branch_below(path, clause) if clause else None
            if source["pos"] == "A-" and branch and branch[2] == "p":
                yield hint(token, "adjective_role", "predicative", "matrix_predicate_branch", [])
                continue
            if not noun_phrase or "-" in agreement(token):
                continue
            noun = [j for j in members[noun_phrase[0]]
                    if pos(j) == "N-" and agreement(j) == agreement(token)
                    and noun_phrase[0] in set(phrase_ids(aligned[j], "np"))]
            if len(noun) == 1 and noun_phrase[0] in set(phrase_ids(path, "np")):
                yield hint(token, "adjective_role", "attributive", "agreeing_overt_noun_in_phrase", noun)
            elif not noun and noun_phrase[3] == "DetAdj":
                articles = [j for j in members[noun_phrase[0]] if pos(j) == "RA" and agreement(j) == agreement(token)]
                if len(articles) == 1:
                    yield hint(token, "adjective_role", "substantive", "articular_adjective_phrase", articles)
        elif source["pos"] == "RA" and "article_scope_and_function" in review:
            if noun_phrase and noun_phrase[0] in set(phrase_ids(path, "np")):
                nominal = [j for j in members[noun_phrase[0]]
                           if agreement(j) == agreement(token) and noun_phrase[0] in set(phrase_ids(aligned[j], "np"))]
                nouns = [j for j in nominal if pos(j) == "N-"]
                adjectives = [j for j in nominal if pos(j) in {"A-", "RD", "RI"}]
                if len(nouns) == 1:
                    yield hint(token, "article_scope", "overt_noun", "agreeing_noun_in_phrase", nouns)
                elif not nouns and len(adjectives) == 1 and noun_phrase[3] == "DetAdj":
                    yield hint(token, "article_scope", "substantive_adjective", "articular_adjective_phrase", adjectives)
            if clause and clause[3] == "DetCL":
                verbs = [j for j in members[clause[0]] if pos(j) == "V-" and parse(j)[3] in "NP"]
                if len(verbs) != 1:
                    continue
                v = verbs[0]
                if parse(v)[3] == "P" and agreement(v) == agreement(token):
                    yield hint(token, "article_scope", "headless_participle", "articular_participial_clause", [v])
                elif parse(v)[3] == "N" and agreement(token) in {"NSN", "GSN", "DSN", "ASN"}:
                    yield hint(token, "article_scope", "infinitive", "articular_infinitival_clause", [v])
        elif source["pos"] == "V-" and parse(token)[3] == "P" and "participle_controller" in review:
            branch = branch_below(path, clause) if clause else None
            if not branch or branch[2] != "v":
                continue
            subjects = []
            for j in members[clause[0]]:
                subject_branch = branch_below(aligned[j], clause)
                if (not subject_branch or subject_branch[2] != "s" or pos(j) not in {"N-", "RP"}
                        or parse(j)[4:6] != parse(token)[4:6]
                        or parse(j)[6] not in {parse(token)[6], "-"}):
                    continue
                person = "3" if pos(j) == "N-" else rows[j]["features"].get("person")
                if person:
                    subjects.append((j, person))
            if len(subjects) == 1:
                yield hint(token, "controller_person", subjects[0][1], "agreeing_overt_participial_subject", [subjects[0][0]])
        elif source["pos"] == "P-" and "governed_case" in review:
            phrase = nearest_complete(path, "pp")
            if not phrase:
                continue
            branch = branch_below(path, phrase)
            candidates = [j for j in members[phrase[0]]
                          if j != token and branch_below(aligned[j], phrase) != branch
                          and pos(j) in {"N-", "RP", "RA", "RD", "RI"} and parse(j)[4] in "AGD"]
            if candidates and len({parse(j)[4] for j in candidates}) == 1:
                head = candidates[0]
                yield hint(token, "governed_case", parse(head)[4], "overt_complement_in_prepositional_phrase", [head])


DISAGREEMENT = ("no_", "different_")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("annotations", type=Path)
    parser.add_argument("xml_dir", type=Path, help="MACULA SBLGNT Lowfat XML directory")
    parser.add_argument("--hints-jsonl", type=Path, help="new file with optional syntax hints for unassigned features")
    parser.add_argument("--disagreements-jsonl", type=Path, help="new file for nonmatching structural checks")
    args = parser.parse_args()
    books = {p.name[:2]: p for p in args.xml_dir.glob("[0-9][0-9]-*.xml")}
    if not books:
        parser.error("no numbered Lowfat XML book files found")
    candidates = defaultdict(list)
    with args.annotations.open(encoding="utf-8") as stream:
        for line in stream:
            row = json.loads(line)
            ref = row["source"]["reference"]
            if ref[:2] in books:
                candidates[ref[:2]].append(row)
    counts = defaultdict(Counter)
    hints = []
    total = aligned_count = 0
    disagreements = []
    for book, path in sorted(books.items()):
        syntax = syntax_words(path)
        rows = {row["id"]: row for row in candidates[book]}
        verse_rows = defaultdict(list)
        for row in rows.values():
            verse_rows[row["source"]["reference"]].append(row)
        aligned = {}
        for ref, verses in verse_rows.items():
            words = syntax.get(ref, {})
            if len(words) != len(verses):
                continue
            if all(i in words and words[i][0] == normalized(row["source"]["word"])
                   for i, row in enumerate(verses, 1)):
                aligned.update((row["id"], words[i][1]) for i, row in enumerate(verses, 1))
        total += len(rows)
        aligned_count += len(aligned)
        for token in aligned:
            row = rows[token]
            for feature, finding in row.get("context", {}).items():
                outcome = classify_link(feature, finding, row, rows, aligned)
                if outcome:
                    counts[f"{feature}:{finding['pattern']}"][outcome] += 1
                    if args.disagreements_jsonl and outcome.startswith(DISAGREEMENT):
                        disagreements.append({
                            "id": token, "word": row["source"]["word"], "feature": feature,
                            "value": row["features"][feature], "pattern": finding["pattern"],
                            "evidence_ids": finding["tokens"], "structural_comparison": outcome,
                        })
        if args.hints_jsonl:
            hints.extend(collect_hints(rows, aligned, syntax))
    for path, items in ((args.hints_jsonl, hints), (args.disagreements_jsonl, disagreements)):
        if path:
            with path.open("x", encoding="utf-8") as stream:
                for item in items:
                    stream.write(json.dumps(item, ensure_ascii=False) + "\n")
    print(json.dumps({"source_tokens_in_books": total, "exact_verse_aligned_tokens": aligned_count,
                      "review_only_hints": dict(Counter(item["feature"] for item in hints)),
                      "structural_checks": dict(sorted(counts.items()))}, indent=2))


if __name__ == "__main__":
    main()
