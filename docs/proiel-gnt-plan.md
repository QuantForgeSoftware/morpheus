# PROIEL GNT — Route 3 plan (clean-license SBLGNT treebank)

**Status:** revised after review (2026-11-02); pilot entry gate reopened\
**Decision:** Route 3 — independent annotation. PROIEL is used for **evaluation only**, never as imported annotation.\
**Pilot:** 2–3 weeks after the entry gate passes; gate before scale-out.\
**Execution:** start with four bounded AI work streams; benchmark 1/2/4-stream throughput before expanding.\
**Related:** [`agnt-syntax-plan.md`](agnt-syntax-plan.md), [`proiel-gnt-schema.md`](proiel-gnt-schema.md), [`proiel-gnt-guidelines.md`](proiel-gnt-guidelines.md), [`../README.md`](../README.md), [`../python/README.md`](../python/README.md), [`../todo.md`](../todo.md), [`../lessons.md`](../lessons.md)

This plan turns the Greek New Testament into a **PROIEL XML 2.1** treebank without
importing PROIEL's CC BY-NC-SA annotation. The format is PROIEL XML; the
annotation is ours. PROIEL's `greek-nt` is an external evaluation reference kept
in `tmp/`, not a source of committed data. Existing comparisons are exploratory;
an untouched test set and a frozen evaluation protocol must be established
before reporting held-out results.

Nothing here overrides the standing constraints in [`../todo.md`](../todo.md):
PROIEL-derived content stays out of committed files, no Latin work, no GitHub
Actions/CI runs, and private/restricted corpora stay in `tmp/`.

## Work log — 2026-11-02

- Built draft versions of the Phase-2 converter, validator, CoNLL-U view,
  tests, schema v0, and guidelines v0.
- Converted the full MorphGNT GNT: **260 divs, 10,511 sentences, 137,554
  tokens**; `xmllint` schema validation passes.
- Converted the pilot sample: **6 divs, 152 sentences, 2,710 tokens**; schema
  validation passes.
- Added a PROIEL-only evaluation harness; current mapping baseline on aligned
  tokens is **88.9% POS / 90.9% morphology** (full GNT) and **91.5% POS / 90.6%
  morphology** (pilot).
- Added an initial annotation merge path (`scripts/apply_proiel_conllu.py`),
  exercised on one small Mark 1 sentence. It is not yet a complete editor
  round-trip.
- Pilot report: `tmp/proiel/pilot-report.md`.
- Review found: a disconnected cycle accepted by the validator; discarded
  lemma/POS/morphology edits on import; empty tokens dropped on export; and
  different IDs for the same token in pilot/full builds. All 15 current tests
  passed, so additional failure-case fixtures are required.
- UD `grc_perseus` is CC BY-NC-SA 2.5 and is excluded from the approved training
  set. The rights matrix and affected milestones are reopened.
- Schema/guidelines v0 remain historical drafts, **not frozen pilot inputs**.
  Correct coordination, relative clauses, copulas, virtual-root handling, and
  secondary dependencies before annotation. This plan revision does not itself
  repair those files or the implementation.
- Still to do: the entry gate in §9.0, actual syntax/information-status
  annotation, an independently measured parser/AI baseline, and scale-out.

### Engineering implementation follow-through (2026-11-02)

- **Build integrity:** a shared strict parser now refuses malformed input and
  invalid/partially satisfied selections. The CLI emits only unannotated seeds,
  refuses accidental overwrites/aliases, stages validation and pins complete
  input/code/schema/output hashes. Read-only `--verify-manifest` checks actual
  artifacts rather than trusting a completion marker. Full/pilot XML stayed
  byte-identical to the earlier canonical builds.
- **Identity:** initial IDs allocate over the full source before slicing. All
  2,710 pilot surface tokens match full-source IDs/attributes (Mark begins at
  18330). Audited whole-chapter migration preserves both historical pilot files,
  including annotated XML, in new validated bundles; originals remain intact.
- **Persistent allocation:** a shared locked registry pins initial inventories,
  hash-links immutable snapshots, reserves monotonically increasing ranges,
  rejects stale writers, supports exact-request retries and recovers interrupted
  commits. Full-source smoke reserves token IDs 137555–137556. All workers must
  use the same local registry; copied/forked registries cannot coordinate.
- **Editing:** CoNLL-U imports preserve supported lexical/morphological/syntax
  fields; native XML patches preserve existing empty/secondary layers. Both pin
  source versions, retain in-root comments/PIs and immutable metadata, serialize
  cooperating in-place writers, recheck source bytes and publish atomically.
  Unsupported metadata and formats outside reviewed XML 2.1 fail explicitly.
  Selected whole-sentence editing views retain the full-source fingerprint;
  the actual overlap view contains 62 sentences / 1,111 tokens.
- **Boundary proposals:** same-division unannotated splits/merges preserve surface
  tokens, reserve fresh sentence IDs and record retired membership ancestry in
  immutable bundles. Full-source split→merge preserved all 137,554 token
  attributes and passed external validation. Cross-division merges, annotated
  boundary changes and global accepted-lineage management remain open.
- **Empty proposals:** explicit V/C insertion and primary reattachments use
  symbolic new-node references, registry reservations and immutable native
  bundles. Affected graphs must validate; originals and review certifications
  are protected. P insertion remains disabled pending domain-approved policy.
  Allocations do not establish linguistic correctness or integrator acceptance.
- **Review queue:** strict MorphGNT parsing and pinned source/rule hashes produce
  transparent broad candidates, not predicted errors. Full/pilot queues contain
  98,603/1,986 candidates; all pilot records match full records. Mapper-origin
  audit is explicitly pending, with no licensing or annotation approval.
- **Rule evidence:** [mapping-rule audit](proiel-mapping-rule-audit.md) separates
  format encodings from information-changing heuristics, including RI ambiguity,
  gender defaults and article widening. Historical origins remain unknown; no
  grammatical rationale retroactively clears a rule. The mapper was not changed.
- **Public projections:** separate CoNLL-U/CoNLL-X bundles carry mandatory loss
  reports and identity mappings. Default export rejects unrepresented layers;
  explicit surface mode leaves empty-headed dependents unknown (`HEAD=_`) rather
  than inventing roots. Both actual pilot views prepared and verified.
- **Scoring:** independent surface UAS/LAS or symmetric UAA/LAA, field agreement,
  boundary F1, label/information-status alpha and explicit missingness are
  implemented. Graph-layer diagnostics require caller-frozen empty maps and
  count unmatched nodes/edges as missing/extra, including secondary-edge F1.
  Seeded sentence-cluster bootstrap diagnostics require an explicit complete
  cluster manifest and report missing/excluded units and null intervals when
  evidence is insufficient. Human independence and protocol acceptance stay open.
- **Human workflow preparation:** two isolated draft task packs assign the same
  1,111 overlap tokens with identical clean full-source/manual inputs. Each pack
  contains only its own actor assignment; steward records stay separate. Shared
  seed lemmas/POS/morphology and initial boundaries are disclosed, not independent
  annotations. No human pilot, qualification, blinding controls or gold is certified.
- **Tier evidence:** strict per-sentence/per-layer claims verify pinned preserved
  submissions, declared actor distinctions, adjudication/review evidence and
  layer completeness. Missing claims remain bronze; info abstentions are separate.
  Results explicitly refuse tier/independence/qualification certification. The
  actual unannotated pilot with no human records remains entirely bronze.
- **Timing:** locked hash-linked UTC session events record caller-declared
  activities and only closed active intervals, with pause/resume and actor overlap
  checks. Human and AI elapsed intervals remain separate; attention, accepted
  throughput and qualification are not inferred. No human timers were started.
- **Pilot draft:** exact whole-sentence allocation proposes 594 calibration /
  1,568 development / 548 test tokens (2,710 total). Proposed independent overlap
  is 1,111 tokens, contains every proposed test sentence and both core passages.
  This is an immutable **draft**, without blinding, human approval or freeze.
- **Provenance:** immutable input manifests and observed field-edit logs bind
  source/output/config hashes; declarations do not authenticate actors or tiers.
  A bounded proposal store now enforces caller-set pending-token caps, sentence
  ownership, explicit decision/evidence declarations and immutable version HEADs
  with crash recovery. Recovery now audits all immutable proposal links before
  advancing HEAD, and rejection guards must refer to real history. It currently
  accepts identity-preserving annotations and allocation-backed boundary/V/C
  bundles. Format-3 archives replay the exact structural plan and registry proof,
  bind genesis inventories to store version 0 and reject forked namespace history,
  reused allocation receipts and retired identities. Actor declarations remain
  unauthenticated, every tier bronze, and annotated/cross-div boundary handling
  plus human tier certification remain open. Accepted versions include
  recomputable observed edit-history JSON;
  the observer is the integration tool, never an inferred annotator/reviewer.
  Guarded export materializes a new exact working base for the next proposal.
  A guarded ID/hash-only lineage report exposes actual split/merge/empty joins
  without migrating sidecars or certifying their linguistic values. Version-zero
  XML is semantically revalidated even after fully resealed shallow hashes.
- **External validation:** isolated Ruby 3.3.13, CLI 1.3.0/library 1.3.3, fourteen
  checksum-pinned gems and the pinned 2.1 XSD validate canonical full/pilot,
  migrated and native/boundary fixtures. Invalid-root XML fails. The setup script
  also completed a fresh source bootstrap without repairs; the documented Pry
  startup shim changes no validation code. See [environment evidence](proiel-cli-environment.md).
- **Current local checkpoint:** 863 PROIEL / **978 Python tests** pass, including
  real upstream CLI integration. Synthetic multiprocessing tests cover competing
  allocations and homogeneous/mixed source writers. Adversarial review repaired
  hidden identity-node validation bypasses, metadata loss and empty-node checks.
  The synchronized original checkout passes the same 978 tests, including
  the final lineage/genesis batch. The original CLI also emits the full-size
  synthetic lineage report with exact endpoint hashes and expected ID joins.
  Fresh original full/pilot builds, manifest verification, XSD/CLI checks and all-token seed
  provenance verification pass with canonical XML/editing-view bytes unchanged
  (`tmp/proiel-window-final/verification.json`). Latest original code also replays
  the full-size typed store offline with unchanged HEAD.
  Final negative controls reject future raw-input/store namespace poisoning
  (including case aliases), forged multi-source editing input and whitespace-only
  comment mutations while preserving ordinary indentation tolerance.
- **Full-size structural smoke:** a fresh repeated-word synthetic source with
  137,554 surface tokens accepts split→explicit V insertion→native field edit,
  preserves every surface identity, replays all three versions without the live
  registry and passes the pinned CLI. Typed-history reconstruction is expensive;
  transaction-local reuse now avoids duplicate inspect audits and reuses only
  exact freshly hashed already-approved proof bytes. A same-store fresh-process
  observation changed from 32.52s to 21.26s; pending/rejected reconstruction and
  full history replay remain scale-out costs. See [scale evidence](proiel-store-scale.md).
- **Rights and human gates:** [primary input evidence](proiel-input-evidence.md)
  records exact observed metadata and unresolved provenance/rights decisions.
  All 27 local MorphGNT files now match official upstream commit
  `aaed91e57c8e4a8dc9a2383e129ca5e75fe6393d` by Git-blob hash and byte length;
  publisher edition and use/output approval remain separate open decisions.
- **All-token seed provenance:** immutable full/pilot sidecars cover every
  137,554/2,710 surface token, including unflagged rows, with raw file/line/ref
  and source/mapping distinctions. Every pilot row matches its full counterpart.
  Confidence remains null and review/origin approval pending; later edits cannot
  inherit these seed origins automatically.
- **Constructed review material:** eight independently composed draft examples
  (23 surface tokens, two V/C nodes) pass graph/XSD/native/projection checks.
  [Human review questions](proiel-constructed-fixtures.md) keep every linguistic
  analysis provisional. Official crasis splitting versus the project's unsplit
  fixture is an explicit unresolved policy question, not P2.8 completion.
- **Editor evidence:** a pinned local ConlluEditor trial preserved IDs/MISC but
  rewrote six PROIEL root labels. An explicit-decision bridge now validates that
  synthetic output without guessing labels or relaxing the core importer. The
  stock listener required a documented loopback overlay; the server is stopped.
  [Editor evaluation](proiel-editor-evaluation.md) keeps P1.8 open.
- **Measured scaling:** eight full-sized synthetic accepted versions took
  232.68 seconds; no-change inspection rose from 1.38 to 12.01 seconds and peak
  RSS was about 868 MiB. [Scale evidence](proiel-store-scale.md) identifies full
  replay costs and conservative follow-ups; this is compute, not human throughput.
  No performance shortcut weakened validation.
- **Completed engineering record:** [checkpoint](../completed.md#proiel-readiness-engineering--2026-11-02-checkpoint); unresolved gates remain active in todo.md.
- **Runbook:** [local workflow](proiel-workflow.md) ties the tested commands,
  immutable working bases, independent submissions and remaining gates together.
  No training approval, counsel decision, human annotation, gold/silver
  certification, corrected-manual freeze or pilot readiness is inferred.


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

The trade-off is explicit: syntax must be produced independently. The measured
~93% shared-form coverage is an alignment statistic, not proof that the same
fraction of syntactic arcs could be projected correctly.

---

## 2. Scope

### In scope

- The **SBLGNT/MorphGNT** Greek New Testament (137,554 tokens in MorphGNT 6.12).
- A new PROIEL XML 2.1 `source` (working id: `sblgnt`) with:
  - books → divs (chapters) → sentences → tokens;
  - lemma, PROIEL part of speech, 10-field morphology;
  - primary dependency heads, PROIEL relations, and required secondary edges;
  - empty tokens for null verbs/conjunctions; P support only under an approved extension;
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
- round-trips through the chosen editor and PROIEL XML toolchain without losing
  annotation; exports documented CoNLL-U/CoNLL-X views with explicit losses;
- has a documented annotation manual, mapping table, provenance record, and
  license;
- can be evaluated against PROIEL without containing PROIEL-derived material.

The initial release targets a gold sample of **10% of surface tokens**
(approximately 13,755), stratified across all 27 books, with silver for the
remainder. This is a planning scope, subject to the pilot decision; whole-book
gold is a subsequent expansion. Quality tiers apply per sentence and layer:

| Tier | Required evidence | Release treatment |
|---|---|---|
| Gold | Two independent qualified human annotations, preserved before adjudication; disagreements adjudicated; all enabled layers checked | Named passages and layers in the release manifest; AI output alone never qualifies |
| Silver | A qualified human checks every sentence and every enabled layer, corrects proposals, and resolves all flags; a second reviewer audits a random sample | Full-corpus target outside gold; audit at least 5% of silver sentences in each book, with at least 10 sentences or all if fewer |
| Bronze | Automatic proposals or material awaiting the required human checks | Labeled separately; excluded from the full-silver completion claim |

For the silver audit, use a fresh independent annotation followed by adjudication
to measure residual errors. Provisional acceptance is ≤5% incorrect primary
labeled attachments on audited surface tokens and zero unresolved structural
errors. Report counts and sentence-clustered uncertainty; insufficient evidence
requires a larger audit. A failed book returns to correction and a fresh audit.
The audit threshold must be frozen before scale-out; it is a project policy,
not an established accuracy claim. Information status, when enabled, also needs
a separately frozen audit criterion based on pilot results.

`annotated`/`reviewed` status does not itself establish a quality tier. Record
tier, enabled layers, annotators, reviewer, audit/adjudication evidence, and
source version in the manifest. A syntax-only release makes no information-
status coverage claim.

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

### Training candidates and exclusions

Approve an exact version and its provenance before any training run. These
are candidates until the license matrix is complete:

- **AGDT / AGLDT v2.1 Greek** — CC BY-SA 3.0 US.
- **PapyGreek Treebanks** — CC BY-SA 4.0.
- **OGA (Opera Graeca Adnotata)** — repository declares CC BY-SA 4.0; audit
  underlying text terms. Its automatic AGDT-style annotations are potential
  weak supervision, not independent gold, this project's human-reviewed
  silver, or ready-made PROIEL supervision.
- **UD `grc_perseus`** — **excluded**: the official UD page and repository
  LICENSE specify **CC BY-NC-SA 2.5**. Do not infer its terms from the original
  AGLDT. Separate permission and a revised rights decision are required before
  adding it to training.
- **PROIEL / UD `grc_proiel`** — evaluation only; do not train a shipped model
  on it without written permission.

For every input, record URL, release/commit, checksum, exact license evidence,
text versus annotation rights, attribution, upstream dependencies, permitted
uses, and approval owner/date. Model manifests must identify training inputs
and any pretrained checkpoint's documented provenance. Unresolved inputs stay
outside the training allowlist. Audit rule origins as well as data files:
document independent linguistic justification for mapping rules; aggregate
PROIEL comparisons do not authorize importing its annotation or derived rules.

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

- `id` — stable integer within the source, allocated before pilot filtering;
  never renumber an annotated token silently.
- `form` — SBLGNT surface form; omitted for empty tokens.
- `lemma` — our lemma convention.
- `part-of-speech` — PROIEL inventory (`Nb`, `Ne`, `V-`, `S-`, etc.).
- `morphology` — 10 fields: person, number, tense, mood, voice, gender, case,
  degree, strength, inflection.
- `citation-part` — `MATT 1.1`, `ROM 1.1`, etc.
- `head-id` — primary dependency head; omitted on tokens attached directly to
  the implicit virtual root. Multiple such tokens may occur in PROIEL.
- `relation` — PROIEL relation.
- Secondary edges — native PROIEL XML representations, including `xsub` and
  `pid` where required; these are not primary dependency labels.
- `information-status` — optional but expected for the gold tier.
- `presentation-after` / `presentation-before` — punctuation and spacing.
- `empty-token-sort` — `P`, `V`, or `C` for empty tokens.
- `alignment-id` — only for our own editions/variants, not PROIEL.

Allocate surface-token IDs once from the full pinned MorphGNT source before
selecting passages. Persist the registry and source checksum. Pilot, full,
training, and annotation views must use the same `(source, token_id)` identity.
Reserve disjoint ID allocations for new empty/split tokens; workers request
allocations rather than independently incrementing shared counters. Record
original-token ancestry for splits. Retire sentence IDs on splits/merges and
record replacements instead of reusing them. Imports must verify source
version, IDs, forms/citations, and expected sentence membership, and reject
stale or mismatched patches. Existing pilot IDs need migration before reuse.

### 5.3 Divs, sentences, punctuation

- Divs correspond to chapters, with `title` = `Matthew 1`, etc.
- Sentences are syntactic units, not verse units. They may cross verse
  boundaries; `citation-part` preserves verse references.
- A sentence that crosses a chapter boundary belongs to the div where it
  starts; each token keeps its actual chapter/verse citation. Freeze and test
  this convention before using chapter batches; do not force a syntactic break
  solely to fit a chapter div.
- Punctuation is **not** in the dependency graph. Store it in
  `presentation-after`/`presentation-before`.
- Sentence IDs are stable; sentence status is `unannotated`, `annotated`, or
  `reviewed`.

### 5.4 Empty tokens

The official PROIEL syntactic guide uses empty nodes for missing verbs and
conjunctions. XML support for a `P` sort does not by itself authorize routine
pro-drop insertion. Provisional v1 policy pending qualified domain review:

- Include **null verbs and null conjunctions** where the syntax requires them.
- Do **not** routinely insert pro-drop subject nodes. Any `P` extension needs
  an explicit domain-approved rule and separate syntax/information-status scope.
- Do not invent empty tokens that do not affect the graph.
- Freeze the empty-node rule before the pilot; individual workers do not
  choose their own insertion policy. Record eligibility and insertion rates.
- Verify against the [official empty-node guide](https://dev.syntacticus.org/annotation-guide/#empty-nodes);
  full worked examples still require human approval.
- Empty tokens and their primary/secondary edges must survive the editor
  exchange. A standard CoNLL-U projection may not represent the same primary
  graph; use a supported XML/native exchange or a reversible sidecar. Never
  silently drop an empty head or turn its dependent into a root.

### 5.5 Information status

Use the PROIEL default inventory:

`old`, `new`, `old_inact`, `acc_gen`, `acc_inf`, `acc_sit`, `non_spec`,
`non_spec_old`, `non_spec_inf`, `kind`, `quant`, `info_unannotatable`,
`no_info_status`.

Annotate full information status in the pilot. If IAA is below 0.60, ship v1
syntax-only and defer information status to v2 rather than shipping noise.

### 5.6 POS and morphology mapping

Start from MorphGNT and map to PROIEL. Current exploratory full-GNT agreement
is **88.9% POS / 90.9% morphology** on the current shared-form alignment. This
is not an intrinsic correction rate: repeated forms, excluded tokens, edition
differences, and convention differences affect it. Measure the actual review
burden against independently corrected SBLGNT samples.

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
- **Correct the v0 manual:** ordinary coordination uses a conjunction head
  with conjuncts retaining their grammatical function; relative clauses attach
  through their verb, with the relative word bearing its clause-internal role.
  Verify copular/open-predication analyses against the official manual. Include
  worked Greek examples for these cases, multiple virtual-root dependents,
  ellipsis, and secondary edges; validate the examples independently.
- **Sentence segmentation:** start from SBLGNT punctuation and verse boundaries;
  annotators adjust to syntactic sentences. Measure boundary F1 in the pilot.
- **Tokenization:** SBLGNT/MorphGNT tokens; do not split except where required
  by the syntax. Record splits and ancestry; do not merge source tokens.
- **Lemmas:** MorphGNT convention; document AGNT/Morpheus deviations.
- **Empty tokens:** policy above; measure rate.
- **Information status:** PROIEL inventory; optional in v1 if IAA fails.
- **Annotation status:** every sentence `annotated` or `reviewed`; record
  `annotated-by`, `reviewed-by`, dates.
- **Provenance:** per-sentence `annotated-by`/`reviewed-by`; token-level
  provenance in a sidecar JSONL (`source=human|parser|llm`, confidence,
  review-status) because PROIEL XML 2.1 has no per-token provenance field. Keep
  field-level edit history, model/version, prompt/config hash, input checksum,
  worker/batch ID, human decisions, and the quality-tier manifest.

---

## 7. Tooling and repository layout

### New modules

```text
python/morpheus_toolkit/proiel.py       # model, POS/morphology mapping, XML I/O
python/morpheus_toolkit/proiel_eval.py  # planned evaluation/alignment support
scripts/build_proiel_gnt.py             # MorphGNT -> PROIEL XML
scripts/validate_proiel_gnt.py          # schema + graph checks, CoNLL-U view
scripts/apply_proiel_conllu.py          # CoNLL-U annotation -> PROIEL XML
scripts/apply_proiel_xml.py             # native existing-node annotation patches
scripts/migrate_proiel_ids.py           # historical whole-chapter ID migration
scripts/audit_proiel_edits.py           # observed field edits with hashes
scripts/eval_proiel_gnt.py              # currently POS/morph agreement only
scripts/score_proiel_annotations.py     # independent surface scoring (partial gate)
scripts/proiel_batch.py                # immutable input manifests / stale checks
scripts/proiel_id_registry.py          # locked, append-only ID reservations
scripts/edit_proiel_boundaries.py      # unannotated same-div split/merge bundles
scripts/insert_proiel_empty.py         # explicit V/C proposal bundles
scripts/review_proiel_mapping.py       # broad source/mapping review candidates
scripts/prepare_proiel_pilot.py        # unfrozen whole-sentence pilot manifests
scripts/prepare_proiel_annotation_tasks.py # isolated draft overlap task packs
scripts/validate_proiel_tiers.py       # evidence linkage, no human certification
scripts/proiel_timing.py               # declared activity elapsed intervals
scripts/proiel_seed_provenance.py      # all-token unreviewed seed origins
scripts/export_proiel_views.py        # public projections plus explicit losses
scripts/bridge_proiel_conllueditor.py  # explicit root-choice surface bridge
scripts/proiel_proposal_store.py       # capped queue / immutable accepted versions
scripts/score_proiel_uncertainty.py    # explicit-cluster bootstrap diagnostics
scripts/score_proiel_graph_layers.py    # explicit empty maps / secondary F1
python/tests/test_proiel.py             # mapping, XML, validation fixtures
docs/proiel-gnt-schema.md               # v0 schema (Phase 1)
docs/proiel-gnt-guidelines.md           # annotation manual (Phase 1)
data/proiel/                            # clean-license releases only
tmp/proiel/                             # PROIEL eval data, pilot scratch
```

### Toolchain

```bash
bash scripts/setup_proiel_cli.sh
tmp/proiel-cli-env/bin/proiel validate data/proiel/sblgnt.xml
```

Use the XML-backed Python editing exports for the restricted import contract.
Upstream conversion commands are public projections; verify their syntax and
losses separately before treating them as editor exchange. See
[`proiel-cli-environment.md`](proiel-cli-environment.md) for the tested pins,
wrapper, platform constraints, and source-build verification limits.

Validation is local; do not add CI. The checked macOS runtime and schema checksum
are pinned in the environment guide; other platforms require their own verified lock. `xmllint` checks XML structure; it does not replace graph
or annotation-semantic validation. Keep editor exchange separate from public
CoNLL views, and document each projection's treatment of empty/secondary edges.

### Tests

- POS/morphology mapping table tests.
- XML schema validation on a fixture.
- Round-trip `proiel convert proielxml`.
- Graph integrity: implicit virtual root, all primary head chains reach it,
  acyclic primary graph, valid same-sentence references, allowed primary versus
  secondary labels, valid empty tokens, no punctuation tokens. Do not require
  exactly one overt token to attach to the virtual root.
- Reject a valid-root component plus a disconnected cycle, dangling heads,
  duplicate/stale IDs, malformed imports, and secondary-only primary labels.
- Editor round-trip of forms where allowed, lemmas, POS/morphology, primary and
  secondary edges, information status, empties, boundaries, and provenance.
  Unsupported edits must fail explicitly; failed imports must not promote status.
- Public export fixtures verify documented projections/losses, not just columns.
- Sentence/token identity across full builds, slices, rebuilds, concurrent
  batches, and recorded boundary edits.

---

## 8. Roadmap

Checkboxes are the working roadmap. IDs are stable for issue tracking. An
existing draft or partial implementation does not close its acceptance gate.

### Phase 0 — Rights, edition, and data audit

- [x] **P0.1** Confirm SBLGNT text and MorphGNT tag licenses; record attribution
      requirements. (SBLGNT CC BY 4.0; MorphGNT tags CC BY-SA 3.0.)
- [x] **P0.2** Decide the base edition: SBLGNT (default) or a public-domain
      edition if licensing requires it. (SBLGNT is the default; public-domain
      fallback remains open.)
- [x] **P0.3** Decide whether AGNT is an optional morphology seed or excluded;
      keep AGNT-derived material separately labeled. (Optional, separate.)
- [ ] **P0.4** Approve versioned training inputs from AGDT, PapyGreek, and OGA
      after provenance review. Exclude UD `grc_perseus` (NC-SA 2.5); retain the
      PROIEL evaluation-only rule. Reopened after license review.
- [ ] **P0.5** Write the provenance/license matrix and the go/no-go memo.
      Evidence register drafted in `proiel-input-evidence.md`, with exact seed
      snapshot verified. Input-owner/output-license approvals remain open.
- [ ] **P0.6** Confirm output license with counsel (data CC BY-SA 4.0, code MIT).

**Done when:** the edition, input licenses, output license, and PROIEL boundary
are written down.

### Phase 1 — Schema and annotation guidelines

- [ ] **P1.1** Repair the draft schema: canonical IDs, virtual root, secondary
      edges, empty nodes, edit history, quality tiers, and sidecar contract.
- [ ] **P1.2** Correct the draft annotation manual against PROIEL conventions;
      domain-review worked Greek examples and graph fixtures.
- [ ] **P1.3** Freeze tokenization and sentence-change policy, including crasis,
      elision, split ancestry, retired sentence IDs, and cross-chapter sentences.
- [ ] **P1.4** Freeze one empty-token/pro-drop policy and its eligibility rules;
      preserve primary and secondary edges in the editor exchange.
- [x] **P1.5** Define the information-status policy and the fallback if IAA is
      low.
- [ ] **P1.6** Audit mapping-rule origins and document independent linguistic
      justification, review rules, and unsupported/uncertain mappings.
- [ ] **P1.7** Implement §3 tier definitions in the manifest and workflow;
      freeze sampling, error thresholds, and adjudication responsibilities.
- [ ] **P1.8** Choose the annotation tool (INCEpTION or equivalent) and the
      CoNLL-U/PROIEL XML exchange path.
- [ ] **P1.9** Freeze corrected schema/guidelines and editor contract after
      independent fixture review. Existing v0 drafts are not approved inputs.
- [ ] **P1.10** Specify structural conversion from each approved training
      scheme to PROIEL; document non-equivalences and losses. OGA's automatic
      labels do not count as an independent gold source.

**Done when:** the corrected specification, worked fixtures, tier manifest,
and exchange contract agree and the domain lead signs off.

### Phase 2 — Converter and validator

- [x] **P2.1** Read MorphGNT files into book/chapter/verse token records.
- [ ] **P2.2** Complete mapping plus a review queue for uncertain cases.
      A strict rule-based candidate queue now exists; mapping-rule provenance
      and qualified corrections remain open before P4.4.
- [ ] **P2.3** Build divs (chapters) and sentence records from punctuation and
      verse boundaries; allow manual sentence splits/merges. Automatic and
      unannotated same-div manual split/merge proposals work; cross-div and
      annotated boundary migration remain open.
- [ ] **P2.4** Allocate canonical full-source IDs before slicing; migrate pilot
      IDs, persist the registry, and reject stale/wrong-source imports. XML
      slicing/migration, stale checks and persistent locked ID reservations
      are implemented. Typed accepted versions now bind structural ancestry and
      retired IDs to one store-local registry branch. Guarded accepted-lineage
      reports expose actual token-membership joins and exact history/proof hashes;
      cross-store coordination and actual external-sidecar rebinding remain open.
- [ ] **P2.5** Add an empty-token model and ID allocation. Existing native XML
      empties, shared ID reservation and explicit V/C insertion proposals are
      tested. Domain-policy freeze and selected-editor acceptance remain open.
- [x] **P2.6** Repair graph validation, pin a working `proiel-cli` environment,
      and run independent schema/semantic checks. Include disconnected cycles
      and PROIEL virtual-root/secondary-label semantics. Local graph tests and
      pinned external CLI checks pass; see `proiel-cli-environment.md`.
- [ ] **P2.7** Demonstrate a complete selected-editor round-trip for all editable
      layers and provenance. Public CoNLL-U/CoNLL-X loss-report bundles and an
      explicit root-choice surface bridge work; full native/interactive editing,
      provenance and qualified usability/round-trip acceptance remain open.
- [ ] **P2.8** Add fixture tests for a chapter with pro-drop, crasis, and
      punctuation. Constructed V/C/crasis/elision/punctuation fixtures pass
      structural checks, but qualified linguistic review and the crasis/P policy
      remain open (`proiel-constructed-fixtures.md`).
- [ ] **P2.9** Update known losses/deviations from the verified exchange and
      training conversions; reject unsupported edits explicitly.
- [ ] **P2.10** Add immutable batch manifests, isolated worker outputs,
      deterministic integration, conflict detection, and resource limits.
      Immutable manifests, caller-separated outputs, guarded serial operator
      integration, sentence ownership/stale-base checks and pending-token backlog
      caps work. Runtime isolation, resource scheduling and stream scaling remain
      open; the store neither chooses commit order nor automatically rebases.

**Done when:** representative annotated fixtures survive the editor round-trip,
invalid graphs/imports fail, and canonical identities survive full/sliced builds.

### Phase 3 — 2–3 week pilot (gate)

- [ ] **P3.1** Finalize the six-chapter sample, independent overlap, and
      calibration/development/test passage manifests (see §9).
- [ ] **P3.2** Rebuild the converted sample with canonical IDs and reviewed
      sentence boundaries; pass the entry gate in §9.0.
- [ ] **P3.3** Annotate syntax and information status to the corrected frozen
      guidelines, with complete provenance and time logs.
- [ ] **P3.4** Preserve independent overlap annotations; compute IAA before
      adjudication, then adjudicate and assign tiers.
- [ ] **P3.5** Run the parser/AI pre-annotation baseline and measure correction
      rate.
- [ ] **P3.6** Validate every annotated batch with `proiel validate` and the
      repaired independent graph checks. Conversion-only validation is partial.
- [ ] **P3.7** Measure the pilot metrics in §9.5.
- [ ] **P3.8** Write the pilot report and go/no-go memo. (Implementation report
      is in `tmp/proiel/pilot-report.md`; annotation pilot pending.)
- [ ] **P3.9** Revise schema/guidelines to v1 before scale-out.
- [ ] **P3.10** Compare 1/2/4 AI streams on development batches; report accepted
      throughput, human review time, compute cost, and backlog. Select the
      measured configuration for scale-out.

**Done when:** metrics meet the gates in §9.5, or the plan is revised and the
pilot repeated on a comparable stratified sample; narrowing to easier passages
does not resolve a failed gate.

### Phase 4 — Automation and baselines

- [ ] **P4.1** Train/adapt a parser on approved versions of AGDT, PapyGreek,
      and/or OGA only, with tested structural conversion under P1.10. Exclude
      unresolved and NC-restricted inputs.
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
- [ ] **P4.8** Ramp up disjoint passage batches with bounded concurrency and
      a human review queue; only the designated integrator changes accepted XML.

P4.1–P4.2 prototypes and timing instrumentation may run during Phases 1–2 on
cleared development material; P3.5 requires a usable baseline before the pilot.
Scale-up training and configuration selection follow the pilot decision.

**Done when:** pre-annotation measurably reduces human effort and its accuracy is
documented.

### Phase 5 — Scale-out

- [ ] **P5.1** Full silver annotation for all 27 books.
- [ ] **P5.2** Gold pilot release: only the independently double-annotated and
      adjudicated passages/layers. The other pilot passages are silver after
      review; the six full books are not pilot deliverables.
- [ ] **P5.3** After the initial release, expand to whole-book gold in the
      Gospels, Romans, selected epistles, and Revelation as funding permits.
- [ ] **P5.4** Complete the initial 10% gold sample across all 27 books, counting
      qualifying pilot passages toward it; pin passage/layer coverage.
- [ ] **P5.5** Quality control: preserved IAA, adjudication, per-book random
      silver audits under §3, targeted checks, and errata.
- [ ] **P5.6** Provenance: per-sentence annotator/reviewer; token-level sidecar.
- [ ] **P5.7** Verify the established ID registry, migration history, and tier
      manifests; freeze the release candidate for Phase 6.

**Done when:** a complete candidate has full silver-or-better coverage and the
defined gold sample, with recorded review/audit evidence for Phase 6.

### Phase 6 — Validation and release

- [ ] **P6.1** `proiel validate` all files; graph integrity 100%.
- [ ] **P6.2** Verify authoritative XML/editor round-trip and documented
      CoNLL-U/CoNLL-X projections/losses.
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

## 9. Pilot protocol (2–3 weeks after readiness)

### 9.0 Entry gate — before the annotation clock starts

All of the following must pass; the owner records evidence in the pilot manifest:

- Approved base-input/version/license manifest and allowed-input list for every
  AI/parser job. Any training source must be cleared before its use.
- Corrected schema/guidelines with domain-reviewed worked examples, including
  coordination, relative clauses, copulas, secondary edges, and empty tokens.
- Canonical pilot/full IDs, persisted allocations, and explicit migration of
  existing pilot files; stale and mismatched imports are rejected.
- A chosen editor and a demonstrated round-trip of every editable layer,
  sentence boundaries, empty/secondary nodes, and provenance. Document public
  export projections separately from the authoritative annotation exchange.
- Working pinned `proiel-cli`, repaired independent graph validation, and
  adversarial fixtures that detect disconnected cycles and annotation loss.
- Frozen sampling, quality-tier, scoring, human-time, and concurrency protocols;
  a usable baseline on cleared development material; two qualified humans booked
  for the independent overlap and an identified adjudicator.

Output-license review can continue concurrently, but release waits for P0.6.
A failed entry check moves the pilot start; it is not absorbed into a nominal
2–3-week annotation window.

### 9.1 Goal

Measure independent annotation agreement, complete human effort, AI assistance,
review throughput, and exchange reliability on a genre-stratified sample.
Use the results to choose scope, staffing, stream count, and a remaining-work
forecast. Generation speed alone cannot pass this gate.

### 9.2 Sample and separation of development from evaluation

The converted sample contains **2,710 surface tokens** before boundary review:

| Genre | Passage | Tokens |
|---|---|---:|
| Narrative | Mark 1 | 701 |
| Argument | Romans 1 | 543 |
| Epistle | 1 John 1 | 207 |
| Dense epistle | 2 Peter 1 | 384 |
| Vision | Revelation 1 | 469 |
| Paraenesis | James 1 | 406 |

Retain Mark 1:1–20 and Romans 1:1–15 as the core independent overlap and add
complete passage blocks from the other four chapters. Target **900–1,200
surface tokens** of double annotation across all six genres; finalize the
actual count after sentence review. Other pilot passages receive full human
correction plus the silver audit. Only qualifying overlap passages become gold.

Before tuning, allocate approximately 20%/60%/20% of the sample to calibration,
development, and untouched test blocks, respectively. Use whole sentences and
contiguous passages, provide preceding discourse context, and publish exact IDs
and counts in the manifest. The test blocks must be within the independently
human-annotated overlap. They are excluded from training, prompt examples,
rule revision, and configuration selection. An evaluation steward holds their
labels until the baseline is frozen. Small per-genre counts limit precision;
report uncertainty and add fresh samples where evidence is inconclusive.

Independent overlap annotators see the frozen manual and the same base text,
but neither each other's answers nor parser/AI syntax or information-status
suggestions. Preserve both submissions before discussing disagreements. A
second AI stream does not substitute for the second qualified human.

### 9.3 Roles

- **Domain lead/adjudicator** — corrected guidelines, linguistic decisions,
  adjudication, and tier acceptance.
- **NLP engineer/integrator** — ID/editor contract, validation, baseline,
  orchestration, and accepted dataset integration.
- **Two qualified annotators** — independent overlap; one may also be the
  domain lead if the adjudication arrangement is recorded. Beyond the overlap,
  humans may correct AI proposals under the silver workflow.
- **Evaluation steward** — frozen splits and scoring; protects test labels from
  tuning streams. This role needs isolation of information, not necessarily a
  separate full-time hire.
- **IP advisor** — rights and output-license decision, alongside technical work.
- **AI streams** — bounded proposal/research/engineering workers under §10;
  their outputs require validation and the relevant human acceptance.

One person may cover compatible roles, but budget their hours only once. A solo
operator still needs a second qualified human for the gold/IAA requirement.

### 9.4 Schedule and timing experiment

**Week 1 — independent overlap and development trials**

- Annotate the frozen overlap independently; preserve original files and times.
- Run aided/unaided timing arms on separate development passages. Counterbalance
  annotators and comparable passages; do not ask a person to redo the same
  passage and attribute memory savings to AI.
- Validate every batch. Log correction, import, review, and failure time.

**Week 2 — main annotation and frozen baseline predictions**

- Complete the remaining passages and tier-appropriate review.
- Compare 1/2/4 AI streams on matched development batches; tune only on permitted
  development material. Record accepted throughput and the human backlog.
- Freeze parser/model/prompt configuration; generate and seal test predictions
  without exposing them to the human annotators or gold adjudicator.

**Week 3 — adjudication and report (or finish during week 2 if feasible)**

- Compute IAA on preserved pre-adjudication files, then adjudicate disagreements.
- Freeze adjudicated gold before opening sealed predictions; score the untouched
  test once, measure sentence-boundary F1, and log all exclusions.
- Calculate total human hours, model elapsed time/cost, audit results, and the
  scope/staffing forecast. Include checking, corrections, retries, empty nodes,
  adjudication, failed imports, and integration; do not report typing time only.
- Write `tmp/proiel/pilot-report.md` and a go/reduce-scope/repeat memo.
- Revise schema/guidelines to v1. If a material rule or model changes after test
  inspection, label the previous score historical and use a fresh test sample.

### 9.5 Metrics and gates

The attachment thresholds below are **provisional project acceptance choices**,
not equivalents of the former undefined head-based α ≥ 0.70. Freeze them before
annotation, report sample size and sentence-clustered confidence intervals, and
collect more data if the estimate is too uncertain to support a decision.

| Metric | Target | If missed |
|---|---|---|
| External validation, independent graph checks, editor round-trip | 0 errors or unexplained losses | repair before any scale-out |
| Unlabeled attachment agreement (UAA) | ≥ 0.90 | revise guidelines; repeat blinded overlap |
| Labeled attachment agreement (LAA) | ≥ 0.85 | revise guidelines; repeat blinded overlap |
| Information-status agreement | nominal α ≥ 0.60; ≥ 90% of frozen eligible units receive a substantive label | defer info status to v2 if unresolved |
| Sentence-boundary F1 | ≥ 0.90 | improve segmentation/editor workflow |
| Morphology correction rate against independent SBLGNT gold | ≤ 15% of eligible tokens | improve mapping/model and remeasure |
| First-pass human throughput, syntax + info | ≥ 100 tokens/hour | revise scope/staffing/automation |
| First-pass human throughput, syntax only | ≥ 150 tokens/hour | revise scope/staffing/automation |
| Parser LAS on untouched pilot test | report baseline; aspirational ≥ 70% | no automatic quality-tier promotion; use measured correction time |
| AI time saving | lower total human effort than matched unaided work, without lower audited quality | retain unaided workflow or revise baseline |
| Concurrency | accepted throughput improves without quality decline or an unbounded review queue | retain lower stream count |
| Remaining effort | fits the approved scope and available human/compute capacity under §10 | reduce gold scope above the release minimum or add capacity |

Scoring contract:

- Review/fix sentence units for the syntax comparison; evaluate boundary
  decisions separately. UAA is the fraction of surface tokens with the same
  primary head; LAA requires both the same head and relation. Use canonical
  token identities and a shared virtual-root identity; do not compute chance
  agreement over globally unique head IDs.
- Score surface tokens whose heads are empty nodes using a frozen deterministic
  empty-node matching rule (type, anchor, and structural role). Unmatched heads
  count as attachment disagreements. Also report empty-node detection/type F1
  and secondary-edge precision/recall/F1, with eligible construction counts.
  Domain review of these constructions is mandatory before accepting a pilot;
  freeze separate numerical audit gates before scale-out when sample size allows.
- Report relation-label nominal α as a diagnostic on the shared label inventory.
  For information status, freeze eligible referential units and context; score
  substantive labels and report missingness, `info_unannotatable`, and
  `no_info_status` separately. Abstaining on hard cases must not improve the gate
  by silently removing them from the coverage denominator.
- LAS/UAS against adjudicated test gold measures prediction accuracy; UAA/LAA
  between independent annotators measures agreement. Publish both distinctly.
- Report first-pass rate separately from total labor per accepted 1,000 tokens,
  including second annotation, adjudication, audit, and integration. The total
  labor figure drives the scale-out forecast.

### 9.6 Pilot deliverables

- Corrected frozen schema/guidelines and worked fixtures, then revised v1.
- Approved input manifest, persistent IDs, chosen editor, and verified exchange.
- Converter, independent validator, internal scorer, external-evaluation harness,
  immutable job manifests, and concurrency/timing logs.
- Pilot XML, preserved independent submissions, adjudication records, and tier
  manifest in `tmp/proiel/pilot/`; publish only after rights review.
- Split/protocol manifest, aggregate scores with coverage/uncertainty, time logs,
  error taxonomy, AI costs, and a remaining-work forecast.
- Go/no-go memo identifying the selected stream count and available human hours.

### 9.7 Go/no-go rules

- **Go:** entry checks remain valid, syntax gates pass, throughput fits the chosen
  layer scope, and the release's human review/audit budget is funded. Use AI only
  where the timing comparison supports it; scale its concurrency only where the
  throughput experiment supports it.
- **Reduced scope:** defer information status when its gate fails, or reduce
  optional whole-book gold expansion. Keep the initial release's declared gold
  sample and full-silver review requirements; any change to those requirements
  needs an explicit revised scope and forecast.
- **Repeat:** syntax agreement, required coverage, exchange integrity, or the
  applicable throughput gate fails. Repair the cause and repeat a comparable
  stratified sample; do not lower the gate or select only easy passages.

---

## 10. Effort, parallel work, and elapsed timeline

### 10.1 Corrected baseline and remaining-work accounting

The earlier phase rows total **25–42 person-months manual / 17–30 with AI**,
not 24–36 / 10–16. Preserve the corrected arithmetic as a historical envelope:

| Phase | Manual envelope (person-months) | AI-assisted envelope (person-months) |
|---|---:|---:|
| Phase 0 — rights/edition/data | 1–2 | 1–2 |
| Phase 1 — schema/guidelines | 2–4 | 2–4 |
| Phase 2 — converter/validator | 3–5 | 3–5 |
| Phase 3 — pilot | 1–2 | 1–2 |
| Phase 4 — tooling/automation allowance | 4–6 | 4–6 |
| Phase 5 — scale-out | 12–20 | 4–8 |
| Phase 6 — validation/release | 2–3 | 2–3 |
| **Historical total** | **25–42** | **17–30** |

This table includes all original rows; a manual scenario that omits Phase 4
would instead total 21–36. These are **not remaining-work forecasts**. Draft
conversion work already exists, while the editor, validation, guidelines, and
annotation gaps remain. The old solo/team 9–15-month promises are withdrawn
pending measured workload and staffing. Define **one person-month as 160 human
work hours**; track AI compute, cost, and elapsed hours separately. Do not divide
human person-months by the number of AI streams.

### 10.2 Four initial AI streams

Begin with four bounded streams when runtime/account capacity permits; otherwise
queue the same tasks with two or one. Four streams are a configuration choice,
not four human FTE. Human rights review, annotator recruitment, and domain
questions can proceed alongside technical work.

| Stream | Work that can proceed concurrently | Dependency / handoff |
|---|---|---|
| A — Editing and identity | Canonical IDs, allocation, empty/secondary-node exchange, field preservation, sentence edits | Implements the shared contract from C; delivers editor fixtures to B |
| B — Validation and measurement | Independent graph checker, adverse fixtures, UAA/LAA/LAS scoring, audit/timing instrumentation | Can begin from synthetic fixtures while A builds; independently checks A's outputs |
| C — Annotation rules and provenance | Correct PROIEL rules, worked examples, source/version/license matrix, training-scheme conversion specification | Domain/IP owners settle decisions; freezes the contract used by A and D |
| D — Automation and orchestration | Structured AI baseline, allowed-input enforcement, job manifests, queue limits, parser prototypes | Uses cleared development material; no test labels or PROIEL examples in prompts/training |

Freeze the shared ID/schema contract early. Until then, streams may investigate
or prototype, but accepting data that depends on that contract waits for the
freeze. Each stream owns separate files/modules or proposals; one integrator
handles shared-file edits and accepts changes after independent checks.

After readiness, repurpose capacity for disjoint passage batches. For example,
two streams generate candidates for different batches, one independently checks
selected candidates, and one handles validation/integration preparation. On
high-risk passages, two streams can generate proposals without seeing each
other's answers before a reviewer compares them. This reduces shared prompting
bias but does not establish statistical independence or human gold.

Use whole sentences with sufficient preceding discourse; do not divide a
sentence's dependency graph among workers. Avoid chapter boundaries as hard
processing boundaries where a syntactic unit crosses them. Information-status
work must retain discourse context and validated entity history across batches.

### 10.3 Integration, provenance, and resource controls

Every work item identifies source/version hash, canonical token/sentence IDs,
guideline version, allowed inputs, requested layers, output schema, and its
input revision. Workers write immutable proposals in isolated files. **One
integrator owns accepted XML and the ID registry**, verifies identity/version,
validates each proposal, and rejects conflicts or stale edits. Failed jobs do
not modify accepted annotations or promote sentence status. Keep checkpoints so
retries cannot duplicate annotations or allocations.

Record model/version, prompt/config hash, input/output hashes, timings, retries,
compute cost, and human review decisions. Keep evaluation/test labels isolated
from generation, critique, and model-selection streams. A model-consensus score
is a review-priority signal, never a replacement for the tier rules.

Benchmark **1, 2, and 4 streams** on comparable development batches; consider
8 only if capacity, cost, and observed throughput justify it. Measure:

- Valid proposals and human-accepted tokens per elapsed hour.
- Human correction/adjudication minutes per 1,000 tokens and audited quality.
- Model time/cost, retries, integration time, and shared-resource contention.
- Backlog size and age of the oldest unreviewed batch.

Cap work in progress at roughly one week of available human review and pause
generation at that cap. Extra generation streams are useful only while they
increase accepted throughput or support better checking without overwhelming
review. Permit batch concurrency within a chosen model family, but do not
assume different workers' errors are independent.

### 10.4 Critical path and near-term target

```text
rights/base-input clearance ───────────────────┐
C: corrected rules + shared contract ─┬─ A ────┤
                                     └─ D ────┼─ entry gate ─ pilot ─ decision
B: independent validation + metrics ──────────┘
                                                     │
                        approved batch production ↔ human review/audits
                                                     │
                                        release validation + rights sign-off
```

A and D can prototype before C freezes the contract; their accepted outputs
must conform to it. B reviews independently. No stream can bypass a failed
entry, quality, or rights gate.

| Relative period from revision kickoff | Concurrent work | Exit condition |
|---|---|---|
| Weeks 1–3 | A–D; human rights/domain decisions and annotator booking | Corrected contract and integrated candidates for editor/metrics/baseline |
| Week 4 | Full workflow trials and independent validation | §9.0 passes; otherwise repair and slide later dates |
| Weeks 5–7 | Blinded overlap, aided/unaided timing, 1/2/4-stream trials, frozen test | Preserved independent labels, agreement/quality/time evidence |
| Week 8 | Review the pilot report/forecast, allow decision contingency, plan the next stage | Go/reduce-scope/repeat decision |
| Weeks 9–12 | Controlled batch ramp, gold expansion, packaging prototypes | Measured accepted throughput and passing audits |

Target a pilot decision in **6–8 weeks** if readiness finishes early and humans
are available; this is a planning target, not a guaranteed duration. Rights
questions, missing annotators, or failed gates extend it. Parallel engineering
can shorten the setup critical path; human annotation/adjudication and final
acceptance remain explicit constraints.

### 10.5 Forecast from measured labor and pipeline throughput

For the first release, use the 10% gold / remaining silver scope from §3. Count
each token in one first-pass category and count additional gold annotation,
audits, and adjudication separately:

```text
human_hours =
    silver_tokens / measured_silver_correction_rate
  + gold_tokens / measured_unaided_first_annotation_rate
  + gold_tokens / measured_independent_second_annotation_rate
  + adjudication_hours + audit_hours + integration_hours
  + remaining_engineering_and_guidelines_hours + release_and_rights_hours

annotation_pipeline_weeks ≈
    max(AI_batch_weeks, annotation_and_review_human_hours / staffed_hours_per_week)
  + pipeline_startup_and_final_acceptance_weeks
```

Use non-overlapping role allocations: the same person's weekly capacity cannot
simultaneously be booked in full for engineering, annotation, and adjudication.
Add prerequisite work on the critical path, and do not add overlapping pipeline
stages twice. Reforecast after the pilot and each initial book batch. The
assumed 40–60% AI labor saving is an experiment hypothesis, not a budget fact.

A simple sensitivity calculation shows the human constraint. **One first human
pass over 137,554 tokens**, excluding the additional gold pass, adjudication,
audits, engineering, and release work, would take:

| Achieved first-pass rate | Human hours | One reviewer at 20 h/week | Two reviewers at 20 h/week each |
|---|---:|---:|---:|
| 150 tokens/hour | 917 | 45.9 weeks | 22.9 weeks |
| 300 tokens/hour | 459 | 22.9 weeks | 11.5 weeks |

The 300-token rate is an **unmeasured sensitivity case**, not a claim about the
current baseline; the gold portion still needs independent unaided rates in
the full forecast. Additional AI streams help most when they improve proposals,
parallelize engineering, or remove machine waiting. They do not halve review
hours simply by doubling generation concurrency. A solo operator can use many
streams but still needs a second qualified annotator and sufficient review time.

For the parallelizable machine portion, estimate
`batch_hours / effective_streams + integration_overhead`; measure effective
rather than requested concurrency because rate limits and retries reduce it.
More streams may reduce elapsed time while increasing total compute cost.

---

## 11. Evaluation

### Intrinsic

- `proiel validate` and graph integrity.
- POS/morphology mapping accuracy against a manually corrected sample.
- Sentence-boundary F1.
- Pre-adjudication syntax UAA/LAA, relation-label diagnostics, empty-node and
  secondary-edge agreement under the scoring contract in §9.5.
- Information-status nominal α plus eligibility, coverage, and abstention rates.
- Parser LAS/UAS on the frozen, independently annotated pilot test blocks.
- Correction rate: edits per 1,000 pre-annotated tokens.
- Total human effort per accepted 1,000 tokens, quality-tier audit results,
  AI compute/cost, and 1/2/4-stream accepted throughput and backlog.

### External (PROIEL, `tmp/` only)

- Freeze our output before running external comparisons. Record which reference
  material has already been inspected; existing full-corpus comparisons are
  exploratory and do not establish an untouched test. Use independently
  annotated SBLGNT test passages for the main quality gate.
- Align by citation and sequence-aware normalized forms in `tmp/`, retaining
  repeated-word ambiguity and unmatched-token counts. Audit the alignment;
  occurrence-zipping within verses is not sufficient for syntactic scoring.
- Report POS/morphology agreement with denominators, coverage, and exclusions.
  The current harness computes only these exploratory metrics. Before adding
  LAS/UAS, require mapped dependent and head identities, eligible gold syntax,
  root/empty-node conventions, and sentence-boundary compatibility. Report
  excluded/ambiguous arcs separately; missing reference annotation is not an
  error by our system.
- Separate **convention differences** (lemma heads, pronoun lemmas, spelling)
  from true errors before drawing conclusions.
- Do not commit PROIEL data or derived alignment tables; aggregate metrics in
  docs are fine.
- Do not feed reference annotations, examples, confusion-derived rule tables,
  or test labels into generation/training streams. Audit the origins of current
  mapping heuristics before accepting them as independently specified rules.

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
| Incorrect training-source clearance | violates intended input policy | exclude UD `grc_perseus`; approve exact versions and upstream provenance before training |
| SBLGNT/MorphGNT license mismatch | release blocked | legal review; a public-domain text does not remove obligations on retained morphology/annotation |
| Annotation subjectivity | low IAA, slow scale | guidelines, double annotation, adjudication, confidence |
| Training-scheme/domain mismatch | poor or structurally wrong pre-annotation | verified conversion to PROIEL, documented losses, independent target-scheme gold |
| Sentence segmentation | invalid/awkward graphs | explicit guidelines; measure boundary F1 |
| Empty/secondary-node loss | corrupted accepted graphs | entry-gated editor round-trip and independent semantic fixtures |
| Information-status cost | scope creep | pilot gate; defer to v2 if IAA < 0.60 |
| Tokenization/lemma drift | broken IDs/alignment | canonical IDs before pilot slicing, versioned registry, ancestry and stale-import checks |
| Cost overrun | incomplete release | gold sample + silver full; prioritize books |
| AI overconfidence/shared errors | silent errors | full human silver review, blinded gold overlap, random audits; consensus is triage only |
| Excess concurrency | backlog, conflicts, increased cost | benchmark 1/2/4 streams, isolated proposals, one integrator, bounded review queue |
| Evaluation exposure | optimistic quality/time claims | frozen splits, preserved independent labels, matched timing arms, fresh tests after tuning |

---

## 13. First 90 days from revision kickoff

- [ ] **D1–D7:** Assign A–D owners, agree the shared ID/schema contract, book
      two annotators/adjudication capacity, and begin versioned rights review.
- [ ] **D1–D21 (parallel):** C repairs rules/provenance; A implements identity
      and editor exchange; B builds independent validation/scoring; D prototypes
      the cleared baseline and job queue. Begin P0.6 without blocking independent
      technical investigation; source use still waits for its clearance.
- [ ] **D22–D28:** Integrated fixtures, canonical pilot rebuild, split/timing
      manifests, and §9.0 entry decision. Failed gates slide dependent dates.
- [ ] **D29–D49:** P3.3–P3.7/P3.10; blinded annotation, aided/unaided timing,
      concurrency experiment, frozen test, and adjudication.
- [ ] **D50–D56:** Review the completed P3.8–P3.9 report/specification; publish
      the pilot decision, choose stream count, confirm human capacity, and
      accept the remaining-effort forecast. This is decision/planning time,
      not a second annotation/adjudication cycle.
- [ ] **D57–D90:** If go, approved training refinement, bounded passage batches,
      gold sample expansion, independent audits, and release packaging in
      parallel. If repeat, repair the failed causes and rerun comparable samples.

These relative dates implement the target in §10.4; they are not evidence that
the entry gate or human staffing is already available.

---

## 14. Open decisions

1. **Rights:** approve exact training versions and output terms; SBLGNT remains
   the selected base. Reopen the edition only if a concrete rights issue arises.
2. **AGNT:** remains separately labeled and excluded from release until cleared;
   any inclusion requires a documented input/morphology migration decision.
3. **Information status:** full v1, or syntax-only v1 with info status in v2?
4. **Empty tokens:** include optional pro-drop subjects, or only intrinsic null
   verbs/conjunctions?
5. **Gold coverage:** finalize the initial 10% passage manifest across all books;
   choose whole-book priorities for the later expansion.
6. **AI:** select allowed model families/checkpoints and measured stream count,
   compute budget, human weekly capacity, and queue limit. Full-silver review is
   defined in §3; sampled-only review does not meet that release scope.
7. **Output license:** CC BY-SA 4.0, dual license, or another arrangement?
8. **Evaluation:** approve the frozen scoring/coverage protocol and fresh test
   blocks; decide which external aggregate metrics to publish.
9. **Editor:** choose the tool and lossless authoritative exchange after the
   worked-fixture trial; do not assume the public CoNLL views serve this purpose.

---

## 15. References

- PROIEL development guide: <https://dev.syntacticus.org/development-guide/>
- PROIEL annotation guide: <https://dev.syntacticus.org/annotation-guide/>
- PROIEL XML schema links: <https://dev.syntacticus.org/development-guide/#the-proiel-xml-format>
  (pin the 2.1 schema and checksum in the toolchain manifest).
- Syntacticus treebank data: <https://github.com/syntacticus/syntacticus-treebank-data>
- PROIEL CLI: `gem install proiel-cli`; commands `proiel validate`,
  `proiel convert conll-u`, `proiel convert conll-x`.
- MorphGNT SBLGNT: <https://github.com/MorphGNT/sblgnt>
- SBLGNT license: <https://sblgnt.com/license/>
- AGNT syntax/discourse plan: [`agnt-syntax-plan.md`](agnt-syntax-plan.md)
- Training candidates requiring versioned approval: AGDT/AGLDT
  (`PerseusDL/treebank_data`), PapyGreek Treebanks, and
  [OGA and its provenance notes](https://github.com/OperaGraecaAdnotata/OGA).
- UD Perseus exclusion evidence:
  [official treebank page](https://universaldependencies.org/treebanks/grc_perseus/)
  and [repository LICENSE](https://raw.githubusercontent.com/UniversalDependencies/UD_Ancient_Greek-Perseus/master/LICENSE.txt).
- Existing repo assets: `python/morpheus_toolkit/morphgnt.py`,
  `python/morpheus_toolkit/passage.py`, `tmp/proiel/eval_proiel_nt.py`,
  `scripts/agreement_report.py`.

---

## 16. Standing constraints

- PROIEL-derived content stays out of committed files; evaluation only, in
  `tmp/`; aggregate metrics in docs are allowed.
- Do not train a shipped model on PROIEL/UD `grc_proiel` without written
  permission. UD `grc_perseus` is also excluded from training under this plan
  unless separately cleared.
- No Latin work.
- No GitHub Actions/CI runs; pushes use `[skip ci]`.
- Private/restricted corpora (TLG/PHI, AGNT until cleared) stay in `tmp/`.
- Keep the existing LXX/AF column formats backward compatible; this is a new
  artifact.
- Establish canonical IDs before pilot annotation; retain identity/migration
  history through release. Never renumber annotated tokens silently.
- AI workers emit isolated proposals against a pinned revision; one integrator
  accepts changes. Multiple AI streams never substitute for independent human
  gold annotation or the required human silver review.
