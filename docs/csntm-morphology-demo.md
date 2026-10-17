# Morphological analysis for CSNTM's transcription → searchable-text pipeline

*A one-page proposal for the Center for the Study of New Testament Manuscripts.
Prepared 2026-10-15; numbers refreshed 2026-10-16; claims corrected the same day
after re-measuring bare uncial input; page alignment added 2026-10-17 (synthetic
pages, measured). Demo below uses public-domain Greek only; no CSNTM data is
used or included.*

## What it is
**Morpheus** is an Ancient Greek morphological analyzer from the Perseus/Perseids
lineage, with a Python toolkit (`morpheus-toolkit`, MIT-licensed). It takes UTF-8 Greek
and returns, for every token, its **lemma**, fine-grained **POS**, **full morphological
parse** (person/number/tense/mood/voice/case/gender/degree), **Strong's number**, and a
**calibrated confidence**, as structured **JSON/JSONL**. It runs fully offline.

Three different tasks, not one number:

- **Accented critical text** (SBLGNT, the published gate): **94.6% exact / 94.7%
  accent-insensitive top-1 lemma**, 78.1% coarse POS. This is not manuscript
  performance.
- **Fully bare text** (accents and breathings removed — the uncial condition),
  John 1–3, n=1,913, toolkit API with `--ignore-accents`: **74.0%**
  accent-insensitive top-1, against 93.2% on the same accented tokens under the
  same flag. That 93.2% is a chapter sample, not the gate.
- **Documentary papyri** (PapyGreek): 97.4% coverage, 89.4/90.8% top-1 with the
  numeral pass. A different register. Not NT papyri, and not a CSNTM number.

## Why it fits a transcription pipeline
After handwritten-text recognition produces raw Greek, morphology is the layer that turns
it into *searchable, comparable* text:

- **Lemma/parse search** across all transcriptions — "show every form of λόγος", or
  "every 3rd-plural aorist imperative".
- **Page alignment (shipped):** `morpheus-toolkit align` locates a transcription
  in a base edition and classes every difference — equal, orthographic
  (abbreviation, elision, crasis), partial, substantive, lacuna, extra — then
  analyses the restored forms. Lemma+parse comparison is thus separated from
  orthographic noise, and a substantive variant is reported, never silently
  replaced.
- **Conventions that match NT scholarship**: MorphGNT-style codes and **Strong's numbers**
  (SBLGNT lemma mapping) for cross-referencing apparatus and lexica.
- **Practical scale**: Unicode in / JSONL out, parallel jobs, per-reading **confidence**
  so downstream tools can weigh ambiguous forms.

## Worked example (public-domain John 1:1–2)
Input (accented critical-text Greek):

```bash
$ morpheus-toolkit analyze sample.txt --json sample.jsonl
24 tokens, 24 analyzed (100.0% coverage — not lemma accuracy), 0 misses
  Ἐν     P ἐν     []                              (0.99)
  ἀρχῇ  N ἀρχή   [case=dat number=sg gender=fem]  (1.00)
  ἦν     V εἰμί   [tense=imperf mood=ind …]        (0.88)
```

JSONL (one record per token), excerpt:

```json
{"token": "θεόν", "beta": "qeo/n", "analyses": [
  {"lemma": "θεός", "pos": "N", "features": {"gender": ["masc"], "case": ["acc"], "number": ["sg"]},
   "stemtype": "os_ou", "confidence": 1.0, "pos_confidence": 0.75, "strongs": 2316,
   "proposed": false, "recovered_from": null}]}
```

Lemma search over the JSONL — "give me every token whose reading is λόγος":

```python
rows = [json.loads(l) for l in open("sample.jsonl")]
[r["token"] for r in rows if any(a["lemma"] == "λόγος" for a in r["analyses"])]
# -> ['λόγος', 'λόγος', 'λόγος']
```

## The manuscript condition, measured
Uncial text is unaccented **and unbreathed**. `--ignore-accents` (`cruncher -n`)
ignores accents in matching and does **not** ignore breathings. The breathing
retry (smooth, then rough) runs only when the accented match misses entirely.

Bare `εν` is such a miss. With the flag it locks onto **epic ἔν**, the imperfect
3pl of εἰμί (`e/n`), and because that is the only candidate the API reports
**confidence 1.0** — not ἐν. `ἐν` (`e)n`) is ἐν at 0.99. So confidence does not
catch this, and the flag is not a fix for uncial function words. Without the
flag the form is a miss; recovery then proposes εἰ (0.49), which is also wrong,
but at least not a lone 1.0.

Restoring the edition's diacritics where the letters agree closes that gap (the
John 1–3 pair above: 74.0% → 93.2%). The shipped aligner (`morpheus-toolkit
align`) does this: it locates the page in a base text (MorphGNT or any plain
UTF-8 edition), restores each token's attested reading from the edition, and
*reports* every letter disagreement as a classed variant rather than silently
correcting it. Measured on synthetic pages only so far — not yet on a real
transcription, and still not a claim that the toolkit is a drop-in for HTR
output.

## Page-level alignment, measured (synthetic)
42 synthetic uncial pages cut from MorphGNT (170 tokens each; letters only, no
accents or breathings), damaged in three controlled conditions — **light** and
**heavy** (truncated forms, itacisms, movable nu, nomina sacra, substantive
swaps, omissions, dittography) and **scriptio continua** (no word division;
boundaries come from the edition). The edition is the aligner's base text only;
nothing MorphGNT-derived is committed. Harness: `scripts/passage_eval.py`.

- **Identification:** 41/42 pages anchored inside their source passage (light
  10/14 within ±40 letters, the rest deeper inside the page where the vote peak
  is strongest); scrambled letter streams refused 8/8; Mark pages forced against
  their synoptic parallels: 15/15 correct book, 0 confusion.
- **Classes vs injected truth:** light and heavy: every equal, orthographic and
  substantive token classified exactly right (light 1,841 / 103 / 19 of 19;
  heavy 1,484 / 213 / 42 of 44 — two flagged as extra); lacunae 41/41 (light)
  and 91/99 (heavy: 8 omissions at the page edge fall below the reporting
  threshold by construction); dittography 22/22 and 38/45.
- **Scriptio continua:** 1,842/1,854 untouched words stay equal; of the 417
  injected variants 76% keep the exact class and **100% are flagged by some
  record — none silent** (116 forms have a piece boundary one letter off, which
  moves the label to a neighbour).
- **Safety:** no substantive variant was ever reported as equal/orthographic/
  partial (0 hidden); untouched words flagged as substantive/extra: 0 in text
  modes, 11/1,854 in continua.
- **Morphological payoff** (`--ignore-accents`, adaptive tables off): as-is
  78.5% → restored 92.1% top-1 accent-insensitive lemma on light pages
  (n=2,159); 70.7% → 92.5% on heavy (n=2,076); 90.4% on continua (n=2,267).
  Substantive variants are analysed as the manuscript wrote them (17/19, 37/42,
  21/38 top-1 — a merged piece can only be as good as its boundaries).

## Try it
```bash
scripts/build.sh                                   # build the analyzer -> bin/cruncher
python3 -m venv .venv && .venv/bin/pip install -e python/ pytest
.venv/bin/morpheus-toolkit analyze transcript.txt --json out.jsonl
# locate a page in a base edition, restore readings, list the variants:
.venv/bin/morpheus-toolkit align transcript.txt --base-text morphgnt/ \
    --json page.jsonl --variants variants.tsv
# for a scriptio continua page, word boundaries come from the base:
.venv/bin/morpheus-toolkit align transcript.txt --base-text morphgnt/ --continua
# --ignore-accents is not a fix for bare uncial text; see above (εν → εἰμί at 1.0)
.venv/bin/morpheus-toolkit analyze transcript.txt --ignore-accents --jobs 4
```

## License
`morpheus-toolkit` is MIT; the analyzer is the Perseus Morpheus codebase (see the
repository). Nothing here requires CSNTM to license or share its data — the toolkit runs
locally on whatever text you supply.

## References (CSNTM)
- **AI for Manuscript Transcription** — <https://www.csntm.org/ai-for-manuscript-transcription/>
  ("CSNTM proposes to train an AI model to read the text of ancient Greek manuscripts and
  put that text into digital, searchable form.")
- CSNTM projects index (carries the Dan Wallace photo) — <https://www.csntm.org/projects/>
- CSNTM "Who We Are" (Wallace founded CSNTM, 2002) — <https://www.csntm.org/who-we-are/>
- Daniel B. Wallace — <https://danielbwallace.com/>

(Note: the AI project page is CSNTM's; the "Wallace" naming appears on the projects index
and the Who-We-Are page rather than in the AI page body.)

**Question:** is lemmatization / morphological tagging on CSNTM's transcription roadmap?
If so, this is a local morphology layer we can wire to your HTR output (JSONL) and
extend for uncial text together — including the bare-form failure above, which we
would not paper over.
