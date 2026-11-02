# PROIEL GNT annotation guidelines — v0.1

**Status:** v0.1 (2026-11-02), corrected draft; domain approval pending\
**Target:** PROIEL XML 2.1, source `sblgnt`\
**Schema:** [`proiel-gnt-schema.md`](proiel-gnt-schema.md)\
**Plan:** [`proiel-gnt-plan.md`](proiel-gnt-plan.md)

These are proposed rules for the pilot after its entry gate passes. The domain
lead must approve the rules and worked examples before independent annotation.
This revision corrects the earlier structural rules; it does not freeze the
manual or establish linguistic acceptance. The official online guide is itself
a partial transfer of an older manual, so unresolved cases go to adjudication.
No PROIEL treebank token data or annotated examples are reproduced here.

---

## 1. What is annotated

For every sentence:

1. **Sentence boundary** — a syntactic unit, not a verse.
2. **Tokens** — SBLGNT forms; punctuation is presentation, not a token.
3. **Dependency structure** — one primary parent per token, including an
   implicit virtual root; required secondary edges are a separate layer.
4. **Empty tokens** — null verbs/conjunctions when required; routine pro-drop
   subject insertion is disabled pending the policy decision in §5.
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

**Pilot rule:** flag uncertainty before assigning annotation batches. Approve
boundaries before independent overlap annotation; later splits/merges require
new sentence identities, an ancestry record, and revalidation. A chapter batch
is a work allocation, not a requirement to break syntax at the chapter boundary.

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
| `pred` | predication; interpreted together with the governing construction |
| `sub` | subject |
| `obj` | direct object |
| `obl` | oblique argument |
| `adv` | adverbial modifier |
| `atr` | attributive modifier |
| `apos` | apposition |
| `aux` | grammatical support; do not use as the default for a copula |
| `comp` | complement (including clausal complement) |
| `xobj` | open objective complement |
| `xadv` | open adverbial complement |
| `narg` | adnominal argument |
| `arg` | unresolved object versus oblique argument |
| `nonsub` | unresolved object/oblique/adverbial; record the uncertainty |
| `per` | peripheral oblique/adverbial |
| `ag` | agent (especially with passives) |
| `part` | partitive |
| `rel` | apposition or attribute (use sparingly; prefer `atr`/`apos`) |
| `voc` | vocative |
| `parpred` | parenthetical predication |
| `expl` | expletive |

### 4.1 Structural corrections

- **Virtual root:** omit `head-id` for direct dependents; allow several.
  Their relations are `pred`, `parpred`, or `voc`.
  [Sentence boundaries](https://dev.syntacticus.org/annotation-guide/#sentence-boundaries).
- **Coordination:** the conjunction heads ordinary coordination; conjuncts
  and conjunction retain the phrase's grammatical function.
  [Coordination](https://dev.syntacticus.org/annotation-guide/#coordination).
- **Relatives:** attach the clause verb to its antecedent (`atr` restrictive,
  `apos` nonrestrictive, `rel` unresolved); the relative word has its internal role.
  [Relative clauses](https://dev.syntacticus.org/annotation-guide/#relative-clauses).
- **Copulas:** the verb heads the clause; its predicative complement is `xobj`.
  [Predicative complements](https://dev.syntacticus.org/annotation-guide/#predicative-complements).
- **Slashes:** `xobj`/`xadv` need a subject link, directly or inherited.
  With pro-drop this can target the governing verb.
  [Open functions](https://dev.syntacticus.org/annotation-guide/#open-functions-xadv-and-xobj).
- **Ellipsis:** missing verbs/conjunctions use empty nodes; omitted nominal
  arguments do not routinely receive nodes.
  [Gapping](https://dev.syntacticus.org/annotation-guide/#gapping),
  [Empty nodes](https://dev.syntacticus.org/annotation-guide/#empty-nodes).

### 4.2 Project representation and review

Use lowercase XML labels. Primary parents must be in the same sentence and
acyclic; every chain must reach the implicit virtual root. Keep punctuation in
presentation fields. A primary relation must be enabled as primary in the
annotation inventory; `xsub` and `pid` are secondary-only.

Store each secondary edge under its originating token:
`<slash target-id="..." relation="..."/>`. Direction matters: the origin is
the additional governor; the target supplies the missing dependent. Preserve
these edges through editing. A failed semantic check is a review flag even if
the XML passes the XSD. The local validator checks references and label classes;
it does not yet enforce every construction-specific slash requirement.

Use the official [Slash notation](https://dev.syntacticus.org/annotation-guide/#slash-notation)
section for shared arguments and predicate identity. Obtain domain approval for
`pid` direction, inherited slashes, and coordination scope before freezing the
manual. Do not use a generic apposition chain for coordination or put a
relative-clause modifier label on the relative pronoun.

### 4.3 Independently constructed examples — provisional

These classroom sentences and analyses were constructed for this project.
They are not copied from a PROIEL corpus and are **not gold annotations**.
A qualified reviewer must approve them; IDs are local explanatory numbers.
`ROOT` denotes an omitted XML `head-id`, not a serialized token.

| Case and token numbering | Primary edges (`dependent → head : relation`) | Secondary edges (`origin → target : relation`) |
|---|---|---|
| A. Δάμων¹ καὶ² Νικίας³ τρέχουσιν⁴ — “Damon and Nicias run” | `1→2:sub`, `3→2:sub`, `2→4:sub`, `4→ROOT:pred` | none |
| B. Δάμων¹ ὃς² τρέχει³ γράφει⁴ — “Damon who runs writes” (restrictive reading) | `1→4:sub`, `2→3:sub`, `3→1:atr`, `4→ROOT:pred` | none |
| C. Δάμων¹ σοφός² ἐστιν³ — “Damon is wise” | `1→3:sub`, `2→3:xobj`, `3→ROOT:pred` | `2→1:xsub` |
| D. Δάμων¹ σοφός² [∅V]³ — same copular reading without an overt verb | `1→3:sub`, `2→3:xobj`, `3→ROOT:pred` | `2→1:xsub` |
| E. Δάμον¹, χαῖρε² — “Damon, rejoice” | `1→ROOT:voc`, `2→ROOT:pred` | none; no inserted subject |

Example C's secondary XML is a child of token 2:

```xml
<slash target-id="1" relation="xsub" />
```

Example D's token 3 has `empty-token-sort="V"` and no `form`. Its root
attachment still omits `head-id`. Example E deliberately demonstrates two
virtual-root dependents. Case B does not settle nonrestrictive or headless
relative readings. Additional reviewed fixtures are required for `pid`,
shared arguments, null conjunctions, complex coordination, and `xadv`.

---

## 5. Empty tokens

**Proposed pilot policy:** allow `V` for missing verbs and `C` for null
conjunctions when justified by the approved analysis. Do not routinely insert
`P` subjects after every subjectless finite verb. The XSD's ability to encode
`P` is not evidence that this is the official syntactic policy. This resolves
the earlier draft's overbroad insertion rule; domain approval remains open.
See the official [Empty nodes](https://dev.syntacticus.org/annotation-guide/#empty-nodes)
and [Gapping](https://dev.syntacticus.org/annotation-guide/#gapping) sections.

Project requirements:

- Record each insertion's construction, reason, origin sentence, allocated ID,
  review decision, and placement in the authoritative XML order.
- An empty token has `id`, `empty-token-sort`, and a primary `relation`;
  `head-id` is present only for a non-root attachment. Preserve citation/context
  in the XML or sidecar. Omit `form`; do not fabricate a surface word or lemma.
- Allocate new IDs centrally, outside the surface-token range. Workers do not
  invent counters. Preserve existing IDs on rebuilds and edits.
- Preserve every empty node and its primary/secondary edges through the chosen
  exchange. An unsupported empty-node edit must be rejected explicitly.
- If the domain lead elects to add `P` subjects, document that project extension,
  its eligibility rule, its effect on slashes, and measurement denominators.
  Do not mix insertion policies across workers or compare their counts as IAA.
- Before freezing, approve fixtures for gapping, null copulas, and asyndeton.
  Measure insertion rates per eligible construction, with surface-token counts
  kept separate from counts including empties.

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

The quality tiers and frozen split manifest in the [plan](proiel-gnt-plan.md#3-what-done-means)
control acceptance. XML status alone is not a quality tier.

1. **Independent overlap:** two qualified humans annotate the same frozen
   text/boundaries/manual without each other's decisions or parser/AI syntax
   and information-status suggestions. Preserve both submissions and timing
   before scoring or adjudication. Only adjudicated qualifying layers are gold.
2. **Assisted work:** outside the independent overlap, parser/AI proposals may
   seed correction. A qualified human checks every sentence and every enabled
   layer; automatic proposals remain bronze until that work is complete.
3. **Silver audit:** a second reviewer independently annotates the frozen
   random audit sample; adjudicate discrepancies and apply the plan's audit
   acceptance/rework policy. Sampling does not replace the first full review.
4. **Integration:** validate IDs, input version, editable layers, graph and
   provenance before accepting a batch. Rejected imports do not promote status.
5. **Adjudication:** resolve disagreements with the domain lead; record rule
   changes and affected passages. Protect untouched test labels from tuning.

Provenance:

- Preserve `annotated-by` / `reviewed-by` and dates on the sentence.
- Keep field-level edit history in the sidecar: source/version checksum,
  token/sentence IDs, old/new values, worker, model/prompt/config hashes,
  confidence, reviewer decision, and batch identity.
- Record quality tier per sentence and enabled layer in the manifest.
- Never label parser/AI output `reviewed` without the required human review.

---

## 9. Pilot-specific rules

- Annotate Mark 1, Romans 1, 1 John 1, 2 Peter 1, Revelation 1, James 1.
- Retain Mark 1:1–20 and Romans 1:1–15 as the core overlap and add whole
  passage blocks from the other four chapters. Freeze the exact independent
  overlap (target 900–1,200 surface tokens), splits and IDs in the manifest.
- Record information-status uncertainty and its reason; distinguish an
  adjudicated unannotatable case from work that is still undecided.
- If a construction is not covered, write it in the disagreement log with the
  verse and the proposed rule.
- A manual/schema change invalidates affected measurements until the frozen
  comparison protocol specifies reannotation or exclusion. Record every change.

---

## 10. Quality gates

- `proiel validate` / `scripts/validate_proiel_gnt.py`: zero errors.
- Syntax IAA: provisional UAA ≥ 0.90 and LAA ≥ 0.85, using the plan's frozen
  alignment and denominator rules. Report head/label agreement and counts
  separately. Do not apply nominal α to numeric head IDs.
- Information-status IAA: nominal α ≥ 0.60 and substantive labels on ≥ 90%
  of frozen eligible units; otherwise defer.
- Sentence-boundary F1: ≥ 0.90 against adjudicated gold.
- Morphology correction rate: ≤ 15%.
- Throughput: measure accepted surface tokens per total human hour, including
  correction, review, adjudication, imports and rework. The plan's throughput
  targets are provisional planning gates, not achieved performance.

If a gate fails, revise the guideline/tool and repeat the relevant pilot slice
before scaling.


## 11. Approval record still required

Before freezing v1, obtain the domain lead's dated approval of the examples,
empty-node policy, root-level labels, secondary-edge rules, articles,
participles/infinitives, and information-status definitions. The concise table
in §4 is an index, not a complete decision procedure. Do not treat the existing
morphology agreement baseline as validation of any syntactic rule.
