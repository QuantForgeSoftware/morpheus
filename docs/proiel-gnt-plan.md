# PROIEL GNT — Route 3 plan (clean-license SBLGNT treebank)

**Status:** draft for review (2026-11-02)  
**Decision:** Route 3 — independent annotation. PROIEL is used for **evaluation only**, never as imported annotation.  
**Pilot:** 2–3 weeks, gate before scale-out.  
**Related:** [`agnt-syntax-plan.md`](agnt-syntax-plan.md), [`proiel-gnt-schema.md`](proiel-gnt-schema.md), [`proiel-gnt-guidelines.md`](proiel-gnt-guidelines.md), [`../README.md`](../README.md), [`../python/README.md`](../python/README.md), [`../todo.md`](../todo.md), [`../lessons.md`](../lessons.md)

This plan turns the Greek New Testament into a **PROIEL XML 2.1** treebank without
importing PROIEL's CC BY-NC-SA annotation. The format is PROIEL XML; the
annotation is ours. PROIEL's `greek-nt` is a held-out evaluation reference kept
in `tmp/`, not a source of committed data.

Nothing here overrides the standing constraints in [`../todo.md`](../todo.md):
PROIEL-derived content stays out of committed files, no Latin work, no GitHub
Actions/CI runs, and private/restricted corpora stay in `tmp/`.

## Work log — 2026-11-02

- Built the Phase-2 converter, validator, CoNLL-U view, tests, schema v0, and
  guidelines v0.
- Converted the full MorphGNT GNT: **260 divs, 10,511 sentences, 137,554
  tokens**; `xmllint` schema validation passes.
- Converted the pilot sample: **6 divs, 152 sentences, 2,710 tokens**; schema
  validation passes.
- Added a PROIEL-only evaluation harness; current mapping baseline on aligned
  tokens is **88.9% POS / 90.9% morphology** (full GNT) and **91.5% POS / 90.6%
  morphology** (pilot).
- Added the CoNLL-U ↔ PROIEL XML annotation merge path
  (`scripts/apply_proiel_conllu.py`) and tested it on a small annotated Mark 1
  sentence.
- Pilot report: `tmp/proiel/pilot-report.md`.
- Still to do: actual syntax/information-status annotation, empty-token support,
  parser/AI baseline, annotation merge path, and `proiel-cli` validation under
  Ruby ≥ 3.0.

---

## 1. Why Route 3

Three routes were considered:

| Route | Description | Reason not chosen |
|---|---|---|
| A | Complete the existing PROIEL Tischendorf GNT | Cheapest, but Tischendorf text and NC-SA output |
| B | Adapt our GNT, import PROIEL annotation, fill gaps | Fast, but the derivative is CC BY-NC-SA 4.0 |
| **C / Route 3** | **Independent annotation of our GNT; PROIEL evaluation only** | **Chosen: clean license, control, reusable output** |

Route 3 costs more annotation time, but it gives:

- a cleanly licensed GNT treebank (data CC BY-SA 4.0, code MIT, subject to
  counsel);
- a text and lemma convention we control;
- no NC-SA contamination from PROIEL;
- an artifact that can be extended to the LXX/Fathers without a license fork;
- a defensible evaluation story: PROIEL is external, not a source.

The trade-off is explicit: we forgo ~93% of the syntactic annotation that could
have been projected from PROIEL and must produce it ourselves.

---

## 2. Scope

### In scope

- The **SBLGNT/MorphGNT** Greek New Testament (137,554 tokens in MorphGNT 6.12).
- A new PROIEL XML 2.1 `source` (working id: `sblgnt`) with:
  - books → divs (chapters) → sentences → tokens;
  - lemma, PROIEL part of speech, 10-field morphology;
  - dependency heads and PROIEL relations;
  - empty tokens for pro-drop, null verbs, null conjunctions;
  - information status;
  - `citation-part` (verse reference), presentation punctuation/spacing;
  - annotation status and provenance.
- A gold pilot and a gold/silver release strategy.
- CoNLL-U and CoNLL-X exports.
- Validation, documentation, tests, and a clean license/provenance record.

### Out of scope

- Completing PROIEL's Tischendorf treebank.
- Importing PROIEL dependency arcs, lemmas, POS tags, or information status.
- Training a shipped model on PROIEL data.
- The LXX and Apostolic Fathers (separate AGNT plan).
- Full semantic roles, RST discourse trees, or speech-act annotation.
- Latin.

---

## 3. What “done” means

A released PROIEL XML 2.1 source that:

- covers all 27 books and 137,554 MorphGNT tokens (plus documented empty tokens);
- passes `proiel validate` with no errors;
- has a gold tier for a defined subset and a silver tier for the rest;
- exports to CoNLL-U/CoNLL-X and round-trips through the PROIEL toolchain;
- has a documented annotation manual, mapping table, provenance record, and
  license;
- can be evaluated against PROIEL without containing PROIEL-derived material.

“Done” is not “every token human-gold.” Gold is a stratified sample and a
prioritized book set; silver is the full corpus; bronze is automatic only.

---

## 4. Data and licensing

### Base text and morphology

- **Text:** SBLGNT, CC BY 4.0 (SBLGNT EULA). Attribute the edition.
- **Morphology seed:** MorphGNT 6.12 tags, CC BY-SA 3.0, plus the Morpheus
  toolkit where a form is missing.
- **Lemmas:** MorphGNT convention by default. Document deviations.
- **AGNT:** optional. If AGNT ownership closes, AGNT may replace/augment the
  morphology layer, but AGNT-derived material stays separately labeled until its
  license is settled. Do not mix AGNT and MorphGNT lemmas silently.
- **Public-domain fallback:** if SBLGNT text licensing becomes a problem, use a
  public-domain edition (Tischendorf, Westcott-Hort, or Byzantine) as the base
  and keep SBLGNT as an aligned edition. This is an open decision.

### PROIEL

- PROIEL treebank data is **CC BY-NC-SA 4.0**.
- Permitted use in this plan: **evaluation only**, in `tmp/`, with aggregate
  metrics reported in docs.
- Not permitted in committed files: PROIEL token data, projected arcs, derived
  mapping tables, or model artifacts trained on PROIEL for a shipped model.
- Do not embed PROIEL `alignment-id` links in the released XML. Keep evaluation
  alignments in `tmp/`.

### Commit-safe training data

Use only treebanks whose licenses permit the intended release:

- **AGDT / AGLDT v2.1 Greek** — CC BY-SA 3.0 US.
- **PapyGreek Treebanks** — CC BY-SA 4.0.
- **OGA (Opera Graeca Adnotata)** — CC BY-SA 4.0.
- **UD `grc_perseus`** — verify the current license before use; it is derived
  from AGLDT/Perseus and is normally CC BY-SA.
- **PROIEL / UD `grc_proiel`** — evaluation only; do not train a shipped model
  on it without written permission.

### Output license

- **Data:** CC BY-SA 4.0 (or a compatible license chosen with counsel).
- **Code:** MIT.
- **Attribution:** SBLGNT, MorphGNT, any treebank used for training, annotators,
  and the PROIEL format/schema.
- **Legal review:** confirm CC BY 4.0 (SBLGNT) + CC BY-SA 3.0 (MorphGNT) +
  CC BY-SA 4.0 (output) compatibility before release.

---

## 5. Target format and data model

Use **PROIEL XML 2.1** (current released schema). Do not target unreleased 3.0
features.

### 5.1 Structure

```text
proiel
  annotation
    relations, parts-of-speech, morphology, information-statuses
  source id="sblgnt" language="grc"
    div id="..." title="Matthew 1"
      sentence id="..." status="annotated|reviewed"
        token id="..." form="..." lemma="..." part-of-speech="..." morphology="..."
              citation-part="MATT 1.1" head-id="..." relation="..."
              information-status="..." presentation-after="..."
        token ... (empty token, no form)
```

### 5.2 Token model

Required/expected fields:

- `id` — stable integer within the source; never renumber after release.
- `form` — SBLGNT surface form; omitted for empty tokens.
- `lemma` — our lemma convention.
- `part-of-speech` — PROIEL inventory (`Nb`, `Ne`, `V-`, `S-`, etc.).
- `morphology` — 10 fields: person, number, tense, mood, voice, gender, case,
  degree, strength, inflection.
- `citation-part` — `MATT 1.1`, `ROM 1.1`, etc.
- `head-id` — dependency head; absent only for the virtual root.
- `relation` — PROIEL relation.
- `information-status` — optional but expected for the gold tier.
- `presentation-after` / `presentation-before` — punctuation and spacing.
- `empty-token-sort` — `P`, `V`, or `C` for empty tokens.
- `alignment-id` — only for our own editions/variants, not PROIEL.

### 5.3 Divs, sentences, punctuation

- Divs correspond to chapters, with `title` = `Matthew 1`, etc.
- Sentences are syntactic units, not verse units. They may cross verse
  boundaries; `citation-part` preserves verse references.
- Punctuation is **not** in the dependency graph. Store it in
  `presentation-after`/`presentation-before`.
- Sentence IDs are stable; sentence status is `unannotated`, `annotated`, or
  `reviewed`.

### 5.4 Empty tokens

PROIEL uses empty tokens for pro-drop subjects, null verbs, and null
conjunctions. Policy for v1:

- Include **null verbs and null conjunctions** where the syntax requires them.
- Include **pro-drop subjects** where needed to express the `sub` relation.
- Do not invent empty tokens that do not affect the graph.
- Record the policy and the rate; the pilot will measure cost.

### 5.5 Information status

Use the PROIEL default inventory:

`old`, `new`, `old_inact`, `acc_gen`, `acc_inf`, `acc_sit`, `non_spec`,
`non_spec_old`, `non_spec_inf`, `kind`, `quant`, `info_unannotatable`,
`no_info_status`.

Annotate full information status in the pilot. If IAA is below 0.60, ship v1
syntax-only and defer information status to v2 rather than shipping noise.

### 5.6 POS and morphology mapping

Start from MorphGNT and map to PROIEL. A simple baseline on aligned PROIEL data
scores about **86% POS** and **84% morphology** exact match, so expect a review
queue, not a one-pass conversion.

Known pain points:

| MorphGNT | PROIEL | Issue |
|---|---|---|
| `N-` | `Nb` / `Ne` | proper vs common noun (≈3,650 tokens) |
| `C-` | `C-` / `G-` / `Df` | conjunction vs subjunction vs adverb (≈7,500) |
| `A-` | `A-` / `Px` / `Ma` / `Mo` / `Nb` | pronominal, numeral, substantival (≈2,700) |
| `X-` | `Df` / `I-` / `C-` / `G-` | no PROIEL particle category |
| `RI` | `Pi` / `Px` | interrogative vs indefinite |
| `RP` | `Pp` / `Pk` / `Ps` / `Pt` / `Pc` | personal/reflexive/possessive/reciprocal |
| `RA` | `S-` or `Pp` | article vs article-used-as-pronoun |
| `D-` | `Df` / `Dq` / `Du` | plain/relative/interrogative adverb |
| Morphology | 10 fields | reorder 8→10; add strength/inflection; combined gender/case; person on pronouns; positive degree `p`; middle/passive `e` |

Use a rule table plus a learned correction model trained on commit-safe data.
Every correction is queued for human review.

---

## 6. Annotation standard

- **Dependency model:** PROIEL default relations. Do not invent a new relation
  unless the pilot proves the inventory inadequate; document any extension in
  the `<annotation>` block.
- **Sentence segmentation:** start from SBLGNT punctuation and verse boundaries;
  annotators adjust to syntactic sentences. Measure boundary F1 in the pilot.
- **Tokenization:** SBLGNT/MorphGNT tokens; do not split except where required
  by the syntax. Record splits and merges.
- **Lemmas:** MorphGNT convention; document AGNT/Morpheus deviations.
- **Empty tokens:** policy above; measure rate.
- **Information status:** PROIEL inventory; optional in v1 if IAA fails.
- **Annotation status:** every sentence `annotated` or `reviewed`; record
  `annotated-by`, `reviewed-by`, dates.
- **Provenance:** per-sentence `annotated-by`/`reviewed-by`; token-level
  provenance in a sidecar JSONL (`source=human|parser|llm`, confidence,
  review-status) because PROIEL XML 2.1 has no per-token provenance field.

---

## 7. Tooling and repository layout

### New modules

```text
python/morpheus_toolkit/proiel.py       # model, POS/morphology mapping, XML I/O
python/morpheus_toolkit/proiel_eval.py  # PROIEL evaluation reader (tmp only)
scripts/build_proiel_gnt.py             # MorphGNT -> PROIEL XML
scripts/validate_proiel_gnt.py          # schema + graph checks, CoNLL-U view
scripts/apply_proiel_conllu.py          # CoNLL-U annotation -> PROIEL XML
scripts/eval_proiel_gnt.py              # LAS/UAS, POS/morphology, IAA
python/tests/test_proiel.py             # mapping, XML, validation fixtures
docs/proiel-gnt-schema.md               # v0 schema (Phase 1)
docs/proiel-gnt-guidelines.md           # annotation manual (Phase 1)
data/proiel/                            # clean-license releases only
tmp/proiel/                             # PROIEL eval data, pilot scratch
```

### Toolchain

```bash
gem install proiel-cli
proiel validate data/proiel/sblgnt.xml
proiel convert conll-u data/proiel/sblgnt.xml > tmp/sblgnt.conllu
proiel convert conll-x data/proiel/sblgnt.xml > tmp/sblgnt.conll
```

Validation is local; do not add CI.

### Tests

- POS/morphology mapping table tests.
- XML schema validation on a fixture.
- Round-trip `proiel convert proielxml`.
- Graph integrity: one virtual root, acyclic, all heads valid, relations in the
  annotation schema, no punctuation tokens.
- CoNLL-U export column check.
- Sentence/token ID stability across rebuilds.

---

## 8. Roadmap

Checkboxes are the working roadmap. IDs are stable for issue tracking.

### Phase 0 — Rights, edition, and data audit

- [x] **P0.1** Confirm SBLGNT text and MorphGNT tag licenses; record attribution
      requirements. (SBLGNT CC BY 4.0; MorphGNT tags CC BY-SA 3.0.)
- [x] **P0.2** Decide the base edition: SBLGNT (default) or a public-domain
      edition if licensing requires it. (SBLGNT is the default; public-domain
      fallback remains open.)
- [x] **P0.3** Decide whether AGNT is an optional morphology seed or excluded;
      keep AGNT-derived material separately labeled. (Optional, separate.)
- [x] **P0.4** Confirm the commit-safe training set (AGDT, PapyGreek, OGA,
      UD `grc_perseus`) and the PROIEL evaluation-only rule.
- [ ] **P0.5** Write the provenance/license matrix and the go/no-go memo.
- [ ] **P0.6** Confirm output license with counsel (data CC BY-SA 4.0, code MIT).

**Done when:** the edition, input licenses, output license, and PROIEL boundary
are written down.

### Phase 1 — Schema and annotation guidelines

- [x] **P1.1** Write `docs/proiel-gnt-schema.md`: source/div/sentence/token
      model, IDs, status, provenance, sidecar format.
- [x] **P1.2** Write `docs/proiel-gnt-guidelines.md`: sentence segmentation,
      clause structure, PROIEL relations, empty tokens, information status.
- [x] **P1.3** Define the tokenization policy (SBLGNT tokens, splits/merges,
      crasis, elision).
- [x] **P1.4** Define the empty-token policy (null verbs/conjunctions; optional
      pro-drop subjects).
- [x] **P1.5** Define the information-status policy and the fallback if IAA is
      low.
- [x] **P1.6** Write the MorphGNT→PROIEL POS/morphology mapping table and the
      review rules.
- [x] **P1.7** Define gold/silver/bronze tiers and the adjudication workflow.
- [ ] **P1.8** Choose the annotation tool (INCEpTION or equivalent) and the
      CoNLL-U/PROIEL XML exchange path.
- [x] **P1.9** Freeze schema v0 and guidelines v0 before the pilot.

**Done when:** schema v0 and guidelines v0 exist, with worked examples.

### Phase 2 — Converter and validator

- [x] **P2.1** Read MorphGNT files into book/chapter/verse token records.
- [x] **P2.2** Map MorphGNT POS/parse to PROIEL POS/morphology; emit a review
      queue for low-confidence mappings. (Mapping + evaluation done; the
      low-confidence queue is deferred to P4.4.)
- [ ] **P2.3** Build divs (chapters) and sentence records from punctuation and
      verse boundaries; allow manual sentence splits/merges. (Automatic
      segmentation done; manual split/merge tooling pending.)
- [x] **P2.4** Write PROIEL XML 2.1 with stable IDs, `citation-part`,
      presentation punctuation, and annotation status.
- [ ] **P2.5** Add an empty-token model and ID allocation.
- [x] **P2.6** Wrap `proiel validate` and graph-integrity checks. (Local
      validator + `xmllint`; `proiel-cli` still needs Ruby ≥ 3.0.)
- [ ] **P2.7** Export CoNLL-U and CoNLL-X; round-trip test. (CoNLL-U done;
      CoNLL-X/round-trip pending.)
- [ ] **P2.8** Add fixture tests for a chapter with pro-drop, crasis, and
      punctuation. (Basic fixtures done; pro-drop/crasis fixture pending.)
- [x] **P2.9** Document known losses and mapping deviations.

**Done when:** a full MorphGNT chapter converts, validates, and exports.

### Phase 3 — 2–3 week pilot (gate)

- [x] **P3.1** Select the pilot sample (see §9).
- [x] **P3.2** Convert and sentence-segment the sample.
- [ ] **P3.3** Annotate syntax and information status to guidelines v0.
- [ ] **P3.4** Double-annotate the overlap; adjudicate disagreements.
- [ ] **P3.5** Run the parser/AI pre-annotation baseline and measure correction
      rate.
- [x] **P3.6** Validate every file with `proiel validate`; run graph checks.
      (Local validator + `xmllint`; `proiel-cli` pending Ruby ≥ 3.0.)
- [ ] **P3.7** Measure the pilot metrics in §9.5.
- [ ] **P3.8** Write the pilot report and go/no-go memo. (Implementation report
      is in `tmp/proiel/pilot-report.md`; annotation pilot pending.)
- [ ] **P3.9** Revise schema/guidelines to v1 before scale-out.

**Done when:** metrics meet the gates in §9.5, or the plan is revised and the
pilot repeated on a smaller sample.

### Phase 4 — Automation and baselines

- [ ] **P4.1** Train/adapt a dependency parser on commit-safe treebanks only
      (AGDT, PapyGreek, OGA, UD `grc_perseus`).
- [ ] **P4.2** Add AI pre-annotation with structured output, multiple model
      families, and a disagreement queue.
- [ ] **P4.3** Add active learning: low-confidence sentences and ambiguous
      relations first.
- [ ] **P4.4** Add a morphology/POS correction model and review queue.
- [ ] **P4.5** Calibrate parser/AI confidence and expose abstention.
- [ ] **P4.6** Evaluate on PROIEL in `tmp/` only; report aggregate LAS/UAS and
      convention differences.
- [ ] **P4.7** Write the automation report: LAS/UAS, clause-boundary F1,
      correction rate, human-review rate.

**Done when:** pre-annotation measurably reduces human effort and its accuracy is
documented.

### Phase 5 — Scale-out

- [ ] **P5.1** Full silver annotation for all 27 books.
- [ ] **P5.2** Gold pilot release: the pilot books, double-annotated and
      adjudicated.
- [ ] **P5.3** Gold priority books: Gospels, Romans, selected epistles,
      Revelation; expand as funding allows.
- [ ] **P5.4** Gold sample for the remaining books (stratified by genre).
- [ ] **P5.5** Quality control: IAA, adjudication, spot checks, errata.
- [ ] **P5.6** Provenance: per-sentence annotator/reviewer; token-level sidecar.
- [ ] **P5.7** Freeze IDs and publish a versioned release.

**Done when:** full silver + defined gold tiers are released.

### Phase 6 — Validation and release

- [ ] **P6.1** `proiel validate` all files; graph integrity 100%.
- [ ] **P6.2** CoNLL-U and CoNLL-X exports; round-trip check.
- [ ] **P6.3** Documentation: schema, guidelines, mapping table, known losses.
- [ ] **P6.4** License/attribution file and citation.
- [ ] **P6.5** Release with DOI/version tag.

**Done when:** the release is citable, reproducible, and schema-valid.

### Phase 7 — Maintenance

- [ ] **P7.1** Errata queue and correction releases.
- [ ] **P7.2** Schema-version migration policy.
- [ ] **P7.3** Re-run the license matrix when adding editions/treebanks.
- [ ] **P7.4** Annual review against PROIEL schema and treebank updates.

---

## 9. Pilot protocol (2–3 weeks)

### 9.1 Goal

Decide whether the full Route 3 estimate is credible. The pilot is a **gate**,
not a demo. It measures annotation throughput, agreement, parser usefulness,
mapping correction rate, and validation friction on a genre-stratified sample.

### 9.2 Sample

Target ~2,500–3,000 tokens.

| Genre | Passage | Approx. tokens |
|---|---|---:|
| Narrative | Mark 1 | 700 |
| Argument | Romans 1 | 500 |
| Epistle | 1 John 1 | 250 |
| Dense epistle | 2 Peter 1 | 400 |
| Vision | Revelation 1 | 500 |
| Paraenesis | James 1 | 400 |

Double-annotate **Mark 1:1–20** and **Romans 1:1–15** (~500–700 tokens) for IAA.
The rest gets one annotator plus adjudication of flagged sentences.

### 9.3 Roles

- **Domain lead** — guidelines, adjudication, final calls.
- **NLP engineer** — converter, validator, parser/AI baseline, metrics.
- **Two annotators** — syntax + information status; one may be an AI-assisted
  annotator, but human–human IAA is preferred for the overlap.
- **IP advisor** — part-time; license review only.

### 9.4 Schedule

**Week 1 — setup and overlap**

- Convert the sample to PROIEL XML; validate.
- Freeze schema v0/guidelines v0.
- Annotate the 500–700-token overlap with two annotators.
- Run `proiel validate` after each batch; log every schema/graph error.

**Week 2 — main annotation and parser baseline**

- Annotate the remaining ~2,000–2,300 tokens.
- Run the parser/AI pre-annotation on the sample; measure corrections per 1,000
  tokens.
- Measure sentence-boundary F1 against adjudicated gold.
- Keep a time log per passage and per layer.

**Week 3 — adjudication and report**

- Adjudicate disagreements; compute IAA.
- Recompute throughput, correction rate, and extrapolated effort.
- Write `tmp/proiel/pilot-report.md` and the go/no-go memo.
- Update schema/guidelines to v1.

### 9.5 Metrics and gates

| Metric | Target | If missed |
|---|---|---|
| `proiel validate` errors | 0 | fix converter/schema before proceeding |
| Graph integrity | 100% | fix tooling/guidelines |
| Syntax IAA (heads/relations) | α ≥ 0.70 | revise guidelines; repeat overlap |
| Information-status IAA | α ≥ 0.60 | defer info status to v2 |
| Sentence-boundary F1 | ≥ 0.90 | improve segmentation rules/tooling |
| Morphology correction rate | ≤ 15% | improve mapping table/model |
| Throughput, syntax + info | ≥ 100 tokens/hour | adjust scope or automation |
| Throughput, syntax only | ≥ 150 tokens/hour | adjust scope or automation |
| Parser LAS on pilot | baseline; target ≥ 70% | more manual review; retrain |
| Extrapolated full effort | 24–36 pm without AI / 10–16 pm with AI | re-scope gold/silver tiers |

### 9.6 Pilot deliverables

- `docs/proiel-gnt-schema.md` v0
- `docs/proiel-gnt-guidelines.md` v0
- `scripts/build_proiel_gnt.py`, `scripts/validate_proiel_gnt.py`,
  `scripts/eval_proiel_gnt.py`
- Pilot XML + CoNLL-U in `tmp/proiel/pilot/` (or `data/proiel/pilot/` only if
  the license is settled)
- `tmp/proiel/pilot-report.md` with metrics, time logs, and error taxonomy
- Go/no-go memo

### 9.7 Go/no-go rules

- **Go** if validation is clean, IAA meets the gates, throughput is at or above
  the thresholds, and the parser/AI reduces correction time.
- **Go with reduced scope** if information-status IAA is low: ship syntax-only
  v1 and defer information status.
- **No-go / repeat** if syntax IAA < 0.70 or throughput < 100 tokens/hour:
  revise guidelines/tooling, shrink the sample, and repeat the pilot before
  scaling.

---

## 10. Effort and timeline

The earlier desk estimate was 18–30 person-months; the work breakdown below is
more conservative. The pilot decides which end is real.

| Phase | Effort (person-months) | Calendar |
|---|---:|---:|
| Phase 0 — rights/edition/data | 1–2 | 2–4 weeks |
| Phase 1 — schema/guidelines | 2–4 | 1–2 months |
| Phase 2 — converter/validator | 3–5 | 2–3 months |
| Phase 3 — 2–3 week pilot | 1–2 | 2–3 weeks |
| Phase 4 — automation/parser/AI | 4–6 | 2–3 months |
| Phase 5 — scale-out | 12–20 manual / 4–8 with AI | 6–12 months |
| Phase 6 — validation/release | 2–3 | 1–2 months |
| **Total** | **24–36 without AI / 10–16 with AI** | **12–24 months** |

Assumptions:

- Experienced Greek annotator throughput: 100–150 tokens/hour for syntax;
  information status adds 30–50%.
- Double annotation + adjudication on the gold sample: 2–2.5×.
- AI pre-annotation reduces human time by 40–60% on the automated portion, not
  on adjudication.
- Machine-readable MorphGNT and a working converter; no edition-alignment
  project (Route 3 uses SBLGNT only).
- No rights/legal surprises.

With 2–3 FTE and AI pre-annotation, a first usable release is **9–15 months**.
Solo + unlimited AI is plausible in **9–15 months for an AI-verified layer plus
sampled human gold**, and **12–18 months** for broader human gold. Without AI,
expect **18–24 months** with 2–3 FTE.

---

## 11. Evaluation

### Intrinsic

- `proiel validate` and graph integrity.
- POS/morphology mapping accuracy against a manually corrected sample.
- Sentence-boundary F1.
- Syntax IAA (heads/relations).
- Information-status IAA.
- Parser LAS/UAS on held-out pilot sentences.
- Correction rate: edits per 1,000 pre-annotated tokens.

### External (PROIEL, `tmp/` only)

- Align our source to PROIEL `greek-nt` by verse and normalized form in `tmp/`.
- Report LAS/UAS and POS/morphology agreement on shared tokens.
- Separate **convention differences** (lemma heads, pronoun lemmas, spelling)
  from true errors before drawing conclusions.
- Do not commit PROIEL data or derived alignment tables; aggregate metrics in
  docs are fine.

### Extrinsic

- Search queries: “every purpose clause,” “every subject pro-drop,” “every
  articular participle,” “every periphrastic,” “every information-status
  `new` token.”
- Reader/annotation usability: can a scholar find and verify a construction?

---

## 12. Risks and mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| PROIEL license contamination | cannot ship clean output | evaluation-only rule; `tmp/`; no committed derived data; no shipped model trained on PROIEL |
| SBLGNT/MorphGNT license mismatch | release blocked | legal review; public-domain base fallback |
| Annotation subjectivity | low IAA, slow scale | guidelines, double annotation, adjudication, confidence |
| Parser domain shift | poor pre-annotation | train on commit-safe Koine/classical treebanks; evaluate on pilot |
| Sentence segmentation | invalid/awkward graphs | explicit guidelines; measure boundary F1 |
| Empty-token policy | graph inconsistency | freeze policy in Phase 1; measure rate |
| Information-status cost | scope creep | pilot gate; defer to v2 if IAA < 0.60 |
| Tokenization/lemma drift | broken IDs/alignment | stable IDs; sidecar provenance; versioned releases |
| Cost overrun | incomplete release | gold sample + silver full; prioritize books |
| AI overconfidence | silent errors | human review; multi-model consensus; no AI-only gold |

---

## 13. First 90 days

- [ ] **D1–D14:** P0.1–P0.6; confirm licenses, edition, output license, PROIEL
      boundary.
- [ ] **D1–D21:** P1.1–P1.6; draft schema v0 and guidelines v0.
- [ ] **D15–D35:** P2.1–P2.6; convert Mark 1 and validate.
- [ ] **D22–D35:** P3.1–P3.2; select and convert the pilot sample.
- [ ] **D36–D56:** P3.3–P3.7; annotate, double-annotate, run parser baseline,
      measure metrics.
- [ ] **D57–D63:** P3.8–P3.9; pilot report and go/no-go.
- [ ] **D64–D90:** If go, start P4.1–P4.2 and full-corpus conversion; if no-go,
      revise guidelines and repeat a smaller pilot.

---

## 14. Open decisions

1. **Base edition:** SBLGNT (default) or a public-domain edition for simpler
   licensing?
2. **AGNT:** optional morphology seed, or excluded from this artifact?
3. **Information status:** full v1, or syntax-only v1 with info status in v2?
4. **Empty tokens:** include optional pro-drop subjects, or only intrinsic null
   verbs/conjunctions?
5. **Gold coverage:** which books get full human gold first?
6. **AI:** which model families, what provenance, and what human-review rate?
7. **Output license:** CC BY-SA 4.0, dual license, or another arrangement?
8. **Evaluation:** which PROIEL metrics are reported publicly, and in what
   aggregate form?

---

## 15. References

- PROIEL development guide: <https://dev.syntacticus.org/development-guide/>
- PROIEL XML 2.1 schema: <https://github.com/syntacticus/syntacticus-treebank-data/blob/master/proiel.xsd>
- Syntacticus treebank data: <https://github.com/syntacticus/syntacticus-treebank-data>
- PROIEL CLI: `gem install proiel-cli`; commands `proiel validate`,
  `proiel convert conll-u`, `proiel convert conll-x`.
- MorphGNT SBLGNT: <https://github.com/MorphGNT/sblgnt>
- SBLGNT license: <https://sblgnt.com/license/>
- AGNT syntax/discourse plan: [`agnt-syntax-plan.md`](agnt-syntax-plan.md)
- Commit-safe treebanks: AGDT/AGLDT (`PerseusDL/treebank_data`), PapyGreek
  Treebanks, OGA (`OperaGraecaAdnotata/OGA`), UD `grc_perseus`.
- Existing repo assets: `python/morpheus_toolkit/morphgnt.py`,
  `python/morpheus_toolkit/passage.py`, `tmp/proiel/eval_proiel_nt.py`,
  `scripts/agreement_report.py`.

---

## 16. Standing constraints

- PROIEL-derived content stays out of committed files; evaluation only, in
  `tmp/`; aggregate metrics in docs are allowed.
- Do not train a shipped model on PROIEL/UD `grc_proiel` without written
  permission.
- No Latin work.
- No GitHub Actions/CI runs; pushes use `[skip ci]`.
- Private/restricted corpora (TLG/PHI, AGNT until cleared) stay in `tmp/`.
- Keep the existing LXX/AF column formats backward compatible; this is a new
  artifact.
- Freeze token/sentence IDs at release; never renumber silently.
