"""Passage-constrained analysis for NT manuscripts (Round 20, the CSNTM layer).

NT manuscripts are versions of a *known text*: a transcription — even
unaccented, damaged, scriptio continua — can be aligned to a base text
(SBLGNT/MorphGNT or any caller-supplied plain text). The alignment then

* restores the diacritics the manuscript never had,
* completes partial words and fills lacunae,
* and *classifies* every difference rather than silently correcting it, so a
  real variant is reported as a candidate, never overwritten by the edition.

Alignment classes (one per manuscript token, plus base-side ``lacuna`` rows):

  ``equal``         same letters as the base (diacritics restored)
  ``orthographic``  itacism / elision / movable nu / gemination / scriptio
                    continua mergers / nomina sacra (``subclass`` names the
                    specific case: ``abbreviation``, ``elision``, ``crasis``,
                    ``run-together``)
  ``partial``       a prefix of the base word (damage or line break)
  ``substantive``   anything else: a genuine divergence candidate
  ``lacuna``        base word absent from the transcription (damage, or an
                    omission to review)
  ``extra``         transcription word not in the base (dittography, heading,
                    or an addition to review)

The analyser runs on the restored form for equal/orthographic/partial/lacuna
tokens, and on the manuscript reading itself for substantive/extra ones.

Spaced transcriptions align token-by-token. Scriptio continua has no tokens to
compare, so the letter streams are aligned and the word boundaries are derived
from the base; both paths are measured by the Round 20 evaluation
(``scripts/passage_eval.py``).

Nothing here embeds a corpus: the base text is supplied by the caller.
"""
from __future__ import annotations

import bisect
import difflib
import glob
import itertools
import math
import os
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .tokenize import normalize_editorial, tokenize

K_DEFAULT = 8
MIN_CONFIDENCE_DEFAULT = 0.6

EQUAL = "equal"
ORTHOGRAPHIC = "orthographic"
PARTIAL = "partial"
SUBSTANTIVE = "substantive"
LACUNA = "lacuna"
EXTRA = "extra"

CLASSES = (EQUAL, ORTHOGRAPHIC, PARTIAL, SUBSTANTIVE, LACUNA, EXTRA)

# Apostrophes that mark elision/crasis (same set the tokenizer keeps attached).
_APOSTROPHES = "'ʼ’\u1fbd"


# ---------------------------------------------------------------------------
# Normalization


def _letter_char(ch: str) -> str:
    """The uncial letter for one character, or ``""`` (marks/punctuation)."""
    for part in unicodedata.normalize("NFD", ch):
        if 0x0300 <= ord(part) <= 0x036F:
            continue
        part = part.lower()
        if part in ("ς", "ϲ"):  # final sigma, lunate sigma
            part = "σ"
        if "\u03b1" <= part <= "\u03c9":
            return part
    return ""


def letters(text: str) -> str:
    """Uncial normalization: NFD, drop marks, lower-case, ς→σ, letters only."""
    return "".join(_letter_char(ch) for ch in text or "")


# Vowel classes for orthographic equivalence (itacism). All front vowels
# merged: on an unaccented manuscript ε/αι/ει/ι/η/οι/υ are one sound, and
# editions distinguish readings the letters cannot.
_VOWEL_DIGRAPHS = (("αι", "E"), ("ει", "E"), ("οι", "E"), ("υι", "E"))
_VOWEL_FOLD = {"ε": "E", "η": "E", "ι": "E", "υ": "E", "ο": "O", "ω": "O"}
_GEMINATES = ("σσ", "λλ", "μμ", "νν", "ρρ", "ττ", "κκ", "ππ", "ββ", "φφ", "χχ", "θθ")


def fold(text: str) -> str:
    """Fold orthographic spelling variation (itacism, gemination, ττ/σσ)."""
    text = text.replace("ττ", "σσ").replace("γγ", "γκ")
    for digraph, folded in _VOWEL_DIGRAPHS:
        text = text.replace(digraph, folded)
    text = "".join(_VOWEL_FOLD.get(ch, ch) for ch in text)
    for geminate in _GEMINATES:
        text = text.replace(geminate, geminate[0])
    return text


def orth_equal(a: str, b: str) -> bool:
    """True if two uncial strings are the same word up to spelling variation."""
    fa, fb = fold(a), fold(b)
    if fa == fb:
        return True
    # Movable nu: ἐστιν/ἐστι, εἶπεν/εἶπε, πᾶσιν/πᾶσι.
    if fa.endswith("ν") and fa[:-1] == fb:
        return True
    return fb.endswith("ν") and fb[:-1] == fa


# Nomina sacra (Traube-style abbreviations; θς = θεός, κς = κύριος, …).
# Keys are uncial-normalized abbreviations, values the dictionary lemma they
# stand for. Detection therefore needs the base lemma (MorphGNT supplies one)
# or, for plain-text bases, a prefix match of the expansion.
NOMINA_SACRA: Dict[str, str] = {
    letters(key): value
    for key, value in {
        "θς": "θεός", "θυ": "θεός", "θω": "θεός", "θν": "θεός",
        "κς": "κύριος", "κυ": "κύριος", "κω": "κύριος", "κν": "κύριος",
        "ις": "Ἰησοῦς", "ιυ": "Ἰησοῦς", "ιω": "Ἰησοῦς", "ιν": "Ἰησοῦς",
        "χς": "Χριστός", "χυ": "Χριστός", "χω": "Χριστός", "χν": "Χριστός",
        "πνα": "πνεῦμα", "πνς": "πνεῦμα", "πνι": "πνεῦμα",
        "υς": "υἱός", "υυ": "υἱός", "υω": "υἱός", "υν": "υἱός",
        "ανς": "ἄνθρωπος", "ανου": "ἄνθρωπος", "ανω": "ἄνθρωπος", "ανον": "ἄνθρωπος",
        "μρ": "μήτηρ", "μρς": "μήτηρ", "μρι": "μήτηρ",
        "πρ": "πατήρ", "πρς": "πατήρ", "πρι": "πατήρ",
        "σρ": "σωτήρ", "σρς": "σωτήρ",
        "δαδ": "Δαυίδ",
        "ιηλ": "Ἰσραήλ", "ισλ": "Ἰσραήλ",
        "ιλημ": "Ἰερουσαλήμ",
    }.items()
}


# ---------------------------------------------------------------------------
# Base text


@dataclass
class BaseToken:
    ref: str
    text: str
    lemma: Optional[str] = None
    letters: str = ""


@dataclass
class BaseText:
    """A known text plus its letter stream (and a lazy k-gram index)."""

    tokens: List[BaseToken]
    stream: str = ""
    _index: Optional[Dict[str, List[int]]] = None
    _k: int = 0
    _starts: Optional[List[int]] = None

    @classmethod
    def build(cls, rows: Iterable[Tuple[str, str, Optional[str]]]) -> "BaseText":
        tokens = []
        for ref, text, lemma in rows:
            normalized = letters(text)
            if normalized:
                tokens.append(BaseToken(ref=ref, text=text, lemma=lemma, letters=normalized))
        if not tokens:
            raise ValueError("base text has no Greek tokens")
        return cls(tokens=tokens, stream="".join(token.letters for token in tokens))

    @classmethod
    def from_text(cls, text: str) -> "BaseText":
        """A plain UTF-8 base text; refs are word ordinals (``w1``, ``w2``, …)."""
        return cls.build(
            (f"w{index + 1}", token, None) for index, token in enumerate(tokenize(text))
        )

    @classmethod
    def from_morphgnt(cls, path: str) -> "BaseText":
        """A MorphGNT-style columnar file or directory of them.

        Column 1 is the reference, column 4 the accented text, column 7 the
        lemma (e.g. ``040501 N- -----NSN- θεὸς θεὸς θεος θεός``).
        """
        paths = sorted(glob.glob(os.path.join(path, "*.txt"))) if os.path.isdir(path) else [path]
        rows: List[Tuple[str, str, Optional[str]]] = []
        for filepath in paths:
            with open(filepath, encoding="utf-8") as handle:
                for line in handle:
                    fields = line.split()
                    if len(fields) > 6:
                        rows.append((fields[0], fields[3], fields[6]))
        if not rows:
            raise ValueError(f"no MorphGNT rows found in {path}")
        return cls.build(rows)

    def letter_starts(self) -> List[int]:
        """Global letter offset of each token's first letter."""
        if self._starts is None:
            starts = []
            position = 0
            for token in self.tokens:
                starts.append(position)
                position += len(token.letters)
            self._starts = starts
        return self._starts

    def gram_index(self, k: int) -> Dict[str, List[int]]:
        if self._index is None or self._k != k:
            index: Dict[str, List[int]] = defaultdict(list)
            for position in range(len(self.stream) - k + 1):
                index[self.stream[position:position + k]].append(position)
            self._index = dict(index)
            self._k = k
        return self._index


def _looks_columnar(path: str) -> bool:
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            fields = line.split()
            if fields:
                return len(fields) >= 7 and fields[0][:2].isdigit()
    return False


def load_base_text(path: str, fmt: str = "auto") -> BaseText:
    """Load a base text: a MorphGNT file/dir or a plain UTF-8 text file."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"base text not found: {path}")
    if fmt == "auto":
        fmt = "morphgnt" if os.path.isdir(path) or _looks_columnar(path) else "text"
    if fmt == "morphgnt":
        return BaseText.from_morphgnt(path)
    if fmt == "text":
        with open(path, encoding="utf-8") as handle:
            return BaseText.from_text(handle.read())
    raise ValueError(f"unknown base-text format: {fmt!r}")


# ---------------------------------------------------------------------------
# Alignment


class RefusedAlignment(Exception):
    """Raised when the transcription cannot be aligned confidently."""

    def __init__(self, confidence: float, message: Optional[str] = None):
        self.confidence = confidence
        super().__init__(
            message or f"alignment confidence {confidence:.3f} is below the threshold"
        )


@dataclass
class PassageCandidate:
    position: int  # letter offset into the base stream
    ratio: float
    votes: int


@dataclass
class AlignedToken:
    token: Optional[str]  # manuscript reading (None for a lacuna)
    base_ref: Optional[str]
    base_text: Optional[str]  # base reading; space-joined for merged groups
    cls: str
    subclass: Optional[str] = None
    restored: str = ""


@dataclass
class Alignment:
    confidence: float
    votes: int
    start_ref: Optional[str]
    end_ref: Optional[str]
    tokens: List[AlignedToken]

    def counts(self) -> Dict[str, int]:
        return dict(Counter(token.cls for token in self.tokens))

    def differences(self) -> List[AlignedToken]:
        return [token for token in self.tokens if token.cls != EQUAL]


def _window_ratio(base_stream: str, stream: str, position: int, margin: int = 30) -> float:
    """Fraction of the transcript's letters that match the base at ``position``.

    The base window is padded by ``margin`` letters on both sides so a slight
    position error does not tank the score; the raw difflib ratio is then
    converted back to matched-letters-over-transcript-letters.
    """
    lo = max(0, position - margin)
    hi = min(len(base_stream), position + len(stream) + margin)
    if hi <= lo:
        return 0.0
    window = base_stream[lo:hi]
    raw = difflib.SequenceMatcher(None, stream, window, autojunk=False).ratio()
    matched = raw * (len(stream) + len(window)) / 2
    return min(1.0, matched / max(1, len(stream)))


def identify(
    base: BaseText,
    stream: str,
    k: int = K_DEFAULT,
    candidates: int = 8,
) -> PassageCandidate:
    """Locate ``stream`` in the base by k-gram votes + a ratio check."""
    if len(stream) < k:
        raise RefusedAlignment(0.0, f"transcript is shorter than {k} letters")
    index = base.gram_index(k)
    votes: Counter = Counter()
    for i in range(len(stream) - k + 1):
        for position in index.get(stream[i:i + k], ()):
            votes[position - i] += 1
    if not votes:
        raise RefusedAlignment(0.0, "no k-gram of the transcript occurs in the base")
    peaks = [position for position, _ in votes.most_common(400)]
    clusters: List[List[int]] = []
    for position in peaks:
        for cluster in clusters:
            if abs(position - cluster[0]) <= 60:
                cluster.append(position)
                break
        else:
            clusters.append([position])
    scored: List[PassageCandidate] = []
    for cluster in clusters[:candidates]:
        # The vote peak is the robust anchor: circa a thousand k-grams vote,
        # while difflib's greedy ratio is not a maximum matching and can dip a
        # few percent at the true position, letting a shifted one win. Take
        # the peak (leftmost on ties), then score it for the confidence.
        best_position = max(cluster, key=lambda position: (votes[position], -position))
        best_ratio = _window_ratio(base.stream, stream, best_position)
        scored.append(PassageCandidate(best_position, best_ratio, votes[best_position]))
    scored.sort(key=lambda c: (-c.ratio, -c.votes, c.position))
    # Ratio differences below this band are noise: difflib's greedy matching is
    # not a maximum matching, so a rival offset can edge out the true one by a
    # fraction of a percent. Inside the band the vote count is the sturdier
    # signal — it sums circa a thousand k-gram votes — with the leftmost
    # position as the final tie-break.
    best_ratio = scored[0].ratio
    contenders = [c for c in scored if c.ratio >= best_ratio - 0.02]
    return max(contenders, key=lambda c: (c.votes, -c.position))


def _trim_options(form: str) -> List[str]:
    """The forms a word can be crasis-trimmed to (drop 1–2 vowel letters)."""
    vowels = frozenset("αεηιουω")
    options = {form}
    for size in (1, 2):
        if len(form) > size:
            if all(ch in vowels for ch in form[:size]):
                options.add(form[size:])
            if all(ch in vowels for ch in form[-size:]):
                options.add(form[:-size])
    return sorted(options)


def _crasis_match(tr_letters: str, group_letters: Sequence[str]) -> bool:
    target = fold(tr_letters)
    choices = [[fold(option) for option in _trim_options(form)] for form in group_letters]
    return any("".join(combo) == target for combo in itertools.product(*choices))


def _classify(
    group_letters: Sequence[str],
    group_lemmas: Sequence[Optional[str]],
    tr_text: str,
    tr_letters: str,
) -> Tuple[str, Optional[str]]:
    """Classify one aligned group (one base token, or merged base tokens)."""
    base = "".join(group_letters)
    if tr_letters == base:
        return EQUAL, None
    if tr_text and tr_text[-1] in _APOSTROPHES and base.startswith(tr_letters):
        return ORTHOGRAPHIC, "elision"
    if len(group_letters) >= 2:
        if fold(base) == fold(tr_letters):
            return ORTHOGRAPHIC, "run-together"
        if _crasis_match(tr_letters, group_letters):
            return ORTHOGRAPHIC, "crasis"
    if orth_equal(base, tr_letters):
        return ORTHOGRAPHIC, None
    expansion = NOMINA_SACRA.get(tr_letters)
    if expansion is not None:
        expansion_letters = letters(expansion)
        known_lemma = any(
            lemma and letters(lemma) == expansion_letters for lemma in group_lemmas
        )
        unknown_base = all(lemma is None for lemma in group_lemmas)
        prefix_ok = (
            base.startswith(expansion_letters[:2])
            if len(expansion_letters) >= 2
            else base.startswith(expansion_letters)
        )
        if known_lemma or (unknown_base and prefix_ok):
            return ORTHOGRAPHIC, "abbreviation"
    if tr_letters and base.startswith(tr_letters):
        return PARTIAL, None
    return SUBSTANTIVE, None


def _restored_text(
    cls: str, subclass: Optional[str], text: str, group: Sequence[BaseToken]
) -> str:
    if cls in (EQUAL, ORTHOGRAPHIC, PARTIAL) and subclass != "crasis":
        return "".join(token.text for token in group)
    # A substantive divergence, an extra, or a crasis is analysed as the
    # manuscript itself wrote it — never as the edition reading.
    return text


def _lacuna(token: BaseToken) -> AlignedToken:
    return AlignedToken(
        token=None,
        base_ref=token.ref,
        base_text=token.text,
        cls=LACUNA,
        restored=token.text,
    )


def _similarity(
    base_letters: str,
    base_lemma: Optional[str],
    tr_text: str,
    tr_letters: str,
) -> float:
    """Substitution score for one base token vs one transcription token."""
    if base_letters == tr_letters:
        return 3.0
    if orth_equal(base_letters, tr_letters):
        return 2.0
    if tr_text and tr_text[-1] in _APOSTROPHES and base_letters.startswith(tr_letters):
        return 2.0  # elision
    expansion = NOMINA_SACRA.get(tr_letters)
    if expansion is not None:
        expansion_letters = letters(expansion)
        known_lemma = bool(base_lemma) and letters(base_lemma) == expansion_letters
        prefix_ok = base_letters.startswith(
            expansion_letters[:2] if len(expansion_letters) >= 2 else expansion_letters
        )
        if known_lemma or (base_lemma is None and prefix_ok):
            return 2.0  # nomen sacrum
    shorter, longer = sorted((base_letters, tr_letters), key=len)
    if len(shorter) >= 2 and longer.startswith(shorter):
        return 1.0  # partial (prefix completion)
    if (
        base_letters
        and tr_letters
        and base_letters[0] == tr_letters[0]
        and len(shorter) >= 3
        and len(shorter) * 2 >= len(longer)
    ):
        return 0.0  # same onset, similar mass
    return -2.0


def _align_tokens(
    window: List[BaseToken], tr_tokens: List[str]
) -> Tuple[List[AlignedToken], Optional[str], Optional[str]]:
    """Token-level global alignment for a spaced transcription.

    Needleman–Wunsch with affine gaps (Gotoh) and a morphological similarity
    score. Affine gaps make one contiguous alignment beat two gap runs, which
    breaks the plateau when a repeated word (δέ, καί) could match at several
    base positions; the plain gap model left long spurious lacuna runs behind
    trailing function words.
    """
    tr_letters = [letters(token) for token in tr_tokens]
    n, m = len(window), len(tr_tokens)
    gap_open, gap_extend = -1.5, -0.5
    negative = float("-inf")
    match = [[negative] * (m + 1) for _ in range(n + 1)]
    base_gap = [[negative] * (m + 1) for _ in range(n + 1)]
    tr_gap = [[negative] * (m + 1) for _ in range(n + 1)]
    similarity = [[0.0] * (m + 1) for _ in range(n + 1)]
    match[0][0] = 0.0
    for i in range(1, n + 1):
        base_gap[i][0] = gap_open + (i - 1) * gap_extend
    for j in range(1, m + 1):
        tr_gap[0][j] = gap_open + (j - 1) * gap_extend
    for i in range(1, n + 1):
        base_token = window[i - 1]
        for j in range(1, m + 1):
            value = _similarity(
                base_token.letters, base_token.lemma, tr_tokens[j - 1], tr_letters[j - 1]
            )
            similarity[i][j] = value
            match[i][j] = max(match[i - 1][j - 1], base_gap[i - 1][j - 1], tr_gap[i - 1][j - 1]) + value
            base_gap[i][j] = max(
                match[i - 1][j] + gap_open,
                tr_gap[i - 1][j] + gap_open,
                base_gap[i - 1][j] + gap_extend,
            )
            tr_gap[i][j] = max(
                match[i][j - 1] + gap_open,
                base_gap[i][j - 1] + gap_open,
                tr_gap[i][j - 1] + gap_extend,
            )
    items: List[Tuple[str, Optional[int], Optional[int]]] = []
    i, j = n, m
    best = max(match[n][m], base_gap[n][m], tr_gap[n][m])
    # On exact ties prefer ending with a gap: when the page's last word
    # diverges from the edition, pairing it with some far-away context token
    # scores the same as gapping it there, and the gap keeps the last pair
    # (and with it the reported span) at the end of the real text rather than
    # at the end of the window's margin.
    state = (
        "base_gap" if best == base_gap[n][m] else "tr_gap" if best == tr_gap[n][m] else "match"
    )
    while i > 0 or j > 0:
        if state == "match":
            items.append(("pair", i - 1, j - 1))
            value = max(match[i - 1][j - 1], base_gap[i - 1][j - 1], tr_gap[i - 1][j - 1])
            state = (
                "match" if value == match[i - 1][j - 1]
                else "base_gap" if value == base_gap[i - 1][j - 1]
                else "tr_gap"
            )
            i -= 1
            j -= 1
        elif state == "base_gap":
            items.append(("lacuna", i - 1, None))
            state = (
                "match" if base_gap[i][j] == match[i - 1][j] + gap_open
                else "tr_gap" if base_gap[i][j] == tr_gap[i - 1][j] + gap_open
                else "base_gap"
            )
            i -= 1
        else:
            items.append(("extra", None, j - 1))
            state = (
                "match" if tr_gap[i][j] == match[i][j - 1] + gap_open
                else "base_gap" if tr_gap[i][j] == base_gap[i][j - 1] + gap_open
                else "tr_gap"
            )
            j -= 1
    items.reverse()
    # A page can end just before a substantive variant: then the final word has
    # no counterpart in reach, and the DP may anchor it on a chance same-onset
    # token deep in the edition's following context, reporting everything in
    # between as omissions of the page. When the last transcript token is
    # anchored past a long break and consumes the last token, re-anchor it on
    # the first base token after the break — unless the far token is a
    # genuinely better match (an orthographic or prefix-equivalent reading).
    if items:
        tail = len(items) - 1
        while tail >= 0 and items[tail][0] == "lacuna":
            tail -= 1
        if tail >= 0 and items[tail][0] == "pair" and items[tail][2] == m - 1:
            run_start = tail - 1
            while run_start >= 0 and items[run_start][0] == "lacuna":
                run_start -= 1
            if tail - 1 - run_start >= 4:
                near = items[run_start + 1][1]
                far = items[tail][1]
                near_score = similarity[near + 1][m]
                far_score = similarity[far + 1][m]
                if near_score >= far_score - 2.0:
                    items[run_start + 1] = ("pair", near, m - 1)
                    del items[tail]
    pair_positions = [local for kind, local, _ in items if kind == "pair"]
    if not pair_positions:
        return [], None, None
    first, last = min(pair_positions), max(pair_positions)
    matches: List[AlignedToken] = []
    for kind, local, index in items:
        if kind == "pair":
            base_token = window[local]
            text = tr_tokens[index]
            cls, subclass = _classify(
                [base_token.letters], [base_token.lemma], text, tr_letters[index]
            )
            matches.append(
                AlignedToken(
                    token=text,
                    base_ref=base_token.ref,
                    base_text=base_token.text,
                    cls=cls,
                    subclass=subclass,
                    restored=_restored_text(cls, subclass, text, [base_token]),
                )
            )
        elif kind == "lacuna":
            # Deletions outside the matched span are window margins, not
            # omissions of this passage.
            if first < local < last:
                matches.append(_lacuna(window[local]))
        else:
            text = tr_tokens[index]
            matches.append(
                AlignedToken(token=text, base_ref=None, base_text=None, cls=EXTRA, restored=text)
            )
    return matches, window[first].ref, window[last].ref


def _owners(win_stream: str, win_starts: Sequence[int], tr_stream: str) -> List[int]:
    """Map every transcript letter to its window base token (-1 = not in base).

    ``equal`` and ``replace`` blocks pair base and transcript letters (replace
    leftovers continue the last paired token); ``insert`` letters are not in
    the base and stay unowned, which is what makes whole inserted words come
    out as ``extra``.
    """
    owner = [-1] * len(tr_stream)
    if not win_stream or not tr_stream:
        return owner

    def token_of(position: int) -> int:
        position = min(max(position, 0), len(win_stream) - 1)
        return bisect.bisect_right(win_starts, position) - 1

    matcher = difflib.SequenceMatcher(None, win_stream, tr_stream, autojunk=False)
    for opcode, i1, i2, j1, j2 in matcher.get_opcodes():
        if opcode == "equal":
            for offset in range(i2 - i1):
                owner[j1 + offset] = token_of(i1 + offset)
        elif opcode == "replace":
            paired = min(i2 - i1, j2 - j1)
            for offset in range(paired):
                owner[j1 + offset] = token_of(i1 + offset)
            for offset in range(paired, j2 - j1):
                owner[j1 + offset] = token_of(i2 - 1)
        # insert: unowned (extra); delete: no transcript letters (lacuna).
    return owner


def _piece_quality(base: BaseToken, text: str, tr_letters: str) -> float:
    """How well one transcript piece matches one base token (repair objective)."""
    if not tr_letters:
        return -0.5  # the base token ended up with no letters: lacuna
    if tr_letters == base.letters:
        return 2.0
    if orth_equal(base.letters, tr_letters):
        return 2.0
    if text and text[-1] in _APOSTROPHES and base.letters.startswith(tr_letters):
        return 2.0  # elision
    expansion = NOMINA_SACRA.get(tr_letters)
    if expansion is not None:
        expansion_letters = letters(expansion)
        known_lemma = bool(base.lemma) and letters(base.lemma) == expansion_letters
        prefix_ok = base.letters.startswith(
            expansion_letters[:2] if len(expansion_letters) >= 2 else expansion_letters
        )
        if known_lemma or (base.lemma is None and prefix_ok):
            return 2.0  # nomen sacrum
    if base.letters.startswith(tr_letters):
        return 1.0  # prefix (partial)
    return 0.0


def _repair_owners(
    owner: List[int], tr_origin: str, tr_stream: str, window: List[BaseToken]
) -> None:
    """Nudge one or two letters across a boundary when the base words prefer it.

    Greedy LCS matching can attach a boundary letter to the wrong word — for
    example ἐστι + ὀ λόγος matched as ἐστ + ιολογος, turning a movable nu into
    a spurious substantive. If moving the letter makes both (or either) word a
    better match for its base token, move it; iterate a few times.
    """
    for _ in range(3):
        runs: List[List[int]] = []
        start = 0
        for index in range(1, len(owner) + 1):
            if index == len(owner) or owner[index] != owner[start]:
                runs.append([start, index, owner[start]])
                start = index
        by_token: Dict[int, List[int]] = defaultdict(list)
        for run_index, run in enumerate(runs):
            if run[2] >= 0:
                by_token[run[2]].append(run_index)
        changed = False
        for run_index in range(len(runs) - 1):
            left, right = runs[run_index], runs[run_index + 1]
            token_a, token_b = left[2], right[2]
            # Only single-run tokens: a boundary letter is then unambiguous.
            if token_a < 0 or token_b < 0 or token_a == token_b:
                continue
            if len(by_token[token_a]) != 1 or len(by_token[token_b]) != 1:
                continue
            base_a, base_b = window[token_a], window[token_b]
            letters_a = tr_stream[left[0]:left[1]]
            letters_b = tr_stream[right[0]:right[1]]
            text_a = tr_origin[left[0]:left[1]]
            text_b = tr_origin[right[0]:right[1]]
            best = _piece_quality(base_a, text_a, letters_a) + _piece_quality(base_b, text_b, letters_b)
            change: Optional[Tuple[int, int, int]] = None
            for size in (1, 2):  # right letters joining the left piece
                if size > len(letters_b):
                    break
                score = _piece_quality(base_a, text_a + text_b[:size], letters_a + letters_b[:size])
                score += _piece_quality(base_b, text_b[size:], letters_b[size:])
                if score > best:
                    best = score
                    change = (right[0], right[0] + size, token_a)
            for size in (1, 2):  # left letters joining the right piece
                if size > len(letters_a):
                    break
                score = _piece_quality(base_a, text_a[:-size], letters_a[:-size])
                score += _piece_quality(base_b, text_a[-size:] + text_b, letters_a[-size:] + letters_b)
                if score > best:
                    best = score
                    change = (right[0] - size, right[0], token_b)
            if change is not None:
                for index in range(change[0], change[1]):
                    owner[index] = change[2]
                changed = True
                break
        if not changed:
            return


def _align_continua(
    window: List[BaseToken], tr_origin: str, tr_stream: str, owner: List[int]
) -> Tuple[List[AlignedToken], Optional[str], Optional[str]]:
    """Letter-level alignment for scriptio continua; boundaries from the base."""
    pieces: List[Tuple[str, Tuple[int, int]]] = []
    start = 0
    for index in range(1, len(owner) + 1):
        if index == len(owner) or owner[index] != owner[start]:
            pieces.append((tr_origin[start:index], (start, index)))
            start = index

    claimed: Dict[int, int] = {}
    group_starts: Dict[int, int] = {}
    matches: List[AlignedToken] = []
    for text, (js, je) in pieces:
        counts = Counter(mapped for mapped in owner[js:je] if mapped >= 0)
        kept: List[int] = []
        if counts:
            span_len = je - js
            threshold = max(1, math.ceil(span_len * 0.34))
            kept = [local for local, count in counts.items() if count >= threshold]
            if not kept:
                top = counts.most_common(1)[0]
                if top[1] >= 2 and top[1] * 2 >= span_len:
                    kept = [top[0]]
        if kept:
            lo_local, hi_local = min(kept), max(kept)
            group = [local for local in range(lo_local, hi_local + 1) if local not in claimed]
        else:
            group = []
        if not group:
            matches.append(
                AlignedToken(token=text, base_ref=None, base_text=None, cls=EXTRA, restored=text)
            )
            continue
        for local in group:
            claimed[local] = len(matches)
        group_starts[len(matches)] = group[0]
        group_tokens = [window[local] for local in group]
        cls, subclass = _classify(
            [token.letters for token in group_tokens],
            [token.lemma for token in group_tokens],
            text,
            tr_stream[js:je],
        )
        matches.append(
            AlignedToken(
                token=text,
                base_ref=group_tokens[0].ref,
                base_text=" ".join(token.text for token in group_tokens),
                cls=cls,
                subclass=subclass,
                restored=_restored_text(cls, subclass, text, group_tokens),
            )
        )

    if not claimed:
        return matches, None, None
    first_claimed, last_claimed = min(claimed), max(claimed)
    pending = [
        local for local in range(first_claimed, last_claimed + 1) if local not in claimed
    ]
    if pending:
        ordered: List[AlignedToken] = []
        pending_index = 0
        for index, match in enumerate(matches):
            anchor = group_starts.get(index)
            while (
                pending_index < len(pending)
                and anchor is not None
                and pending[pending_index] < anchor
            ):
                ordered.append(_lacuna(window[pending[pending_index]]))
                pending_index += 1
            ordered.append(match)
        while pending_index < len(pending):
            ordered.append(_lacuna(window[pending[pending_index]]))
            pending_index += 1
        matches = ordered
    return matches, window[first_claimed].ref, window[last_claimed].ref


def align(
    base: BaseText,
    transcript: str,
    mode: str = "text",
    k: int = K_DEFAULT,
    min_confidence: float = MIN_CONFIDENCE_DEFAULT,
    candidates: int = 8,
) -> Alignment:
    """Align ``transcript`` to ``base`` and classify every difference.

    ``mode`` is ``"text"`` (space-separated transcription; the tokenizer's
    editorial marks are honored) or ``"continua"`` (scriptio continua; word
    boundaries are derived from the base text). Raises
    :class:`RefusedAlignment` below ``min_confidence``.
    """
    if mode not in ("text", "continua"):
        raise ValueError(f"unknown mode: {mode!r}")

    tr_tokens: Optional[List[str]] = None
    tr_origin = ""
    if mode == "text":
        tr_tokens = [token for token in tokenize(transcript) if letters(token)]
        tr_stream = "".join(letters(token) for token in tr_tokens)
    else:
        normalized = normalize_editorial(transcript)
        tr_origin = "".join(ch for ch in normalized if _letter_char(ch))
        tr_stream = "".join(letters(ch) for ch in tr_origin)

    if len(tr_stream) < k:
        raise RefusedAlignment(0.0, f"transcript is shorter than {k} letters")
    candidate = identify(base, tr_stream, k=k, candidates=candidates)
    confidence = candidate.ratio
    if confidence < min_confidence:
        raise RefusedAlignment(confidence)

    starts = base.letter_starts()
    lo = max(0, candidate.position - 150)
    hi = min(len(base.stream), candidate.position + len(tr_stream) + 200)
    first = max(0, bisect.bisect_right(starts, lo) - 1)
    last = bisect.bisect_right(starts, max(hi - 1, lo))
    last = min(len(starts), max(last, first + 1))
    window = base.tokens[first:last]
    if not window:
        raise RefusedAlignment(confidence, "empty base window")
    win_offset = starts[first]
    win_stream = "".join(token.letters for token in window)
    win_starts = [starts[first + index] - win_offset for index in range(len(window))]

    if mode == "text":
        assert tr_tokens is not None
        tokens, start_ref, end_ref = _align_tokens(window, tr_tokens)
    else:
        owner = _owners(win_stream, win_starts, tr_stream)
        _repair_owners(owner, tr_origin, tr_stream, window)
        tokens, start_ref, end_ref = _align_continua(window, tr_origin, tr_stream, owner)

    return Alignment(
        confidence=confidence,
        votes=candidate.votes,
        start_ref=start_ref,
        end_ref=end_ref,
        tokens=tokens,
    )
