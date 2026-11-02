# AGNT syntax/discourse layer — plan

**Status:** draft for review (2026-11-02)  
**Scope:** a machine-readable syntactic, discourse, and (later) semantic layer over AGNT, projected to the LXX and Apostolic Fathers  
**Related:** [`../README.md`](../README.md), [`../python/README.md`](../python/README.md), [`../todo.md`](../todo.md), [`../lessons.md`](../lessons.md), [`csntm-morphology-demo.md`](csntm-morphology-demo.md)

This is a plan, not an implementation commitment. Nothing here overrides the
standing constraints in [`../todo.md`](../todo.md): PROIEL-derived content stays
measurement-only until permission is in writing, no Latin work, no GitHub
Actions/CI runs, and private/restricted corpora stay in `tmp/`.

---

## 1. The key framing

**AGNT is not a syntax/discourse treebank.** It is:

- a **word-level morphological tag** (`N-NM-S`, `VIAA--3S`, `DNMS`, `AB`, `CS`, …);
- a **word-level functional/discourse tag** — the complex tags (`^`, `&`, `/`,
  `!`, `+`, `-`) and the conjunction/particle subtypes (`CC`, `CH`, `CS`,
  `QN`, `QS`, `QT`, `QV`, `ABR`, …);
- a **prose appendix** explaining the analysis, not a formal graph;
- lemmas, English reference glosses (ERG/PERG), and textual references;
- six NT texts: Classic/GNT3, AGNT4, BYZAGNT, AGNT5, AGNT-NA28, AGNT-WH.

There is no hidden clause tree, dependency graph, or discourse segment table to
extract. Producing the layer is therefore two jobs:

1. **Formalize what AGNT already encodes.** This is substantial and cheap. The
   complex tags already carry function, ambiguity, crasis, periphrasis,
   correlatives, headless-article flags, relative antecedents, and
   conjunction/particle prominence.
2. **Add what AGNT does not encode:** sentence/clause spans, dependency or
   constituency structure, discourse segments, interpropositional relations,
   information structure, and (later) semantic roles and speech acts.

Phase 2 below is the highest-return work. It can start as soon as the data
inventory and rights position are clear, before any new annotation is hired.

### Assumptions

- A machine-readable AGNT export exists (Classic and/or Revised), or the
  internal working analysis can be recovered. If only the printed book exists,
  add a data-entry/OCR phase.
- The ownership/rights position can be resolved well enough to ship the layer,
  or the AGNT-derived part stays separate from the open release.
- One domain lead, one NLP/data engineer, and two annotators are available for
  the pilot; scale-out depends on funding.
- UD v2 for syntax and a shallow PDTB-style inventory for discourse are
  acceptable v1 standards.

---

## 2. Goals and non-goals

### Goals

- Produce a **text-neutral, edition-aware** annotation layer keyed to
  `book/chapter/verse/word` and character spans, not to one edition's token
  string.
- Formalize AGNT Classic and Revised tags into a validated, round-trippable
  data model.
- Add a **UD-style syntactic layer** and a **shallow discourse layer** to the
  NT first, then project them to the LXX and Fathers.
- Ship **gold** for a stratified sample and **silver** for full corpora, with
  explicit provenance and confidence.
- Integrate with `morpheus-toolkit` and the `lxx` / `apostolic-fathers`
  annotation pipelines without breaking their existing column formats.
- Keep the licensing story clean: separate AGNT-derived, treebank-derived, and
  independently annotated material.

### Non-goals (v1)

- Full manual gold annotation of the whole LXX (623,685 tokens).
- Full RST discourse trees, complete semantic role labeling, or a full
  proposition bank.
- A new morphological analyzer. Morphology comes from AGNT + Morpheus.
- Redistribution of the base Greek texts (GNT3/4/5, NA28, Byzantine,
  Westcott-Hort). The layer is annotations keyed to references.
- Mixing Classic, Revised, and Innovating tags in one column without an
  explicit crosswalk.

---

## 3. Recommended scope

**Do the NT first.** That is where AGNT data, the AGNT appendix, and NT
treebanks exist. Then project the schema to the LXX and Fathers with automatic
pre-annotation plus a stratified gold sample.

| Tier | NT | LXX | Fathers |
|---|---|---|---|
| Morphology | AGNT + MorphGNT | Morpheus (existing) | Morpheus/MorphGNT (existing) |
| Syntax | gold sample → full silver/gold | silver + 5–10% gold sample | silver + sampled gold |
| Discourse | gold sample → full silver/gold | projected + sampled gold | projected + sampled gold |
| Semantics | later | later | later |

**Do not plan full manual gold for the LXX.** At 623K tokens, double annotation
plus adjudication is roughly 5–7 person-years. Full silver plus a 5–10% gold
sample is the realistic target.

---

## 4. Target layer

Four sublayers; v1 ships 1–3.

| Layer | Content | Primary source |
|---|---|---|
| 1. Token/morphology | token ID, ref, form, lemma, POS, features, AGNT simple tag, confidence | AGNT + Morpheus |
| 2. Syntax | sentence/clause spans, heads, UD dependencies, clause type, phrase structure | new annotation + parsers |
| 3. Discourse | connective sense, clause/segment relations, prominence (`CC/CS/CH`), information structure | AGNT complex tags + new annotation |
| 4. Semantic/pragmatic | propositions, predicate-argument roles, speech acts, lexical glosses | later; AGNT ERG/PERG + syntax |

### 4.1 Record shapes

**Token**

```text
id, ref, char_span, form, normalized, lemma, upos, xpos, feats,
agnt_simple, agnt_complex, head, deprel, clause_id, sentence_id,
discourse_id, confidence, source, review_status
```

**Sentence**

```text
id, span, type (declarative/interrogative/imperative/etc.),
quotation (bool), speaker, addressee, parent
```

**Clause**

```text
id, span, predicate, type (main/coordinate/subordinate/relative/
participial/infinitive/nominalized), relation, prominence (CC/CS/CH),
connective, parent_clause
```

**Discourse segment**

```text
id, span, relation, nucleus/satellite (optional), topic, focus, parent
```

**Edge**

```text
type (periphrasis/crasis/ambiguity/antecedent/correlative/apposition),
source, target, provenance
```

**Annotation metadata**

```text
source (agnt-classic | agnt-revised | manual | parser | llm | silver),
confidence, annotator, review_status, agnt_edition, schema_version
```

### 4.2 Formats

- **CoNLL-U** for the syntactic backbone (the repo's treebank evaluators
  already read CoNLL-family data). Add `MISC` keys:
  `Ref=`, `Sentence=`, `Clause=`, `Discourse=`, `AGNT=`, `Confidence=`,
  `Source=`.
- **JSONL** for richer records. Prefer one file per layer
  (`tokens.jsonl`, `clauses.jsonl`, `discourse.jsonl`) plus a document-level
  JSON manifest, so callers can stream tokens without loading the graph.
- **AGNT export**: simple/complex tag string per token, plus lemma and
  ERG/PERG only if ANLEX rights are cleared.
- **Text-neutral alignment**: store `ref` and `char_span`; store edition
  variants as diffs against a base layer, not duplicated full layers.

---

## 5. Roadmap

Checkboxes are the working roadmap. IDs are stable for issue tracking.

| Phase | Outcome | Gate |
|---|---|---|
| 0 | rights matrix + data inventory + v1 scope | can ship / cannot ship decision |
| 1 | schema v0 + guidelines v0 + tooling | schema frozen |
| 2 | formalized AGNT tag layer (MVP) | validated, round-trippable, exportable |
| 3 | pilot gold + IAA + guidelines v1 | IAA targets met |
| 4 | pre-annotation + parser/classifier baselines | documented accuracy + review rate |
| 5 | NT gold/silver + LXX/AF silver + sampled gold | tiered release |
| 6 | toolkit/CLI/LXX/AF integration | versioned release |
| 7 | errata + rights + annual review | maintenance |

### Phase 0 — Rights and data audit

- [ ] **A0.1** Build the chain-of-title file: Friberg rights/trustees,
      electronic-agent interests, publisher rights (Baker/Trafford), ANLEX,
      contributors, and any assignments or licenses.
- [ ] **A0.2** Inventory every AGNT edition and format: Classic/GNT3, AGNT4,
      BYZAGNT, AGNT5, AGNT-NA28, AGNT-WH. Record encoding, tokenization,
      reference scheme, and whether lemmas/ERG/PERG are present.
- [ ] **A0.3** Determine whether the internal **“working analysis”** (the fuller
      analysis behind the published simplified tags) survives, and in what
      format.
- [ ] **A0.4** Audit the base-text rights separately (GNT3/4/5, NA28, Byzantine,
      Westcott-Hort) and confirm the layer can be text-neutral.
- [ ] **A0.5** Audit third-party annotation rights: MorphGNT/CCAT, PapyGreek,
      AGDT, OGA, PROIEL, Gorman. Mark each as shippable, measurement-only, or
      excluded.
- [ ] **A0.6** Decide the release license and contributor terms (data and code)
      with an IP advisor.
- [ ] **A0.7** Write a short go/no-go memo: what can ship, what must stay in
      `tmp/`, and what needs written permission.
- [ ] **A0.8** Freeze the scope for v1: NT first, Classic as functional seed,
      Revised as interoperability target, Innovating kept separate.

**Done when:** there is a written data inventory, a rights matrix, a release
license decision, and an explicit v1 scope.

### Phase 1 — Schema and annotation guidelines

- [ ] **A1.1** Write `docs/agnt-layer-schema.md`: token/sentence/clause/
      segment/edge records, ID rules, span rules, provenance fields, versioning.
- [ ] **A1.2** Write the AGNT↔UD mapping: simple tag fields to `UPOS`/`FEATS`,
      complex tags to `MISC.AGNT` and functional labels, and the documented
      lossy cases (dual, degree, interjections, determiner/pronoun splits).
- [ ] **A1.3** Write the discourse guidelines: clause boundaries, clause types,
      connective senses, prominence (`CC/CS/CH`), relation inventory, and
      AGNT’s own definitions from the appendix.
- [ ] **A1.4** Decide the discourse standard: shallow PDTB-style relations for
      v1; RST and full semantic roles deferred.
- [ ] **A1.5** Decide information structure: defer in v1; plan PROIEL-style
      topic/focus for v2 only if permission allows.
- [ ] **A1.6** Define the gold/silver/bronze tiers and the review/adjudication
      workflow.
- [ ] **A1.7** Choose the annotation tool (INCEpTION or equivalent) and the
      export path to CoNLL-U/JSONL.
- [ ] **A1.8** Freeze schema v0 and guidelines v0 before pilot annotation.
- [ ] **A1.9** Define the **AI-verified gold** protocol: model families,
      consensus rule, disagreement queue, adjudication policy, spot-check rate,
      and the release label that distinguishes it from human gold.

**Done when:** schema v0 and guidelines v0 exist, with worked examples and a
declared list of deferred questions.

### Phase 2 — AGNT formalization (MVP)

- [ ] **A2.1** Implement `agnt.py`: parse and encode simple tags for the seven
      categories (`N`, `V`, `A`, `D`, `P`, `C`, `Q`) with the published slot
      order.
- [ ] **A2.2** Implement the complex-tag grammar: `^`, `&`, `/`, `!`, `+`,
      `-`; enforce precedence (`&`/`^` bind tighter than `!`/`/`;
      `X/Y^Z` = `X/(Y^Z)`; `A&B/C&D` = `(A&B)/(C&D)`).
- [ ] **A2.3** Preserve alternatives and ambiguity. Do not collapse `/` or `!`
      into a single reading.
- [ ] **A2.4** Decode the fields consumers need: `simple_tag`,
      `alternatives`, `form_tag`, `function_tag`, `crasis_components`,
      `periphrasis`, `antecedent`, `prominence`, `connective_type`.
- [ ] **A2.5** Add round-trip tests: string → AST → string must be identical
      for every tag in the inventory.
- [ ] **A2.6** Validate every tag against the appendix chart; emit a report of
      unknown symbols, malformed tags, and category/slot errors.
- [ ] **A2.7** Produce a Classic↔Revised diff report: which complex tags are
      lost in the simplified electronic form, and which are recoverable from
      the working analysis.
- [ ] **A2.8** Align tokens to the AGNT references and base text; record
      character spans and edition-variant diffs.
- [ ] **A2.9** Export the formalized layer to JSONL and CoNLL-U.
- [ ] **A2.10** Render a small human-readable proof on John 3:16 and Mark 1:
      tag, decoded function, alternatives, and prominence.
- [ ] **A2.11** Write the MVP acceptance report: coverage, unknown-tag count,
      round-trip pass rate, Classic/Revised diffs, and known losses.

**Done when:** the NT AGNT tag layer is machine-readable, validated,
round-trippable, and exportable. No new manual syntax annotation is required for
this phase.

### Phase 3 — Pilot gold

- [ ] **A3.1** Select the pilot: 10–15K tokens across genres.
      NT candidates: Mark 1–4, Romans 1–8, 1 John, Revelation 1–3.
      LXX candidates: Genesis 1–11, Psalms 1–20, Isaiah 1–12, 1 Maccabees 1–4.
      AF candidates: 1 Clement 1–20, Didache 1–16, Martyrdom of Polycarp.
      Pick 2–3 chapters per genre for the core pilot; extend only if IAA is
      healthy.
- [ ] **A3.2** Annotate sentence boundaries, clause boundaries, clause type,
      heads, and UD dependencies with two annotators.
- [ ] **A3.3** Annotate connective senses and clause/segment relations with the
      same two annotators.
- [ ] **A3.4** Double-annotate at least 20% of the pilot; adjudicate all
      disagreements weekly.
- [ ] **A3.5** Measure IAA: target α ≥ 0.70 for syntax, α ≥ 0.60 for discourse
      relations. Record the actual values and the disagreement taxonomy.
- [ ] **A3.6** Revise guidelines v0 → v1 from the pilot; freeze before
      scale-out.
- [ ] **A3.7** Publish a pilot gold release (or an internal snapshot if rights
      are not yet cleared).
- [ ] **A3.8** Write the pilot report: throughput (tokens/hour), cost,
      ambiguity hotspots, and what automation can safely pre-annotate.

**Done when:** pilot gold is adjudicated, IAA is measured, guidelines v1 are
frozen, and the automation targets are known.

### Phase 4 — Automation and baselines

- [ ] **A4.1** Establish the morphology baseline from AGNT + Morpheus; do not
      retrain morphology in this program unless a specific gap appears.
- [ ] **A4.2** Train/adapt a UD parser on `grc_perseus`, `grc_proiel`,
      PapyGreek, AGDT, and OGA; evaluate on held-out NT and Koine.
- [ ] **A4.3** Add a sentence/clause segmenter seeded from punctuation, finite
      verbs, subordinators, and source verse boundaries.
- [ ] **A4.4** Build the connective lexicon from AGNT appendix lists 3–6;
      classify `CC/CS/CH` and `QN/QS/QT/QV` with rules plus a context model.
- [ ] **A4.5** Add a shallow discourse relation classifier seeded from the
      AGNT rules (result → `CH`, purpose → `CS`, `γάρ` → usually `CS`,
      `δέ` → context-dependent).
- [ ] **A4.6** Add an LLM-assisted pre-annotation path with mandatory human
      review, explicit provenance, and no model output labeled gold.
- [ ] **A4.7** Build the active-learning queue: low-confidence clause
      boundaries, connectives, and function tags first.
- [ ] **A4.8** Calibrate per-layer confidence; expose abstention where the
      layer is unreliable.
- [ ] **A4.9** Write the automation report: parser LAS/UAS, clause-boundary F1,
      connective accuracy, and the human-review rate needed for silver.
- [ ] **A4.10** Implement the **AI-verified gold** pipeline: multi-model
      annotation, consensus, disagreement extraction, adjudication queue, and
      stratified spot checks. Label it distinctly from human gold in every
      export.

**Done when:** a pre-annotation pipeline exists that measurably reduces manual
effort without hiding errors, and its accuracy is documented.

### Phase 5 — Scale-out

- [ ] **A5.1** NT syntax/discourse silver for the full corpus.
- [ ] **A5.2** NT gold for a prioritized subset (Gospels, Romans, selected
      epistles, Revelation); expand as funding allows.
- [ ] **A5.3** LXX silver for the full Swete/First1K text; project
      syntax/discourse from the NT/classical models and OGA where available.
- [ ] **A5.4** LXX gold sample: 5–10% stratified by genre (Torah, Psalms,
      Prophets, Wisdom, historiography).
- [ ] **A5.5** AF silver for the full corpus; gold sample across letter,
      manual, and narrative genres.
- [ ] **A5.6** Add edition-variant handling: one base layer plus diffs for the
      AGNT editions and LXX/AF source editions.
- [ ] **A5.7** Run extrinsic evaluations: “purpose clause,” “articular
      participle used substantivally,” “periphrastic,” “headless relative,”
      “topic shift,” and participant tracking.
- [ ] **A5.8** Release tiered data with provenance, confidence, and a
      documented errata process.

**Done when:** NT and sampled LXX/AF gold are released, full-corpus silver is
available, and the layer is usable for search and reading.

### Phase 6 — Integration and release

- [ ] **A6.1** Add `morpheus_toolkit` modules: `document.py`, `agnt.py`,
      `syntax.py`, `discourse.py`, `formats.py`.
- [ ] **A6.2** Add CLI flags: `--syntax`, `--discourse`,
      `--format jsonl|conllu|agnt`.
- [ ] **A6.3** Extend the JSONL schema without breaking existing
      `token`/`beta`/`analyses` records.
- [ ] **A6.4** Add a syntax/discourse sidecar to `scripts/build_morph_lxx.py`
      and `scripts/build_morph_af.py`; keep the existing TSV columns unchanged.
- [ ] **A6.5** Add `scripts/build_agnt_layer.py`,
      `scripts/annotate_syntax.py`, `scripts/eval_syntax.py`.
- [ ] **A6.6** Add evaluation tests against UD/PROIEL/PapyGreek/AGDT/OGA where
      licenses permit.
- [ ] **A6.7** Publish `docs/agnt-layer-schema.md`, guidelines v1, and a
      reproducibility guide.
- [ ] **A6.8** Cut a versioned release with DOI/Zenodo, citation, and a
      changelog.

**Done when:** the toolkit emits the layer, the LXX/AF repos can consume it, and
the release is citable and reproducible.

### Phase 7 — Governance and maintenance

- [ ] **A7.1** Maintain an errata queue and a schema-version migration policy.
- [ ] **A7.2** Keep contributor agreements and attribution current.
- [ ] **A7.3** Re-run the rights matrix whenever a new edition or treebank is
      added.
- [ ] **A7.4** Review the layer annually against AGNT appendix revisions and
      new treebank releases.

---

## 6. Technical design notes

### 6.1 AGNT tags

Simple categories and slot order (Revised/Classic chart):

| Category | Slot order | Example |
|---|---|---|
| Nominal | subcategory, case, gender, person, number | `N-NM-S` |
| Verbal | mood, tense, voice, case, gender, person, number | `VIAA--3S` |
| Adjectival | subcategory, type, case, gender, person, number | `A--AM-S`, `AP-AM-S` |
| Determiner | case, gender, number | `DNMS`, `DAMS` |
| Prepositional | case | `PA` |
| Conjunctive | type | `CS`, `CC`, `CH` |
| Particle | type | `QN`, `QS`, `QT`, `QV` |

Complex operators:

- `^` — “used as”: form tag first, function tag second.
- `&` — crasis / two components.
- `/` — alternatives; preserve both.
- `!` — alternatives tied to accent or punctuation.
- `+` — close relationship / periphrasis / correlative / headless article /
  incorporated antecedent.
- `-` — relative pronoun with no antecedent.

Precedence: `&` and `^` bind tighter than `!` and `/`. `X/Y^Z` is
`X/(Y^Z)`; `A&B/C&D` is `(A&B)/(C&D)`. Encode this in the parser and test it.

### 6.2 Syntax

Use **Universal Dependencies v2** as the backbone, aligned with the existing
`grc_perseus` / `grc_proiel` conventions. Keep the AGNT tag in `MISC` and add
AGNT-derived labels where they are more precise than UD:

- `advcl:cond`, `advcl:purpose`, `advcl:cause`, `advcl:concession`,
  `advcl:temporal`;
- `acl:relcl`, `acl:headless`;
- `xcomp` / `ccomp` for complement clauses;
- `conj` plus a discourse relation in `MISC` for coordination.

Do not invent a new dependency scheme if UD can express it. Document every
extension.

### 6.3 Discourse

Use a shallow **PDTB-style** relation set for v1:

`ground/reason`, `inference/result`, `purpose`, `condition`, `concession`,
`contrast`, `temporal`, `elaboration`, `summary`, `alternative`, `background`.

Map AGNT’s prominence labels:

- `CS` — subordinate clause; purpose is always `CS`.
- `CH` — superordinate/hyperordinate clause; result is always `CH`.
- `CC` — coordinate.
- `ABR` — adverbial relative, tied to a nominal antecedent.
- `QN/QS/QT/QV` — negative, sentential, interrogative, verbal particles.

Use the AGNT definitions as the first rule table, then let a context model
disambiguate `δέ`, `καί`, `γάρ`, `οὖν`, `ὥστε`, etc.

### 6.4 Semantic layer (deferred)

Once syntax and discourse are stable, add:

- propositions / predicate-argument structure;
- semantic roles (agent, patient, recipient, instrument, location, time,
  manner, purpose, cause);
- speech acts (statement, question, command, request);
- lexical glosses (AGNT ERG/PERG, only if ANLEX rights are cleared).

Do not let this expand v1.

---

## 7. Pilot corpora

Core pilot: 10–15K tokens, 2–3 chapters per genre. Candidates:

| Corpus | Genre | Candidate books |
|---|---|---|
| NT | narrative | Mark 1–4 |
| NT | argument | Romans 1–8 |
| NT | epistle | 1 John |
| NT | vision | Revelation 1–3 |
| LXX | narrative | Genesis 1–11 |
| LXX | poetry | Psalms 1–20 |
| LXX | prophecy | Isaiah 1–12 |
| LXX | historiography | 1 Maccabees 1–4 |
| AF | letter | 1 Clement 1–20 |
| AF | manual | Didache 1–16 |
| AF | narrative | Martyrdom of Polycarp |

The point is genre coverage, not coverage of every book. Expand only after IAA
is healthy and the automation baseline is measured.

---

## 8. Automation and baselines

- **Morphology:** AGNT + Morpheus. Do not retrain morphology in this program
  unless a specific gap appears.
- **Syntax:** train/adapt a UD parser on `grc_perseus`, `grc_proiel`,
  PapyGreek, AGDT, and OGA. Evaluate on held-out NT and Koine. Use OGA as
  silver for LXX/Fathers where it covers the text.
- **Discourse:** rule table from the AGNT appendix, plus a context classifier
  trained on the pilot; LLM pre-annotation only with human review.
- **Active learning:** prioritize low-confidence clause boundaries, connective
  senses, and ambiguous function tags.
- **Provenance:** every record carries `source`, `confidence`,
  `review_status`, and `schema_version`. Model output is never labeled gold.

---

## 9. Evaluation

| Dimension | Metric | Target |
|---|---|---|
| Syntax | UAS / LAS on held-out UD/PROIEL/PapyGreek | establish baseline, then improve |
| Clause boundaries | F1 vs gold | ≥ 0.90 on gold sample |
| Clause type | accuracy | ≥ 0.85 on gold sample |
| Connective sense | accuracy vs AGNT NT labels | ≥ 0.85 |
| Discourse relations | F1 vs gold | ≥ 0.60, with IAA reported |
| IAA — syntax | Krippendorff’s α | ≥ 0.70 |
| IAA — discourse | Krippendorff’s α | ≥ 0.60 |
| Coverage | tokens with a layer record | 100% (with confidence/abstention) |

Also run extrinsic checks: search for purpose clauses, articular participles
used substantivally, periphrastics, headless relatives, topic shifts, and
participant tracking.

---

## 10. Rights and licensing

Ownership of AGNT does not automatically clear everything. The audit must
cover:

- Friberg rights/trustees and the AGNT project’s royalty structure;
- the electronic-agent interests (Bits & Bytes / John Hughes, and the original
  Silver Mountain Software interest);
- Baker/Trafford rights in the printed edition and appendix;
- **ANLEX** rights, separate from AGNT (including Neva Miller’s contribution);
- base-text rights: GNT3/4/5, NA28, Byzantine, Westcott-Hort;
- CCAT/MorphGNT lineage and derivative obligations;
- third-party treebanks: PROIEL is CC BY-NC-SA (measurement-only unless
  permission), PapyGreek/AGDT/OGA are CC BY-SA, Gorman may be NC.

Recommended release shape if the rights are clear:

- **data:** CC BY-SA 4.0 (or a compatible license chosen with the other
  rights holders);
- **code:** MIT;
- **text-neutral:** annotations keyed to references and spans; do not
  redistribute the base Greek texts;
- **provenance:** credit AGNT/ANLEX, the treebanks, and annotators;
- **CLA:** contributor license agreement for annotators;
- **separation:** if ANLEX or PROIEL rights are not cleared, keep those out of
  the shipped layer.

Until the rights matrix is signed off, AGNT-derived material stays in `tmp/`
and is not committed.

---

## 11. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Incomplete chain of title | cannot ship AGNT-derived data | legal audit before data extraction |
| AGNT electronic data incomplete/obsolete | MVP underestimated | inventory Classic/Revised/working analysis; budget recovery |
| Discourse annotation subjectivity | low IAA, slow scale-out | pilot, double annotation, adjudication, confidence |
| Parser domain shift (NT → LXX/Fathers) | silver quality drops | stratified evaluation, fine-tuning, human review |
| LXX/AF OCR noise | unreliable syntax | clean text and align to editions first |
| Scope creep into full semantics/RST | misses release | freeze schema v1; defer semantics and RST |
| Full-manual LXX cost | 5–7 person-years | full silver + 5–10% gold sample |
| License incompatibility | blocked release | separate tiers; no NC data in shipped output |
| Edition/tokenization drift | broken alignments | reference IDs + span alignment + variant diffs |

---

## 12. Effort, roles, timeline

### Roles

- **Domain lead** — Greek syntax/discourse; owns guidelines and adjudication.
- **NLP/data engineer** — schema, tag parser, parsers, formats, evaluation.
- **Data engineer** — AGNT extraction, alignment, pipeline, releases.
- **Annotators** — 2–4 Greek scholars, part-time; double annotation on a
  sample.
- **IP advisor** — chain of title, licenses, contributor terms.
- **Advisory input** — AGNT/ANLEX, treebank, and licensing expertise.

**Solo + unlimited AI variant:** one domain lead/editor, with AI covering
engineering, pre-annotation, consistency checking, evaluation harnesses, and
documentation. Keep an IP advisor and external scholarly reviewers for
adjudication. This is the staffing assumption behind the solo column in “What 2
years buys.”

### Rough effort

| Stage | Effort | Calendar |
|---|---:|---:|
| Phase 0 — rights/data audit | 3–4 person-months | 1–2 months |
| Phase 1 — schema/guidelines | 4–6 person-months | 2–3 months |
| Phase 2 — AGNT MVP | 6–9 person-months | 3–4 months |
| Phase 3 — pilot gold | 18–24 person-months | 4–6 months |
| Phase 4 — automation | 9–12 person-months | 6–9 months (overlaps) |
| Phase 5 — scale-out | 40–60 person-months | 12–24 months |
| Phase 6 — integration/release | 6–9 person-months | 2–3 months per tier |

The person-month figures describe the small-team path. A solo editor with
unlimited AI resources does not eliminate the human work; it moves most of the
engineering, pre-annotation, consistency checking, and documentation to AI and
leaves rights, guideline decisions, adjudication, and scholarly accountability
with the human.

**Solo + unlimited AI assumptions:** unlimited parallel agents/API calls,
multiple model families for cross-checking, AI-assisted code/tests/docs, AI
first-pass annotation and adjudication suggestions, and stratified human spot
checks. “Unlimited AI” cannot sign rights agreements, resolve chain of title, or
certify a scholarly judgment.

### What 2 years buys

“2 years” is not one deliverable. It depends on team shape. Both columns assume
the rights/data audit does not stall and a machine-readable AGNT export exists.

| Workstream | Solo + unlimited AI | Small team (3–5 FTE) |
|---|---|---|
| Rights/data audit | same; legal/chain-of-title is not compressible | same |
| AGNT formalization (MVP) | complete Classic + Revised, validated, round-trippable | complete Classic + Revised |
| Schema + guidelines | v1, AI-drafted, expert-frozen | v1 |
| Pilot gold + IAA | complete; AI pre-annotation, expert adjudication | complete |
| NT syntax/discourse | full silver + **AI-verified gold** (multi-model consensus, expert adjudication, spot checks); full human double-annotation only for the pilot and hard cases | full silver + human gold on a prioritized subset |
| LXX/Fathers | full silver + 5–10% human gold sample; AI-verified gold on a larger sample | full silver + sampled human gold |
| Integration/release | toolkit + LXX/AF sidecars + public release | same |
| Full human-gold LXX/Fathers | no | no |
| Full RST / semantic layer | no (design note only) | no (design note only) |

Definitions:

- **Human gold:** double-annotated and adjudicated by humans.
- **AI-verified gold:** multi-pass AI annotation + expert adjudication of
  disagreements and low-confidence items + stratified spot checks. It is
  higher-confidence than silver but is not the same evidentiary standard as
  full human double annotation, and must be labeled as such.
- **Silver:** automatic/parser output with sampled review.

**Likely 2-year outcome, solo + unlimited AI:** formal AGNT layer; full NT
silver + AI-verified NT gold; full LXX/Fathers silver + a 5–10% human gold
sample; toolkit and LXX/AF integration; a public release. It does **not** buy
full human-double-annotated gold for the LXX/Fathers or a full semantic/RST
layer.

**First usable release:** roughly 9–12 months (formal AGNT layer + pilot gold +
NT silver).  
**Mature NT gold:** roughly 2 years with a small team; AI-verified NT gold is
plausible solo in the same window.  
**LXX/Fathers silver + sampled gold:** roughly 2–3 years with a small team; full
silver + a 5–10% human gold sample is plausible solo with unlimited AI in the
same window.

These estimates assume a machine-readable AGNT export exists. If only the
printed book/appendix exists, add 2–4 months for data entry/OCR and validation.

---

## 13. First 30 days

- [ ] **D1** Complete the rights/data audit kickoff (A0.1–A0.5).
- [ ] **D2** Decide v1 scope: NT-first; Classic as functional seed; Revised as
      interoperability target; Innovating separate.
- [ ] **D3** Build the AGNT tag proof of concept on John 3:16 and Mark 1;
      round-trip and precedence tests.
- [ ] **D4** Draft schema v0 and guidelines v0 outline.
- [ ] **D5** Select the pilot books and annotation tool.
- [ ] **D6** Recruit the domain lead, NLP engineer, and two annotators.
- [ ] **D7** Write the go/no-go memo with the rights matrix and a release
      license recommendation.

---

## 14. Open decisions

1. **Scope:** NT only, or NT + sampled LXX/Fathers from the start?
2. **AGNT variant:** Classic (fuller complex tags), Revised (electronic
   default), or both with a crosswalk? Innovating is separate.
3. **Syntax standard:** UD v2 only, or UD plus AGNT-native function tags in
   `MISC`? (Recommended: UD backbone + AGNT overlay.)
4. **Discourse standard:** shallow PDTB-style for v1, or RST? (Recommended:
   shallow PDTB-style.)
5. **Coverage:** full silver + sampled gold, or full gold for a smaller canon?
   (Recommended: full silver + sampled gold.)
6. **License:** CC BY-SA 4.0, dual license, or proprietary? Depends on the
   rights audit.
7. **PROIEL:** evaluation-only, or seek permission to use it in training and
   derived data?
8. **ANLEX:** include ERG/PERG in the shipped layer, or keep it separate?

---

## 15. References and local materials

- AGNT appendixes (Classic, Revised, Revised Innovating), AGNT Project Module
  Overview — extracted locally under `tmp/agnt/` (`classic.txt`,
  `revised.txt`, `overview.txt`); `tmp/` is git-ignored and nothing derived is
  committed until rights are cleared.
- MorphGNT README — POS/parse codes inherited from CCAT, slated for
  deprecation: <https://github.com/MorphGNT/sblgnt>.
- `python/morpheus_toolkit/morphgnt.py` — current 8-character mapper.
- `python/morpheus_toolkit/analysis.py` — `Analysis` features and POS model.
- `python/morpheus_toolkit/api.py`, `tokenize.py`, `cli.py` — token/JSONL
  pipeline.
- `scripts/build_morph_lxx.py`, `scripts/build_morph_af.py` — existing
  corpus annotation drivers.
- `docs/csntm-morphology-demo.md` — current JSONL shape and worked example.
- UD Ancient Greek treebanks: `grc_perseus`, `grc_proiel`.
- PapyGreek Treebanks (CC BY-SA 4.0), AGDT/AGLDT (CC BY-SA 3.0 US), OGA
  (CC BY-SA 4.0), PROIEL (CC BY-NC-SA 3.0 — measurement only).
- `../lxx` and `../apostolic-fathers` — downstream corpora that consume the
  layer.

---

## 16. Standing constraints

- PROIEL-derived content stays out of committed files until permission is in
  writing; docs/measurement only.
- No Latin work.
- No GitHub Actions/CI runs; pushes use `[skip ci]`.
- Private/restricted corpora (TLG/PHI, and AGNT until cleared) stay in `tmp/`;
  nothing derived is committed.
- Do not change NT behavior in the stemlibs to fit another edition’s
  conventions.
- Keep existing LXX/AF column formats backward compatible; add sidecars or
  optional JSON fields instead of breaking consumers.
