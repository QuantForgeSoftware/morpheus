# PROIEL GNT schema — v0

**Status:** engineering draft (2026-11-02); not frozen for pilot\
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

### Shared ID reservation

Initialize `scripts/proiel_id_registry.py` from the canonical full XML, then
allocate with the exact expected registry-head SHA256 and a unique request ID.
All writers must use the same local directory; copied registries cannot
coordinate. Hash-linked immutable snapshots and a locked atomic head pointer
prevent duplicate reservations; retries with the same original parent/request/
counts recover the original range. Reserved IDs are never recycled. The initial
source checksum and inventories remain pinned. Boundary edits, retirement and
ancestry are still separate work; allocation does not alter accepted XML.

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

- `empty-token-sort="P"` — reserved schema capability; routine pro-drop insertion
  is disabled pending an explicit domain-approved project extension.
- `empty-token-sort="V"` — null verb.
- `empty-token-sort="C"` — null conjunction.
- Empty tokens have `id`, `citation-part`, `head-id`, `relation`, and optional
  `information-status`, but no `form`, `lemma`, `part-of-speech`, or
  `morphology`.
- Provisional policy: use V/C only for syntactically required ellipsis; do not
  insert routine pro-drop subjects. The official syntactic empty-node guide
  describes missing verbs/conjunctions, while XML support for P does not settle
  annotation policy. See the [official guide](https://dev.syntacticus.org/annotation-guide/#empty-nodes).
  Freeze examples and any extension after qualified human review.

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
- annotated primary head chains reach the implicit virtual root, with no cycles;
  multiple overt dependents of the virtual root are valid;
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
7. HEAD — sentence-local head index (0 for an annotated virtual-root dependent;
   `_` for missing syntax)
8. DEPREL — PROIEL relation
9. DEPS — `_`
10. MISC — `TokenId=...|SentenceId=...|Citation=...` plus `InfoStatus=...`
    when present

The XML-backed export (`scripts/validate_proiel_gnt.py --conllu`) includes a
`# source_sha256 = ...` header binding a patch to the exact parsed source tree.
Keep the header when submitting one or more complete sentences. Regenerating or
editing the source invalidates old patches; export a new view before editing.
The bare `to_conllu(sentences)` helper is a public projection without this
identity contract and cannot be imported as an annotation patch.

`scripts/apply_proiel_conllu.py` requires ten columns, consecutive local row IDs,
exact token order/membership and sentence IDs, unchanged forms and citations,
consistent UPOS/XPOS, supported FEATS and MISC, and resolvable local heads. It
persists lemma, XPOS, morphology FEATS, primary heads/relations, and information
status. A complete valid sentence receives the requested annotation status;
status alone does not establish gold/silver quality. Unsupported edits fail.
The importer validates a temporary result before atomically replacing output.
Failed imports do not overwrite existing output, including in-place imports.
Both XML and CoNLL-U writers acquire the same stable sibling `.proiel.lock`
(POSIX flock) before reading through publication, so cooperating in-place jobs
cannot both accept the same stale source version. The lock file persists and
is ignored by Git; its lock releases on process exit. Source directories must
permit this lock file; use a resolved regular source path rather than a source
symlink. Non-cooperating editors still require the final source checksum check.
In-root comments and processing instructions are retained; unsupported external
comments/PIs and DOCTYPE declarations fail explicitly rather than disappearing.

This is a **restricted surface-token editing contract**, not the required
complete editor round-trip. The export rejects empty tokens and secondary/child
annotations rather than dropping them or converting their dependents to roots.
The importer rejects additions, splits, merges, reordered tokens, changed
sentence boundaries, DEPS edits, and native empty/secondary-node patches.
`scripts/apply_proiel_xml.py` now offers a native full-document patch path for
existing empty tokens and slash edges, tied to the original XML byte SHA256.
It preserves header/source/provenance metadata and immutable forms/citations/
presentation, accepts supported token annotation fields and sentence status,
and validates a temporary result before atomic publication. Pass `--schema` to
require XSD validation. New/deleted nodes, changed boundaries, and mutable
provenance remain unsupported; this is not a selected-editor acceptance test.
Existing XML metadata and untouched sentences remain authoritative; provenance
sidecar editing is still open. `scripts/audit_proiel_edits.py` records observed
sentence/token field changes with input/output hashes and caller-declared actor,
origin and model/config. Such declarations are not authenticated review evidence.

For historical whole-chapter pilot IDs, `scripts/migrate_proiel_ids.py` matches
exact chapter titles and ordered sentence forms/citations to a canonical full
source, preserves annotations, remaps local references, and produces a new XML
plus hashed mapping audit bundle. It rejects ambiguities, changed segmentation,
partial chapters and unallocated empty nodes. External sidecars and persistent
boundary-edit allocation remain separate requirements.

---

## 12. Versioning

- `schema_version` in the annotation sidecar (`proiel-gnt-v0`).
- Release tag: `proiel-gnt-v0.1`, etc.
- Never change an existing token/sentence ID silently.
- If the base edition changes, create a new source ID and an alignment mapping;
  do not overwrite the old source.


## 13. Independent graph-layer diagnostics

`scripts/score_proiel_graph_layers.py` requires an explicit caller-frozen JSON
list of `[source_id, reference_empty_id, prediction_empty_id]` mappings, including
`[]` for no matches. Canonical surface identities/forms/citations must agree.
It scores all primary and secondary edges and typed empty detection, with
unmatched nodes/incident edges counted as missing/extra. Reports include hashes,
counts, unmatched identities and an explicit unfrozen-protocol flag. This adds
diagnostics without declaring human independence, gold status or the scoring
protocol frozen; uncertainty estimates remain open.


## 14. Allocation-backed structural proposals

`edit_proiel_boundaries.py` accepts explicit disjoint unannotated split/merge
plans, pins the full input and registry head, reserves fresh sentence IDs and
publishes a new XML/plan/manifest bundle. Tokens remain identical; retired and
new sentence membership is recorded. Same-division merges only; annotated,
review-certified, cross-division or ambiguous presentation edits fail. Retirement
is manifest-bound pending integrator acceptance, not a global accepted ledger.

`insert_proiel_empty.py` accepts explicit V/C nodes and primary reattachments,
with symbolic references resolved to freshly reserved token IDs. Affected graphs
must validate; no missing linguistic choices are inferred. P insertion and edits
to review-certified sentences fail. Input originals remain unchanged; failed
proposals can consume reservations, which are never recycled. The bundles do not
confer domain approval or quality tiers. Both tools use the shared verified
registry membership contract and source lock.


## 15. Review capacity and accepted versions

`proiel_proposal_store.py` requires an explicit pending-token budget and gives
pending proposals exclusive changed-sentence ownership. Identity-preserving
native annotations are checked against exact base-version hashes. Integration
requires an explicit proposal-bound approve/reject declaration with an actor and
evidence; no decisions are generated. Immutable ZIPs preserve XML, exact decision,
evidence and provenance, while a locked atomic HEAD and interrupted-commit
recovery protect accepted versions. Initial source files are untouched.

Format-3 additionally accepts verified unannotated same-division boundary and
explicit V/C proposal bundles. It archives their exact plans/manifests and registry
snapshot chains, binds the genesis source and identity inventories to store
version 0, and replays proofs offline. Accepted proofs must extend one namespace
branch without receipt/ID reuse or resurrection of retired sentence IDs. The
read-only structural verifier never allocates or commits registry state.

All store tiers remain bronze; declarations are not authenticated human review
or gold evidence. Annotated/cross-division boundaries and P insertion remain
unsupported. Stale proposals require explicit rejection or rebasing. Each local
store must have one shared lock directory; copies do not coordinate. Prototype
formats 1/2 are rejected rather than assigned invented retrospective history.
Working exports must stay outside managed store namespaces, including directory
aliases. Inspect reuses its successful audit only within the same held flock;
each subsequent operation still revalidates dependencies, and interrupted-commit
recovery audits candidates before advancing HEAD. Pending identity scope/workload
is recomputed against its historical base; audited backlog totals must satisfy
the configured cap before recovery can advance HEAD. Approval checks workload
before publishing a successor, so resealed shallow hashes cannot consume versions.

`score_proiel_uncertainty.py` supplies diagnostic seeded sentence-cluster
bootstrap intervals for surface UAS/LAS. An explicit complete cluster manifest
must keep each physical reference sentence intact; sampled ratios are weighted
by eligible token totals. Missing gold and empty-head exclusions remain explicit,
and fewer than two eligible clusters yields no interval. A statistical interval
does not establish representative sampling, independence or a frozen protocol.


## 16. Human workflow evidence boundaries

`prepare_proiel_annotation_tasks.py` creates two isolated draft overlap packs
from a clean full-source seed, the pilot draft, the manual and two explicit actor
IDs. Source/manual bytes and assigned token scope match; each pack contains only
its own actor record. Shared seed morphology/POS/lemmas and initial segmentation
remain disclosed. Suggestions, answers, provenance notes and contaminated base
inputs are refused. Pack creation does not start a pilot or establish blinding,
qualification, independent annotation or a frozen manual.

`validate_proiel_tiers.py` validates strict per-sentence/per-layer *claimed* tier
evidence: preserved pinned submissions, distinct declared actors, canonical
scopes despite differing boundaries, adjudication/review/audit links and layer
completeness. Missing claims default to bronze; XML reviewed status never promotes
them. Info coverage distinguishes substantive, unannotatable, undecided and absent
labels. Output has `certification=false`: human authentication, independence,
book-level audits, protocol freeze and tier acceptance remain external.

`proiel_timing.py` appends hash-linked UTC start/pause/resume/finish events under a
local POSIX file lock. It prevents simultaneous active sessions for one actor,
rejects corrupt histories/backwards clocks and summarizes only closed intervals.
Actor kind, activity and workload are explicit caller declarations; no real human
timers are generated by engineering tests. Reported elapsed intervals include any
unrecorded idle time and do not prove human attention or accepted annotation rate.


## 17. Build and seed provenance

The strict CLI build now emits a provenance/completion manifest binding all raw
source files, parser/mapper/builder/exporter code, optional XSD, filters,
segmentation and output hashes. Existing outputs need explicit force; known raw,
code/schema and output aliases fail. Use `--verify-manifest` to check actual
bindings without writes; marker existence alone does not establish completeness.
Canonical allocation still precedes filtering, with unchanged canonical XML.
Generated artifacts and provenance bundles must stay outside the complete raw
input subtree, including physical/case aliases, to avoid poisoning later source
discovery. Strict editing import/export requires one identified direct source.

`proiel_seed_provenance.py` reproduces the exact verified seed and emits every
selected surface token, including unflagged ones, with canonical identity,
raw-input file/line/reference and field-source distinctions. POS/morphology are
converter mappings, not inferred human authorship. Records remain unreviewed with
null confidence and pending mapping-origin audit; optional evidence is pinned
opaquely. Changed annotations must acquire their own evidence rather than inherit
baseline declarations.

## 18. Public views and surface editor bridge

`export_proiel_views.py` produces immutable public CoNLL-U/CoNLL-X bundles and
mandatory loss reports. Canonical identity and out-of-table metadata stay in the
report. Default mode rejects losses; explicit surface mode records omitted empty
nodes, edges, attributes and unmapped morphology. It never replaces an omitted
empty head with a root. PROIEL labels remain PROIEL; UD conformity/full XML
round-trips are not claimed. These exports are not strict editing patches.

The strict editing exporter supports whole-sentence selection while retaining the
entire original-source fingerprint. An actual editor trial preserved that
contract but normalized root labels to `root`. `bridge_proiel_conllueditor.py`
therefore requires explicit source/export-bound choices for every such row,
modifies only those label cells and invokes the unchanged strict importer before
publishing a new proposal bundle. It never guesses prior/root labels or repairs
lost identities. Qualified editor choice, native empty/provenance handling and
interactive usability remain open; see the [workflow](proiel-workflow.md) and
[editor evidence](proiel-editor-evaluation.md).


## 19. Accepted-lineage inspection report

`proiel_proposal_store.py lineage` pins the current version/source hash and emits
versioned ID/hash-only join evidence from fully audited accepted history. Actual
adjacent XML memberships determine structural joins; surface and empty IDs are
separate, retired/new identities explicit, and empty anchors positional only.
Every accepted step retains its source/bundle/proposal/observed-history hashes,
including identity steps that may invalidate linguistic sidecar values.

Reports never migrate external sidecars or certify annotation compatibility;
`certification=false`, `external_sidecars_migrated=false` and tier bronze remain
explicit. Like inspection, the operation may recover a previously completed
commit before its endpoint guard. Optional output is a new file outside managed
store paths/aliases. Semantic validation of version-zero XML is mandatory even
when a modified baseline and its shallow hashes have been fully resealed.


## 20. Same-transaction accepted-proof reuse

Each operation still semantically validates every accepted version and the full
namespace lineage, then freshly hashes every proposal payload. If every manifest
field equals an already validated `approve` outcome, those identical typed bytes
reuse their semantic result only inside that locked audit. Pending/rejected typed
proposals still reconstruct against their historical base. Recovery and newly
published candidates retain complete dependency/cap checks before HEAD advances.
No persistent cache, weaker authenticity claim or store-format change is implied.
