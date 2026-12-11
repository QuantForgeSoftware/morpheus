# morpheus-toolkit

A Unicode/JSON layer around the [Morpheus](../) Ancient Greek morphological
analyzer. Morpheus itself speaks beta code and prints Perseus-format analyses;
this package makes it usable on arbitrary Greek texts:

- **Unicode in/out** — converts UTF-8 Greek to beta code (and back) with
  [`beta-code`](https://pypi.org/project/beta-code/).
- **Structured output** — parses Morpheus's analyses into records with lemma,
  fine-grained POS, and morphological features; emits JSON.
- **Ranking** — re-orders candidate analyses by lemma frequency (and optional
  context). Morpheus sorts candidates alphabetically by lemma, which puts the
  wrong reading first surprisingly often (e.g. `θεοῦ` → the verb θεάομαι).
- **Tokenization** — splits raw Greek text into tokens.
- **Passage alignment** — `morpheus-toolkit align` locates a transcription in a
  base edition (MorphGNT or plain text), classes every difference, and restores
  the edition's readings for analysis; scriptio continua supported.
- **Alignment** — uses the engine's `-q` delimiter so misses stay in position.
- **Case handling** — Greek input is normalized to lowercase beta code before it
  reaches the analyzer (which only matches lowercase), so corpus-style uppercase
  input works as-is; Latin passes through untouched.

## Install

Build the analyzer first (from the repository root):

```bash
scripts/build.sh            # -> bin/cruncher
```

Then install the toolkit:

```bash
python3 -m venv .venv
.venv/bin/pip install -e python/ pytest
```

## CLI

```bash
# raw UTF-8 text
.venv/bin/morpheus-toolkit analyze text.txt --json out.jsonl

# a columnar token file (MorphGNT / Apostolic Fathers); token is column 5
.venv/bin/morpheus-toolkit analyze data/morph/011-didache.txt --morphgnt
```

For a whole corpus, `scripts/analyze_corpus.py` keeps the reference/gold columns,
writes JSONL, and prints a coverage summary:

```bash
scripts/analyze_corpus.py ../apostolic-fathers/data/morph/*.txt \
    --ref-field 1 --token-field 5 --lemma-field 7 --lang-field 8 --lang-value grc
```

The Apostolic Fathers (Greek, 63,222 tokens) come out at **98.4% analyzed**.

### Passage alignment (`align`)

`align` locates a transcription of a manuscript page inside a base edition
(MorphGNT directory or file, or any plain UTF-8 text) and classes every
difference. This is the layer for bare uncial pages: instead of feeding damaged
forms to the analyzer as dictionary words, the aligner restores the edition's
readings wherever the letters agree.

```bash
.venv/bin/morpheus-toolkit align page.txt --base-text /path/to/morphgnt/ \
    --json page.jsonl --variants variants.tsv

# scriptio continua: no word spaces in the transcript; boundaries come from the base
.venv/bin/morpheus-toolkit align page.txt --base-text /path/to/morphgnt/ --continua
```

Every token is classed `equal`, `orthographic` (subclasses `abbreviation`,
`elision`, `crasis`, `run-together`), `partial`, `substantive`, `lacuna`, or
`extra`. The JSONL carries the aligned base reference, both readings, and a
restored form: the edition's reading for equal/orthographic/partial/lacuna, the
manuscript's own reading for substantive/extra/crasis. Analyses run on the
restored forms, so diacritics are recovered wherever the letters agree — and a
substantive variant is always analysed as the manuscript wrote it, never
silently replaced by the edition. `--variants out.tsv` lists every non-equal
row (manuscript, base, ref, class, subclass, restored). Below
`--min-confidence` (default 0.6) the command exits 2 without aligning; an
unloadable base text exits 1.

Options: `--base-format {auto,morphgnt,text}`, `--k` (k-gram length for
identification, default 8), `--ignore-accents`, `--no-analysis`, `--profile`,
`--sample`, `--jobs`.

Measured on 42 synthetic uncial pages cut from MorphGNT (light / heavy /
scriptio continua damage): 41/42 anchored in the right passage, scrambled text
refused 8/8, and in the text modes every equal and orthographic token was
classified exactly right (light 1,841 equal / 103 orthographic / 19 of 19
substantive; heavy 1,484 / 213 / 42 of 44 — two flagged as extra) — with **0
substantive variants hidden as equal/orthographic/partial**. Restored analysis
lifted accent-insensitive lemmas from 78.5% → 92.1% (light) and 70.7% → 92.5%
(heavy). Synthetic only — no real transcription was available with a checked
licence. Harness:
`scripts/passage_eval.py`.

## Python

```python
from morpheus_toolkit import Morpheus

morpheus = Morpheus()                      # uses ./bin/cruncher + bundled frequencies
for result in morpheus.analyze_text("ἐν ἀρχῇ ἦν ὁ λόγος"):
    best = result.best
    print(result.token, best.pos, best.lemma, best.feature_string())
```

## Languages

Morpheus parses Latin as well as Greek. Set `language="latin"` (CLI:
`--language latin`) and the tokens are passed through untouched (no beta-code
round-trip):

```python
Morpheus(language="latin").analyze_text("femina amo dominus")
```

## Strong's numbers and confidence

Every Greek analysis carries a **Strong's number** (from the SBLGNT lemma mapping)
and a softmax **confidence**; Latin analyses have neither:

```python
best = morpheus.analyze_text("θεοῦ")[0].best
best.strongs         # 2316
best.confidence      # 0.32
best.pos_confidence  # 0.87  (P(the analysis's coarse POS class is right))
```

The Strong's table is MorphGNT-convention, so a few Morpheus spelling variants
(γίγνομαι vs γίνομαι) resolve through their lemma variants when possible.

## Ranking

The bundled frequency table is derived from the MorphGNT SBLGNT (CC-BY-SA 4.0).
Rebuild it with:

```bash
scripts/build_lemma_frequencies.py --morphgnt-dir /path/to/morphgnt
```

Measure agreement against a gold corpus with `scripts/agreement_report.py`:

```bash
scripts/agreement_report.py --morphgnt-dir /path/to/morphgnt          # SBLGNT
scripts/agreement_report.py ../apostolic-fathers/data/morph/*.txt \
    --lemma-field 7 --pos-field 2 --source-field 9 --lang-field 8 --by-source
```

Measured effect of ranking (gold = the corpus lemma; "top1" = gold is the first
candidate; "before" = Morpheus order, "freq" = after frequency ranking):

| Corpus | tokens | coverage | top-1 before | top-1 freq | POS |
| --- | ---: | ---: | ---: | ---: | ---: |
| SBLGNT (MorphGNT) | 137,554 | 93.7% | 86.7% | **93.0%** | 76.6% |
| Apostolic Fathers (all) | 63,222 | 91.2% | 84.8% | **90.1%** | 74.3% |
| — of which MorphGNT-sourced | 52,094 | 96.5% | 89.8% | **95.9%** | 75.5% |

The Apostolic Fathers rows were re-measured after the LXX stemlib additions (see
below); the SBLGNT row predates them and was not re-run.

Ranking adds ~6 points of top-1 lemma accuracy over Morpheus's native order,
out of domain. The lower numbers on the `grc_proiel_lg` subset reflect the noise
in that (machine-generated) reference more than Morpheus itself.

Two contextual approaches were built and measured but do **not** beat plain
frequency ranking, so both are off by default:

- a POS-bigram Viterbi tagger (`tagger.py`, `--tagger`): 92.9% vs 93.0%;
- joint (lemma, POS) frequency (`--joint`): 91.9% top-1 but 77.8% POS (vs 76.2%).

They need a *learned* emission model (P(lemma | tag)) and a proper tagger to pay
off; the bundled hand-built model is not enough.

A third approach **does** measure positive on exactly the ambiguity plain frequency
can't resolve — function-word homographs whose reading depends on the neighbours
(ὃ → ὁ/ὅς, τε → σύ/τε, ἢ → εἰμί/ἠμί/ἤ/ἦ). `--homographs` (API:
`use_homograph_context=True`) re-ranks a token's candidates by P(gold lemma | form,
prev POS, next POS) from the bundled table `data/homograph_contexts.json` (644
forms; trained on SBLGNT + Apostolic Fathers + PapyGreek, all CC BY-SA — rebuild
with `scripts/build_homograph_contexts.py`). Context is the neighbours' own ranked
top-1 POS and resets at verse/sentence boundaries, so there is no train/test
mismatch. Measured on the shipped default (flag off → on): SBLGNT 94.7→**94.9%**,
Apostolic Fathers 90.2→**90.7%**, PROIEL Greek NT 92.2→**93.1%** — the gain transfers
to unseen text. On classical AGLDT it is 93.7→**93.3%** (the table is Koine/NT-trained;
classical usage of these function words differs), which is why it stays opt-in. Off by
default; with it off, behavior is byte-identical. Most of Morpheus's ambiguous forms
are in fact unambiguous in the gold (only 42/644 table forms have a split), so the
effect is small but real and positive on every corpus measured.

### Learned re-ranking

Learned re-ranking is **on by default for Greek** (`--no-learned`; API
`Morpheus(use_learned=False)`); with it off no model is loaded and behavior is unchanged.
It re-orders a token's candidates with a
small bundled model (`data/learned_reranker.json`) instead of plain frequency. It is a
per-token averaged perceptron trained on pooled commit-safe gold — SBLGNT + Apostolic
Fathers + **AGLDT v2.1 Greek** (CC BY-SA 3.0 US) — 385,758 analyzable tokens. Features:
lemma frequency and its *rank*, fine POS, stem type, **morphological feature values**
(person/number/tense/voice/case/gender/…), and POS interactions with the neighbouring
tokens' frequency-ranked POS. Most of what frequency ranking already gets right is
preserved (frequency is a feature); the model adds the signals frequency alone cannot
see. Rebuild with `scripts/build_learned_model.py` (add `--agldt-dir …`; `--agldt-limit N`
subsamples AGLDT to balance the pool against the Koine corpora).

Top-1 lemma, frequency ranking → learned (flag off → on):

| corpus | tokens | freq | learned |
| --- | ---: | ---: | ---: |
| SBLGNT (MorphGNT) | 137,554 | 94.6% | **94.7%** |
| Apostolic Fathers (all) | 63,222 | 90.5% | **90.2%** |
| PROIEL greek-nt (**independent**) | 132,366 | 91.8% | **92.1%** |
| AGLDT v2.1 Greek (classical, adaptive table) | 469,254 | 92.8% | **93.8%** |

Pooling the classical treebank into training is what makes the model strong on classical
text (+3.0pp over the Koine-only model, +1.0pp over frequency ranking with the classical
table) at the cost of a
~0.3pp Koine drift (within build noise; the larger, unbalanced pool cost ~0.7pp, hence
the `--agldt-limit` balance). Round 18 pools PapyGreek too, under a document-level
held-out split (held-out PG: frequency 94.2% → learned **96.1%**); the NT-family corpora
move within ±0.2pp. It cannot resolve feature-level homographs inside one lemma
(e.g. εἰμί imperfect 3sg vs 1sg, which need lemma-level context).

### Adaptive domain tables

Adaptive table selection is **on by default for Greek** (`--no-adaptive-tables`; API
`Morpheus(adaptive_tables=False)`); caller-supplied `frequencies=` are never overridden.
It removes the need to hand-pick
the frequency table: it scores every bundled table against the input's candidate lemmas
(by their normalized rank inside each table) and uses the best fit. Verified selections:
SBLGNT→Koine, Apostolic Fathers→AF, AGLDT classical→classical, PROIEL Greek NT→Koine,
LXX→LXX, PapyGreek papyri→papyri. The
payoff of getting the register right is large:

| corpus | Koine table (fixed) | adaptive |
| --- | ---: | ---: |
| AGLDT v2.1 Greek (classical) | 86.2% | **92.8%** |
| PapyGreek (papyri) | 84.6% | **87.7%** |
| Apostolic Fathers | 90.2% | **90.5%** |
| SBLGNT | 94.6% | 94.6% |

On classical text, automatic selection recovers **+6.6pp** over the Koine default (and
matches passing the classical table by hand); on papyri, **+3.1pp**. Inputs under 40
tokens keep the default table.

### Confidence calibration

Reported `confidence` is a softmax over the ranker's scores, which are *ordering*
scores, not probabilities — so the raw softmax is badly scaled. A temperature per
score path (bundled `data/calibration.json`, fitted by NLL grid search on SBLGNT with
`scripts/calibrate.py`) scales it:

- **frequency scores** (`--no-learned`): T=0.08, top-1 expected calibration error
  **0.207 → 0.137** on SBLGNT and **0.203 → 0.135** on the Apostolic Fathers;
- **joint (lemma, POS) scores** (`--joint`): T=0.12, ECE **0.198 → 0.137** (SBLGNT) /
  **0.192 → 0.133** (AF);
- **learned scores** (the default path): the learned model's scores turn out natively
  calibrated — T=1.03, ECE **0.004** (SBLGNT) / **0.002** (AF), ~30× tighter than the
  calibrated frequency path.

`pos_confidence` estimates P(this analysis's coarse POS class is right). The class
mass alone is peaked for the *lemma*, not the class (SBLGNT mean ~1.0 against 81%
accuracy), so it is multiplied by a per-class reliability fitted on SBLGNT — ECE
**0.19 → 0.002** on the learned path and **0.19 → 0.021** on the frequency path
(AF transfers at 0.003 / 0.020). The fitted rates also make the known
Morpheus↔reference convention gaps explicit: when Morpheus says `A` the reference
usually says `R` (determiners like αὐτός are tagged `A` here but `RD`/`RP` there;
rate 0.04), and its `X` particles are usually reference `C` conjunctions (0.07).

Proposals (recovery / numerals / unknown-as-proper) are only attached to tokens with
no analyses, so their softmax is *conditional on the generated candidate set* and a
lone proposal would report 1.0. A per-strategy accuracy fitted through the shipped
API path on PapyGreek (`scripts/calibrate.py --proposal-priors --papygreek-dir DIR`)
scales them — measured top-1 rates: spelling **0.49**, name **0.27** — so a lone
proposal reports its strategy's measured rate.

Pass `temperature=1.0` to opt out; the value stays in `[0, 1]`.

### Convention profiles

`--profile morphgnt` (API `Morpheus(profile="morphgnt")`) selects a named output
convention from a registry (`morpheus_toolkit/profiles.py`); several can be combined
with a comma (`--profile morphgnt,base-lemmas`), applied left to right.

- `morphgnt` / `lxx` — dictionary forms. In practice Morpheus's Unicode output already
  matches the MorphGNT/LXX dictionary-form convention — articles are lemmatized under
  nominative `ὁ`/`RA`, personal pronouns under `ἐγώ`/`σύ`, demonstratives under
  `οὗτος`/`ἐκεῖνος` — so the bundled article transform is **idempotent**: it is a
  guard, and the registry is the extension point for corpus-specific conventions.
- `base-lemmas` — compound verbs lemmatize to the base verb (the preverb stays in the
  caller's prefix column). A preverb is stripped only when the remainder resolves as
  an attested verb in the analyzer's joint (lemma, POS) table (falling back to the
  bundled Koine table), and contracted compounds (δια+ἔρχομαι → διέρχομαι) are
  recovered by tail-matching guarded on attested preverb remnants. This is the
  analyzer-guarded mode `build_morph_lxx.py --base-lemmas` uses.

### Performance and packaging

`Morpheus(jobs=N)` / CLI `--jobs N` splits analysis across N concurrent `cruncher`
subprocesses (alignment preserved because chunks are contiguous). On the Apostolic
Fathers this measures **3.06×** at `jobs=4` with byte-identical analyses.
`scripts/package.sh` builds a wheel into `dist/` locally, using only the build backend
(no external hosting). A design for a Unicode-native C input path — to remove the beta
round-trip entirely — is in [`../docs/unicode-native-input.md`](../docs/unicode-native-input.md).

## Recovery pre-pass (spelling variants and names)

Documentary and post-classical texts spell words in ways the stemlib does not know:
itacism (ὑγειαίνῃς for ὑγιαίνω), gemination, sandhi (μὲγ for μέν), dropped iota
subscripts, or an oblique form of a name the stemlib simply lacks (Δωρίωνος). The
recovery pre-pass (`--no-recovery`; API `Morpheus(recovery=False)`) fires **only on
tokens the stemlib could not analyze at all** and proposes candidates from two
rule-generated sources:

- **spelling variants** (`recovery.spelling_variants`) — bounded, closest-first
  orthographic normalization built from primitive edit operations on the
  normalized form: vowel classes ι-first (ι/ει/η/υι/υ/οι/ου), ε/αι, ο/ω;
  consonant classes τ/δ/θ, κ/γ/χ, π/β/φ; geminate simplification and doubling
  (ρρ σσ ττ λλ μμ νν ππ κκ ββ γγ δδ θθ φφ χχ); internal nasal assimilation
  (νπ → μπ, νβ → μβ, νφ → μφ, νκ → γκ, νχ → γχ, νγ → γγ; συνπροσγενόμενος →
  συμπροσγενόμενος); documentary ο/οι, ει/ε, ζ/σ and μψ/ψ; the final -ν/-ς toggle
  including sandhi spellings (μὲγ → μέν); and dropped iota subscripts restored on
  single η positions — the accent-insensitive cruncher mode does not ignore the
  subscript, so ῃ forms match only when it is present. Every single operation is
  tried first, then every pair of *eligible* operations is merged (slot+slot,
  slot+geminate, slot+global), so a form with several deviations at once
  (θρυδάκεια → θριδάκια: υ→ι + ει→ι) is still reachable; the list is
  deterministic and capped at 96 candidates. Every variant the stemlib analyzes is
  attached as a candidate with `proposed=True` and `recovered_from` naming the
  variant.
- **name candidates** (`recovery.name_candidates`) — case-ending → nominative rules
  for name-like surfaces (Δωρίωνος → Δωρίων, Ἀχιλλᾶτος → Ἀχιλλᾶς, Χοινώθμεως →
  Χοινωθμις). When the stemlib confirms a reading whose lemma matches the candidate
  (accents ignored), that reading is used; otherwise the rule-generated nominative
  is proposed directly as a synthetic `stemtype="proper"` analysis, re-accented
  from the active frequency table and capitalized to match the surface.

The pre-pass never touches tokens that already have candidates — their analyses are
byte-identical with it off or on — and proposals go through the regular ranking, so a
proposal can only win when ranking justifies it. Measured on PapyGreek (all 36,455
word tokens; learned + adaptive defaults with the papyri table, `--numerals`; recovery
off reads 95.2% coverage / 87.2% ranked / 1,750 unanalyzed tokens under the same
harness):

| metric | Round 16 | Round 17 | Round 18 |
| --- | ---: | ---: | ---: |
| coverage | 99.2% | 99.4% | 99.4% |
| top-1 ranked (exact / accent-insensitive) | 87.9 / 89.3% | 88.1 / 89.5% | **89.4 / 90.8%** |
| top-1 learned (exact / accent-insensitive) | 89.7 / 91.2% | 89.9 / 91.4% | **90.2 / 91.7%** |
| unanalyzed tokens | 296 | 235 | 235 |

Round 17's tail pass (operation-based variant generation with pairwise composition,
internal nasal assimilation, extended geminates, the vowel-less numeral-letter rule,
and three curated nouns) closes another 61 misses. Round 18 adds the canonical-lemma
scoring fix (+1.3pp ranked — the πηρός/παρά form-element pollution) and a retrained
learned model (+0.3pp learned; PapyGreek pooled with a document-level held-out split):
exact top-1 hits among recovered tokens rise to **660** spelling / 132 name. The
residual is dominated by
editorially marked or truncated forms (157), numeral tokens outside the table and rule
(14), and single-token scribal or technical forms. The 1,295 recovered forms split 422
spelling-only / 331 name-only / 542 from both (exact top-1 hits among recovered tokens:
634 spelling, 132 name at Round 17). Coarse POS
agreement reads 80.1% → 79.7% because the newly covered tokens enter
that metric's denominator and agree at ~70% — a completeness effect, not a regression
(coverage and top-1 can only rise: a miss has no candidates to lose). On clean literary
corpora the pre-pass fires on the few remaining misses and measures neutral-or-positive:
the LXX (623,685 tokens) reaches 100.0% coverage (99.81% before) with top-1 unchanged,
and on the gate corpora (SBLGNT, AF, AGLDT, PROIEL — PapyGreek joined the gate in
Round 17) every coverage/top-1 metric is up-or-equal (AGLDT's learned top-1 moves
−0.01pp: the recovery's new variants alter a few previously-recovered tokens'
candidate sets) —
AF's analysis rate rises 98.4% → 99.4%, which is also what moves its
coarse POS down slightly (the same completeness effect).

## The Septuagint (LXX)

Morpheus's Greek stemlibs carry a generated `nom.lxx` with ~4,500 proper names and
curated common words taken from a reference morphological analysis of the LXX, plus
explicit verb entries for inflections the generative paradigms miss. Against that
corpus (623,685 tokens) Morpheus now analyzes **100%** — 99.81% from the stemlib, and
the residual interjections and rare forms are resolved by the recovery pre-pass (on by
default). The stemlib entries are regenerated with
`scripts/build_lxx_stemlib.py` — see the root [README](../README.md#septuagint-lxx).

Two disambiguation models trained on that corpus are bundled in `data/`:
`pos_bigram_lxx.json` (16 coarse POS tags) and `lemma_frequencies_lxx.json`
(12,943 lemmas, with plain frequencies plus joint lemma×POS counts). Rebuild
them from a local checkout of the reference corpus:

```bash
scripts/build_pos_model.py --format mlxx --corpus-dir /path/to/lxx-corpus
scripts/build_lemma_frequencies.py --format mlxx --corpus-dir /path/to/lxx-corpus
```

### Full-corpus annotation

`scripts/build_morph_lxx.py` analyzes every token of the corpus with Morpheus —
two-pass accent handling, frequency ranking, Viterbi POS-bigram disambiguation — and
writes re-annotated files in the reference format (`form type parse lemma [prefix]`,
with `parse` = Morpheus's full 8-char parsing code):

```bash
scripts/build_morph_lxx.py --corpus-dir /path/to/lxx-corpus \
    [--out-dir tmp/lxx/morph-lxx] [--dictionary-forms] [--base-lemmas]
```

Tokens with no candidate fall back to the corpus's own annotation (counted per book
in `summary.txt`), so the output is complete. Lemma convention is compound lemmas in
canonical beta, uppercased to match the corpus style.

Two opt-in convention modes align the output with the reference's dictionary-form
practice (both off = natural Morpheus output):

- **`--dictionary-forms`** — closed-set surface forms get the reference's
  dictionary-form convention: articles → ὁ/RA, personal pronouns → ἐγώ|σύ/RP,
  demonstratives → family nominative/RD (three embedded tables derived from the
  corpus; unambiguous forms are forced before Viterbi, homographic article/relative
  pairs stay contextual). Where Morpheus offers the target lemma in several same-POS
  feature readings (masc/neut homographs), a per-spelling tie-break table decides —
  the reference's own accent notation correlates strongly with the reading
  (`AU)TOU=` is 97% GSM, `AU)TOU\S` ~100% APM).
- **`--base-lemmas`** — compound verbs lemmatize to the base verb (the preverb stays
  in the prefix column). A preverb is stripped only when the remainder resolves as an
  attested verb; contracted compounds (δια+ἔρχομαι → διέρχομαι) are recovered by
  tail-matching guarded on attested preverb remnants.

Agreement with the reference corpus on Morpheus-analyzed tokens, natural output vs
both conventions enabled:

| mode | lemma | coarse POS | parse fields |
|---|---|---|---|
| natural (no flags) | 90.25% | 85.09% | 76.26% |
| `--dictionary-forms --base-lemmas` | **94.23%** | **90.54%** | **79.75%** |

Both models were trained on this same corpus, so these numbers measure domain
consistency as much as absolute accuracy — a floor for untagged LXX text, not a
celling claim. Residual disagreement is dominated by documented reference quirks
(surface-form lemmas like τοῦ→τοῦ; ἰδοὺ lemmatized as ὁράω), the ἕως/ἠώς homograph
(277 tokens), and ~286 compound verbs the reference keeps unstripped while the
base-lemma heuristic strips (etymologically they are compounds).

## Latin

The Latin analyzer (`language="latin"`, CLI `--language latin`) was benchmarked for
the first time in Round 8 against the PROIEL treebanks (CC BY-NC-SA — measurement
docs only, nothing PROIEL-derived is committed):

| corpus | tokens | coverage | top-1 raw | top-1 ranked | POS |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vulgate NT (latin-nt) | 110,774 | 98.4% | 81.1% | **90.5%** | 78.3→81.9 |
| Caesar Gallic War | 27,397 | 96.9% | 74.3% | **85.1%** | 74.4→78.0 |
| Cicero Atticus letters | 45,580 | 97.1% | 78.0% | **86.5%** | 72.9→75.1 |
| Persius Satires | 17,554 | 94.7% | 74.8% | **83.8%** | 73.8→78.2 |
| Palatine Agricultural Poems | 11,979 | 97.5% | 75.5% | **85.2%** | 71.7→74.3 |

A bundled table `data/lemma_frequencies_latin.json` (6,052 lemmas / 55,409 tokens)
derives from the AGLDT v2.1 Latin treebanks — Caesar, Cicero, Propertius, Sallust,
Vergil, Ovid, Phaedrus, Augustus's *Res Gestae*, Suetonius, Tacitus and Jerome's
Apocalypse (PerseusDL/treebank_data, CC BY-SA 3.0 US). It lifts top-1 by +8.5 to
+10.8 points on all five corpora; the four classical ones share no text with the
table, so the gain is cross-corpus generalization, not memorization.

```bash
scripts/build_lemma_frequencies.py --format agldt \
    --corpus-dir /path/to/treebank_data/v2.1/Latin/texts \
    --out python/morpheus_toolkit/data/lemma_frequencies_latin.json
```

As with the LXX/AF tables, it is **not** auto-loaded by `Morpheus(language="latin")`;
pass it explicitly (`frequencies=...`) or use a script that does. The table carries
plain frequencies only — Morpheus's Latin analyzer cannot separate adjectives from
nouns (both surface as `N`), so joint lemma×POS counts would demote correct readings.
Latin lemmas in the stemlib carry `#N` homonym markers (`sum#1`);
`normalize_lemma()` strips them, which alone is worth ~3 points on the Vulgate.

## Classical Greek

Benchmarked in Round 9 against AGLDT v2.1 Greek (PerseusDL/treebank_data,
CC BY-SA 3.0 US): **469,254 word tokens** — Homer (~200K), Sophocles, Aeschylus,
Athenaeus, Herodotus, Polybius, Diodorus, Thucydides, Plutarch, Hesiod, Lysias,
Plato, Aesop, Homeric Hymns, Apollodorus.

| corpus | tokens | coverage | top-1 raw | top-1 ranked | POS |
| --- | ---: | ---: | ---: | ---: | ---: |
| **All** | 469,254 | **99.8%** | 79.9% | **91.4%** | 85.1% |
| Homer (epic) | 200,091 | 100.0% | 78.5% | 91.2% | 88.1% |
| Sophocles (tragic) | 40,851 | 99.8% | 75.8% | 88.9% | 83.7% |
| Thucydides / Herodotus (Attic/Ionic prose) | 51,127 | ~100% | ~82% | ~92% | ~77% |
| Diodorus Siculus | 23,037 | 99.9% | 86.2% | **95.4%** | 84.6% |

(The table is the Round 9 measurement, before learned re-ranking and adaptive
tables; the shipped defaults now read **92.8%** ranked / **86.0%** POS on the full
corpus — see Adaptive domain tables.)

Two findings:
- The only systematic gap was **elision-mark encoding**: classical editions mark
  elision with a word-final combining comma above (U+0313, δ̓ = δέ), which the beta
  converter rejected — 34K tokens, mostly in Homer. `to_beta()` now maps a
  *word-final* U+0313 to the ASCII apostrophe Morpheus already recognizes; coverage
  went from 92.8% to **99.8%** with no stemlib changes (every elided form resolves
  through existing entries). Mid-word combining marks are untouched, and all
  committed gold corpora contain zero word-final U+0313.
- The residual misses (708 tokens, 0.15%) are editorial fragments and one-off rare
  names — no stemlib additions were made for them.

A bundled table `data/lemma_frequencies_grc.json` (21,889 lemmas / 476,401 tokens)
derives from the same treebanks; rebuild with:

```bash
scripts/build_lemma_frequencies.py --format agldt \
    --corpus-dir /path/to/treebank_data/v2.1/Greek/texts \
    --out python/morpheus_toolkit/data/lemma_frequencies_grc.json
```

As with the other domain tables it is not auto-loaded; pass it explicitly.
Cross-checked against PROIEL Herodotus (CC BY-NC-SA, measurement only): coverage
99.8%, ranked top-1 90.2% exact — the classical table beats the Koine one by +4pp
on that independent text.

**Training use.** The same AGLDT gold is pooled into the learned re-ranker (see Learned
re-ranking) and used to build a classical POS bigram model
(`scripts/build_pos_model.py --format agldt` → `data/pos_bigram_grc.json`). The classical
bigrams are the better choice for classical text *if* the Viterbi tagger is used (Homer
POS 87.3% vs 84.8% with the Koine bigrams), but the tagger still trails plain
frequency-ranked POS (85.2% on AGLDT) — the long-standing finding that the bigram
tagger doesn't pay off stands. (The `AGDT2`, `v2.0`/`v1.6`/`v1`, and `IGDS` trees in the
same repository are redundant or negligible; only `v2.1` is used.)

## Papyrus numerals

Papyri write numbers as bare Greek letters (β = 2, κθ = 90, λϛ = 36 …), and the
stemlib has no entries for them — in the PapyGreek treebank they are the single
largest miss family (853 of its 1,454 numeral tokens). `--numerals` (API:
`Morpheus(numerals=True)`) gives unanalyzed tokens a synthetic analysis from two
sources: the bundled table `data/papyrus_numerals.json` (50 forms; built from the
PapyGreek Treebanks' numeral gold, CC BY-SA — rebuild with
`scripts/build_papyrus_numerals.py`), and a compositional rule for runs of
numeral letters with **no vowel** (χμγ = 643, ψπ = 780, ρξβ = 162) — real Greek
words always contain a vowel, so vowel-less runs are numerals, abbreviations, or
truncations, all of which get the table's surface-lemma convention, with the
letter sum carried in the `value` feature. The table stays the exception list
(case fallback for single letters in both directions, decimal-annotated gold
lemmas like Ατ = 1300).

The flag fires **only on tokens Morpheus cannot analyze** and never overrides an
existing analysis: short betas like `ke`/`ka` also match real words under
accent-insensitive matching (and are real particles elsewhere), so overriding would
corrupt them. Synthetic analyses carry POS N and `proposed=True`. On PapyGreek
(recovery on) the flag lifts coverage 97.4% → **99.4%** and ranked top-1 lemma
87.2/88.6% → **89.4/90.8%** (exact/accent-insensitive); a
handful of single-letter abbreviations (τ for ἀντί) get labeled as numerals — filter
on `proposed` if that matters. Off by default; with it off behavior is unchanged.

`--numerals-auto` (API: `Morpheus(numerals="auto")`) is the register-aware form:
it applies the same proposals only when adaptive table selection picked the
**papyri** table for the input (so numeral-shaped misses in other registers stay
misses). It runs after table selection — numeral proposals never skew the
selection — and needs selection to run, so caller-supplied `frequencies` or
`adaptive_tables=False` leave it inert. On PapyGreek it is identical to
`--numerals`; on SBLGNT/AF/AGLDT/PROIEL it is identical to the default.

## Known limitations

- **POS granularity.** Morpheus tags nouns, adjectives, pronouns, articles and
  prepositions all as `N`; the stem type recovers most of them, but noun vs
  adjective remains ambiguous. POS agreement is therefore lower than lemma
  agreement.
- **Contextual ranking is experimental.** The hand-written context rules in
  `ranking.py` *hurt* accuracy and the POS-bigram Viterbi tagger in `tagger.py`
  merely matches frequency ranking; both are off by default. The exception is the
  homograph-context re-ranker (`--homographs`, see Ranking), which measured a small
  positive gain on every corpus tested — opt-in, Greek only. The learned
  re-ranker (see Ranking) is on by default for Greek (together with adaptive tables)
  and cannot separate feature-level readings inside one lemma.
- **Papyrus letter-numerals are misses** (β = 2, κθ = 90 …): the stemlib has no
  entries for bare-letter numerals. Enable `--numerals` to give unanalyzed ones a
  synthetic analysis from the bundled PapyGreek-derived table plus the vowel-less
  numeral-letter rule (see Papyrus numerals).
- **Coverage.** A small fraction of NT tokens gets no analysis, historically dominated
  by **biblical proper names** (Δαυίδ, Φαρές, Ἀμιναδάβ, …) absent from `stemlib`;
  coverage improved slightly after the LXX additions (`nom.lxx`) since many biblical
  names are shared. The recovery pre-pass (on by default; see Recovery pre-pass)
  resolves some of the remaining misses to stemlib-analyzed variants and
  rule-generated name nominatives. Enable
  `unknown_as_proper=True` (CLI: `--unknown-as-proper`) to give unanalyzed tokens a
  synthetic proper-noun analysis (lemma = surface, POS `N`/`NP`, flagged
  `proposed=True`). This brings the analysis rate to **100%** on both the SBLGNT and
  the Apostolic Fathers. ~6% of tokens are analyzed but with a different lemma than
  the gold corpus.

## Tests

```bash
cd python && ../.venv/bin/pytest -q
```

### Export a Friberg-compatible morphology layer from MorphGNT

From the repository root, run the standalone Python converter with the MorphGNT
directory and a new output directory. The default is the revised traditional
profile. Use `--profile innovating` for the revised morphological voice profile.

```sh
python3 scripts/convert_morphgnt.py ../bibloi/data/morphgnt tmp/friberg-traditional
python3 scripts/convert_morphgnt.py ../bibloi/data/morphgnt tmp/friberg-innovating --profile innovating
```

The converter uses the seven source columns and explicit Greek grammar rules.
`annotations.jsonl` has one row per source token, with a stable verse ordinal,
the source columns and original line, inferred features, rule IDs, and review
flags. A `base_tag` is the candidate simple tag. A `contextual_tag`, when present,
represents a construction such as a headless article, periphrasis, or a
form with a separate function. Both can carry review flags.
`needs-tag-review.jsonl` lists source tokens with neither candidate.
`coverage.json` reports the two kinds of candidates, the leading lemmas in
the remaining queue, and the assigned and unassigned counts for each major
contextual feature. Review flag totals can overlap.

Passage analysis follows uninterrupted constructions across verse and
chapter references within each book. Specific comma-delimited constructions
admit links across the boundary. The pass proposes adjective roles, article
scope, prepositional case, relative links, conjunction relations, and
participle controllers. The article rules include numbered subjects with a
shared overt head. The participle rules cover selected perception and
oblique-object constructions, overt-subject genitive absolutes, and
coordination with an established controller. Each contextual link identifies
its supporting tokens in `context`. Rule counts appear under `contextual_candidates`
and link distances under `cross_verse_candidates` and
`long_range_candidates_within_verse`.

Conjunction candidates use explicit Greek evidence such as paired constituents,
selected clauses, temporal framing, or a bounded inference from an earlier
assertion. Unresolved connectors can still carry `discourse_cue` or
`discourse_scope` evidence. The conjunction totals appear under
`contextual_coverage.conjunctive_type`.

The passage pass uses surrounding Greek within a book for καί, δέ, ὅτι,
ἀλλά, οὖν, ὡς, and γάρ.
It follows explicitly linked comparisons, speech turns, citations, and
temporal frames through editorial punctuation. For a narrative resumption,
it can use a repeated predicate pair, an earlier named topic, or a place
name and its region elsewhere in the same book. Each candidate records
the Greek token IDs that establish the relation.
To include editorial paragraph boundaries, pass the directory of official
SBLGNT per-book text XML. Paragraph starts are aligned by complete verse
word sequence. The output records paragraph crossings in the conjunction
evidence and summarizes them in `cross_paragraph_candidates`.

For the remaining ἀλλά, οὖν, ὡς, and γάρ tokens, a follow-up pass uses
explicit Greek witnesses within the same book. It checks aligned contrasts,
resumed actions and speech turns, overt comparisons and dependent clauses,
and grounds for a preceding assertion. It assigns `CH`, `CC`, or `CS` as
appropriate and preserves earlier candidates. Paragraph XML adds boundary
metadata to these candidates. The Greek evidence and candidate tags are
also available in a run from MorphGNT alone.

```sh
python3 scripts/convert_morphgnt.py ../bibloi/data/morphgnt tmp/friberg-passage \
  --paragraph-xml /path/to/SBLGNT/data/sblgnt/xml
```

Traditional nonactive voice uses positive evidence from selected reference
paradigms or a same-series active witness in MorphGNT, with sense and voice
review flags where appropriate. The innovating profile uses the source
middle/passive morphology and may propose a citation form when MorphGNT
attests a unique present infinitive. The annotation outputs are candidates
for review. Use the source columns when examining alternate forms or analyses.

The independent audits run separately from the converter. The form audit
uses the installed Python toolkit and a built Morpheus `bin/cruncher` with
`stemlib`. Its default scope is finite verbs. The additional scopes are
`--scope nonfinite` and `--scope nominal`.

```sh
python3 scripts/audit_morphgnt_forms.py ../bibloi/data/morphgnt --review-tsv tmp/finite-review.tsv
python3 scripts/audit_morphgnt_structure.py tmp/friberg-traditional/annotations.jsonl /path/to/macula-lowfat --hints-jsonl tmp/structure-hints.jsonl --disagreements-jsonl tmp/structure-review.jsonl
```

The structure audit accepts the separately supplied MACULA Greek SBLGNT
Lowfat syntax, requires an exact normalized Greek token match for each
verse, and reports structural checks and optional review evidence. The
converter requires only MorphGNT.

The citation audit uses the stem dictionary and `bin/gener`, then checks
proposals with `bin/cruncher`. Its output lists unique and competing
infinitives for review. The apparatus audit uses the separate official
SBLGNT Greek text and apparatus XML to identify editorial spelling and
word-division alternatives.

```sh
python3 scripts/audit_morphgnt_citations.py tmp/friberg-innovating/annotations.jsonl tmp/citation-review.jsonl
python3 scripts/audit_morphgnt_apparatus.py tmp/friberg-traditional/annotations.jsonl /path/to/SBLGNT tmp/editorial-review.jsonl
```

See [additional-analysis.md](../additional-analysis.md) for the grammar
rules, coverage, and remaining review decisions.
