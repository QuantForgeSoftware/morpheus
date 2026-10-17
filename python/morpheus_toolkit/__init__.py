"""
morpheus-toolkit — a Unicode/JSON layer around the Morpheus Ancient Greek
morphological analyzer.

Morpheus itself speaks beta code and prints Perseus-format analyses. This package
adds what is needed to apply it to arbitrary Greek texts:

  * Unicode <-> beta-code conversion (via `beta-code`);
  * a runner for `bin/cruncher` that returns structured analyses;
  * fine-grained part-of-speech recovery from Morpheus's coarse tags;
  * frequency- and context-aware ranking of the candidate analyses;
  * a tokenizer for raw Greek text and JSON/CLI output.
"""

from .analysis import Analysis, parse_perseus_analyses
from .api import Morpheus, TokenResult
from .beta import from_beta, to_beta
from .learned import LearnedRanker, load_default_model
from .morphgnt import parsing_code, pos_code
from .passage import Alignment, BaseText, align, load_base_text
from .ranking import Ranker
from .runner import MorpheusRunner
from .strongs import strongs_for
from .tagger import PosTagger
from .tokenize import tokenize

__all__ = [
    "Alignment",
    "Analysis",
    "BaseText",
    "LearnedRanker",
    "Morpheus",
    "MorpheusRunner",
    "PosTagger",
    "Ranker",
    "TokenResult",
    "align",
    "from_beta",
    "load_base_text",
    "load_default_model",
    "parse_perseus_analyses",
    "parsing_code",
    "pos_code",
    "strongs_for",
    "to_beta",
    "tokenize",
]
