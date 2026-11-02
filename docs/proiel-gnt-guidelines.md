# PROIEL GNT annotation guidelines — v0

**Status:** v0 (2026-11-02), pilot draft  
**Target:** PROIEL XML 2.1, source `sblgnt`  
**Schema:** [`proiel-gnt-schema.md`](proiel-gnt-schema.md)  
**Plan:** [`proiel-gnt-plan.md`](proiel-gnt-plan.md)

These are working guidelines for the 2–3 week pilot. They are intentionally
short; the pilot's disagreement log is expected to produce v1.

---

## 1. What is annotated

For every sentence:

1. **Sentence boundary** — a syntactic unit, not a verse.
2. **Tokens** — SBLGNT forms; punctuation is presentation, not a token.
3. **Dependency structure** — one head per token except the root; PROIEL
   relations.
4. **Empty tokens** — pro-drop subjects, null verbs, null conjunctions where
   needed.
5. **Information status** — PROIEL inventory; optional if pilot IAA is low.
6. **Lemma/POS/morphology** — seeded by MorphGNT; corrected where the mapping
   is wrong.

Do not import PROIEL annotation. Use it only as an evaluation reference outside
the committed treebank.

---

## 2. Sentence boundaries

- Start from SBLGNT punctuation and verse boundaries.
- A sentence may cross verse boundaries; `citation-part` keeps the verse.
- Close a sentence at major punctuation (`.`, `;`, `!`, `·`, `…`) unless the
  editor's punctuation clearly joins a dependent clause to what follows.
- Do not make one sentence per verse by default. Verse-based sentences are a
  fallback, not the target.
- Direct speech: a quotation frame and its content may be one sentence or two;
  follow the syntactic predication, not the quotation marks.
- Coordinated main clauses may stay in one sentence if the coordination is
  tight; split when the clauses are independently punctuated.

**Pilot rule:** if unsure, keep the larger unit and flag it. Boundary changes are
cheaper than re-annotating a wrong head.

---

## 3. Tokenization

- Use SBLGNT/MorphGNT tokens.
- Punctuation and editorial marks are not tokens; put them in
  `presentation-after`/`presentation-before`.
- Keep elision/crasis apostrophes attached to the form where SBLGNT does.
- Do not split a crasis token unless the syntax cannot be represented otherwise;
  if split, record the split in the sidecar and keep stable IDs.
- Do not merge tokens. If a multi-word unit functions as one, use a phrase-level
  relation, not a merged token.

---

## 4. Dependency model

Use the PROIEL 2.1 relations. The short working definitions:

| Relation | Use |
|---|---|
| `pred` | predicate of the clause; the root token normally carries this |
| `sub` | subject |
| `obj` | direct object |
| `obl` | oblique argument |
| `adv` | adverbial modifier |
| `atr` | attributive modifier |
| `apos` | apposition |
| `aux` | auxiliary, article, particle, copula support |
| `comp` | complement (including clausal complement) |
| `xobj` | open objective complement |
| `xadv` | open adverbial complement |
| `narg` | adnominal argument |
| `nonsub` | non-subject when a finer relation is not needed |
| `per` | peripheral oblique/adverbial |
| `ag` | agent (especially with passives) |
| `part` | partitive |
| `pid` | predicate identity |
| `rel` | apposition or attribute (use sparingly; prefer `atr`/`apos`) |
| `voc` | vocative |
| `parpred` | parenthetical predication |
| `expl` | expletive |
| `xsub` | external subject |

Rules:

- Exactly one root per sentence; the root has no `head-id` (or use a null root
  token if the model requires it).
- Every other token has one primary `head-id`.
- Do not put punctuation in the graph.
- Prefer the simplest relation that is true. Do not invent subtypes.
- Articles/determiners normally attach to their head noun with `aux` or `atr`
  following PROIEL practice; be consistent within the pilot.
- Copula: the predicate nominal is `pred`/`comp`; the copula is `aux` unless the
  construction requires otherwise.
- Participles: `adv` for adverbial, `atr` for attributive, `comp`/`xobj` for
  complement, `pred` for predicate.
- Infinitives: `comp`/`xobj`/`xadv` by function; do not use `obj` for a clausal
  complement.
- Relative clauses: `atr` or `rel` on the relative pronoun, with the clause
  attached to the antecedent.
- Coordination: the default PROIEL 2.1 relation inventory in our annotation
  block does **not** contain `conj`. Follow the PROIEL practice: coordinated
  nominals are usually chained with `apos`, with the conjunction attached by
  `aux`/`apos`; coordinated clauses use the relation that matches their
  function. Document the pattern in the pilot disagreement log.
- Do not use an undefined relation. If the pilot concludes that `conj` is
  necessary, add it to the annotation block, document the extension in the
  release notes, and update the validator before using it.

---

## 5. Empty tokens

Use empty tokens only when the relation needs a node:

- **Pro-drop subject (`P`)** — a finite verb with no overt subject. Add an empty
  token before the verb, relation `sub`.
- **Null verb (`V`)** — ellipsis where a predicate is understood but absent.
- **Null conjunction (`C`)** — asyndetic coordination where the relation needs a
  conjunction node.

Rules:

- Empty tokens have `id`, `citation-part`, `head-id`, `relation`, and optional
  `information-status`; no form/lemma/POS/morphology.
- Do not add a pro-drop subject if the subject is expressed by a nominative
  token, even if it is a pronoun.
- Do not add empty tokens for stylistic zero anaphora that has no syntactic
  role.
- Record the policy in the release notes; the pilot measures the rate.

---

## 6. Information status

Use the PROIEL inventory:

`old`, `new`, `old_inact`, `acc_gen`, `acc_inf`, `acc_sit`, `non_spec`,
`non_spec_old`, `non_spec_inf`, `kind`, `quant`, `info_unannotatable`,
`no_info_status`.

Working definitions:

- `new` — first mention, discourse-new.
- `old` — discourse-old and active.
- `old_inact` — previously mentioned but inactive.
- `acc_gen` — accessible via a general/associative relation.
- `acc_inf` — accessible by inference.
- `acc_sit` — accessible from the situation.
- `non_spec` — non-specific.
- `non_spec_old` / `non_spec_inf` — combinations of the above.
- `kind` — kind-level reference.
- `quant` — quantifier restriction.
- `info_unannotatable` — cannot decide; use instead of guessing.
- `no_info_status` — annotatable but undecided; use sparingly.

Annotate only where the token has a referential/quantificational role. Do not
force a status on every function word. If pilot IAA is below 0.60, ship v1
syntax-only and defer this layer.

---

## 7. Lemma, POS, morphology

- Start from MorphGNT.
- Correct POS/morphology only where the mapping is wrong; log the reason.
- Use the PROIEL POS inventory and 10-field morphology.
- Lemma convention: MorphGNT; do not silently switch to PROIEL/AGNT lemmas.
- Proper names: `Ne` where the name is a person/place/people; common nouns `Nb`.
- Conjunctions: `C-` for coordination, `G-` for subordination where the
  MorphGNT `C-` mapping is wrong.
- Particles: `X-` only if no better PROIEL class applies; prefer `Df`/`I-`/`C-`/
  `G-` when clear.
- Articles used as pronouns: `Pp` with the appropriate morphology, not `S-`.

---

## 8. Annotation workflow

1. Pre-annotate with the parser/AI baseline.
2. Annotator corrects sentence boundaries, heads, relations, empty tokens,
   information status.
3. Reviewer checks a sample and all low-confidence sentences.
4. Adjudication meeting resolves disagreements; guidelines are updated.
5. The sentence is marked `reviewed` only after adjudication.

Provenance:

- `annotated-by` / `reviewed-by` on the sentence.
- Sidecar JSONL for token-level source/confidence:
  `{"token_id": ..., "source": "human|parser|llm|mapping", "confidence": ...}`.
- Never label parser/AI output `reviewed` without human review.

---

## 9. Pilot-specific rules

- Annotate Mark 1, Romans 1, 1 John 1, 2 Peter 1, Revelation 1, James 1.
- Double-annotate Mark 1:1–20 and Romans 1:1–15.
- Use `info_unannotatable` freely; do not guess.
- If a construction is not covered, write it in the disagreement log with the
  verse and the proposed rule.
- Do not change the schema mid-pilot unless the change is required for
  validation; record every change.

---

## 10. Quality gates

- `proiel validate` / `scripts/validate_proiel_gnt.py`: zero errors.
- Syntax IAA: Krippendorff's α ≥ 0.70 on heads/relations.
- Information-status IAA: α ≥ 0.60; otherwise defer.
- Sentence-boundary F1: ≥ 0.90 against adjudicated gold.
- Morphology correction rate: ≤ 15%.
- Throughput: ≥ 100 tokens/hour (syntax + info), ≥ 150 (syntax only).

If a gate fails, revise the guideline/tool and repeat the relevant pilot slice
before scaling.
