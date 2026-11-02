# PROIEL GNT schema — v0

**Status:** v0 (2026-11-02)  
**Target:** PROIEL XML 2.1, new source `sblgnt`  
**Plan:** [`proiel-gnt-plan.md`](proiel-gnt-plan.md)

This is the data model for the clean-license SBLGNT treebank. It is deliberately
small: tokens, sentences, chapters, the PROIEL annotation block, and a sidecar
for provenance that PROIEL XML 2.1 cannot carry per token.

---

## 1. File shape

```text
proiel schema-version="2.1"
  annotation
    relations
    parts-of-speech
    morphology
    information-statuses
  source id="sblgnt" language="grc"
    title, author, citation-part, date, license, license-url, ...
    div id="1"
      title "Matthew 1"
      sentence id="1" status="unannotated|annotated|reviewed"
        token id="1" form="..." lemma="..." part-of-speech="..." morphology="..."
              citation-part="MATT 1.1" presentation-after=" "
        token id="2" ... head-id="1" relation="sub" information-status="new"
```

One `source` per release. Divs are chapters. Sentences are syntactic units, not
verses. Token IDs are assigned once and never renumbered.

---

## 2. Identifiers

- **Source:** `sblgnt` (stable). A future edition gets a new source ID, not a
  new file with the same ID.
- **Div:** non-negative integer, unique within source. Stable across releases.
- **Sentence:** non-negative integer, unique within source. Stable across
  releases. A sentence may span verses.
- **Token:** non-negative integer, unique within source. Stable across
  releases. Empty tokens also get IDs.
- **Alignment:** `alignment-id` is reserved for our own editions/variants.
  Do **not** put PROIEL `alignment-id` values in a shipped file.

---

## 3. Source metadata

Required by the schema and the plan:

- `title` — "The Greek New Testament (SBLGNT)".
- `citation-part` — "SBLGNT".
- `language` — `grc`.

Recommended:

- `author` — "SBLGNT / MorphGNT".
- `date` — release date (ISO 8601).
- `license` — "CC BY-SA 4.0" for the annotation; include the SBLGNT and
  MorphGNT attribution in the README.
- `license-url` — the release license URL.
- `reference-system` — "Standard biblical reference system".
- `editor` — "MorphGNT 6.12" plus the release editor.
- `electronic-text-title`, `electronic-text-original-url` — SBLGNT/MorphGNT.

Do not add PROIEL metadata or PROIEL-derived provenance.

---

## 4. Token attributes

| Attribute | Required | Notes |
|---|---|---|
| `id` | yes | stable integer |
| `form` | yes unless empty token | SBLGNT surface form, no punctuation/editorial marks |
| `lemma` | yes for non-empty | our lemma convention (MorphGNT default) |
| `part-of-speech` | yes for non-empty | PROIEL inventory |
| `morphology` | yes for non-empty | 10 fields, see §5 |
| `citation-part` | yes for non-empty | `MATT 1.1`, `ROM 1.1`, … |
| `head-id` | annotated only | dependency head |
| `relation` | annotated only | PROIEL relation |
| `information-status` | gold tier | PROIEL inventory |
| `presentation-after` | recommended | punctuation and spacing |
| `presentation-before` | optional | leading punctuation/spacing |
| `empty-token-sort` | empty tokens | `P`, `V`, or `C` |

Punctuation is **not** a token. It lives in `presentation-after` (and
`presentation-before` where needed).

---

## 5. Morphology

The 10 fields, in order:

```text
person number tense mood voice gender case degree strength inflection
```

Values are the PROIEL 2.1 inventory. Our converter emits:

- MorphGNT order `person tense voice mood case number gender degree` is
  reordered to PROIEL order;
- `strength` is `-` for Greek;
- `inflection` is `i` for inflecting forms and `n` for non-inflecting forms;
- adjectives use positive degree `p` when MorphGNT has `-`;
- articles/pronouns use combined gender `o` in genitive/dative where applicable;
- pronoun person is inferred from the lemma for common pronouns.

Known mapping losses are listed in [`proiel-gnt-plan.md`](proiel-gnt-plan.md) §5.6.
Corrections go through the review queue, not silent rewrites.

---

## 6. POS

Use the PROIEL 2.1 inventory:

`A- C- Df Dq Du F- G- I- Ma Mo N- Nb Ne Pc Pd Pi Pk Pp Pr Ps Pt Px Py R- S- V- X-`

The converter maps MorphGNT conservatively:

| MorphGNT | PROIEL default | Review target |
|---|---|---|
| `N-` | `Nb` | `Ne` for proper names |
| `A-` | `A-` | `Px`/`Ma`/`Mo`/`Nb` for substantival/numeral uses |
| `C-` | `C-` | `G-` subjunction, `Df` adverb |
| `D-` | `Df` | `Dq`/`Du` relative/interrogative |
| `X-` | `X-` | `Df`/`I-`/`C-`/`G-` as appropriate |
| `RI` | `Pi` | `Px` indefinite |
| `RP` | `Pp` | `Pk`/`Ps`/`Pt`/`Pc` |
| `RA` | `S-` | `Pp` when article functions as pronoun |

---

## 7. Sentence status and provenance

- `status="unannotated"` — tokens have lemma/POS/morphology only.
- `status="annotated"` — heads/relations added; not yet reviewed.
- `status="reviewed"` — adjudicated/reviewed.
- `annotated-by` / `reviewed-by` — optional per-sentence attribution (2.1).
- Token-level provenance is a sidecar JSONL:

```json
{"token_id": 1, "source": "human|parser|llm|mapping", "confidence": 0.97,
 "review_status": "reviewed", "note": "optional"}
```

Sidecar files live next to the XML with the same base name:
`<release>.tokens.jsonl`.

---

## 8. Empty tokens

- `empty-token-sort="P"` — pro-drop subject.
- `empty-token-sort="V"` — null verb.
- `empty-token-sort="C"` — null conjunction.
- Empty tokens have `id`, `citation-part`, `head-id`, `relation`, and optional
  `information-status`, but no `form`, `lemma`, `part-of-speech`, or
  `morphology`.
- v0 policy: include empty tokens only when they are needed for a relation.
  Optional pro-drop subjects may be omitted; document the choice in the release
  notes.

---

## 9. Annotation block

The `<annotation>` block is generated from the PROIEL 2.1 defaults in
`python/morpheus_toolkit/proiel.py`. It contains:

- 24 relations, with primary/secondary flags;
- 27 parts of speech;
- 10 morphology fields with their allowed values;
- 13 information statuses.

Do not edit the block by hand. If a relation or tag is missing, add it to the
Python tables and regenerate.

---

## 10. Validation

Every release must pass:

```bash
scripts/validate_proiel_gnt.py data/proiel/sblgnt.xml \
    --schema /path/to/proiel-2.1.xsd
```

The validator checks:

- XML parses and the root/version are correct;
- required source metadata;
- unique div/sentence/token IDs;
- token form/lemma/POS/morphology/citation;
- relation and information-status vocabularies;
- annotated sentences have exactly one root and valid, acyclic heads;
- unannotated sentences carry no heads/relations;
- optional `xmllint --schema` validation.

`proiel validate` from `proiel-cli` is the external check; use it before a
release when available.

---

## 11. CoNLL-U view

CoNLL-U is a *view*, not the authoritative source. Columns:

1. ID — sentence-local index
2. FORM
3. LEMMA
4. UPOS — mapped from PROIEL POS
5. XPOS — PROIEL POS
6. FEATS — mapped from morphology
7. HEAD — sentence-local head index (0 for root)
8. DEPREL — PROIEL relation
9. DEPS — `_`
10. MISC — `TokenId=...|SentenceId=...|Citation=...` plus `InfoStatus=...`
    when present

The `TokenId`/`SentenceId` fields are the stable link back to the XML, so a
CoNLL-U annotation can be merged with `scripts/apply_proiel_conllu.py`. The
authoritative file remains PROIEL XML; CoNLL-U is regenerated.

---

## 12. Versioning

- `schema_version` in the annotation sidecar (`proiel-gnt-v0`).
- Release tag: `proiel-gnt-v0.1`, etc.
- Never change an existing token/sentence ID silently.
- If the base edition changes, create a new source ID and an alignment mapping;
  do not overwrite the old source.
