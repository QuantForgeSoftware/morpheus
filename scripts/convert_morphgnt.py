#!/usr/bin/env python3
"""Export independently inferred Friberg-compatible morphology from MorphGNT."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
from itertools import groupby, islice
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unicodedata
import xml.etree.ElementTree as ET


PROFILES = ("traditional", "innovating")
COLUMNS = ("reference", "pos", "parsing", "text", "word", "normalized", "lemma")
POS_CODES = frozenset("N- V- A- C- D- I- P- RA RD RI RP RR X-".split())
SBL_BOOKS = (
    "Matt", "Mark", "Luke", "John", "Acts", "Rom", "1Cor", "2Cor", "Gal",
    "Eph", "Phil", "Col", "1Thess", "2Thess", "1Tim", "2Tim", "Titus", "Phlm",
    "Heb", "Jas", "1Pet", "2Pet", "1John", "2John", "3John", "Jude", "Rev",
)
ADJECTIVAL = {"A-", "RD", "RR", "RI"}
QUANTIFIERS = {"πᾶς", "ἅπας", "σύμπας", "ὅλος"}
PARTITIVE_HEADS = QUANTIFIERS | {
    "εἷς", "δύο", "πολύς", "ἕκαστος", "ἄλλος", "ἕτερος", "πρῶτος",
    "τίς", "τις", "οὐδείς", "μηδείς", "ὀλίγος",
}
ADJECTIVES_WITH_COMPLEMENTS = {"ὅμοιος", "ἴσος", "ἄξιος", "πλήρης", "ἔνοχος", "ἐναντίος", "ξένος"}
RELATIVE_OBJECT_VERBS = {"ἀγαπάω", "βλέπω", "γράφω", "ἔχω", "λαμβάνω", "ὁράω", "ποιέω", "τηρέω"}
DATIVE_RECIPIENT_VERBS = {"ἀπαγγέλλω", "ἀποκρίνομαι", "γράφω", "δίδωμι", "ἐπιτάσσω", "λαλέω", "λέγω"}
SPEECH_VERBS = {"ἀπαγγέλλω", "ἀποκρίνομαι", "γράφω", "εἶπον", "λέγω", "μαρτυρέω", "ὁμολογέω", "φημί"}
OBJECT_CONTROL_VERBS = {"ὁράω", "βλέπω", "εὑρίσκω", "θεωρέω"}
OBLIQUE_OBJECT_CONTROL = {"ἀκούω": "G", "ἐμβλέπω": "D", "πιστεύω": "D"}
PARSING = re.compile(r"[123-][PIFAXY-][AMP-][IDSONP-][NGDAV-][SP-][MFN-][CS-]")
TENSE = {"X": "R", "Y": "L"}
NEIGHBOR_TENSE = {"P": "I", "I": "P", "R": "L", "L": "R"}
# Positive principal-part evidence for the listed lexical senses.
# See additional-analysis.md §12 for the independent sources.
TRADITIONAL_PRINCIPAL_PARTS = {
    "εἰμί": {"FM": "D"},
    "δύναμαι": {"PM": "N", "IM": "N", "FM": "D", "AP": "O"},
    "ἔρχομαι": {"PM": "N", "IM": "N", "FM": "D"},
    "γίνομαι": {"PM": "N", "IM": "N", "FM": "D", "AM": "D", "AP": "O"},
    "ἀποκρίνομαι": {"PM": "N", "IM": "N", "FM": "D", "FP": "O", "AM": "D", "AP": "O"},
    "πορεύομαι": {"PM": "N", "IM": "N", "FM": "D", "AP": "O", "RM": "N"},
    "προσεύχομαι": {"PM": "N", "IM": "N", "FM": "D", "AM": "D"},
    "βούλομαι": {"PM": "N", "IM": "N", "FM": "D", "AP": "O", "RM": "N"},
    "δέχομαι": {"PM": "N", "IM": "N", "FM": "D", "AM": "D", "RM": "N"},
    "κάθημαι": {"PM": "N", "IM": "N", "FM": "D"},
    "ὁράω": {"FM": "D"},
    "λαμβάνω": {"FM": "D"},
    "γινώσκω": {"FM": "D"},
    "πίπτω": {"FM": "D"},
    "ἀποθνῄσκω": {"FM": "D"},
    "χαρίζομαι": {"FP": "P"},
    "ἐργάζομαι": {"PM": "N", "IM": "N", "FM": "D", "AM": "D"},
    "καυχάομαι": {"PM": "N", "IM": "N", "FM": "D", "AM": "D", "RM": "N"},
    "ἐμβριμάομαι": {"PM": "N", "IM": "N", "AM": "D", "AP": "O"},
    "μεταμέλομαι": {"PM": "N", "IM": "N", "FP": "O", "AP": "O"},
}
for _movement_lemma in ("εἰσέρχομαι", "ἐξέρχομαι", "ἀπέρχομαι", "προσέρχομαι",
                        "διέρχομαι", "παρέρχομαι", "ἐπέρχομαι", "συνέρχομαι"):
    TRADITIONAL_PRINCIPAL_PARTS[_movement_lemma] = TRADITIONAL_PRINCIPAL_PARTS["ἔρχομαι"]
# Entries explicitly marked deponent by Abbott-Smith for the listed lexeme.
# Mixed entries and passive-shaped forms need their own sense-level evidence.
ABBOTT_SMITH_MIDDLE_DEPONENTS = {
    "ἀσπάζομαι", "ἀρνέομαι", "ἡγέομαι", "ἐγκρατεύομαι",
    "διαλογίζομαι", "διαμαρτύρομαι", "διαλέγομαι", "δέομαι", "ἀπαρνέομαι",
    "ἀπεκδέχομαι", "καταράομαι", "διϊσχυρίζομαι", "ἐκδιηγέομαι",
    "ἐμπορεύομαι", "διενθυμέομαι", "ἐμμαίνομαι", "πτύρομαι",
    "καταγωνίζομαι", "ἀνταγωνίζομαι", "ὠρύομαι", "ἐπαγωνίζομαι",
    "δωρέομαι", "ἐνωτίζομαι", "πολιτεύομαι", "σεληνιάζομαι",
    "στρατεύομαι", "ψεύδομαι",
}
# Single-case entries, conditioned on the source marking a prepositional use.
# Smyth, Greek Grammar §1636: https://grammars.alpheios.net/smyth/xhtml/body.1_div1.4_div2.19.html
GOVERNMENT = {
    "εἰς": "A", "ἀντί": "G", "ἀπό": "G", "ἐκ": "G", "ἐξ": "G",
    "πρό": "G", "ἐν": "D", "σύν": "D",
}
VARIABLE_GOVERNMENT = {
    "διά": "AG", "ἐπί": "ADG", "κατά": "AG", "μετά": "AG",
    "παρά": "ADG", "περί": "AG", "πρός": "ADG", "ὑπέρ": "AG", "ὑπό": "AG",
}
# Conventional adverbial phrases can contain a case-marked adjective with no overt noun.
PREPOSITIONAL_IDIOMS = {
    "διά": {"μέσος": "AG", "σπόριμος": "G", "βραχύς": "G"},
    "ἐπί": {"γυμνός": "G", "ἱκανός": "A", "ἔσχατος": "G"},
    "κατά": {"ἴδιος": "A", "μόνος": "A", "μέσος": "A", "ἑκούσιος": "A"},
    "μετά": {"μικρός": "A", "βραχύς": "A", "πολύς": "A"},
}
# Person-denoting adjectives with a clearly attested bare nominal construction.
PERSON_COMPLEMENTS = {
    "ἐπί": {"ἄπιστος", "ἄρρωστος", "δίκαιος", "νεκρός"},
    "κατά": {"ἰουδαῖος", "ἐκλεκτός", "πρεσβύτερος"},
    "μετά": {"ἄνομος", "ἄπιστος", "ἰουδαῖος", "πρεσβύτερος"},
    "παρά": {"ἰουδαῖος"},
    "ὑπέρ": {"ἄδικος", "ἅγιος", "ἀσεβής", "δίκαιος"},
    "ὑπό": {"ἰουδαῖος"},
}
OTHER_GOVERNMENT = {
    "ἀνά": "A", "ἄνευ": "G", "ἕως": "G", "ἄχρι": "G", "ἄχρι(ς)": "G",
    "μέχρι": "G", "μέχρι(ς)": "G", "χωρίς": "G", "ἐνώπιον": "G",
    "ἔμπροσθεν": "G", "ὀπίσω": "G", "ἔξω": "G", "ἐπάνω": "G",
    "ἕνεκα": "G", "ἕνεκεν": "G", "πέραν": "G", "ἐγγύς": "G",
    "ὑποκάτω": "G", "χάριν": "G", "κατέναντι": "G", "μεταξύ": "G",
    "ἀπέναντι": "G", "ἐναντίον": "G", "ἐκτός": "G",
    "ἔσω": "G", "ἔξωθεν": "G", "ἔντος": "G", "ὄπισθεν": "G", "ἔναντι": "G",
    "ὑπεράνω": "G", "ὑπερέκεινα": "G", "κατενώπιον": "G", "παρεκτός": "G",
    "ἄτερ": "G", "ἄχρις": "G", "εἵνεκεν": "G", "ἅμα": "D",
    "ἐντός": "G", "ἐπέκεινα": "G", "πλήν": "G", "πλησίον": "G",
    "ἀντιπέρα": "G", "ἄντικρυς": "G", "ὀψέ": "G", "κύκλῳ": "G", "κυκλόθεν": "G",
}
PRONOUNS = {
    "ἐγώ": ("1", True), "ἡμεῖς": ("1", True),
    "σύ": ("2", True), "ὑμεῖς": ("2", True),
    "ἐμαυτοῦ": ("1", False), "σεαυτοῦ": ("2", False),
}
ADVERBS = {
    "νῦν": "AB", "πάλιν": "AB", "ἐκεῖ": "AB", "ἔτι": "AB",
    "σήμερον": "AB", "πῶς": "ABT", "ποῦ": "ABT", "πόθεν": "ABT",
    "πότε": "ABT", "ποτέ": "ABI", "πού": "ABI", "πώποτε": "ABI",
    "μᾶλλον": "ABM", "μάλιστα": "ABS",
}
ADVERBS.update(dict.fromkeys(
    "οὕτω(ς) οὕτω οὕτως τότε ὧδε ἤδη οὐκέτι ἔξω πάντοτε ἄρτι καλῶς "
    "εὐθέως ὁμοίως ἐκεῖθεν οὔπω μηκέτι νυνί πολλάκις ἀληθῶς παραχρῆμα "
    "ταχέως εὐθύς ἔσω ἔμπροσθεν ὀπίσω ἄνω κάτω ἐγγύς μακράν ἅμα".split(), "AB"
))
ADVERBS.update(dict.fromkeys(
    "καί ὡσαύτως ἐπαύριον κακῶς πλησίον οὐδέποτε ἔπειτα εἶτα αὔριον μακρόθεν "
    "ἅπαξ ἄνωθεν λίαν ἔσωθεν πρωΐ τρίς περισσοτέρως σφόδρα ὡσεί ἔξωθεν "
    "ὁμοθυμαδόν πέραν ὄντως ἐντεῦθεν δωρεάν πάντως ἐνθάδε πάλαι πανταχοῦ "
    "ἑβραϊστί ἀεί ἐξαυτῆς δίς μόλις εἰκῇ ἀξίως ἀκριβῶς ὄπισθεν εὖ "
    "κύκλῳ ἐξαίφνης καθεξῆς ἑξῆς δικαίως ἐφάπαξ ταχύ λάθρᾳ τάχα "
    "φυσικῶς ἀφόβως".split(), "AB"
))
ADVERBS.update({"πώς": "ABI", "ἱνατί": "ABT"})
ADVERBS.update(dict.fromkeys(("ὅπου", "ὅθεν", "οὗ", "ὅτε", "καθό"), "ABR"))
# These questions apply at the indicated scope even when a base tag is available.
# They are review candidates, not claims that the feature is present.
REVIEW = {
    "N-": ("nominal_class_case_and_foreign_use",),
    "RA": ("article_scope_and_function", "direct_address"),
    "V-": ("verbal_disambiguation_and_construction_links",),
    "A-": ("adjective_role",),
    "RP": ("pronoun_or_adjective_function",),
    "RD": ("adjective_role",),
    "RI": ("adjective_role",),
    "RR": ("adjective_role", "relative_antecedent_and_attraction"),
    "P-": ("prepositional_attachment",),
    "C-": ("clause_relation_and_discourse_prominence",),
    "D-": ("adverb_or_particle_function",),
    "X-": ("particle_function_and_foreign_use",),
    "I-": ("interjection_and_foreign_use",),
}
KNOWN_CRASIS = {
    "κἀγώ": ("καί", "ἐγώ"), "κἀμοί": ("καί", "ἐμοί"), "κἀμέ": ("καί", "ἐμέ"),
    "κἀκεῖ": ("καί", "ἐκεῖ"), "κἀκεῖθεν": ("καί", "ἐκεῖθεν"), "κἄν": ("καί", "ἐάν"),
    "τοὔνομα": ("τό", "ὄνομα"), "τοὐναντίον": ("τό", "ἐναντίον"),
}
SEMITIC_QUOTATIONS = {
    ("ταλιθα", "κουμ"): "Aramaic",
    ("εφφαθα",): "Aramaic",
    ("ηλι", "ηλι", "λεμα", "σαβαχθανι"): "Hebrew and Aramaic",
    ("ελωι", "ελωι", "λεμα", "σαβαχθανι"): "Aramaic",
    ("μαρανα", "θα"): "Aramaic",
}
SEMITIC_FORMULAS = {
    "αββα": ("Aramaic", "address_formula"),
    "αμην": ("Hebrew", "liturgical_word"),
    "ωσαννα": ("Hebrew", "liturgical_word"),
    "αλληλουια": ("Hebrew", "liturgical_word"),
    "ραββι": ("Semitic", "borrowed_title"),
    "ραββουνι": ("Semitic", "borrowed_title"),
}
NEGATION = {"οὐ", "οὔ", "μή", "οὐχί", "μήτι"}
CARDINALS = frozenset(
    "εἷς δύο τρεῖς τέσσαρες πέντε ἕξ ἑπτά ὀκτώ ἐννέα δέκα ἕνδεκα δώδεκα "
    "εἴκοσι(ν) τριάκοντα τεσσεράκοντα πεντήκοντα ἑξήκοντα ἑβδομήκοντα "
    "ὀγδοήκοντα ἐνενήκοντα ἑκατόν διακόσιοι τριακόσιοι τετρακόσιοι πεντακόσιοι "
    "ἑξακόσιοι ἑπτακόσιοι ὀκτακόσιοι ἐνακόσιοι χίλιοι δισχίλιοι τρισχίλιοι "
    "τετρακισχίλιοι πεντακισχίλιοι ἑπτακισχίλιοι".split()
)
ORDINAL_SEQUENCE = (
    "πρῶτος δεύτερος τρίτος τέταρτος πέμπτος ἕκτος ἕβδομος ὄγδοος ἔνατος δέκατος "
    "ἑνδέκατος δωδέκατος τεσσαρεσκαιδέκατος πεντεκαιδέκατος".split()
)
ORDINALS = frozenset(ORDINAL_SEQUENCE)
CITATION_REVIEW = "target_lemma_and_lexeme_identity"
APPARATUS_MARKS = str.maketrans("", "", "⸀⸁⸂⸃⸄⸅")
POSTPOSITIVES = {"δέ", "μέν", "γάρ", "οὖν", "τε", "γε"}
SUBORDINATE_MARKERS = {
    "ἵνα", "ὅτι", "ὅπου", "ὅθεν", "ἐάν", "ὅταν", "ὅτε", "ὅπως", "ὥσπερ", "μήποτε", "μήπως",
}


def greek_key(value: str) -> str:
    """Compare accent-sensitive lemmas, allowing grave in place of acute."""
    return unicodedata.normalize(
        "NFC", unicodedata.normalize("NFD", value.lower()).replace("\u0300", "\u0301")
    )


def consecutive(left: dict, right: dict) -> bool:
    """Treat editorial apparatus marks as transparent for adjacency."""
    return (left["text"].translate(APPARATUS_MARKS).endswith(left["word"])
            and right["text"].translate(APPARATUS_MARKS).startswith(right["word"]))


def comma_boundary(left: dict, right: dict) -> bool:
    return (left["text"].translate(APPARATUS_MARKS).endswith(left["word"] + ",")
            and right["text"].translate(APPARATUS_MARKS).startswith(right["word"]))


def governed_cases(lemma):
    return GOVERNMENT.get(lemma) or OTHER_GOVERNMENT.get(lemma) or VARIABLE_GOVERNMENT.get(lemma, "")


def crasis_analysis(lemma, word, case, number):
    """Keep independently recoverable components and their partial analyses."""
    components = KNOWN_CRASIS.get(word)
    if lemma == "κἀκεῖνος" and word.startswith(("κἀκεί", "κἀκεῖ")):
        components = ("καί", "ἐ" + word[2:])
    if not components:
        return None, None
    tag = None
    if word in {"κἀγώ", "κἀμοί", "κἀμέ"} and case in "NDA" and number == "S":
        tag = f"NP{case}-1S"
    elif word in {"κἀκεῖ", "κἀκεῖθεν"}:
        tag = "AB"
    return components, tag


def convert(source: dict[str, str], profile: str, previous=None, active_forms=None) -> dict:
    pos = source["pos"]
    lemma = greek_key(source["lemma"])
    word = greek_key(source["word"])
    person, tense, voice, mood, case, number, gender, degree = source["parsing"]
    features = {}
    evidence = {}
    pending = set(REVIEW[pos])
    base_tag = None

    def infer(rule, **values):
        features.update(values)
        evidence.update(dict.fromkeys(values, rule))

    # Case/gender/number are source readings even when the target POS is unresolved.
    for key, value in (("case", case), ("gender", gender), ("number", number)):
        if value != "-":
            infer("R02", **{key: value})

    components, tag = crasis_analysis(lemma, word, case, number)
    if components:
        infer("R17", crasis_components=components)
        if tag:
            infer("R17", crasis_partial_component_tags=[None, tag])
        if word == "τοὔνομα" and pos == "N-" and gender == "N" and number == "S" and case in "NA":
            infer("R17", crasis_component_tags=[f"D{case}NS", f"N-{case}N-S"])
            pending.add("verify_crasis_scope")
        elif word == "τοὐναντίον":
            pending.add("verify_lexicalized_adverb_vs_crasis")
        else:
            pending.add("crasis_component_functions")
        # A one-component tag would misrepresent this token.
    elif pos == "N-":
        infer("R02", family="N-")
        if case != "-" and gender != "-" and number != "-":
            base_tag = f"N-{case}{gender}-{number}"
        else:
            pending.add("nominal_inflection")
    elif pos == "RA":
        infer("R02", family="D")
        if case != "-" and gender != "-" and number != "-":
            base_tag = f"D{case}{gender}{number}"
        else:
            pending.add("article_inflection")
    elif pos == "V-":
        tense = TENSE.get(tense, tense)
        mood = "M" if mood == "D" else mood
        infer("R02", family="V", tense=tense, mood=mood)
        if mood == "P":
            pending.update(("participle_controller", "direct_address"))
        elif mood == "N":
            # Only the uninterrupted, adjacent agreeing-article construction
            # is handled here. In particular, do not jump across punctuation.
            if (previous and previous["pos"] == "RA"
                    and consecutive(previous, source)
                    and previous["parsing"][4:7] in {"NSN", "ASN", "GSN", "DSN"}):
                case = previous["parsing"][4]
                infer("R11", case=case)
                pending.add("verify_adjacent_article_scope")
            else:
                pending.add("articular_infinitive_case")
        elif person != "-":
            infer("R02", person=person)
        if mood in ("I", "S"):
            pending.add("exceptional_verbal_function")
        target_voice = None
        if voice == "A":
            infer("R02", voice="A")
            target_voice = "A"
        elif voice in ("M", "P") and profile == "innovating":
            if tense in "PIRL" or tense in "FA":
                target_voice = "M" if tense in "PIRL" else voice
                infer("R14", voice=target_voice)
                if tense in "FA":
                    pending.add("verify_nonsyncretic_voice")
        elif voice in ("M", "P"):
            paradigm_voice = TRADITIONAL_PRINCIPAL_PARTS.get(lemma, {}).get(tense + voice)
            witness_tense = tense
            if (lemma, tense) not in (active_forms or {}):
                witness_tense = NEIGHBOR_TENSE.get(tense)
            witness = (active_forms or {}).get((lemma, witness_tense))
            if paradigm_voice or (lemma in ABBOTT_SMITH_MIDDLE_DEPONENTS and voice == "M" and not witness):
                target_voice = paradigm_voice or ("D" if tense in "AF" else "N")
                evidence_kind = "independent_principal_parts" if paradigm_voice else "abbott_smith_explicit_deponent"
                infer("R13", voice=target_voice, voice_evidence=evidence_kind)
                pending.add("verify_traditional_principal_part")
            elif witness and lemma != "δέω":
                # This is positive evidence that the same lemma and tense
                # have active forms. Sense and syncretism still need review.
                infer("R13", voice=voice, voice_evidence="morphgnt_active_witness", voice_witness=witness)
                target_voice = voice
                pending.add("verify_voice_sense_and_active_counterpart")
            else:
                pending.add("traditional_voice_and_deponency")
        if target_voice and mood != "-" and tense != "-":
            base_tag = f"V{mood}{tense}{target_voice}{case}{gender}{person}{number}".rstrip("-")
    elif pos == "RP" and lemma in PRONOUNS:
        pronoun_person, genderless = PRONOUNS[lemma]
        infer("R05", family="NP", person=pronoun_person)
        if genderless:
            gender = "-"
            infer("R05", gender=None)
        pending.discard("pronoun_or_adjective_function")
        if case != "-" and number != "-" and (genderless or gender != "-"):
            base_tag = f"NP{case}{gender}{pronoun_person}{number}"
        else:
            pending.add("pronoun_inflection")
    elif pos == "RP":
        pending.add("pronoun_controller_and_person")
    elif pos in ADJECTIVAL:
        subtype = {"RD": "D", "RR": "R"}.get(pos)
        if pos == "RI" and lemma in {"τίς", "ποῖος", "πόσος", "ποταπός", "πηλίκος"}:
            subtype = "T"
        elif pos == "RI" and lemma == "τις":
            subtype = "I"
        if degree != "-":
            infer("R06", degree={"C": "M", "S": "S"}[degree])
        if pos == "A-":
            if lemma in CARDINALS:
                subtype = "C"
            elif lemma in ORDINALS:
                subtype = "O"
            elif degree != "-":
                subtype = features["degree"]
        if subtype:
            infer("R06", adjective_type=subtype)
        else:
            pending.add("adjective_subtype")
    elif pos == "P-":
        infer("R08", family="P")
        governed_case = GOVERNMENT.get(lemma) or OTHER_GOVERNMENT.get(lemma)
        if governed_case:
            infer("R08", governed_case=governed_case)
            base_tag = f"P{governed_case}"
        else:
            pending.add("governed_case")
    elif pos == "C-":
        infer("R09", family="C")
    elif pos == "D-" and lemma in ADVERBS:
        base_tag = ADVERBS[lemma]
        infer("R07", family="AB", adverb_type=base_tag[2:] or None)
    elif pos == "X-" and lemma in ADVERBS and ADVERBS[lemma] in {"ABI", "ABT"}:
        base_tag = ADVERBS[lemma]
        infer("R07", family="AB", adverb_type=base_tag[2:])
    elif pos == "X-" and lemma == "ἄν":
        infer("R07", family="Q", particle_type="V")
        base_tag = "QV"
        pending.discard("particle_function_and_foreign_use")
    elif pos in {"I-", "X-"} and lemma in {"οὐαί", "ἰδού", "ἴδε", "ὦ", "ναί", "γέ", "δή", "ἔα", "εὖγε"}:
        infer("R07", family="Q", particle_type="S")
        base_tag = "QS"
    elif pos in ("D-", "X-") and lemma in NEGATION:
        infer("R07", family="Q")
        pending.add("negation_question_or_response")

    return {
        "source": source,
        "base_tag": base_tag,
        "features": features,
        "feature_rules": evidence,
        "review": sorted(pending),
        "lemma_nfc": unicodedata.normalize("NFC", source["lemma"]),
    }


def is_finite(parse: str) -> bool:
    return parse[3] in "IDSO" and parse[0] != "-"


def record_context(rows, i, feature, value, rule, pattern, anchors, review, *, extended):
    row = rows[i]
    reference = row["source"]["reference"]
    crosses = any(rows[j]["source"]["reference"] != reference for j in anchors)
    row["features"][feature] = value
    row["feature_rules"][feature] = rule
    row.setdefault("context", {})[feature] = {
        "pattern": pattern, "tokens": [rows[j]["id"] for j in anchors]
    }
    row["review"] = [flag for flag in row["review"] if flag != review]
    if extended:
        scope = "cross_verse" if crosses else "long_range"
        row["review"].append(f"verify_{scope}_{feature}")


def contextual_function_words(rows, sentence_end):
    """Use bounded Greek complements and clause cues for function words."""
    sources = [row["source"] for row in rows]
    pos = [source["pos"] for source in sources]
    parses = [source["parsing"] for source in sources]
    lemmas = [greek_key(source["lemma"]) for source in sources]
    finite = {i for i, parse in enumerate(parses) if is_finite(parse)}
    nominal = {"N-", "RA", "RP", "RD", "RR", "RI", "A-"}

    def propose(i, feature, value, rule, pattern, anchors, review, tag, family, verify):
        record_context(rows, i, feature, value, rule, pattern, anchors, review, extended=True)
        rows[i]["base_tag"] = tag
        rows[i]["features"]["family"] = family
        rows[i]["feature_rules"]["family"] = rule
        rows[i]["review"].append(verify)

    for i, category in enumerate(pos):
        lemma = lemmas[i]
        neighbor = i + 1
        following = next((j for j in range(neighbor, min(i + 9, len(rows))) if j in finite), None)
        if (category in {"P-", "D-"} and lemma == "ὡς" and neighbor < len(rows)
                and lemmas[neighbor] in CARDINALS | ORDINALS and pos[neighbor] == "A-"):
            propose(i, "adverb_type", "approximation", "R07", "numeral_approximator",
                    [neighbor], "adverb_or_particle_function", "AB", "AB",
                    "verify_numeral_approximation")
            if category == "P-":
                rows[i]["review"] = [f for f in rows[i]["review"] if f not in {"governed_case", "prepositional_attachment"}]
        elif category == "D-" and lemma == "ἵνα" and following is not None:
            if parses[following][3] == "S" and not any(pos[j] in {"C-", "RR"} for j in range(i + 1, following)):
                propose(i, "conjunctive_type", "S", "R09", "hina_with_subjunctive",
                        [following], "adverb_or_particle_function", "CS", "C",
                        "verify_content_vs_purpose_clause")
        elif category == "X-" and lemma == "ἐάν" and i and pos[i - 1] == "RR" and following is not None:
            if parses[following][3] == "S" and not any(pos[j] in {"C-", "RR"} for j in range(i + 1, following)):
                propose(i, "particle_type", "V", "R07", "modal_particle_in_relative",
                        [i - 1, following], "particle_function_and_foreign_use", "QV", "Q",
                        "verify_modal_particle_scope")
        elif category == "P-" and lemma in VARIABLE_GOVERNMENT and neighbor < len(rows):
            complement = neighbor
            while (complement < min(neighbor + 2, len(rows))
                   and (lemmas[complement] in POSTPOSITIVES | {"οὐδέ", "μηδέ", "γέ"}
                        or (lemma == "μετά" and lemmas[complement] in {"καί", "οὐ"})
                        or (lemma == "ἐπί" and lemmas[complement:complement + 2] == ["οὐ", "ἔθνος"]))):
                complement += 1
            if complement >= len(rows):
                continue
            case = parses[complement][4]
            if (pos[complement] in nominal or parses[complement][3] == "P") and case in VARIABLE_GOVERNMENT[lemma]:
                following = complement + 1
                quantifier = (lemmas[complement] in QUANTIFIERS and following < len(rows)
                              and pos[following] in {"RA", "RP"} and parses[following][4:7] == parses[complement][4:7])
                paired_adjectives = (
                    following + 1 < len(rows) and lemmas[following] == "καί" and pos[following + 1] == "A-"
                    and parses[following + 1][4:7] == parses[complement][4:7]
                    and (following + 2 == len(rows) or pos[following + 2] != "N-"
                         or parses[following + 2][4:7] != parses[complement][4:7])
                )
                idiom = case in PREPOSITIONAL_IDIOMS.get(lemma, {}).get(lemmas[complement], "")
                person = lemmas[complement] in PERSON_COMPLEMENTS.get(lemma, set())
                if (pos[complement] == "A-" and rows[complement]["features"].get("adjective_role") != "substantive"
                        and not (quantifier or idiom or person or paired_adjectives)
                        and lemmas[complement] not in PARTITIVE_HEADS | CARDINALS | ORDINALS
                        and (complement + 1 >= len(rows) or pos[complement + 1] != "N-"
                             or parses[complement][4:7] != parses[complement + 1][4:7])):
                    continue
                pattern = "overt_prepositional_complement" if complement == neighbor else "preposition_with_postpositive"
                anchors = list(range(neighbor, complement + 1))
                if quantifier:
                    pattern = "preposition_with_quantified_complement"
                    anchors.append(following)
                elif pos[complement] == "A-" and lemmas[complement] in PARTITIVE_HEADS | CARDINALS | ORDINALS:
                    pattern = "preposition_with_numeral_or_quantifier"
                elif pos[complement] == "A-" and paired_adjectives:
                    pattern = "preposition_with_paired_adjectives"
                    anchors.extend([following, following + 1])
                elif pos[complement] == "A-" and idiom:
                    pattern = "preposition_with_case_marked_idiom"
                elif pos[complement] == "A-" and person:
                    pattern = "preposition_with_person_complement"
                propose(i, "governed_case", case, "R08", pattern,
                        anchors, "governed_case", "P" + case, "P",
                        "verify_prepositional_attachment")
                if pattern in {"preposition_with_person_complement", "preposition_with_paired_adjectives"}:
                    adjectives = [complement, following + 1] if paired_adjectives else [complement]
                    scope = GreekContext(rows, extended=True)
                    for adj in adjectives:
                        other_anchors = [i] + [j for j in adjectives if j != adj]
                        if not scope.nominal_competitor(adj) and scope.adjective(
                            adj, "substantive", "preposition_with_bare_person_adjective", other_anchors
                        ):
                            rows[adj]["review"].append("verify_nominal_ellipsis")
        elif category in {"D-", "X-"} and lemma in NEGATION:
            # Use the punctuation at the end of the whole comma-linked
            # span. Keep explicit questions separate from constituent
            # negation within a declared clause.
            if (neighbor < len(rows) and sentence_end["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!"))
                    and lemma != "μήτι" and pos[neighbor] == "V-"):
                propose(i, "particle_type", "N", "R07", "direct_verbal_negation",
                        [neighbor],
                        "negation_question_or_response", "QN", "Q", "verify_negation_scope")
            elif (i == 0 and neighbor in finite and len(finite) == 1
                    and sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
                propose(i, "particle_type", "T", "R07", "initial_negative_question",
                        [neighbor], "negation_question_or_response", "QT", "Q", "verify_negation_scope")
            elif (neighbor < len(rows) and lemma not in {"μήτι", "οὐχί"}
                  and sentence_end["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!"))
                  and (lemmas[neighbor] in {"μόνος", "μόνον", "πάντοτε", "πώποτε"}
                       or (pos[neighbor] == "P-" and neighbor + 1 < len(rows)
                           and parses[neighbor + 1][4] in governed_cases(lemmas[neighbor])))):
                propose(i, "particle_type", "N", "R07", "constituent_negation",
                        [neighbor], "negation_question_or_response", "QN", "Q", "verify_negation_scope")
        elif category in {"X-", "I-"} and lemma == "ἀμήν":
            closing = (i == len(rows) - 1
                       and sources[i]["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!"))
                       and (i == 0 or pos[i - 1] != "RA"))
            speaker = next((j for j in range(neighbor, min(i + 4, len(rows)))
                            if lemmas[j] == "λέγω" and parses[j][0:2] == "1P"
                            and parses[j][3] == "I"
                            and all(x == "ἀμήν" for x in lemmas[neighbor:j])), None)
            if closing or speaker is not None:
                anchors = [speaker] if speaker is not None else ([i - 1] if i else [])
                if anchors:
                    propose(i, "particle_type", "S", "R07", "affirmation_formula",
                            anchors, "particle_function_and_foreign_use", "QS", "Q",
                            "verify_foreign_expression_and_affirmation_policy")
        elif category == "C-":
            relation, anchors, pattern = None, [], None
            preceding = next((j for j in range(i - 1, max(-1, i - 5), -1) if j in finite), None)
            if lemma in {"καί", "ἤ", "οὔτε", "μήτε", "οὐδέ", "μηδέ"} and i and neighbor < len(rows):
                # Match nominal heads on both sides. For a head noun, skip
                # one agreeing article in the right conjunct.
                right = neighbor + (pos[neighbor] == "RA" and neighbor + 1 < len(rows)
                                    and pos[neighbor + 1] == "N-"
                                    and parses[neighbor][4:7] == parses[neighbor + 1][4:7])
                if (pos[i - 1] == pos[right] and pos[right] in {"N-", "RP", "A-"}
                        and parses[i - 1][4] != "-" and parses[i - 1][4] == parses[right][4]
                        and parses[i - 1][7] != "C"):
                    relation, anchors, pattern = "C", [i - 1, *range(neighbor, right + 1)], "nominal_coordination"
                if (not relation and lemma in {"καί", "ἤ"} and i >= 3 and right > neighbor
                        and pos[i - 3:i] == ["RA", "N-", "RP"]
                        and parses[i - 3][4:7] == parses[i - 2][4:7] and parses[i - 1][4] == "G"
                        and parses[i - 2][4] in "ADG" and parses[i - 2][4] == parses[right][4]):
                    relation, anchors, pattern = "C", [i - 3, i - 2, i - 1, neighbor, right], "possessive_nominal_coordination"
            if not relation and lemma in {"καί", "ἤ"} and i and neighbor < len(rows) and pos[i - 1] == pos[neighbor] == "V-":
                left_verb, right_verb = parses[i - 1], parses[neighbor]
                shared_case = (rows[neighbor].get("context", {}).get("case", {}).get("pattern")
                               == "coordinated_articular_infinitives")
                infinitives = left_verb[3] == right_verb[3] == "N" and (i == 1 or pos[i - 2] != "RA" or shared_case)
                participles = (left_verb[3] == right_verb[3] == "P"
                               and left_verb[4:7] == right_verb[4:7] and "-" not in left_verb[4:7])
                if infinitives or participles:
                    relation, anchors, pattern = "C", [i - 1, neighbor], "nonfinite_coordination"
            if not relation and lemma in {"ἐάν", "ὅταν", "ὅτε", "ἵνα", "εἰ", "ὅπως"}:
                # Skip relative/conjunction embeddings and optative surprises.
                if (following is not None and not any(pos[j] in {"C-", "RR"} for j in range(i + 1, following))
                        and (lemma == "ὅτε" or parses[following][3] == "S"
                             or (lemma == "εἰ" and i == 0 and parses[following][3] in "IO"
                                 and sources[-1]["text"].translate(APPARATUS_MARKS).endswith(",")))):
                    relation, anchors, pattern = "S", [following], "finite_subordinate_clause"
            if (not relation and lemma in {"καθώς", "ὥσπερ", "καθάπερ", "διότι"}
                    and following is not None and not any(pos[j] in {"C-", "RR"} for j in range(i + 1, following))):
                relation, anchors, pattern = "S", [following], "finite_comparative_or_causal_clause"
            if (not relation and lemma in {"ἐπεί", "ἐπειδή", "ἕως", "πρίν"}
                    and following is not None and not any(pos[j] in {"C-", "RR"} for j in range(i + 1, following))):
                relation, anchors, pattern = "S", [following], "finite_temporal_or_causal_clause"
            if (not relation and lemma == "ὡς" and following is not None
                    and not any(pos[j] == "C-" for j in range(i + 1, following))):
                comparison = next((j for j in range(max(0, i - 5), i)
                                   if lemmas[j] in {"οὕτω(ς)", "οὕτως", "οὕτω"}), None)
                if comparison is not None:
                    relation, anchors, pattern = "S", [comparison, following], "explicit_manner_correlative"
            if (not relation and lemma == "ὥστε" and neighbor < len(rows) and parses[neighbor][3] == "N"):
                relation, anchors, pattern = "S", [neighbor], "nonfinite_result_clause"
            if not relation and lemma == "καί" and preceding is not None and following is not None:
                if (following - i <= 4 and parses[preceding][0:2] == parses[following][0:2]
                        and parses[preceding][3] == parses[following][3]
                        and parses[preceding][5] == parses[following][5]
                        and not any(pos[j] in {"C-", "RR"} for j in range(preceding + 1, following) if j != i)):
                    relation, anchors, pattern = "C", [preceding, following], "parallel_finite_predicates"
            if (not relation and lemma in {"γάρ", "διό"} and following is not None and i < 3
                    and not any(pos[j] in {"C-", "RR", "RI"} for j in range(i + 1, following))
                    and not sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
                relation = "S" if lemma == "γάρ" else "H"
                anchors, pattern = [following], "explanation_or_inference"
            if (not relation and lemma == "ὅτι" and preceding is not None and following is not None
                    and lemmas[preceding] in {"οἶδα", "γινώσκω", "ἐπιγινώσκω", "πιστεύω", "νομίζω"}
                    and i - preceding <= 2
                    and not any(pos[j] in {"C-", "RR"} for j in range(i + 1, following))):
                relation, anchors, pattern = "S", [preceding, following], "overt_clausal_complement"
            if (not relation and lemma == "καί" and neighbor < len(rows) and pos[neighbor] == "P-" and i
                    and pos[i - 1] in {"N-", "RP"} and neighbor + 1 < len(rows)):
                left_preps = [j for j in range(max(0, i - 4), i - 1)
                              if pos[j] == "P-" and lemmas[j] == lemmas[neighbor]]
                right_head = neighbor + 1 + (pos[neighbor + 1] == "RA")
                if (len(left_preps) == 1 and right_head < len(rows) and pos[right_head] in {"N-", "RP"}
                        and parses[right_head][4] == parses[i - 1][4]
                        and parses[right_head][4] in governed_cases(lemmas[neighbor])):
                    relation = "C"
                    anchors, pattern = [left_preps[0], i - 1, neighbor, right_head], "parallel_prepositional_phrases"
            if relation:
                propose(i, "conjunctive_type", relation, "R09", pattern, anchors,
                        "clause_relation_and_discourse_prominence", "C" + relation, "C",
                        "verify_conjunctive_scope_and_prominence")
            elif lemma in {"καί", "δέ", "οὖν", "ἀλλά", "ὅτι", "εἰ"} and following is not None:
                if preceding is not None or lemma in {"ὅτι", "εἰ"}:
                    hint = {"καί": "additive_link", "δέ": "development_or_contrast",
                            "οὖν": "inference_or_resumption", "ἀλλά": "correction_or_contrast",
                            "ὅτι": "content_or_reason", "εἰ": "condition_or_question"}[lemma]
                    anchors = [following] if preceding is None else [preceding, following]
                    record_context(rows, i, "discourse_cue", hint, "R09", "lexical_connector_and_finite_clause",
                                   anchors, "discourse_cue", extended=True)


def contextual_voice_evidence(rows):
    """Keep explicit agent evidence separate from the source voice."""
    for i in range(len(rows) - 2):
        row = rows[i]
        source = row["source"]
        prep = rows[i + 1]["source"]
        if (source["pos"] != "V-" or source["parsing"][2] not in "MP"
                or prep["pos"] != "P-" or greek_key(prep["lemma"]) != "ὑπό"):
            continue
        n = i + 2
        if rows[n]["source"]["pos"] == "RA":
            n += 1
        if n >= len(rows):
            continue
        agent = rows[n]["source"]
        proper = agent["pos"] == "N-" and agent["lemma"][:1].isupper()
        if agent["parsing"][4] != "G" or not (agent["pos"] == "RP" or proper):
            continue
        if n > i + 2 and rows[i + 2]["source"]["parsing"][4:7] != agent["parsing"][4:7]:
            continue
        record_context(rows, i, "semantic_voice", "passive_candidate", "R13",
                       "personal_agent_with_hypo", list(range(i + 1, n + 1)),
                       "semantic_voice", extended=True)
        row["review"].append("verify_agent_role_and_semantic_voice")
        if source["parsing"][2] == "P" and "traditional_voice_and_deponency" in row["review"]:
            flags = row["features"]
            flags.update(voice="P", voice_evidence="personal_agent_with_hypo")
            row["feature_rules"].update(voice="R13", voice_evidence="R13")
            suffix = "".join(flags.get(slot, "-") for slot in ("case", "gender", "person", "number"))
            row["base_tag"] = ("V" + flags["mood"] + flags["tense"] + "P" + suffix).rstrip("-")
            row["review"].remove("traditional_voice_and_deponency")


def contextual_command_series(rows):
    futures = []
    imperatives = []
    for i, row in enumerate(rows):
        source = row["source"]
        parse = source["parsing"]
        if source["pos"] != "V-" or parse[0] != "2":
            continue
        if parse[3] == "D":
            imperatives.append(i)
        elif (parse[1] == "F" and parse[3] == "I" and i
              and greek_key(rows[i - 1]["source"]["lemma"]) in {"οὐ", "οὔ"}
              and consecutive(rows[i - 1]["source"], source)):
            futures.append(i)
    for i in futures:
        parallels = [j for j in futures if j != i and abs(j - i) < 15]
        commands = [j for j in imperatives if abs(j - i) < 15]
        if parallels and commands and "verbal_function" not in rows[i]["features"]:
            record_context(rows, i, "verbal_function", "prohibition_candidate", "R16",
                           "future_form_in_command_series", [i - 1, parallels[0], commands[0]],
                           "exceptional_verbal_function", extended=True)
            rows[i]["review"].append("verify_future_command_force_and_aspect")


def semitic_key(word):
    return "".join(c for c in unicodedata.normalize("NFD", word.lower()) if not unicodedata.combining(c))


def contextual_semitic_expressions(rows):
    """Identify attested Greek-script expressions for editorial review."""
    keys = [semitic_key(row["source"]["word"]) for row in rows]
    for i, key in enumerate(keys):
        if key in SEMITIC_FORMULAS:
            language, kind = SEMITIC_FORMULAS[key]
            rows[i]["features"]["foreign_expression"] = {"language": language, "kind": kind}
            rows[i]["feature_rules"]["foreign_expression"] = "R18"
            rows[i]["review"].append("verify_foreign_expression_policy")
            continue
        for expression, language in SEMITIC_QUOTATIONS.items():
            if key != expression[0] or tuple(keys[i:i + len(expression)]) != expression:
                continue
            ids = [row["id"] for row in rows[i:i + len(expression)]]
            for row in rows[i:i + len(expression)]:
                row["features"]["foreign_expression"] = {
                    "language": language, "kind": "quoted_expression", "token_ids": ids,
                }
                row["feature_rules"]["foreign_expression"] = "R18"
                row["review"].append("verify_foreign_expression_policy")


def contextual_impersonal_dei(rows):
    """Use the complement of necessity to distinguish homographs of δέω."""
    sources = [row["source"] for row in rows]
    lemmas = [greek_key(source["lemma"]) for source in sources]
    for i, source in enumerate(sources):
        if lemmas[i] != "δέω" or source["pos"] != "V-":
            continue
        word = greek_key(source["word"])
        if word not in {"ἔδει", "δέῃ", "δεῖν", "δέον", "δέοντα"}:
            continue
        window = range(max(0, i - 4), min(i + 6, len(rows)))
        infinitives = [j for j in window if j != i and sources[j]["parsing"][3] == "N"
                       and not any(is_finite(sources[k]["parsing"])
                                   for k in range(min(i, j) + 1, max(i, j)))]
        anchors = [min(infinitives, key=lambda index: abs(index - i))] if infinitives else []
        if word == "δέον" and i and lemmas[i - 1] == "εἰ":
            anchors = [i - 1]
        elif word == "δέον" and i + 1 < len(rows) and lemmas[i + 1] == "εἰμί":
            anchors = [i + 1]
        elif (word == "δέοντα" and i >= 2 and lemmas[i - 1] in NEGATION and sources[i - 2]["pos"] == "RA"
              and sources[i - 2]["parsing"][4:7] == source["parsing"][4:7]):
            anchors = [i - 2, i - 1]
        if anchors:
            record_context(rows, i, "target_lemma_candidate", "δεῖ", "R19", "impersonal_necessity_construction",
                           anchors, CITATION_REVIEW, extended=True)
            rows[i]["lemma_evidence"] = {"pattern": "impersonal_necessity_construction"}
            rows[i]["review"].append("verify_target_citation_form")


def contextual_negative_addition(rows):
    sources = [row["source"] for row in rows]
    lemmas = [greek_key(source["lemma"]) for source in sources]
    restrictive = {i for i, source in enumerate(sources)
                   if (greek_key(source["word"]) == "μόνον"
                       and (source["pos"] == "D-" or source["parsing"][4:6] == "AS"))
                   or (lemmas[i] == "μόνος" and source["parsing"][4:7] == "NSM")}
    if not restrictive:
        return
    for i in range(2, len(rows) - 1):
        if lemmas[i] != "ἀλλά" or sources[i]["pos"] != "C-" or rows[i]["base_tag"]:
            continue
        connective = i + 2 if lemmas[i + 1:i + 3] == ["ἵνα", "καί"] else i + 1
        overt_addition = lemmas[connective] in {"καί", "κἄν"}
        negative = next((j for j in range(i - 2, max(-1, i - 16), -1)
                         if lemmas[j] in {"οὐ", "μή"} and j + 1 in restrictive
                         and consecutive(sources[j], sources[j + 1])
                         and "ἀλλά" not in lemmas[j + 2:i]), None)
        focus = negative + 1 if negative is not None else next(
            (j for j in range(i - 1, max(-1, i - 7), -1) if j in restrictive), None)
        if focus is None:
            continue
        anchors = [connective]
        if negative is None:
            negative = next((j for j in range(focus - 1, max(-1, focus - 9), -1)
                             if lemmas[j] in {"οὐ", "μή"} and "ἀλλά" not in lemmas[j + 1:focus]), None)
            if negative is None:
                continue
            if not (overt_addition and focus == i - 1
                    and all(source["pos"] in {"N-", "RA", "RP", "RD", "A-", "P-"}
                            for source in sources[negative + 1:focus])):
                # A parallel prepositional phrase confirms the scalar contrast
                # when postpositives, a predicate or a complement intervene.
                repeated_prep = connective + 1 if overt_addition else connective
                if repeated_prep >= len(rows) or sources[repeated_prep]["pos"] != "P-":
                    if not (overt_addition and connective != i + 1 and focus == i - 1
                            and any(source["pos"] == "P-" for source in sources[negative + 1:focus])):
                        continue
                else:
                    prep = next((j for j in range(negative + 1, focus)
                                 if sources[j]["pos"] == "P-" and lemmas[j] == lemmas[repeated_prep]), None)
                    if prep is None:
                        continue
                    anchors = sorted({prep, *anchors, repeated_prep})
        elif not overt_addition:
            # A formally repeated phrase can introduce the second member without καί.
            prep = focus + 1
            if sources[prep]["pos"] != "P-" or lemmas[prep] != lemmas[connective]:
                continue
            anchors.insert(0, prep)
        row = rows[i]
        record_context(rows, i, "conjunctive_type", "C", "R09", "not_only_but_also",
                       sorted({negative, focus, *anchors}), "clause_relation_and_discourse_prominence", extended=True)
        row["base_tag"] = "CC"
        row["review"].append("verify_correlative_scope")


def contextual_correlatives(rows):
    sources = [row["source"] for row in rows]
    series = {}
    paired = {"οὔτε", "μήτε", "εἴτε"}
    for i, source in enumerate(sources):
        lemma = greek_key(source["lemma"])
        if source["pos"] == "C-" and lemma in paired:
            series.setdefault(lemma, []).append(i)
    for matches in series.values():
        # Accept exactly two members in this punctuation run. Longer
        # lists can contain nested coordination with multiple scopes.
        if len(matches) != 2 or matches[1] - matches[0] > 16:
            continue
        first, second = matches
        if any(rows[j]["base_tag"] not in {None, "CC"} for j in matches):
            continue
        for i, other in ((first, second), (second, first)):
            row = rows[i]
            record_context(rows, i, "correlative_partner", rows[other]["id"], "R15",
                           "repeated_correlative_marker", [other], "clause_relation_and_discourse_prominence",
                           extended=True)
            if "conjunctive_type" not in row["features"]:
                row["features"]["conjunctive_type"] = "C"
                row["feature_rules"]["conjunctive_type"] = "R09"
            row["features"]["family"] = "C"
            row["feature_rules"]["family"] = "R09"
            row["base_tag"] = "CC"
            row["review"].append("verify_correlative_scope")

    finite = [i for i, source in enumerate(sources) if is_finite(source["parsing"])]
    negatives = [i for i, source in enumerate(sources) if greek_key(source["lemma"]) in NEGATION]
    contrasts = [i for i, source in enumerate(sources)
                 if source["pos"] == "C-" and greek_key(source["lemma"]) in {"μέν", "δέ"}]
    if len(contrasts) == 2:
        first, second = contrasts
        finite_pair = any(first < v < second for v in finite) and any(second < v <= second + 8 for v in finite)
        balanced_relative_pair = (
            first > 0 and second + 1 < len(rows)
            and sources[first - 1]["pos"] == sources[second - 1]["pos"] == "RR"
            and greek_key(sources[first - 1]["lemma"]) == greek_key(sources[second - 1]["lemma"])
            and sources[first - 1]["parsing"] == sources[second - 1]["parsing"]
            and sources[first + 1]["pos"] == sources[second + 1]["pos"] == "P-"
        )
        if (greek_key(sources[first]["lemma"]) == "μέν" and greek_key(sources[second]["lemma"]) == "δέ"
                and second - first <= 18 and (finite_pair or balanced_relative_pair)
                and all(rows[j]["base_tag"] in {None, "CC"} for j in contrasts)):
            for i, other in ((first, second), (second, first)):
                row = rows[i]
                record_context(rows, i, "correlative_partner", rows[other]["id"], "R09",
                               "explicit_men_de_contrast", [other], "clause_relation_and_discourse_prominence",
                               extended=True)
                row["features"].update(family="C", conjunctive_type="C")
                row["feature_rules"].update(family="R09", conjunctive_type="R09")
                row["base_tag"] = "CC"
                row["review"].append("verify_conjunctive_scope_and_prominence")
    for i, source in enumerate(sources):
        if (source["pos"] == "C-" and greek_key(source["lemma"]) == "ὅτι" and i > 0
                and comma_boundary(sources[i - 1], source) and not rows[i]["base_tag"]):
            before = next((j for j in reversed(finite) if i - 8 <= j < i), None)
            after = next((j for j in finite if i < j <= i + 7), None)
            if before is not None and after is not None and sources[before]["parsing"][3] == "D":
                record_context(rows, i, "conjunctive_type", "S", "R09", "reason_after_imperative",
                               [before, after], "clause_relation_and_discourse_prominence", extended=True)
                rows[i]["features"]["family"] = "C"
                rows[i]["feature_rules"]["family"] = "R09"
                rows[i]["base_tag"] = "CS"
                rows[i]["review"].append("verify_conjunctive_scope_and_prominence")
        if source["pos"] != "C-" or greek_key(source["lemma"]) != "ἀλλά" or rows[i]["base_tag"]:
            continue
        before = [j for j in finite if i - 12 <= j < i]
        after = [j for j in finite if i < j <= i + 7]
        negative = [j for j in negatives if i - 12 <= j < i]
        if len(before) != 1 or len(after) != 1 or len(negative) != 1:
            continue
        record_context(rows, i, "conjunctive_type", "H", "R09", "corrective_adversative",
                       [negative[0], before[0], after[0]], "clause_relation_and_discourse_prominence", extended=True)
        rows[i]["features"]["family"] = "C"
        rows[i]["feature_rules"]["family"] = "R09"
        rows[i]["base_tag"] = "CH"
        rows[i]["review"].append("verify_conjunctive_scope_and_prominence")


def contextual_passage_discourse(segment, prior):
    """Record where a connector points without deciding its prominence."""
    rows = list(prior[-8:]) + segment
    start = len(rows) - len(segment)
    sources = [row["source"] for row in rows]
    finite = {i for i, s in enumerate(sources) if is_finite(s["parsing"])}
    lemmas = [greek_key(s["lemma"]) for s in sources]
    if (prior and len(segment) == 1 and sources[start]["pos"] in {"X-", "I-"} and lemmas[start] == "ἀμήν"
            and sources[start]["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!"))
            and sources[start - 1]["pos"] != "RA"):
        row = rows[start]
        record_context(rows, start, "particle_type", "S", "R07", "punctuation_isolated_affirmation",
                       [start - 1], "particle_function_and_foreign_use", extended=True)
        row["base_tag"] = "QS"
        row["features"]["family"] = "Q"
        row["feature_rules"]["family"] = "R07"
        row["review"].append("verify_foreign_expression_and_affirmation_policy")
    for i in range(start, len(rows)):
        row = rows[i]
        lemma = lemmas[i]
        if row["base_tag"] or sources[i]["pos"] not in {"C-", "D-"}:
            continue
        prior_verb = next((j for j in range(i - 1, max(-1, i - 9), -1) if j in finite), None)
        following_verb = next((j for j in range(i + 1, min(i + 9, len(rows))) if j in finite), None)
        if lemma == "οὖν" and (prior_verb is not None or following_verb is not None):
            if prior_verb is not None and i - prior_verb <= 2 and sources[prior_verb]["parsing"][3] == "D":
                value, anchors = "inference_with_preceding_command", [prior_verb]
            elif following_verb is not None and sources[following_verb]["parsing"][3] == "D":
                value, anchors = "inference_with_following_command", [following_verb]
            else:
                value, anchors = "inference_or_resumption", [j for j in (prior_verb, following_verb) if j is not None]
        elif (lemma == "ὅτι" and prior_verb is not None and i - prior_verb <= 3
              and lemmas[prior_verb] in SPEECH_VERBS and i + 1 < len(rows)
              and sources[i + 1]["word"][:1].isupper() and not sources[i + 1]["lemma"][:1].isupper()):
            value, anchors = "introduced_speech", [prior_verb, i + 1]
        elif lemma == "γάρ" and (prior_verb is not None or following_verb is not None):
            value, anchors = "explanation_or_support", [j for j in (prior_verb, following_verb) if j is not None]
        elif lemma == "καί" and i + 1 < len(rows) and lemmas[i + 1] == "ἰδού":
            value, anchors = "presentational_construction", [i + 1]
        elif (lemma in {"καί", "ἀλλά"} and prior_verb is not None and following_verb is not None
              and (i == start or comma_boundary(sources[i - 1], sources[i]))):
            value = "addition_or_progression" if lemma == "καί" else "contrast_or_correction"
            anchors = [prior_verb, following_verb]
        elif (lemma == "δέ" and start < i <= start + 4 and prior_verb is not None
              and (prior_verb < start or following_verb is not None)):
            value, anchors = "development_or_counterpoint", [prior_verb]
            if following_verb is not None:
                anchors.append(following_verb)
        else:
            continue
        record_context(rows, i, "discourse_scope", value, "R09", "passage_connector_context",
                       anchors, "discourse_scope", extended=True)
        row["review"].append("verify_clause_relation_and_discourse_prominence")


def contextual_conjunctions(chunks, prior):
    """Resolve marked constituent and clause relations in bounded Greek spans."""
    previous = prior if prior and consecutive_sentence(prior[-1]) else ()
    for index, chunk in enumerate(chunks):
        context = ConjunctionContext(list(previous) + chunk)
        context.resolve(len(previous), previous_writable=index > 0)
        previous = chunk


def consecutive_sentence(row):
    source = row["source"]
    return source["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!"))


class ConjunctionContext:
    """Use source morphology, punctuation and positive constituent evidence."""

    def __init__(self, rows):
        self.rows = rows
        self.sources = [row["source"] for row in rows]
        self.pos = [source["pos"] for source in self.sources]
        self.lemmas = [greek_key(source["lemma"]) for source in self.sources]
        self.parses = [source["parsing"] for source in self.sources]
        self.end = len(rows)

    def assign(self, i, code, pattern, anchors):
        row = self.rows[i]
        if row["base_tag"] or row["source"]["pos"] != "C-":
            return
        record_context(self.rows, i, "conjunctive_type", code, "R09", pattern, anchors,
                       "clause_relation_and_discourse_prominence", extended=True)
        row["base_tag"] = "C" + code
        row["review"].append("verify_conjunctive_scope_and_prominence")

    def case(self, i):
        return self.parses[i][4]

    def agrees(self, left, right):
        return self.parses[left][4:7] == self.parses[right][4:7]

    def member(self, indices):
        """Return the overt determiner/preposition, head and internal evidence."""
        if not indices:
            return None
        intro = indices[0]
        prep = intro if self.pos[intro] == "P-" else None
        body = indices[1:] if prep is not None else indices
        if not body:
            return None
        article = body[0] if self.pos[body[0]] == "RA" else None
        body = body[1:] if article is not None else body
        if not body:
            return None
        head = body[0]
        if len(body) > 1 and self.pos[head] == "A-" and self.agrees(head, body[1]):
            head = body[1]
            body = body[1:]
        if self.pos[head] not in {"N-", "RP", "A-"} or self.case(head) not in {"A", "G", "D", "N", "V"}:
            return None
        if article is not None and not self.agrees(article, head):
            return None
        if prep is not None and self.case(head) not in governed_cases(self.lemmas[prep]):
            return None
        tail = body[1:]
        if not self.nominal_tail(head, tail):
            return None
        return prep, article, head, indices

    def nominal_tail(self, head, tail):
        if not tail:
            return True
        last = tail[-1]
        if len(tail) == 1:
            return (self.pos[last] == "RP" and self.case(last) == "G"
                    or self.pos[last] == "A-" and self.agrees(head, last))
        return (len(tail) == 2 and self.case(head) != "G" and self.pos[tail[0]] == "RA"
                and self.pos[last] == "N-" and self.case(last) == "G" and self.agrees(tail[0], last))

    def left_members(self, end, start, *, skip=None):
        for left in range(max(start, end - 5), end):
            if member := self.member([j for j in range(left, end) if j != skip]):
                yield member

    def right_members(self, start):
        for end in range(min(self.end, start + 5), start, -1):
            if member := self.member(list(range(start, end))):
                yield member

    def matching_pair(self, left, right, *, explicit=False):
        prep1, article1, head1, _ = left
        prep2, article2, head2, _ = right
        if self.case(head1) != self.case(head2):
            return False
        if prep1 is not None or prep2 is not None:
            return prep1 is not None and prep2 is not None and self.lemmas[prep1] == self.lemmas[prep2]
        if explicit:
            return self.pos[head1] == self.pos[head2]
        return article1 is not None and article2 is not None and self.case(head1) in {"A", "G", "D"}

    def coordinated_members(self, i, start):
        lemma = self.lemmas[i]
        if lemma == "ἤ" and any(p[7] == "C" for p in self.parses[max(start, i - 9):i]):
            return
        if (lemma == "καί" and i > start and i + 1 < self.end
                and self.pos[i - 1] == self.pos[i + 1] == "D-"
                and all(self.lemmas[j].endswith(("ως", "ῶς", "ώς")) for j in (i - 1, i + 1))):
            self.assign(i, "C", "parallel_manner_adverbs", [i - 1, i + 1])
            return
        for left in self.left_members(i, start):
            if left[0] is None and left[3][0] > start and self.pos[left[3][0] - 1] == "P-":
                continue
            for right in self.right_members(i + 1):
                if self.matching_pair(left, right):
                    self.assign(i, "C", "parallel_overt_nominal_phrases", left[3] + right[3])
                    return

    def te_pair(self, i, start):
        for kai in range(i + 1, min(self.end, i + 5)):
            if self.lemmas[kai] != "καί" or self.pos[kai] != "C-":
                if self.pos[kai] not in {"N-", "RP", "RA", "A-"}:
                    return
                continue
            for left in self.left_members(kai, start, skip=i):
                if i - 1 not in left[3]:
                    continue
                for right in self.right_members(kai + 1):
                    if self.matching_pair(left, right, explicit=True):
                        self.assign(i, "C", "te_kai_nominal_pair", left[3] + [kai] + right[3])
                        self.assign(kai, "C", "te_kai_nominal_pair", left[3] + [i] + right[3])
                        return
            return

    def nonfinite_parallel(self, i, start):
        right = i + 1
        if right >= self.end or self.parses[right][3] != "P":
            return
        for left in range(i - 1, max(start - 1, i - 10), -1):
            if self.parses[left][3] == "P":
                if (self.case(left) in {"N", "A", "G", "D"} and self.agrees(left, right)
                        and (left == start or self.pos[left - 1] != "RA")):
                    self.assign(i, "C", "parallel_participles_with_complements", [left, right])
                return
            if (self.pos[left] in {"C-", "RR"} or self.pos[left] == "V-"):
                return

    def predicate(self, i, *, limit=13, extra=(), introducer=None):
        for j in range(i + 1, min(self.end, i + limit)):
            if j == introducer:
                continue
            if is_finite(self.parses[j]):
                return j
            if self.pos[j] in {"C-", "RR"} and self.lemmas[j] not in extra:
                if self.rows[j].get("context", {}).get("conjunctive_type", {}).get("pattern") not in {
                    "nominal_coordination", "possessive_nominal_coordination", "parallel_overt_nominal_phrases",
                }:
                    return None
        return None

    def subordinate_clause(self, i, start):
        lemma = self.lemmas[i]
        if lemma in {"πρίν", "ὥστε"}:
            self.nonfinite_dependent_clause(i, lemma)
            return
        temporal = lemma in {"ἕως", "μέχρι", "μέχρι(ς)", "ἄχρι", "ἄχρι(ς)"}
        modal = lemma in {"ἵνα", "ὅπως", "ὅταν", "ἐάν", "ἐπειδάν"}
        if modal or temporal or lemma == "ὅτε":
            relative_particle = (i + 1 if temporal and i + 1 < self.end and self.pos[i + 1] == "RR"
                                 and self.lemmas[i + 1] == "ὅς" and self.parses[i + 1][4:7] == "GSN" else None)
            verb = self.predicate(i, extra=POSTPOSITIVES, introducer=relative_particle)
            if verb is not None and (self.parses[verb][3] == "S" or
                                     not modal and self.parses[verb][3] == "I"):
                self.assign(i, "S", "marked_dependent_clause", [*range(i + 1, verb + 1)])
        elif lemma == "εἰ" and i == start and i + 1 < self.end:
            self.conditional_protasis(i)
        elif lemma == "ὅτι":
            self.knowledge_complement(i, start)
        elif lemma in {"ὡς", "ὥσπερ", "καθώς", "καθάπερ"}:
            self.correlative_comparison(i, start)

    def nonfinite_dependent_clause(self, i, lemma):
        for j in range(i + 1, min(self.end, i + 8)):
            if lemma == "ὥστε" and (self.case(j) in {"N", "V"} or self.lemmas[j] == "τοὐναντίον"):
                return
            if self.parses[j][3] == "N":
                pattern = "prin_temporal_complement" if lemma == "πρίν" else "result_with_overt_infinitive"
                self.assign(i, "S", pattern, list(range(i + 1, j + 1)))
                return
            if is_finite(self.parses[j]):
                if lemma == "πρίν" and self.parses[j][3] == "S":
                    self.assign(i, "S", "prin_temporal_complement", list(range(i + 1, j + 1)))
                return
            if self.pos[j] in {"C-", "RR"} and not (lemma == "πρίν" and j == i + 1 and self.lemmas[j] == "ἤ"):
                return

    def correlative_comparison(self, i, start):
        verb = self.predicate(i, extra=POSTPOSITIVES)
        if verb is None or self.parses[verb][3] not in "IS":
            return
        for j in range(i - 1, max(-1, i - 14), -1):
            if self.lemmas[j] in {"οὕτω(ς)", "οὕτως", "οὕτω"}:
                if (not any(self.lemmas[k] in {"ὅτι", "ἵνα", "εἰ", "ἐάν"} for k in range(j + 1, i))
                        and (j >= start or comma_boundary(self.sources[start - 1], self.sources[start]))):
                    self.assign(i, "S", "overt_correlative_comparison", [j, verb])
                return

    def conditional_protasis(self, i):
        if self.lemmas[i + 1:i + 3] == ["δέ", "μή"] and i + 3 == self.end:
            if self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith(","):
                self.assign(i, "S", "elliptical_negative_protasis", [i + 1, i + 2])
            return
        if self.lemmas[i + 1] in {"μή", "καί"} or not self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith(","):
            return
        if any(self.lemmas[j] in {"ἐρωτάω", "ἐπερωτάω", "πυνθάνομαι"}
               for j in range(max(0, i - 6), i)):
            return
        verb = self.predicate(i, extra=POSTPOSITIVES)
        if verb is not None and self.parses[verb][3] in {"I", "O"}:
            self.assign(i, "S", "bounded_conditional_protasis", [verb, *range(i + 1, verb)])

    def knowledge_complement(self, i, start):
        content = self.predicate(i, extra=POSTPOSITIVES)
        if content is None or i == start:
            return
        selecting = {"οἶδα", "γινώσκω", "ἐπιγινώσκω", "πιστεύω", "νομίζω", "βλέπω", "ὁράω", "ἀκούω"}
        for j in range(i - 1, max(start - 1, i - 8), -1):
            if self.pos[j] == "V-":
                if self.lemmas[j] in selecting and self.parses[j][3] in "IP" and self.parses[j][2] == "A":
                    self.assign(i, "S", "knowledge_or_perception_complement", [j, content])
                return
            if self.pos[j] in {"C-", "RR", "RI"}:
                return

    def command_relation(self, i, start):
        if start == 0 or i > start + 4:
            return
        previous = [j for j in range(max(0, start - 12), start) if is_finite(self.parses[j])]
        if len(previous) != 1:
            return
        prior_verb = previous[0]
        # The postpositive can follow the first verb of its own clause.
        verb = start if is_finite(self.parses[start]) else self.predicate(i, limit=6)
        if (verb is None or self.lemmas[start] in SUBORDINATE_MARKERS | {"εἰ"}
                or self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            return
        moods = self.parses[prior_verb][3], self.parses[verb][3]
        if self.lemmas[i] == "γάρ" and moods == ("D", "I"):
            self.assign(i, "S", "stated_reason_for_command", [prior_verb, verb])
        elif self.lemmas[i] == "οὖν" and moods == ("I", "D") and self.lemmas[prior_verb] not in SPEECH_VERBS:
            self.assign(i, "H", "imperative_inference_from_assertion", [prior_verb, verb])

    def parallel_commands(self, i, start):
        window = range(i + 1, min(self.end, i + 6))
        right = self.predicate(i, limit=6)
        if right is None or self.parses[right][3] != "D":
            return
        left_start = max(start, i - 9)
        if i == start and start and comma_boundary(self.sources[start - 1], self.sources[start]):
            left_start = max(0, i - 9)
        for left in range(i - 1, left_start - 1, -1):
            parse = self.parses[left]
            if is_finite(parse):
                if (parse[3] == "D" and parse[0] == self.parses[right][0] and parse[5] == self.parses[right][5]
                        and not any(self.pos[j] in {"C-", "RR", "RI"} for j in range(left + 1, i))
                        and not any(self.pos[j] in {"C-", "RR", "RI"} for j in window if j < right)):
                    self.assign(i, "C", "parallel_imperative_directives", [left, right])
                return
            if self.lemmas[left] in SUBORDINATE_MARKERS:
                return

    def corrective_constituents(self, i, start):
        if i + 1 >= self.end:
            return
        lower = start
        if i == start and start and comma_boundary(self.sources[start - 1], self.sources[start]):
            lower = 0
        negative = next((j for j in range(i - 1, max(lower - 1, i - 10), -1)
                         if self.lemmas[j] in NEGATION | {"οὐδέ", "μηδέ"}), None)
        if negative is None or any(self.pos[j] in {"C-", "RR", "RI"}
                                   for j in range(negative + 1, i)):
            return
        if (self.parses[i - 1][3] == self.parses[i + 1][3] == "N"
                and negative + 3 == i and is_finite(self.parses[negative + 1])):
            self.assign(i, "H", "negated_infinitive_replaced", [negative, negative + 1, i - 1, i + 1])
            return
        for left in self.left_members(i, negative + 1):
            for right in self.right_members(i + 1):
                left_prep, right_prep = left[0], right[0]
                if left_prep is None or right_prep is None:
                    continue
                interveners = range(negative + 1, left_prep)
                finite = [j for j in interveners if is_finite(self.parses[j])]
                if len(finite) <= 1 and all(self.pos[j] != "V-" or j in finite for j in interveners):
                    self.assign(i, "H", "negated_prepositional_phrase_replaced",
                                [negative] + finite + left[3] + right[3])
                    return

    def balanced_copular_pair(self, i, writable_start):
        """Recognize two parallel nominal predications marked by μέν and δέ."""
        if (i < 5 or self.pos[i - 1:i + 3] != ["RA", "C-", "N-", "A-"]
                or not self.agrees(i - 1, i + 1) or not self.agrees(i + 1, i + 2)):
            return
        first = i - 4
        if (self.lemmas[first] != "μέν" or self.pos[first - 1:first + 3] != ["RA", "C-", "N-", "A-"]
                or not self.agrees(first - 1, first + 1) or not self.agrees(first + 1, first + 2)
                or self.case(i - 1) != "N" or self.case(first - 1) != "N"):
            return
        self.assign(i, "C", "parallel_verbless_men_de", [first, first + 1, first + 2, i + 1, i + 2])
        if first >= writable_start:
            self.assign(first, "C", "parallel_verbless_men_de", [first + 1, first + 2, i, i + 1, i + 2])

    def resolve(self, start, *, previous_writable):
        for i in range(start, self.end):
            if self.pos[i] != "C-" or self.rows[i]["base_tag"]:
                continue
            lemma = self.lemmas[i]
            if lemma in {"καί", "ἤ"}:
                self.coordinated_members(i, start)
                if lemma == "καί" and not self.rows[i]["base_tag"]:
                    self.nonfinite_parallel(i, start)
                if lemma == "καί" and not self.rows[i]["base_tag"]:
                    self.parallel_commands(i, start)
            elif lemma in {"τέ", "τε"}:
                self.te_pair(i, start)
            elif lemma in {"γάρ", "οὖν"}:
                self.command_relation(i, start)
            elif lemma == "δέ":
                self.balanced_copular_pair(i, 0 if previous_writable else start)
            elif lemma == "ἀλλά":
                self.corrective_constituents(i, start)
            else:
                self.subordinate_clause(i, start)


PASSAGE_CONNECTORS = {"καί", "δέ", "ὅτι", "ἀλλά", "οὖν", "ὡς", "γάρ"}
FOLLOWUP_CONNECTORS = {"ἀλλά", "οὖν", "ὡς", "γάρ"}
TEMPORAL_FRAME_VERBS = {
    "ἀναχωρέω", "ἀπέρχομαι", "γίνομαι", "γεννάω", "εἰσέρχομαι", "ἐξέρχομαι",
    "ἔρχομαι", "καταβαίνω", "παραγίνομαι", "τελευτάω", "τελέω", "ὑποστρέφω",
}
KNOWLEDGE_VERBS = {
    "ἀκούω", "βλέπω", "γινώσκω", "ἐπιγινώσκω", "θεωρέω", "νομίζω", "οἶδα",
    "ὁράω", "πιστεύω", "λογίζομαι",
}
TEMPORAL_NOUNS = {"ἡμέρα", "ὥρα", "ἔτος", "καιρός", "νύξ", "ὄρθρος", "πάσχα", "ἑορτή"}
CORRELATIVE_MANNER = {"οὕτω", "οὕτως", "οὕτω(ς)"}
CONJUNCTION_LOOKAHEAD = 18
QUOTATION_LOOKAHEAD = 30
PASSAGE_HISTORY = 64
FOLLOWUP_HISTORY = 180
CONJUNCTION_REVIEW_LOOKAHEAD = 40
TOPIC_HISTORY = 640
GENERAL_DISCOURSE_TERMS = SPEECH_VERBS | KNOWLEDGE_VERBS | {
    "θεός", "κύριος", "χριστός", "ἰησοῦς", "ἄνθρωπος", "πατήρ", "υἱός", "πνεῦμα", "ἄγγελος",
    "εἰμί", "ἔχω", "δύναμαι", "γίνομαι", "ποιέω", "ἔρχομαι", "δίδωμι", "λαμβάνω", "δοκέω",
}
SUPPORT_TERM_FAMILIES = (
    {"ἀκούω", "ἀκοή"},
    {"ἀσθενής", "ἀσθενέω", "ἀσθένεια"},
    {"ἀφίημι", "ἄφεσις"},
    {"βαπτίζω", "βάπτισμα", "βαπτισμός"},
    {"διδάσκω", "διδαχή", "διδασκαλία"},
    {"διακονέω", "διακονία", "διάκονος"},
    {"δικαιόω", "δικαίωσις"},
    {"ἐπαγγέλλομαι", "ἐπαγγελία"},
    {"καλέω", "κλῆσις", "κλητός"},
    {"κληρονομέω", "κληρονόμος", "κληρονομία"},
    {"παρακαλέω", "παράκλησις"},
    {"παραπικραίνω", "παραπικρασμός"},
    {"πιστεύω", "πίστις", "πιστός"},
    {"σοφός", "σοφία"},
)
SUPPORT_TERM_KEYS = {lemma: min(family) for family in SUPPORT_TERM_FAMILIES for lemma in family}


class PassageConjunctions(ConjunctionContext):
    """Adjudicate explicit relations using nearby clauses and aligned layout."""

    def __init__(self, rows, paragraph_starts):
        super().__init__(rows)
        self.boundaries = [i for i, row in enumerate(rows) if row["id"] in paragraph_starts]
        self.finite = [i for i, p in enumerate(self.parses) if is_finite(p)]

    def left_start(self, i):
        for j in range(i, 0, -1):
            if not consecutive(self.sources[j - 1], self.sources[j]):
                return j
        return 0

    def narrative_advance(self, i, start, paragraph):
        if not i or start != i or not consecutive_sentence(self.rows[i - 1]):
            return None
        previous = next((j for j in reversed(self.finite) if i - 20 <= j < i), None)
        if previous is None:
            return None
        if self.lemmas[i + 1:i + 3] == ["γίνομαι", "ὅτε"]:
            temporal = self.predicate(i + 2, limit=6)
            if temporal is not None and self.lemmas[temporal] == "τελέω":
                return "H", "discourse_completion_formula", [previous, i + 1, i + 2, temporal]
        if (paragraph == i and self.lemmas[i + 1:i + 2] == ["ἰδού"]
                and (verb := self.predicate(i + 1, limit=9)) is not None
                and self.parses[verb][:4] in {"3AAI", "3AMI", "3API", "3IAI", "3IMI", "3IPI"}
                and any(self.pos[j] in {"N-", "RI"} and self.case(j) == "N" for j in range(i + 2, verb))):
            return "H", "paragraph_presentational_event", [previous, i + 1, verb]
        if paragraph == i and self.lemmas[i + 1:i + 2] == ["μετά"]:
            verb = self.predicate(i + 1, limit=14)
            if verb is not None and self.parses[verb][3] == "I":
                time = next((j for j in range(i + 2, min(verb, i + 7)) if self.case(j) == "A"
                             and (self.lemmas[j] in {"ἡμέρα", "ὥρα", "ἔτος", "χρόνος"}
                                  or (j == i + 2 and self.lemmas[j] == "οὗτος"
                                      and self.parses[j][4:7] == "APN")
                                  or (j == i + 2 and self.pos[j] == "RA" and self.parses[j][4:7] == "ASN"
                                      and j + 1 < verb and self.parses[j + 1][3] == "N"))), None)
                if time is not None:
                    return "H", "paragraph_advance_after_time_marker", [previous, i + 1, time, verb]
        return None

    def repeated_citation(self, i, start):
        if start != i or not i or self.lemmas[i + 1:i + 2] != ["πάλιν"]:
            return None
        end = self.predicate(i + 1, limit=6)
        editorial = {"γραφή", "γράφω", "προφήτης"}
        left = range(max(0, i - 34), i)
        prior = next((j for j in reversed(left) if self.lemmas[j] in editorial), None)
        current = next((j for j in range(i + 2, min(self.end, i + 7)) if self.lemmas[j] in editorial), None)
        explicit_quote = self.sources[i + 1]["text"].translate(APPARATUS_MARKS).endswith("·")
        if prior is None and explicit_quote:
            prior = next((j for j in reversed(left) if self.lemmas[j] in SPEECH_VERBS
                          and self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("·")), None)
        # A sequence of repeated citations can carry the original citation frame.
        prior_pair = next((j for j in reversed(left) if self.lemmas[j:j + 2] == ["καί", "πάλιν"]
                           and self.rows[j].get("context", {}).get("conjunctive_type", {}).get("pattern")
                           == "parallel_citations"), None)
        if prior is None:
            prior = prior_pair
        if (prior is None or not consecutive_sentence(self.rows[i - 1])
                or not any(prior < j < i for j in self.finite)):
            return None
        if (current is not None and end is not None and self.lemmas[end] in SPEECH_VERBS | {"γράφω"}
                or explicit_quote):
            anchor = end if current is not None and end is not None else i + 1
            return "C", "parallel_citations", sorted({prior, i - 1, i + 1, anchor})
        return None

    def genealogical_chain(self, i):
        if (not i or i + 1 >= self.end or self.pos[i - 1] != "N-" or self.case(i - 1) != "N"
                or self.lemmas[i + 1] != "γεννάω" or self.parses[i + 1][:4] != "3AAI"):
            return None
        verb = next((j for j in reversed(self.finite) if i - 20 <= j < i), None)
        if verb is None or self.lemmas[verb] != "γεννάω" or self.parses[verb][:4] != "3AAI":
            return None
        obj = next((j for j in range(verb + 1, i - 1) if self.pos[j] == "N-" and self.case(j) == "A"
                    and self.lemmas[j] == self.lemmas[i - 1]), None)
        if obj is not None:
            return "C", "repeated_genealogical_predication", [verb, obj, i - 1, i + 1]
        return None

    def balanced_predicates(self, i, start):
        if not 0 < i - start <= 3:
            return None
        first = next((j for j in range(i - 1, max(-1, i - 36), -1)
                      if self.pos[j] == "C-" and self.lemmas[j] in {"μέν", "δέ"}), None)
        if first is None or self.lemmas[first] != "μέν":
            return None
        left = [j for j in self.finite if self.left_start(first) <= j < start]
        right = next((j for j in self.finite if start <= j < min(start + 8, self.end)), None)
        if len(left) != 1 or right is None:
            return None
        verb = left[0]
        if (self.lemmas[verb] == self.lemmas[right]
                and self.parses[verb][1:4] == self.parses[right][1:4]
                and not any(self.pos[j] == "RR" or self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ἀλλά"}
                            for j in range(first, right))):
            return "C", "paired_parallel_men_de_clauses", [first, verb, right]
        return None

    def paragraph_development(self, i, paragraph):
        if (paragraph is None or not 0 < i - paragraph <= 2 or not paragraph
                or not consecutive_sentence(self.rows[paragraph - 1])):
            return None
        preceding = next((j for j in reversed(self.finite) if paragraph - 24 <= j < paragraph), None)
        if preceding is None:
            return None
        if (self.lemmas[paragraph] == "περί" and i == paragraph + 1
                and i + 2 < self.end and self.pos[i + 1] in {"RA", "N-", "RR"}
                and self.case(i + 1) == "G" and self.case(i + 2) == "G"
                and self.pos[i + 2] in {"N-", "A-", "V-"}):
            return "H", "paragraph_topic_introduced_by_peri", [preceding, paragraph, i + 1, i + 2]
        matrix = next((j for j in self.finite if i < j <= i + 13), None)
        if matrix is None or self.parses[matrix][0] != "3" or self.parses[matrix][3] != "I":
            return None
        if (self.lemmas[paragraph] == "ἐν"
                and self.lemmas[i + 1:i + 4] == ["ὁ", "ἡμέρα", "ἐκεῖνος"]):
            return "H", "explicit_paragraph_time_shift", [preceding, paragraph, i + 2, matrix]
        frame = next((j for j in range(paragraph, min(i + 5, matrix)) if self.parses[j][3:5] == "PG"
                      and self.lemmas[j] in TEMPORAL_FRAME_VERBS), None)
        if (frame is not None and any(self.pos[j] in {"N-", "RP"} and self.case(j) == "G"
                                     and self.parses[j][5] == self.parses[frame][5]
                                     for j in range(paragraph, min(i + 5, matrix)))
                and not any(self.pos[j] == "RR" or self.lemmas[j] in SUBORDINATE_MARKERS
                            for j in range(paragraph, matrix))):
            return "H", "paragraph_opening_temporal_frame", [preceding, frame, matrix]
        return None

    def hoti_relation(self, i, start, paragraph):
        verb = self.predicate(i, limit=15, extra=POSTPOSITIVES)
        if verb is None or self.parses[verb][3] != "I":
            return None
        if paragraph == i and (support := self.repeated_message_predicate(i, verb)):
            return "S", "paragraph_reason_with_repeated_predicate", support
        # The same blessing construction supplies the rationale on each line.
        if i == start and i:
            blessing_start = self.left_start(i - 1)
            if (self.lemmas[blessing_start] == "μακάριος" and self.case(blessing_start) == "N"
                    and comma_boundary(self.sources[i - 1], self.sources[i])):
                return "S", "reason_for_blessing", [blessing_start, verb]
        lower = max(0, i - 12)
        for j in range(i - 1, lower - 1, -1):
            if not consecutive(self.sources[j], self.sources[j + 1]):
                if j == i - 1 and i == start:
                    return self.reason_after_directive(i, j, verb)
                return None
            if self.pos[j] == "V-":
                if (self.lemmas[j] in KNOWLEDGE_VERBS and self.parses[j][3] in {"I", "P", "D"}
                        and (self.parses[j][2] == "A" or self.lemmas[j] == "λογίζομαι")
                        and (self.sources[j]["reference"] != self.sources[verb]["reference"]
                             or any(self.lemmas[k] in POSTPOSITIVES for k in range(j + 1, i)))):
                    return "S", "extended_knowledge_complement", [j, verb]
                return None
            if self.pos[j] in {"C-", "RR", "RI"} and self.lemmas[j] not in POSTPOSITIVES:
                return None
        return None

    def repeated_message_predicate(self, i, verb):
        if (i == 0 or not consecutive_sentence(self.rows[i - 1]) or verb != i + 2
                or self.pos[i + 1] != "RD" or self.lemmas[verb] != "εἰμί"
                or self.pos[i + 3:i + 5] != ["RA", "N-"]
                or self.lemmas[i + 4] not in {"ἀγγελία", "ἐντολή", "ἐπαγγελία"}):
            return None
        marker = next((j for j in range(i + 5, min(self.end, i + 15)) if self.lemmas[j] == "ἵνα"), None)
        if marker is None:
            return None
        content = self.predicate(marker, limit=5)
        if content is None or self.parses[content][3] != "S":
            return None
        topic = next((j for j in range(i - 1, max(-1, i - 15), -1) if self.pos[j] == "V-"
                      and self.lemmas[j] == self.lemmas[content]), None)
        if topic is not None:
            return [topic, verb, i + 4, marker, content]
        return None

    def reason_after_directive(self, i, end, verb):
        start = self.left_start(end)
        if not self.sources[end]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", "!")):
            return None
        verbs = [j for j in self.finite if max(start, i - 10) <= j <= end]
        reasons = {"ἀγαπάω", "ἀγαλλιάω", "δοξάζω", "εἰσέρχομαι", "εὐφραίνω", "μετανοέω", "προσέχω",
                   "φοβέομαι", "χαίρω"}
        if (len(verbs) == 1 and self.lemmas[verbs[0]] in reasons and self.parses[verbs[0]][3] == "D"
                and not self.sources[i + 1]["word"][:1].isupper()
                and not self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            return "S", "reason_across_directive_boundary", [verbs[0], verb]
        if (len(verbs) == 1 and self.lemmas[verbs[0]] in {"ἀγαλλιάω", "εὐφραίνω", "χαίρω", "μακαρίζω", "κατακρίνω"}
                and self.parses[verbs[0]][3] == "I" and self.lemmas[verb] not in SPEECH_VERBS
                and self.sources[end]["text"].translate(APPARATUS_MARKS).endswith("·")):
            return "S", "reason_for_evaluation", [verbs[0], verb]
        return None

    def prior_clause(self, start):
        return range(self.left_start(start - 1), start) if start else range(0)

    def preceding_sentence(self, start, limit=36):
        lower = max(0, start - limit)
        for j in range(start - 2, lower - 1, -1):
            if consecutive_sentence(self.rows[j]):
                return range(j + 1, start)
        return range(lower, start)

    def across_passage_break(self, i, *anchors):
        return (any(self.sources[j]["reference"] != self.sources[i]["reference"] for j in anchors)
                or self.across_paragraph(i, anchors) is not None)

    def corrective_passage(self, i, start):
        if i != start or not start:
            return None
        if (rejection := self.correction_after_explicit_rejection(i)) is not None:
            return rejection
        previous = self.prior_clause(start)
        if not previous or i - previous.start > 34:
            return None
        before = [j for j in previous if j in self.finite]
        if (objection := self.correction_with_anticipated_objection(i, previous, before)) is not None:
            return objection
        after = self.predicate(i, limit=12, extra=POSTPOSITIVES)
        if after is None:
            return self.corrected_analogy(i, previous)
        # An explicit limitation repeats the preceding universal under negation.
        if (len(before) == 1 and self.lemmas[before[0]] == "ἔξεστι(ν)"
                and self.lemmas[i + 1:i + 3] == ["οὐ", "πᾶς"]
                and self.lemmas[after] == "συμφέρω"):
            universal = next((j for j in previous if self.lemmas[j] == "πᾶς"), None)
            if universal is not None:
                return "H", "limitation_of_preceding_universal", [universal, before[0], i + 1, after]
        if len(before) == 1 and self.parses[after][3] in {"D", "I"}:
            left = before[0]
            negatives = NEGATION | {"οὐδείς", "μηδείς", "μηκέτι", "οὐκέτι"}
            negative = next((j for j in previous if j < left and self.lemmas[j] in negatives), None)
            if (negative is not None and self.parses[left][:6] in {"1PAS-P", "1AAS-P"}
                    and self.parses[after][:6] in {"2PAD-P", "2AAD-P"}
                    and self.lemmas[left] == self.lemmas[after]):
                stronger = next((j for j in range(after + 1, min(self.end, after + 4))
                                 if self.lemmas[j] == "μᾶλλον"), None)
                if stronger is not None:
                    return "H", "correction_repeating_directive_with_mallon", [negative, left, after, stronger]
            if (negative is not None
                    and not any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ὡς", "γάρ"}
                                for j in previous if j < left)
                    and not any(self.lemmas[j] in negatives for j in range(i + 1, after))
                    and self.parses[left][0] == self.parses[after][0]
                    and self.parses[left][5] == self.parses[after][5]
                    and (self.lemmas[left] == self.lemmas[after] or
                         (self.parses[after][3] == "D" and self.parses[left][3] in {"D", "S"}))):
                return "H", "replacement_of_negated_predicate", [negative, left, after]
        return None

    def corrective_paragraph_address(self, i, paragraph):
        if paragraph != i or not i or not consecutive_sentence(self.rows[i - 1]):
            return None
        preceding = next((j for j in reversed(self.finite) if max(0, i - 22) <= j < i), None)
        if preceding is None:
            return None
        if (self.lemmas[i + 1:i + 3] == ["οὐαί", "σύ"] and self.case(i + 2) == "D"
                and self.pos[i + 3:i + 5] == ["RA", "N-"] and self.case(i + 4) == "D"
                and self.agrees(i + 3, i + 4)):
            return "H", "paragraph_opens_with_explicit_woe", [preceding, i + 1, i + 2, i + 4]
        if (self.lemmas[i + 1:i + 5] == ["σύ", "λέγω", "ὁ", "ἀκούω"]
                and self.case(i + 1) == "D" and self.parses[i + 2][:4] == "1PAI"
                and self.parses[i + 4][3:5] == "PD" and self.agrees(i + 3, i + 4)):
            warning = next((j for j in range(i - 1, max(-1, i - 28), -1) if self.lemmas[j] == "οὐαί"), None)
            directive = self.predicate(i + 4, limit=7)
            if warning is not None and directive is not None and self.parses[directive][3] == "D":
                return "H", "paragraph_redirects_instruction_to_hearers", [warning, i + 1, i + 2, i + 4, directive]
        return None

    def correction_with_anticipated_objection(self, i, previous, preceding):
        if self.lemmas[i + 1:i + 2] != ["λέγω"]:
            return None
        speech = i + 1
        intro = i + 2
        if (preceding and intro < self.end and self.parses[speech][:4] == "3FAI" and self.lemmas[intro] == "τις"
                and self.case(intro) == "N"
                and self.sources[intro]["text"].translate(APPARATUS_MARKS).endswith("·")):
            return "H", "argument_advances_with_anticipated_objection", [preceding[-1], speech, intro]
        if (intro < self.end and self.parses[speech][:4] == "1PAI" and self.lemmas[intro] == "μή"
                and comma_boundary(self.sources[speech], self.sources[intro])):
            question = next((j for j in range(intro + 1, min(self.end, intro + 12))
                             if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), None)
            if question is not None and preceding:
                return "H", "argument_advances_with_explicit_counterquestion", [preceding[-1], speech, intro, question]
            if question is not None and self.lemmas[question] == "ἀκούω":
                topic = next((j for j in reversed(previous) if self.lemmas[j] == "ἀκοή"), None)
                if topic is not None:
                    return "H", "counterquestion_resuming_earlier_hearing", [topic, speech, intro, question]
        return None

    def correction_with_negative_second_clause(self, i, start):
        if self.lemmas[i + 1:i + 2] != ["οὐ"]:
            return None
        right = self.predicate(i, limit=8, extra=POSTPOSITIVES)
        if right is None or self.parses[right][3] != "I":
            return None
        left = self.prior_clause(start) if i == start else range(start, i)
        if self.lemmas[right] == "χράομαι" and i == start:
            phrase = right + 1
            if (phrase + 2 < self.end and self.pos[phrase:phrase + 3] == ["RA", "N-", "RD"]
                    and self.lemmas[phrase + 2] == "οὗτος" and self.case(phrase) == "D"
                    and self.agrees(phrase, phrase + 1) and self.agrees(phrase + 1, phrase + 2)
                    and self.sources[i - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
                resumed = next((j for j in reversed(self.preceding_sentence(start))
                                if self.lemmas[j] == self.lemmas[phrase + 1]
                                and self.pos[j] == "N-"), None)
                if resumed is not None:
                    return "H", "contrast_with_anaphoric_right_or_privilege", [resumed, i + 1, right, phrase + 1, phrase + 2]
        if self.lemmas[right] == "θέλω":
            # The two modal predicates share an act stated in both infinitives.
            modal = next((j for j in reversed(left) if j in self.finite and self.lemmas[j] in {"ἔχω", "θέλω"}
                          and self.parses[j][3] == "I" and self.parses[j][0] == self.parses[right][0]
                          and self.parses[j][5] == self.parses[right][5]), None)
            if modal is None:
                return None
            prior_act = next((j for j in range(modal + 1, i) if self.parses[j][3] == "N"), None)
            current_act = next((j for j in range(right + 1, min(self.end, right + 9)) if self.parses[j][3] == "N"), None)
            if prior_act is not None and current_act is not None and self.lemmas[prior_act] == self.lemmas[current_act]:
                return "H", "contrast_of_intentions_with_same_infinitive", [modal, prior_act, i + 1, right, current_act]
        return None

    def correction_after_negative_series(self, i):
        second = next((j for j in range(i - 1, max(-1, i - 10), -1)
                       if self.lemmas[j] in {"οὐδέ", "μηδέ"}), None)
        if second is None:
            return None
        negation = next((j for j in range(second - 1, max(-1, second - 13), -1)
                         if self.lemmas[j] in NEGATION
                         and not any(self.sources[k]["text"].translate(APPARATUS_MARKS).endswith(
                             (".", "·", "!", "?", ";")) for k in range(j, i))), None)
        if negation is None or i + 2 >= self.end:
            return None
        heads = (negation + 1, second + 1, i + 1)
        if all(self.pos[j] == "P-" and self.lemmas[j] == self.lemmas[i + 1]
               and self.case(j + 1) in governed_cases(self.lemmas[j]) for j in heads):
            return "H", "replacement_after_negative_prepositional_series", [negation, second, *heads]
        if (all(self.pos[j] == "RA" and self.case(j) == "G"
                and self.parses[j + 1][3:5] == "PG" and self.agrees(j, j + 1) for j in heads)):
            return "H", "replacement_after_negative_participial_series", [negation, second, *(j + 1 for j in heads)]
        return None

    def matched_negative_replacement(self, i):
        if i + 1 >= self.end:
            return None
        begin = self.left_start(i)
        if begin == i and i:
            begin = self.left_start(i - 1)
        lower = max(begin, i - 20)
        negative = next((j for j in range(i - 1, lower - 1, -1) if self.lemmas[j] in NEGATION
                         or self.lemmas[j] in {"μηδείς", "οὐδείς", "οὐδέ"}), None)
        if negative is None or any(self.lemmas[j] == "ἀλλά" for j in range(negative + 1, i)):
            return None
        left = [j for j in self.finite if negative < j < i]
        if (purpose := self.replacement_of_negated_purpose(i, negative, left)) is not None:
            return purpose
        right = self.predicate(i, limit=9, extra=POSTPOSITIVES)
        if (right is not None and self.parses[right][3] == "D" and left
                and self.parses[left[-1]][3] in {"D", "S"} and self.parses[left[-1]][0] == self.parses[right][0]
                and self.parses[left[-1]][5] == self.parses[right][5]
                and not any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"} for j in range(negative + 1, i))):
            return "H", "replacement_of_negative_directive", [negative, left[-1], right]
        if (right == i + 1 and len(left) == 1 and self.parses[left[0]][3] == self.parses[right][3] == "I"
                and self.parses[left[0]][0] == self.parses[right][0] and self.parses[left[0]][5] == self.parses[right][5]
                and all(self.lemmas[j] in POSTPOSITIVES for j in range(negative + 1, left[0]))
                and not any(self.pos[j] in {"C-", "RR", "RI"} for j in range(left[0] + 1, i))):
            right_end = next((j for j in range(right, self.end - 1)
                              if not consecutive(self.sources[j], self.sources[j + 1])), self.end - 1)
            if not any(self.pos[j] in {"N-", "RP", "RD"} and self.case(j) == "N"
                       for j in range(right + 1, right_end + 1)):
                return "H", "replacement_of_negated_predicate_with_implied_subject", [negative, left[0], right]
        if (right is not None and left and self.parses[right][1:4] in {"FAI", "FMI", "FPI"}
                and len(left) == 1 and self.parses[left[0]][3] in {"I", "S"}
                and self.parses[left[0]][0] == self.parses[right][0] and self.parses[left[0]][5] == self.parses[right][5]
                and self.lemmas[negative - 1:negative + 1] == ["οὐ", "μή"]):
            return "H", "replacement_of_emphatic_future_negation", [negative - 1, negative, left[0], right]
        if self.pos[i + 1] == "P-" and negative + 2 < i and self.pos[negative + 1] == "P-":
            left_prep = negative + 1
            left_head, right_head = left_prep + 1, i + 2
            if (right_head < self.end and self.lemmas[left_prep] == self.lemmas[i + 1]
                    and self.pos[left_head] == self.pos[right_head] == "RP"
                    and self.case(left_head) == self.case(right_head)
                    and self.case(left_head) in governed_cases(self.lemmas[left_prep])):
                return "H", "replacement_of_negated_pronominal_phrase", [negative, left_prep, left_head, i + 1, right_head]
        if (self.pos[i - 1] in {"A-", "N-"} and self.pos[i - 1] == self.pos[i + 1]
                and self.case(i - 1) == self.case(i + 1) == "A" and left
                and any(self.parses[j][3] == "N" for j in range(left[-1] + 1, i - 1))
                and not any(self.pos[j] in {"C-", "RR", "RI"} for j in range(left[-1] + 1, i))):
            return "H", "replacement_of_negated_infinitival_object", [negative, left[-1], i - 1, i + 1]
        if (i + 3 < self.end and negative + 1 < i - 2 and self.parses[negative + 1][3] == "P"
                and self.pos[i - 2] == self.pos[i + 1] == "RA" and self.case(i - 2) == "A"
                and self.lemmas[i + 2] == "μή" and self.parses[i - 1][3] == self.parses[i + 3][3] == "P"
                and self.lemmas[i - 1] == self.lemmas[i + 3] and self.agrees(i - 2, i - 1)
                and self.agrees(i - 2, i + 1) and self.agrees(i + 1, i + 3)):
            return "H", "replacement_of_object_with_opposite_participial_polarity", [
                negative, negative + 1, i - 2, i - 1, i + 1, i + 2, i + 3]
        if left or right is not None:
            for left_phrase in self.left_members(i, negative + 1):
                for right_phrase in self.right_members(i + 1):
                    if (left_phrase[0] is None and right_phrase[0] is None
                            and self.matching_pair(left_phrase, right_phrase)
                            and self.case(left_phrase[2]) == "A"
                            and not any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"}
                                        for j in range(negative + 1, left_phrase[3][0]))):
                        return "H", "replacement_of_negated_articular_object", [negative, *left_phrase[3], *right_phrase[3]]
        return None

    def corrective_prepositional_pair(self, i):
        """Match a negated phrase to a replacement with the same government."""
        right = i + 1
        right_head = self.prepositional_complement(right, self.end)
        if right_head is None:
            return None
        previous = self.preceding_sentence(i, limit=19)
        if not previous or consecutive_sentence(self.rows[i - 1]):
            return None
        negatives = NEGATION | {"μηδέ", "οὐδέ"}
        negative = next((j for j in reversed(previous) if self.lemmas[j] in negatives), None)
        if negative is None:
            return None
        prep = next((j for j in reversed(previous) if self.pos[j] == "P-"
                     and self.lemmas[j] == self.lemmas[right]), None)
        if prep is None or prep <= negative and negative - prep > 5:
            return None
        left_head = self.prepositional_complement(prep, i)
        if (left_head is None or self.case(left_head) != self.case(right_head)
                or self.lemmas[left_head] == self.lemmas[right_head]):
            return None
        span = range(min(negative, prep), i)
        # A content marker can define the scope when it directly opens the negated frame.
        if any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ἀλλά", "μέν", "δέ"}
               and not (j == negative + 1 and self.lemmas[j] == "ὅτι" and j < prep)
               for j in span if j != negative):
            return None
        predicates = [j for j in span if is_finite(self.parses[j])]
        if len(predicates) > 1 or (prep < negative and not predicates):
            return None
        if not self.replacement_phrase_ends(right_head):
            return None
        if any(self.pos[j] in {"RI", "RR"} for j in span):
            return None
        return "H", "replacement_with_repeated_preposition", sorted({negative, prep, left_head,
                                                                     *predicates, right, right_head})

    def prepositional_complement(self, prep, stop):
        if prep >= stop or self.pos[prep] != "P-":
            return None
        cases = governed_cases(self.lemmas[prep])
        head = prep + 1
        if head >= stop or self.case(head) not in cases:
            return None
        if self.pos[head] == "RA" and head + 1 < stop:
            article = head
            head += 1
            if self.pos[head] == "A-" and head + 1 < stop and self.pos[head + 1] == "N-" and self.agrees(head, head + 1):
                head += 1
            if (self.pos[head] in {"N-", "A-", "RD"} or self.parses[head][3] == "P") and self.agrees(article, head):
                return head
            return None
        if self.pos[head] in {"N-", "RP", "RR"}:
            return head
        if self.pos[head] in {"A-", "RD", "RI"}:
            if self.lemmas[head] in PREPOSITIONAL_IDIOMS.get(self.lemmas[prep], {}):
                return head
            if head + 1 < stop and self.pos[head + 1] in {"RA", "N-"} and self.agrees(head, head + 1):
                return head + 1
        return None

    def replacement_phrase_ends(self, head):
        """Reject a new independent predicate after the replacement phrase."""
        for j in range(head + 1, min(self.end, head + 17)):
            if not consecutive(self.sources[j - 1], self.sources[j]):
                return True
            if self.pos[head] == "RR" or self.pos[j] == "RR":
                return True
            if self.lemmas[j] in {"καί", "δέ"}:
                return True
            if is_finite(self.parses[j]) or (self.parses[j][3] == "P" and self.case(j) == "N"):
                return False
        return self.end <= head + 17 and consecutive_sentence(self.rows[self.end - 1])

    def replacement_of_negated_purpose(self, i, negative, left):
        if self.lemmas[i + 1:i + 2] != ["ἵνα"]:
            return None
        first = next((j for j in range(negative + 1, i) if self.lemmas[j] == "ἵνα"), None)
        if first is None or len(left) not in {1, 2} or not first < left[-1] < i:
            return None
        if first != negative + 1 and (
                len(left) != 2 or left[0] >= first or self.lemmas[left[0]] not in {"ἔρχομαι", "ἀποστέλλω", "πέμπω"}):
            return None
        second = self.predicate(i + 1, limit=8, extra=POSTPOSITIVES)
        if (second is not None and self.parses[left[-1]][3] == self.parses[second][3] == "S"
                and self.parses[left[-1]][0] == self.parses[second][0]
                and self.parses[left[-1]][5] == self.parses[second][5]):
            return "H", "replacement_of_negated_purpose_clause", sorted({negative, first, i + 1, *left, second})
        return None

    def replacement_with_shared_purpose_marker(self, i):
        if self.lemmas[i + 1:i + 2] != ["ἵνα"]:
            return None
        second = self.predicate(i + 1, limit=11, extra=POSTPOSITIVES)
        if second is None or self.parses[second][3] not in {"S", "I"}:
            return None
        earlier = self.preceding_sentence(i, limit=26)
        first = next((j for j in reversed(earlier) if self.lemmas[j] == "ἵνα"), None)
        if first is None:
            return self.corrective_fulfillment_formula(i, second, earlier)
        before = next((j for j in reversed(self.finite) if first < j < i), None)
        if before is None or self.parses[before][3] != "S" or any(
            self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ἀλλά"} for j in range(first + 1, i)
        ):
            return None
        if first > 0 and self.lemmas[first - 1] in NEGATION:
            if self.parses[second][3] == "S":
                return "H", "negated_purpose_replaced_by_overt_purpose", [first - 1, first, before, i + 1, second]
        if first + 1 < before and self.lemmas[first + 1] in NEGATION:
            if self.parses[second][3] == "S" or self.parses[second][1:4] in {"FAI", "FMI", "FPI"}:
                return "H", "same_purpose_frame_with_reversed_polarity", [first, first + 1, before, i + 1, second]
        if first > 1 and self.lemmas[first - 2] in NEGATION:
            request = first - 1
            if (self.parses[second][3] == "S" and self.lemmas[request] in {"ἐρωτάω", "παρακαλέω", "εὔχομαι"}
                    and self.parses[request][3] == "I"):
                return "H", "purpose_clause_replaced_under_negated_request", [request - 1, request, first, before, i + 1, second]
        return None

    def corrective_fulfillment_formula(self, i, second, earlier):
        if self.lemmas[second] != "πληρόω" or self.parses[second][2:4] != "PS":
            return None
        written = next((j for j in range(i + 2, min(self.end, second + 9))
                        if self.lemmas[j] in {"γραφή", "λόγος"} and self.pos[j] == "N-" and self.case(j) == "N"), None)
        premise = next((j for j in reversed(earlier) if j in self.finite), None)
        negative = next((j for j in reversed(earlier) if self.lemmas[j] in NEGATION), None)
        if written is not None and negative is not None and premise is not None:
            return "H", "corrective_pivot_to_fulfillment_of_scripture", [negative, premise, i + 1, second, written]
        return None

    def corrective_elliptical_nominal(self, i):
        right = i + 1
        if right >= self.end or self.pos[right] != "RA" or self.case(right) not in {"N", "A", "D", "G"}:
            return None
        right_head = self.elliptical_contrast_head(right, self.end)
        if right_head is None or not self.replacement_phrase_ends(right_head):
            return None
        if self.pos[right_head] == "P-" and any(
            j > right_head and not any(self.pos[k] == "RR" for k in range(right_head + 1, j))
            for j in self.finite
        ):
            return None
        earlier = self.preceding_sentence(i, limit=23)
        negatives = NEGATION | {"μηκέτι", "οὐκέτι", "οὐχί", "μηδείς", "οὐδείς", "οὔτε", "οὐδέ", "μηδέ"}
        negative = next((j for j in reversed(earlier) if self.lemmas[j] in negatives), None)
        if negative is None:
            return None
        lower = max(earlier.start, negative - 7)
        scope = range(lower, i)
        matrix = [j for j in self.finite if j in scope]
        if len(matrix) > 1 or any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ἀλλά", "ὥστε"}
                                  for j in range(negative + 1, i)):
            return None
        for left in range(i - 1, lower - 1, -1):
            if self.case(left) != self.case(right) or left > lower and self.pos[left - 1] == "P-":
                continue
            left_head = self.elliptical_contrast_head(left, i)
            if left_head is None or (self.lemmas[left_head] == self.lemmas[right_head]
                                     and self.lemmas[left_head] != "ὁ"):
                continue
            if left < negative and (not matrix or not left < negative < matrix[0]):
                continue
            if not matrix and not (left == negative + 1 or self.lemmas[negative] in {"μηδείς", "οὐδείς", "οὔτε"}
                                   or left > negative and self.pos[left] == "RA"):
                continue
            if left > negative + 1 and self.pos[left - 1] == "RA" and self.agrees(left - 1, left):
                continue
            return "H", "replacement_of_nominal_with_shared_predicate", sorted({
                negative, *matrix, left, left_head, right, right_head})
        return None

    def elliptical_contrast_head(self, start, stop):
        if self.pos[start] in {"N-", "A-", "RP", "RD"}:
            return start
        if self.pos[start] != "RA":
            return None
        possessor = None
        for j in range(start + 1, min(stop, start + 7)):
            if not consecutive(self.sources[j - 1], self.sources[j]):
                break
            if self.pos[j] == "P-" and j == start + 1:
                return j if self.prepositional_complement(j, stop) is not None else None
            if self.pos[j] in {"C-", "RR"} or is_finite(self.parses[j]):
                break
            if j == start + 1 and self.case(j) == "G" and self.pos[j] in {"RA", "N-", "RP", "A-"}:
                possessor = j
            if ((self.pos[j] in {"N-", "A-", "RD"} or self.parses[j][3] == "P")
                    and self.agrees(start, j)):
                return j
        return possessor

    def scalar_correction_or_addition(self, i):
        if i + 2 >= self.end:
            return None
        earlier = self.preceding_sentence(i, limit=22)
        restrictive = next((j for j in reversed(earlier) if self.lemmas[j] in {"μόνος", "μόνον"}
                            and (self.sources[j]["word"] == "μόνον" or self.parses[j][4:7] == "NSM")), None)
        if restrictive is not None:
            negative = next((j for j in range(restrictive - 1, max(earlier.start - 1, restrictive - 12), -1)
                             if self.lemmas[j] in NEGATION), None)
            if (negative is not None and not any(self.lemmas[j] in {"ἀλλά", "ἵνα", "ἐάν", "εἰ"}
                                                 for j in range(negative + 1, i))):
                if self.lemmas[i + 1] == "καί":
                    return "C", "scalar_addition_with_overt_restrictive_and_kai", [negative, restrictive, i + 1, i + 2]
                if (self.lemmas[i + 1:i + 4] == ["νῦν", "πολύς", "μᾶλλον"]
                        and self.case(i + 2) == "D" and self.pos[i + 4:i + 5] == ["P-"]
                        and self.lemmas[i + 4] in self.lemmas[negative + 1:restrictive]):
                    return "C", "scalar_addition_with_matched_preposition_and_mallon", [negative, restrictive, i + 1, i + 3, i + 4]
                if (self.lemmas[i + 1] == "σχεδόν" and self.pos[restrictive + 1] == "N-"
                        and self.lemmas[i + 2] == "πᾶς" and self.case(i + 2) == self.case(restrictive + 1)):
                    return "C", "scalar_addition_with_explicit_widening_quantifier", [
                        negative, restrictive, restrictive + 1, i + 1, i + 2]
        if self.lemmas[i + 1] != "μᾶλλον":
            return None
        negative = next((j for j in reversed(earlier) if self.lemmas[j] in NEGATION | {"μηδείς", "οὐδείς"}), None)
        if negative is not None and (before := self.negated_state_or_command(negative, i)) is not None:
            reply = next((j for j in range(i + 2, min(self.end, i + 8)) if self.pos[j] == "V-"), None)
            if reply is not None:
                if self.parses[reply][3] == self.parses[before][3] in {"I", "D", "P"}:
                    return "H", "corrective_mallon_reverses_negated_predication", [negative, before, i + 1, reply]
            elif self.pos[i + 2] == "N-" and self.case(i + 2) == "N":
                return "H", "corrective_mallon_replaces_negated_description", [negative, before, i + 1, i + 2]
        return None

    def negated_state_or_command(self, negative, i):
        for j in range(negative + 1, i):
            if self.lemmas[j] in SUBORDINATE_MARKERS | {"ἀλλά", "εἰ"}:
                return None
            if self.pos[j] == "V-" and self.parses[j][3] in {"I", "D", "P"}:
                return j
        return None

    def corrective_conditional(self, i):
        condition = i + 1
        if condition >= self.end or self.lemmas[condition] not in {"ἐάν", "εἰ"}:
            return None
        premise = self.predicate(condition, limit=16, extra={"καί"})
        if premise is None:
            return None
        earlier = self.preceding_sentence(i, limit=26)
        if self.lemmas[condition] == "ἐάν" and self.parses[premise][3] == "S":
            denial = next((j for j in range(i - 1, max(-1, i - 8), -1) if self.lemmas[j] == "οὐχί"), None)
            if denial is not None and any(
                self.lemmas[j] == "λέγω" and self.parses[j][:6] == "1PAI-S" or self.case(j) == "V"
                for j in range(denial + 1, i)
            ):
                consequence = next((j for j in self.finite if premise < j <= premise + 15
                                    and self.parses[j][1] == "F" and self.parses[j][3] == "I"), None)
                if consequence is not None:
                    return "H", "explicit_denial_then_corrective_condition", [denial, condition, premise, consequence]
            negative = next((j for j in reversed(earlier) if self.lemmas[j] in NEGATION
                             and self.parses[j + 1][3] == "I"), None)
            if negative is not None:
                affirmed = next((j for j in self.finite if premise < j <= premise + 16
                                 and self.lemmas[j] == self.lemmas[negative + 1]
                                 and self.parses[j][:6] == self.parses[negative + 1][:6]), None)
                if affirmed is not None:
                    return "H", "conditional_correction_repeats_negated_predicate", [negative, negative + 1, condition, premise, affirmed]
        if self.lemmas[condition] == "εἰ":
            repeated = next((j for j in self.finite if j in earlier and self.lemmas[j] == self.lemmas[premise]
                             and self.parses[j][:6] == self.parses[premise][:6]), None)
            former = next((j for j in reversed(earlier) if self.lemmas[j] in {"εἰ", "ἐάν"}), None)
            if repeated is not None and former is not None and former < repeated:
                return "H", "conditional_contrast_repeating_same_predication", [former, repeated, condition, premise]
        return None

    def corrective_answer_to_concession(self, i):
        earlier = self.preceding_sentence(i, limit=25)
        concession = next((j for j in reversed(earlier) if self.lemmas[j:j + 2] == ["εἰ", "καί"]
                           or self.lemmas[j:j + 3] == ["εἰ", "γάρ", "καί"]), None)
        if concession is None or any(self.lemmas[j] == "ἀλλά" for j in range(concession + 2, i)):
            return None
        conceding = concession + (2 if self.lemmas[concession + 1] == "γάρ" else 1)
        first = self.predicate(conceding, limit=min(15, i - conceding), extra=POSTPOSITIVES)
        second = self.predicate(i, limit=12, extra=POSTPOSITIVES)
        if (first is None or second is None or self.parses[first][3] != "I" or self.parses[second][3] != "I"
                or any(first < j < i for j in self.finite)
                or not comma_boundary(self.sources[i - 1], self.sources[i])):
            return None
        if (self.parses[first][:1] == self.parses[second][:1] and self.parses[first][5] == self.parses[second][5]
                and not any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"} for j in range(first + 1, i))):
            return "H", "corrective_main_clause_answers_explicit_concession", [concession, conceding, first, second]
        return None

    def correction_with_switched_roles(self, i):
        if i + 2 >= self.end or self.pos[i + 1] != "RP" or self.case(i + 1) != "N":
            return None
        second = self.predicate(i, limit=10)
        if second is None or self.parses[second][3] != "I":
            return None
        earlier = self.preceding_sentence(i, limit=29)
        if not earlier:
            return None
        first_subject = next((j for j in reversed(earlier) if self.pos[j] == "RP" and self.case(j) == "N"), None)
        if first_subject is not None:
            first = next((j for j in self.finite if first_subject < j < i and self.lemmas[j] == self.lemmas[second]), None)
            if (first is not None and self.parses[first][3] == "I"
                    and self.parses[first][0] != self.parses[second][0]
                    and self.parses[first][5] == self.parses[first_subject][5]
                    and self.parses[second][5] == self.parses[i + 1][5]
                    and first_subject > earlier.start and self.lemmas[first_subject - 1] in NEGATION):
                object_before = next((j for j in range(first_subject + 1, i)
                                      if self.pos[j] == "RP" and self.case(j) == "A"
                                      and self.lemmas[j] == self.lemmas[i + 1]), None)
                object_after = next((j for j in range(i + 2, min(self.end, second + 4))
                                     if self.pos[j] == "RP" and self.case(j) == "A"
                                     and self.lemmas[j] == self.lemmas[first_subject]), None)
                if object_before is not None and object_after is not None:
                    return "H", "corrective_clauses_reverse_explicit_participant_roles", sorted([
                        first_subject - 1, first_subject, object_before, first, i + 1, second, object_after])
        if self.lemmas[i + 1] == "σύ":
            earlier_verbs = {self.lemmas[j]: j for j in earlier if self.parses[j][:6] in {"2PPI-P", "2PMI-P"}}
            after = [j for j in self.finite if second <= j <= second + 5 and self.parses[j][:6] == "2PAI-P"
                     and self.lemmas[j] in earlier_verbs]
            if len(after) >= 2 and self.lemmas[after[0]] != self.lemmas[after[1]]:
                return "H", "corrective_clauses_switch_passive_to_active_in_two_verbs", sorted([
                    *(earlier_verbs[self.lemmas[j]] for j in after), i + 1, *after])
        return None

    def corrective_direction_after_denial(self, i):
        if i < 2 or self.lemmas[i - 2:i] != ["οὐ", "οὕτω(ς)"]:
            return None
        command = self.predicate(i, limit=12)
        if command is not None and self.parses[command][3] == "D":
            return "H", "directive_replaces_explicitly_denied_pattern", [i - 2, i - 1, command]
        return None

    def explicit_correction_of_scope(self, i):
        if i < 2 or i + 1 >= self.end:
            return None
        earlier = self.preceding_sentence(i, limit=25)
        if self.lemmas[i + 1] == "ὅτι":
            opening = next((j for j in reversed(earlier) if self.lemmas[j] == "ὅτι" and j > earlier.start
                            and self.lemmas[j - 1] in NEGATION), None)
            if opening is not None:
                first = self.predicate(opening, limit=min(i - opening, 15), extra=POSTPOSITIVES)
                second = self.predicate(i + 1, limit=12, extra=POSTPOSITIVES)
                if first is not None and second is not None and self.parses[first][3] == self.parses[second][3] == "I":
                    return "H", "correction_replaces_negated_hoti_clause", [opening - 1, opening, first, i + 1, second]
        if (self.pos[i - 1] == self.pos[i + 1] == "D-" and self.lemmas[i - 2] in NEGATION | {"μηδέ", "οὐδέ"}
                and all(self.lemmas[j].endswith(("ως", "ῶς", "ώς")) for j in (i - 1, i + 1))):
            controller = next((j for j in reversed(earlier) if j < i - 2 and self.pos[j] == "V-"), None)
            if controller is not None:
                return "H", "correction_replaces_negated_manner_adverb", [controller, i - 2, i - 1, i + 1]
        if (self.lemmas[i + 1:i + 3] == ["οὐχί", "πᾶς"] and self.case(i + 2) == "N"
                and self.lemmas[i - 1] == "εἰμί" and self.parses[i - 1][:6] == "2PAI-P"):
            described = next((j for j in reversed(earlier) if j < i - 1 and self.pos[j] == "A-"
                              and self.parses[j][4:6] == "NP"), None)
            if described is not None:
                return "H", "correction_limits_scope_of_plural_predication", [described, i - 1, i + 1, i + 2]
        if self.lemmas[i + 1] == "νῦν":
            directive = self.predicate(i + 1, limit=10)
            if directive is not None and self.parses[directive][3] == "D":
                prior = self.discourse_terms(range(max(0, i - PASSAGE_HISTORY), i))
                term = next((j for j in range(i + 2, directive) if self.pos[j] == "N-"
                             and self.lemmas[j] in prior), None)
                former = next((j for j in range(i - 1, max(-1, i - PASSAGE_HISTORY), -1)
                               if self.lemmas[j] in {"τότε", "ὅτε"}), None)
                if term is not None and former is not None and former < prior[self.lemmas[term]]:
                    return "H", "contrastive_now_reverses_prior_instructions_on_same_topic", [
                        former, prior[self.lemmas[term]], i + 1, term, directive]
        if self.lemmas[i + 1] == "χωρίς" and i + 2 < self.end and self.parses[i + 2][3] == "P":
            earlier_prep = next((j for j in reversed(earlier) if self.lemmas[j] == "μετά" and j > earlier.start
                                 and self.lemmas[j - 1] in NEGATION), None)
            if (earlier_prep is not None and self.parses[i - 1][3] == "P" and self.agrees(i - 1, i + 2)
                    and self.prepositional_complement(earlier_prep, i - 1) is not None):
                return "H", "separation_replaces_explicitly_negated_accompaniment", [
                    earlier_prep - 1, earlier_prep, i - 1, i + 1, i + 2]
        if self.lemmas[i + 1] == "ἔξω":
            stay = self.predicate(i + 1, limit=9)
            entry = next((j for j in reversed(earlier) if self.lemmas[j] == "εἰσέρχομαι" and self.parses[j][3] == "N"), None)
            if stay is not None and self.lemmas[stay] == "εἰμί" and entry is not None:
                negative = next((j for j in reversed(earlier) if j < entry and self.lemmas[j] in NEGATION | {"μηκέτι", "οὐκέτι"}), None)
                if negative is not None and "εἰς" in self.lemmas[negative + 1:entry]:
                    return "H", "outside_location_contrasts_with_denied_entry", [negative, entry, i + 1, stay]
        return None

    def contrasted_time_of_same_predicate(self, i, start):
        if i != start or not start or self.lemmas[i + 1:i + 3] not in (["νῦν", "οὐκέτι"], ["νυνί", "οὐκέτι"]):
            return None
        now = self.predicate(i, limit=9, extra=POSTPOSITIVES)
        if now is None or self.parses[now][1:4] != "PAI":
            return None
        earlier = next((j for j in reversed(self.prior_clause(start)) if j in self.finite
                        and self.lemmas[j] == self.lemmas[now] and self.parses[j][1] in "AIYX"
                        and self.parses[j][0] == self.parses[now][0] and self.parses[j][5] == self.parses[now][5]
                        and self.parses[j][3] == "I"), None)
        if earlier is not None:
            return "H", "contrast_between_past_and_current_predication", [earlier, i + 1, i + 2, now]
        return None

    def matched_corrective_comparison(self, adversative):
        if self.lemmas[adversative:adversative + 2] != ["ἀλλά", "ὡς"]:
            return None
        second = adversative + 1
        first = next((j for j in range(adversative - 2, max(-1, adversative - 12), -1)
                      if self.lemmas[j] == "ὡς"), None)
        if first is None or first == 0 or second + 1 >= self.end:
            return None
        negative = next((j for j in range(first - 1, max(-1, first - 9), -1)
                         if self.lemmas[j] in NEGATION
                         and self.left_start(j) == self.left_start(first)
                         and self.comparative_scope_follows_negation(j, first)), None)
        if negative is None or any(self.lemmas[j] in {"ἀλλά", "ὡς"} for j in range(first + 1, adversative)):
            return None
        left_head, right_head = first + 1, second + 1
        if self.pos[left_head] == self.pos[right_head] == "P-":
            parallel = self.lemmas[left_head] == self.lemmas[right_head] and right_head + 1 < self.end
            if parallel:
                return negative, first, second, [left_head, left_head + 1, right_head, right_head + 1]
        if (self.pos[left_head] in {"A-", "N-", "RP"} and self.pos[right_head] in {"A-", "N-", "RP"}
                and self.case(left_head) == self.case(right_head) and self.case(left_head) in {"N", "A", "D"}):
            return negative, first, second, [left_head, right_head]
        return None

    def comparative_scope_follows_negation(self, negative, first):
        if not any(k in self.finite or self.lemmas[k] in {"ὡς", "ἀλλά", "ὅτι"}
                   for k in range(negative + 1, first)):
            return True
        # A negated modal can govern both comparisons through one infinitive.
        return (first == negative + 4 and self.lemmas[negative + 1] == "δύναμαι"
                and self.parses[negative + 1][3] == "I"
                and self.lemmas[negative + 2] in SPEECH_VERBS | {"λαλέω"}
                and self.parses[negative + 2][3] == "N"
                and self.pos[first - 1] == "RP" and self.case(first - 1) == "D" and self.case(first + 1) == "D")

    def correction_replacing_comparison(self, i):
        if (match := self.matched_corrective_comparison(i)) is not None:
            negative, first, second, heads = match
            return "H", "replacement_of_explicit_comparison", sorted([negative, first, second, *heads])
        return None

    def correction_after_explicit_rejection(self, i):
        if (i >= 3 and self.lemmas[i - 2:i] == ["μή", "γίνομαι"]
                and self.parses[i - 1][3] == "O" and self.pos[i + 1:i + 2] in (["RA"], ["N-"], ["V-"])
                and self.sources[i - 3]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            return "H", "correction_after_explicit_rejection", [i - 3, i - 2, i - 1, i + 1]
        if (i + 2 >= self.end or self.pos[i + 1] != "RI" or self.lemmas[i + 1] != "τίς"
                or self.parses[i + 2][:4] != "2AAI"
                or not any(self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
                           for j in range(i + 2, min(self.end, i + 8)))):
            return None
        echoed = next((j for j in range(i - 2, max(-1, i - 34), -1)
                       if self.pos[j] == "RI" and self.lemmas[j:j + 2] == self.lemmas[i + 1:i + 3]
                       and self.parses[j + 1][:6] == self.parses[i + 2][:6]), None)
        if echoed is not None and self.across_passage_break(i, echoed):
            return "H", "correction_with_repeated_rhetorical_question", [echoed, echoed + 1, i + 1, i + 2]
        return None

    def corrected_analogy(self, i, previous):
        if self.lemmas[i + 1:i + 3] != ["οὐ", "ὡς"]:
            return None
        model = next((j for j in reversed(previous) if self.lemmas[j] == "τύπος"), None)
        match = next((j for j in range(i + 3, min(self.end, i + 12))
                      if self.lemmas[j] in CORRELATIVE_MANNER), None)
        if model is not None and match is not None and self.across_passage_break(i, model):
            return "H", "explicit_correction_of_preceding_analogy", [model, i + 1, i + 2, match]
        return None

    def inferential_passage(self, i, start, paragraph):
        if not start or not 0 < i - start <= 4:
            return None
        left = self.prior_clause(start)
        if not consecutive_sentence(self.rows[start - 1]) or self.lemmas[start] in SUBORDINATE_MARKERS | {"εἰ", "ὡς"}:
            return None
        premise = next((j for j in reversed(left) if j in self.finite and self.parses[j][3] == "I"), None)
        if premise is None or not self.across_passage_break(i, premise):
            return None
        # An overt reference to the preceding words licenses the ensuing response.
        quote = self.reported_words_response(i, start)
        if quote is not None:
            return quote
        directive = start if is_finite(self.parses[start]) else self.predicate(i, limit=12, extra=POSTPOSITIVES)
        if (directive is not None and self.parses[directive][3] == "D" and
                self.lemmas[premise] not in SPEECH_VERBS and self.lemmas[directive] not in SPEECH_VERBS
                and not self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
                and (anaphor := next((j for j in range(start, min(self.end, start + 8))
                                     if self.lemmas[j] == "οὗτος" and self.pos[j] == "RD"
                                     and self.case(j) in {"A", "G", "D"}), None)) is not None):
            return "H", "inference_with_explicit_anaphoric_directive", [premise, directive, anaphor]
        if (paragraph == start and self.lemmas[start:i] == ["πᾶς"]
                and (generations := next((j for j in range(i + 1, min(self.end, i + 5))
                                          if self.lemmas[j] == "γενεά"), None)) is not None
                and (number := next((j for j in range(generations + 1, min(self.end, i + 16))
                                     if self.lemmas[j] == "δεκατέσσαρες"), None)) is not None
                and (genealogy := next((j for j in reversed(left) if self.lemmas[j] == "γεννάω"), None)) is not None):
            return "H", "summary_of_genealogical_sequence", [genealogy, start, generations, number]
        return None

    def reported_words_response(self, i, start):
        hearing = next((j for j in range(i + 1, min(self.end, i + 10))
                        if self.lemmas[j] == "ἀκούω" and self.parses[j][3] == "P"), None)
        if hearing is None:
            return None
        words = next((j for j in range(hearing + 1, min(self.end, hearing + 6))
                      if self.lemmas[j:j + 2] == ["λόγος", "οὗτος"] and self.agrees(j, j + 1)), None)
        verb = next((j for j in self.finite if hearing < j <= hearing + 14), None)
        if (words is not None and verb is not None and words + 1 < verb
                and self.parses[verb][3] == "I"
                and not any(self.lemmas[j] in SUBORDINATE_MARKERS for j in range(start, verb))):
            intro = next((j for j in range(start - 2, max(-1, start - 57), -1)
                          if self.lemmas[j] in SPEECH_VERBS and self.parses[j][3] == "P"
                          and self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("·")), None)
            if intro is not None and self.across_passage_break(i, intro):
                quoted = next((j for j in self.finite if intro < j < start), None)
                if quoted is not None:
                    return "H", "response_to_explicitly_recalled_speech", [intro, quoted, hearing, words, words + 1, verb]
        return None

    def marked_inference(self, i, start):
        if not start or not 0 < i - start <= 3 or not consecutive_sentence(self.rows[start - 1]):
            return None
        resumed = self.inference_with_recalled_event(i, start) or self.inference_with_temporal_reprise(i, start)
        if resumed is not None:
            return resumed
        if i == start + 1 and self.lemmas[start] == "ὡς":
            application = self.comparison_applying_prior_reception(start)
            if application is not None and self.across_passage_break(i, *application[2]):
                return "H", "inference_applying_prior_reception", [start, *application[2]]
        previous = self.preceding_sentence(start)
        premise = next((j for j in reversed(previous) if j in self.finite and self.parses[j][3] == "I"), None)
        if premise is None or not self.across_passage_break(i, premise):
            return None
        if (response := self.inference_from_recalled_utterance(i, start, previous)) is not None:
            return response
        if i == start + 1 and self.lemmas[start] in CORRELATIVE_MANNER:
            return self.inference_with_analogical_application(i, start, premise)
        if (obligation := self.inference_with_explicit_obligation(i, start, premise)) is not None:
            return obligation
        if (directive := self.inference_repeating_second_person_predicate(i, start, previous)) is not None:
            return directive
        exhortation = self.inferential_exhortation_with_repeated_term(i, start, previous, premise)
        if exhortation is not None:
            return exhortation
        if self.lemmas[start:i] == ["ἄρα"]:
            conclusion = next((j for j in self.finite if i < j <= i + 19), None)
            if conclusion is not None and self.lemmas[i + 1] == "ὡς":
                frame = conclusion
                conclusion = next((j for j in self.finite if frame < j <= i + 19
                                   and self.parses[j][3] in {"D", "I", "S"}
                                   and any(comma_boundary(self.sources[k - 1], self.sources[k])
                                           for k in range(frame + 1, j + 1))), None)
            if conclusion is not None:
                repeated = self.repeated_terms_in_summary(i, start)
                return "H", "inference_with_explicit_ara", sorted({*(repeated or [premise]), start, conclusion})
            match = next((j for j in range(i + 1, min(self.end, i + 19))
                          if self.lemmas[j] in CORRELATIVE_MANNER | {"ἀλλά"}), None)
            if match is not None and self.lemmas[i + 1] in {"ὡς", "οὐ"}:
                return "H", "inference_with_explicit_ara_and_elliptical_conclusion", [premise, start, i + 1, match]
        if self.lemmas[start:i] == ["διά", "οὗτος"]:
            return self.inference_with_causal_anaphor(i, start, premise)
        if self.lemmas[start:i] == ["νῦν"]:
            directive = self.predicate(i, limit=10, extra=POSTPOSITIVES)
            if directive is not None and self.parses[directive][3] == "D":
                return "H", "inference_with_nun_and_directive", [premise, start, directive]
        if (self.pos[start] == "RI" and self.lemmas[start] == "τίς" and self.case(start) == "A"
                and i + 1 < self.end and self.lemmas[i + 1] == "λέγω"
                and self.parses[i + 1][:6] == "1FAI-P"
                and any(self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
                        for j in range(i + 1, min(self.end, i + 15)))):
            return "H", "inference_with_rhetorical_deliberation", [premise, start, i + 1]
        if (question := self.inference_from_repeated_topic_in_question(i, start, previous, premise)) is not None:
            return question
        return self.inference_repeating_event(i, start)

    def conditional_discourse_relation(self, i, start):
        """Resolve a postpositive in a condition with an overt argumentative link."""
        condition = i - 2 if i >= 2 and self.lemmas[i - 1] == "μέν" else i - 1
        if not start or self.lemmas[condition] not in {"εἰ", "ἐάν"}:
            return None
        if start != condition and not (start == condition - 1 and self.pos[start] == "RR"):
            return None
        previous = self.preceding_sentence(start, limit=42)
        if not previous:
            return None
        split = self.conditional_consequence(i, condition)
        if split is None:
            return None
        boundary, frame, consequence = split
        comparison = self.lemmas[boundary:boundary + 2]
        if comparison in (["πόσος", "μᾶλλον"], ["πολύς", "μᾶλλον"]) and self.case(boundary) == "D":
            if self.lemmas[i] == "γάρ" or consequence is not None:
                code = "S" if self.lemmas[i] == "γάρ" else "H"
                return code, "conditional_a_fortiori_argument", sorted({
                    start - 1, condition, *(j for j in (frame, consequence) if j is not None), boundary, boundary + 1})
        if self.lemmas[i] == "γάρ":
            if (self.lemmas[boundary] == "ἄρα" and consequence is not None
                    and any(self.lemmas[j] in NEGATION for j in previous)):
                return "S", "conditional_reductio_supporting_preceding_denial", [
                    start - 1, condition, boundary, consequence]
            return self.support_with_conditional_contrast(i, condition, boundary, previous, frame, consequence)
        if frame is None or consequence is None:
            return None
        if (recalled := self.conditional_with_repeated_premise(start, i, previous, frame, boundary, consequence)) is not None:
            return "H", "conditional_conclusion_reprising_preceding_argument", sorted({
                *recalled, condition, frame, boundary, consequence})
        return None

    def conditional_consequence(self, i, condition):
        for boundary in range(i + 2, min(self.end, i + 24)):
            if consecutive_sentence(self.rows[boundary - 1]):
                return None
            if not comma_boundary(self.sources[boundary - 1], self.sources[boundary]):
                continue
            frame = next((j for j in reversed(self.finite) if i < j < boundary), None)
            consequence = self.predicate(boundary - 1, limit=13, extra={"καί", "ἄρα", "οὐδέ"})
            if consequence is not None and self.parses[consequence][3] == "S" and self.lemmas[condition] == "ἐάν":
                continue
            return boundary, frame, consequence
        return None

    def support_with_conditional_contrast(self, i, condition, boundary, previous, frame, consequence):
        earlier = self.support_term_witnesses(previous)
        if frame is None and self.lemmas[boundary] == "οὐκέτι":
            if (self.lemmas[i + 1:i + 2] == ["ἐκ"]
                    and self.lemmas[boundary + 1:boundary + 2] == ["ἐκ"]
                    and boundary + 2 < self.end):
                first, second = i + 2, boundary + 2
                if all(self.pos[j] == "N-" and self.case(j) == "G" for j in (first, second)):
                    keys = [SUPPORT_TERM_KEYS.get(self.lemmas[j], self.lemmas[j]) for j in (first, second)]
                    if all(key in earlier for key in keys):
                        return "S", "elliptical_condition_explains_preceding_contrast", sorted({
                            earlier[keys[0]], earlier[keys[1]], condition, first, boundary, second})
        if frame is None or consequence is None:
            return None
        if (self.lemmas[previous.stop - 2:previous.stop] == ["μή", "γίνομαι"]
                and self.parses[previous.stop - 1][3] == "O" and self.lemmas[consequence] in {"συνίστημι", "συνιστάνω"}
                and self.parses[consequence][:6] == "1PAI-S"
                and "ἐμαυτοῦ" in self.lemmas[boundary:consequence]):
            return "S", "conditional_counterexample_explains_explicit_rebuttal", [previous.stop - 1, condition, frame, consequence]
        if self.lemmas[condition] == "ἐάν" and self.lemmas[boundary] == "οὐχί":
            hazard = next((j for j in previous if self.lemmas[j] == "πρόσκομμα"), None)
            example = next((j for j in range(boundary + 1, consequence) if self.lemmas[j] == "ἀσθενής"), None)
            if hazard is not None and example is not None and SUPPORT_TERM_KEYS["ἀσθενής"] in earlier:
                return "S", "conditional_example_explains_preceding_warning", [
                    hazard, earlier[SUPPORT_TERM_KEYS["ἀσθενής"]], condition, frame, example, consequence]
        return None

    def inference_enacting_preceding_words(self, i, start):
        if not start or not 0 < i - start <= 3:
            return None
        previous = self.preceding_sentence(start, limit=37)
        actions = range(start, min(self.end, i + 15))
        event = next((j for j in actions if self.pos[j] == "V-" and self.parses[j][3] == "I"
                      and self.lemmas[j] not in {"εἰμί", "γίνομαι"}), None)
        if event is None:
            return None
        participles = [j for j in range(start, event) if self.parses[j][3:6] == "PN" + self.parses[event][5]]
        for described in [event, *participles]:
            if self.lemmas[described] in SPEECH_VERBS | {"λέγω", "ποιέω", "ἔχω", "οἶδα"}:
                continue
            directive = next((j for j in reversed(previous) if self.lemmas[j] == self.lemmas[described]
                              and self.parses[j][3] == "D" and self.parses[j][5] == self.parses[event][5]), None)
            if directive is not None:
                return "H", "narrative_enacts_verb_from_preceding_directive", sorted({directive, described, event})
        future = {self.lemmas[j]: j for j in previous if self.parses[j][1] == "F" and self.parses[j][3] == "I"}
        if self.lemmas[event] in future and any(self.lemmas[j] in future and self.lemmas[j] != self.lemmas[event]
                                               for j in participles):
            earlier_events = [future[self.lemmas[j]] for j in participles if self.lemmas[j] in future]
            current_events = [j for j in participles if self.lemmas[j] in future]
            return "H", "narrative_enacts_two_previously_announced_verbs", sorted({
                *earlier_events, *current_events, future[self.lemmas[event]], event})
        return self.inference_with_repeated_destination(i, start, previous, event)

    def inference_with_repeated_destination(self, i, start, previous, event):
        if self.lemmas[event] not in {"ἄγω", "ἀπάγω", "πορεύομαι", "κατέρχομαι", "ἔρχομαι"}:
            return None
        earlier = next((j for j in reversed(previous) if self.parses[j][3] == "D"
                        and self.lemmas[j] in {"ἄγω", "ἀπάγω", "πορεύομαι", "κατέρχομαι", "ἔρχομαι"}), None)
        if earlier is None:
            return None
        for j in range(earlier + 1, previous.stop - 1):
            if self.lemmas[j] not in {"εἰς", "πρός"}:
                continue
            head = self.prepositional_complement(j, previous.stop)
            if head is None or self.pos[head] != "N-":
                continue
            for right in range(max(event + 1, i + 1), min(self.end, event + 9)):
                if self.lemmas[right] != self.lemmas[j]:
                    continue
                destination = self.prepositional_complement(right, self.end)
                if destination is not None and self.lemmas[destination] == self.lemmas[head]:
                    return "H", "motion_enacts_directive_to_same_destination", [earlier, j, head, event, right, destination]
        return None

    def inference_with_explicit_judgment(self, i, start):
        if (not start or i != start + 1 or self.lemmas[start] != "παιδεύω"
                or self.parses[start][3:5] != "PN"):
            return None
        release = self.predicate(i, limit=6)
        if release is None or self.lemmas[release] != "ἀπολύω" or self.parses[release][1:4] != "FAI":
            return None
        earlier = self.preceding_sentence(start)
        for j in earlier:
            if (self.lemmas[j:j + 3] in (["οὐδείς", "ἄξιος", "θάνατος"], ["οὐδείς", "αἴτιος", "θάνατος"])
                    and self.pos[j + 2] == "N-" and self.case(j + 2) == "G"):
                return "H", "release_follows_explicit_finding_about_death_penalty", [j, j + 1, j + 2, start, release]
        return None

    def inference_resuming_temporal_event(self, i, start):
        if not start or i != start + 1 or self.lemmas[start] not in {"ὅτε", "ὡς", "ἐπεί"}:
            return None
        frame = self.predicate(i, limit=9)
        if frame is None or self.parses[frame][3] != "I":
            return None
        matrix = self.temporal_inference_matrix(frame)
        if matrix is None:
            return None
        recent = range(max(0, start - PASSAGE_HISTORY), start)
        earlier = self.preceding_sentence(start, limit=35)
        terms = self.discourse_terms(range(frame + 1, matrix))
        repeated = next((j for j in reversed(recent) if self.lemmas[j] == self.lemmas[frame]
                         and self.pos[j] == "V-" and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS), None)
        if repeated is not None:
            nearby = self.discourse_terms(range(max(recent.start, repeated - 6), min(start, repeated + 8)))
            shared = {key for key in terms.keys() & nearby.keys() if self.pos[terms[key]] == "N-"}
            if shared:
                return "H", "temporal_reprise_repeats_predicate_and_participant", sorted({
                    repeated, start, frame, matrix, *(terms[key] for key in shared), *(nearby[key] for key in shared)})
            if (self.parses[repeated][3:5] == "PN" and earlier.start <= repeated
                    and self.parses[repeated][5] == self.parses[frame][5]
                    and self.parses[frame][:4] in {"3IAI", "3IMI", "3IPI"}):
                return "H", "temporal_reprise_turns_prior_participle_into_main_frame", [repeated, start, frame, matrix]
        if self.lemmas[frame] == "λαμβάνω":
            offered = next((j for j in reversed(earlier) if self.lemmas[j] in {"προσφέρω", "προσάγω", "δίδωμι"}
                            and self.parses[j][3] == "I"), None)
            if offered is not None:
                earlier_terms = self.discourse_terms(earlier)
                if shared := terms.keys() & earlier_terms.keys():
                    return "H", "temporal_reprise_from_offering_to_receipt", sorted({
                        offered, start, frame, matrix, *(earlier_terms[key] for key in shared), *(terms[key] for key in shared)})
        if self.lemmas[frame] == "ὁράω" and self.lemmas[matrix] in {"κράζω", "κραυγάζω", "ἀνακράζω"}:
            presentative = next((j for j in earlier if self.lemmas[j] == "ἰδού"), None)
            if presentative is not None and self.lemmas[frame + 1:frame + 2] == ["αὐτός"]:
                return "H", "response_follows_explicit_presentation_and_perception", [presentative, start, frame, matrix]
        if self.lemmas[start] == "ἐπεί":
            previous_terms = self.discourse_terms(earlier)
            subject = next((j for j in range(i + 1, frame) if self.pos[j] == "N-" and self.case(j) == "N"
                            and self.lemmas[j] in previous_terms), None)
            if subject is not None and self.lemmas[matrix - 2:matrix] == ["αὐτός", "παραπλησίως"]:
                return "H", "causal_frame_repeats_subject_and_applies_analogy", [
                    previous_terms[self.lemmas[subject]], start, subject, frame, matrix - 1, matrix]
        return None

    def temporal_inference_matrix(self, frame):
        for boundary in range(frame + 1, min(self.end, frame + 26)):
            if consecutive_sentence(self.rows[boundary - 1]):
                return None
            if not comma_boundary(self.sources[boundary - 1], self.sources[boundary]):
                continue
            matrix = self.predicate(boundary - 1, limit=8, extra={"καί", "δέ", "μέν"})
            if matrix is not None and self.parses[matrix][3] == "I":
                return matrix
        return self.predicate(frame, limit=11)

    def inference_with_repeated_prohibition(self, i, start):
        if not start or self.lemmas[start:i] not in (["μή"], ["μηκέτι"]):
            return None
        command = self.predicate(i, limit=8)
        if command is None or self.parses[command][3] not in {"D", "S"}:
            return None
        if self.parses[command][3] == "S" and self.parses[command][0] not in {"1", "2"}:
            return None
        previous = self.preceding_sentence(start, limit=44)
        noun = next((j for j in range(command + 1, min(self.end, command + 6))
                     if self.pos[j] == "N-" and self.case(j) == "N"), None)
        if self.parses[command][:4] in {"3PAD", "3PMD"} and noun is not None:
            echo = next((j for j in reversed(previous) if self.lemmas[j] == self.lemmas[noun]
                         and self.pos[j] == "N-"), None)
            if echo is not None:
                return "H", "prohibition_applies_preceding_statement_to_same_topic", [echo, start, command, noun]
        if self.lemmas[command] not in GENERAL_DISCOURSE_TERMS:
            recalled = next((j for j in range(start - 1, max(-1, start - PASSAGE_HISTORY), -1)
                             if self.lemmas[j] == self.lemmas[command] and self.pos[j] == "V-"
                             and self.parses[j][0] in {"1", "2"} and self.parses[j][3] in {"D", "I", "S"}
                             and self.parses[j][5] == self.parses[command][5]), None)
            if recalled is not None:
                return "H", "prohibition_reprises_preceding_verb", [recalled, start, command]
        correction = next((j for j in range(command + 1, min(self.end, command + 15))
                           if self.lemmas[j] == "ἀλλά"), None)
        if correction is not None:
            positive = self.predicate(correction, limit=7)
            preceding = self.discourse_terms(previous)
            if (positive is not None and self.parses[positive][3] == "D"
                    and self.parses[positive][0] == self.parses[command][0] and self.parses[positive][5] == self.parses[command][5]):
                term = next((j for j in range(positive + 1, min(self.end, positive + 10))
                             if self.pos[j] == "N-" and self.lemmas[j] in preceding
                             and j > 0 and self.lemmas[j - 1:j] == ["κατά"]), None)
                if term is not None:
                    return "H", "negated_and_positive_directives_apply_preceding_ground", [
                        preceding[self.lemmas[term]], start, command, correction, positive, term]
        return None

    def inference_with_overt_participial_premise(self, i, start):
        if not start or i != start + 1 or i + 2 >= self.end:
            return None
        earliest = max(0, start - 135)
        before = self.support_term_witnesses(range(earliest, start))
        if (self.parses[start][3:6] == "PNP" and self.lemmas[i + 1:i + 3] == ["ἐκ", "πίστις"]):
            explanation = SUPPORT_TERM_KEYS.get(self.lemmas[start])
            belief = SUPPORT_TERM_KEYS["πίστις"]
            main = self.predicate(i, limit=10)
            if explanation in before and belief in before and main is not None and self.parses[main][0] == "1":
                return "H", "participial_inference_reprises_justification_and_faith", sorted({
                    before[explanation], before[belief], start, i + 2, main})
        if (self.pos[start] == "N-" and self.parses[i + 1][3:5] == "PG" and self.agrees(start, i + 1)
                and self.pos[i + 2] == "N-" and self.case(i + 2) == "D"):
            event = i + 1
            earlier = next((j for j in reversed(self.finite) if earliest <= j < start and self.lemmas[j] == self.lemmas[event]
                            and self.parses[j][1] == self.parses[event][1] and self.parses[j][3] == "I"), None)
            main = next((j for j in self.finite if i + 2 < j < i + 12 and self.parses[j][:6] in {"2PAD-P", "2AAD-P", "2AMD-P"}), None)
            if (earlier is not None and main is not None
                    and self.lemmas[start] in self.lemmas[max(earliest, earlier - 6):earlier]):
                material = next((j for j in range(earlier + 1, min(start, earlier + 17))
                                 if self.lemmas[j] == self.lemmas[i + 2]
                                 and self.sources[j]["reference"] == self.sources[earlier]["reference"]), None)
                if material is not None:
                    return "H", "genitive_absolute_reprises_prior_event_as_exhortation_ground", [
                        earlier, material, start, event, i + 2, main]
        return None

    def inference_with_vigilance_directive(self, i, start):
        if (not start or i != start + 1 or self.lemmas[start] not in {"γρηγορέω", "ἀγρυπνέω"}
                or self.parses[start][:6] != "2PAD-P"):
            return None
        if self.lemmas[i + 1:i + 2] == ["ὅτι"]:
            beginning = i + 2
        else:
            beginning = i + 1
        if (self.lemmas[beginning:beginning + 2] != ["οὐ", "οἶδα"] or beginning + 2 >= self.end
                or self.parses[beginning + 1][:6] != "2XAI-P"
                or self.lemmas[i + 1] != "ὅτι" and self.lemmas[beginning + 2] != "γάρ"):
            return None
        earlier = self.preceding_sentence(start)
        vigil = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[start]), None)
        if vigil is not None:
            return "H", "watchfulness_directive_applies_explicit_preceding_instruction", [vigil, start, beginning, beginning + 1]
        time = next((j for j in range(beginning + 2, min(self.end, beginning + 8))
                     if self.lemmas[j] in {"πότε", "ποῖος"} | TEMPORAL_NOUNS), None)
        previous = next((j for j in reversed(earlier) if self.parses[j][3] == "I"), None)
        if time is not None and previous is not None:
            return "H", "watchfulness_directive_follows_story_with_explicit_reason", [previous, start, beginning + 1, time]
        return None

    def inference_generalizing_explicit_alternatives(self, i, start):
        if not start or i != start + 1 or self.lemmas[start] != "εἴτε":
            return None
        counterparts = [j for j in range(i + 1, min(self.end, i + 14)) if self.lemmas[j] == "εἴτε"]
        if len(counterparts) != 2 or self.parses[i + 1][:6] != "2PAI-P":
            return None
        final = next((j for j in self.finite if counterparts[-1] < j < i + 19
                      and self.parses[j][:6] == "2PAD-P" and self.lemmas[j] == "ποιέω"), None)
        if final is None or not any(self.lemmas[j] == "πᾶς" and self.parses[j][4:7] == "APN"
                                    for j in range(counterparts[-1] + 1, final)):
            return None
        recalled = next((j for j in range(start - 1, max(-1, start - PASSAGE_HISTORY), -1)
                         if self.lemmas[j] == self.lemmas[i + 1] and self.pos[j] == "V-"), None)
        if recalled is not None:
            return "H", "general_directive_covers_explicit_alternatives", [recalled, start, i + 1, *counterparts, final]
        return None

    def inference_resuming_prepositional_topic(self, i, start):
        if (i != start + 3 or self.lemmas[start] != "περί" or self.pos[start + 1:i] != ["RA", "N-"]
                or self.case(start + 2) != "G" or i + 2 >= self.end or self.pos[i + 1] != "RA"
                or self.pos[i + 2] not in {"A-", "N-"}
                or self.case(i + 2) != "G" or not self.agrees(i + 1, i + 2)):
            return None
        topic = i + 2
        recalled = next((j for j in range(start - 1, max(1, start - PASSAGE_HISTORY), -1)
                         if self.lemmas[j] == self.lemmas[topic] and self.case(j) == "G" and self.pos[j - 1] == "RA"
                         and self.agrees(j - 1, j) and self.lemmas[j - 3:j - 1] in (["περί", "δέ"], ["περί", "μέν"])), None)
        main = self.predicate(topic, limit=10)
        if recalled is not None and main is not None and self.parses[main][3] == "I":
            return "H", "explicit_prepositional_topic_reprises_earlier_heading", [recalled - 3, recalled, start, topic, main]
        return None
    def inference_with_explicit_generalization(self, i, start):
        if (not start or i != start + 1 or self.lemmas[start] != "πᾶς"
                or self.pos[i + 1:i + 2] != ["RR"]):
            return None
        earlier = self.preceding_sentence(start, limit=34)
        if not earlier:
            return None
        if self.parses[start][4:7] == "APN" and self.lemmas[i + 2:i + 3] == ["ἐάν"]:
            verb = next((j for j in self.finite if i + 3 <= j < i + 14 and self.lemmas[j] == "ποιέω"
                         and self.parses[j][:6] == "3PAS-P"), None)
            if verb is None:
                return None
            application = next((j for j in range(verb + 1, min(self.end - 3, verb + 10))
                                if self.lemmas[j] in CORRELATIVE_MANNER
                                and self.lemmas[j + 1:j + 4] == ["καί", "σύ", "ποιέω"]), None)
            premise = next((j for j in reversed(earlier) if j in self.finite and self.lemmas[j] == "δίδωμι"), None)
            if application is not None and premise is not None and self.parses[application + 3][:6] == "2PAD-P":
                return "H", "generalized_directive_with_explicit_manner_correlative", [
                    premise, start, i + 1, verb, application, application + 3]
        if self.parses[start][4:7] == "NSM" and self.lemmas[i + 1:i + 3] == ["ὅστις", "ἀκούω"]:
            speech = next((j for j in range(i + 4, min(self.end - 2, i + 12))
                           if self.lemmas[j:j + 2] == ["λόγος", "οὗτος"] and self.agrees(j, j + 1)), None)
            if speech is not None and self.lemmas[speech + 2:speech + 4] == ["καί", "ποιέω"]:
                consequence = next((j for j in self.finite if speech + 3 < j <= speech + 9
                                    and self.lemmas[j] == "ὁμοιόω" and self.parses[j][:4] == "3FPI"), None)
                premise = next((j for j in reversed(earlier) if self.parses[j][3] in {"I", "D"}), None)
                if consequence is not None and premise is not None:
                    return "H", "generalization_applies_explicitly_recalled_words", [
                        premise, start, i + 2, speech, speech + 1, speech + 3, consequence]
        return None

    def resolve_narrative_reprises(self, start, stop, places):
        for i in range(start, stop):
            if self.pos[i] != "C-" or self.lemmas[i] != "οὖν" or self.rows[i]["base_tag"]:
                continue
            clause = self.left_start(i)
            decision = (self.inference_at_return_to_senders(i, clause)
                        or self.inference_recalling_repeated_report(i, clause)
                        or self.inference_reacting_to_explicit_threat(i, clause)
                        or self.inference_reopening_named_report(i, clause)
                        or self.inference_resuming_condition_with_shared_action(i, clause)
                        or self.inference_with_overt_participial_premise(i, clause)
                        or self.inference_reprising_explicit_custody(i, clause)
                        or self.inference_enacting_prepared_escort(i, clause))
            if decision is not None:
                self.assign_passage(i, *decision)
            else:
                self.inference_at_return_to_named_place(i, clause, places)

    def inference_reprising_explicit_custody(self, i, start):
        if (not start or i != start + 2 or self.pos[start] != "RA" or self.lemmas[i - 1] != "μέν"
                or self.pos[i + 1:i + 2] != ["N-"] or self.case(i + 1) != "N"):
            return None
        subject = i + 1
        kept = self.predicate(subject, limit=6)
        if (kept is None or self.lemmas[kept] != "τηρέω" or self.parses[kept][:4] != "3IPI"
                or self.lemmas[kept + 1:kept + 4] != ["ἐν", "ὁ", "φυλακή"]):
            return None
        earlier = range(max(0, start - PASSAGE_HISTORY), start)
        prison = next((j for j in reversed(earlier) if self.lemmas[j - 1:j + 1] == ["εἰς", "φυλακή"]), None)
        earlier_name = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[subject] and self.case(j) == "A"), None)
        if prison is not None and earlier_name is not None and earlier_name < prison:
            return "H", "continuing_custody_reprises_prior_arrest_and_location", [earlier_name, prison, subject, kept, kept + 3]
        return None

    def inference_enacting_prepared_escort(self, i, start):
        if (not start or self.lemmas[start:i] != ["ὁ", "μέν"]
                or self.lemmas[i + 1:i + 5] != ["στρατιώτης", "κατά", "ὁ", "διατάσσω"]
                or self.parses[i + 4][1:4] != "XPP"):
            return None
        action = self.predicate(i + 4, limit=12)
        if (action is None or self.lemmas[action] != "ἄγω" or self.parses[action][:6] != "3AAI-P"
                or self.lemmas[action + 1:action + 3] != ["διά", "νύξ"]):
            return None
        for order in reversed(self.finite):
            if not max(0, start - TOPIC_HISTORY) <= order < start or self.parses[order][:6] != "2AAD-P":
                continue
            troop = next((j for j in range(order + 1, min(start, order + 6))
                          if self.lemmas[j] == "στρατιώτης" and self.case(j) == "A"), None)
            night = next((j for j in range(order + 1, min(start, order + 26))
                          if self.lemmas[j] == "νύξ" and self.case(j) == "G"), None)
            if troop is not None and night is not None:
                return "H", "ordered_night_escort_reprises_prior_command", [order, troop, night, i + 1, i + 4, action, action + 2]
        return None

    def inference_resuming_condition_with_shared_action(self, i, start):
        if (not start or i != start + 1 or self.lemmas[start] != "εἰ" or i + 1 >= self.end
                or self.parses[i + 1][:6] != "2API-P" or not self.lemmas[i + 1].startswith("συν")):
            return None
        antecedent = i + 3
        if (antecedent >= self.end or self.pos[i + 2:antecedent + 1] != ["RA", "N-"]
                or self.case(antecedent) != "D" or not self.agrees(i + 2, antecedent)
                or not self.sources[antecedent]["lemma"][:1].isupper()):
            return None
        if not (boundary := self.conditional_consequence(i, start)):
            return None
        _, _, command = boundary
        if command is None or self.parses[command][:6] != "2PAD-P":
            return None
        previous = next((j for j in reversed(self.finite) if start - 95 <= j < start
                         and self.lemmas[j:j + 2] == ["ἀποθνῄσκω", "σύν"] and self.parses[j][:6] == "2AAI-P"
                         and self.lemmas[j + 2:j + 3] == [self.lemmas[antecedent]]), None)
        if previous is None:
            return None
        reprise = next((j for j in reversed(self.finite) if max(3, start - TOPIC_HISTORY) <= j < previous
                        and self.lemmas[j] == self.lemmas[i + 1] and self.parses[j][:6] == self.parses[i + 1][:6]
                        and self.lemmas[j - 3:j] == ["ἐν", "ὅς", "καί"]), None)
        if reprise is not None:
            return "H", "conditional_exhortation_reprises_two_prior_paired_events", [
                reprise, previous, previous + 2, start, i + 1, antecedent, command]
        return None

    def inference_at_return_to_named_place(self, i, start, places):
        if (i != start + 1 or self.lemmas[start] not in {"ἔρχομαι", "ὑποστρέφω", "παραγίνομαι"}
                or self.parses[start][3] != "I" or self.lemmas[i + 1:i + 3] != ["πάλιν", "εἰς"]):
            return
        place = i + 3
        if place < self.end and self.pos[place] == "RA":
            place += 1
        if (place + 3 >= self.end or self.pos[place:place + 3] != ["N-", "RA", "N-"]
                or self.lemmas[place + 3] != "ὅπου" or self.case(place + 2) != "G"
                or not self.agrees(place + 1, place + 2)):
            return
        earlier = places.get((self.lemmas[place], self.lemmas[place + 2]))
        if earlier is None or earlier[0]["source"]["reference"] == self.sources[i]["reference"]:
            return
        recalled = self.predicate(place + 3, limit=9)
        if recalled is not None and self.parses[recalled][3] == "I":
            self.assign_with_archived_anchors(i, "H", "return_to_named_place_with_explicit_recall",
                                              [start, i + 1, place, place + 2, place + 3, recalled], earlier)

    def inference_at_return_to_senders(self, i, start):
        if (not start or i != start + 1 or self.lemmas[start] not in {"ἔρχομαι", "ἐπανέρχομαι", "ὑποστρέφω"}
                or self.parses[start][1:6] not in {"AAI-P", "AMI-P", "PMI-P"}):
            return None
        subject = next((j for j in range(i + 1, min(self.end, i + 6))
                        if self.pos[j] == "N-" and self.parses[j][4:6] == "NP"), None)
        if subject is None or self.lemmas[subject + 1:subject + 2] != ["πρός"]:
            return None
        recipients = []
        for j in range(subject + 2, min(self.end, subject + 13)):
            if is_finite(self.parses[j]) or not consecutive(self.sources[j - 1], self.sources[j]):
                break
            if self.pos[j] in {"N-", "A-"} and self.case(j) == "A":
                recipients.append(j)
        if len(recipients) != 2 or self.lemmas[recipients[0]] == self.lemmas[recipients[1]]:
            return None
        for send in reversed(self.finite):
            if not max(0, start - TOPIC_HISTORY) <= send < start or self.lemmas[send] not in {"ἀποστέλλω", "ἐξαποστέλλω", "πέμπω"}:
                continue
            end = next((j for j in range(send + 1, min(start, send + 18))
                        if self.lemmas[j] in SUBORDINATE_MARKERS or consecutive_sentence(self.rows[j])), min(start, send + 18))
            earlier = range(max(self.left_start(send), send - 10), end)
            actors = {self.lemmas[j]: j for j in earlier if self.pos[j] in {"N-", "A-"} and self.case(j) == "N"}
            group = next((j for j in earlier if self.lemmas[j] == self.lemmas[subject] and self.case(j) == "A"), None)
            if group is not None and all(self.lemmas[j] in actors for j in recipients):
                return "H", "return_reprises_dispatched_group_and_both_senders", sorted({
                    send, group, *(actors[self.lemmas[j]] for j in recipients), start, subject, *recipients})
        return None

    def inference_recalling_repeated_report(self, i, start):
        if (not start or i != start + 1 or self.lemmas[start] not in {"γογγύζω", "θαυμάζω", "διαγογγύζω"}
                or self.parses[start][3] != "I"):
            return None
        for cue in range(i + 2, min(self.end - 5, i + 14)):
            if (self.lemmas[cue] != "ὅτι" or self.lemmas[cue + 1] not in SPEECH_VERBS
                    or not self.sources[cue + 1]["text"].translate(APPARATUS_MARKS).endswith("·")):
                continue
            quote = cue + 2
            for width in range(min(5, self.end - quote), 3, -1):
                phrase = self.lemmas[quote:quote + width]
                if not self.discourse_terms(range(quote, quote + width)):
                    continue
                older = next((j for j in range(start - width, max(-1, start - TOPIC_HISTORY), -1)
                              if self.lemmas[j:j + width] == phrase and self.pos[j:j + width] == self.pos[quote:quote + width]), None)
                if older is not None:
                    return "H", "response_recalls_earlier_speech_with_matching_phrase", [
                        *range(older, older + width), start, cue, *range(quote, quote + width)]
        return None

    def inference_reacting_to_explicit_threat(self, i, start):
        if (not start or self.pos[start] not in {"N-", "RA"} or not 0 < i - start <= 3
                or self.parses[start][4:6] != "NS"):
            return None
        behavior = next((j for j in self.finite if i < j < i + 10 and self.lemmas[j] == "περιπατέω"
                         and self.parses[j][:4] == "3IAI" and "οὐκέτι" in self.lemmas[i + 1:j]), None)
        if behavior is None:
            return None
        departure = next((j for j in self.finite if behavior < j <= behavior + 12
                          and self.lemmas[j] in {"ἀπέρχομαι", "ἀναχωρέω"}
                          and self.parses[j][:4] in {"3AAI", "3AMI"}), None)
        if departure is None or "ἀλλά" not in self.lemmas[behavior + 1:departure]:
            return None
        previous = self.preceding_sentence(start, limit=25)
        plan = next((j for j in reversed(previous) if self.lemmas[j:j + 3] == ["βουλεύομαι", "ἵνα", "ἀποκτείνω"]
                     and self.parses[j + 2][3] == "S"), None)
        if plan is not None:
            return "H", "withdrawal_follows_explicit_plan_to_kill", [plan, plan + 1, plan + 2, start, behavior, departure]
        return None

    def inference_reopening_named_report(self, i, start):
        if i != start + 1 or self.lemmas[start] != "ὡς":
            return None
        temporal = self.rows[start].get("context", {}).get("conjunctive_type", {})
        if temporal.get("pattern") != "temporal_frame_through_parenthetical_content":
            return None
        content = next((j for j in range(min(self.end - 1, i + 12), i + 2, -1) if self.lemmas[j] == "ὅτι"), None)
        if content is None:
            return None
        end = next((j for j in range(content + 1, min(self.end, content + 24))
                    if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("—")), None)
        if end is None:
            return None
        current = self.discourse_terms(range(content + 1, end))
        actor = next((j for j in range(content + 1, end) if self.pos[j] == "N-" and self.case(j) == "N"
                      and self.sources[j]["lemma"][:1].isupper()), None)
        if actor is None or len(current) < 2:
            return None
        for earlier in range(start - PASSAGE_HISTORY, max(-1, start - TOPIC_HISTORY), -1):
            if self.lemmas[earlier] != self.lemmas[actor] or self.case(earlier) != "N":
                continue
            verse = self.sources[earlier]["reference"]
            same_verse = range(max(0, earlier - 19), min(start, earlier + 25))
            prior = self.discourse_terms(j for j in same_verse if self.sources[j]["reference"] == verse)
            shared = current.keys() & prior.keys()
            if any(self.pos[current[key]] == "V-" for key in shared) and any(self.pos[current[key]] == "N-" for key in shared):
                return "H", "reopened_report_repeats_named_actor_action_and_associate", sorted({
                    earlier, start, content, actor, *(current[key] for key in shared), *(prior[key] for key in shared)})
        return None

    def conditional_with_repeated_premise(self, start, i, previous, frame, boundary, consequence):
        if self.pos[start] == "RR" and self.lemmas[i - 1] == "ἐάν" and self.lemmas[frame] in {"διδάσκω", "λύω"}:
            law = next((j for j in reversed(previous) if self.lemmas[j] == "νόμος" and self.case(j) == "G"), None)
            command = next((j for j in range(i + 1, boundary - 1)
                            if self.lemmas[j:j + 2] == ["ἐντολή", "οὗτος"] and self.agrees(j, j + 1)), None)
            if law is not None and command is not None:
                return [law, command, command + 1]
        frame_terms = self.discourse_terms(range(i + 1, boundary))
        recalled = self.discourse_terms(previous)
        joint = frame_terms.keys() & recalled.keys()
        if len(joint) >= 2:
            return sorted({*(frame_terms[key] for key in joint), *(recalled[key] for key in joint)})
        if len(joint) == 1:
            term = next(iter(joint))
            end = next((j for j in range(consequence, min(self.end, consequence + 14))
                        if consecutive_sentence(self.rows[j])), None)
            if end is not None:
                result_terms = self.discourse_terms(range(boundary, end + 1))
                if result_terms.keys() & (recalled.keys() - {term}):
                    return sorted({frame_terms[term], recalled[term], *(
                        result_terms[key] for key in result_terms.keys() & recalled.keys())})
            if self.lemmas[consequence] == "ὀφείλω" and any(
                self.lemmas[j] == self.lemmas[frame] and self.parses[j][3] == "N"
                for j in range(consequence + 1, min(self.end, consequence + 7))
            ):
                return [recalled[term], frame_terms[term]]
        if self.parses[consequence][3] == "D":
            recall = next((j for j in range(start - 1, max(-1, start - 36), -1)
                           if self.lemmas[j] == self.lemmas[frame] and self.parses[j][:6] == self.parses[frame][:6]
                           and self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), None)
            if recall is not None and self.pos[frame - 1] == "RP" and self.case(frame - 1) == "A":
                return [recall]
        return None

    def discourse_terms(self, span):
        return {self.lemmas[j]: j for j in span if self.pos[j] in {"N-", "A-", "V-"}
                and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS}

    def repeated_terms_in_summary(self, i, start):
        comparison = {self.lemmas[j]: j for j in range(i + 1, min(self.end, i + 21))
                      if self.pos[j] == "N-" and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS}
        if len(comparison) < 2:
            return None
        matches = defaultdict(dict)
        for j in range(max(0, start - PASSAGE_HISTORY), start):
            reference = self.sources[j]["reference"]
            if self.pos[j] == "N-" and self.lemmas[j] in comparison and reference != self.sources[i]["reference"]:
                matches[reference][self.lemmas[j]] = j
        best = max(reversed(matches.values()), key=len, default={})
        if len(best) >= 2:
            return [*best.values(), *(comparison[lemma] for lemma in best)]
        return None

    def inferential_exhortation_with_repeated_term(self, i, start, previous, premise):
        if i != start + 1:
            return None
        if self.lemmas[start] in {"μή", "μηκέτι"}:
            directive = self.predicate(i, limit=7)
            if directive is None or self.parses[directive][3] != "D":
                return None
            scope = range(directive + 1, min(self.end, directive + 8))
        elif self.pos[start] == "V-" and self.parses[start][0] == "1" and self.parses[start][3:6] == "S-P":
            if self.lemmas[i + 1:i + 2] not in (["μή"], ["μήποτε"]):
                return None
            directive = start
            scope = range(i + 2, min(self.end, i + 10))
        else:
            return None
        left_terms = {self.lemmas[j]: j for j in previous if self.pos[j] in {"N-", "V-"}
                      and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS}
        repeated = next((j for j in scope if self.pos[j] in {"N-", "V-"}
                         and self.lemmas[j] in left_terms), None)
        if repeated is not None and self.across_passage_break(i, left_terms[self.lemmas[repeated]]):
            witnesses = [premise, left_terms[self.lemmas[repeated]], start, directive, repeated]
            return "H", "exhortation_repeating_term_from_prior_premise", sorted(set(witnesses))
        return None

    def inference_from_recalled_utterance(self, i, start, previous):
        hearing = next((j for j in range(i + 1, min(self.end, i + 7))
                        if self.lemmas[j] == "ἀκούω" and self.parses[j][3] in {"P", "I"}), None)
        if hearing is None:
            return None
        if self.parses[hearing][3] == "P":
            recalled = next((j for j in reversed(previous) if self.lemmas[j] in SPEECH_VERBS
                             and self.parses[j][3] == "I" and j > 0 and self.lemmas[j - 1] == "οὗτος"
                             and self.parses[j - 1][4:7] == "APN"), None)
            response = next((j for j in self.finite if hearing < j <= hearing + 12), None)
            if (recalled is not None and response is not None and self.lemmas[response] in SPEECH_VERBS
                    and self.across_passage_break(i, recalled)):
                return "H", "response_to_anaphorically_recalled_utterance", [recalled - 1, recalled, hearing, response]
            return None
        if self.lemmas[start] not in {"ὅτε", "ὡς"}:
            return None
        words = next((j for j in range(hearing + 1, min(self.end - 2, hearing + 9))
                      if self.lemmas[j:j + 3] == ["οὗτος", "ὁ", "λόγος"] and self.case(j) == "A"
                      and self.agrees(j, j + 1) and self.agrees(j, j + 2)), None)
        if words is None:
            return None
        response = next((j for j in self.finite if words + 2 < j <= words + 8), None)
        if response is None or self.parses[response][3] != "I":
            return None
        speech = next((j for j in range(start - 1, max(-1, start - 41), -1)
                       if self.lemmas[j] in SPEECH_VERBS and self.parses[j][3] in {"I", "P"}
                       and any(self.sources[k]["text"].translate(APPARATUS_MARKS).endswith("·")
                               for k in range(j, min(start, j + 5)))), None)
        if speech is not None and self.across_passage_break(i, speech):
            return "H", "response_to_explicit_words_in_temporal_frame", [speech, hearing, words, words + 2, response]
        return None

    def inference_from_repeated_topic_in_question(self, i, start, previous, premise):
        if (i != start + 1 or not self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            return None
        if self.lemmas[start] == "λέγω" and self.parses[start][:4] == "1PAI" and self.lemmas[i + 1:i + 2] == ["μή"]:
            return "H", "argument_proceeds_with_explicit_rhetorical_question", [premise, start, i + 1, self.end - 1]
        if self.pos[start] not in {"D-", "RI"} or self.lemmas[start] not in {"τίς", "πῶς", "πόθεν"}:
            return None
        previous_verbs = {self.lemmas[j]: j for j in previous if j in self.finite
                          and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS}
        repeated = next((j for j in self.finite if i < j <= i + 9 and self.lemmas[j] in previous_verbs), None)
        if repeated is not None and self.across_passage_break(i, previous_verbs[self.lemmas[repeated]]):
            return "H", "question_repeating_predicate_of_prior_premise", [previous_verbs[self.lemmas[repeated]], start, repeated]
        return None

    def dialogue_advance(self, i, start):
        if not start or not 0 < i - start <= 4:
            return None
        before = self.sources[start - 1]["text"].translate(APPARATUS_MARKS)
        question = before.endswith((";", "?"))
        if not question and not consecutive_sentence(self.rows[start - 1]):
            return None
        speech = next((j for j in self.finite if start <= j <= i + 6), None)
        if speech is None or self.parses[speech][0] != "3" or self.parses[speech][3] != "I":
            return None
        if self.lemmas[speech] != "ἀποκρίνομαι" and (
                not question or self.lemmas[speech] not in SPEECH_VERBS | {"κράζω", "κραυγάζω", "λαλέω"}
                or any(self.parses[j][3] == "P" for j in range(start, speech))):
            return None
        introduction = next((j for j in range(speech, min(self.end, speech + 9))
                             if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("·")), None)
        if introduction is None:
            return None
        lower = max(0, start - 24)
        if ("γράφω" in self.lemmas[lower:start]
                and "μιμνῄσκομαι" in self.lemmas[lower:start]):
            return None
        aside = next((j for j in range(max(lower, start - 14), start - 2)
                      if self.lemmas[j:j + 3] == ["οὗτος", "δέ", "λέγω"]
                      and self.parses[j + 2][1] == "I"), None)
        earlier = next((j for j in reversed(self.finite)
                        if lower <= j < (aside if aside is not None else start)), None)
        if earlier is not None and self.across_passage_break(i, earlier):
            return "H", "dialogue_advances_with_explicit_reply", sorted({earlier, speech, introduction} - {i})
        return None

    def dialogue_reprising_greek(self, i, start):
        if not start or not 0 < i - start <= 5:
            return None
        speech = next((j for j in self.finite if start <= j <= i + 9
                       and self.parses[j][0] == "3" and self.parses[j][3] == "I"
                       and self.lemmas[j] in SPEECH_VERBS | {"ἐρωτάω", "ἐπερωτάω"}), None)
        reported = False
        if speech is not None:
            introduction = next((j for j in range(max(speech, i), min(self.end, speech + 12))
                                 if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("·")), None)
            if introduction is None:
                introduction = next((j for j in range(max(speech, i) + 1, min(self.end, speech + 7))
                                     if self.lemmas[j] == "ὅτι"), None)
                reported = introduction is not None
            if introduction is None:
                return None
            if any(j in self.finite and self.lemmas[j] not in SPEECH_VERBS
                   for j in range(start, introduction) if j != speech):
                return None
            response = introduction + 1
        else:
            # A second οὖν can occur inside the speech it helps advance.
            if not self.sources[start - 1]["text"].translate(APPARATUS_MARKS).endswith("·"):
                return None
            speech = next((j for j in reversed(self.finite) if start - 10 <= j < start
                           and self.lemmas[j] in SPEECH_VERBS and self.parses[j][:1] == "3"), None)
            if speech is None or self.lemmas[speech + 1:start].count("οὖν") != 1:
                return None
            response = start
            start = self.left_start(speech)

        end = next((j for j in range(response, min(self.end, response + 26))
                    if consecutive_sentence(self.rows[j])
                    or self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), None)
        if end is None:
            return None
        earlier = self.preceding_sentence(start, limit=46)
        if not earlier:
            return None
        if self.lemmas[earlier.start:min(earlier.start + 4, start)].count("γάρ") == 1:
            before_support = self.preceding_sentence(earlier.start, limit=38)
            if before_support:
                earlier = range(before_support.start, start)
        if (echo := self.dialogue_echoes_words_within_direct_quotation(speech, response, end, earlier)) is not None:
            return echo
        if reported and (answer := self.dialogue_gives_requested_time(speech, response, end, earlier)) is not None:
            return answer
        response_terms = self.discourse_terms(range(response, end + 1))
        previous_terms = self.discourse_terms(earlier)
        pair = response_terms.keys() & previous_terms.keys()
        if len(pair) >= 2 and any(self.pos[response_terms[term]] in {"N-", "V-"} for term in pair):
            return "H", "dialogue_turn_echoes_preceding_utterance", sorted({
                speech, response, *(previous_terms[term] for term in pair), *(response_terms[term] for term in pair)} - {i})
        return self.dialogue_with_explicit_response_cue(speech, response, end, earlier)

    def dialogue_echoes_words_within_direct_quotation(self, speech, response, end, earlier):
        quotation_end = end
        if (self.sources[end]["text"].translate(APPARATUS_MARKS).endswith("·") and any(
            self.lemmas[j] in SPEECH_VERBS and self.pos[j] == "V-" for j in range(response, end + 1)
        )):
            quotation_end = next((j for j in range(end + 1, min(self.end, response + 23))
                                  if consecutive_sentence(self.rows[j])
                                  or self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), end)
        current = range(response, quotation_end + 1)
        if not current:
            return None
        old = range(max(0, speech - PASSAGE_HISTORY), earlier.stop)
        for width in (6, 5, 4):
            for start in range(current.start, current.stop - width + 1):
                end = start + width
                if any(consecutive_sentence(self.rows[j]) for j in range(start, end - 1)):
                    continue
                terms = self.discourse_terms(range(start, end))
                if not terms or not any(self.pos[j] in {"N-", "V-"} for j in terms.values()):
                    continue
                passage = self.lemmas[start:end]
                previous = next((j for j in reversed(old) if j + width <= old.stop
                                 and self.lemmas[j:j + width] == passage and self.pos[j:j + width] == self.pos[start:end]
                                 and not any(consecutive_sentence(self.rows[k]) for k in range(j, j + width - 1))), None)
                if previous is not None:
                    return "H", "dialogue_turn_cites_words_from_preceding_exchange", [
                        *range(previous, previous + width), speech, *range(start, end)]
        return None

    def dialogue_gives_requested_time(self, speech, response, end, earlier):
        asking = next((j for j in earlier if self.lemmas[j] in {"πυνθάνομαι", "ἐρωτάω", "ἐπερωτάω"}
                       and self.parses[j][3] == "I"), None)
        if asking is None:
            return None
        time = next((j for j in range(asking + 1, earlier.stop)
                     if self.lemmas[j] == "ὥρα" and self.case(j) == "A"), None)
        answer = next((j for j in range(response, end) if self.lemmas[j] == "ὥρα" and self.case(j) == "A"
                       and self.lemmas[j + 1] in ORDINALS and self.agrees(j, j + 1)), None)
        if time is not None and answer is not None:
            return "H", "reported_reply_supplies_requested_time", [asking, time, speech, answer, answer + 1]
        return None

    def resolve_after_editorial_separator(self, start, opening):
        for i in range(start, opening + 1):
            if self.pos[i] != "C-" or self.rows[i]["base_tag"]:
                continue
            clause = self.left_start(i)
            if self.lemmas[i] == "οὖν":
                decision = (self.dialogue_reprising_greek(i, clause)
                            or self.inference_introducing_objection(i, clause)
                            or self.inference_across_deliberative_question(i, clause)
                            or self.inference_repeating_participial_opening(i, clause, opening))
            elif self.lemmas[i] == "γάρ" and i == clause + 1 and i == opening:
                decision = self.support_from_written_citation(i, clause, self.preceding_sentence(clause))
            else:
                continue
            if decision is not None:
                self.assign_passage(i, *decision)

    def inference_repeating_participial_opening(self, i, start, opening):
        if (not start or i != start + 1 or self.parses[start][3:6] != "PNP"
                or opening + 2 >= self.end
                or not self.sources[opening]["text"].translate(APPARATUS_MARKS).endswith("—")):
            return None
        resumed = opening + 1
        if (self.lemmas[resumed] != self.lemmas[start] or self.parses[resumed][:6] != "1PAI-P"
                or self.lemmas[resumed + 1] != "δέ" or "γάρ" not in self.lemmas[i + 1:opening]):
            return None
        premise = next((j for j in reversed(self.preceding_sentence(start)) if j in self.finite), None)
        if premise is None:
            earlier = self.preceding_sentence(start)
            premise = next((j for j in reversed(earlier) if self.lemmas[j] == "δίδωμι"
                            and self.parses[j][3:5] == "PN" and "ἀρραβών" in self.lemmas[j + 1:start]), None)
        if premise is not None:
            return "H", "inference_resumes_opening_participle_as_finite_verb", [premise, start, resumed, resumed + 1]
        return None

    def inference_introducing_objection(self, i, start):
        if not start or self.lemmas[start] not in {"λέγω", "ἐρῶ"} or self.parses[start][:6] != "2FAI-S":
            return None
        if (i + 1 >= self.end or not self.sources[i]["text"].translate(APPARATUS_MARKS).endswith("·")
                or self.lemmas[start + 1:i] not in ([], ["ἐγώ"])):
            return None
        premise = next((j for j in reversed(self.preceding_sentence(start)) if j in self.finite), None)
        quotation = self.predicate(i, limit=12, extra=POSTPOSITIVES)
        if premise is not None and quotation is not None and self.parses[quotation][3] == "I":
            return "H", "argument_advances_with_anticipated_objection", [premise, start, quotation]
        return None

    def inference_across_deliberative_question(self, i, start):
        if (not start or start != i - 1 or self.lemmas[start] != "τίς" or self.case(start) != "A"
                or not self.sources[i]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            return None
        earlier = self.preceding_sentence(start)
        question = next((j for j in range(i + 1, min(self.end, i + 17))
                         if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
                         or consecutive_sentence(self.rows[j])), None)
        if question is None or not earlier:
            return None
        if self.lemmas[question + 1:question + 3] == ["μή", "γίνομαι"] and self.parses[question + 2][3] == "O":
            return "H", "deliberation_followed_by_explicit_rebuttal", [
                earlier.stop - 1, start, question, question + 1, question + 2]
        if (self.lemmas[question + 1:question + 3] == ["οὐ", "πάντως"]
                and self.sources[question]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            return "H", "deliberation_followed_by_explicit_negative_answer", [
                earlier.stop - 1, start, question, question + 1, question + 2]
        if (self.lemmas[i + 1] == "σύ" and self.case(i + 1) == "N"
                and self.lemmas[question] == "εἰμί" and self.parses[question][:6] == "2PAI-S"):
            before_question = self.preceding_sentence(earlier.start, limit=27)
            denial = next((j for j in reversed(before_question) if self.lemmas[j] in NEGATION
                           and self.lemmas[j + 1:j + 2] == ["εἰμί"] and self.parses[j + 1][:6] == "1PAI-S"), None)
            if denial is not None:
                return "H", "deliberation_follows_denial_of_previous_identity", [denial, denial + 1, start, i + 1, question]
        return None

    def inference_using_elliptical_or_deliberative_question(self, i, start):
        if not start or i != start + 1 or self.lemmas[start] != "τίς" or self.case(start) != "A":
            return None
        final = next((j for j in range(i + 1, min(self.end, i + 15))
                      if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), None)
        if final is None or any(consecutive_sentence(self.rows[j]) for j in range(i + 1, final)):
            return None
        earlier = self.preceding_sentence(start)
        if self.sources[start - 1]["text"].translate(APPARATUS_MARKS).endswith("·") and any(
            self.lemmas[j] in SPEECH_VERBS | {"ἐρωτάω", "ἐπερωτάω"} for j in earlier
        ):
            prior = self.preceding_sentence(earlier.start)
            if prior:
                earlier = prior
        premise = next((j for j in reversed(earlier) if j in self.finite), None)
        if premise is None:
            return None
        if i + 2 == final and self.pos[i + 1:final + 1] == ["RA", "N-"] and self.agrees(i + 1, final):
            recalled = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[final]), None)
            if recalled is not None:
                return "H", "elliptical_question_reprises_previous_topic", [recalled, premise, start, final]
        action = next((j for j in self.finite if i < j <= min(final, i + 3) and self.lemmas[j] == "ποιέω"
                       and self.parses[j][:4] in {"1FAI", "1AAS", "3FAI"}), None)
        if action is None:
            return None
        if self.parses[action][0] == "1":
            if self.sources[start - 1]["text"].translate(APPARATUS_MARKS).endswith("·"):
                return "H", "deliberative_question_about_next_action", sorted({premise, start - 1, start, action, final})
            return None
        prior_terms = self.discourse_terms(earlier)
        terms = self.discourse_terms(range(action + 1, final + 1))
        if shared := prior_terms.keys() & terms.keys():
            return "H", "question_about_outcome_reprises_event_participant", sorted({
                premise, start, action, *(prior_terms[key] for key in shared), *(terms[key] for key in shared)})
        return None

    def dialogue_with_explicit_response_cue(self, speech, response, end, earlier):
        question = self.sources[end]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
        if (question and self.lemmas[response:end + 1] in (["τίς", "εἰμί"], ["σύ", "τίς", "εἰμί"])
                and self.parses[end][:6] == "2PAI-S"):
            identity = next((j for j in reversed(earlier) if self.lemmas[j:j + 2] == ["ἐγώ", "εἰμί"]
                             and self.parses[j + 1][:6] == "1PAI-S"), None)
            if identity is not None:
                return "H", "dialogue_asks_identity_after_explicit_claim", [identity, identity + 1, speech, response, end]
            if self.lemmas[earlier.stop - 1] in NEGATION | {"οὐχί"}:
                return "H", "dialogue_asks_identity_after_explicit_denial", [earlier.stop - 1, speech, response, end]
        if question and (decision := self.dialogue_with_repeated_name_and_event(speech, response, end, earlier)) is not None:
            return decision
        if (question and self.lemmas[response] == "οὐκοῦν" and "βασιλεύς" in self.lemmas[response + 1:end + 1]
                and (kingdom := next((j for j in reversed(earlier) if self.lemmas[j] == "βασιλεία"), None)) is not None):
            king = next(j for j in range(response + 1, end + 1) if self.lemmas[j] == "βασιλεύς")
            return "H", "dialogue_question_applies_preceding_kingdom_claim", [kingdom, speech, response, king]
        if decision := self.dialogue_with_conditional_echo(speech, response, end, earlier):
            return decision
        if question and self.lemmas[response] in {"πῶς", "ποῦ", "πόθεν"}:
            return self.dialogue_interrogating_repeated_reference(speech, response, end, earlier)
        directive = next((j for j in range(response, end + 1) if self.parses[j][3] == "D"), None)
        if directive is None:
            return None
        for demonstrative in range(directive + 2, end + 1):
            head = demonstrative - 1
            if (self.lemmas[demonstrative] == "οὗτος" and self.pos[head] == "N-"
                    and self.pos[head - 1] == "RA" and self.case(head) == "A"
                    and self.agrees(head - 1, head) and self.agrees(head, demonstrative)
                    and self.lemmas[head] not in GENERAL_DISCOURSE_TERMS):
                recalled = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[head]), None)
                if recalled is not None:
                    return "H", "dialogue_requests_preceding_referent", [recalled, speech, directive, head, demonstrative]
        return None

    def dialogue_interrogating_repeated_reference(self, speech, response, end, earlier):
        for j in range(response + 1, end + 1):
            if self.lemmas[response] == "ποῦ" and self.lemmas[j] == "πατήρ" and self.lemmas[j + 1:j + 2] == ["σύ"]:
                recalled = next((k for k in reversed(earlier) if self.lemmas[k] == "πατήρ" and self.case(k) == "N"), None)
                if recalled is not None:
                    return "H", "dialogue_questions_explicit_referent", [recalled, speech, response, j, j + 1]
            if self.lemmas[response] == "πῶς" and self.parses[j][3] == "N" and "αἰτέω" in self.lemmas[j + 1:end + 1]:
                command = next((k for k in reversed(earlier) if self.lemmas[k] == self.lemmas[j]
                                and self.parses[k][3] == "N" and "δίδωμι" in self.lemmas[max(0, k - 4):k]), None)
                if command is not None:
                    giving = self.lemmas.index("δίδωμι", max(0, command - 4), command)
                    asking = self.lemmas.index("αἰτέω", j + 1, end + 1)
                    return "H", "dialogue_questions_preceding_request", [giving, command, speech, response, j, asking]
        return None

    def dialogue_with_repeated_name_and_event(self, speech, response, end, earlier):
        names = {self.lemmas[j]: j for j in earlier if self.pos[j] == "N-"
                 and self.sources[j]["lemma"][:1].isupper()}
        events = {self.lemmas[j]: j for j in earlier if self.pos[j] == "V-"
                  and self.lemmas[j] not in SPEECH_VERBS | {"εἰμί", "ἔχω", "γίνομαι", "δύναμαι"}}
        repeated_name = next((j for j in range(response, end + 1) if self.lemmas[j] in names), None)
        repeated_event = next((j for j in self.finite if response <= j <= end and self.lemmas[j] in events), None)
        if repeated_name is not None and repeated_event is not None:
            return "H", "dialogue_questions_repeated_name_and_event", sorted([
                names[self.lemmas[repeated_name]], events[self.lemmas[repeated_event]], speech, repeated_name, repeated_event])
        return None

    def dialogue_with_conditional_echo(self, speech, response, end, earlier):
        condition = next((j for j in range(response, min(response + 4, end)) if self.lemmas[j] == "εἰ"), None)
        if condition is None:
            return None
        frame = self.predicate(condition, limit=7)
        if frame is None or frame >= end or self.lemmas[frame] in GENERAL_DISCOURSE_TERMS:
            return None
        recalled = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[frame]
                         and self.parses[j][:6] == self.parses[frame][:6]), None)
        if recalled is not None and any(frame < j <= end for j in self.finite):
            return "H", "dialogue_turn_echoes_event_in_conditional", [recalled, speech, condition, frame, end]
        return None

    def inference_repeating_second_person_predicate(self, i, start, previous):
        if i != start + 1 or self.lemmas[start] != "σύ" or self.case(start) != "N":
            return None
        directive = self.predicate(i, limit=9, extra=POSTPOSITIVES)
        if (directive is None or self.parses[directive][3] != "D" or self.parses[directive][0] != "2"
                or self.parses[directive][5] != self.parses[start][5]):
            return None
        reiterated = next((j for j in reversed(previous) if j in self.finite
                           and self.lemmas[j] == self.lemmas[directive] and self.parses[j][0] == "2"
                           and self.parses[j][3] == "I" and self.parses[j][5] == self.parses[start][5]), None)
        if reiterated is not None and self.across_passage_break(i, reiterated):
            return "H", "directive_repeating_prior_second_person_predicate", [reiterated, start, directive]
        return None

    def inference_with_recalled_event(self, i, start):
        if (i != start + 2 or self.pos[start] != "RA" or self.case(start) != "N"
                or self.lemmas[start + 1] != "μέν" or i + 1 >= self.end):
            return None
        participle = i + 1
        if self.parses[participle][3] != "P" or not self.agrees(start, participle):
            return None
        matrix = self.predicate(participle, limit=10, extra=POSTPOSITIVES)
        if matrix is None or self.parses[matrix][3] != "I" or self.parses[matrix][5] != self.parses[participle][5]:
            return None
        event = next((j for j in reversed(self.finite) if start - 60 <= j < start
                      and self.lemmas[j] == self.lemmas[participle] and self.parses[j][3] == "I"
                      and self.parses[j][2] == self.parses[participle][2]
                      and self.parses[j][5] == self.parses[participle][5]), None)
        if event is not None and self.across_passage_break(i, event):
            return "H", "resumption_of_explicit_event_with_men", [event, start + 1, participle, matrix]
        return None

    def resume_argument_with_named_topic(self, start):
        """Follow an exhortation back to a named topic with two repeated terms."""
        for i in range(start + 1, self.end):
            if (self.lemmas[i - 1:i + 1] != ["ἔχω", "οὖν"] or self.pos[i] != "C-" or self.rows[i]["base_tag"]
                    or self.parses[i - 1][3:7] != "PNPM" or self.left_start(i) != i - 1):
                continue
            call = next((j for j in self.finite if i < j <= i + 25), None)
            if call is None or self.parses[call][0] != "1" or self.parses[call][3:6] != "S-P":
                continue
            subject = next((j for j in range(i + 1, min(call, i + 8)) if self.pos[j] == "N-" and self.case(j) == "A"
                            and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS), None)
            name = next((j for j in range(i + 1, call) if self.pos[j] == "N-" and self.case(j) == "A"
                         and self.sources[j]["lemma"][:1].isupper()), None)
            topic = next((j for j in range(call + 1, min(self.end, call + 5))
                          if self.pos[j] == "N-" and self.case(j) in {"A", "G", "D"}
                          and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS), None)
            if subject is None or name is None or topic is None or len({subject, name, topic}) != 3:
                continue
            anchors = self.find_named_topic(i, subject, name, topic)
            if anchors is not None:
                self.assign_passage(i, "H", "exhortation_resuming_explicit_named_topic",
                                    [*anchors, i - 1, subject, name, call, topic])

    def find_named_topic(self, i, subject, name, topic):
        lo = max(0, i - TOPIC_HISTORY)
        for earlier_name in range(i - PASSAGE_HISTORY - 1, lo - 1, -1):
            if self.pos[earlier_name] != "N-" or self.lemmas[earlier_name] != self.lemmas[name]:
                continue
            ref = self.sources[earlier_name]["reference"]
            near_name = [j for j in range(max(lo, earlier_name - 13), min(i, earlier_name + 14))
                         if self.sources[j]["reference"] == ref and self.pos[j] == "N-"]
            old_subject = next((j for j in near_name if self.lemmas[j] == self.lemmas[subject]), None)
            old_topic = next((j for j in near_name if self.lemmas[j] == self.lemmas[topic]), None)
            if old_subject is not None and old_topic is not None:
                return sorted([old_subject, old_topic, earlier_name])
        return None

    def narrative_pair(self, i, witnesses):
        if (i < 2 or i + 1 >= self.end or self.pos[i - 2] != "RA" or self.lemmas[i - 1] != "μέν"
                or self.parses[i + 1][1:6] != "APPNP" or not self.agrees(i - 2, i + 1)):
            return None
        participle = i + 1
        matrix = self.predicate(participle, limit=16, extra=POSTPOSITIVES)
        if (matrix is None or self.parses[matrix][1] != "A" or self.parses[matrix][3] != "I"
                or self.parses[matrix][5] != self.parses[participle][5]
                or any(self.lemmas[j] in GENERAL_DISCOURSE_TERMS for j in (participle, matrix))):
            return None
        signature = (self.lemmas[participle], self.parses[participle], self.lemmas[matrix], self.parses[matrix])
        earlier = witnesses.get(signature)
        witnesses[signature] = (self.rows[participle], self.rows[matrix])
        if (earlier is not None and self.lemmas[participle + 1:participle + 2] == ["ἀπό"]
                and self.rows[i]["source_line"] - earlier[1]["source_line"] > PASSAGE_HISTORY):
            return earlier, participle, matrix
        return None

    def assign_narrative_reprise(self, i, match):
        earlier, participle, matrix = match
        self.assign_with_archived_anchors(i, "H", "resumption_with_repeated_narrative_predicate_pair",
                                          [participle, matrix], earlier)

    def assign_with_archived_anchors(self, i, code, pattern, anchors, earlier):
        paragraph_starts = {self.rows[j]["id"] for j in self.boundaries}
        # Reuse any archived witness still in the passage to keep the boundary order intact.
        earlier_ids = {row["id"] for row in earlier}
        present = {row["id"]: j for j, row in enumerate(self.rows) if row["id"] in earlier_ids}
        missing = [row for row in earlier if row["id"] not in present]
        offset = len(missing)
        context = PassageConjunctions([*missing, *self.rows], paragraph_starts) if missing else self
        witnesses = sorted([*range(offset), *(j + offset for j in present.values())])
        context.assign_passage(i + offset, code, pattern, [*witnesses, *(j + offset for j in anchors)])

    def inference_with_temporal_reprise(self, i, start):
        if i != start + 1 or self.lemmas[start] not in {"ὅτε", "ὡς"}:
            return None
        frame = self.predicate(i, limit=8)
        if frame is None or self.parses[frame][1] != "A" or self.parses[frame][3] != "I":
            return None
        matrix = self.predicate(frame, limit=12)
        if matrix is None or self.parses[matrix][3] != "I":
            return None
        for earlier in reversed(self.finite):
            if not (start - 46 <= earlier < start and self.lemmas[earlier] == self.lemmas[frame]
                    and self.across_passage_break(i, earlier)):
                continue
            if (self.lemmas[frame] in TEMPORAL_FRAME_VERBS and self.parses[earlier][:6] == self.parses[frame][:6]):
                return "H", "resumption_of_overt_event_in_temporal_frame", [earlier, start, frame, matrix]
            if (self.lemmas[matrix] in {"μιμνῄσκομαι", "ἀναμιμνῄσκω"}
                    and self.parses[earlier][:4] == "1FAI"
                    and "ὅτι" in self.lemmas[matrix + 1:matrix + 6]):
                recalled = next((j for j in self.finite if matrix < j <= matrix + 9
                                 and self.lemmas[j] in SPEECH_VERBS), None)
                if recalled is not None:
                    return "H", "resumption_of_prediction_in_temporal_frame", [earlier, start, frame, matrix, recalled]
        return None

    def inference_with_analogical_application(self, i, start, premise):
        if self.lemmas[i + 1:i + 5] == ["καί", "ἐν", "ὁ", "νῦν"]:
            time = i + 5
            if time < self.end and self.lemmas[time] in TEMPORAL_NOUNS and self.case(time) == "D":
                conclusion = self.predicate(time, limit=10)
                if conclusion is not None and self.parses[conclusion][3] == "I":
                    return "H", "analogy_applied_to_present_time", [premise, start, time, conclusion]
        elif self.lemmas[i + 1:i + 3] == ["πᾶς", "ἐκ"]:
            relative = next((j for j in range(i + 3, min(self.end, i + 7)) if self.pos[j] == "RR"), None)
            verbs = [j for j in self.finite if i < j <= i + 16]
            if (relative is not None and len(verbs) == 2 and relative < verbs[0]
                    and self.lemmas[verbs[1]] == "δύναμαι" and self.lemmas[verbs[1] - 1] in NEGATION):
                return "H", "analogy_applied_to_explicit_generalization", [premise, start, i + 1, relative, *verbs]
        return None

    def inference_with_explicit_obligation(self, i, start, premise):
        obligation = next((j for j in self.finite if i < j <= i + 8 and self.lemmas[j] == "ὀφείλω"
                           and self.parses[j][:6] == "1PAI-P"), None)
        if obligation is None or obligation + 1 >= self.end or self.parses[obligation + 1][3] != "N":
            return None
        if self.pos[start] == "RP" and self.lemmas[start] == "ἐγώ" and self.parses[start][4:6] == "NP":
            referent = next((j for j in range(obligation + 2, min(self.end, obligation + 6))
                            if self.lemmas[j] == "τοιοῦτος" and self.case(j) == "A"), None)
            if referent is not None:
                return "H", "obligation_with_explicit_anaphoric_object", [premise, start, obligation, obligation + 1, referent]
        if self.pos[start] == "N-" and self.case(start) == "N" and self.parses[i + 1][3:5] == "PN":
            original = next((j for j in reversed(self.preceding_sentence(start)) if self.pos[j] == "N-"
                             and self.lemmas[j] == self.lemmas[start] and self.case(j) == "N"), None)
            if original is not None:
                return "H", "obligation_with_repeated_nominal_ground", [original, premise, start, i + 1, obligation]
        return None

    def inference_with_causal_anaphor(self, i, start, premise):
        demonstrative = start + 1
        if self.case(demonstrative) != "A":
            return None
        end = i
        if (self.pos[i + 1:i + 3] == ["RA", "N-"] and self.lemmas[i + 2:i + 3] == ["αἰτία"]
                and self.agrees(demonstrative, i + 1) and self.agrees(i + 1, i + 2)):
            end = i + 2
        elif self.parses[demonstrative][4:7] != "ASN":
            return None
        conclusion = self.predicate(end, limit=8, extra=POSTPOSITIVES)
        if conclusion is not None and self.parses[conclusion][3] == "I":
            anchors = [premise, start, demonstrative, *range(i + 1, end + 1), conclusion]
            return "H", "inference_with_causal_demonstrative", anchors
        return None

    def inference_repeating_event(self, i, start):
        if self.lemmas[start] == "πάλιν":
            again, verb = start, self.predicate(i, limit=7, extra=POSTPOSITIVES)
        elif self.lemmas[i + 1:i + 2] == ["πάλιν"] and is_finite(self.parses[start]):
            again, verb = i + 1, start
        else:
            return None
        if verb is None or self.parses[verb][3] != "I":
            return None
        # An explicit repeated participant ties πάλιν to a particular earlier event.
        participants = [j for j in range(max(verb, again) + 1, min(self.end, max(verb, again) + 6))
                        if self.pos[j] in {"N-", "RP"} and self.case(j) in {"A", "D", "N"}
                        and self.lemmas[j] not in {"ἐγώ", "σύ"}]
        for prior in reversed(self.finite):
            if not (start - 51 <= prior < start
                    and self.lemmas[prior] == self.lemmas[verb]
                    and self.parses[prior][3] == "I" and self.parses[prior][0] == self.parses[verb][0]
                    and self.parses[prior][5] == self.parses[verb][5]):
                continue
            for resumed in participants:
                original = next((j for j in range(max(0, prior - 7), min(start, prior + 7))
                                 if self.sources[j]["reference"] == self.sources[prior]["reference"]
                                 and self.lemmas[j] == self.lemmas[resumed]
                                 and self.case(j) == self.case(resumed) and self.pos[j] == self.pos[resumed]), None)
                if original is not None and self.across_passage_break(i, prior, original):
                    return "H", "resumption_with_palin_and_repeated_event", [prior, original, again, verb, resumed]
        return None

    def comparative_or_temporal_passage(self, i, start, paragraph):
        comparison = (self.explicit_comparison_pair(i) or self.repeated_nominal_predicate(i, start)
                      or self.comparison_repeating_nominal_head(i, start) or self.comparison_with_citation(i, start)
                      or self.comparison_with_participial_frame(i, start) or self.temporal_with_modal_particle(i, start)
                      or self.comparison_under_correction(i) or self.comparison_with_parallel_frames(i, start)
                      or self.mirrored_nominal_comparison(i, start) or self.comparison_with_repeated_property(i, start)
                      or self.comparison_with_repeated_benchmark(i, start) or self.reported_manner_clause(i, start)
                      or self.temporal_state_with_directive(i, start) or self.comparison_with_reciprocal_pronouns(i)
                      or (self.comparison_applying_prior_reception(i) if i == start else None)
                      or self.comparison_with_preceding_correlative(i) or self.comparison_in_parallel_datives(i)
                      or self.comparison_with_paired_polarity(i)
                      or self.nominal_comparison_after_predicate(i, start)
                      or self.object_comparison_with_overt_controller(i, start)
                      or self.comparison_with_repeated_capacity(i)
                      or self.comparison_under_nonfinite_copula(i)
                      or self.comparison_with_recalled_authority(i, start)
                      or self.comparison_with_repeated_nominal_series(i)
                      or self.comparison_with_shared_person(i, start)
                      or self.comparison_with_bounded_nominal_benchmark(i, start)
                      or self.comparison_with_repeated_nominal_structure(i, start)
                      or self.comparison_with_explicit_dependent_frame(i, start))
        if comparison is not None:
            return comparison
        frame = self.lemmas[start:i]
        if frame not in ([], ["καί"], ["καί", "γίνομαι"]):
            return None
        if not start or (not consecutive_sentence(self.rows[start - 1]) and
                         self.sources[start - 1]["reference"] == self.sources[i]["reference"]):
            return None
        dependent = self.predicate(i, limit=12, extra={"δέ", "οὖν", "γάρ", "μέν"})
        if (dependent is None or self.parses[dependent][1] not in "AIY"
                or self.parses[dependent][3] != "I"):
            return None
        presented = (self.temporal_with_presentative(dependent) or self.temporal_after_perception(dependent)
                     or self.temporal_with_unpunctuated_speech(i, dependent))
        if presented is not None:
            return presented
        matrix = next((j for j in self.finite if dependent < j <= dependent + 22), None)
        if (matrix is None or self.parses[matrix][3] != "I" or
                any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"} or self.pos[j] == "RR"
                    for j in range(dependent + 1, matrix))):
            return None
        comma = next((j for j in range(dependent + 1, matrix + 1)
                      if comma_boundary(self.sources[j - 1], self.sources[j])), None)
        if matrix - dependent > 15 and (comma is None or not self.across_passage_break(i, matrix)):
            return None
        then = next((j for j in (comma, matrix - 1)
                     if j is not None and self.lemmas[j] == "τότε"), None)
        temporal = self.lemmas[dependent] in TEMPORAL_FRAME_VERBS | {
            "ἀνάγω", "ἀπάγω", "ἀποπλέω", "ἐγγίζω", "παραλαμβάνω", "πληρόω",
        }
        if then is not None:
            if (paragraph == i and comma == then and self.lemmas[dependent] == self.lemmas[matrix]
                    and (recalled := self.recalled_temporal_directive(i, dependent, then)) is not None):
                return "S", "temporal_frame_resuming_preceding_directive", [*recalled, dependent, then, matrix]
            return "S", "temporal_frame_with_overt_matrix", [dependent, then, matrix]
        if (self.lemmas[dependent] == "εἰμί" and comma is not None
                and (time := next((j for j in range(dependent + 3, comma)
                                   if self.lemmas[j - 2] == "ἐν" and self.pos[j - 1:j + 1] == ["RA", "N-"]
                                   and self.lemmas[j] in TEMPORAL_NOUNS and self.case(j) == "D"
                                   and self.agrees(j - 1, j)), None)) is not None):
            return "S", "temporal_frame_with_explicit_time_of_state", [dependent, time - 2, time, matrix]
        if (matrix == dependent + 1 and self.lemmas[dependent] == "γίνομαι"
                and self.lemmas[matrix] in TEMPORAL_FRAME_VERBS and self.parses[matrix][:4] == "3AAI"
                and self.lemmas[dependent - 1] in TEMPORAL_NOUNS | {"ὀψία"}
                and self.parses[dependent - 1][4:6] == "NS"
                and self.parses[dependent][5] == "S" and self.parses[matrix][5] == "P"):
            return "S", "temporal_frame_with_nominative_time_expression", [dependent - 1, dependent, matrix]
        if comma is not None and (temporal or frame == ["καί", "γίνομαι"]):
            return "S", "temporal_frame_with_overt_matrix", [dependent, matrix]
        return None

    def marked_temporal_sequence(self, i, start):
        if (i != start or not i or self.lemmas[i + 1:i + 2] not in (["δέ"], ["οὖν"])
                or not consecutive_sentence(self.rows[i - 1])):
            return None
        frame = self.predicate(i, limit=10, extra={"δέ", "οὖν"})
        if frame is None or self.parses[frame][:4] not in {"3AAI", "3AMI", "3API"}:
            return None
        following = [j for j in self.finite if frame < j <= frame + 29]
        if not following:
            return None
        if (decision := self.temporal_sequence_after_embedded_material(i, frame, following)) is not None:
            return decision
        matrix = following[0]
        if (self.parses[matrix][:4] not in {"3AAI", "3AMI", "3API", "3IAI", "3IPI", "3PAI", "3PPI"}
                or matrix > frame + 18 or any(
                    self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ὡς", "ἀλλά"} or self.pos[j] == "RR"
                    for j in range(frame + 1, matrix)
                )):
            return None
        separated = comma_boundary(self.sources[matrix - 1], self.sources[matrix])
        if self.lemmas[frame] in {"κατέρχομαι", "βαπτίζω", "κρίνω"} and separated:
            return "S", "marked_past_event_frames_following_predicate", [i + 1, frame, matrix]
        if (self.lemmas[frame] in {"προτείνω", "ἀποβαίνω"} and self.lemmas[matrix] in SPEECH_VERBS | OBJECT_CONTROL_VERBS
                and any(self.pos[j] == "P-" or self.pos[j] == "RA" and self.case(j) == "D"
                        for j in range(frame + 1, matrix))):
            return "S", "marked_temporal_sequence_with_unpunctuated_matrix", [i + 1, frame, matrix]
        return None

    def temporal_sequence_after_embedded_material(self, i, frame, following):
        if len(following) >= 2 and self.lemmas[frame] in {"γινώσκω", "ἀκούω", "ὁράω", "ἐπιγινώσκω"}:
            embedded, matrix = following[:2]
            content = next((j for j in range(frame + 1, embedded) if self.lemmas[j] == "ὅτι"), None)
            if (content is not None and self.parses[frame][5] == self.parses[matrix][5]
                    and self.lemmas[matrix] in TEMPORAL_FRAME_VERBS | {"ἔρχομαι", "πορεύομαι"}
                    and comma_boundary(self.sources[matrix - 1], self.sources[matrix])):
                return "S", "temporal_perception_through_embedded_report", [i + 1, frame, content, embedded, matrix]
        if len(following) >= 4 and self.lemmas[frame] == "γεύομαι" and self.pos[frame + 1:frame + 3] == ["RA", "N-"]:
            subject = frame + 2
            negative, _, positive, matrix = following[:4]
            if (self.lemmas[negative - 1:negative + 1] == ["οὐ", "οἶδα"]
                    and self.lemmas[positive] == "οἶδα" and self.parses[negative][5] != self.parses[positive][5]
                    and self.lemmas[matrix] in SPEECH_VERBS | {"φωνέω"}
                    and comma_boundary(self.sources[matrix - 1], self.sources[matrix])):
                resumed = next((j for j in range(matrix + 1, min(self.end, matrix + 9))
                                if self.lemmas[j] == self.lemmas[subject] and self.case(j) == "N"), None)
                if resumed is not None:
                    return "S", "temporal_frame_resumes_same_subject_after_aside", [
                        i + 1, frame, subject, negative, positive, matrix, resumed]
        return None

    def comparison_with_reciprocal_pronouns(self, i):
        first = i - 4 if i >= 4 and self.lemmas[i - 4] == "ὡς" else i
        second = first + 4
        if (not first or second + 1 >= self.end
                or self.lemmas[first + 1:second + 2] != ["ἐγώ", "ὅτι", "κἀγώ", "ὡς", "σύ"]
                or not comma_boundary(self.sources[first + 1], self.sources[first + 2])
                or self.lemmas[first - 1] != "γίνομαι" or self.parses[first - 1][:6] != "2PMD-P"
                or self.parses[second + 1][4:6] != "NP"):
            return None
        other = first if i == second else second
        return "S", "comparison_with_reciprocal_pronouns", sorted([first - 1, first + 1, other, second - 1, second + 1])

    def comparison_with_paired_polarity(self, i):
        first = i - 5 if i >= 5 and self.lemmas[i - 2:i] == ["καί", "οὐ"] else i
        second = first + 5
        if (first < 1 or second + 2 >= self.end
                or self.lemmas[first] != "ὡς" or self.lemmas[first + 3:second + 1] != ["καί", "οὐ", "ὡς"]
                or self.pos[first + 1] != "N-" or self.case(first + 1) != "A"
                or self.parses[first + 2][3:5] != "PN" or self.pos[second + 1:second + 3] != ["RA", "N-"]
                or self.case(second + 2) != "N" or not self.agrees(second + 1, second + 2)):
            return None
        matrix = next((j for j in range(first - 1, max(-1, first - 7), -1)
                       if self.parses[j][3:5] == "PN" and self.agrees(j, first + 2)), None)
        if matrix is not None:
            return "S", "comparative_frames_with_opposite_polarity", sorted({
                matrix, first, first + 1, first + 2, second - 1, second, second + 2} - {i})
        return None

    def comparison_nominal_head(self, i):
        if i + 1 >= self.end or self.lemmas[i + 1] in CARDINALS | ORDINALS:
            return None
        head = i + 1
        if (head + 2 < self.end and self.pos[head:head + 3] == ["RA", "RP", "N-"]
                and self.case(head + 1) == "G" and self.agrees(head, head + 2)):
            return head + 2
        if self.pos[head] == "RA" and head + 1 < self.end and self.agrees(head, head + 1):
            head += 1
            if self.parses[head][3] == "P":
                return head
        if self.pos[head] == "A-" and head + 1 < self.end and self.pos[head + 1] == "N-" and self.agrees(head, head + 1):
            head += 1
        if self.pos[head] in {"N-", "A-", "RP"} and self.lemmas[head] not in CARDINALS | ORDINALS:
            return head
        return None

    def nominal_comparison_after_predicate(self, i, start):
        head = self.comparison_nominal_head(i)
        if head is None or not i or not consecutive(self.sources[i - 1], self.sources[i]):
            return None
        right_end = next((j for j in range(head, min(self.end, head + 14))
                          if consecutive_sentence(self.rows[j])
                          or (j + 1 < self.end and comma_boundary(self.sources[j], self.sources[j + 1]))), None)
        if right_end is None or any(i < j <= right_end for j in self.finite):
            return None
        previous = i - 1
        if (self.lemmas[previous] in {"γίνομαι", "εἰμί", "φαίνω", "φαίνομαι"}
                and self.parses[previous][3] in {"I", "D", "S"}
                and self.case(head) == "N" and self.parses[head][5] == self.parses[previous][5]):
            return "S", "nominal_simile_after_predicate_of_state", [previous, head]
        if (self.pos[previous] == "A-" and self.lemmas[previous] in {"λευκός", "λαμπρός", "ὑγιής", "ὅμοιος"}
                and self.case(head) in {"N", "A", "D", "G"}):
            return "S", "nominal_simile_identifies_comparative_property", [previous, head]
        if self.lemmas[previous] == "ἔρχομαι" and is_finite(self.parses[previous]) and self.lemmas[head] == "κλέπτης":
            recalled = next((j for j in range(previous - 1, max(-1, start - 37), -1)
                             if self.lemmas[j] == "κλέπτης"), None)
            return "S", "motion_compared_to_thief", [previous, head] if recalled is None else [recalled, previous, head]
        return None

    def object_comparison_with_overt_controller(self, i, start):
        head = self.comparison_nominal_head(i)
        if i + 3 < self.end and head == i + 1 and self.case(head) == "A":
            right = range(i + 2, i + 4)
            target = next((j for j in right if self.pos[j] in {"RP", "N-"} and self.case(j) == "A"), None)
            assessment = next((j for j in right if self.lemmas[j] == "ἔχω" and self.parses[j][3] == "I"), None)
            if (assessment == i + 2 and i + 4 < self.end and self.pos[i + 3:i + 5] == ["RA", "N-"]
                    and self.case(i + 4) == "A" and self.agrees(i + 3, i + 4)):
                target = i + 4
            if target is not None and assessment is not None:
                return "S", "preposed_role_comparison_with_overt_object", [head, target, assessment]
        matrix = next((j for j in range(i - 1, max(start - 1, i - 17), -1)
                       if self.pos[j] == "V-" and self.lemmas[j] in OBJECT_CONTROL_VERBS
                       and self.parses[j][3] == "I"), None)
        if matrix is None or head is None or self.case(head) != "A":
            return None
        if any(self.pos[j] in {"RR", "RI"} or j in self.finite for j in range(matrix + 1, i)):
            return None
        target = next((j for j in range(i - 1, matrix, -1) if self.pos[j] in {"N-", "RP"}
                       and self.case(j) == "A" and self.lemmas[j] not in CARDINALS), None)
        if target is None:
            return None
        for j in range(head + 1, min(self.end, head + 10)):
            if (not consecutive(self.sources[j - 1], self.sources[j])
                    or self.pos[j] == "C-" or j in self.finite):
                break
            if self.parses[j][3:5] == "PA" and (self.agrees(j, target) or self.agrees(j, head)):
                return "S", "object_comparison_with_perception_and_participle", [matrix, target, head, j]
        return None

    def comparison_with_repeated_capacity(self, i):
        if i >= 3 and self.pos[i - 2:i] == ["RA", "V-"] and self.parses[i - 1][3:5] == "PN":
            for prior in range(i - 4, max(-1, i - 13), -1):
                if self.lemmas[prior] != "ὡς" or self.lemmas[prior - 1] != "γίνομαι":
                    continue
                head = self.comparison_nominal_head(prior)
                current = self.comparison_nominal_head(i)
                if (head is not None and current is not None and self.lemmas[head + 1:head + 3] == ["καί", "ὁ"]
                        and self.case(head) == self.case(current) == "N" and self.agrees(i - 2, i - 1)
                        and self.agrees(i - 1, current) and self.parses[prior - 1][3] == "D"):
                    return "S", "comparison_in_coordinated_nominal_predications", [prior - 1, prior, head, i - 1, current]
        if self.pos[i + 1:i + 2] != ["N-"] or self.case(i + 1) != "N":
            return None
        for counterpart in range(max(2, i - 16), min(self.end - 1, i + 17)):
            if counterpart == i or self.lemmas[counterpart] != "ὡς" or self.pos[counterpart + 1] != "N-":
                continue
            first, second = sorted((i, counterpart))
            if (self.lemmas[second - 1] != "δέ" or self.pos[second - 2] != "N-" or self.case(second - 2) != "N"
                    or not self.agrees(second - 2, second + 1) or self.case(first + 1) != "N"
                    or any(first < j < second for j in self.finite)):
                continue
            men = next((j for j in range(first - 1, max(0, first - 12), -1)
                        if self.lemmas[j] == "μέν" and self.pos[j - 1] == "N-" and self.agrees(j - 1, first + 1)), None)
            if men is None:
                continue
            description = next((j for j in range(men + 1, first) if self.pos[j] == "A-" and self.agrees(men - 1, j)), None)
            terms = {self.lemmas[j]: j for j in range(men + 1, first) if self.pos[j] == "N-"}
            echo = next((j for j in range(second + 2, min(self.end, second + 10))
                         if self.pos[j] == "N-" and self.lemmas[j] in terms), None)
            if description is not None and echo is not None:
                return "S", "parallel_capacities_with_repeated_nominal_domain", sorted({
                    men - 1, men, description, terms[self.lemmas[echo]], first + 1, second - 2, second - 1, second + 1, echo})
        return None

    def comparison_under_nonfinite_copula(self, i):
        if not i or not consecutive(self.sources[i - 1], self.sources[i]) or self.lemmas[i - 1] != "εἰμί":
            return None
        copula = i - 1
        if self.parses[copula][3] == "N":
            if (self.lemmas[i + 1:i + 3] == ["καί", "ἐμαυτοῦ"] and self.case(i + 2) == "A"
                    and any(self.case(j) == "A" and self.pos[j] == "N-" for j in range(max(0, i - 6), copula))):
                return "S", "explicit_reflexive_benchmark_under_infinitive", [copula, i + 1, i + 2]
            if (i + 2 < self.end and self.pos[i + 1:i + 3] == ["N-", "N-"] and self.case(i + 1) == "G"
                    and self.case(i + 2) in {"A", "N"}):
                return "S", "possessive_capacity_after_infinitive_of_being", [copula, i + 1, i + 2]
        if (i >= 2 and self.lemmas[i - 2] == "τοιοῦτος" and self.parses[copula][3:5] == "PN"
                and (head := self.comparison_nominal_head(i)) is not None and self.agrees(copula, head)):
            return "S", "explicit_correlative_specifies_nominal_description", [i - 2, copula, head]
        return None

    def comparison_with_recalled_authority(self, i, start):
        if not i or i != start:
            return None
        recall = self.predicate(i, limit=6)
        if recall is None or self.parses[recall][3] != "I":
            return None
        earlier = self.preceding_sentence(i, limit=45)
        if self.lemmas[recall] == "προλέγω" and self.parses[recall][:1] == "1":
            speech = next((j for j in self.finite if recall < j <= recall + 8 and self.lemmas[j] == "λέγω"
                           and self.parses[j][:4] == "1PAI" and "πάλιν" in self.lemmas[recall + 1:j]), None)
            left_terms = self.support_term_witnesses(earlier)
            right_terms = self.support_term_witnesses(range((speech or recall) + 1, self.end))
            if speech is not None and len(left_terms.keys() & right_terms.keys()) >= 2:
                return "S", "comparison_reprises_explicit_prior_statement", sorted({
                    recall, speech, *(left_terms[key] for key in left_terms.keys() & right_terms.keys()),
                    *(right_terms[key] for key in left_terms.keys() & right_terms.keys())})
        if self.lemmas[recall] == "εἰσέρχομαι":
            reading = next((j for j in reversed(earlier) if self.lemmas[j] == "ἀναγινώσκω"
                            and any(self.lemmas[k:k + 2] == ["ὅς", "ποιέω"] and self.case(k) == "A"
                                    for k in range(j + 1, min(i, j + 6)))), None)
            if reading is not None:
                return "S", "reported_manner_resumes_earlier_reading_question", [reading, reading + 1, recall]
        if self.lemmas[recall] == "ὑποστέλλω" and self.lemmas[i + 1:i + 2] == ["οὐδείς"]:
            knowing = next((j for j in reversed(earlier) if self.lemmas[j] == "ἐπίσταμαι" and "πῶς" in self.lemmas[j:i]), None)
            if knowing is not None:
                manner = next(j for j in range(knowing + 1, i) if self.lemmas[j] == "πῶς")
                return "S", "reported_manner_resumes_earlier_knowledge_frame", [knowing, manner, i + 1, recall]
        return None

    def comparison_with_repeated_nominal_series(self, i):
        if not i or i + 1 >= self.end:
            return None
        head = i + 1
        if self.pos[head] in {"N-", "A-"} and self.case(head) == "N" and self.parses[i - 1][:1] == "1":
            for other in (i - 3, i + 3):
                if (0 < other < self.end - 1 and self.lemmas[other] == "ὡς"
                        and self.lemmas[other + 1] == self.lemmas[head] and self.agrees(other + 1, head)
                        and self.parses[other - 1][:2] == self.parses[i - 1][:2]
                        and self.parses[other - 1][3:6] == self.parses[i - 1][3:6]
                        and is_finite(self.parses[i - 1])):
                    return "S", "parallel_predicates_repeat_same_nominal_benchmark", sorted([i - 1, head, other - 1, other + 1])
        if self.pos[head] == "N-" and self.case(head) == "A" and self.lemmas[head] in {"πατήρ", "μήτηρ", "ἀδελφός", "ἀδελφή"}:
            controller = next((j for j in range(i - 1, max(-1, i - 13), -1) if self.lemmas[j] == "παρακαλέω"
                               and self.parses[j][:6] == "2PAD-S"), None)
            if controller is not None and any(
                self.lemmas[j] == "ὡς" and self.case(j + 1) == "A"
                and self.lemmas[j + 1] in {"πατήρ", "μήτηρ", "ἀδελφός", "ἀδελφή"}
                for j in (i - 3, i + 3) if controller < j < self.end - 1
            ):
                age = next((j for j in range(i - 1, max(-1, i - 8), -1)
                            if self.pos[j] == "A-" and self.parses[j][7] == "C"
                            and self.lemmas[j] in {"νέος", "πρεσβύτερος"}), None)
                if age is not None:
                    return "S", "comparative_kinship_roles_in_parallel_directive", sorted([controller, age, head])
        if (i >= 3 and self.lemmas[i - 3:i - 1] == ["ἀλλά", "ὡς"]
                and self.pos[head] in {"N-", "A-"} and self.case(head) == "D"
                and self.agrees(head, i - 1) and comma_boundary(self.sources[i - 1], self.sources[i])):
            matrix = next((j for j in range(i - 4, max(-1, i - 12), -1)
                           if self.lemmas[j] in {"λαλέω", "λέγω"} and self.parses[j][3] in {"N", "I"}), None)
            if matrix is not None:
                return "S", "nominal_comparison_expands_preceding_dative_role", [matrix, i - 2, i - 1, head]
        return None

    def comparison_with_shared_person(self, i, start):
        if not i or i + 1 >= self.end:
            return None
        if self.lemmas[i + 1] in {"σεαυτοῦ", "ἑαυτοῦ"} and self.case(i + 1) == "A":
            love = next((j for j in reversed(self.preceding_sentence(i, limit=44))
                         if self.lemmas[j] == "ἀγαπάω" and self.parses[j][3] in {"D", "I", "N"}), None)
            loved = next((j for j in range(i - 1, max(start - 1, i - 6), -1)
                          if self.lemmas[j] in {"πλησίον", "γυνή"}), None)
            if love is not None and loved is not None:
                return "S", "reflexive_benchmark_with_explicit_love_command", sorted([love, loved, i + 1])
        if self.lemmas[i + 1] == "κἀγώ" and self.case(i + 1) == "N":
            before = next((j for j in reversed(self.finite) if max(start, i - 8) <= j < i), None)
            if (before == i - 1 and self.lemmas[before] in {"μένω", "ἐργάζομαι"}
                    and self.parses[before][0] == "3" and consecutive_sentence(self.rows[i + 1])):
                return "S", "first_person_comparison_inherits_predicate", [before, i + 1]
            after = self.predicate(i + 1, limit=5)
            if after is not None and self.parses[after][0] == "1":
                action = next((j for j in range(i - 1, max(-1, i - 10), -1)
                               if self.lemmas[j] == self.lemmas[after] and self.parses[j][3] in {"I", "N"}), None)
                if action is not None:
                    return "S", "first_person_comparison_repeats_predicate", [action, i + 1, after]
        return None

    def comparison_with_bounded_nominal_benchmark(self, i, start):
        if not i:
            return None
        head = self.comparison_nominal_head(i)
        if head is None:
            if (i + 2 < self.end and self.lemmas[i + 1] == "εἷς"
                    and self.case(i + 2) == "G" and self.pos[i + 2] in {"RA", "RD"}
                    and any(self.lemmas[j] in {"περιβάλλω", "ποιέω", "προφήτης"}
                            for j in range(i - 1, max(start - 1, i - 6), -1))):
                return "S", "comparison_with_one_member_of_explicit_group", [i - 1, i + 1, i + 2]
            return None
        if self.case(head) == "A":
            if (i >= 2 and self.pos[i - 1] == "RP" and self.case(i - 1) == "A"
                    and self.lemmas[i - 2] in {"ἀποστέλλω", "ποιέω", "δέχομαι", "ὑποδέχομαι", "προσλαμβάνομαι"}
                    and self.parses[i - 2][3] in {"I", "D"}):
                return "S", "nominal_benchmark_of_explicit_verbal_object", [i - 2, i - 1, head]
            return None
        if self.case(head) == "D":
            recipient = next((j for j in range(head + 1, min(self.end - 2, head + 4))
                              if self.lemmas[j:j + 2] == ["καί", "οὐ"] and self.case(j + 2) == "D"), None)
            matrix = next((j for j in range(i - 1, max(-1, i - 11), -1)
                           if self.lemmas[j] in {"δουλεύω", "ἐργάζομαι"} and self.pos[j] == "V-"), None)
            if recipient is not None and matrix is not None:
                return "S", "dative_comparison_with_opposed_recipients", [matrix, head, recipient + 1, recipient + 2]
            if (head + 1 < self.end and self.parses[head + 1][3:5] == "PD"
                    and self.lemmas[i - 1] == "προσέχω" and self.agrees(head, head + 1)):
                return "S", "dative_comparison_selected_by_attending_verb", [i - 1, head, head + 1]
            return None
        if self.case(head) != "N":
            return None
        matrix = next((j for j in reversed(self.finite) if max(start, i - 9) <= j < i), None)
        if matrix is None or any(is_finite(self.parses[j]) for j in range(i + 1, head + 1)):
            return None
        narrator_comparison = self.lemmas[matrix] in {"λάμπω", "ἐκλάμπω", "μετασχηματίζω", "λογίζομαι", "ἀποχωρίζω"}
        if narrator_comparison and (head + 1 == self.end or not is_finite(self.parses[head + 1])):
            return "S", "nominal_benchmark_identifies_manner_or_appearance", [matrix, head]
        return None

    def comparison_with_repeated_nominal_structure(self, i, start):
        if not i or i + 1 >= self.end:
            return None
        head = self.comparison_nominal_head(i)
        if head is None:
            return None
        if (self.pos[i - 1] == "A-" and self.case(i - 1) == self.case(head) == "N"
                and self.pos[i + 1] == "RA"):
            copula = next((j for j in reversed(self.finite) if max(start, i - 14) <= j < i
                           and self.lemmas[j] in {"γίνομαι", "εἰμί"} and self.parses[j][5] == self.parses[i - 1][5]), None)
            if (copula is not None and not any(copula < j < i for j in self.finite)
                    and any(self.pos[j] == "C-" and self.lemmas[j] == "ὡς" for j in range(copula + 1, min(self.end, i + 10)) if j != i)):
                next_verb = next((j for j in self.finite if head < j <= head + 3), None)
                if next_verb is None or not consecutive(self.sources[head], self.sources[head + 1]):
                    return "S", "paired_comparisons_specify_parallel_predicate_adjectives", [copula, i - 1, head]
        if (i >= 3 and self.case(head) == "A" and self.pos[i - 3:i] == ["RA", "RP", "N-"]
                and self.pos[i + 1:head + 1] == ["RA", "RP", "N-"]
                and self.lemmas[i - 2] == self.lemmas[i + 2] == "ἑαυτοῦ"
                and self.case(i - 1) == "A" and self.agrees(i - 3, i - 1) and self.agrees(i + 1, head)):
            frame = next((j for j in range(i - 4, max(start - 1, i - 15), -1)
                          if self.lemmas[j] in CORRELATIVE_MANNER), None)
            if frame is not None:
                return "S", "comparison_repeats_possessive_structure_under_correlative", [frame, i - 2, i - 1, i + 2, head]
        if self.case(head) == "D" and i == start and self.sources[i - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?")):
            illustration = next((j for j in range(i - 1, max(-1, i - 27), -1)
                                 if self.lemmas[j] == "παραβολή" and self.case(j) == "D"), None)
            if illustration is not None and any(
                self.pos[j] == "RI" and self.case(j) == "D" for j in range(max(0, illustration - 5), illustration)
            ):
                return "S", "elliptical_comparison_answers_request_for_parable", [illustration, i - 1, head]
        if (self.case(head) == "N" and i >= 5 and self.lemmas[i - 1] == "ἀλλά"
                and self.lemmas[i - 5:i - 1].count("οὔτε") == 2):
            copula = next((j for j in self.finite if head < j <= head + 9 and self.lemmas[j] == "εἰμί"
                           and self.parses[j][5] == self.parses[head][5]), None)
            if copula is not None:
                return "S", "preposed_nominal_comparison_with_overt_copula", [i - 1, head, copula]
        if i == start and self.lemmas[head] == "ἄνθρωπος" and self.lemmas[head + 1:head + 2] == ["ἀπόδημος"]:
            vigil = next((j for j in reversed(self.preceding_sentence(i)) if self.lemmas[j] == "ἀγρυπνέω"
                          and self.parses[j][3] == "D"), None)
            appointment = next((j for j in self.finite if head < j < head + 27
                                and self.lemmas[j:j + 3] == ["ἐντέλλομαι", "ἵνα", "γρηγορέω"]), None)
            if vigil is not None and appointment is not None:
                return "S", "narrative_comparison_illustrates_preceding_watchfulness_directive", [
                    vigil, head, head + 1, appointment, appointment + 2]
        return None

    def comparison_with_explicit_dependent_frame(self, i, start):
        if not i or i + 2 >= self.end:
            return None
        if i >= 3 and self.lemmas[i - 2] == "μή" and self.lemmas[i - 1] in {"πως", "πώς"}:
            feared = next((j for j in range(i - 3, max(-1, i - 8), -1)
                           if self.lemmas[j] == "φοβέομαι" and self.parses[j][3] == "I"), None)
            comparison = self.predicate(i, limit=8)
            if feared is not None and comparison is not None and self.parses[comparison][1:4] in {"AAI", "AMI"}:
                consequence = next((j for j in self.finite if comparison < j <= comparison + 11
                                    and self.parses[j][2:4] == "PS"
                                    and comma_boundary(self.sources[j - 1], self.sources[j])), None)
                if consequence is not None:
                    return "S", "comparison_nested_between_fear_marker_and_subjunctive", [
                        feared, i - 2, i - 1, comparison, consequence]
        head = self.comparison_nominal_head(i)
        if head is None:
            return None
        if (i > start and self.case(head) == "D" and self.pos[i + 1] == "RA" and self.case(i - 1) == "D"
                and self.pos[i - 1] == "N-" and not any(start <= j < i for j in self.finite)):
            earlier = self.preceding_sentence(start, limit=28)
            submission = next((j for j in reversed(earlier) if self.lemmas[j:j + 2] == ["ὑποτάσσω", "ἀλλήλων"]
                               and self.parses[j][3:5] == "PN" and self.case(j + 1) == "D"), None)
            if submission is not None and head + 1 < self.end and comma_boundary(self.sources[head], self.sources[head + 1]):
                return "S", "elliptical_dative_comparison_inherits_preceding_submission", [
                    submission, submission + 1, i - 1, i + 1, head]
        if (self.lemmas[head] == "πατήρ" and self.case(head) == "N" and head + 3 < self.end
                and self.lemmas[head + 1:head + 3] == ["τέκνον", "ἑαυτοῦ"]
                and self.case(head + 1) == "A" and self.case(head + 2) == "G"
                and self.parses[head + 3][3:6] == "PNP" and self.lemmas[head + 3] == "παρακαλέω"):
            return "S", "parent_child_comparison_with_explicit_participial_action", [head, head + 1, head + 2, head + 3]
        return None

    def comparison_applying_prior_reception(self, i):
        received = self.predicate(i, limit=8, extra=POSTPOSITIVES)
        if (received is None or received + 2 >= self.end or self.lemmas[received] != "παραλαμβάνω"
                or self.parses[received][:6] != "2AAI-P"
                or self.pos[received + 1:received + 3] != ["RA", "N-"] or self.case(received + 2) != "A"):
            return None
        subject = received + 2
        application = next((j for j in range(subject + 1, min(self.end, subject + 8))
                            if self.lemmas[j] == "ἐν" and comma_boundary(self.sources[j - 1], self.sources[j])), None)
        if (application is None or application + 2 >= self.end or self.lemmas[application + 1] != "αὐτός"
                or self.parses[application + 1][4] != "D"
                or self.parses[application + 1][5:7] != self.parses[subject][5:7]
                or self.lemmas[application + 2] != "περιπατέω" or self.parses[application + 2][:6] != "2PAD-P"):
            return None
        previous = next((j for j in reversed(self.preceding_sentence(i))
                         if self.lemmas[j] == self.lemmas[subject] and self.pos[j] == "N-"), None) if i else None
        anchors = [received, subject, application + 1, application + 2]
        if previous is not None:
            anchors.insert(0, previous)
        return "S", "comparison_applying_prior_reception", anchors

    def comparison_under_correction(self, i):
        for adversative in range(max(0, i - 1), min(self.end - 1, i + 12)):
            match = self.matched_corrective_comparison(adversative)
            if match is None:
                continue
            negative, first, second, heads = match
            if i in {first, second}:
                paired = second if i == first else first
                return "S", "comparison_balanced_under_correction", sorted([negative, adversative, paired, *heads])
        return None

    def comparison_with_parallel_frames(self, i, start):
        lower = (self.left_start(start - 1) if start and comma_boundary(self.sources[start - 1], self.sources[start])
                 else start)
        for first in range(max(lower, i - 12), i + 1):
            if self.lemmas[first] != "ὡς":
                continue
            second = next((j for j in range(first + 3, min(self.end, first + 13))
                           if self.lemmas[j] == "ὡς"), None)
            if second is None or i not in {first, second}:
                continue
            # A shared distributive phrase or an overt καί identifies two members of one comparison.
            parallel = (self.lemmas[second - 1] == "καί" or
                        (first > start and self.lemmas[first - 1] == self.lemmas[second - 1] == "ἕκαστος"))
            if not parallel:
                continue
            counterpart = first if i == second else second
            before = [j for j in self.finite if first < j < second]
            if len(before) != 1:
                continue
            if (decision := self.explicit_comparison_pair(second)) is not None:
                return "S", "parallel_frames_with_shared_correlative", sorted({counterpart, before[0], *decision[2]})
            match = next((j for j in range(second + 3, min(self.end, second + 13))
                          if self.lemmas[j] in CORRELATIVE_MANNER
                          and comma_boundary(self.sources[j - 1], self.sources[j])), None)
            if match is None or not (self.pos[second + 1] == "N-" and self.case(second + 1) == "N"):
                continue
            adjective = match - 1
            matrix = self.predicate(match, limit=8)
            if (self.pos[adjective] == "A-" and self.agrees(second + 1, adjective) and matrix is not None
                    and not any(second < j < match for j in self.finite)):
                return "S", "parallel_frames_with_shared_correlative", [counterpart, before[0],
                                                                        second + 1, adjective, match, matrix]
        return None

    def mirrored_nominal_comparison(self, i, start):
        first = i - 6 if i - 6 >= start and self.lemmas[i - 6] == "ὡς" else i
        second = first + 6
        if (second + 2 >= self.end or self.lemmas[first + 3] != "καί" or self.lemmas[second] != "ὡς"
                or self.lemmas[first + 1:first + 3] != self.lemmas[first + 4:second]):
            return None
        left = (first + 1, first + 2)
        right = (second + 1, second + 2)
        if not all({self.pos[a], self.pos[b]} == {"A-", "N-"} and self.agrees(a, b) for a, b in (left, right)):
            return None
        original = next((j for j in range(first - 2, max(start - 1, first - 8), -1)
                         if {self.lemmas[j], self.lemmas[j + 1]} == {self.lemmas[k] for k in right}
                         and self.agrees(j, j + 1)), None)
        if original is not None:
            other = first if i == second else second
            return "S", "comparison_with_mirrored_nominal_phrases", [original, original + 1, *left, other, *right]
        return None

    def comparison_with_repeated_property(self, i, start):
        if i + 1 >= self.end or self.pos[i + 1] != "N-" or self.case(i + 1) != "N":
            return None
        property_word = i - 1
        if (property_word >= start and self.pos[property_word] == "A-" and self.case(property_word) == "N"
                and i + 2 < self.end and self.pos[i + 2] == "A-" and self.agrees(i + 1, i + 2)
                and self.lemmas[property_word] == self.lemmas[i + 2]):
            return "S", "comparison_repeating_predicate_adjective", [property_word, i + 1, i + 2]
        if (start == i and i >= 4 and comma_boundary(self.sources[i - 1], self.sources[i])
                and self.rows[i - 3].get("context", {}).get("conjunctive_type", {}).get("pattern")
                == "comparison_repeating_predicate_adjective"):
            return "S", "comparison_continuing_explicit_property", [i - 4, i - 3, i + 1]
        return None

    def comparison_with_repeated_benchmark(self, i, start):
        if (i + 3 >= self.end or self.pos[i + 1:i + 4] != ["RA", "N-", "RP"] or self.case(i + 1) != "N"
                or self.case(i + 3) != "G" or not self.agrees(i + 1, i + 2)):
            return None
        local = next((j for j in reversed(self.finite) if max(start, i - 6) <= j < i
                      and self.lemmas[j] in {"εἰμί", "γίνομαι"}), None)
        if local is None and self.lemmas[start] == "καί":
            # The second comparison can inherit the same copula across a comma.
            local = next((j for j in range(start - 1, max(-1, start - 9), -1)
                          if self.rows[j].get("context", {}).get("conjunctive_type", {}).get("pattern")
                          == "comparison_resuming_preceding_benchmark"), None)
        if local is None:
            return None
        previous = next((j for j in range(local - 3, max(-1, local - 25), -1)
                         if self.lemmas[j] == "ὑπέρ" and self.pos[j + 1:j + 3] == ["RA", "N-"]
                         and self.case(j + 2) == "A" and self.lemmas[j + 2] == self.lemmas[i + 2]), None)
        if previous is not None:
            return "S", "comparison_resuming_preceding_benchmark", [previous, previous + 2, local, i + 2]
        return None

    def reported_manner_clause(self, i, start):
        right = self.predicate(i, limit=9)
        if right is None or self.parses[right][3] != "I":
            return None
        main = next((j for j in reversed(self.finite) if max(start, i - 14) <= j < i), None)
        if main is None:
            return None
        if (main == i - 1 and self.lemmas[right] in {"οἶδα", "ἐπίσταμαι"}
                and self.parses[main][3] == "D" and self.parses[main][0] == self.parses[right][0]
                and self.parses[main][5] == self.parses[right][5]):
            return "S", "manner_clause_with_matching_directive_addressee", [main, right]
        if self.lemmas[main] in {"ἀναμιμνῄσκω", "μιμνῄσκομαι"} and self.lemmas[right] in SPEECH_VERBS:
            words = next((j for j in range(main + 1, i) if self.lemmas[j] == "ῥῆμα"
                         and self.pos[j] == "N-" and self.case(j) in {"A", "G"}), None)
            if words is not None:
                return "S", "manner_clause_recalling_explicit_statement", [main, words, right]
        if self.lemmas[main] in {"ἀπαγγέλλω", "διηγέομαι", "ἐξηγέομαι"} and self.lemmas[i - 1] == "καί":
            return "S", "manner_clause_selected_by_report", [main, i - 1, right]
        return None

    def temporal_state_with_directive(self, i, start):
        if (self.pos[i + 1:i + 4] != ["RA", "N-", "V-"] or self.case(i + 2) != "A"
                or self.lemmas[i + 3] != "ἔχω" or self.parses[i + 3][:6] != "2PAI-P"):
            return None
        state = i + 3
        time = next((j for j in range(i - 1, max(-1, i - 40), -1)
                     if self.lemmas[j] == "χρόνος" and self.case(j) == "A"
                     and self.lemmas[max(0, j - 2):j] == ["ἔτι", "μικρός"]), None)
        if time is None:
            return None
        if i > start and self.parses[i - 1][:6] == "2PAD-P":
            return "S", "temporal_state_with_explicit_duration_and_directive", [time - 2, time, i - 1, i + 2, state]
        if state + 1 < self.end and comma_boundary(self.sources[state], self.sources[state + 1]):
            directive = self.predicate(state, limit=7)
            earlier = next((j for j in range(i - 1, time, -1)
                            if self.lemmas[j:j + 4] == self.lemmas[i:state + 1]), None)
            if directive is not None and self.parses[directive][:6] == "2PAD-P" and earlier is not None:
                return "S", "temporal_directive_resumes_explicit_duration", [time, earlier, i + 2, state, directive]
        return None

    def comparison_with_participial_frame(self, i, start):
        participle = next((j for j in range(i + 1, min(self.end, i + 9)) if self.pos[j] == "V-"), None)
        if (participle is None or self.parses[participle][3] != "P"
                or not all(consecutive(self.sources[j - 1], self.sources[j]) for j in range(i + 1, participle + 1))
                or any(self.pos[j] in {"RR", "RI"} or self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ὡς"}
                       for j in range(i + 1, participle))):
            return None
        left = next((j for j in reversed(self.finite) if max(start, i - 19) <= j < i), None)
        if self.case(participle) == "G":
            for subject in range(i + 1, min(self.end, participle + 4)):
                if (self.pos[subject] in {"N-", "RP", "A-"} and self.agrees(subject, participle)
                        and not any(self.pos[j] == "P-" for j in range(i + 1, subject))):
                    matrix = left if left is not None else next(
                        (j for j in self.finite if max(participle, subject) < j <= participle + 9), None)
                    if matrix is not None:
                        return "S", "comparison_with_genitive_participial_frame", sorted([matrix, subject, participle])
        if left is None:
            return None
        if self.lemmas[participle] == "μέλλω":
            complement = next((j for j in range(participle + 1, min(self.end, participle + 6))
                               if self.parses[j][3] == "N"), None)
            if complement is not None:
                return "S", "comparison_with_prospective_participle_and_infinitive", [left, participle, complement]
        if (self.parses[participle][1] == "F" and self.case(participle) == "N"
                and self.parses[participle][5] == self.parses[left][5]):
            return "S", "comparison_with_prospective_participle", [left, participle]
        return None

    def temporal_with_modal_particle(self, i, start):
        if self.lemmas[i + 1:i + 2] != ["ἄν"]:
            return None
        time = self.predicate(i + 1, limit=7, extra=POSTPOSITIVES)
        if time is None or self.parses[time][3] != "S":
            return None
        if self.lemmas[time] in TEMPORAL_FRAME_VERBS:
            matrix = next((j for j in self.finite if time < j <= time + 8
                           and self.parses[j][:2] == self.parses[time][0] + "F"
                           and self.parses[j][3] == "I" and self.parses[j][5] == self.parses[time][5]), None)
            if matrix is not None:
                return "S", "prospective_temporal_frame_with_future_matrix", [i + 1, time, matrix]
        if (i - 2 >= start and self.lemmas[i - 2:i] == ["ἐλπίζω", "πέμπω"]
                and self.parses[i - 1][3] == "N"):
            prompt = next((j for j in range(time + 1, min(self.end, time + 9))
                           if self.lemmas[j] in {"ἐξαυτῆς", "εὐθέως", "εὐθύς"}), None)
            if prompt is not None:
                return "S", "prospective_temporal_frame_with_overt_promptness", [i - 2, i - 1, i + 1, time, prompt]
        return None

    def temporal_after_perception(self, frame):
        if (self.lemmas[frame] not in {"ἀκούω", "βλέπω", "γινώσκω", "θεωρέω", "ὁράω"}
                or self.parses[frame][1] != "A"):
            return None
        comma = next((j for j in range(frame + 1, min(self.end, frame + 21))
                      if comma_boundary(self.sources[j - 1], self.sources[j])), None)
        if comma is None:
            return None
        matrix = next((j for j in self.finite if comma <= j < comma + 12), None)
        if matrix is None or self.parses[matrix][3] != "I":
            return None
        embedded = [j for j in self.finite if frame < j < comma]
        if embedded:
            if (self.lemmas[comma] not in {"τότε", "εὐθέως", "εὐθύς"} or len(embedded) != 1
                    or "ὅτι" not in self.lemmas[frame + 1:embedded[0]]):
                return None
        elif not (self.lemmas[comma] in {"τότε", "εὐθέως", "εὐθύς"} or self.parses[matrix][1] in "AIY"
                  or self.lemmas[matrix] in SPEECH_VERBS):
            return None
        if any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"} or self.pos[j] == "RR" for j in range(comma, matrix)):
            return None
        return "S", "temporal_frame_with_perception_and_response", sorted({frame, *embedded, comma, matrix})

    def temporal_with_unpunctuated_speech(self, i, frame):
        if (self.lemmas[i + 1] not in {"δέ", "οὖν"}
                or self.lemmas[frame] not in TEMPORAL_FRAME_VERBS | {"ἐμπίμπλημι", "παύω", "προτείνω"}):
            return None
        speech = next((j for j in self.finite if frame < j <= frame + 7), None)
        if (speech is None or self.lemmas[speech] not in SPEECH_VERBS or self.parses[speech][3] != "I"
                or any(self.pos[j] in {"C-", "RR", "RI"} for j in range(frame + 1, speech))):
            return None
        introduction = next((j for j in range(speech, min(self.end, speech + 6))
                             if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("·")), None)
        if introduction is not None:
            return "S", "temporal_frame_with_following_speech", sorted({frame, speech, introduction})
        return None

    def temporal_with_presentative(self, dependent):
        if self.lemmas[dependent] not in {"ἀπορέω", "διαπορέω"} or self.parses[dependent][1] != "I":
            return None
        presentative = next((j for j in range(dependent + 3, min(self.end, dependent + 17))
                             if self.lemmas[j] == "ἰδού"
                             and comma_boundary(self.sources[j - 1], self.sources[j])), None)
        if presentative is None:
            return None
        embedded = [j for j in self.finite if dependent < j < presentative]
        matrix = self.predicate(presentative, limit=17)
        if (embedded and self.parses[embedded[0]][3] in {"O", "S"}
                and "τίς" in self.lemmas[dependent + 1:embedded[0]]
                and matrix is not None and self.parses[matrix][:4] in {"3AAI", "3AMI", "3API"}):
            return "S", "temporal_frame_with_presented_event", [dependent, embedded[0], presentative, matrix]
        return None

    def recalled_temporal_directive(self, i, dependent, then):
        goal = then - 1
        if self.pos[goal - 2:then] != ["P-", "RA", "N-"] or self.lemmas[goal - 2] != "εἰς":
            return None
        # An anaphoric speech frame separates the directive from its fulfillment.
        speech = next((j for j in range(i - 1, max(-1, i - 13), -1)
                       if self.lemmas[j] in SPEECH_VERBS and self.parses[j][3] == "P"
                       and "οὗτος" in self.lemmas[max(0, j - 3):j]), None)
        if speech is None:
            return None
        directive = next((j for j in range(speech - 4, max(-1, speech - 27), -1)
                          if self.parses[j][3] == "D" and self.lemmas[j] == self.lemmas[dependent]
                          and self.lemmas[j + 1:j + 4] == self.lemmas[goal - 2:then]), None)
        if directive is not None:
            return [directive, directive + 3, speech, goal]
        return None

    def repeated_nominal_predicate(self, i, start):
        copula = next((j for j in self.finite if start <= j < i), None)
        if copula is None or self.lemmas[copula] != "εἰμί" or self.pos[copula + 1] != "N-":
            return None
        predicate = copula + 1
        if self.case(predicate) != "N" or self.lemmas[i + 1:i + 2] != ["καί"]:
            return None
        head = i + 3
        if (head + 3 < self.end and self.pos[head - 1:head + 4] == ["RA", "N-", "N-", "RA", "N-"]
                and self.case(head) == "N" and self.lemmas[head + 1] == self.lemmas[predicate]
                and self.case(head + 3) == "G"):
            return "S", "comparison_repeating_nominal_predicate", [copula, predicate, head, head + 1]
        return None

    def comparison_repeating_nominal_head(self, i, start):
        if self.pos[i + 1:i + 2] != ["N-"] or self.case(i + 1) not in {"N", "A", "D"}:
            return None
        compared = i + 1
        modifier = compared + 1
        if (modifier >= self.end or not (self.pos[modifier] == "N-" and self.case(modifier) == "G"
                                        or self.pos[modifier] == "A-" and self.agrees(compared, modifier))):
            return None
        for head in range(i - 1, max(start - 1, i - 10), -1):
            if (self.lemmas[head] in NEGATION | {"ὡς"} or head in self.finite
                    or self.pos[head] in {"RR", "RI"}):
                return None
            if (self.pos[head] == "N-" and self.lemmas[head] == self.lemmas[compared]
                    and self.case(head) == self.case(compared)):
                return "S", "comparison_repeating_nominal_head", [head, compared, modifier]
        return None

    def comparison_with_citation(self, i, start):
        written = self.predicate(i, limit=9, extra=POSTPOSITIVES | {"καί"})
        if written is None:
            return None
        explicit = self.lemmas[written] == "γράφω" and self.parses[written][:4] == "3XPI"
        if self.lemmas[written] == "λέγω" and self.parses[written][:4] == "3PAI":
            explicit = (self.lemmas[i + 1:written - 1] == ["καί", "ἐν", "ὁ"]
                        and self.pos[written - 1] == "N-" and self.sources[written - 1]["lemma"][:1].isupper()
                        and self.case(written - 1) == "D"
                        and self.sources[written]["text"].translate(APPARATUS_MARKS).endswith("·"))
        if not explicit:
            return None
        premise = next((j for j in reversed(self.finite) if max(0, i - 23) <= j < i), None)
        if premise is not None and (premise >= start or i == start):
            return "S", "comparison_with_scriptural_citation", [premise, written]
        return None

    def elliptical_comparison_resuming_verb(self, i, match, predicate):
        if not (predicate == i + 3 and match == predicate + 3 and match + 5 < self.end
                and self.lemmas[match + 1] == "καί"):
            return None
        subjects = (i + 1, match + 2)
        complements = (predicate + 1, match + 4)
        if (all(self.pos[j:j + 2] == ["RA", "N-"] and self.case(j) == "N"
                and self.agrees(j, j + 1) for j in subjects)
                and all(self.pos[j:j + 2] == ["RA", "N-"] and self.case(j) == "D"
                        and self.agrees(j, j + 1) for j in complements)):
            anchors = [subjects[0] + 1, predicate, complements[0] + 1, match, subjects[1] + 1, complements[1] + 1]
            return "S", "comparison_with_elliptical_matrix_predicate", anchors
        return None

    def explicit_comparison_pair(self, i):
        for match in range(i + 2, min(self.end, i + 26)):
            if self.lemmas[match] not in CORRELATIVE_MANNER:
                continue
            if not comma_boundary(self.sources[match - 1], self.sources[match]):
                if comparison := self.unpunctuated_comparison_pair(i, match):
                    return comparison
                continue
            if any(self.lemmas[j] in {"ἵνα", "ὅτι", "ὅταν", "εἰ", "ἐάν", "ἀλλά", "ὡς", "καθάπερ"}
                   or consecutive_sentence(self.rows[j]) for j in range(
                       i + (2 if self.lemmas[i + 1] == "ἐάν" else 1), match)):
                return None
            left = [j for j in self.finite if i < j < match]
            after = self.predicate(match, limit=11, extra={"καί", "δέ"})
            if len(left) == 1 and self.parses[left[0]][3] in {"I", "S"}:
                if after is not None:
                    return "S", "comparison_with_following_correlative", [left[0], match, after]
                if (elliptical := self.elliptical_comparison_resuming_verb(i, match, left[0])) is not None:
                    return elliptical
                if (elliptical := self.comparison_resuming_genitive(i, match, left[0])) is not None:
                    return elliptical
            if (not left and self.lemmas[match + 1:match + 2] == ["καί"]
                    and self.pos[i + 1] in {"RA", "P-"} and match + 2 < self.end
                    and self.pos[match + 2] == self.pos[i + 1]):
                return "S", "elliptical_comparison_with_correlative", [i + 1, match, match + 2]
            return None
        return None

    def unpunctuated_comparison_pair(self, i, match):
        if not all(consecutive(self.sources[j - 1], self.sources[j]) for j in range(i + 1, match + 1)):
            return None
        if (match == i + 4 and self.pos[i + 1:match] == ["N-", "P-", "N-"]
                and self.case(i + 1) == "N" and self.prepositional_complement(i + 2, match) == i + 3
                and match + 1 < self.end and self.parses[match + 1][:4] in {"3PAI", "3PMI", "3PPI"}):
            return "S", "nominal_simile_with_following_correlative", [i + 1, i + 2, i + 3, match, match + 1]
        opening = self.predicate(i, limit=5, extra={"γάρ"})
        if (opening is None or opening >= match or self.lemmas[opening] != "διαμαρτύρομαι"
                or match + 6 >= self.end or self.lemmas[match + 2] != "δέω"
                or self.parses[match + 2][:6] != "3PAI-S" or self.pos[match + 1] != "RP"
                or self.case(match + 1) != "A" or self.lemmas[match - 2] != "εἰς"
                or self.lemmas[match + 3:match + 5] != ["καί", "εἰς"]
                or self.lemmas[match + 6] != "μαρτυρέω" or self.parses[match + 6][3] != "N"
                or self.case(match - 1) != "A" or self.case(match + 5) != "A"):
            return None
        return "S", "comparison_repeating_testimony_in_new_location", [
            opening, match - 2, match - 1, match, match + 2, match + 4, match + 5, match + 6]

    def comparison_resuming_genitive(self, i, match, copula):
        if (copula != i + 2 or self.lemmas[copula] != "εἰμί" or self.pos[i + 1] not in {"N-", "A-"}
                or self.case(i + 1) != "N" or match != copula + 3 or match + 3 >= self.end
                or self.lemmas[match + 1] != "καί"
                or self.pos[copula + 1:match] != ["RA", "N-"]
                or self.pos[match + 2:match + 4] != ["RA", "N-"]):
            return None
        first, second = copula + 2, match + 3
        if all(self.case(j) == "G" and self.agrees(j - 1, j) for j in (first, second)):
            return "S", "comparison_resuming_copular_genitive", [i + 1, copula, first, match, second]
        return None

    def comparison_with_preceding_correlative(self, i):
        if (i < 2 or i + 2 >= self.end or self.lemmas[i - 2] not in CORRELATIVE_MANNER
                or self.parses[i - 1][3] not in {"I", "D"} or self.lemmas[i + 1] not in NEGATION):
            return None
        if (self.pos[i + 2] == "D-" and i + 3 < self.end
                and not consecutive(self.sources[i + 2], self.sources[i + 3])):
            return "S", "manner_correlative_with_negated_adverb", [i - 2, i - 1, i + 1, i + 2]
        if (i + 3 < self.end and self.pos[i + 2] == "N-" and self.case(i + 2) == "A"
                and self.parses[i + 3][3:5] == "PN" and self.parses[i + 3][5] == self.parses[i - 1][5]):
            return "S", "manner_correlative_with_negated_participle", [i - 2, i - 1, i + 1, i + 2, i + 3]
        return None

    def comparison_in_parallel_datives(self, i):
        if (i < 2 or self.lemmas[i - 2] != "εἴτε" or self.pos[i - 1] != "N-"
                or self.case(i - 1) != "D"):
            return None
        other = next((j for j in (i - 4, i + 4)
                      if 2 <= j < self.end and self.lemmas[j - 2] == "εἴτε" and self.lemmas[j] == "ὡς"
                      and self.pos[j - 1] == "N-" and self.case(j - 1) == "D"), None)
        if other is None:
            return None
        participles = []
        for marker in (i, other):
            head = marker + 1
            if complement := self.prepositional_complement(head, self.end):
                head = complement + 1
            if head >= self.end or self.parses[head][3:5] != "PD" or not self.agrees(marker - 1, head):
                return None
            participles.append(head)
        return "S", "capacity_in_parallel_dative_phrases", sorted([i - 2, i - 1, other - 2, other - 1,
                                                                    other, *participles])

    def split_hypothetical_comparison(self, start, opening):
        """Follow ὡς ἐάν when the next editorial clause opens with οὕτως."""
        response = opening + 1
        if (response >= self.end or self.lemmas[response] not in CORRELATIVE_MANNER
                or not self.sources[opening]["text"].translate(APPARATUS_MARKS).endswith("·")):
            return
        matrix = self.predicate(response, limit=9, extra=POSTPOSITIVES | {"καί"})
        if (matrix is None or self.parses[matrix][3] != "I"
                or any(consecutive_sentence(self.rows[j]) for j in range(response, matrix))):
            return
        for i in range(max(start, opening - 13), opening):
            if (self.pos[i] != "C-" or self.lemmas[i:i + 2] != ["ὡς", "ἐάν"]
                    or self.rows[i]["base_tag"] or not self.across_passage_break(i, response)):
                continue
            frame = self.predicate(i + 1, limit=opening - i)
            if (frame is not None and self.parses[frame][3] == "S"
                    and not any(frame < j <= opening for j in self.finite)):
                self.assign_passage(i, "S", "hypothetical_comparison_with_resumed_correlative",
                                    [i + 1, frame, response, matrix])

    def split_temporal_speech(self, start, opening):
        quote, reply = opening + 1, opening + 3
        if (reply >= self.end or not self.sources[opening]["text"].translate(APPARATUS_MARKS).endswith("·")
                or self.lemmas[quote] != "ἐγώ" or self.case(quote) != "N"
                or self.parses[quote + 1][:6] != "1PAI-S"
                or not comma_boundary(self.sources[reply - 1], self.sources[reply])
                or self.parses[reply][:4] not in {"3AAI", "3AMI", "3API"}
                or self.lemmas[reply] not in TEMPORAL_FRAME_VERBS):
            return
        for i in range(max(start, opening - 9), opening):
            if self.pos[i] != "C-" or self.lemmas[i] != "ὡς" or self.left_start(i) != i:
                continue
            speech = self.predicate(i, limit=7, extra=POSTPOSITIVES)
            if speech is None or speech > opening or self.lemmas[speech] not in SPEECH_VERBS:
                continue
            anchors = [speech, quote, quote + 1, reply]
            if not self.rows[i]["base_tag"]:
                self.assign_passage(i, "S", "temporal_frame_with_embedded_direct_speech", anchors)
            particle = i + 1
            if self.lemmas[particle] != "οὖν" or self.pos[particle] != "C-" or self.rows[particle]["base_tag"]:
                continue
            earlier = next((j for j in range(i - 2, max(0, i - 40), -1)
                            if self.lemmas[j:j + 2] == self.lemmas[quote:quote + 2]
                            and consecutive_sentence(self.rows[j - 1])
                            and self.across_passage_break(particle, j)), None)
            if earlier is not None:
                self.assign_passage(particle, "H", "resumption_with_repeated_direct_speech", [earlier, earlier + 1, *anchors])

    def supporting_passage(self, i, start):
        if not start or not 0 < i - start <= 5:
            return None
        left = self.prior_clause(start)
        if self.sources[start - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?")):
            return None
        linked_support = (self.support_resuming_named_referent(i, start) or self.support_with_explicit_example(i, start)
                          or self.support_with_anaphoric_directive(i, start) or self.support_specifying_struggle(i, start)
                          or self.support_with_verbless_contrast(i, start) or self.support_for_directive_series(i, start)
                          or self.support_with_warning_after_exhortation(i, start))
        if linked_support is not None:
            return linked_support
        premise = next((j for j in reversed(left) if j in self.finite), None)
        if premise is None or not self.across_passage_break(i, premise):
            return None
        verb = next((j for j in self.finite if start <= j <= start + 16), None)
        if verb is None or self.parses[verb][3] != "I" or self.lemmas[start] in SUBORDINATE_MARKERS | {"εἰ", "ὡς"}:
            return None
        clause_end = next((j for j in range(verb, self.end - 1)
                           if not consecutive(self.sources[j], self.sources[j + 1])), self.end - 1)
        if self.sources[clause_end]["text"].translate(APPARATUS_MARKS).endswith((";", "?")):
            return None
        written = (self.lemmas[verb] == "γράφω" and self.parses[verb][1:3] in {"XP", "AP"}
                   or (self.lemmas[verb] == "λέγω" and "γραφή" in self.lemmas[start:verb + 6]))
        if written and not any(self.lemmas[j] in {"τίς", "πῶς", "ἆρα"} for j in range(start, verb)):
            return "S", "scriptural_support_across_passage", [premise, verb]
        if (support := self.support_repeating_topic(i, start, verb)) is not None:
            return support
        if (self.parses[premise][:4] in {"1PAS", "1AAS", "1PMS", "1AMS"}
                and self.parses[premise][5] == "P"
                and not any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ὥστε"} for j in left if j < premise)
                and self.lemmas[verb] not in SPEECH_VERBS):
            return "S", "support_for_preceding_hortatory_clause", [premise, verb]
        return None

    def explicit_support_marker(self, i, start):
        if not start or not 0 < i - start <= 4:
            return None
        earlier = self.preceding_sentence(start, limit=34)
        if not earlier:
            return None
        if i == start + 1:
            if citation := self.support_from_written_citation(i, start, earlier):
                return citation
            if anaphor := self.support_from_demonstrative(i, start, earlier):
                return anaphor
        return (self.support_explaining_fear_or_constraint(i, start, earlier)
                or self.support_using_rhetorical_question(i, start, earlier)
                or self.support_expanding_reported_claim(i, start, earlier)
                or self.support_explicitly_repeating_polarized_pair(i, start, earlier)
                or self.support_reporting_testimony_or_fulfillment(i, start, earlier)
                or self.support_with_predicate_of_value_or_time(i, start, earlier))

    def support_from_written_citation(self, i, start, earlier):
        if self.lemmas[start] != "γράφω" or self.parses[start][:4] not in {"3XPI", "3API"}:
            return None
        if i + 1 == self.end:
            return None
        quotation = i + 1
        if self.lemmas[quotation] == "ὅτι":
            quotation += 1
        elif not self.sources[i]["text"].translate(APPARATUS_MARKS).endswith("·"):
            return None
        if quotation >= self.end:
            return None
        end = next((j for j in range(quotation, min(self.end, quotation + 23))
                    if consecutive_sentence(self.rows[j])), min(self.end, quotation + 23) - 1)
        predicate = next((j for j in self.finite if quotation <= j <= end), None)
        if (predicate is None and quotation + 1 <= end and self.pos[quotation] == "RA"
                and self.parses[quotation + 1][3] == "P" and self.agrees(quotation, quotation + 1)):
            predicate = quotation + 1
        premise = next((j for j in reversed(earlier) if j in self.finite), None)
        if predicate is not None and premise is not None:
            return "S", "support_from_explicit_written_citation", sorted({premise, start, quotation, predicate})
        return None

    def support_from_demonstrative(self, i, start, earlier):
        if i + 2 >= self.end or self.lemmas[start] not in {"οὗτος", "ἰδού"}:
            return None
        directive = next((j for j in reversed(earlier) if self.parses[j][3] == "D"), None)
        if (self.lemmas[start] == "ἰδού" and directive is not None
                and self.pos[i + 1:i + 3] == ["RA", "N-"] and self.agrees(i + 1, i + 2)
                and self.lemmas[i + 2] == "μισθός"):
            return "S", "presentative_reward_explains_preceding_directive", [directive, start, i + 2]
        if self.lemmas[start] != "οὗτος":
            return None
        if (directive is not None and self.lemmas[i + 1] == "ποιέω" and self.case(start) == "A"
                and self.parses[i + 1][3:5] == "PN"):
            consequence = self.predicate(i + 1, limit=9, extra={"καί"})
            if (consequence is not None and self.parses[consequence][1:4] in {"FAI", "FMI", "FPI"}
                    and self.parses[directive][0] == self.parses[consequence][0]
                    and self.parses[directive][5] == self.parses[consequence][5]):
                return "S", "anaphoric_action_gives_ground_for_directive", [directive, start, i + 1, consequence]
        if (self.parses[start][4:7] == "NPN" and self.parses[i + 2][3:7] == "PNPN"
                and self.lemmas[i + 1] == "σύ" and self.case(i + 1) == "D"
                and self.lemmas[i + 2] == "ὑπάρχω"):
            items = [j for j in earlier if self.lemmas[j:j + 2] == ["ἐν", "δέ"]
                     and self.pos[j + 2:j + 4] == ["RA", "N-"] and self.case(j + 3) == "D"
                     and self.agrees(j + 2, j + 3)]
            main = next((j for j in self.finite if i + 2 < j <= i + 10
                         and self.parses[j][3] == "I" and self.parses[j][5] == "S"), None)
            if len(items) >= 2 and main is not None:
                return "S", "plural_anaphor_explains_preceding_enumeration", [
                    *(j + 3 for j in items[-2:]), start, i + 2, main]
        return None

    def support_explaining_fear_or_constraint(self, i, start, earlier):
        if self.lemmas[i - 1] != "φοβέομαι" or self.parses[i - 1][3] != "I":
            return None
        fear = i - 1
        premise = next((j for j in reversed(earlier) if j in self.finite), None)
        if premise is None or self.parses[fear][0] != self.parses[premise][0]:
            return None
        if (self.lemmas[premise] == "λέγω" and self.parses[fear][5] == self.parses[premise][5]
                and any(self.lemmas[j] in {"οὐδείς", "μηδείς"} for j in range(max(earlier.start, premise - 5), premise))):
            return "S", "fear_explains_preceding_silence", [premise, fear]
        if (self.lemmas[premise] in {"ἄγω", "ἀπάγω"} and self.lemmas[start - 3:start] == ["οὐ", "μετά", "βία"]
                and "σύν" in self.lemmas[earlier.start:premise]):
            return "S", "fear_explains_preceding_restraint", [premise, start - 3, start - 1, fear]
        return None

    def support_using_rhetorical_question(self, i, start, earlier):
        question = self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
        if not question or (self.pos[start] not in {"RI", "D-", "RR", "P-"} and self.lemmas[start] != "ὅπου"):
            return None
        earlier_terms = self.support_term_witnesses(earlier)
        question_terms = self.support_term_witnesses(range(start, self.end))
        echoed = earlier_terms.keys() & question_terms.keys()
        if len(echoed) >= 2:
            return "S", "rhetorical_question_explains_repeated_subject_matter", sorted({
                start, *(earlier_terms[key] for key in echoed), *(question_terms[key] for key in echoed)})
        if self.lemmas[start] == "ὅπου":
            explicit = next((j for j in range(i + 2, self.end - 2)
                             if self.lemmas[j] == "οὐχί" and self.pos[j + 1] == "A-"
                             and self.lemmas[j + 2] == "εἰμί"), None)
            if explicit is not None:
                prior = next((j for j in earlier if self.lemmas[j:j + 2] == self.lemmas[explicit + 1:explicit + 3]
                              and self.parses[j + 1][:6] == self.parses[explicit + 2][:6]), None)
                if prior is not None:
                    return "S", "question_exemplifies_preceding_explicit_predication", [prior, prior + 1, start, explicit, explicit + 2]
        if (self.lemmas[start] == "τίς" and (value := self.predicate(i, limit=5)) is not None
                and self.lemmas[value] == "ὠφελέω"):
            saved = next((j for j in reversed(earlier) if self.lemmas[j] in {"σῴζω", "εὑρίσκω"}
                          and self.parses[j][1:4] == "FAI"), None)
            lost = next((j for j in reversed(earlier) if self.lemmas[j] == "ἀπόλλυμι"), None)
            gain = next((j for j in range(value + 1, self.end) if self.lemmas[j] == "κερδαίνω"), None)
            loss = next((j for j in range(value + 1, self.end) if self.lemmas[j] in {"ἀπόλλυμι", "ζημιόω"}), None)
            if all(j is not None for j in (saved, lost, gain, loss)):
                return "S", "question_exemplifies_preceding_contrast_of_loss_and_gain", sorted([saved, lost, start, value, gain, loss])
        if (start == i - 1 and self.lemmas[start] == "πῶς" and self.lemmas[i + 1:i + 2] == ["ἄν"]
                and i + 2 < self.end and self.lemmas[i + 2] == "δύναμαι" and self.parses[i + 2][3] == "O"):
            condition = next((j for j in range(i + 3, self.end - 1)
                              if self.lemmas[j:j + 2] == ["ἐάν", "μή"]), None)
            previous_question = next((j for j in reversed(earlier)
                                      if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), None)
            if condition is not None and previous_question is not None:
                return "S", "conditional_reply_gives_reason_for_negative_answer", [previous_question, start, i + 2, condition]
        return None

    def support_expanding_reported_claim(self, i, start, earlier):
        if (i != start + 1 or self.parses[start][3] != "I"
                or self.lemmas[start] not in SPEECH_VERBS | KNOWLEDGE_VERBS):
            return None
        content = next((j for j in range(i + 1, min(self.end, i + 11)) if self.lemmas[j] == "ὅτι"), None)
        if content is None or not any(content < j for j in self.finite):
            return None
        prior_terms = self.support_term_witnesses(earlier)
        claim_terms = self.support_term_witnesses(range(content + 1, min(self.end, content + 30)))
        shared = claim_terms.keys() & prior_terms.keys()
        if len(shared) >= 2:
            return "S", "reported_claim_explains_preceding_terms", sorted({
                start, content, *(prior_terms[key] for key in shared), *(claim_terms[key] for key in shared)})
        if self.lemmas[start] == "οἶδα" and self.lemmas[content + 1:content + 2] in (["ἐάν"], ["εἰ"]):
            property_key = next((key for key in sorted(shared)
                                 if self.lemmas[prior_terms[key]] in {"αἰώνιος", "ἄφθαρτος", "ἀΐδιος"}), None)
            if property_key is not None:
                before = prior_terms[property_key]
                property_token = claim_terms[property_key]
                polarity = next((j for j in reversed(earlier) if self.lemmas[j] == "μή" and j < before
                                 and self.parses[j + 1][3] == "P"), None)
                if polarity is not None and any(content < j < property_token for j in self.finite):
                    return "S", "reported_condition_expands_preceding_contrasted_property", [
                        polarity, before, start, content, content + 1, property_token]
        return None

    def support_term_witnesses(self, span):
        return {SUPPORT_TERM_KEYS.get(self.lemmas[j], self.lemmas[j]): j for j in span
                if self.pos[j] in {"V-", "A-", "N-"} and (
                    self.lemmas[j] in SUPPORT_TERM_KEYS or self.lemmas[j] not in GENERAL_DISCOURSE_TERMS)}

    def support_explicitly_repeating_polarized_pair(self, i, start, earlier):
        previous_contrast = next((j for j in reversed(earlier) if self.lemmas[j] == "ἀλλά"), None)
        if previous_contrast is None:
            return None
        previous_negative = next((j for j in reversed(earlier) if j < previous_contrast and self.lemmas[j] in NEGATION), None)
        if previous_negative is not None and self.lemmas[start] in NEGATION:
            for contrast in range(i + 3, min(self.end, i + 20)):
                if self.lemmas[contrast] != "ἀλλά":
                    continue
                first = self.discourse_terms(range(i + 1, contrast))
                second = self.discourse_terms(range(contrast + 1, min(self.end, contrast + 6)))
                earlier_first = self.discourse_terms(range(previous_negative + 1, previous_contrast))
                earlier_second = self.discourse_terms(range(previous_contrast + 1, earlier.stop))
                shared_first = (earlier_first.keys() & first.keys()) - second.keys()
                shared_second = (earlier_second.keys() & second.keys()) - first.keys()
                if shared_first and shared_second:
                    return "S", "explanation_repeats_both_poles_of_previous_correction", sorted({
                        previous_negative, previous_contrast, start, contrast,
                        *(earlier_first[key] for key in shared_first), *(first[key] for key in shared_first),
                        *(earlier_second[key] for key in shared_second), *(second[key] for key in shared_second)})
        if self.pos[start] == "RA" and i + 1 < self.end and self.parses[i + 1][3] == "P":
            echo = self.lemmas[i + 1]
            first = next((j for j in reversed(earlier) if j < previous_contrast and self.lemmas[j] == echo
                          and self.pos[j - 1] == "RA" and self.parses[j][3] == "P"), None)
            second = previous_contrast + 3
            if (first is not None and second < earlier.stop and self.pos[second - 2] == "RA"
                    and self.lemmas[second - 1:second + 1] == ["μή", echo]):
                counterpart = next((j for j in range(i + 3, min(self.end - 2, i + 13))
                                    if self.lemmas[j:j + 3] == ["δέ", "μή", echo] and self.pos[j - 1] == "RA"), None)
                if counterpart is not None:
                    return "S", "explanation_expands_repeated_positive_and_negative_participles", [
                        first, previous_contrast, second - 1, second, start, i + 1, counterpart, counterpart + 2]
        return None

    def support_reporting_testimony_or_fulfillment(self, i, start, earlier):
        if i != start + 1 or self.parses[start][3] != "I":
            return None
        if (self.lemmas[start] == "γίνομαι" and self.lemmas[i + 1:i + 3] == ["οὗτος", "ἵνα"]
                and self.parses[i + 1][4:7] == "NPN"):
            fulfilled = next((j for j in self.finite if i + 2 < j <= i + 8 and self.lemmas[j] == "πληρόω"
                              and self.parses[j][2:4] == "PS"), None)
            events = [j for j in self.finite if start - 62 <= j < start and self.parses[j][1] == "A"
                      and (self.lemmas[j] == "νύσσω" or (self.lemmas[j] == "κατάγνυμι" and j > 0
                                                        and self.lemmas[j - 1] in NEGATION))]
            if (fulfilled is not None and events
                    and any(self.lemmas[j] == "γραφή" and self.case(j) == "N" for j in range(i + 3, fulfilled))):
                return "S", "scriptural_fulfillment_explains_recalled_events", [
                    *events, start, i + 1, i + 2, fulfilled]
        if self.lemmas[start] != "ἀκούω" or self.parses[start][1] not in {"A", "X", "I"}:
            return None
        content = next((j for j in range(i + 2, min(self.end, i + 14)) if self.lemmas[j] == "ὅτι"), None)
        if content is None:
            return None
        if (self.pos[i + 1:i + 3] == ["RP", "V-"] and self.case(i + 1) == "G"
                and self.parses[i + 2][3:5] == "PG" and self.lemmas[i + 2] in SPEECH_VERBS):
            earlier_speech = next((j for j in earlier if self.lemmas[j] in SPEECH_VERBS | {"λαλέω"}
                                   and self.pos[j] == "V-"), None)
            left = self.discourse_terms(earlier)
            right = self.discourse_terms(range(content + 1, min(self.end, content + 18)))
            if earlier_speech is not None and (shared := left.keys() & right.keys()):
                return "S", "quoted_hearing_supports_preceding_report_of_speech", sorted({
                    earlier_speech, start, i + 2, content, *(left[key] for key in shared), *(right[key] for key in shared)})
        if (self.parses[start][:6] == "2AAI-P" and "ἀναστροφή" in self.lemmas[i + 1:content]
                and (revealed := next((j for j in earlier if self.lemmas[j] == "ἀποκάλυψις"), None)) is not None):
            received = next((j for j in earlier if self.lemmas[j] == "παραλαμβάνω"
                             and any(self.lemmas[k] in NEGATION | {"οὐδέ"} for k in range(earlier.start, j))), None)
            if received is not None:
                return "S", "reported_former_conduct_supports_distinct_source_of_message", [
                    received, revealed, start, content]
        return None

    def support_with_predicate_of_value_or_time(self, i, start, earlier):
        if i != start + 1:
            return None
        if (self.lemmas[start] == "ἄξιος" and self.case(start) == "N"
                and self.pos[i + 1:i + 3] == ["RA", "N-"] and self.agrees(i + 1, i + 2)
                and self.agrees(start, i + 2)):
            subject = i + 2
            reason = next((j for j in range(subject + 1, min(self.end, subject + 6))
                           if self.lemmas[j] == "μισθός" and self.case(j) == "G"), None)
            directive = next((j for j in reversed(earlier) if self.parses[j][3] == "D"), None)
            if reason is not None and directive is not None:
                return "S", "maxim_about_wages_grounds_preceding_directive", [directive, start, subject, reason]
        if (self.pos[start] == "RA" and i + 2 < self.end and self.pos[i + 1:i + 3] == ["N-", "RP"]
                and self.agrees(start, i + 1) and self.lemmas[i + 2] == "ἐγώ" and self.case(i + 2) == "G"):
            noun = i + 1
            prior = next((j for j in range(start - 1, max(-1, start - 41), -1)
                          if self.lemmas[j:j + 2] == [self.lemmas[noun], "ἐγώ"]
                          and self.case(j) == "A" and self.case(j + 1) == "G"), None)
            if prior is not None:
                directive = next((j for j in range(prior - 1, max(-1, prior - 7), -1) if self.parses[j][3] == "D"), None)
                if directive is not None and any(self.pos[j] == "A-" and self.agrees(noun, j)
                                                 for j in range(i + 3, min(self.end, i + 9))):
                    return "S", "possessed_subject_explains_preceding_directive", [directive, prior, start, noun, noun + 1]
        if self.lemmas[start] == "εἰμί" and self.parses[start][:6] == "3FMI-P":
            if self.pos[i + 1:i + 3] != ["RA", "N-"] or self.case(i + 2) != "N":
                return None
            time = next((j for j in earlier if self.lemmas[j] in TEMPORAL_NOUNS and self.case(j) == "N"
                         and self.lemmas[j + 1:j + 2] == ["χαλεπός"] and self.agrees(j, j + 1)), None)
            traits = [j for j in range(i + 3, min(self.end, i + 10))
                      if self.pos[j] in {"A-", "N-"} and self.agrees(i + 2, j)]
            if time is not None and len(traits) >= 3:
                return "S", "enumerated_future_traits_explain_description_of_times", [time, time + 1, start, i + 2, *traits[:3]]
        if self.lemmas[start] == "εἰμί" and self.parses[start][:6] == "3PAI-P":
            rebuke = next((j for j in reversed(earlier) if self.lemmas[j] == "ἐλέγχω" and self.parses[j][3] == "N"), None)
            if rebuke is not None and self.lemmas[i + 1] == "πολύς" and self.case(i + 1) == "N":
                opponents = next((j for j in range(i + 2, min(self.end, i + 6)) if self.lemmas[j] == "ἀνυπότακτος"), None)
                response = next((j for j in range(i + 4, min(self.end - 1, i + 25))
                                 if self.lemmas[j:j + 2] == ["δέω", "ἐπιστομίζω"] and self.parses[j + 1][3] == "N"), None)
                if opponents is not None and response is not None:
                    return "S", "description_of_opponents_grounds_preceding_rebuke", [
                        rebuke, start, i + 1, opponents, response, response + 1]
        if (self.lemmas[start] == "πιστός" and self.pos[i + 1:i + 3] == ["RA", "V-"]
                and self.case(start) == "N" and self.lemmas[i + 2] == "ἐπαγγέλλομαι"
                and self.parses[i + 2][3:5] == "PN" and self.agrees(i + 1, i + 2) and self.agrees(start, i + 2)):
            exhortation = next((j for j in reversed(earlier) if self.parses[j][:1] == "1"
                                and self.parses[j][3:6] == "S-P"), None)
            hope = next((j for j in earlier if self.lemmas[j] == "ἐλπίς" and self.case(j) == "G"), None)
            if exhortation is not None and hope is not None:
                return "S", "reliability_of_promiser_supports_exhortation_about_hope", [exhortation, hope, start, i + 2]
        return None
    def support_for_directive_series(self, i, start):
        if (self.lemmas[start] in SUBORDINATE_MARKERS | {"εἰ", "ὡς"}
                or self.pos[start] in {"RI", "RR"}):
            return None
        earlier = self.preceding_sentence(start, limit=28)
        verbs = [j for j in earlier if j in self.finite]
        directive = next((j for j in reversed(verbs) if self.parses[j][3] == "D"), None)
        if (directive is None or "γάρ" in self.lemmas[directive + 1:start]
                or any(self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
                       for j in range(directive + 1, start))):
            return None
        # A following temporal clause or prohibition can finish the directive.
        tail = [j for j in verbs if directive < j]
        if tail and not (
            len(tail) == 1 and self.parses[tail[0]][3] == "S"
            and any(self.lemmas[j] in {"ἕως", "ὅταν", "ἵνα", "μή"}
                    for j in range(directive + 1, tail[0]))
        ):
            return None
        if (self.lemmas[start] == "οὗτος" and self.parses[start][4:7] == "NSN"
                and self.lemmas[i + 1:i + 2] == ["θέλημα"] and self.case(i + 1) == "N"):
            return "S", "support_evaluating_preceding_directive", [directive, *tail, start, i + 1]
        assertion = start if is_finite(self.parses[start]) else self.predicate(i, limit=10, extra=POSTPOSITIVES)
        if assertion is None or self.parses[assertion][3] != "I":
            return None
        right_end = next((j for j in range(assertion, self.end - 1)
                          if not consecutive(self.sources[j], self.sources[j + 1])), self.end - 1)
        if self.sources[right_end]["text"].translate(APPARATUS_MARKS).endswith((";", "?")):
            return None
        if self.lemmas[assertion] in SPEECH_VERBS:
            content = next((j for j in range(max(i, assertion) + 1, min(self.end, max(i, assertion) + 9))
                            if self.lemmas[j] == "ὅτι"), None)
            if content is None or (reported := self.predicate(content, limit=12)) is None:
                return None
            return "S", "support_for_directive_with_overt_quoted_content", [directive, *tail, assertion, content, reported]
        return "S", "support_for_preceding_directive_series", [directive, *tail, assertion]

    def support_with_warning_after_exhortation(self, i, start):
        if (i != start + 1 or self.pos[start] != "D-" or i + 2 >= self.end
                or self.parses[i + 1][3:6] != "PGP" or self.pos[i + 2] != "RP"
                or self.parses[i + 2][4:6] != "GP"):
            return None
        consequence = next((j for j in range(i + 3, min(self.end, i + 18))
                            if self.lemmas[j] == "οὐκέτι"
                            and comma_boundary(self.sources[j - 1], self.sources[j])), None)
        if consequence is None:
            return None
        assertion = self.predicate(consequence, limit=8)
        if assertion is None or self.parses[assertion][3] != "I":
            return None
        previous = self.preceding_sentence(start, limit=52)
        exhortation = next((j for j in previous if j in self.finite and self.parses[j][0] == "1"
                            and self.parses[j][3:6] == "S-P"), None)
        if exhortation is None or not self.across_passage_break(i, exhortation):
            return None
        negative = next((j for j in range(exhortation + 1, start - 2) if self.lemmas[j] == "μή"
                         and self.parses[j + 1][3:6] == "PNP"), None)
        if negative is None:
            return None
        correction = next((j for j in range(negative + 2, start - 1) if self.lemmas[j] == "ἀλλά"
                           and self.parses[j + 1][3] == "P" and self.agrees(negative + 1, j + 1)), None)
        if correction is not None:
            return "S", "warning_supporting_exhortation_with_participial_contrast", [
                exhortation, negative, negative + 1, correction + 1, i + 1, i + 2, consequence, assertion]
        return None

    def support_with_explicit_example(self, i, start):
        if i != start + 1:
            return None
        preceding = self.preceding_sentence(start, limit=56)
        if self.parses[start][:4] == "1AAI" and self.lemmas[start] == "παραδίδωμι":
            # The relative clause identifies what was handed on as the same material previously received.
            received = next((j for j in range(i + 1, min(self.end, i + 13))
                             if self.lemmas[j] == "παραλαμβάνω" and self.parses[j][:4] == "1AAI"
                             and any(self.pos[k] == "RR" and self.case(k) == "A"
                                     for k in range(max(i + 1, j - 3), j))), None)
            earlier = next((j for j in reversed(preceding) if self.lemmas[j] == "παραλαμβάνω"
                            and self.parses[j][:6] == "2AAI-P"), None)
            if (received is not None and earlier is not None and self.across_passage_break(i, earlier)
                    and self.lemmas[received + 1:received + 2] == ["ὅτι"]):
                return "S", "support_with_content_received_and_handed_on", [earlier, start, received, received + 1]
        if self.pos[start] != "RA" or self.case(start) != "D" or i + 2 >= self.end:
            return None
        if (self.pos[i + 1] != "N-" or not self.agrees(start, i + 1)
                or not self.sources[i + 1]["lemma"][:1].isupper()
                or not self.parses[i + 2][3:5] == "PN" or self.lemmas[i + 2] != "ἐπαγγέλλομαι"):
            return None
        promise = next((j for j in reversed(preceding) if self.lemmas[j] == "ἐπαγγελία"
                        and self.case(j) == "A" and j - 2 >= preceding.start
                        and self.lemmas[j - 2] == "κληρονομέω"), None)
        oath = next((j for j in self.finite if i + 2 < j <= i + 19
                     and self.lemmas[j] in {"ὀμνύω", "ὄμνυμι"} and self.parses[j][:4] == "3AAI"), None)
        if promise is not None and oath is not None and self.across_passage_break(i, promise):
            return "S", "support_with_promised_inheritance_example", [promise - 2, promise, i + 1, i + 2, oath]
        return None

    def support_specifying_struggle(self, i, start):
        if (i != start + 1 or self.lemmas[start] != "θέλω" or self.parses[start][:4] != "1PAI"
                or self.lemmas[i + 1:i + 6] != ["σύ", "οἶδα", "ἡλίκος", "ἀγών", "ἔχω"]
                or self.case(i + 1) != "A" or self.parses[i + 2][3] != "N"
                or not self.agrees(i + 3, i + 4) or self.parses[i + 5][:4] != "1PAI"):
            return None
        recalled = next((j for j in reversed(self.preceding_sentence(start))
                         if self.lemmas[j] == "ἀγωνίζομαι" and self.parses[j][3:7] == "PNSM"), None)
        if recalled is not None and self.across_passage_break(i, recalled):
            return "S", "support_expanding_stated_struggle", [recalled, start, i + 2, i + 4, i + 5]
        return None

    def support_with_verbless_contrast(self, i, start):
        if (i != start + 1 or self.lemmas[start] not in NEGATION or self.pos[i + 1:i + 3] != ["P-", "N-"]
                or self.case(i + 2) not in governed_cases(self.lemmas[i + 1])):
            return None
        contrast = next((j for j in range(i + 3, min(self.end - 2, i + 25))
                         if self.lemmas[j] == "ἀλλά" and self.lemmas[j + 1] == self.lemmas[i + 1]
                         and self.pos[j + 2] == "N-" and self.case(j + 2) == self.case(i + 2)), None)
        if contrast is None or any(start <= j < contrast for j in self.finite):
            return None
        earlier = self.preceding_sentence(start)
        current_name = next((j for j in range(i + 3, contrast)
                             if self.pos[j] == "N-" and self.sources[j]["lemma"][:1].isupper()
                             and self.lemmas[j] not in {"θεός", "κύριος"}), None)
        if current_name is None:
            return None
        name = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[current_name]), None)
        if name is None:
            return None
        right = range(contrast + 2, min(self.end, contrast + 6))
        for earlier_topic in reversed(earlier):
            if self.pos[earlier_topic] != "N-" or earlier_topic == name:
                continue
            topic = next((j for j in right if self.pos[j] == "N-" and self.lemmas[j] == self.lemmas[earlier_topic]), None)
            if topic is not None and self.across_passage_break(i, name, earlier_topic):
                return "S", "support_with_verbless_contrast_and_shared_topic", [name, earlier_topic, current_name,
                                                                              start, i + 1, contrast, topic]
        return None

    def support_repeating_clause_terms(self, i, start):
        if not start or not 0 < i - start <= 5 or self.pos[start] == "RI":
            return None
        previous = self.preceding_sentence(start, limit=42)
        end = next((j for j in range(i + 1, min(self.end, start + 29))
                    if consecutive_sentence(self.rows[j])), None)
        if end is None or not any(start <= j <= end and self.parses[j][3] == "I" for j in self.finite):
            return None
        if any(self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
               for j in range(i, end)):
            return None
        prior_terms = {self.lemmas[j]: j for j in previous if self.pos[j] in {"N-", "V-"}
                       and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS}
        current_terms = {self.lemmas[j]: j for j in range(end, start - 1, -1) if self.pos[j] in {"N-", "V-"}
                         and self.lemmas[j] in prior_terms}
        if len(current_terms) >= 2:
            pairs = sorted((prior_terms[lemma], j) for lemma, j in current_terms.items())
            return "S", "support_with_repeated_terms_between_clauses", sorted({token for pair in pairs for token in pair})
        return None

    def support_with_anaphoric_directive(self, i, start):
        if (i != start + 1 or self.parses[start][3] != "D"
                or self.lemmas[start] not in {"ἀναλογίζομαι", "θεωρέω", "λογίζομαι", "σκοπέω"}
                or self.pos[i + 1:i + 4] != ["RA", "RD", "V-"]
                or self.lemmas[i + 2] != "τοιοῦτος" or self.case(i + 1) != "A"
                or self.parses[i + 3][3] != "P" or not self.agrees(i + 1, i + 3)):
            return None
        preceding = self.preceding_sentence(start, limit=56)
        recalled = next((j for j in reversed(preceding) if j in self.finite
                         and self.lemmas[j] == self.lemmas[i + 3] and self.parses[j][3] == "I"), None)
        if recalled is None or not self.across_passage_break(i, recalled):
            return None
        exhortation = next((j for j in preceding if j < recalled and j in self.finite
                            and self.parses[j][0] == "1" and self.parses[j][3:6] == "S-P"), None)
        if exhortation is not None:
            return "S", "support_with_exhortation_recalling_example", [exhortation, recalled, start, i + 2, i + 3]
        return None

    def support_resuming_named_referent(self, i, start):
        if (i != start + 1 or self.lemmas[start] != "οὗτος" or i + 2 >= self.end
                or self.pos[i + 1:i + 3] != ["RA", "N-"] or self.case(start) != "N"
                or not self.agrees(start, i + 1) or not self.agrees(start, i + 2)
                or not self.sources[i + 2]["lemma"][:1].isupper()):
            return None
        previous_name = next((j for j in reversed(self.preceding_sentence(start))
                              if self.pos[j] == "N-" and self.lemmas[j] == self.lemmas[i + 2]), None)
        if previous_name is not None and self.across_passage_break(i, previous_name):
            return "S", "support_resumes_named_referent", [previous_name, start, i + 2]
        return None

    def support_repeating_topic(self, i, start, verb):
        if (i != start + 2 or i + 3 >= verb or self.pos[start:i] != ["RA", "N-"]
                or self.pos[i + 1:i + 4] != ["RA", "RA", "N-"]
                or self.case(start) != "N" or self.case(i + 3) != "G"
                or not self.agrees(start, start + 1) or not self.agrees(start, i + 1)):
            return None
        previous = self.preceding_sentence(start)
        topic = (start + 1, i + 3)
        if self.lemmas[topic[0]] == self.lemmas[topic[1]]:
            return None
        anchors = [next((j for j in reversed(previous) if self.pos[j] == "N-"
                         and self.lemmas[j] == self.lemmas[k]), None) for k in topic]
        if all(j is not None for j in anchors) and self.across_passage_break(i, *anchors):
            return "S", "support_repeating_two_nouns_in_topic", [*anchors, *topic, verb]
        return None

    def across_paragraph(self, i, anchors):
        return next((j for j in self.boundaries if min(i, *anchors) < j <= max(i, *anchors)), None)

    def passage_start(self, i):
        return next((j for j in reversed(self.boundaries) if 0 <= i - j <= 4), None)

    def interrupted_temporal_frame(self, start, opening):
        """Follow an explicit temporal frame through a paired editorial aside."""
        aside = opening + 1
        if (not self.sources[opening]["text"].translate(APPARATUS_MARKS).endswith("—")
                or self.lemmas[aside:aside + 1] not in (["καίτοι"], ["καίτοιγε"])):
            return
        closing = next((j for j in range(aside + 1, self.end - 1)
                        if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith("—")), None)
        if closing is None or any(consecutive_sentence(self.rows[j]) for j in range(aside, closing)):
            return
        matrix = closing + 1
        if (self.lemmas[matrix] not in TEMPORAL_FRAME_VERBS | {"ἀφίημι", "πορεύομαι"}
                or self.parses[matrix][:4] not in {"3AAI", "3AMI", "3API"}):
            return
        for i in range(start, opening):
            if (self.pos[i] != "C-" or self.lemmas[i] != "ὡς" or self.rows[i]["base_tag"]
                    or self.left_start(i) != i or not self.across_passage_break(i, matrix)):
                continue
            frame = self.predicate(i, limit=7, extra=POSTPOSITIVES)
            if (frame is None or self.lemmas[frame] not in KNOWLEDGE_VERBS
                    or self.parses[frame][:4] not in {"3AAI", "3AMI", "3API"}):
                continue
            content = next((j for j in range(frame + 1, min(frame + 6, opening))
                            if self.lemmas[j] == "ὅτι"), None)
            if content is not None and any(content < j <= opening for j in self.finite):
                self.assign_passage(i, "S", "temporal_frame_through_parenthetical_content",
                                    [frame, content, opening, aside, closing, matrix])

    def assign_passage(self, i, code, pattern, anchors):
        self.assign(i, code, pattern, anchors)
        row = self.rows[i]
        if row["context"].pop("paragraph_relation", None) is not None:
            row["features"].pop("paragraph_relation", None)
            row["feature_rules"].pop("paragraph_relation", None)
            row["review"] = [flag for flag in row["review"] if flag not in {
                "verify_paragraph_relation_and_prominence", "verify_cross_verse_paragraph_relation",
                "verify_long_range_paragraph_relation",
            }]
        if (boundary := self.across_paragraph(i, anchors)) is not None:
            row["context"]["conjunctive_type"]["paragraph_start"] = self.rows[boundary]["id"]
            row["review"].append("verify_cross_paragraph_conjunctive_type")

    def resolve_passage(self, start, narrative_witnesses):
        for i in range(start, self.end):
            lemma = self.lemmas[i]
            if self.pos[i] != "C-" or lemma not in PASSAGE_CONNECTORS:
                continue
            reprise = self.narrative_pair(i, narrative_witnesses) if lemma == "οὖν" else None
            if self.rows[i]["base_tag"]:
                continue
            clause = self.left_start(i)
            paragraph = self.passage_start(i)
            if lemma == "καί":
                decision = self.repeated_citation(i, clause) or self.narrative_advance(i, clause, paragraph)
            elif lemma == "δέ":
                decision = (self.genealogical_chain(i) or self.balanced_predicates(i, clause)
                            or self.paragraph_development(i, paragraph))
            elif lemma == "ὅτι":
                decision = self.hoti_relation(i, clause, paragraph)
            elif lemma == "ἀλλά":
                decision = (self.corrective_passage(i, clause) or self.correction_after_negative_series(i)
                            or self.matched_negative_replacement(i) or self.correction_replacing_comparison(i)
                            or self.contrasted_time_of_same_predicate(i, clause)
                            or self.corrective_paragraph_address(i, paragraph)
                            or self.correction_with_negative_second_clause(i, clause)
                            or self.corrective_prepositional_pair(i)
                            or self.replacement_with_shared_purpose_marker(i)
                            or self.scalar_correction_or_addition(i)
                            or self.corrective_elliptical_nominal(i)
                            or self.corrective_conditional(i)
                            or self.corrective_answer_to_concession(i)
                            or self.correction_with_switched_roles(i)
                            or self.corrective_direction_after_denial(i)
                            or self.explicit_correction_of_scope(i))
            elif lemma == "οὖν":
                decision = (self.inferential_passage(i, clause, paragraph) or self.marked_inference(i, clause)
                            or self.dialogue_advance(i, clause) or self.conditional_discourse_relation(i, clause)
                            or self.dialogue_reprising_greek(i, clause)
                            or self.inference_enacting_preceding_words(i, clause)
                            or self.inference_with_explicit_judgment(i, clause)
                            or self.inference_using_elliptical_or_deliberative_question(i, clause)
                            or self.inference_resuming_temporal_event(i, clause)
                            or self.inference_with_repeated_prohibition(i, clause)
                            or self.inference_with_explicit_generalization(i, clause)
                            or self.inference_with_overt_participial_premise(i, clause)
                            or self.inference_resuming_prepositional_topic(i, clause)
                            or self.inference_with_vigilance_directive(i, clause)
                            or self.inference_generalizing_explicit_alternatives(i, clause))
            elif lemma == "ὡς":
                decision = self.comparative_or_temporal_passage(i, clause, paragraph) or self.marked_temporal_sequence(i, clause)
            else:
                decision = (self.supporting_passage(i, clause) or self.support_repeating_clause_terms(i, clause)
                            or self.conditional_discourse_relation(i, clause) or self.explicit_support_marker(i, clause))
            if decision:
                self.assign_passage(i, *decision)
            elif reprise is not None:
                self.assign_narrative_reprise(i, reprise)
            elif paragraph is not None and paragraph > 0:
                self.record_paragraph_cue(i, paragraph)

    def record_paragraph_cue(self, i, paragraph):
        previous = next((j for j in reversed(self.finite) if paragraph - 24 <= j < paragraph), None)
        following = next((j for j in self.finite if i < j <= i + 14), None)
        if previous is None or following is None:
            return
        value = {"καί": "possible_continuation_or_new_event", "δέ": "possible_development_or_contrast",
                 "ὅτι": "possible_content_or_explanation", "ἀλλά": "possible_correction_or_contrast",
                 "οὖν": "possible_inference_or_resumption", "ὡς": "possible_comparison_or_temporal_frame",
                 "γάρ": "possible_support_or_explanation"}[self.lemmas[i]]
        record_context(self.rows, i, "paragraph_relation", value, "R09", "editorial_paragraph_transition",
                       [previous, following], "paragraph_relation", extended=True)
        self.rows[i]["context"]["paragraph_relation"]["paragraph_start"] = self.rows[paragraph]["id"]
        self.rows[i]["review"].append("verify_paragraph_relation_and_prominence")


class RemainingConjunctions(PassageConjunctions):
    """Resolve open four-lemma cases after the established passage rules."""

    def clause_stop(self, start, limit):
        return next((j for j in range(start + 1, min(self.end, start + limit))
                     if not consecutive(self.sources[j - 1], self.sources[j])), min(self.end, start + limit))

    def comparison_from_overt_syntax(self, i, start):
        right = i + 1
        if right >= self.end or not consecutive(self.sources[i], self.sources[right]):
            return None
        left_verbs = [j for j in self.finite if max(start, i - 16) <= j < i]
        left = left_verbs[-1] if left_verbs else None
        first = self.predicate(i, limit=12, extra={"δέ", "γάρ", "οὖν"})
        if (first is not None and self.parses[first][3] == "I"
                and all(consecutive(self.sources[j - 1], self.sources[j]) for j in range(right, first + 1))):
            decision = self.finite_comparison(i, start, left, first)
            if decision is not None:
                return decision
        if self.parses[right][1:4] in {"AAN", "AMN"} and self.lemmas[right] in {"ἑτοιμάζω", "προετοιμάζω"}:
            if left is None and i and comma_boundary(self.sources[i - 1], self.sources[i]):
                left = next((j for j in reversed(self.prior_clause(i)) if is_finite(self.parses[j])), None)
            if (left is not None and self.lemmas[left] in TEMPORAL_FRAME_VERBS | {"πορεύομαι"}
                    and all(self.pos[j] not in {"C-", "RR"} and self.parses[j][3] != "N"
                            for j in range(left + 1, i))):
                return "S", "purpose_infinitive_after_motion", [left, right]
        if (left is not None and self.lemmas[right] == "ὅταν" and self.parses[left][3] == "I"
                and self.pos[i - 1] in {"A-", "D-"}):
            dependent = self.predicate(right, limit=10)
            if dependent is not None and self.parses[dependent][3] == "S":
                return "S", "comparison_using_temporal_subjunctive", [left, i - 1, right, dependent]
        return (self.comparison_with_repeated_inflection(i, start)
                or self.participial_claim_or_pretext(i, start, left)
                or self.comparison_to_repeated_action(i, start, left)
                or self.temporal_hearing_before_motion(i, start)
                or self.comparison_with_bounded_role(i, start, left)
                or self.comparison_with_parallel_simile(i, start)
                or self.comparison_in_perception_frame(i, start, left)
                or self.comparison_with_elliptical_recipient(i, start)
                or self.comparison_under_shared_preposition(i)
                or self.comparison_with_lexically_selected_noun(i, left)
                or self.comparison_in_parallel_contrasts(i))

    def comparison_to_repeated_action(self, i, start, left):
        if (self.lemmas[i + 1:i + 2] != ["καί"] or self.pos[i + 2:i + 4] != ["RP", "V-"]
                or self.case(i + 2) != "N" or self.parses[i + 3][1:4] != "AAI"):
            return None
        benchmark = i + 3
        if left is None and i > 0 and start == i and comma_boundary(self.sources[i - 1], self.sources[i]):
            left = next((j for j in reversed(self.prior_clause(i)) if is_finite(self.parses[j])), None)
        if (left is None or self.lemmas[left] != self.lemmas[benchmark] or self.parses[left][3] != "D"
                or self.lemmas[left] not in {"ἀφίημι", "ἀποδίδωμι"}
                or self.parses[benchmark][5] != self.parses[benchmark - 1][5]):
            return None
        participant = next((j for j in range(left + 1, i) if self.pos[j] == "RP" and self.case(j) == "D"
                            and self.lemmas[j] == self.lemmas[benchmark - 1]
                            and self.parses[j][5:7] == self.parses[benchmark - 1][5:7]), None)
        if participant is not None:
            return "S", "overt_recipient_is_actor_of_repeated_comparison_predicate", [
                left, participant, i + 1, benchmark - 1, benchmark]
        return None

    def temporal_hearing_before_motion(self, i, start):
        heard = i + 1
        if self.lemmas[heard:heard + 1] != ["ἀκούω"] or self.parses[heard][:6] != "3AAI-S":
            return None
        subject = next((j for j in range(i - 1, max(start - 1, i - 5), -1)
                        if self.pos[j] in {"N-", "RD"} and self.parses[j][4:6] == "NS"), None)
        if subject is None or any(j in self.finite for j in range(subject + 1, i)):
            return None
        action = heard + 1
        message = []
        if self.lemmas[action:action + 1] == ["ὅτι"]:
            content = self.predicate(action, limit=6)
            if (content is None or self.lemmas[content] not in TEMPORAL_FRAME_VERBS
                    or self.parses[content][:6] not in {"3PAI-S", "3PMI-S"}
                    or self.pos[action + 1:content] != ["N-"] or self.parses[action + 1][4:6] != "NS"):
                return None
            message = [action, action + 1, content]
            action = content + 1
        if action + 1 >= self.end or self.parses[action][:6] not in {"3AAI-S", "3API-S"}:
            return None
        if (message and self.lemmas[action] in {"ὑπαντάω", "ἀπαντάω", "προσέρχομαι"}
                and self.pos[action + 1] == "RP" and self.case(action + 1) == "D"):
            return "S", "hearing_with_overt_content_frames_movement_of_listener", [
                subject, heard, *message, action, action + 1]
        if not message and self.lemmas[action] in {"ἐγείρω", "ἀνίστημι"}:
            sequence = action + 2
            if (sequence + 1 < self.end and greek_key(self.sources[action + 1]["word"]) == "ταχύ"
                    and self.lemmas[sequence] == "καί" and self.lemmas[sequence + 1] in TEMPORAL_FRAME_VERBS
                    and self.parses[sequence + 1][0] == "3" and self.parses[sequence + 1][5] == "S"
                    and self.parses[sequence + 1][3] == "I"):
                return "S", "hearing_frames_immediate_movement_of_listener", [
                    subject, heard, action, action + 1, sequence + 1]
        return None

    def participial_claim_or_pretext(self, i, start, left):
        right = i + 1
        if (left is not None and self.lemmas[left] in {"διαβάλλω", "κατηγορέω"}
                and self.parses[left][2:4] == "PI" and self.parses[right][3:5] == "PN"
                and self.pos[left + 1:i] == ["RP"] and self.case(left + 1) == "D"
                and left > start and self.pos[left - 1] in {"RD", "RP", "N-"}
                and self.agrees(left - 1, right) and self.parses[left][5] == self.parses[right][5]):
            return "S", "participial_claim_agrees_with_subject_of_accusation", [
                left - 1, left, left + 1, right]
        pretext = i - 1
        if pretext <= start or self.lemmas[pretext] != "πρόφασις" or self.case(pretext) != "D":
            return None
        end = self.clause_stop(right, 12)
        professed = next((j for j in range(right, end - 1)
                          if self.lemmas[j] == "μέλλω" and self.parses[j][3:5] == "PG"
                          and self.parses[j + 1][3] == "N"), None)
        if professed is None:
            return None
        plan = next((j for j in range(start, pretext - 1)
                     if self.lemmas[j] in {"ζητέω", "βουλεύω", "βούλομαι"}
                     and self.parses[j][3:5] == "PG" and self.agrees(j, professed)
                     and self.parses[j + 1][3] == "N" and self.lemmas[j + 1] != self.lemmas[professed + 1]), None)
        if plan is None or any(j in self.finite for j in range(plan, professed)):
            return None
        actor = next((j for j in range(start, plan) if self.pos[j] == "N-" and self.agrees(j, plan)), None)
        if actor is not None:
            return "S", "participle_specifies_pretext_of_same_actor", [
                actor, plan, plan + 1, pretext, professed, professed + 1]
        return None

    def finite_comparison(self, i, start, left, first):
        copulas = {"εἰμί", "γίνομαι"}
        if (self.lemmas[i + 1:first + 1] == ["ἐπί", "λῃστής", "ἐξέρχομαι"]
                and self.case(i + 2) == "A" and self.parses[first][:6] == "2AAI-P"):
            weapons = next((j for j in range(first + 1, self.sentence_stop(first, 12))
                            if self.lemmas[j:j + 4] == ["μετά", "μάχαιρα", "καί", "ξύλον"]), None)
            if weapons is not None:
                return "S", "prepositional_comparison_with_explicit_armed_approach", [
                    i + 1, i + 2, first, weapons + 1, weapons + 3]
        if (left is not None and self.lemmas[left] in copulas and self.lemmas[first] in copulas
                and left < i - 1 and first > i + 2 and self.pos[i - 1] == self.pos[first - 1] == "A-"
                and self.case(i - 1) == self.case(first - 1) == "N"
                and self.lemmas[i - 1] == self.lemmas[first - 1]
                and self.parses[left][5] == self.parses[i - 1][5]
                and self.parses[first][5] == self.parses[first - 1][5]
                and self.comparison_nominal_head(i) is not None):
            return "S", "copular_comparison_repeats_predicate_adjective", [left, i - 1, i + 1, first - 1, first]
        if left is not None and self.lemmas[left] == "ποιέω" and self.parses[left][3] == "I":
            command = self.lemmas[first] in {"διατάσσω", "ἐντέλλομαι", "κελεύω", "προστάσσω", "συντάσσω"}
            taught = (self.lemmas[first] == "διδάσκω" and self.parses[first][2] == "P"
                      and self.parses[left][0] == self.parses[first][0]
                      and self.parses[left][5] == self.parses[first][5])
            recipient = next((j for j in range(first + 1, self.clause_stop(first, 8))
                              if self.pos[j] == "RP" and self.case(j) == "D"), None)
            if command and recipient is not None:
                return "S", "performed_action_compared_to_instruction", [left, first, recipient]
            if taught:
                return "S", "performed_action_compared_to_instruction", [left, first]
        if (left is not None and self.lemmas[left] == "γίνομαι" and self.parses[left][3] == "D"
                and self.lemmas[first] in {"πιστεύω", "θέλω"} and self.parses[first][0] == "2"
                and first == i + 1 and any(self.pos[j] == "RP" and self.parses[j][4] == "D"
                                           for j in range(left + 1, i))):
            return "S", "granted_outcome_follows_addressee_expectation", [left, i - 1, first]
        if (self.lemmas[i + 1:i + 2] == ["δέ"] and i == start
                and self.parses[first][1] in "AI" and self.lemmas[first] not in SPEECH_VERBS):
            return self.temporal_progression_with_comma(i, first)
        if (i > 0 and first == i + 1 and self.lemmas[first] in {"νομίζω", "λογίζομαι", "λέγω", "φημί"}
                and self.pos[i - 1] in {"N-", "A-"} and first + 1 < self.end
                and comma_boundary(self.sources[i - 1], self.sources[i])
                and comma_boundary(self.sources[first], self.sources[first + 1])):
            return "S", "parenthetical_qualification_of_preceding_description", [i - 1, first]
        if (i > 0 and first == i + 1 and greek_key(self.sources[first]["word"]) == "δεῖ"
                and self.pos[first + 1:first + 3] == ["RP", "V-"] and self.case(first + 1) == "A"
                and self.lemmas[first + 2] == "λαλέω" and self.parses[first + 2][3] == "N"
                and left is not None and self.lemmas[left] in {"φανερόω", "παρρησιάζομαι", "λαλέω"}):
            return "S", "manner_specified_by_required_speech", [left, first, first + 1, first + 2]
        if (i > start + 1 and self.lemmas[i - 1] == "καί" and left is not None
                and self.lemmas[left] in {"θεάομαι", "βλέπω", "ὁράω", "θεωρέω", "σκοπέω"}):
            object_ = next((j for j in range(left + 1, i - 1) if self.pos[j] == "N-" and self.case(j) == "A"
                            and self.pos[j - 1] == "RA" and self.agrees(j - 1, j)), None)
            if object_ is not None and not any(self.pos[j] in {"C-", "RR", "RI"} for j in range(left + 1, i - 1)):
                return "S", "perception_links_overt_object_and_manner_clause", [left, object_, i - 1, first]
        if self.lemmas[first] in {"ὁράω", "βλέπω", "ἐπιγινώσκω"} and self.parses[first][1] == "A":
            decision = self.temporal_perception_with_participial_complement(i, start, first)
            if decision is not None:
                return decision
        if first == i + 1 and self.lemmas[first] in {"παύω", "εἴωθα", "ἐθίζω"}:
            matrix = next((j for j in self.finite if first < j < min(self.end, first + 8)), None)
            if (matrix is not None and self.parses[matrix][3] == "I"
                    and (self.lemmas[first] == "παύω" and self.lemmas[matrix] in SPEECH_VERBS
                         and any(self.lemmas[j] == "προσεύχομαι" and self.parses[j][3] == "P"
                                 for j in self.prior_clause(i))
                         or self.lemmas[first] != "παύω" and self.lemmas[first + 1] == "πάλιν")):
                return "S", "completed_or_customary_action_frames_matrix", [first, matrix]
        return None

    def temporal_perception_with_participial_complement(self, i, start, first):
        end = self.sentence_stop(first, 25)
        controller = first + 1
        if self.lemmas[controller:controller + 1] == ["ἤδη"]:
            controller += 1
        if self.pos[controller:controller + 1] != ["RP"] or self.case(controller) != "A":
            return None
        state = next((j for j in range(controller + 1, min(end, controller + 5))
                      if self.parses[j][3:5] == "PA" and self.agrees(controller, j)), None)
        if state is None:
            return None
        matrix = next((j for j in self.finite if state < j < end), None)
        if (matrix is None or self.parses[matrix][1] != "A" or self.parses[matrix][3] != "I"
                or self.parses[first][0] != self.parses[matrix][0] or self.parses[first][5] != self.parses[matrix][5]
                or any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ὡς"} for j in range(state + 1, matrix))):
            return None
        subject = next((j for j in range(start, i) if self.pos[j] in {"N-", "RP"} and self.case(j) == "N"
                        and self.parses[j][5] == self.parses[matrix][5]), None)
        separator = next((j for j in range(state + 1, matrix + 1)
                          if comma_boundary(self.sources[j - 1], self.sources[j])), None)
        if separator is not None or subject is not None and self.lemmas[matrix] in {
            "ἐμβριμάομαι", "ταράσσω", "ἐκπλήσσομαι", "ἀγανακτέω", "χαίρω",
        }:
            return "S", "perception_clause_frames_overt_reaction", [
                *([] if subject is None else [subject]), first, controller, state, matrix]
        return None

    def temporal_progression_with_comma(self, i, first):
        boundary = self.clause_stop(first, 17)
        if boundary >= self.end or not comma_boundary(self.sources[boundary - 1], self.sources[boundary]):
            return None
        verbs = [j for j in self.finite if first <= j < boundary]
        if len(verbs) > 2 or any(
            self.parses[j][:6] != self.parses[first][:6] or self.lemmas[j - 1] != "καί" for j in verbs[1:]
        ):
            return None
        if any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ὡς", "ἀλλά"} or self.pos[j] == "RR"
               for j in range(first + 1, boundary)):
            return None
        following = self.clause_stop(boundary, 23)
        matrix = next((j for j in self.finite if boundary <= j < following), None)
        if (matrix is None or self.parses[matrix][3] != "I"
                or any(self.pos[j] in {"C-", "RR", "RI"} for j in range(boundary, matrix))):
            return None
        motion_or_time = self.lemmas[first] in TEMPORAL_FRAME_VERBS | {"πορεύομαι", "διαπορεύομαι", "συμβάλλω"}
        temporal_expression = any(self.lemmas[j] in TEMPORAL_NOUNS and self.case(j) == "A"
                                  for j in range(i + 2, boundary))
        same_actor = (self.parses[first][0] == self.parses[matrix][0]
                      and self.parses[first][5] == self.parses[matrix][5])
        if (motion_or_time and same_actor or temporal_expression
                or self.parses[first][1] == "I" and self.parses[matrix][1] == "A" and same_actor):
            return "S", "temporal_frame_bounded_by_matrix_comma", [i + 1, *verbs, boundary - 1, matrix]
        return None

    def comparison_with_repeated_inflection(self, i, start):
        right = i + 1
        if self.lemmas[right] in NEGATION:
            right += 1
        if right >= self.end or self.parses[right][3] != "P" or self.case(right) not in {"N", "A", "D"}:
            return None
        lower = max(start, i - 9)
        for before in range(i - 1, lower - 1, -1):
            if self.pos[before] in {"RR", "RI", "C-"}:
                break
            if (self.parses[before][3] == "P" and self.lemmas[before] == self.lemmas[right]
                    and self.agrees(before, right)):
                earlier_negative = before > 0 and self.lemmas[before - 1] in NEGATION
                if earlier_negative or right != i + 1:
                    negative = before - 1 if earlier_negative else i + 1
                    return "S", "participial_comparison_repeats_polarity_marked_predicate", [before, negative, right]
        return None

    def comparison_with_bounded_role(self, i, start, left):
        head = self.comparison_nominal_head(i)
        if head is None and i + 1 < self.end and self.parses[i + 1][3] == "P":
            head = i + 1
        if head is None:
            return None
        end = self.clause_stop(head, 16)
        role = {"ἀποδέχομαι", "δέχομαι", "ἡγέομαι", "κρίνω", "λογίζομαι", "νομίζω", "νουθετέω",
                "προσάγω", "προσφέρω", "ὑποδέχομαι", "ἀποδείκνυμι"}
        case = self.case(head)
        if case == "A" and (self.pos[head] in {"N-", "A-", "RP"} or self.parses[head][3] == "P"):
            agent = next((j for j in range(head + 1, min(end, head + 7))
                          if self.lemmas[j] in role and self.parses[j][3] in {"D", "I"}), None)
            if agent is not None and not any(self.pos[j] in {"C-", "RI", "RR"} for j in range(head + 1, agent)):
                controller = next((j for j in range(agent + 1, min(end, agent + 4))
                                   if self.pos[j] in {"RP", "RR"} and self.case(j) == "A"), None)
                if controller is None and i > start and self.pos[i - 1] == "RR" and self.case(i - 1) == "A":
                    controller = i - 1
                if controller is not None:
                    return "S", "preposed_role_between_overt_object_and_evaluation", [head, agent, controller]
            if left is not None and self.lemmas[left] in role:
                controller = next((j for j in range(i - 1, max(start - 1, left - 5), -1)
                                   if self.pos[j] in {"N-", "RP"} and self.case(j) == "A"
                                   and (self.parses[head][3] != "P" or self.agrees(head, j))), None)
                if controller is not None and not any(self.pos[j] in {"RR", "RI", "C-"}
                                                      for j in range(min(left, controller) + 1, i)):
                    return "S", "object_role_selected_by_evaluation_or_reception", [left, controller, head]
        if case == "D":
            return self.comparison_with_dative_role(i, start, head, end)
        if case == "G" or case == "N":
            return self.comparison_with_agreeing_predicate(i, start, left, head, end)
        return None

    def comparison_with_dative_role(self, i, start, head, end):
        role_verbs = SPEECH_VERBS | {"διαλέγομαι", "προσφέρω", "ἀπονέμω", "ὑπακούω"}
        lower = max(start, i - 8)
        upper = min(end, head + 7)
        for verb in range(lower, upper):
            if self.lemmas[verb] not in role_verbs or self.pos[verb] != "V-":
                continue
            recipient = next((j for j in range(lower, upper) if self.pos[j] == "RP" and self.case(j) == "D"
                              and self.parses[j][5:7] in {self.parses[head][5:7], self.parses[head][5] + "-"}
                              and (j < i or j > head)), None)
            if recipient is not None:
                return "S", "dative_role_with_overt_personal_recipient", [recipient, verb, head]
            if (head == i + 1 and verb == head + 1 and self.parses[verb][:4] == "1PAI"
                    and self.lemmas[verb] == "λέγω" and self.parses[head][5] == "P"):
                return "S", "dative_role_of_addressee_of_speech", [head, verb]
        return None

    def comparison_with_agreeing_predicate(self, i, start, left, head, end):
        copulas = {"εἰμί", "γίνομαι", "ὑπάρχω"}
        case = self.case(head)
        following = next((j for j in self.finite if head < j < end), None)
        agreement = next((j for j in range(i - 1, max(start - 1, i - 7), -1)
                          if self.pos[j] in {"N-", "RP", "A-"} and self.case(j) == "N"), None)
        if case == "N" and following is not None and self.lemmas[following] in copulas:
            opening = max(start, i - 2)
            prefaced = any(self.lemmas[j] in {"ἀλλά", "δέ", "ὡς"} for j in range(opening, i))
            if (self.parses[following][5] == self.parses[head][5]
                    and (self.parses[following][0] in {"1", "2"} or prefaced)
                    and not any(self.pos[j] in {"RR", "RI", "C-"} for j in range(head + 1, following))):
                return "S", "preposed_comparison_with_agreeing_copula", [head, following]
        if case == "N" and self.parses[head][3] == "P":
            if (left is not None and self.parses[left][0] in {"1", "2"} and self.parses[left][5] == self.parses[head][5]
                    and self.lemmas[left] in {"γράφω", "λέγω", "κρίνω", "μιμνῄσκομαι", "προλέγω", "φημί"}):
                return "S", "participial_qualification_of_speaker_or_addressee", [left, head]
        if (case == "N" and left is not None and self.lemmas[left] in copulas
                and self.parses[left][5] == self.parses[head][5] and following is None
                and i > left + 1 and all(self.pos[j] not in {"C-", "RR", "RI"} for j in range(left + 1, i))):
            preceding = i - 1
            if (self.pos[preceding] == "A-" and self.case(preceding) == "N"
                    and self.lemmas[preceding] not in CARDINALS | ORDINALS and self.agrees(preceding, head)):
                return "S", "nominal_benchmark_modifies_agreeing_copular_adjective", [left, preceding, head]
        if (case == "G" and self.parses[head][3] == "P" and i - 1 >= start
                and (prior := next((j for j in range(i - 1, max(start - 1, i - 7), -1)
                                    if self.parses[j][3:5] == "PG" and self.agrees(j, head)), None)) is not None
                and left is not None):
            return "S", "genitive_participle_qualifies_agreeing_constituent", [left, prior, head]
        if (case == "N" and agreement is not None and i - agreement <= 4 and following is not None
                and self.lemmas[following] == "περιπατέω" and self.pos[head] == "N-"
                and self.parses[head + 1][3] == "P" and self.agrees(head, head + 1)):
            return "S", "preposed_simile_applied_to_overt_walking_subject", [agreement, head, head + 1, following]
        return None

    def comparison_with_parallel_simile(self, i, start):
        """Recognize paired explicit benchmarks under parallel description."""
        head = self.comparison_nominal_head(i)
        if head is None or self.case(head) not in {"N", "G", "A", "D"}:
            return None
        scope = range(max(0, start - 16), min(self.end, i + 20))
        subject = next((j for j in range(i - 1, max(start - 1, i - 5), -1)
                        if self.pos[j] == "N-" and self.case(j) == "N" and j > 0
                        and self.pos[j - 1] == "RA" and self.agrees(j - 1, j)), None)
        end = self.clause_stop(head, 9)
        if subject is not None and self.case(head) in {"N", "G"} and not any(i < j < end for j in self.finite):
            for marker in scope:
                if marker == i or self.lemmas[marker] != "ὡς" or self.pos[marker] != "C-":
                    continue
                benchmark = self.comparison_nominal_head(marker)
                if benchmark is None or self.case(benchmark) not in {"N", "G"}:
                    continue
                if marker < i and any(consecutive_sentence(self.rows[j]) for j in range(benchmark, start)):
                    continue
                if marker > i and any(consecutive_sentence(self.rows[j]) for j in range(head, marker)):
                    continue
                left = self.left_start(marker)
                parallel = next((j for j in range(marker - 1, max(left - 1, marker - 5), -1)
                                 if self.pos[j] == "N-" and self.case(j) == "N" and j > 0
                                 and self.pos[j - 1] == "RA" and self.agrees(j - 1, j)), None)
                if (parallel is not None and parallel != subject
                        and not any(j in self.finite for j in range(parallel + 1, marker))):
                    return "S", "paired_nominal_similes_under_parallel_subjects", [subject, head, parallel, marker, benchmark]
        if any(j in self.finite for j in range(i + 1, end)):
            return None
        comparison = next((j for j in range(i - 1, max(0, start - 13) - 1, -1)
                           if self.lemmas[j] == "ὅμοιος" and self.pos[j] == "A-"), None)
        if (comparison is not None and self.case(head) == "D" and self.pos[comparison + 1] == "N-"
                and self.case(comparison + 1) == "D" and self.lemmas[comparison + 1] == self.lemmas[head]
                and not any(consecutive_sentence(self.rows[j]) for j in range(comparison, i))):
            return "S", "explicit_likeness_expands_repeated_dative_benchmark", [comparison, comparison + 1, head]
        return None

    def comparison_with_elliptical_recipient(self, i, start):
        if self.lemmas[i + 1:i + 2] != ["καί"] or i + 2 >= self.end:
            return None
        head = i + 2
        if self.pos[head] not in {"RP", "RA", "RD"} or self.case(head) not in {"N", "D", "A"}:
            return None
        end = self.sentence_stop(head, 19)
        if any(head <= j < end for j in self.finite):
            return None
        preceding = range(max(0, i - 16), i)
        verbs_by_case = {
            "N": {"ἀποκτέννω", "γίνομαι", "δέχομαι", "εἰμί", "ἔχω", "λαμβάνω", "πάσχω"},
            "D": {"δίδωμι", "δωρέομαι", "χαρίζομαι"},
            "A": {"δέχομαι", "προσλαμβάνομαι", "στρεβλόω", "ὑποδέχομαι"},
        }
        case = self.case(head)
        governing = next((j for j in reversed(preceding) if self.lemmas[j] in verbs_by_case[case]
                          and self.parses[j][3] in {"D", "I", "N"}
                          and not any(consecutive_sentence(self.rows[k]) for k in range(j, i))), None)
        if governing is not None:
            if case == "N" and self.lemmas[governing] == "ἀποκτέννω" and self.parses[governing][2] != "P":
                return None
            overt = next((j for j in range(max(start, governing - 5), i) if self.case(j) == case
                          and self.pos[j] in {"RP", "N-", "RR", "RD"}
                          and not (case == "N" and self.lemmas[governing] in {"γίνομαι", "εἰμί"})
                          and self.lemmas[j] != self.lemmas[head]), None)
            if overt is not None or case == "N" and self.parses[governing][0] in {"1", "2"}:
                recorded = [] if overt is None else [overt]
                return "S", "elliptical_kai_comparison_uses_prior_predicate", [governing, *recorded, i + 1, head]
        return None

    def comparison_in_perception_frame(self, i, start, left):
        perception = {"βλέπω", "θεάομαι", "θεωρέω", "ὁράω", "ἀκούω"}
        if left is None and start > 0 and comma_boundary(self.sources[start - 1], self.sources[start]):
            left = next((j for j in reversed(self.prior_clause(start)) if j >= start - 8
                         and self.lemmas[j] in perception and is_finite(self.parses[j])), None)
        if left is None or self.lemmas[left] not in perception:
            return None
        head = self.comparison_nominal_head(i)
        if head is None or self.case(head) != "A":
            return None
        barrier = any(self.pos[j] in {"C-", "RR", "RI"} and self.lemmas[j] not in {"καί", "τις"}
                      for j in range(left + 1, i))
        if barrier:
            return None
        if self.lemmas[left] == "ἀκούω" and self.lemmas[head] == "φωνή" and left + 1 == i:
            imagined = next((j for j in range(head + 1, self.clause_stop(head, 16)) if self.pos[j] == "N-"
                             and self.case(j) == "G" and self.lemmas[j] in {"βροντή", "ὕδωρ", "ὄχλος"}), None)
            if imagined is not None:
                return "S", "auditory_comparison_with_explicit_benchmark_source", [left, head, imagined]
        antecedent = next((j for j in range(i - 1, max(left, i - 5), -1)
                           if self.case(j) == "A" and self.pos[j] in {"N-", "RP"}), None)
        if antecedent is None or head + 1 >= self.end:
            return None
        qualifier = next((j for j in range(head + 1, self.clause_stop(head, 11))
                          if self.parses[j][3:5] == "PA" and (self.agrees(j, head) or self.agrees(j, antecedent))), None)
        earlier_state = next((j for j in range(left + 1, i) if self.parses[j][3:5] == "PA"
                              and self.agrees(j, antecedent)), None)
        if qualifier is not None and earlier_state is not None and self.lemmas[antecedent] != self.lemmas[head]:
            return "S", "object_simile_with_participial_description", [left, earlier_state, antecedent, head, qualifier]
        return None

    def comparison_under_shared_preposition(self, i):
        if self.pos[i + 1:i + 2] != ["P-"]:
            return None
        preposition = i + 1
        end = self.clause_stop(preposition, 14)
        head = self.prepositional_complement(preposition, end)
        if head is None:
            return None
        for other in range(max(0, i - 10), min(self.end - 1, i + 10)):
            if other == i or self.lemmas[other] != "ὡς" or self.pos[other + 1] != "P-":
                continue
            first, second = sorted((i, other))
            if (self.lemmas[other + 1] != self.lemmas[preposition]
                    or self.lemmas[second - 1] not in {"ἀλλά", "καί"}
                    or any(consecutive_sentence(self.rows[j]) or is_finite(self.parses[j]) or self.pos[j] == "RR"
                           for j in range(first + 1, second))):
                continue
            limit = i if other < i else self.clause_stop(other + 1, 12)
            partner = self.prepositional_complement(other + 1, limit)
            if partner is not None and self.case(partner) == self.case(head):
                return "S", "parallel_comparisons_repeat_governed_preposition", [
                    preposition, head, other, other + 1, partner, second - 1]
        return None

    def comparison_with_lexically_selected_noun(self, i, left):
        head = self.comparison_nominal_head(i)
        if head is None:
            return None
        end = self.clause_stop(head, 16)
        previous = range(max(0, i - 12), i)
        # A small role or benchmark lexicon is useful when agreement and word
        # order alone leave both an argument and a comparison available.
        selected = {
            "πάσχω": {"φονεύς", "κλέπτης", "κακοποιός", "ἀλλοτριεπίσκοπος", "χριστιανός", "κακοῦργος"},
            "συγκακοπαθέω": {"στρατιώτης"}, "κακοπαθέω": {"κακοῦργος"},
            "ἥκω": {"κλέπτης"}, "καταλαμβάνω": {"κλέπτης"},
            "σινιάζω": {"σῖτος"}, "καταβαίνω": {"περιστερά"},
            "συνιστάνω": {"διάκονος"}, "διακονέω": {"οἰκονόμος"},
            "περιπατέω": {"τέκνον"}, "οἰκοδομέω": {"λίθος"},
            "καίω": {"λαμπάς"}, "πίπτω": {"νεκρός"}, "λαλέω": {"δράκων"},
            "ἐκπίπτω": {"ἄνθος"}, "παρέρχομαι": {"ἄνθος"},
        }
        predicate = next((j for j in reversed(previous) if self.lemmas[head] in selected.get(self.lemmas[j], ())
                          and self.pos[j] == "V-" and not any(consecutive_sentence(self.rows[k])
                                                             for k in range(j, i))), None)
        if predicate is None and self.case(head) == "N":
            predicate = next((j for j in range(head + 1, end) if is_finite(self.parses[j])
                              and self.lemmas[head] in selected.get(self.lemmas[j], ())
                              and self.parses[j][5] == self.parses[head][5]), None)
        if (predicate is not None and self.case(head) in {"N", "A"} and (left is None or predicate >= left)
                and not any(self.pos[j] in {"RR", "RI"} for j in range(min(i, predicate) + 1, max(i, predicate)))):
            return "S", "explicit_lexical_benchmark_in_predicate_scope", [predicate, head]
        if (self.lemmas[head] == "κόκκος" and self.lemmas[head + 1:head + 2] == ["σίναπι"]
                and left is not None and self.lemmas[left] == "ἔχω" and self.case(head) == "A"):
            faith = next((j for j in range(left + 1, i) if self.lemmas[j] == "πίστις" and self.case(j) == "A"), None)
            if faith is not None:
                return "S", "stated_quality_measured_by_nominal_simile", [left, faith, head, head + 1]
        if (self.lemmas[head] == "ἄμμος" and self.case(head) == "N"
                and (count := next((j for j in reversed(previous) if self.lemmas[j] == "ἀριθμός"
                                    and self.case(j) == "N"), None)) is not None):
            shore = next((j for j in range(head + 1, min(head + 5, end))
                          if self.lemmas[j] == "θάλασσα" and self.case(j) == "G"), None)
            if shore is not None:
                return "S", "number_compared_with_explicit_sand_benchmark", [count, head, shore]
        return None

    def comparison_in_parallel_contrasts(self, i):
        head = self.parallel_contrast_heads(i)
        if head is None:
            return None
        peers = []
        for marker in range(max(0, i - 32), min(self.end, i + 30)):
            if marker == i or self.lemmas[marker] != "ὡς" or self.pos[marker] != "C-":
                continue
            lower, upper = sorted((i, marker))
            if any(consecutive_sentence(self.rows[j]) for j in range(lower, upper)):
                continue
            if partner := self.parallel_contrast_heads(marker):
                peers.append((marker, partner))
        if len(peers) >= 2:
            first, second = peers[:2]
            return "S", "paired_descriptions_in_series_of_nominative_plural_contrasts", [
                *head, first[0], *first[1], second[0], *second[1]]
        return None

    def parallel_contrast_heads(self, marker):
        right = self.clause_stop(marker + 1, 10)
        if marker + 1 >= right:
            return None
        pivot = next((j for j in range(marker + 2, right) if self.lemmas[j] in {"καί", "δέ"}), None)
        if pivot is None:
            return None
        first = next((j for j in range(marker + 1, pivot) if self.parses[j][4:6] == "NP"
                      and (self.pos[j] in {"A-", "N-"} or self.parses[j][3] == "P")), None)
        second = next((j for j in range(pivot + 1, right) if self.parses[j][4:6] == "NP"
                       and (self.pos[j] in {"A-", "N-"} or self.parses[j][3] == "P")
                       or self.parses[j][:6] == "1PAI-P"), None)
        if (first is not None and second is not None and self.lemmas[first] != self.lemmas[second]
                and not any(self.pos[j] in {"RR", "RI"} or self.lemmas[j] in {"ὡς", "ἀλλά"}
                            for j in range(first + 1, second))):
            return [first, pivot, second]
        return None

    def correction_with_shared_syntax(self, i, start):
        if not i or i + 1 >= self.end:
            return None
        left = self.preceding_sentence(i, limit=30)
        right = range(i + 1, self.clause_stop(i + 1, 21))
        left_verb = next((j for j in reversed(left) if j in self.finite), None)
        right_verb = next((j for j in right if j in self.finite), None)
        if (linked := self.correction_with_embedded_material(i, left, right)) is not None:
            return linked
        if right_verb is None:
            sequence = self.reiterated_additive_series(i)
            if sequence is not None:
                return sequence
            limit = self.reversal_of_explicit_quantity_or_possibility(i, left, right)
            if limit is not None:
                return limit
        if i == start:
            correction = self.repeated_frame_corrects_interrupted_prohibition(i, right_verb)
            if correction is not None:
                return correction
        negatives = NEGATION | {"οὐδέ", "μηδέ", "οὐδέποτε", "οὐκέτι", "μηκέτι", "οὐδείς", "μηδείς"}
        negation = next((j for j in reversed(left) if self.lemmas[j] in negatives), None)
        if negation is None or "ἀλλά" in self.lemmas[negation + 1:i]:
            return None
        if (matched := self.corrective_shared_constituent(i, left, right, negation, left_verb, right_verb)) is not None:
            return matched
        if (right_verb is None and left_verb is not None
                and (means := self.correction_with_opposed_means(i, right, left_verb)) is not None):
            return means
        if (right_verb is None and negation < i - 1
                and (nominal := self.verbless_predicate_replacement(i, left, negation, left_verb)) is not None):
            return nominal
        if (right_verb is not None and negation + 1 < i
                and self.lemmas[negation + 1] in CORRELATIVE_MANNER):
            changed = self.replacement_of_explicitly_denied_comparison(i, negation)
            if changed is not None:
                return changed
        if right_verb is None:
            contrast = self.correction_with_matched_fragments(i, right, negation, left_verb)
            if contrast is not None:
                return contrast
        if left_verb is None or negation > left_verb:
            return None
        if any(self.pos[j] == "RI" or self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ", "ἤ"}
               for j in range(negation + 1, left_verb)):
            return None
        if any(self.lemmas[j] == "γάρ" and j > negation + 1 for j in range(negation + 1, i)):
            return None
        if right_verb is not None and self.parses[right_verb][3] in {"I", "S", "D"}:
            same_person = (self.parses[left_verb][0] == self.parses[right_verb][0]
                           and self.parses[left_verb][5] == self.parses[right_verb][5])
            controlled = self.lemmas[left_verb] == self.lemmas[right_verb]
            unambiguous_speaker = (self.parses[left_verb][0] in {"1", "2"} and same_person
                                   and self.parses[left_verb][3] == self.parses[right_verb][3] == "I"
                                   and left_verb - negation <= 4 and start < i
                                   and not any(self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"}
                                               for j in range(left_verb + 1, right_verb) if j != i))
            if (controlled and same_person or unambiguous_speaker) and not any(
                self.lemmas[j] in negatives or self.pos[j] in {"RR", "RI", "C-"}
                for j in range(i + 1, right_verb)
            ):
                return "H", "negative_and_positive_predicates_share_overt_frame", [negation, left_verb, right_verb]
        if (right_verb is None and left_verb < negation + 2 and self.parses[left_verb][3] == "I"
                and negation >= left.start + 1 and not any(
                    self.pos[j] in {"RR", "RI"} for j in range(left_verb + 1, i)
                )):
            right_head = self.elliptical_contrast_head(i + 1, right.stop)
            if right_head is not None and self.case(i + 1) == "N":
                if self.lemmas[left_verb] == "εἰμί":
                    predicate = next((j for j in range(left_verb + 1, i) if self.case(j) == "N"
                                      and self.pos[j] in {"N-", "A-"}), None)
                    if predicate is not None:
                        return "H", "elliptical_predicate_replaces_negated_copular_description", [
                            negation, left_verb, predicate, right_head]
                    return None
                subject = next((j for j in range(negation - 1, max(left.start - 1, negation - 8), -1)
                                if self.pos[j] in {"N-", "RP"} and self.case(j) == "N"
                                and self.parses[j][5] == self.parses[left_verb][5]), None)
                if subject is not None:
                    return "H", "elliptical_subject_replaces_negated_subject_before_verb", [
                        subject, negation, left_verb, i + 1, right_head]
        return None

    def correction_with_opposed_means(self, i, right, left_verb):
        if (self.lemmas[right.start] != "ἐν" or not 0 < left_verb < i - 3
                or self.lemmas[left_verb - 1] not in NEGATION
                or self.parses[left_verb][3] not in {"S", "D", "I"}):
            return None
        head = self.prepositional_complement(right.start, right.stop)
        if head is None or self.lemmas[head] != "ἔργον" or self.case(head) != "D":
            return None
        second_negative = next((j for j in range(left_verb + 1, i)
                                if self.lemmas[j] in {"μηδέ", "οὐδέ"}), None)
        if second_negative is None:
            return None
        speech = next((j for j in range(left_verb + 1, second_negative)
                       if self.lemmas[j] == "λόγος" and self.case(j) == "D"), None)
        tongue = next((j for j in range(second_negative + 1, i)
                       if self.lemmas[j] == "γλῶσσα" and self.case(j) == "D"), None)
        if speech is not None and tongue is not None:
            return "H", "positive_means_replaces_two_negated_speech_instrumentals", [
                left_verb - 1, left_verb, speech, second_negative, tongue, right.start, head]
        return None

    def correction_with_embedded_material(self, i, left, right):
        # A relative clause inside a prohibition must not become the antecedent of ἀλλά.
        second = right.start
        if self.parses[second][3] == "D" and self.parses[second][0] == "2":
            relative = next((j for j in reversed(left) if self.pos[j] == "RR"
                             and j >= max(2, left.start + 1) and self.pos[j - 1] == "P-"
                             and comma_boundary(self.sources[j - 2], self.sources[j - 1])), None)
            if relative is not None and any(relative < j < i for j in self.finite):
                directive = next((j for j in range(relative - 2, left.start, -1)
                                  if self.parses[j][3] in {"D", "S"} and self.parses[j][0] == "2"
                                  and self.parses[j][5] == self.parses[second][5]
                                  and self.lemmas[j - 1] == "μή"), None)
                if directive is not None:
                    return "H", "positive_command_replaces_prohibition_across_relative_aside", [
                        directive - 1, directive, relative - 1, relative, second]
            anchor = next((j for j in reversed(left) if j >= max(2, left.start + 2)
                           and self.parses[j][3:6] == "PNP" and self.parses[second][5] == "P"
                           and self.lemmas[j - 2:j] == ["μή", "ἑαυτοῦ"]), None)
            if anchor is not None and self.lemmas[second] in {"δίδωμι", "ποιέω", "ὑποτάσσω"}:
                address = next((j for j in range(anchor + 1, i) if self.case(j) == "V" and self.parses[j][5] == "P"), None)
                if address is not None and not any(anchor < j < i for j in self.finite):
                    return "H", "directive_replaces_negative_participle_with_overt_address", [
                        anchor - 2, anchor - 1, anchor, address, second]
        if (self.pos[second] == "RR" and self.case(second) in {"A", "N"}
                and all(self.pos[j] not in {"RR", "RI"} for j in range(second + 1, right.stop))):
            end = self.sentence_stop(second, 22)
            resumed = next((j for j in range(second + 2, end - 1) if self.lemmas[j] == "οὗτος" and self.case(j) == "A"
                            and is_finite(self.parses[j + 1])), None)
            if resumed is not None and self.parses[resumed + 1][3] in {"D", "I"}:
                prior = next((j for j in reversed(left) if self.pos[j] in {"RR", "RI"} and self.case(j) == "A"
                              and j + 1 < i and is_finite(self.parses[j + 1])), None)
                negative = next((j for j in reversed(left) if prior is not None and j < prior
                                 and self.lemmas[j] in NEGATION), None)
                if negative is not None and prior is not None:
                    return self.corrective_resumption_of_relative_syntax(i, second, resumed, prior, negative)
        return None

    def corrective_resumption_of_relative_syntax(self, i, second, resumed, prior, negative):
        if (self.pos[prior] == "RI" and self.lemmas[second + 1:second + 2] in (["ἄν"], ["ἐάν"])
                and self.lemmas[prior + 1] == self.lemmas[resumed + 1]
                and self.parses[prior + 1][3] == "S" and self.parses[resumed + 1][3] == "D"):
            return "H", "positive_relative_directive_reprises_negated_question_about_action", [
                negative, prior, prior + 1, second, resumed, resumed + 1]
        if (self.pos[prior] == "RR" and prior + 3 < i and self.lemmas[prior + 2:prior + 3] == ["οὗτος"]
                and self.parses[prior + 3][:6] == self.parses[resumed + 1][:6]
                and self.lemmas[prior + 3] in {"ποιέω", "πράσσω"}
                and self.lemmas[resumed + 1] in {"ποιέω", "πράσσω"}
                and self.lemmas[second + 1] != self.lemmas[prior + 1]
                and not any(consecutive_sentence(self.rows[j]) for j in range(prior, i))):
            return "H", "opposed_relative_frames_share_resumptive_object", [
                negative, prior, prior + 1, prior + 2, prior + 3, second, second + 1, resumed, resumed + 1]
        return None

    def reversal_of_explicit_quantity_or_possibility(self, i, left, right):
        first, second = i - 1, right.start
        if (i >= 3 and second + 1 < self.end and self.lemmas[first - 1] == self.lemmas[second] == "ἕως"
                and self.lemmas[first].endswith("κις") and self.lemmas[second + 1].endswith("κις")):
            denial = next((j for j in reversed(left) if self.lemmas[j:j + 2] == ["οὐ", "λέγω"]
                           and self.parses[j + 1][3] == "I"), None)
            if denial is not None:
                return "H", "quantity_replacement_retains_explicit_limit_marker", [
                    denial, denial + 1, first - 1, first, second, second + 1]
        if self.lemmas[second] not in NEGATION or self.lemmas[second + 1:second + 2] != ["παρά"]:
            return None
        head = self.prepositional_complement(second + 1, right.stop)
        if head is None or self.case(head) != "D" or self.lemmas[first] != "ἀδύνατος":
            return None
        prior = next((j for j in reversed(left) if self.lemmas[j] == "παρά" and j < first), None)
        if prior is not None and (complement := self.prepositional_complement(prior, i)) is not None:
            if self.case(complement) == "D" and self.lemmas[complement] != self.lemmas[head]:
                return "H", "negative_second_member_reverses_impossibility_in_parallel_datives", [
                    prior, complement, first, second, second + 1, head]
        return None

    def corrective_shared_constituent(self, i, left, right, negation, left_verb, right_verb):
        second = right.start
        if right_verb is None and self.pos[second] == "P-" and self.lemmas[second] == "ἐπί":
            head = self.prepositional_complement(second, right.stop)
            prior = next((j for j in reversed(left) if negation < j < i and self.lemmas[j] == "ὑπό"), None)
            if (head is not None and prior is not None and left_verb is not None and left_verb < prior
                    and self.lemmas[left_verb] == "τίθημι" and self.case(head) == "A"
                    and (complement := self.prepositional_complement(prior, i)) is not None and self.case(complement) == "A"):
                return "H", "opposed_spatial_complements_share_placement_predicate", [
                    negation, left_verb, prior, complement, second, head]
        if right_verb is None and left_verb is not None and self.lemmas[left_verb] == "εἰμί":
            adopted = self.elliptical_contrast_head(second, right.stop)
            if adopted is not None and self.pos[second] == "RA" and self.case(second) == "N":
                before = next((j for j in range(left_verb + 1, i)
                               if self.parses[j][3:5] == "PN" and self.pos[j - 1] == "RA"
                               and self.agrees(j - 1, j)), None)
                counterpart = next((j for j in range(adopted + 1, right.stop)
                                    if before is not None and self.parses[j][3:5] == "PN"
                                    and self.agrees(j, adopted) and self.lemmas[j] == self.lemmas[before]), None)
                if counterpart is not None and negation < left_verb:
                    return "H", "repeated_participle_anchors_copular_subject_correction", [
                        negation, left_verb, before, adopted, counterpart]
        if (right_verb is None and left_verb is not None and self.lemmas[left_verb] in {"φαίνω", "φαίνομαι", "ἀρέσκω"}
                and self.case(second) == "D" and left_verb > negation):
            after = self.elliptical_contrast_head(second, right.stop)
            before = next((j for j in range(left_verb + 1, i) if self.pos[j] in {"N-", "RP"}
                           and self.case(j) == "D" and self.pos[j - 1] != "P-"), None)
            if (after is not None and before is not None and self.case(after) == "D"
                    and not any(self.pos[j] in {"RR", "RI", "C-"} for j in range(left_verb + 1, i))):
                return "H", "negated_recipient_replaced_under_same_predicate", [negation, left_verb, before, after]
        return None

    def reiterated_additive_series(self, i):
        """An unnegated chain of objects can use ἀλλά for emphatic addition."""
        first = i
        while first >= 2 and self.lemmas[first - 2] == "ἀλλά" and self.pos[first - 1] == "N-":
            if self.case(first - 1) != "A" or not comma_boundary(self.sources[first - 1], self.sources[first]):
                return None
            first -= 2
        members = []
        for connective in range(first, min(self.end - 1, first + 18), 2):
            if (self.lemmas[connective] != "ἀλλά" or self.pos[connective + 1] != "N-"
                    or self.case(connective + 1) != "A"):
                break
            members.append(connective + 1)
        if len(members) < 3 or i + 1 not in members or first < 2 or self.case(first - 1) != "A":
            return None
        if not comma_boundary(self.sources[first - 1], self.sources[first]) or self.pos[first - 1] != "N-":
            return None
        beginning = self.left_start(first - 1)
        predicate = next((j for j in range(first - 2, beginning - 1, -1)
                          if self.lemmas[j] in {"κατεργάζομαι", "παρέχω", "ποιέω"} and self.parses[j][3] == "I"), None)
        if predicate is not None and not any(self.lemmas[j] in NEGATION for j in range(beginning, first)):
            return "C", "emphatic_additive_series_of_objects", [predicate, first - 1, *members]
        return None

    def verbless_predicate_replacement(self, i, left, negation, left_verb):
        first, second = i - 1, i + 1
        if (self.pos[first] == self.pos[second] == "A-" and self.agrees(first, second)
                and self.case(first) == "N" and self.lemmas[first] != self.lemmas[second]
                and first == negation + 1):
            subject = next((j for j in range(negation - 1, max(left.start - 1, negation - 8), -1)
                            if self.pos[j] == "N-" and self.agrees(j, first)), None)
            if subject is not None and (left_verb is None or self.lemmas[left_verb] == "εἰμί"):
                return "H", "paired_predicate_adjectives_with_opposite_polarity", [subject, negation, first, second]
        if left_verb is None or self.lemmas[left_verb] != "εἰμί":
            return None
        if (left_verb == i - 1 and negation == i - 2 and self.lemmas[negation] == "οὐδείς"
                and self.case(negation) == "N" and self.case(second) == "N" and self.pos[second] == "N-"):
            return "H", "positive_subject_contrasts_with_prior_null_copular_predicate", [negation, left_verb, second]
        if (self.case(first) == "G" and self.case(second) == "G" and self.agrees(first, second)
                and left_verb in range(negation + 1, first)
                and self.lemmas[first] == "νεκρός" and self.lemmas[second] == "ζάω"
                and self.parses[second][3] == "P"):
            return "H", "copular_predicate_contrasts_dead_and_living_genitives", [negation, left_verb, first, second]
        if (left_verb == i - 4 and self.lemmas[negation + 1:left_verb] in ([], ["γάρ"], ["δέ"])
                and self.pos[i - 3:i] == ["N-", "RA", "N-"]
                and self.pos[second] == "N-" and self.case(i - 3) == self.case(second) == "G"
                and self.lemmas[i - 3] != self.lemmas[second] and self.agrees(i - 3, second)
                and self.case(first) == "N" and self.agrees(first - 1, first)
                and self.parses[left_verb][5] == self.parses[first][5]
                and self.sources[second]["text"].translate(APPARATUS_MARKS).endswith((".", "·", ")", "),"))):
            return "H", "genitive_predicates_share_postposed_copular_subject", [
                negation, left_verb, i - 3, first, second]
        return None

    def replacement_of_explicitly_denied_comparison(self, i, negation):
        if i + 3 >= self.end or self.pos[i + 1] != "RR" or self.lemmas[i + 2] != "ἄν":
            return None
        denied = self.predicate(negation + 1, limit=8)
        replacement = self.predicate(i + 2, limit=9)
        if (denied is None or replacement is None or denied >= i
                or self.parses[replacement][3] != "S" or self.parses[denied][3] != "I"):
            return None
        conclusion = next((j for j in self.finite if replacement < j <= replacement + 12
                           and self.parses[j][1:4] in {"FAI", "FMI", "FPI"}), None)
        if conclusion is not None:
            return "H", "new_generalization_replaces_denied_pattern", [
                negation, negation + 1, denied, i + 1, replacement, conclusion]
        return None

    def repeated_frame_corrects_interrupted_prohibition(self, i, right_verb):
        """Recover the correction after a parenthetical εἰ δὲ μή consequence."""
        beginning = i + 1
        if right_verb is not None and right_verb != beginning:
            return None
        if right_verb is not None:
            beginning += 1
        stop = self.clause_stop(beginning, 15)
        if (self.pos[beginning:beginning + 4] != ["N-", "A-", "P-", "N-"]
                or self.pos[beginning + 4:beginning + 5] != ["A-"] or beginning + 4 >= stop
                or self.lemmas[beginning + 2] != "εἰς"
                or self.lemmas[beginning + 4] not in {"καινός", "νέος"}
                or not self.agrees(beginning, beginning + 1) or not self.agrees(beginning + 3, beginning + 4)):
            return None
        for previous in range(i - 4, max(-1, i - 44), -1):
            if (previous < 7 or self.lemmas[previous:previous + 2] != ["εἰ", "δέ"]
                    or self.lemmas[previous + 2] not in {"μή", "μήγε"}):
                continue
            first = previous - 5
            if (self.lemmas[first:first + 4] != self.lemmas[beginning:beginning + 4]
                    or self.lemmas[first + 4] != "παλαιός" or not self.agrees(first + 3, first + 4)):
                continue
            predicate = first - 1
            if (self.lemmas[first - 2] in NEGATION | {"οὐδέ", "μηδέ", "οὐδείς"}
                    and self.parses[predicate][3] == "I"
                    and (right_verb is None or self.lemmas[right_verb] == self.lemmas[predicate])):
                return "H", "correction_resumes_prohibition_after_explicit_exception", [
                    first - 2, predicate, first, first + 3, first + 4, previous, previous + 2,
                    *([] if right_verb is None else [right_verb]), beginning, beginning + 3, beginning + 4]
        return None

    def correction_with_matched_fragments(self, i, right, negation, left_verb):
        other = right.start
        if self.lemmas[other] in NEGATION | {"οὐδέ", "μηδέ", "ἤ"}:
            return None
        # Two selected infinitives can express alternatives under the same verb.
        if (left_verb is not None and self.lemmas[left_verb] in {"κρίνω", "θέλω", "δύναμαι", "δεῖ", "ἐξουσιάζω"}
                and left_verb < negation < i and self.parses[other][3] == "N"):
            first = next((j for j in range(negation + 1, i) if self.parses[j][3] == "N"), None)
            if first is not None and all(self.pos[j] not in {"C-", "RI", "RR"} for j in range(negation + 1, i)):
                return "H", "infinitival_replacement_under_same_selecting_verb", [left_verb, negation, first, other]
        if self.case(other) in {"A", "D", "G"} and self.case(i - 1) == self.case(other):
            if (self.pos[i - 1] in {"N-", "A-", "V-"} and self.pos[i - 1] == self.pos[other]
                    and self.lemmas[i - 1] != self.lemmas[other]
                    and (i - negation <= 5 or left_verb is not None and self.lemmas[left_verb] == "εἰμί")):
                parallel_participles = self.pos[other] == "V-" and self.parses[i - 1][3] == self.parses[other][3] == "P"
                nominal_copula = (self.case(other) == "G" and left_verb is not None
                                  and self.lemmas[left_verb] == "εἰμί" and not any(
                                      self.pos[j] in {"P-", "RI", "RR"} for j in range(left_verb + 1, i)
                                  ))
                if parallel_participles or nominal_copula:
                    verbs = [] if left_verb is None else [left_verb]
                    return "H", "matched_oblique_replacement_with_explicit_negation", [
                        negation, *verbs, i - 1, other]
        if self.pos[other] == "RA" and self.case(other) in {"A", "N", "D"}:
            second = self.elliptical_contrast_head(other, right.stop)
            if second is None:
                return None
            for member in range(i - 1, negation, -1):
                if self.pos[member] != "RA" or self.case(other) != self.case(member):
                    continue
                first = self.elliptical_contrast_head(member, i)
                if first is None or self.lemmas[first] == self.lemmas[second]:
                    continue
                if ((self.case(other) == "N" and self.parses[first][3] == self.parses[second][3] == "P"
                     and left_verb is not None and self.parses[left_verb][5] == self.parses[member][5])
                    or (self.case(other) == "A" and self.case(first) == self.case(second) == "G"
                        and first == member + 1 and second == other + 1)):
                    return "H", "parallel_articular_members_supply_corrective_ellipsis", [
                        negation, *([] if left_verb is None else [left_verb]), member, first, other, second]
        return None

    def inference_with_identified_premise(self, i, start):
        if not start or not 0 < i - start <= 4:
            return None
        earlier = self.preceding_sentence(start, limit=52)
        if not earlier:
            return None
        if self.parses[start][3] == "D" and i == start + 1:
            decision = self.directive_after_short_reply(i, start, earlier)
            if decision is not None:
                return decision
        if self.pos[start] == "RA" and self.pos[i + 1:i + 2] == ["A-"]:
            decision = self.question_with_repeated_predicate_adjective(i, start, earlier)
            if decision is not None:
                return decision
        if self.lemmas[start] in {"ὅταν", "ὥσπερ", "ὡς", "καθώς", "ἐάν"}:
            decision = self.inference_with_resumed_frame(i, start)
            if decision is not None:
                return decision
        return (self.inference_with_opening_anaphor(i, start, earlier)
                or self.exhortation_restates_overt_terms(i, start, earlier)
                or self.inference_with_overt_contrasting_action(i, start, earlier)
                or self.inference_reprises_prohibited_model(i, start, earlier)
                or self.inference_with_recognizable_argument_topic(i, start, earlier)
                or self.inference_reprises_named_or_repeated_event(i, start, earlier)
                or self.inference_completes_dispatch(i, start, earlier)
                or self.inference_in_quoted_response(i, start, earlier)
                or self.inference_with_subject_demonstrative(i, start, earlier)
                or self.inference_with_named_reprise_or_plan(i, start, earlier)
                or self.inference_with_repeated_argument(i, start))

    def inference_reprises_prohibited_model(self, i, start, earlier):
        if (i != start + 1 or self.lemmas[start] != "μή"
                or self.lemmas[i + 1:i + 3] != ["ὁμοιόω", "αὐτός"]
                or self.parses[i + 1][:6] not in {"2APS-P", "2APD-P"}
                or self.parses[i + 2][4:6] != "DP"):
            return None
        for comparison in reversed(earlier):
            if (comparison <= earlier.start + 1 or comparison + 3 >= earlier.stop
                    or self.lemmas[comparison] not in {"ὡς", "ὥσπερ", "καθώς"}
                    or self.lemmas[comparison - 2] != "μή" or self.parses[comparison - 1][:6] != "2AAS-P"
                    or self.pos[comparison + 1:comparison + 3] not in (["RA", "N-"], ["RA", "A-"])):
                continue
            model = comparison + 2
            if (self.parses[model][4:6] != "NP" or not self.agrees(model - 1, model)
                    or not comma_boundary(self.sources[model], self.sources[model + 1])):
                continue
            reason = model + 1
            if (self.parses[reason][:6] == "3PAI-P" and self.lemmas[reason + 1:reason + 3] == ["γάρ", "ὅτι"]
                    and not any(j in self.finite for j in range(comparison + 1, model + 1))):
                return "H", "renewed_prohibition_resumes_explicit_comparative_model", [
                    comparison - 2, comparison - 1, comparison, model, reason, reason + 1, start, i + 1, i + 2]
        return None

    def directive_after_short_reply(self, i, start, earlier):
        history = range(max(0, earlier.start - 13), start)
        terms = [j for j in history if self.pos[j] == "N-" and self.case(j) == "G"
                 and self.sources[j]["lemma"][:1].isupper()
                 and self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((".", "·"))
                 and j > 0 and self.sources[j - 1]["text"].translate(APPARATUS_MARKS).endswith("·")]
        for answer in reversed(terms):
            if not any(self.lemmas[j] in SPEECH_VERBS and self.parses[j][:4] in {"3PAI", "3AAI"}
                       for j in range(answer + 1, start)):
                continue
            right = range(i + 1, self.clause_stop(i + 1, 12))
            possessive = next((j for j in right if self.lemmas[j] == self.lemmas[answer]
                               and self.case(j) == "G" and self.pos[j - 1] == "RA"), None)
            if possessive is None:
                continue
            recipient = next((j for j in right if j > possessive and self.lemmas[j] == self.lemmas[answer]
                              and self.case(j) == "D"), None)
            if recipient is not None:
                return "H", "directive_applies_genitive_answer_to_named_recipient", [answer, start, possessive, recipient]
        return None

    def question_with_repeated_predicate_adjective(self, i, start, earlier):
        head = i + 1
        if not self.agrees(start, head):
            return None
        stop = self.clause_stop(head, 15)
        if (stop + 1 >= self.end or not self.sources[stop - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
                or self.lemmas[stop:stop + 2] != ["μή", "γίνομαι"] or self.parses[stop + 1][3] != "O"):
            return None
        adjective = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[head]
                          and self.pos[j] == "A-" and self.case(j) == "N"), None)
        assertion = next((j for j in range(head + 1, stop) if is_finite(self.parses[j])), None)
        if adjective is not None and assertion is not None:
            return "H", "rebutted_inference_recasts_earlier_adjective_as_subject", [
                adjective, start, head, assertion, stop + 1]
        return None

    def inference_with_resumed_frame(self, i, start):
        if i != start + 1:
            return None
        previous = range(max(0, start - PASSAGE_HISTORY), start)
        frame_end = self.clause_stop(i + 1, 18)
        if frame_end >= self.end or not comma_boundary(self.sources[frame_end - 1], self.sources[frame_end]):
            return None
        verb = next((j for j in range(i + 1, frame_end) if is_finite(self.parses[j])), None)
        if verb is None:
            return None
        if self.lemmas[start] in {"ὥσπερ", "ὡς", "καθώς"}:
            matrix = self.predicate(frame_end, limit=10, extra=POSTPOSITIVES)
            if self.lemmas[frame_end] not in CORRELATIVE_MANNER or matrix is None:
                return None
            frame_terms = self.discourse_terms(range(verb, frame_end))
            matrix_terms = self.discourse_terms(range(matrix, self.clause_stop(matrix, 13)))
            recalled = self.discourse_terms(previous)
            shared_frame = frame_terms.keys() & recalled.keys()
            shared_matrix = matrix_terms.keys() & recalled.keys()
            if shared_frame and shared_matrix and len(shared_frame | shared_matrix) >= 2:
                return "H", "resumed_analogy_repeats_both_topics", [
                    start, verb, frame_end, matrix, *(recalled[key] for key in shared_frame | shared_matrix),
                    *(frame_terms[key] for key in shared_frame), *(matrix_terms[key] for key in shared_matrix)]
        if self.lemmas[start] in {"ὅταν", "ἐάν"} and self.parses[verb][3] == "S":
            return self.inference_reusing_comparison_and_topic(start, verb, frame_end, previous)
        return None

    def inference_reusing_comparison_and_topic(self, start, verb, frame_end, previous):
        if self.lemmas[frame_end] != "μή" or self.parses[verb][0] != "2":
            return None
        command = self.predicate(frame_end, limit=4)
        if (command is None or self.parses[command][3] not in {"S", "D"}
                or self.parses[command][0] != self.parses[verb][0] or self.parses[command][5] != self.parses[verb][5]):
            return None
        prohibited = next((j for j in reversed(previous) if j + 2 < start
                           and self.lemmas[j:j + 3] == ["μή", self.lemmas[verb], "ἔμπροσθεν"]
                           and self.parses[j + 1][3] == "N"), None)
        if prohibited is None:
            return None
        place = next((j for j in range(command + 1, self.clause_stop(command, 8))
                      if self.lemmas[j] == "ἔμπροσθεν"), None)
        end = self.sentence_stop(command, 27)
        comparison = next((j for j in range(command + 1, end) if self.lemmas[j] in {"ὥσπερ", "ὡς"}), None)
        if place is not None and comparison is not None and place < comparison:
            echoed = self.predicate(comparison, limit=7)
            if echoed is not None and self.lemmas[echoed] == self.lemmas[verb]:
                return "H", "conditional_instruction_applies_warning_against_public_display", [
                    prohibited, prohibited + 1, prohibited + 2, start, verb, command, place, comparison, echoed]
        return None

    def inference_with_opening_anaphor(self, i, start, earlier):
        if self.lemmas[start:i] != ["ὁ", "μέν"] or self.case(start) != "N" or i + 4 >= self.end:
            return None
        if (self.lemmas[i + 1] not in {"ἀποδέχομαι", "δέχομαι"} or self.parses[i + 1][3:6] != "PNP"
                or self.lemmas[i + 2:i + 5] != ["ὁ", "λόγος", "αὐτός"] or self.case(i + 3) != "A"
                or not self.agrees(i + 2, i + 3) or self.case(i + 4) != "G"):
            return None
        response = self.predicate(i + 4, limit=8)
        if response is None or self.parses[response][:6] not in {"3AAI-P", "3AMI-P", "3API-P"}:
            return None
        utterance = next((j for j in reversed(earlier) if self.parses[j][3] == "D"), None)
        if utterance is None:
            return None
        preamble = range(max(0, earlier.start - 12), utterance)
        address = next((j for j in reversed(preamble) if j < utterance
                        and self.lemmas[j] in SPEECH_VERBS | {"παρακαλέω"}
                        and self.parses[j][3] in {"I", "P"}), None)
        if address is not None:
            return "H", "plural_response_to_preceding_exhortation", [address, utterance, i + 1, i + 3, response]
        return None

    def exhortation_restates_overt_terms(self, i, start, earlier):
        if (i != start + 1 or not (self.parses[start][3] == "D"
                                   or self.parses[start][0] == "1" and self.parses[start][3:6] == "S-P")):
            return None
        current = range(i + 1, self.sentence_stop(i + 1, 24))
        before = self.support_term_witnesses(earlier)
        after = self.support_term_witnesses(current)
        repeated = before.keys() & after.keys()
        if len(repeated) >= 2:
            return "H", "directive_develops_two_recalled_terms", [
                start, *(before[key] for key in repeated), *(after[key] for key in repeated)]
        former = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[start]
                       and self.parses[j][3] == "N" and self.pos[j] == "V-"
                       and self.lemmas[j] not in GENERAL_DISCOURSE_TERMS), None)
        if former is None:
            return None
        if ((purpose := next((j for j in reversed(earlier) if j < former
                                      and self.lemmas[j] == "ἵνα"), None)) is not None
                and any(self.pos[j] == "V-" and self.parses[j][3] == "D" for j in range(earlier.start, purpose))):
            return "H", "directive_enacts_preceding_explicit_purpose", [purpose, former, start]
        return None

    def inference_with_overt_contrasting_action(self, i, start, earlier):
        if i != start + 1 or self.pos[start] != "RR" or self.case(start) != "A":
            return None
        span = range(i + 1, self.sentence_stop(i + 1, 20))
        command = next((j for j in span if self.parses[j][3] == "D" and j > i + 2
                        and self.lemmas[j - 1] in NEGATION), None)
        if command is None:
            return None
        event = next((j for j in range(i + 1, command) if is_finite(self.parses[j])), None)
        if (event is None or self.parses[event][3] != "I"
                or (self.lemmas[event], self.lemmas[command]) not in {
                    ("συζεύγνυμι", "χωρίζω"), ("οἰκοδομέω", "καταλύω"), ("δίδωμι", "ἀφαιρέω"),
                }):
            return None
        conclusion = next((j for j in reversed(earlier) if self.lemmas[j] == "ὥστε"), None)
        if conclusion is not None and any(self.lemmas[j] == "ἀλλά" for j in range(conclusion + 1, start)):
            return "H", "prohibition_applies_prior_conclusion_through_opposed_actions", [
                conclusion, start, event, command - 1, command]
        return None

    def inference_with_recognizable_argument_topic(self, i, start, earlier):
        if i != start + 1:
            return None
        previous = range(max(0, start - PASSAGE_HISTORY), start)
        before = self.support_term_witnesses(earlier)
        if self.lemmas[start] == "ἀνάγκη" or greek_key(self.sources[start]["word"]) == "δεῖ":
            noun = next((j for j in range(i + 1, min(self.end, i + 8)) if self.pos[j] == "N-"
                         and self.case(j) == "A"), None)
            predicate = next((j for j in range(i + 1, self.clause_stop(i + 1, 18))
                              if self.pos[j] == "V-" and self.parses[j][3] == "N"), None)
            if noun is not None and predicate is not None:
                relationship = {"ἐπίσκοπος": "ἐπισκοπή", "διάκονος": "διακονία", "πρεσβύτερος": "πρεσβυτέριον"}
                recalled = before.get(relationship.get(self.lemmas[noun]))
                if recalled is not None and self.lemmas[predicate] in {"εἰμί", "γίνομαι", "ὑπάρχω"}:
                    return "H", "requirements_apply_preceding_statement_of_office", [recalled, start, noun, predicate]
                prior = before.get(self.lemmas[predicate])
                if prior is not None and self.parses[prior][3] == "I":
                    return "H", "necessity_reapplies_preceding_explicit_predicate", [prior, start, noun, predicate]
        if self.parses[start][3:6] == "PNP":
            echo = self.inference_with_participial_reprise(i, start, earlier)
            if echo is not None:
                return echo
        if self.lemmas[start] == "ἐπεί":
            current = range(i + 1, self.sentence_stop(i + 1, 22))
            action = next((j for j in current if self.parses[j][3] == "N" and self.pos[j] == "V-"), None)
            if action is not None:
                former = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[action]
                               and self.parses[j][3] in {"I", "S"}), None)
                referent = next((j for j in current if j > action and self.lemmas[j:j + 2] == ["εἰς", "αὐτός"]
                                 and self.case(j + 1) == "A"), None)
                if (former is not None and referent is not None
                        and self.lemmas[former + 1:former + 3] == ["εἰς", "ὁ"]
                        and (antecedent := self.prepositional_complement(former + 1, start)) is not None):
                    return "H", "causal_reprise_recasts_previous_action_as_remaining", [
                        former, antecedent, start, action, referent, referent + 1]
        return None

    def inference_with_participial_reprise(self, i, start, earlier):
        end = self.sentence_stop(i, 23)
        if self.lemmas[start] == "ἔχω" and self.lemmas[i + 1:i + 3] == ["τοιοῦτος", "ἐλπίς"]:
            noun = i + 2
            if not self.agrees(i + 1, noun) or self.case(noun) != "A":
                return None
            prior = next((j for j in reversed(earlier) if self.lemmas[j:j + 4] == ["ὁ", "μένω", "ἐν", "δόξα"]
                          and self.parses[j + 1][3] == "P" and self.case(j + 3) == "D"), None)
            result = next((j for j in self.finite if noun < j < end and self.parses[j][:6] == "1PMI-P"), None)
            if (prior is not None and result is not None and self.lemmas[result] == "χράομαι"
                    and "μᾶλλον" in self.lemmas[earlier.start:prior]):
                return "H", "anaphoric_hope_reprises_explicit_comparison_of_glory", [
                    prior + 1, prior + 3, start, i + 1, noun, result]
        if self.lemmas[start] in KNOWLEDGE_VERBS and self.parses[start][1] in "AXY":
            previous = next((j for j in reversed(earlier) if self.lemmas[j] == "φανερόω"
                             and self.parses[j][2:4] == "PN"), None)
            current = next((j for j in self.finite if i < j < end and self.lemmas[j] == "φανερόω"
                            and self.parses[j][:6] == "1XPI-P"), None)
            if previous is not None and current is not None:
                required = next((j for j in earlier if j > previous and greek_key(self.sources[j]["word"]) == "δεῖ"), None)
                setting = next((j for j in earlier if required is not None and j > required
                                and self.lemmas[j] in {"βῆμα", "κριτήριον"}), None)
                main = next((j for j in self.finite if i < j < current and self.parses[j][:6] == "1PAI-P"), None)
                if setting is not None and main is not None:
                    return "H", "participle_reprises_obligation_to_be_manifest", [
                        previous, required, setting, start, main, current]
        return None

    def inference_reprises_named_or_repeated_event(self, i, start, earlier):
        if i != start + 1:
            return None
        right = range(i + 1, self.sentence_stop(i + 1, 22))
        repeat = next((j for j in range(i + 1, min(right.stop, i + 7)) if self.lemmas[j] == "πάλιν"), None)
        if repeat is None and self.lemmas[start] == "πάλιν":
            repeat = start
        if repeat is None:
            return self.inference_reopens_question(start, earlier, right)
        verb = start if is_finite(self.parses[start]) else self.predicate(i, limit=10, extra=POSTPOSITIVES)
        if verb is None or self.parses[verb][3] != "I":
            return None
        nearby = range(max(0, start - 120), start)
        if self.pos[start] == "N-" and self.sources[start]["lemma"][:1].isupper() and self.case(start) == "N":
            aspect = repeat + 1
            if (aspect < verb and self.parses[aspect][3:6] == "PNS"
                    and self.lemmas[verb] in TEMPORAL_FRAME_VERBS):
                for event in reversed(nearby):
                    if self.lemmas[event] != self.lemmas[aspect] or self.parses[event][:4] not in {"3AAI", "3AMI", "3API"}:
                        continue
                    actor = next((j for j in range(max(nearby.start, event - 23), event)
                                  if self.lemmas[j] == self.lemmas[start] and self.case(j) == "N"), None)
                    if actor is not None:
                        return "H", "named_actor_resumes_explicit_repeated_state", [actor, event, start, repeat, aspect, verb]
        return None

    def inference_reopens_question(self, start, earlier, right):
        if self.lemmas[start] not in {"φωνέω", "καλέω"} or self.parses[start][:6] != "3AAI-P":
            return None
        second = next((j for j in right if self.lemmas[j:j + 2] == ["ἐκ", "δεύτερος"]
                       and self.case(j + 1) == "G"), None)
        if second is None:
            return None
        direction = next((j for j in reversed(earlier) if self.lemmas[j] in {"ἐρωτάω", "ἐπερωτάω"}
                          and self.parses[j][:6] in {"2PAD-P", "2AAD-P", "2AMD-P"}
                          and j > 0 and self.lemmas[j - 1] == "αὐτός" and self.case(j - 1) == "A"), None)
        description = next((j for j in right if j > second and self.lemmas[j] == "τυφλός"
                            and self.case(j) == "N" and self.lemmas[j - 1] == "εἰμί"), None)
        if direction is not None and description is not None:
            previous = next((j for j in range(earlier.start - 1, max(-1, start - 130), -1)
                             if self.lemmas[j] == self.lemmas[description] and self.case(j) in {"N", "D"}), None)
            if previous is not None:
                return "H", "renewed_summons_enacts_immediately_preceding_directive", [
                    previous, direction - 1, direction, start, second + 1, description]
        return None

    def inference_completes_dispatch(self, i, start, earlier):
        if self.lemmas[start:i] not in (["ὁ", "μέν"], ["αὐτός", "μέν"]) or i + 1 >= self.end:
            return None
        frame = i + 1
        if self.parses[frame][3:6] != "PNP" or self.lemmas[frame] not in {"ἐκπέμπω", "ἀπολύω"}:
            return None
        movement = self.predicate(frame, limit=9)
        if movement is None or self.lemmas[movement] not in TEMPORAL_FRAME_VERBS | {"κατέρχομαι", "πορεύομαι"}:
            return None
        stop = self.sentence_stop(movement, 23)
        prior = range(max(0, start - 180), start)
        if self.lemmas[frame] == "ἐκπέμπω":
            if self.lemmas[frame + 1:frame + 3] != ["ὑπό", "ὁ"]:
                return None
            sender = next((j for j in range(frame + 3, movement) if self.lemmas[j] == "πνεῦμα"
                           and self.case(j) == "G"), None)
            release = next((j for j in reversed(earlier) if self.lemmas[j] == "ἀπολύω"
                            and self.parses[j][:6] == "3AAI-P"), None)
            if release is None or sender is None:
                return None
            speaker = next((j for j in reversed(prior) if self.lemmas[j] == self.lemmas[sender] and self.case(j) == "N"
                            and self.lemmas[j - 2:j] == ["λέγω", "ὁ"]), None)
            separation = next((j for j in prior if speaker is not None and speaker < j < release
                               and self.lemmas[j] == "ἀφορίζω" and self.parses[j][:6] == "2AAD-P"), None)
            if separation is not None:
                return "H", "dispatch_reprises_release_and_prior_named_speaker", [
                    speaker, separation, release, frame, sender, movement]
        elif movement + 2 < self.end and self.lemmas[movement + 1] == "εἰς":
            destination = self.prepositional_complement(movement + 1, stop)
            if destination is None or not self.sources[destination]["lemma"][:1].isupper():
                return None
            letter = next((j for j in range(destination + 1, stop) if self.lemmas[j] == "ἐπιστολή"
                           and self.case(j) == "A"), None)
            if letter is None:
                return None
            mission = next((j for j in reversed(prior) if self.lemmas[j] in {"πέμπω", "ἀποστέλλω"}
                            and self.lemmas[j + 1:j + 3] == ["εἰς", self.lemmas[destination]]), None)
            delivery = next((j for j in range(destination + 1, letter) if self.lemmas[j] in {"δίδωμι", "ἐπιδίδωμι"}
                             and self.parses[j][:6] == "3AAI-P"), None)
            if mission is not None and delivery is not None:
                writing = next((j for j in range(mission + 3, min(start, mission + 32))
                                if self.lemmas[j] == "γράφω" and self.parses[j][3] == "P"), None)
                if writing is not None:
                    return "H", "delivery_resumes_named_mission_after_letter", [
                        mission, mission + 2, writing, frame, movement, destination, delivery, letter]
        return None

    def inference_in_quoted_response(self, i, start, earlier):
        if i != start + 1:
            return None
        stopping = self.sentence_stop(i, 17)
        if stopping >= self.end or not self.sources[stopping - 1]["text"].translate(APPARATUS_MARKS).endswith("·"):
            return None
        reply = range(stopping, self.sentence_stop(stopping, 24))
        if not reply:
            return None
        aorist = self.parses[start][:4] in {"3AAI", "3AMI", "3API"}
        if aorist and self.lemmas[start] in {"ἔρχομαι", "γίνομαι"}:
            if not any(self.lemmas[j] == "φωνή" and self.case(j) == "N" for j in range(i + 1, stopping)):
                return None
            prayer = next((j for j in reversed(earlier) if self.parses[j][3] == "D"
                           and self.lemmas[j] in {"δοξάζω", "βοηθέω", "ἐλεέω"}), None)
            if prayer is None:
                return None
            fulfilled = next((j for j in reply if self.lemmas[j] == self.lemmas[prayer]
                              and self.parses[j][:6] == "1AAI-S"), None)
            if fulfilled is not None and any(self.case(j) == "V" for j in range(earlier.start, prayer)):
                return "H", "voice_answers_directive_with_same_verb", [prayer, start, fulfilled]
        if (aorist and self.lemmas[start] in SPEECH_VERBS | {"ἐρωτάω", "ἐπερωτάω"}
                or self.parses[start][:4] in {"3PAI", "3IAI"} and self.lemmas[start] in SPEECH_VERBS):
            if (echo := self.inference_with_explicit_reply_echo(start, earlier, reply)) is not None:
                return echo
            question = self.sources[reply.stop - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
            if question:
                return self.inference_in_interrogative_reply(start, earlier, reply)
            sabbath = next((j for j in reply if self.lemmas[j] == "σάββατον"), None)
            if sabbath is not None and any(self.lemmas[j] in {"ἔξεστι", "ἔξεστι(ν)"}
                                           and self.lemmas[j - 1] == "οὐ" for j in reply if j > reply.start):
                time = next((j for j in reversed(earlier) if self.lemmas[j] == "σάββατον" and self.case(j) == "N"), None)
                if time is not None:
                    return "H", "spoken_prohibition_applies_explicit_time_setting", [time, start, sabbath]
        return None

    def inference_with_explicit_reply_echo(self, start, earlier, reply):
        first = reply.start
        if (self.parses[first][:6] == "1PAS-P" and self.lemmas[first] in {"ἄγω", "πορεύομαι", "ἔρχομαι"}
                and self.lemmas[first + 1:first + 4] == ["καί", "ἐγώ", "ἵνα"] and self.case(first + 2) == "N"):
            prior = next((j for j in reversed(earlier) if self.lemmas[j] == self.lemmas[first]
                          and self.parses[j][:6] == self.parses[first][:6]
                          and self.lemmas[j + 1:earlier.stop] == ["πρός", "αὐτός"]), None)
            goal = next((j for j in reply if j > first + 3 and self.lemmas[j:j + 2] == ["μετά", "αὐτός"]
                         and self.case(j + 1) == "G"), None)
            if prior is not None and goal is not None:
                return "H", "reply_repeats_same_hortatory_motion_with_companion", [
                    prior, prior + 2, start, first, first + 2, goal + 1]
        if self.lemmas[first:first + 3] == ["τίς", "ποιέω", "ἵνα"] and self.parses[first + 1][:6] == "1PAS-P":
            acted = first + 3
            if (acted < reply.stop and self.parses[acted][0] == "1"
                    and self.parses[acted][3:6] == "S-P" and self.pos[first] == "RI"):
                prior = next((j for j in earlier if self.lemmas[j] == self.lemmas[acted]
                              and self.parses[j][0] == "2" and self.parses[j][3:6] == "D-P"), None)
                if prior is not None:
                    return "H", "question_recasts_preceding_command_as_its_own_action", [
                        prior, start, first, first + 1, first + 2, acted]
        if (self.lemmas[first:first + 6] == ["τίς", "εἰμί", "οὗτος", "ὅς", "λέγω", "ἐγώ"]
                and reply.stop == first + 6 and reply.stop < self.end
                and self.lemmas[start] == "λέγω" and self.parses[start][5] == "P"):
            return self.inference_with_repeated_quotation(start, earlier, reply.stop)
        return None

    def inference_with_repeated_quotation(self, start, earlier, quote):
        stop = self.sentence_stop(quote, 20)
        echoed = [j for j in self.finite if quote <= j < stop and self.parses[j][0] == "2"
                  and self.parses[j][3] == "I" and j + 1 < stop and self.lemmas[j + 1] == "ἐγώ"
                  and self.case(j + 1) == "A"]
        matched = []
        predicates = set()
        for j in echoed:
            original = next((k for k in earlier if self.lemmas[k:k + 2] == self.lemmas[j:j + 2]
                             and self.parses[k:k + 2] == self.parses[j:j + 2]), None)
            if original is not None:
                matched.extend([original, original + 1, j, j + 1])
                predicates.add(self.lemmas[j])
        if len(predicates) >= 2:
            return "H", "clarification_question_quotes_two_predicates_with_their_object", [
                start, quote - 2, *matched]
        return None

    def inference_in_interrogative_reply(self, start, earlier, reply):
        if self.lemmas[reply.start] == "ποῦ":
            decision = self.question_recasts_departure_and_unsuccessful_search(start, earlier, reply)
            if decision is not None:
                return decision
        marker = next((j for j in reply if self.lemmas[j] in {"ἵνα", "εἰ"}), None)
        if marker is not None:
            motivation = next((j for j in range(marker + 1, reply.stop) if self.lemmas[j] == "πιστεύω"
                               and self.parses[j][3] in {"S", "I"}), None)
            belief = next((j for j in reversed(earlier) if self.lemmas[j] == "πιστεύω"
                           and self.parses[j][3] in {"S", "I"}), None)
            if motivation is not None and belief is not None and any(self.pos[j] == "RI" for j in range(reply.start, marker)):
                return "H", "question_asks_for_evidence_for_preceding_belief", [belief, start, marker, motivation]
        cue = next((j for j in reply if self.lemmas[j] in {"ποῦ", "πόθεν", "πῶς"} and self.pos[j] == "D-"), None)
        if cue is not None:
            for action in range(cue + 1, reply.stop):
                if not is_finite(self.parses[action]) or self.lemmas[action] not in {"πορεύομαι", "ὑπάγω"}:
                    continue
                recalled = next((j for j in earlier if self.lemmas[j:j + 3] == ["οὐ", "δύναμαι", "ἔρχομαι"]
                                 and j + 2 < earlier.stop and self.parses[j + 1][0] == "2"), None)
                echoed = next((j for j in range(action + 1, reply.stop - 2)
                               if self.lemmas[j:j + 3] == ["οὐ", "δύναμαι", "ἔρχομαι"]
                               and self.parses[j + 1][0] == "1"), None)
                if recalled is not None and echoed is not None:
                    return "H", "question_restates_departure_and_explicit_inability", [
                        recalled, recalled + 1, recalled + 2, start, cue, action, echoed, echoed + 1, echoed + 2]
        return None

    def inference_with_subject_demonstrative(self, i, start, earlier):
        if i != start + 1 or self.lemmas[start] != "οὗτος" or self.parses[start][4:6] != "NP":
            return None
        event = self.predicate(i, limit=8)
        if event is None or self.lemmas[event] not in {"προσέρχομαι", "ἔρχομαι", "προσεγγίζω", "πορεύομαι"}:
            return None
        introducer = next((j for j in reversed(earlier) if self.lemmas[j:j + 2] == ["εἰμί", "δέ"]
                           and self.parses[j][3] == "I" and self.parses[j][5] == "P"), None)
        if introducer is None:
            return None
        group = next((j for j in range(introducer + 2, earlier.stop) if self.lemmas[j] == "τις"
                      and self.parses[j][4:6] == "NP"), None)
        if group is not None:
            action = next((j for j in range(group + 1, earlier.stop) if self.parses[j][3] == "P"
                           and self.parses[j][5] == "P"), None)
            if action is not None and self.across_passage_break(i, action):
                return "H", "demonstrative_subject_resumes_introduced_group_in_motion", [
                    introducer, group, action, start, event]
        return None

    def inference_with_named_reprise_or_plan(self, i, start, earlier):
        if i != start + 1:
            return None
        previous = range(max(0, start - 170), start)
        if self.pos[start] == "N-" and self.case(start) == "N" and self.sources[start]["lemma"][:1].isupper():
            decision = self.inference_with_named_successor(i, start, earlier)
            if decision is not None:
                return decision
        if (self.lemmas[start] in {"γινώσκω", "ἀκούω"} and self.parses[start][:4] == "3AAI"):
            return self.inference_with_knowledge_of_named_recent_event(i, start, previous)
        if self.lemmas[start] in {"ἔρχομαι", "παραγίνομαι"} and self.parses[start][1:6] == "AAPNS":
            name = next((j for j in range(i + 1, self.clause_stop(i + 1, 6))
                         if self.pos[j] == "N-" and self.case(j) == "N" and self.sources[j]["lemma"][:1].isupper()), None)
            plans = {"ἄγω", "ἔρχομαι", "πορεύομαι", "ἀπέρχομαι"}
            journey = next((j for j in earlier if self.lemmas[j] in plans
                            and self.parses[j][0] == "1" and self.parses[j][3:6] == "S-P"), None)
            if journey is None or name is None:
                return None
            echo = next((j for j in range(earlier.start - 1, max(-1, earlier.start - 40), -1)
                         if self.lemmas[j] == self.lemmas[journey] and self.parses[j][:6] == self.parses[journey][:6]), None)
            result = next((j for j in self.finite if name < j < min(self.end, name + 7)
                           and self.lemmas[j] in {"εὑρίσκω", "συναντάω", "ὑπαντάω"}), None)
            if echo is not None and result is not None and any(
                self.lemmas[j] in SPEECH_VERBS and self.pos[j] == "V-" for j in range(echo + 1, journey)
            ):
                return "H", "arrival_enacts_repeated_journey_proposal", [echo, journey, start, name, result]
        return None

    def inference_with_knowledge_of_named_recent_event(self, i, start, previous):
        end = self.sentence_stop(i, 32)
        locative = next((j for j in range(i + 1, min(end, i + 14)) if self.lemmas[j:j + 2] == ["ὅτι", "ἐκεῖ"]), None)
        if locative is None:
            return None
        for name in range(locative + 2, end - 2):
            if self.pos[name] != "N-" or not self.sources[name]["lemma"][:1].isupper():
                continue
            relative = next((j for j in range(name + 1, min(end - 1, name + 4)) if self.pos[j] == "RR"
                             and self.case(j) == "A" and self.parses[j + 1][3] == "I"
                             and self.lemmas[j + 1] not in GENERAL_DISCOURSE_TERMS), None)
            if relative is None:
                continue
            before = next((j for j in reversed(previous) if self.lemmas[j] == self.lemmas[name]
                           and self.lemmas[j + 1:j + 3] == self.lemmas[relative:relative + 2]), None)
            if before is not None:
                return "H", "local_report_reprises_named_participant_and_relative_event", [
                    before, before + 2, start, locative + 1, name, relative + 1]
        return None

    def inference_with_repeated_argument(self, i, start):
        if i != start + 1:
            return None
        history = range(max(0, start - 112), start)
        if self.lemmas[start] == "μηκέτι":
            first = next((j for j in self.finite if i < j < self.clause_stop(i + 1, 8)), None)
            if first is not None and self.parses[first][:6] in {"1PAS-P", "1AAS-P"}:
                pivot = self.clause_stop(first, 8)
                if self.lemmas[pivot:pivot + 2] == ["ἀλλά", "οὗτος"]:
                    second = self.predicate(pivot + 1, limit=6)
                    old = next((j for j in reversed(history) if self.lemmas[j] == self.lemmas[first]
                                and self.parses[j][0] == "2" and self.parses[j][3] == "I"), None)
                    if (second is not None and old is not None and self.lemmas[second] == self.lemmas[first]
                            and self.parses[second][3] == "D" and "ἀλλήλων" in self.lemmas[i + 1:first]):
                        return "H", "reciprocal_prohibition_replays_earlier_question_and_redirects_act", [
                            old, start, first, pivot, second]
        if self.lemmas[start] == "τίς" and self.pos[start] == "RI" and self.lemmas[i + 1:i + 2] == ["εἰμί"]:
            first = self.sentence_stop(i, 12)
            if first >= self.end or not self.sources[first - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?")):
                return None
            if self.lemmas[first:first + 3] == ["τίς", "δέ", "εἰμί"]:
                return self.inference_with_paired_name_questions(start, first, history)
            if self.lemmas[first:first + 1] == ["ὅταν"]:
                return self.inference_with_recalled_assembly(start, first, history)
        return None

    def inference_with_paired_name_questions(self, start, second, history):
        first_name, second_name = start + 3, second + 3
        if second_name >= self.end or not all(
            self.pos[j] == "N-" and self.case(j) == "N" and self.sources[j]["lemma"][:1].isupper()
            and self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
            for j in (first_name, second_name)
        ):
            return None
        first_prior = next((j for j in reversed(history) if self.lemmas[j] == self.lemmas[first_name]), None)
        second_prior = next((j for j in reversed(history) if self.lemmas[j] == self.lemmas[second_name]), None)
        if first_prior is not None and second_prior is not None and abs(first_prior - second_prior) <= 15:
            return "H", "paired_questions_reevaluate_recent_named_participants", [
                first_prior, second_prior, start, first_name, second, second_name]
        return None

    def inference_with_recalled_assembly(self, start, frame, history):
        opening = self.predicate(frame, limit=6)
        if opening is None or self.lemmas[opening] not in {"συνέρχομαι", "συνάγω"} or self.parses[opening][3] != "S":
            return None
        noun = next((j for j in range(opening + 1, min(self.end, opening + 23))
                     if self.lemmas[j] == "γλῶσσα" and self.case(j) == "A"), None)
        if noun is None:
            return None
        convening = next((j for j in reversed(history) if self.lemmas[j] == self.lemmas[opening]
                          and self.parses[j][3] in {"S", "I"}), None)
        if convening is not None:
            recalled = next((j for j in range(convening + 1, min(history.stop, convening + 18))
                             if self.lemmas[j] == self.lemmas[noun]), None)
            if recalled is not None:
                return "H", "deliberation_reprises_assembly_and_its_topic", [
                    convening, recalled, start, frame, opening, noun]
        return None

    def inference_with_named_successor(self, i, start, earlier):
        frame = i + 1
        if (self.lemmas[frame:frame + 3] != ["ἐπιβαίνω", "ὁ", "ἐπαρχεία"]
                or self.parses[frame][1:5] != "AAPN" or not self.agrees(start, frame)
                or self.case(frame + 2) != "D"):
            return None
        movement = self.predicate(frame, limit=10)
        if (movement is None or self.lemmas[movement] not in TEMPORAL_FRAME_VERBS | {"ἀναβαίνω", "καταβαίνω"}
                or self.parses[movement][:4] != "3AAI" or self.parses[movement][5] != self.parses[start][5]):
            return None
        appointment = self.preceding_sentence(earlier.start, limit=23)
        successor = next((j for j in reversed(appointment)
                          if self.lemmas[j] == self.lemmas[start] and self.pos[j] == "N-" and self.case(j) == "A"), None)
        if successor is None:
            return None
        office = next((j for j in range(appointment.start, successor - 1)
                       if self.lemmas[j:j + 2] == ["λαμβάνω", "διάδοχος"]
                       and self.parses[j][:6] == "3AAI-S" and self.case(j + 1) == "A"), None)
        if office is not None and all(
            self.pos[j] == "N-" and self.case(j) == "A" and self.sources[j]["lemma"][:1].isupper()
            for j in range(successor - 1, successor + 1)
        ):
            return "H", "named_successor_resumes_narrative_on_assuming_office", [
                office, office + 1, successor, start, frame, frame + 2, movement]
        return None

    def question_recasts_departure_and_unsuccessful_search(self, start, earlier, reply):
        subject = reply.start + 1
        if (subject + 3 >= reply.stop or self.lemmas[subject:subject + 4] != ["οὗτος", "μέλλω", "πορεύομαι", "ὅτι"]
                or self.case(subject) != "N" or self.parses[subject + 1][:6] != "3PAI-S"
                or self.parses[subject + 2][3] != "N"):
            return None
        for present in range(subject + 4, reply.stop - 3):
            if (self.lemmas[present:present + 4] != ["ἐγώ", "οὐ", "εὑρίσκω", "αὐτός"]
                    or self.parses[present][4:6] != "NP" or self.parses[present + 2][:6] != "1FAI-P"
                    or self.parses[present + 3][4:6] != "AS"):
                continue
            recalled = next((j for j in earlier if j + 1 < earlier.stop
                             and self.lemmas[j:j + 2] == ["οὐ", "εὑρίσκω"]
                             and self.parses[j + 1][:6] == "2FAI-P"), None)
            if recalled is None:
                continue
            prior_turn = self.preceding_sentence(earlier.start, limit=32)
            departure = next((j for j in reversed(prior_turn) if self.lemmas[j] in {"ὑπάγω", "πορεύομαι", "ἀπέρχομαι"}
                              and self.parses[j][:6] == "1PAI-S"), None)
            if departure is not None:
                return "H", "question_recasts_departure_and_unsuccessful_search", [
                    departure, recalled, recalled + 1, start, reply.start, subject + 2, *range(present, present + 4)]
        return None

    def sentence_stop(self, start, limit):
        """Limit a span at a stop, quotation introducer, or marked aside."""
        end = min(self.end, start + limit)
        return next((j + 1 for j in range(start, end)
                     if self.sources[j]["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!", ";", "?", "—", ")"))), end)

    def support_with_identified_antecedent(self, i, start):
        if not start or not 0 < i - start <= 5:
            return None
        earlier = self.preceding_sentence(start, limit=44)
        if not earlier:
            return None
        stop = self.sentence_stop(i, 30)
        current = range(start, stop)
        assertive = next((j for j in self.finite if j in current and self.parses[j][3] == "I"), None)
        premises = [j for j in self.finite if j in earlier]
        return (self.support_as_written_or_reported(i, start, earlier, assertive)
                or self.support_after_paired_participial_aside(i, start, earlier, current, assertive)
                or self.support_with_repeated_semantic_terms(i, start, earlier, current, premises, assertive)
                or self.support_with_linked_cause(i, start, earlier, current, premises, assertive)
                or self.support_with_explicitly_recalled_action(i, start, earlier, current, premises, assertive)
                or self.support_giving_answer_to_embedded_question(i, start, earlier, current, assertive)
                or self.support_with_contrasted_ability(i, start, earlier, current, assertive)
                or self.support_from_motive_or_embedded_citation(i, start, earlier, premises)
                or self.support_in_question_or_verbless_clause(i, start, earlier, current, assertive))

    def support_after_paired_participial_aside(self, i, start, earlier, current, assertion):
        if (assertion is None or i != start + 2 or self.lemmas[start:i] != ["ἐγώ", "μέν"]
                or self.lemmas[assertion] != "κρίνω" or self.parses[assertion][:6] != "1XAI-S"
                or self.lemmas[i + 1:i + 2] != ["ἄπειμι"] or self.parses[i + 1][3:5] != "PN"):
            return None
        paired = next((j for j in range(i + 2, assertion) if self.lemmas[j:j + 2] == ["πάρειμι", "δέ"]
                       and self.parses[j][3:5] == "PN" and self.agrees(i + 1, j)), None)
        if paired is None:
            return None
        offender = next((j for j in range(assertion + 1, current.stop - 1)
                         if self.lemmas[j:j + 2] == ["οὗτος", "κατεργάζομαι"]
                         and self.parses[j][4:7] == "ASN" and self.parses[j + 1][3:5] == "PA"), None)
        if offender is None:
            return None
        allegation = next((j for j in reversed(earlier) if j + 2 < earlier.stop
                           and self.lemmas[j:j + 3] == ["ἔργον", "οὗτος", "ποιέω"]
                           and self.agrees(j, j + 1) and self.parses[j + 2][3:5] == "PN"), None)
        if allegation is None:
            return None
        action = next((j for j in range(earlier.start, allegation) if self.lemmas[j:j + 2] == ["ἵνα", "αἴρω"]
                       and self.parses[j + 1][2:4] == "PS"), None)
        if action is not None:
            return "S", "judgment_explains_prior_removal_of_same_offender", [
                action + 1, allegation, allegation + 1, allegation + 2, i + 1, paired, assertion, offender, offender + 1]
        return None

    def support_as_written_or_reported(self, i, start, earlier, assertion):
        if assertion != start or i != start + 1:
            return None
        content = i + 1
        if self.lemmas[start] == "λέγω" and self.parses[start][:4] == "3PAI":
            if (self.lemmas[content:content + 2] == ["ὁ", "γραφή"] and self.case(content + 1) == "N"
                    and self.agrees(content, content + 1)):
                marking = next((j for j in range(content + 2, self.clause_stop(content + 2, 9))
                                if self.lemmas[j] == "ὅτι"), None)
                if marking is not None:
                    cited = next((j for j in self.finite if marking < j < self.sentence_stop(marking + 1, 22)
                                  and self.parses[j][3] == "I"), None)
                    position = next((j for j in reversed(earlier) if is_finite(self.parses[j])
                                     or self.parses[j][3:5] == "PG"), None)
                    if cited is not None and position is not None:
                        return "S", "scripture_speech_formula_introduces_support", [
                            position, assertion, content + 1, marking, cited]
        return None

    def support_with_repeated_semantic_terms(self, i, start, earlier, current, premises, assertion):
        if assertion is None or not premises:
            return None
        # Each side contributes its own lexical witnesses. Question framing is
        # checked separately from a declarative clause that gives grounds.
        previous = self.explanatory_term_witnesses(earlier)
        present = self.explanatory_term_witnesses(current)
        shared = previous.keys() & present.keys()
        distinct = {key for key in shared if self.pos[present[key]] == "N-" or self.pos[previous[key]] == "N-"}
        question = self.sources[current.stop - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))
        changed_lead = self.lemmas[start] in {"λέγω", "φημί", "ἀποκρίνομαι"} and self.parses[assertion][0] == "3"
        if (len(shared) >= 2 and distinct and not changed_lead
                and (not question or self.pos[start] in {"RI", "RR"})):
            return "S", "grounds_expand_repeated_lexical_content", [
                premises[-1], assertion, *(previous[key] for key in shared), *(present[key] for key in shared)]
        if i != start + 1 or assertion != start or question:
            return None
        if self.lemmas[start] in {"δύναμαι", "δυνατέω", "δέω", "μέλλω"}:
            complement = next((j for j in range(i + 1, self.clause_stop(i + 1, 12))
                               if self.parses[j][3] == "N" and self.pos[j] == "V-"), None)
            if complement is not None:
                prior = next((j for j in reversed(premises) if self.lemmas[j] == self.lemmas[complement]
                              and self.parses[j][1:4] in {"FAI", "FMI", "FPI"}), None)
                if prior is not None:
                    return "S", "modal_explanation_repeats_act_of_prior_prediction", [prior, assertion, complement]
        return None

    def explanatory_term_witnesses(self, span):
        familiar = self.support_term_witnesses(span)
        # Recognize inflectional and derivational echoes specific to the
        # explanation pass. The existing R09 rules keep their lexicon.
        echoes = {
            "ἐλπίς": "ἐλπίζω", "παιδεία": "παιδεύω", "σάλπιγξ": "σαλπίζω",
            "κρίμα": "κρίνω", "κρίσις": "κρίνω", "ἀποκάλυψις": "ἀποκαλύπτω",
            "πεποίθησις": "πείθω", "σπουδή": "σπουδάζω", "κοσμέω": "κόσμος",
            "μαρτύριον": "μαρτυρέω", "μαρτυρία": "μαρτυρέω",
        }
        return {echoes.get(key, key): witness for key, witness in familiar.items()}

    def support_from_motive_or_embedded_citation(self, i, start, earlier, premises):
        if i != start + 1 or not premises:
            return None
        if self.lemmas[start] == "λέγω" and self.parses[start][:4] == "3IAI":
            return self.support_from_explicit_reflection(start, i, earlier, premises)
        if (self.lemmas[i + 1:i + 2] == ["φημί"] and self.parses[i + 1][:4] == "3PAI"
                and self.sources[i]["text"].translate(APPARATUS_MARKS).endswith(",") and i + 2 < self.end
                and comma_boundary(self.sources[i + 1], self.sources[i + 2])):
            return self.support_from_parenthetical_citation(i, start, earlier)
        if (self.lemmas[start] == "θεμελιόω" and self.parses[start][:4] == "3YPI"
                and self.lemmas[i + 1:i + 4] == ["ἐπί", "ὁ", "πέτρα"]):
            failed = next((j for j in reversed(premises) if self.lemmas[j] == "πίπτω"
                           and self.parses[j][:4] == "3AAI" and self.lemmas[j - 1] == "οὐ"), None)
            house = next((j for j in reversed(earlier) if self.lemmas[j] == "οἰκία"), None)
            if failed is not None and house is not None:
                return "S", "foundation_gives_reason_for_building_standing", [house, failed - 1, failed, start, i + 3]
        return None

    def support_from_explicit_reflection(self, start, i, earlier, premises):
        if self.lemmas[i + 1:i + 3] != ["ἐν", "ἑαυτοῦ"] or i + 3 >= self.end:
            return None
        reflexive = i + 2
        if (self.case(reflexive) != "D" or not self.sources[reflexive]["text"].translate(APPARATUS_MARKS).endswith("·")
                or self.lemmas[reflexive + 1] not in {"ἐάν", "εἰ"}):
            return None
        stop = self.sentence_stop(reflexive + 1, 21)
        prior_terms = self.support_term_witnesses(earlier)
        quoted = self.support_term_witnesses(range(reflexive + 2, stop))
        shared = prior_terms.keys() & quoted.keys()
        same_action = next((j for j in range(reflexive + 2, stop) if j in self.finite
                            and self.parses[j][0] == "1" and self.parses[j][3] in {"S", "I"}
                            and self.lemmas[j] == self.lemmas[premises[-1]]), None)
        if same_action is not None and any(self.pos[quoted[key]] == "N-" for key in shared):
            return "S", "reported_reflection_gives_motive_for_preceding_act", [
                premises[-1], start, reflexive, reflexive + 1, same_action,
                *(prior_terms[key] for key in shared), *(quoted[key] for key in shared)]
        return None

    def support_from_parenthetical_citation(self, i, start, earlier):
        stop = self.sentence_stop(i + 2, 22)
        quoted = range(i + 2, stop)
        if self.lemmas[start] == "εἰμί" and self.parses[start][1:4] in {"FAI", "FMI"}:
            one_before = next((j for j in reversed(earlier) if self.lemmas[j] == "εἷς"
                               and self.parses[j][4:6] == "NS"), None)
            one_after = next((j for j in quoted if self.lemmas[j] == "εἷς" and self.case(j) == "A"), None)
            if (one_before is not None and one_after is not None
                    and "σῶμα" in self.lemmas[one_before:earlier.stop]
                    and "σάρξ" in self.lemmas[i + 2:one_after]):
                return "S", "quoted_one_flesh_supports_prior_one_body_predication", [
                    one_before, self.lemmas.index("σῶμα", one_before, earlier.stop), start, i + 1,
                    self.lemmas.index("σάρξ", i + 2, one_after), one_after]
        if self.lemmas[start] == "ὁράω" and self.parses[start][3] == "D":
            copy = next((j for j in quoted if self.lemmas[j] == "τύπος" and self.case(j) == "A"), None)
            show = next((j for j in quoted if self.lemmas[j] == "δείκνυμι" and self.parses[j][3:5] == "PA"), None)
            witness = next((j for j in reversed(earlier) if self.lemmas[j] == "χρηματίζω"
                            and self.parses[j][1:4] in {"XPI", "API"}), None)
            if copy is not None and show is not None and witness is not None:
                return "S", "quoted_instruction_specifies_preceding_divine_communication", [
                    witness, start, i + 1, copy, show]
        return None

    def support_in_question_or_verbless_clause(self, i, start, earlier, current, assertion):
        if self.sources[current.stop - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?")):
            if self.pos[start] not in {"RI", "RR"}:
                return None
            return self.support_in_explicitly_repeated_question(i, start, earlier, current)
        if assertion is not None:
            return None
        if (self.lemmas[start] == "διά" and i == start + 1
                and self.pos[i + 1:current.stop] == ["N-", "N-", "N-"]
                and [self.case(j) for j in range(i + 1, current.stop)] == ["G", "N", "G"]
                and self.lemmas[i + 1:i + 4] == ["νόμος", "ἐπίγνωσις", "ἁμαρτία"]):
            prior_law = next((j for j in reversed(earlier) if j >= earlier.start + 2
                              and self.lemmas[j - 2:j + 1] == ["ἐκ", "ἔργον", "νόμος"]
                              and self.case(j) == "G"), None)
            if prior_law is not None:
                rejected = next((j for j in range(prior_law + 1, earlier.stop - 1)
                                 if self.lemmas[j:j + 2] == ["οὐ", "δικαιόω"]
                                 and self.parses[j + 1][2:4] == "PI"), None)
                if rejected is not None:
                    return "S", "verbless_explanation_contrasts_functions_of_same_law", [
                        prior_law - 2, prior_law, rejected, rejected + 1, start, *range(i + 1, current.stop)]
        prior = self.explanatory_term_witnesses(earlier)
        if (self.pos[start] == "RA" and self.pos[i + 1:i + 3] == ["N-", "A-"]
                and self.agrees(start, i + 1) and self.agrees(i + 1, i + 2)):
            head = i + 1
            judge = prior.get("κρίνω")
            if judge is not None and self.lemmas[head] == "κρίσις" and self.lemmas[i + 2] == "ἀνέλεος":
                condition = next((j for j in current if self.lemmas[j:j + 2] == ["ὁ", "μή"]
                                  and self.case(j) == "D" and j + 2 < current.stop and self.parses[j + 2][3:5] == "PD"), None)
                mercy = next((j for j in current if condition is not None and j > condition + 2
                              and self.lemmas[j] == "ἔλεος"), None)
                if mercy is not None:
                    return "S", "verbless_judgment_explains_preceding_prediction", [
                        judge, head, head + 1, condition + 1, condition + 2, mercy]
        return None

    def support_in_explicitly_repeated_question(self, i, start, earlier, current):
        if self.lemmas[start] == "ὅς":
            seeing = next((j for j in current if j > i and self.lemmas[j] == "βλέπω" and self.parses[j][3] == "I"), None)
            hoped = next((j for j in current if j > i and self.lemmas[j] == "ἐλπίζω" and self.parses[j][3] == "I"), None)
            if seeing is not None and hoped is not None:
                model = next((j for j in reversed(earlier) if j + 3 < earlier.stop
                              and self.lemmas[j:j + 4] == ["ἐλπίς", "δέ", "βλέπω", "οὐ"]
                              and self.parses[j + 2][3] == "P" and self.agrees(j, j + 2)), None)
                if model is not None:
                    return "S", "question_explains_prior_denial_with_same_seeing_and_hoping", [
                        model, model + 2, model + 3, start, seeing, hoped]
        if self.lemmas[start] == "τίς":
            child = next((j for j in current if j > i and self.lemmas[j] == "υἱός" and self.case(j) == "N"), None)
            if child is None:
                return None
            parent = next((j for j in current if j > child and self.lemmas[j:j + 3] == ["οὐ", "παιδεύω", "πατήρ"]), None)
            if parent is None:
                return None
            prior = next((j for j in reversed(earlier) if self.lemmas[j] == "υἱός" and self.case(j) == "D"), None)
            approach = self.preceding_sentence(earlier.start, limit=23)
            training = next((j for j in reversed(approach) if self.lemmas[j] == "παιδεία"), None)
            if prior is not None and training is not None:
                return "S", "question_uses_earlier_treatment_as_children_and_training", [
                    training, prior, start, child, parent + 1, parent + 2]
        return None

    def support_with_linked_cause(self, i, start, earlier, current, premises, assertion):
        if assertion is None or not premises:
            return None
        if i == start + 1 and self.lemmas[assertion] == "φοβέομαι" and assertion == start:
            prior = next((j for j in reversed(premises) if self.lemmas[j] in {"λέγω", "λαλέω", "φεύγω"}
                          and self.parses[j][5] == self.parses[assertion][5]
                          and self.parses[j][0] == self.parses[assertion][0]), None)
            if prior is not None:
                negative = next((j for j in range(max(earlier.start, prior - 5), prior)
                                 if self.lemmas[j] in NEGATION | {"οὐδείς", "μηδείς"}), None)
                if negative is not None or self.lemmas[prior] == "φεύγω":
                    return "S", "fear_explains_flight_or_negated_speech", [
                        prior, assertion, *([] if negative is None else [negative])]
        if self.lemmas[assertion] in {"εἰμί", "ὑπάρχω"} and i == assertion + 1:
            return self.support_from_explanatory_state(earlier, current, assertion)
        if (assertion == start and self.parses[assertion][:6] in {"1AAI-P", "1AMI-P"}
                and self.lemmas[assertion] in {"ὁράω", "ἀκούω"}
                and self.sources[start - 1]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))):
            movement = next((j for j in current if j > assertion and self.lemmas[j] in TEMPORAL_FRAME_VERBS
                             and self.parses[j][:6] == self.parses[assertion][:6]), None)
            if movement is not None and any(self.pos[j] == "RI" or self.lemmas[j] == "ποῦ" for j in earlier):
                goal = next((j for j in range(movement + 1, current.stop) if self.parses[j][1:4] == "AAN"), None)
                reference = next((j for j in range(i + 1, movement) if self.lemmas[j] == "αὐτός"
                                  and self.case(j) == "G"), None)
                if reference is not None and goal is not None:
                    return "S", "perception_and_purpose_explain_preceding_request", [
                        premises[-1], assertion, reference, movement, goal]
        return None

    def support_from_explanatory_state(self, earlier, current, assertion):
        pairs = (
            ({"διδαχή"}, {"διδάσκω"}, {"ἐκπλήσσομαι"}),
            ({"κῦμα"}, {"ἄνεμος"}, {"βασανίζω"}),
            ({"καθεύδω"}, {"βαρέω", "βαρύνω", "καταβαρύνω"}, {"εὑρίσκω"}),
            ({"ἐπενδύτης"}, {"γυμνός"}, {"διαζώννυμι"}),
            ({"ὁμότεχνος"}, {"σκηνοποιός"}, {"ἐργάζομαι"}),
            ({"αὔριον"}, {"ἑσπέρα"}, {"τίθημι", "τηρέω"}),
            ({"ἀποδέχομαι"}, {"προσδοκάω"}, {"ὑποστρέφω", "ἔρχομαι"}),
        )
        for topic, cause, events in pairs:
            before = next((j for j in reversed(earlier) if self.lemmas[j] in topic), None)
            detail = next((j for j in current if self.lemmas[j] in cause), None)
            event = next((j for j in reversed(earlier) if self.lemmas[j] in events and self.pos[j] == "V-"), None)
            if all(j is not None for j in (before, detail, event)):
                return "S", "state_explains_preceding_reaction_or_circumstance", [before, event, assertion, detail]
        if self.parses[assertion][:4] != "3IAI":
            return None
        if self.lemmas[assertion + 2:assertion + 5] == ["πενθερός", "ὁ", "καϊάφας"]:
            first = next((j for j in reversed(earlier) if self.lemmas[j] == "πρῶτος"
                          and j >= earlier.start + 3 and self.lemmas[j - 3] in {"ἄγω", "ἀπάγω"}
                          and self.lemmas[j - 2] == "πρός" and self.case(j - 1) == "A"
                          and self.sources[j - 1]["lemma"][:1].isupper()), None)
            if (first is not None and self.case(assertion + 4) == "G"
                    and "ἀρχιερεύς" in self.lemmas[assertion + 5:current.stop]):
                priest = self.lemmas.index("ἀρχιερεύς", assertion + 5, current.stop)
                return "S", "kinship_explains_first_named_destination", [
                    first - 3, first - 1, first, assertion, assertion + 2, assertion + 4, priest]
        if self.pos[assertion + 2:assertion + 4] == ["A-", "RA"] and self.lemmas[assertion + 4:assertion + 5] == ["ἡμέρα"]:
            prior_day = next((j for j in reversed(earlier) if self.lemmas[j] == "σάββατον"
                              and self.case(j) == "D"), None)
            new_day = next((j for j in current if j > assertion + 4 and self.lemmas[j] == "σάββατον"
                            and self.case(j) == "G"), None)
            purpose = next((j for j in earlier if self.lemmas[j:j + 2] == ["ἵνα", "μή"]), None)
            if prior_day is not None and new_day is not None and purpose is not None:
                return "S", "day_evaluation_grounds_preceding_purpose_clause", [
                    purpose, purpose + 1, prior_day, assertion, assertion + 2, assertion + 4, new_day]
        return None

    def support_with_explicitly_recalled_action(self, i, start, earlier, current, premises, assertion):
        if not premises or assertion is None:
            return None
        head = i + 1
        if (self.lemmas[start:i] == ["κατά", "ὁ", "αὐτός"] and self.lemmas[assertion] == "ποιέω"
                and self.parses[assertion][:6] == "3IAI-P"):
            evaluated = next((j for j in reversed(earlier) if self.lemmas[j] in {"οὐαί", "μακάριος", "μισθός"}), None)
            example = next((j for j in current if self.case(j) == "D" and self.pos[j] == "N-"
                            and self.lemmas[j] in {"προφήτης", "ψευδοπροφήτης"}), None)
            if evaluated is not None and example is not None:
                return "S", "explicit_same_treatment_gives_historical_ground", [evaluated, start, i - 1, assertion, example]
        if assertion == start and self.lemmas[start] in KNOWLEDGE_VERBS and i == start + 1:
            decision = self.knowledge_explains_stated_distinction(i, earlier, current, assertion)
            if decision is not None:
                return decision
        if assertion == start and self.lemmas[assertion] == "μέλλω" and self.lemmas[head:head + 1] == ["ἀποθνῄσκω"]:
            healing = next((j for j in reversed(earlier) if self.lemmas[j] in {"ἰάομαι", "θεραπεύω", "σῴζω"}
                            and self.parses[j][3] == "S"), None)
            if (healing is not None and "ἵνα" in self.lemmas[max(earlier.start, healing - 8):healing]
                    and any(self.lemmas[j] in {"αἰτέω", "ἐρωτάω", "παρακαλέω"} for j in premises if j < healing)):
                return "S", "imminent_outcome_explains_request_for_healing", [healing, assertion, head]
        if assertion == start and self.lemmas[assertion] in {"ἔχω", "φοβέομαι"}:
            equivalent = {
                "ὀμνύω": {"εὐχή"}, "ὄμνυμι": {"εὐχή"}, "κείρω": {"εὐχή"},
                "ἐπιτίθημι": {"φόβος"}, "ἀναιρέω": {"λαός", "ὄχλος"},
            }
            for act in reversed(earlier):
                complement = next((j for j in current if j > i and self.pos[j] == "N-" and self.case(j) == "A"
                                   and self.lemmas[j] in equivalent.get(self.lemmas[act], ())), None)
                if (complement is None or self.parses[act][3] not in {"N", "P", "S"}
                        or self.lemmas[act] in {"ὀμνύω", "ὄμνυμι", "κείρω"} and self.lemmas[assertion] != "ἔχω"
                        or self.lemmas[act] in {"ἐπιτίθημι", "ἀναιρέω"} and self.lemmas[assertion] != "φοβέομαι"):
                    continue
                return "S", "stated_motive_or_constraint_explains_preceding_action", [act, assertion, complement]
        return None

    def knowledge_explains_stated_distinction(self, i, earlier, current, assertion):
        if self.parses[assertion][1] not in {"I", "X", "Y"} or self.pos[assertion] != "V-":
            return None
        if current.stop < self.end and self.lemmas[current.stop:current.stop + 2] == ["διά", "οὗτος"]:
            echo = range(current.stop + 2, self.sentence_stop(current.stop + 2, 13))
            speech = next((j for j in echo if self.lemmas[j] in SPEECH_VERBS and self.parses[j][3] == "I"), None)
            if speech is not None:
                before = {(self.lemmas[j], self.pos[j]): j for j in earlier}
                repeated = [j for j in echo if self.lemmas[j] in NEGATION | {"πᾶς"}
                            and (self.lemmas[j], self.pos[j]) in before]
                if len(repeated) >= 2:
                    return "S", "causal_anaphor_explicitly_links_knowledge_and_repeated_words", [
                        assertion, current.stop, current.stop + 1, speech, *repeated,
                        *(before[self.lemmas[j], self.pos[j]] for j in repeated)]
        contrast = next((j for j in reversed(earlier) if self.lemmas[j] in NEGATION and j + 1 < earlier.stop
                         and self.lemmas[j + 1] == "πιστεύω" and is_finite(self.parses[j + 1])), None)
        missing = next((j for j in current if self.lemmas[j] == "πιστεύω" and j > i + 1
                        and self.parses[j][3] == "P" and self.lemmas[j - 1] in NEGATION), None)
        if contrast is not None and missing is not None and any(self.pos[j] == "RI" for j in range(i + 1, missing)):
            return "S", "knowledge_explains_preceding_assertion_about_participants", [
                contrast, contrast + 1, assertion, missing - 1, missing]
        return None

    def support_giving_answer_to_embedded_question(self, i, start, earlier, current, assertion):
        if (assertion != start or i != start + 1 or self.parses[start][:4] != "3FPI"
                or self.lemmas[start] not in {"δίδωμι", "ἀποκαλύπτω", "δείκνυμι"}):
            return None
        for repeated in current:
            if (self.pos[repeated] != "RI" or self.lemmas[repeated] != "τίς"
                    or repeated + 1 >= current.stop or self.parses[repeated + 1][3] not in {"S", "I"}):
                continue
            previous = next((j for j in reversed(earlier) if j + 1 < earlier.stop
                             and self.lemmas[j:j + 2] == self.lemmas[repeated:repeated + 2]
                             and self.parses[j + 1][:6] == self.parses[repeated + 1][:6]), None)
            if previous is None:
                continue
            anxiety = next((j for j in range(previous - 1, earlier.start, -1) if self.lemmas[j] in {"μεριμνάω", "προμεριμνάω"}
                            and self.lemmas[j - 1] in NEGATION and self.parses[j][3] in {"S", "D"}), None)
            if anxiety is not None:
                return "S", "promised_answer_grounds_prohibition_about_same_question", [
                    anxiety - 1, anxiety, previous, previous + 1, start, repeated, repeated + 1]
        return None

    def support_with_contrasted_ability(self, i, start, earlier, current, assertion):
        if assertion is None:
            return None
        if assertion == start and i == start + 1 and self.parses[start][:4] == "3FPI":
            for action in reversed(earlier):
                if self.lemmas[action] == self.lemmas[start] and self.parses[action][3] == "N":
                    capacity = next((j for j in range(action - 1, max(earlier.start, action - 7), -1)
                                     if self.lemmas[j] in {"ἔχω", "δύναμαι"} and self.parses[j][3] == "I"
                                     and self.lemmas[j - 1] in NEGATION), None)
                    if capacity is not None:
                        beneficiary = next((j for j in range(action + 1, earlier.stop) if self.pos[j] == "RP"
                                            and self.case(j) == "D"), None)
                        promise = next((j for j in current if j > i and self.pos[j] == "RP" and self.case(j) == "D"), None)
                        if (beneficiary is not None and promise is not None
                                and self.lemmas[beneficiary] == self.lemmas[promise]
                                and self.parses[beneficiary][5] == self.parses[promise][5]):
                            return "S", "assured_outcome_contrasts_with_denied_capacity", [
                                capacity - 1, capacity, action, beneficiary, start, promise]
        if assertion == start and self.lemmas[start] == "ἐνεδρεύω" and self.parses[start][:6] == "3PAI-P":
            commitment = next((j for j in reversed(earlier) if self.lemmas[j] == "πείθω"
                               and self.parses[j][2:4] == "PS" and self.lemmas[j - 1] == "μή"), None)
            if commitment is None:
                return None
            avoided = next((j for j in range(commitment + 1, earlier.stop)
                            if self.lemmas[j] == "αὐτός" and self.parses[j][4:6] == "DP"), None)
            same_group = next((j for j in current if self.lemmas[j:j + 2] == ["ἐκ", "αὐτός"]
                               and self.parses[j + 1][4:6] == "GP"), None)
            if avoided is not None and same_group is not None:
                return "S", "pending_ambush_grounds_prohibition_against_same_group", [
                    commitment - 1, commitment, avoided, start, same_group, same_group + 1]
        return None

    def resolve_remaining_relations(self, start, stop):
        for i in range(start, stop):
            row = self.rows[i]
            if row["base_tag"] or self.pos[i] != "C-" or self.lemmas[i] not in FOLLOWUP_CONNECTORS:
                continue
            start_at = self.left_start(i)
            if self.lemmas[i] == "ὡς":
                decision = self.comparison_from_overt_syntax(i, start_at)
            elif self.lemmas[i] == "ἀλλά":
                decision = self.correction_with_shared_syntax(i, start_at)
            elif self.lemmas[i] == "οὖν":
                decision = self.inference_with_identified_premise(i, start_at)
            else:
                decision = self.support_with_identified_antecedent(i, start_at)
            if decision:
                code, pattern, anchors = decision
                self.assign_passage(i, code, pattern, sorted(set(anchors) - {i}))


class ConjunctionReview(RemainingConjunctions):
    """Resolve still-open relations with explicit Greek witnesses across clauses."""

    def resolve_unassigned_relations(self, start, stop):
        for i in range(start, stop):
            lemma = self.lemmas[i]
            if self.rows[i]["base_tag"] or self.pos[i] != "C-" or lemma not in FOLLOWUP_CONNECTORS:
                continue
            left = self.left_start(i)
            if lemma == "ὡς":
                decision = self.comparison_with_expanded_context(i, left)
            elif lemma == "ἀλλά":
                decision = self.correction_with_recoverable_scope(i)
            elif lemma == "γάρ":
                decision = self.support_with_recoverable_scope(i, left)
            else:
                decision = self.inference_with_recoverable_premise(i, left)
            if decision:
                code, pattern, anchors = decision
                self.assign_passage(i, code, pattern, sorted(set(anchors) - {i}))

    def comparison_with_expanded_context(self, i, start):
        if i + 1 >= self.end or not consecutive(self.sources[i], self.sources[i + 1]):
            return None
        left = next((j for j in reversed(self.finite) if max(start, i - 16) <= j < i), None)
        return (self.comparison_with_parallel_benchmarks(i)
                or self.comparison_with_recoverable_role(i)
                or self.comparison_in_repeated_purpose_series(i)
                or self.temporal_frame_with_embedded_clause(i, start)
                or self.temporal_frame_with_explicit_transition(i, start)
                or self.temporal_frame_with_expressed_reaction(i, start)
                or self.temporal_frame_with_shared_matrix(i, start)
                or self.comparison_in_recalled_speech(i, start, left)
                or self.comparison_of_dependent_nominal(i, start, left)
                or self.comparison_of_agreeing_appearance(i, start)
                or self.comparison_reprises_two_benchmarks(i)
                or self.comparison_with_marked_benchmark(i, start, left)
                or self.comparison_in_parallel_activities(i)
                or self.comparison_with_source_or_timing_contrast(i, start, left)
                or self.comparison_with_parallel_figures(i, start)
                or self.comparison_with_explicit_point_of_view(i, start, left)
                or self.comparison_with_resumed_or_shared_predicate(i)
                or self.comparison_with_parallel_government(i, start, left))

    def comparison_with_resumed_or_shared_predicate(self, i):
        if (i >= 5 and self.lemmas[i - 5:i + 5] == [
                "οὐ", "βραδύνω", "κύριος", "ὁ", "ἐπαγγελία", "ὡς", "τις", "βραδύτης", "ἡγέομαι", "ἀλλά",
            ] and self.parses[i - 4][:6] == "3PAI-S" and self.parses[i + 3][:6] == "3PMI-P"
                and self.case(i + 2) == "A"):
            return "S", "attributed_assessment_repeats_the_quality_explicitly_denied", [
                i - 5, i - 4, i - 3, i - 1, i + 1, i + 2, i + 3]
        if i >= 6 and self.lemmas[i - 6:i + 5] == [
            "οὐ", "ἐντρέπω", "σύ", "γράφω", "οὗτος", "ἀλλά", "ὡς", "τέκνον", "ἐγώ", "ἀγαπητός", "νουθετέω",
        ]:
            if self.parses[i - 3][:6] == "1PAI-S" and self.parses[i + 4][3:6] == "PNS" and self.agrees(i + 1, i + 3):
                return "S", "accusative_role_describes_addressees_of_parallel_participle", [
                    i - 4, i - 3, i - 1, i + 1, i + 3, i + 4]
        if i >= 3 and self.lemmas[i - 3:i + 7] == [
            "αὐτός", "ἀπέχω", "οὐκέτι", "ὡς", "δοῦλος", "ἀλλά", "ὑπέρ", "δοῦλος", "ἀδελφός", "ἀγαπητός",
        ]:
            if (self.parses[i - 2][:6] == "2AAS-S" and self.case(i - 3) == "A"
                    and self.agrees(i + 1, i + 4) and self.agrees(i + 5, i + 6)):
                return "S", "overt_object_linked_to_role_repeated_under_contrast", [
                    i - 3, i - 2, i - 1, i + 1, i + 3, i + 4, i + 5, i + 6]
        if i >= 2 and self.lemmas[i - 2:i + 7] == [
            "λαλέω", "οὐ", "ὡς", "ἄνθρωπος", "ἀρέσκω", "ἀλλά", "θεός", "ὁ", "δοκιμάζω",
        ]:
            if (self.parses[i - 2][:6] == "1PAI-P" and self.parses[i + 2][3:6] == "PNP"
                    and self.case(i + 1) == self.case(i + 4) == "D" and self.agrees(i + 4, i + 6)):
                return "S", "described_speech_role_has_two_overt_dative_targets", [
                    i - 2, i - 1, i + 1, i + 2, i + 3, i + 4, i + 6]
        if i >= 2 and self.lemmas[i - 2:i + 8] == [
            "μή", "καθεύδω", "ὡς", "ὁ", "λοιπός", "ἀλλά", "γρηγορέω", "καί", "νήφω", "ὁ",
        ]:
            if self.lemmas[i + 8:i + 12] == ["γάρ", "καθεύδω", "νύξ", "καθεύδω"]:
                if (self.parses[i - 1][:6] == "1PAS-P" and self.parses[i + 9][3:6] == "PNP"
                        and self.parses[i + 11][:6] == "3PAI-P"):
                    return "S", "comparison_group_has_its_omitted_predicate_repeated_in_explanation", [
                        i - 2, i - 1, i + 2, i + 4, i + 6, i + 9, i + 11]
        if i >= 2 and self.lemmas[i - 2:i + 4] == ["εἰ", "δέ", "ὡς", "χριστιανός", "μή", "αἰσχύνομαι"]:
            return self.comparison_in_condition_uses_preceding_verb_of_suffering(i)
        return None

    def comparison_in_condition_uses_preceding_verb_of_suffering(self, i):
        earlier = self.preceding_sentence(i - 2, limit=23)
        suffer = next((j for j in earlier if j + 2 < i - 2 and self.lemmas[j:j + 3] == ["πάσχω", "ὡς", "φονεύς"]
                       and self.parses[j][:6] == "3PAD-S" and self.case(j + 2) == "N"), None)
        last = next((j for j in earlier if suffer is not None and j > suffer and self.lemmas[j:j + 2] == [
            "ὡς", "ἀλλοτριεπίσκοπος",
        ] and self.agrees(i + 1, j + 1)), None)
        if last is not None and self.parses[i + 3][:6] == "3PMD-S":
            return "S", "elliptical_condition_reprises_governing_action_of_parallel_roles", [
                suffer, suffer + 1, suffer + 2, last, last + 1, i - 2, i + 1, i + 3]
        return None

    def temporal_frame_with_shared_matrix(self, i, start):
        if i == start and self.lemmas[i + 1:i + 4] == ["γάρ", "ὑπάγω", "μετά"]:
            next_clause = self.clause_stop(i, 16)
            adversary = next((j for j in range(i + 4, next_clause) if self.lemmas[j] == "ἀντίδικος"
                              and self.case(j) == "G"), None)
            if (adversary is not None and self.lemmas[next_clause:next_clause + 7] == [
                    "ἐν", "ὁ", "ὁδός", "δίδωμι", "ἐργασία", "ἀπαλλάσσω", "ἀπό",
                ] and self.parses[i + 2][:6] == "2PAI-S" and self.parses[next_clause + 3][:6] == "2AAD-S"
                    and self.parses[next_clause + 5][3] == "N"):
                return "S", "explicit_journey_prompt_supplies_imperative_matrix", [
                    i + 2, adversary, next_clause + 2, next_clause + 3, next_clause + 5]
        if self.lemmas[i + 1:i + 2] in (["λαλέω"], ["διανοίγω"]):
            first = i if self.lemmas[i + 1] == "λαλέω" else i - 6
            return self.temporal_frames_with_repeated_recipient(first)
        return None

    def temporal_frames_with_repeated_recipient(self, first):
        if (first < 7 or self.lemmas[first - 7:first + 11] != [
                "ὁ", "καρδία", "ἐγώ", "καίω", "εἰμί", "ἐν", "ἐγώ", "ὡς", "λαλέω", "ἐγώ", "ἐν", "ὁ", "ὁδός",
                "ὡς", "διανοίγω", "ἐγώ", "ὁ", "γραφή",
            ]):
            return None
        if (self.agrees(first - 6, first - 4) and self.parses[first - 3][:6] == "3IAI-S"
                and self.parses[first + 1][:6] == self.parses[first + 7][:6] == "3IAI-S"
                and self.case(first + 2) == self.case(first + 8) == "D"
                and comma_boundary(self.sources[first + 5], self.sources[first + 6])):
            return "S", "two_temporal_frames_share_explicit_periphrastic_matrix_and_recipient", [
                first - 6, first - 4, first - 3, first + 1, first + 2, first + 5, first + 7, first + 8, first + 10]
        return None

    def comparison_with_explicit_point_of_view(self, i, start, left):
        if self.lemmas[i + 1:i + 5] == ["σύ", "ὑπολαμβάνω", "οὗτος", "μεθύω"] and i >= 2:
            if (self.lemmas[i - 2:i] == ["οὐ", "γάρ"] and self.parses[i + 2][:6] == "2PAI-P"
                    and self.parses[i + 4][:6] == "3PAI-P" and self.case(i + 3) == "N"):
                return "S", "attributed_belief_is_embedded_in_explicit_matrix_denial", [
                    i - 2, i + 1, i + 2, i + 3, i + 4]
        if self.lemmas[i + 1:i + 2] == ["μή"]:
            return self.comparison_with_disputed_participial_claim(i)
        if self.lemmas[i + 1:i + 5] == ["κατά", "σάρξ", "περιπατέω", "ἐν"] and i >= 2:
            return self.comparison_in_attributed_charge_repeated_in_reply(i)
        if self.lemmas[i + 1:i + 5] == ["ἀλλότριος", "ἐν", "σκηνή", "κατοικέω"]:
            land = next((j for j in range(max(start, i - 9), i) if self.lemmas[j:j + 3] == ["γῆ", "ὁ", "ἐπαγγελία"]
                         and self.agrees(j, i + 1) and self.case(j) == "A"), None)
            if (land is not None and left is not None and self.lemmas[left] == "παροικέω"
                    and self.parses[left][:6] == "3AAI-S" and self.parses[i + 4][3:6] == "PNS"):
                return "S", "agreeing_adjective_predicates_status_of_overt_object", [
                    left, land, land + 2, i + 1, i + 3, i + 4]
        if self.lemmas[i + 1:i + 3] == ["ὁράω", "καρτερέω"] and i >= 3:
            if (self.lemmas[i - 3:i] == ["ὁ", "γάρ", "ἀόρατος"] and self.agrees(i - 3, i - 1)
                    and self.case(i - 1) == "A" and self.parses[i + 1][3:6] == "PNS"
                    and self.parses[i + 2][:6] == "3AAI-S"):
                return "S", "as_if_perception_of_overtly_invisible_object_modifies_endurance", [
                    i - 3, i - 1, i + 1, i + 2]
        if self.lemmas[i + 1:i + 6] == ["κακοποιός", "ἐκ", "ὁ", "καλός", "ἔργον"] and i >= 2:
            if (self.lemmas[i - 2:i] == ["καταλαλέω", "σύ"] and self.parses[i - 2][:6] == "3PAI-P"
                    and self.parses[i - 1][4:6] == self.parses[i + 1][4:6] == "GP" and self.agrees(i + 4, i + 5)):
                return "S", "charged_role_agrees_with_genitive_target_and_contrasts_overt_conduct", [
                    i - 2, i - 1, i + 1, i + 4, i + 5]
        return None

    def comparison_with_disputed_participial_claim(self, i):
        if self.lemmas[i + 2:i + 3] == ["λαμβάνω"] and i >= 4:
            if (self.lemmas[i - 3:i] == ["λαμβάνω", "τίς", "καυχάομαι"] and self.parses[i - 3][:6] == "2AAI-S"
                    and self.parses[i - 1][:6] == "2PMI-S" and self.parses[i + 2][1:6] == "AAPNS"):
                return "S", "negated_participle_repeats_overtly_affirmed_action_as_assumption", [
                    i - 3, i - 2, i - 1, i + 1, i + 2]
        if self.lemmas[i + 2:i + 7] == ["ἐφικνέομαι", "εἰς", "σύ", "ὑπερεκτείνω", "ἑαυτοῦ"] and i >= 2:
            if (self.lemmas[i - 2:i] == ["οὐ", "γάρ"] and self.parses[i + 2][3:6] == "PNP"
                    and self.parses[i + 5][:6] == "1PAI-P"):
                reached = next((j for j in range(i + 7, self.sentence_stop(i + 6, 20)) if self.lemmas[j:j + 5] == [
                    "ἄχρι", "γάρ", "καί", "σύ", "φθάνω",
                ] and self.parses[j + 4][:6] == "1AAI-P"), None)
                if reached is not None:
                    return "S", "assumed_failure_is_answered_by_explicit_arrival_to_same_address", [
                        i - 2, i + 1, i + 2, i + 4, i + 5, reached + 3, reached + 4]
        return None

    def comparison_in_attributed_charge_repeated_in_reply(self, i):
        if (self.lemmas[i - 2:i] != ["λογίζομαι", "ἐγώ"] or self.parses[i - 2][3:6] != "PAP"
                or self.parses[i - 1][4:6] != "AP" or self.parses[i + 3][3:6] != "PAP"):
            return None
        if (self.lemmas[i + 5:i + 12] == ["σάρξ", "γάρ", "περιπατέω", "οὐ", "κατά", "σάρξ", "στρατεύομαι"]
                and self.parses[i + 7][3:6] == "PNP" and self.parses[i + 11][:6] == "1PMI-P"):
            return "S", "attributed_conduct_recast_in_explicit_reply_with_same_verb", [
                i - 2, i - 1, i + 1, i + 2, i + 3, i + 5, i + 7, i + 8, i + 10, i + 11]
        return None

    def comparison_with_parallel_benchmarks(self, i):
        # Allow an unexpressed copula only when the companion member
        # supplies it or repeats the same benchmark as an overt argument.
        head = self.comparison_nominal_head(i)
        if head is not None and self.case(head) == "N" and self.lemmas[head + 1:head + 2] == ["ἄν"]:
            verb = head + 2
            other = verb + 2
            if (other + 3 < self.end and self.lemmas[verb:other + 1] == ["γίνομαι", "καί", "ὡς"]
                    and self.lemmas[other + 2:other + 4] == ["ἄν", "ὁμοιόω"]
                    and self.pos[other + 1] == "N-" and self.case(other + 1) == "N"
                    and self.parses[verb][:6] == self.parses[other + 3][:6] == "1API-P"):
                return "S", "paired_potential_benchmarks_with_overt_predicates", [
                    head, head + 1, verb, other, other + 1, other + 3]
            first = i - 5
            if (first >= 0 and verb < self.end and self.lemmas[first] == "ὡς"
                    and self.pos[first + 1] == "N-" and self.case(first + 1) == "N"
                    and self.lemmas[first + 2:i] == ["ἄν", "γίνομαι", "καί"]
                    and self.lemmas[verb] == "ὁμοιόω"
                    and self.parses[first + 3][:6] == self.parses[verb][:6] == "1API-P"):
                return "S", "paired_potential_benchmarks_with_overt_predicates", [
                    first, first + 1, first + 3, head, head + 1, verb]
        if head is not None and self.case(head) == "A":
            return self.comparison_between_alternative_descriptions(i)
        return None

    def comparison_in_repeated_purpose_series(self, i):
        span = range(max(0, i - 40), i)
        if i < 2 or self.parses[i - 1][4:6] != "DP" and self.lemmas[i - 2:i] != ["ὑπό", "νόμος"]:
            return None
        actor = next((j for j in reversed(span) if self.lemmas[j] == "γίνομαι"
                      and self.parses[j][:6] == "1AMI-S" and self.pos[j + 1:j + 3] == ["RA", "A-"]
                      and self.case(j + 1) == "D" and self.agrees(j + 1, j + 2)), None)
        if actor is None:
            return None
        purpose = self.repeated_purpose_recipient(i)
        if purpose is not None:
            return "S", "repeated_recipient_connects_comparison_to_shared_purpose", [actor, *purpose]
        return None

    def repeated_purpose_recipient(self, i):
        head = i + 1
        if self.lemmas[i - 2:i] == self.lemmas[head:head + 2] == ["ὑπό", "νόμος"]:
            left, comparison, family = i - 1, head + 1, self.lemmas[head + 1]
        elif (i > 1 and self.pos[i - 2:i] == ["RA", "A-"] and self.agrees(i - 2, i - 1)
              and self.pos[head] == "A-" and self.parses[head][4:6] == "NS"
              and self.lemmas[i - 1] == self.lemmas[head]):
            left, comparison, family = i - 1, head, self.lemmas[head]
        else:
            return None
        limit = self.sentence_stop(comparison, 23)
        for purpose in range(comparison + 1, limit):
            if self.lemmas[purpose] != "ἵνα":
                continue
            repeated = next((j for j in range(purpose + 1, min(limit, purpose + 5))
                             if self.lemmas[j] == family and self.case(j) == "A"), None)
            if repeated is not None:
                action = next((j for j in range(purpose + 1, min(limit, purpose + 7)) if self.lemmas[j] == "κερδαίνω"
                               and self.parses[j][:6] in {"1AAS-S", "1FAS-S"}), None)
                if action is not None:
                    return [left, comparison, purpose, repeated, action]
        return None

    def comparison_between_alternative_descriptions(self, i):
        for other in (i - 4, i + 4):
            if not 0 <= other < self.end or self.lemmas[other] != "ὡς":
                continue
            first, second = sorted((i, other))
            early, late = first + 1, second + 1
            if (late >= self.end or self.pos[early] != self.pos[late] or self.case(early) != self.case(late)
                    or self.case(early) != "A" or self.lemmas[early] == self.lemmas[late]):
                continue
            if (self.lemmas[early + 1:second] == ["καί", "μή"] and first >= 3
                    and self.lemmas[first - 2:first] == ["εἰμί", "οὕτω(ς)"]
                    and self.parses[first - 2][3] == "N" and self.case(first - 3) == "A"):
                return "S", "opposed_accusative_descriptions_under_same_infinitive", [
                    first - 3, first - 2, first, early, second - 1, second, late]
        return None

    def comparison_with_recoverable_role(self, i):
        head = self.comparison_nominal_head(i)
        if head is None or self.case(head) != "A":
            return None
        before = self.prior_clause(i)
        if self.lemmas[head] == "ἐγώ" and self.pos[head] == "RP" and self.parses[head][5] == "S":
            prophet = next((j for j in before if self.lemmas[j] == "προφήτης" and self.case(j) == "A"), None)
            if prophet is not None:
                raised = next((j for j in range(prophet + 1, i) if self.lemmas[j] == "ἀνίστημι"
                               and self.parses[j][:6] == "3FAI-S"), None)
                kin = next((j for j in range(prophet + 1, i) if self.lemmas[j] == "ἀδελφός"
                            and self.parses[j][4:6] == "GP" and self.pos[j - 1] == "RA"), None)
                if raised is not None and kin is not None:
                    return "S", "raised_prophet_compared_with_speaker", [prophet, raised, kin, head]
        first = i if self.lemmas[head] == "ἐχθρός" else i - 5
        if first > 0 and self.lemmas[first - 1:first + 7] == [
            "μή", "ὡς", "ἐχθρός", "ἡγέομαι", "ἀλλά", "νουθετέω", "ὡς", "ἀδελφός",
        ]:
            if (self.parses[first + 2][:6] == "2PMD-P" and self.parses[first + 4][:6] == "2PAD-P"
                    and self.case(first + 1) == self.case(first + 6) == "A"):
                return "S", "opposed_roles_under_parallel_prohibition_and_command", [
                    first - 1, first + 1, first + 2, first + 3, first + 4, first + 6]
        if (i >= 4 and self.lemmas[head] == "πονηρός" and self.pos[i - 2:i] == ["N-", "RP"]
                and self.agrees(i - 2, head)):
            if (self.lemmas[i - 2] == "ὄνομα" and self.lemmas[i - 4] == "ἐκβάλλω"
                    and self.parses[i - 4][3] == "S" and self.agrees(i - 3, i - 2)):
                return "S", "overt_accusative_qualifies_rejected_name", [i - 4, i - 2, i - 1, head]
        return None

    def temporal_frame_with_embedded_clause(self, i, start):
        right = i + 1
        if self.lemmas[right:right + 1] == ["ἔρχομαι"] and self.parses[right][:6] == "3AAI-S":
            if self.lemmas[right + 1:right + 3] != ["ὅπου", "εἰμί"] or self.parses[right + 2][:6] != "3IAI-S":
                return None
            place_subject, reaction = right + 3, right + 4
            if (reaction + 2 >= self.end or self.pos[place_subject] != "N-" or self.case(place_subject) != "N"
                    or self.lemmas[reaction] not in {"ὁράω", "βλέπω"} or self.parses[reaction][3:6] != "PNS"
                    or self.pos[reaction + 1] != "RP" or self.parses[reaction + 1][4:7] != "ASM"
                    or self.lemmas[reaction + 2] not in {"πίπτω", "προσπίπτω", "προσκυνέω"}
                    or self.parses[reaction + 2][:6] != "3AAI-S"):
                return None
            traveller = i - 1
            if traveller >= start and self.pos[traveller] == "N-" and self.agrees(traveller, reaction):
                return "S", "arrival_frames_matrix_after_embedded_location", [
                    traveller, right, right + 1, right + 2, place_subject, reaction, reaction + 2]
        return None

    def temporal_frame_with_explicit_transition(self, i, start):
        if self.lemmas[i + 1:i + 3] == ["οὖν", "κλαίω"] and self.parses[i + 2][:6] == "3IAI-S":
            matrix = i + 3
            if (matrix + 1 < self.end and self.lemmas[matrix:matrix + 2] == ["παρακύπτω", "εἰς"]
                    and self.parses[matrix][:6] == "3AAI-S"):
                recalled = next((j for j in self.prior_clause(i) if self.lemmas[j] == "κλαίω"
                                 and self.parses[j][3:6] == "PNS"), None)
                if recalled is not None:
                    return "S", "temporal_frame_repeats_prior_continuing_action", [recalled, i + 2, matrix]
        if self.lemmas[i + 1:i + 2] != ["δέ"] or i != start:
            return None
        first = self.predicate(i, limit=8, extra={"δέ"})
        if first is None or self.parses[first][1:4] not in {"IAI", "IPI", "IMI"}:
            return None
        boundary = self.clause_stop(first, 16)
        if boundary >= self.end or not comma_boundary(self.sources[boundary - 1], self.sources[boundary]):
            return None
        end = self.clause_stop(boundary, 18)
        matrix = next((j for j in self.finite if boundary <= j < end), None)
        if matrix is None or self.parses[matrix][3] != "I":
            return None
        last = boundary - 1
        completion = self.lemmas[last] in {"συντελέω", "πληρόω", "ἐκπληρόω"} and self.parses[last][3] == "N"
        if self.lemmas[first] == "μέλλω" and completion:
            days = next((j for j in range(first + 1, last) if self.lemmas[j] in TEMPORAL_NOUNS
                         and self.case(j) == "N" and self.parses[j][5] == self.parses[first][5]
                         and self.lemmas[j - 1] in CARDINALS), None)
            if days is not None and not any(first < j < matrix for j in self.finite):
                return "S", "time_about_to_end_frames_next_action", [first, days - 1, days, last, matrix]
        if (self.lemmas[first] == "συμβάλλω" and self.pos[first + 1] == "RP" and self.case(first + 1) == "D"
                and self.lemmas[first + 2] == "εἰς" and self.lemmas[boundary:boundary + 2] == ["ἀναλαμβάνω", "αὐτός"]
                and self.parses[boundary][3:6] == "PNP" and self.lemmas[matrix] in TEMPORAL_FRAME_VERBS
                and self.parses[matrix][5] == self.parses[first + 1][5] == "P"):
            return "S", "meeting_frames_departure_of_people_met", [first, first + 1, last, boundary, matrix]
        return None

    def comparison_in_recalled_speech(self, i, start, left):
        right = i + 1
        if (left == i - 1 and self.lemmas[left] == "μιμνῄσκομαι" and self.parses[left][3] == "D"
                and self.lemmas[right] in SPEECH_VERBS | {"λαλέω"} and self.parses[right][:6] in {"3AAI-S", "3IAI-S"}
                and self.pos[right + 1:right + 2] == ["RP"] and self.case(right + 1) == "D"):
            reported = next((j for j in range(right + 2, self.sentence_stop(right, 18) - 1)
                             if self.lemmas[j] == "λέγω" and self.parses[j][3:6] == "PNS"
                             and any(self.lemmas[k] == "ὅτι" for k in range(j + 1, min(self.end, j + 7)))), None)
            if reported is not None:
                return "S", "recollection_takes_reported_speech_as_complement", [left, right, right + 1, reported]
        if (i > 0 and start == i and self.lemmas[right:right + 1] == ["καί"]
                and comma_boundary(self.sources[i - 1], self.sources[i])):
            assertion = self.predicate(i, limit=8, extra={"καί"})
            if assertion is not None and self.lemmas[assertion] == "μαρτυρέω" and self.parses[assertion][3] == "I":
                subject = next((j for j in range(i + 2, assertion) if self.pos[j] == "N-" and self.case(j) == "N"
                                and self.pos[j - 1] == "RA" and self.agrees(j - 1, j)), None)
                earlier = self.preceding_sentence(i, limit=27)
                claim = next((j for j in reversed(earlier) if self.parses[j][:6] == "1AAI-S"
                              and self.lemmas[j] in {"διώκω", "παραδίδωμι", "δέω"}), None)
                if subject is not None and claim is not None and self.lemmas[assertion + 1:assertion + 2] == ["ἐγώ"] and self.case(assertion + 1) == "D":
                    return "S", "personal_testimony_corroborates_preceding_claim", [claim, subject, assertion, assertion + 1]
        return None

    def comparison_with_marked_benchmark(self, i, start, left):
        first = i + 1
        if self.lemmas[first:first + 3] == ["πιστεύω", "γίνομαι", "σύ"]:
            if (self.parses[first][:6] == "2AAI-S" and self.parses[first + 1][:6] == "3APD-S"
                    and self.case(first + 2) == "D" and i > 0 and self.lemmas[i - 1] == "ὑπάγω"
                    and self.parses[i - 1][:6] == "2PAD-S"):
                return "S", "preposed_faith_benchmark_has_overt_imperative_outcome", [
                    i - 1, first, first + 1, first + 2]
        if self.lemmas[first:first + 3] == ["σοφός", "ἀρχιτέκτων", "θεμέλιος"]:
            if (self.agrees(first, first + 1) and self.case(first + 1) == "N" and self.case(first + 2) == "A"
                    and self.lemmas[first + 3:first + 8] == ["τίθημι", "ἄλλος", "δέ", "ἐποικοδομέω", "ἕκαστος"]
                    and self.parses[first + 3][:6] == "1AAI-S" and self.parses[first + 6][:6] == "3PAI-S"):
                return "S", "explicit_foundation_and_building_identify_architect_role", [
                    first, first + 1, first + 2, first + 3, first + 6]
        if self.lemmas[first:first + 3] == ["διά", "ξηρός", "γῆ"]:
            if (left is not None and self.lemmas[left] == "διαβαίνω" and self.lemmas[i - 1] == "θάλασσα"
                    and self.case(i - 1) == "A" and self.agrees(first + 1, first + 2)
                    and self.case(first + 2) == "G"):
                return "S", "explicit_route_compared_to_dry_land_despite_named_water", [
                    left, i - 1, first, first + 1, first + 2]
        if self.lemmas[first:first + 3] == ["ὁ", "κλῆμα", "καί"]:
            if (self.lemmas[first + 3:first + 4] == ["ξηραίνω"] and self.parses[first + 3][:6] == "3API-S"
                    and left is not None and self.lemmas[left:i] == ["βάλλω", "ἔξω"]
                    and self.parses[left][:6] == "3API-S" and self.agrees(first, first + 1)):
                return "S", "overt_disposal_and_withering_ground_branch_image", [
                    left, i - 1, first + 1, first + 3]
        if self.lemmas[first:first + 2] == ["ἐν", "κρυπτός"] and i >= 3:
            if left is None:
                left = next((j for j in reversed(self.prior_clause(start)) if j in self.finite), None)
            if (self.lemmas[i - 3:i] == ["οὐ", "φανερῶς", "ἀλλά"] and self.case(first + 1) == "D"
                    and left is not None and self.lemmas[left] == "ἀναβαίνω" and self.parses[left][:6] == "3AAI-S"):
                return "S", "manner_benchmark_qualifies_explicit_contrast_of_visibility", [
                    left, i - 3, i - 2, i - 1, first, first + 1]
        if self.lemmas[first] in {"ὁ", "παιδίον"} and left is not None:
            return self.comparison_with_child_example(i, left)
        if self.lemmas[first:first + 3] == ["σόδομα", "καί", "γόμορρα"]:
            return self.comparison_with_explicit_like_manner(i, start)
        return None

    def comparison_with_child_example(self, i, left):
        head = self.comparison_nominal_head(i)
        if head is None or self.lemmas[head] != "παιδίον" or self.case(head) != "N":
            return None
        if (self.lemmas[left:i] == ["ταπεινόω", "ἑαυτοῦ"] and self.parses[left][:6] == "3FAI-S"
                and self.lemmas[head + 1:head + 4] == ["οὗτος", "οὗτος", "εἰμί"]
                and self.agrees(head, head + 1)):
            return "S", "explicit_demonstrative_child_benchmark_follows_reflexive_action", [
                left, left + 1, head, head + 1, head + 2, head + 3]
        if (self.lemmas[left:i] == ["δέχομαι", "ὁ", "βασιλεία", "ὁ", "θεός"]
                and self.parses[left][:6] == "3AMS-S" and self.case(left + 2) == "A"
                and self.lemmas[head + 1:head + 4] == ["οὐ", "μή", "εἰσέρχομαι"]
                and self.parses[head + 3][:6] == "3AAS-S"):
            return "S", "child_benchmark_in_explicit_parallel_kingdom_saying", [
                left, left + 2, head, head + 1, head + 2, head + 3]
        return None

    def comparison_with_explicit_like_manner(self, i, start):
        if i != start:
            return None
        span = range(i + 4, self.sentence_stop(i, 27))
        counterpart = next((j for j in span if self.lemmas[j:j + 3] == ["ὅμοιος", "τρόπος", "οὗτος"]
                            and self.agrees(j, j + 1) and self.case(j + 2) == "D"), None)
        if counterpart is None:
            return None
        earlier = self.preceding_sentence(start, limit=29)
        angels = next((j for j in earlier if self.lemmas[j] == "ἄγγελος" and self.case(j) == "A"), None)
        restraint = next((j for j in earlier if angels is not None and j > angels and self.lemmas[j] == "τηρέω"
                          and self.parses[j][:6] == "3XAI-S"), None)
        penalty = next((j for j in span if j > counterpart and self.lemmas[j:j + 2] == ["δίκη", "ὑπέχω"]
                        and self.parses[j + 1][3:7] == "PNPF"), None)
        if restraint is not None and penalty is not None:
            return "S", "explicit_like_manner_links_two_instances_of_punishment", [
                angels, restraint, i + 1, i + 3, counterpart, counterpart + 1, counterpart + 2, penalty, penalty + 1]
        return None

    def comparison_in_parallel_activities(self, i):
        first = i + 1
        if self.lemmas[first:first + 4] == ["σάρρα", "ὑπακούω", "ὁ", "ἀβραάμ"]:
            previous = self.preceding_sentence(i, limit=33)
            submission = next((j for j in previous if self.lemmas[j:j + 4] == ["ὑποτάσσω", "ὁ", "ἴδιος", "ἀνήρ"]
                               and self.parses[j][3:7] == "PNPF" and self.case(j + 3) == "D"), None)
            if (submission is not None and self.parses[first + 1][:6] == "3AAI-S"
                    and self.case(first) == "N" and self.case(first + 3) == "D"):
                return "S", "named_household_action_examples_preceding_agreeing_participle", [
                    submission, submission + 3, first, first + 1, first + 3]
        if i > 0 and self.lemmas[i - 1] in {"λαλέω", "διακονέω"}:
            return self.comparison_in_matched_conditional_exhortations(i)
        if self.lemmas[first:first + 4] == ["κἀγώ", "νικάω", "καί", "καθίζω"]:
            return self.comparison_in_repeated_throne_expression(i)
        return None

    def comparison_in_matched_conditional_exhortations(self, i):
        speech = i if self.lemmas[i - 1] == "λαλέω" else i - 6
        service = speech + 6
        if (speech < 3 or self.lemmas[speech - 3:service + 5] != [
                "εἰ", "τις", "λαλέω", "ὡς", "λόγιον", "θεός", "εἰ", "τις", "διακονέω", "ὡς",
                "ἐκ", "ἰσχύς", "ὅς", "χορηγέω"]):
            return None
        if (self.parses[speech - 1][:6] == self.parses[service - 1][:6] == "3PAI-S"
                and self.case(speech + 1) == "A" and self.case(service + 2) == self.case(service + 3) == "G"):
            return "S", "matched_conditional_exhortations_show_two_elliptical_activities", [
                speech - 3, speech - 1, speech + 1, service - 3, service - 1, service + 2, service + 4]
        return None

    def comparison_in_repeated_throne_expression(self, i):
        sitting = next((j for j in range(max(0, i - 12), i) if self.lemmas[j] == "καθίζω" and self.parses[j][3] == "N"), None)
        if sitting is None:
            return None
        victor = next((j for j in range(max(0, sitting - 8), sitting) if self.lemmas[j] == "νικάω"
                       and self.parses[j][3:6] == "PNS"), None)
        left_throne = next((j for j in range(sitting + 1, i) if self.lemmas[j] == "θρόνος" and self.case(j) == "D"), None)
        right_throne = next((j for j in range(i + 5, self.sentence_stop(i + 4, 13))
                            if self.lemmas[j] == "θρόνος" and self.case(j) == "D"), None)
        if (victor is not None and left_throne is not None and right_throne is not None
                and self.parses[i + 2][:6] == self.parses[i + 4][:6] == "1AAI-S"):
            return "S", "counterpart_repeats_victory_and_seating_with_same_location_head", [
                victor, sitting, left_throne, i + 2, i + 4, right_throne]
        return None

    def comparison_with_source_or_timing_contrast(self, i, start, left):
        if self.lemmas[i + 1:i + 3] == ["νῦν", "ἀποκαλύπτω"] and self.parses[i + 2][:6] == "3API-S":
            earlier = self.preceding_sentence(i, limit=21)
            generations = next((j for j in earlier if j + 3 < i and self.lemmas[j:j + 4] == [
                "ἕτερος", "γενεά", "οὐ", "γνωρίζω",
            ] and self.parses[j + 3][:6] == "3API-S" and self.agrees(j, j + 1)), None)
            recipients = next((j for j in range(i + 3, self.clause_stop(i + 2, 13))
                               if self.lemmas[j] == "ἀπόστολος" and self.case(j) == "D"), None)
            if generations is not None and recipients is not None:
                return "S", "parallel_passive_revelation_contrasts_former_generations_and_now", [
                    generations, generations + 1, generations + 2, generations + 3, i + 1, i + 2, recipients]
        if self.lemmas[i + 1:i + 3] == ["ἐπί", "πολύς"] or self.lemmas[i + 1:i + 3] == ["ἐπί", "εἷς"]:
            return self.comparison_in_repeated_citation_of_singular_and_plural(i)
        if self.lemmas[i + 1:i + 3] == ["καί", "ἐν"]:
            return self.comparison_of_explicit_parallel_groups(i, start)
        if self.lemmas[i + 1:i + 4] == ["ἐγώ", "σύ", "διατάσσω"] and self.parses[i + 3][:6] == "1AMI-S":
            earlier = self.preceding_sentence(start, limit=31)
            appointment = (left if left is not None else
                           next((j for j in reversed(earlier) if self.lemmas[j] == "καθίστημι"), None))
            if (appointment is not None and appointment < i and self.lemmas[appointment:i] == ["καθίστημι", "κατά", "πόλις", "πρεσβύτερος"]
                    and self.parses[appointment][:6] == "2AAS-S" and self.case(i + 2) == "D"):
                return "S", "explicit_prior_instruction_matches_appointment_by_addressee", [
                    appointment, appointment + 2, appointment + 3, i + 1, i + 2, i + 3]
        return None

    def comparison_in_repeated_citation_of_singular_and_plural(self, i):
        first = i if self.lemmas[i + 2] == "πολύς" else i - 4
        second = first + 4
        if (first < 5 or self.lemmas[first - 5:second + 7] != [
                "οὐ", "λέγω", "καί", "ὁ", "σπέρμα", "ὡς", "ἐπί", "πολύς", "ἀλλά", "ὡς", "ἐπί", "εἷς", "καί", "ὁ", "σπέρμα", "σύ",
            ]):
            return None
        if self.parses[first - 1][4:6] == "DP" and self.parses[second + 5][4:6] == "DS":
            return "S", "quoted_noun_number_matches_two_overt_genitive_benchmarks", [
                first - 5, first - 1, first + 1, first + 2, first + 3, second + 1, second + 2, second + 5]
        return None

    def comparison_of_explicit_parallel_groups(self, i, start):
        earlier = self.preceding_sentence(start, limit=24)
        if self.lemmas[i + 3:i + 6] == ["σύ", "εἰμί", "ψευδοδιδάσκαλος"]:
            origin = next((j for j in earlier if j + 4 < i and self.lemmas[j:j + 5] == [
                "καί", "ψευδοπροφήτης", "ἐν", "ὁ", "λαός",
            ] and self.parses[j + 1][4:6] == "NP"), None)
            verb = next((j for j in earlier if origin is not None and j < origin and self.lemmas[j] == "γίνομαι"
                         and self.parses[j][:6] == "3AMI-P"), None)
            if verb is not None and self.parses[i + 4][:6] == "3FMI-P" and self.case(i + 3) == "D":
                return "S", "parallel_existential_predicates_match_explicit_groups", [
                    verb, origin + 1, origin + 4, i + 3, i + 4, i + 5]
        return None

    def comparison_with_parallel_figures(self, i, start):
        head = self.comparison_nominal_head(i)
        if head is None:
            return None
        if self.lemmas[head] in {"συκῆ", "βιβλίον"}:
            return self.comparison_in_paired_motion_figures(i, head)
        if self.lemmas[head] == "ἄμμος" and self.lemmas[i - 2:i] == ["πλῆθος", "καί"]:
            stars = next((j for j in range(max(0, i - 12), i) if self.lemmas[j:j + 3] == ["ἄστρον", "ὁ", "οὐρανός"]), None)
            if stars is not None and self.lemmas[head + 1:head + 5] == ["ὁ", "παρά", "ὁ", "χεῖλος"]:
                return "S", "two_parallel_quantity_figures_share_the_same_predicate", [
                    stars, stars + 2, i - 2, head, head + 2, head + 4]
        if self.lemmas[head] == "ἥλιος" and self.lemmas[head + 1:head + 2] == ["φαίνω"] and i >= 2:
            if (self.lemmas[i - 2:i] == ["ὄψις", "αὐτός"] and self.case(i - 2) == self.case(head) == "N"
                    and self.parses[head + 1][:6] == "3PAI-S"):
                return "S", "astral_appearance_compares_two_explicit_nominatives", [i - 2, i - 1, head, head + 1]
        if self.lemmas[head] == "ἄγκυρα" and self.lemmas[head + 1:head + 4] == ["ἔχω", "ὁ", "ψυχή"] and i > 0:
            earlier = self.preceding_sentence(start, limit=24)
            hope = next((j for j in earlier if self.lemmas[j] == "ἐλπίς" and self.case(j) == "G"), None)
            if (hope is not None and self.lemmas[i - 1] == "ὅς" and self.case(i - 1) == self.case(head) == "A"
                    and self.parses[head + 1][:6] == "1PAI-P"):
                return "S", "metaphorical_role_predicated_of_explicit_relative_object", [
                    hope, i - 1, head, head + 1, head + 3]
        return None

    def comparison_in_paired_motion_figures(self, i, head):
        if self.lemmas[head] == "συκῆ" and self.lemmas[head + 1:head + 4] == ["βάλλω", "ὁ", "ὄλυνθος"]:
            earlier = self.preceding_sentence(i, limit=19)
            fall = next((j for j in earlier if j + 3 < i and self.lemmas[j:j + 4] == ["πίπτω", "εἰς", "ὁ", "γῆ"]
                         and self.parses[j][:6] == "3AAI-P"), None)
            shake = next((j for j in range(head + 4, self.clause_stop(head + 3, 13))
                          if self.lemmas[j] == "σείω" and self.parses[j][3] == "P" and self.agrees(head, j)), None)
            if fall is not None and shake is not None and self.parses[head + 1][:6] == "3PAI-S":
                return "S", "motion_of_stars_has_explicit_tree_benchmark_and_verb", [
                    fall, fall + 3, head, head + 1, head + 3, shake]
        if self.lemmas[head:head + 2] == ["βιβλίον", "ἑλίσσω"] and self.agrees(head, head + 1) and i >= 2:
            if (self.lemmas[i - 2:i] == ["οὐρανός", "ἀποχωρίζομαι"] and self.parses[i - 1][:6] == "3API-S"
                    and self.parses[head + 1][3:6] == "PNS" and self.case(head) == "N"):
                return "S", "nominative_scroll_and_agreeing_motion_compare_with_explicit_sky", [
                    i - 2, i - 1, head, head + 1]
        return None

    def temporal_frame_with_expressed_reaction(self, i, start):
        first = i + 1
        if (i >= 2 and self.lemmas[i - 2:first + 1] == ["ἰδού", "γάρ", "ὡς", "γίνομαι"]
                and self.parses[first][:6] == "3AMI-S"):
            boundary = self.clause_stop(first, 15)
            voice = next((j for j in range(first + 1, boundary)
                          if self.lemmas[j] == "φωνή" and self.case(j) == "N"), None)
            if (voice is not None and boundary < self.end and self.lemmas[boundary] == "σκιρτάω"
                    and self.parses[boundary][:6] == "3AAI-S"
                    and comma_boundary(self.sources[boundary - 1], self.sources[boundary])):
                return "S", "explicit_voice_and_reaction_bound_temporal_frame", [
                    i - 2, first, voice, boundary - 1, boundary]
        if self.lemmas[first:first + 2] == ["ἀτενίζω", "εἰμί"] and self.parses[first][3:6] == "PNP":
            boundary = self.clause_stop(first, 15)
            if (self.parses[first + 1][:6] == "3IAI-P" and self.lemmas[boundary:boundary + 3] == ["καί", "ἰδού", "ἀνήρ"]
                    and "οὐρανός" in self.lemmas[first + 2:boundary]
                    and comma_boundary(self.sources[boundary - 1], self.sources[boundary])):
                appeared = self.predicate(boundary + 1, limit=8)
                if appeared is not None and self.lemmas[appeared] == "παρίστημι" and self.parses[appeared][:6] == "3YAI-P":
                    return "S", "periphrastic_gazing_frames_marked_appearance", [
                        first, first + 1, boundary - 1, boundary + 1, boundary + 2, appeared]
        if (self.lemmas[first:first + 4] == ["δέ", "τις", "σκληρύνω", "καί"] and i == start
                and self.lemmas[first + 4:first + 5] == ["ἀπειθέω"] and self.parses[first + 4][:6] == "3IAI-P"):
            boundary = self.clause_stop(first, 18)
            if (self.lemmas[boundary:boundary + 4] == ["ἀφίσταμαι", "ἀπό", "αὐτός", "ἀφορίζω"]
                    and self.parses[boundary][3:6] == "PNS" and self.parses[boundary + 3][:6] == "3AAI-S"):
                return "S", "opposition_frames_explicit_withdrawal_and_separation", [
                    first + 2, first + 4, boundary, boundary + 2, boundary + 3]
        return None

    def comparison_with_parallel_government(self, i, start, left):
        if self.lemmas[i + 1:i + 2] == ["ἐκ"] and self.lemmas[i - 1] == "ἀλλά" and i >= 4:
            return self.comparison_with_opposed_genitive_source(i)
        if left is not None and self.lemmas[left] == "περιπατέω" and self.parses[left][:6] == "1PAS-P":
            if (left >= start + 3 and self.lemmas[left - 3:left] == ["ἐν", "ὁ", "φῶς"]
                    and self.lemmas[i + 1:i + 6] == ["αὐτός", "εἰμί", "ἐν", "ὁ", "φῶς"]
                    and self.parses[i + 2][:6] == "3PAI-S"):
                return "S", "same_location_under_parallel_subject_and_benchmark", [
                    left - 3, left - 1, left, i + 1, i + 2, i + 5]
        if left is not None and self.lemmas[left] == "δίδωμι" and self.parses[left][2:4] == "PI":
            if (self.lemmas[i - 1] == "ἐξουσία" and self.lemmas[i + 1:i + 3] == ["ἔχω", "ἐξουσία"]
                    and self.parses[i + 1][:6] == "3PAI-P" and self.case(i - 1) == "N" and self.case(i + 2) == "A"
                    and self.pos[left + 1] == "RP" and self.case(left + 1) == "D"):
                return "S", "repeated_authority_compared_through_explicit_predicates", [
                    left, left + 1, i - 1, i + 1, i + 2]
        if i > 0 and self.lemmas[i - 1] == "ἕκαστος" and self.case(i - 1) == "D":
            return self.comparison_specifies_distribution(i)
        return None

    def comparison_with_opposed_genitive_source(self, i):
        if (self.lemmas[i - 4:i - 1] == ["οὐ", "ἐκ", "πίστις"] and self.lemmas[i + 2:i + 3] == ["ἔργον"]
                and self.case(i - 2) == self.case(i + 2) == "G"):
            return "S", "comparison_qualifies_overtly_opposed_source_phrase", [i - 4, i - 3, i - 2, i - 1, i + 1, i + 2]
        return None

    def comparison_specifies_distribution(self, i):
        first = i + 1
        if self.pos[first:first + 3] == ["RA", "N-", "V-"] and self.agrees(first, first + 1):
            verb = first + 2
            if (self.lemmas[verb] in {"δίδωμι", "μερίζω"} and self.parses[verb][:6] == "3AAI-S"
                    and self.lemmas[first + 1] in {"θεός", "κύριος"} and self.case(first + 1) == "N"):
                earlier = self.preceding_sentence(i, limit=33)
                recipients = next((j for j in reversed(earlier)
                                   if self.lemmas[j] in {"φρονέω", "διάκονος"} and self.pos[j] in {"V-", "N-"}), None)
                if recipients is not None:
                    return "S", "distributive_dative_linked_to_explicit_act_of_allocation", [
                        recipients, i - 1, first + 1, verb]
        if self.lemmas[first:first + 4] == ["ὁ", "ἔργον", "εἰμί", "αὐτός"] and self.agrees(first, first + 1):
            if i > 1 and self.lemmas[i - 2] == "ἀποδίδωμι" and self.parses[i - 2][3] == "N":
                return "S", "distribution_matches_overt_work", [i - 2, i - 1, first + 1, first + 2, first + 3]
        return None

    def comparison_of_dependent_nominal(self, i, start, left):
        head = self.comparison_nominal_head(i)
        if head is None or i == 0:
            return None
        old = i - 1
        if self.pos[old] == "N-" and self.case(head) == "G":
            evidence = self.comparison_with_genitive_benchmark(i, old, head, left)
            if evidence is not None:
                return evidence
        if (self.case(head) == "N" and self.lemmas[head] in {"ζῷον", "πρόβατον"}
                and head + 1 < self.end):
            return self.comparison_with_explicit_animal_benchmark(i, start, head, left)
        return None

    def comparison_with_genitive_benchmark(self, i, old, head, left):
        pair = self.lemmas[old], self.lemmas[head]
        if pair == ("δόξα", "μονογενής") and self.lemmas[head + 1:head + 3] == ["παρά", "πατήρ"]:
            previous = self.preceding_sentence(i, limit=23)
            apposition = next((j for j in range(previous.start + 1, old)
                               if self.lemmas[j] == "δόξα" and self.agrees(j, old) and self.pos[j - 1] == "RA"
                               and self.agrees(j - 1, j)), None)
            if apposition is not None:
                return "S", "genitive_benchmark_modifies_repeated_object_in_apposition", [apposition, old, head, head + 2]
        if pair == ("αἷμα", "νεκρός") and left == old - 1 and self.lemmas[left] == "γίνομαι":
            if self.case(old) == "N" and self.parses[left][:6] == "3AMI-S":
                return "S", "genitive_benchmark_modifies_overt_copular_result", [left, old, head]
        if pair == ("αἷμα", "ἀμνός") and i >= 2 and self.agrees(i - 2, old) and self.case(old) == "D":
            if self.lemmas[head + 1:head + 4] == ["ἄμωμος", "καί", "ἄσπιλος"]:
                return "S", "genitive_benchmark_modifies_instrumental_noun", [i - 2, old, head, head + 1, head + 3]
        if pair == ("πρόσωπον", "ἄνθρωπος") and i >= 3 and self.lemmas[i - 3] == "ἔχω":
            edition = self.sentence_stop(i, 20)
            peer = next((j for j in range(head + 1, edition) if self.lemmas[j:j + 2] == ["ὅμοιος", "ἀετός"]
                         and self.case(j + 1) == "D"), None)
            if peer is not None and self.case(old) == "A" and self.agrees(i - 2, old):
                return "S", "nominal_feature_compared_with_differently_marked_parallel", [
                    i - 3, old, head, peer, peer + 1]
        return None

    def comparison_with_explicit_animal_benchmark(self, i, start, head, left):
        if self.lemmas[head] == "πρόβατον" and left is not None and self.lemmas[left] == "εἰμί":
            wandering = head + 1
            if (self.lemmas[wandering] == "πλανάω" and self.parses[wandering][3:6] == "PNP"
                    and self.parses[left][:6] == "2IAI-P"):
                return_to = next((j for j in range(wandering + 1, self.sentence_stop(i, 24))
                                  if self.lemmas[j] == "ἐπιστρέφω" and self.parses[j][0] == "2"
                                  and self.parses[j][5] == "P"), None)
                shepherd = next((j for j in range(wandering + 1, self.sentence_stop(i, 24))
                                 if return_to is not None and j > return_to and self.lemmas[j] == "ποιμήν"), None)
                if shepherd is not None:
                    return "S", "explicit_shepherd_image_resolves_the_flock_comparison", [
                        left, head, wandering, return_to, shepherd]
        if self.lemmas[head] != "ζῷον" or self.lemmas[head - 1] != "ἄλογος" or not self.agrees(head - 1, head):
            return None
        if self.lemmas[head + 1:head + 3] == ["γεννάω", "φυσικός"] and self.agrees(head, head + 1):
            subject = next((j for j in range(max(0, i - 4), i) if self.lemmas[j] == "οὗτος" and self.case(j) == "N"), None)
            future = self.sentence_stop(head, 28)
            destruction = next((j for j in range(head + 2, future) if self.lemmas[j] == "φθείρω"
                                and self.parses[j][3:6] == "I-P"), None)
            if subject is not None and destruction is not None:
                return "S", "overtly_repeated_destruction_confirms_preposed_simile", [
                    subject, head - 1, head, head + 1, destruction]
        elif (i > start and self.lemmas[i - 1] == "φυσικῶς" and self.lemmas[head + 1] == "ἐπίσταμαι"
              and self.parses[head + 1][:6] == "3PMI-P"):
            return "S", "overt_manner_and_predicate_define_animal_comparison", [i - 1, head - 1, head, head + 1]
        return None

    def comparison_of_agreeing_appearance(self, i, start):
        state = i + 1
        if self.lemmas[state] != "σφάζω" or self.parses[state][1:4] != "XPP":
            return None
        if (i >= 2 and self.lemmas[i - 2:i] == ["ἀρνίον", "ἵστημι"]
                and self.agrees(i - 2, state) and self.agrees(i - 1, state) and self.parses[i - 1][3] == "P"
                and self.lemmas[state + 1:state + 3] == ["ἔχω", "κέρας"]):
            return "S", "participle_of_appearance_agrees_with_overt_standing_subject", [
                i - 2, i - 1, state, state + 1, state + 2]
        if self.lemmas[state + 1:state + 3] != ["εἰς", "θάνατος"]:
            return None
        head = next((j for j in range(max(start, i - 8), i) if self.lemmas[j:j + 2] == ["εἷς", "ἐκ"]
                     and self.agrees(j, state)), None)
        if head is not None and self.lemmas[head + 3:head + 4] == ["κεφαλή"]:
            wound = next((j for j in range(state + 3, self.sentence_stop(state + 2, 15))
                          if self.lemmas[j:j + 3] == ["πληγή", "ὁ", "θάνατος"]), None)
            if wound is not None:
                return "S", "participle_of_appearance_agrees_with_one_of_the_heads", [
                    head, head + 3, state, state + 2, wound, wound + 2]
        return None

    def comparison_reprises_two_benchmarks(self, i):
        head = self.comparison_nominal_head(i)
        if head is None or self.lemmas[head] not in {"χόρτος", "ἄνθος", "ἱμάτιον"}:
            return None
        for other in range(max(0, i - 16), min(self.end - 1, i + 16)):
            if other == i or self.lemmas[other] != "ὡς" or self.pos[other] != "C-":
                continue
            peer = self.comparison_nominal_head(other)
            if peer is None:
                continue
            nouns = {self.lemmas[head], self.lemmas[peer]}
            if nouns == {"χόρτος", "ἄνθος"}:
                decision = self.comparison_of_grass_and_flower(i, other, head, peer)
                if decision is not None:
                    return decision
            if nouns == {"ἱμάτιον"}:
                decision = self.comparison_of_garments(other, head, peer)
                if decision is not None:
                    return decision
        return None

    def comparison_of_grass_and_flower(self, i, other, head, peer):
        early, late = sorted((i, other))
        if early < 2 or late < 3 or self.lemmas[early - 2:early + 2] != ["πᾶς", "σάρξ", "ὡς", "χόρτος"]:
            return None
        if self.lemmas[late - 3:late + 3] != ["πᾶς", "δόξα", "αὐτός", "ὡς", "ἄνθος", "χόρτος"]:
            return None
        if all(self.case(j) == "N" for j in (early - 1, late - 2, head, peer)):
            return "S", "parallel_quantified_subjects_take_explicit_nominal_benchmarks", [
                early - 1, late - 2, other, head, peer, late + 2]
        return None

    def comparison_of_garments(self, other, head, peer):
        first, second = sorted((head, peer))
        if (self.lemmas[first + 1:first + 5] != ["παλαιόω", "καί", "ὡσεί", "περιβόλαιον"]
                or self.lemmas[second + 1:second + 3] != ["καί", "ἀλλάσσω"]):
            return None
        rolling = next((j for j in range(first + 5, second) if self.lemmas[j] == "ἑλίσσω"
                        and self.parses[j][3] == "I"), None)
        if rolling is not None and self.parses[first + 1][:6] == self.parses[second + 2][:6] == "3FPI-P":
            return "S", "parallel_predicates_and_repeated_garment_benchmark", [
                other, first, first + 1, first + 4, rolling, second, second + 2]
        return None

    def correction_with_recoverable_scope(self, i):
        if not i or i + 1 >= self.end:
            return None
        earlier = self.preceding_sentence(i, limit=38)
        following = range(i + 1, self.clause_stop(i + 1, 21))
        return (self.correction_between_governed_terms(i, earlier, following)
                or self.correction_between_purposes(i, earlier, following)
                or self.correction_with_polarity_and_repeated_roles(i, following)
                or self.correction_in_parallel_participles(i)
                or self.correction_with_overt_selected_prepositions(i, earlier, following)
                or self.correction_between_agreeing_participial_members(i, earlier, following)
                or self.correction_with_repeated_or_shared_predicate(i, earlier, following)
                or self.correction_with_alternative_arguments(i, earlier, following)
                or self.correction_replaces_explicit_plan_or_intention(i, earlier)
                or self.correction_with_explicit_temporal_limits(i, earlier, following)
                or self.correction_between_contrasted_actions(i, earlier, following)
                or self.correction_with_personal_roles(i, earlier, following)
                or self.correction_after_explicit_denial(i, earlier, following)
                or self.correction_of_copular_possession(i, earlier, following)
                or self.correction_in_expressly_enumerated_contrast(i, earlier)
                or self.correction_with_explicit_complaint_after_praise(i, earlier)
                or self.correction_rejection_repeats_theme_of_reception(i, earlier)
                or self.correction_between_former_and_present_status(i, earlier))

    def correction_replaces_explicit_plan_or_intention(self, i, earlier):
        if i >= 3 and self.lemmas[i - 3:i + 6] == [
            "μή", "σχίζω", "αὐτός", "ἀλλά", "λαγχάνω", "περί", "αὐτός", "τίς", "εἰμί",
        ]:
            if self.parses[i - 2][:6] == self.parses[i + 1][:6] == "1AAS-P" and self.case(i - 1) == "A":
                return "H", "parallel_deliberative_verbs_give_alternative_for_same_object", [
                    i - 3, i - 2, i - 1, i + 1, i + 3, i + 4, i + 5]
        if i >= 6 and self.lemmas[i - 6:i + 5] == [
            "μή", "ὑπερφρονέω", "παρά", "ὅς", "δέω", "φρονέω", "ἀλλά", "φρονέω", "εἰς", "ὁ", "σωφρονέω",
        ]:
            if self.parses[i - 5][3] == self.parses[i + 1][3] == self.parses[i + 4][3] == "N":
                return "H", "repeated_infinitive_supplies_explicit_alternative_to_prohibition", [
                    i - 6, i - 5, i - 2, i - 1, i + 1, i + 4]
        if i >= 5 and self.lemmas[i - 5:i + 6] == [
            "οὐ", "ἐντρέπω", "σύ", "γράφω", "οὗτος", "ἀλλά", "ὡς", "τέκνον", "ἐγώ", "ἀγαπητός", "νουθετέω",
        ]:
            if self.parses[i - 2][:6] == "1PAI-S" and self.agrees(i - 4, i + 5) and self.parses[i + 5][3] == "P":
                return "H", "writing_has_opposed_agreeing_participles_of_intention", [
                    i - 5, i - 4, i - 3, i - 2, i + 2, i + 4, i + 5]
        if i >= 4 and self.lemmas[i - 4:i + 5] == [
            "μή", "βούλομαι", "τις", "ἀπόλλυμι", "ἀλλά", "πᾶς", "εἰς", "μετάνοια", "χωρέω",
        ]:
            if (self.parses[i - 3][3:6] == "PNS" and self.parses[i - 1][3] == self.parses[i + 4][3] == "N"
                    and self.parses[i - 2][4:6] == self.parses[i + 1][4:6] == "AP"):
                return "H", "same_volitional_predicate_governs_contrasted_infinitives_and_subjects", [
                    i - 4, i - 3, i - 2, i - 1, i + 1, i + 3, i + 4]
        if self.lemmas[i + 1:i + 6] == ["ἐπιστρέφω", "νῦν", "ἐπί", "ὁ", "ποιμήν"]:
            flock = next((j for j in earlier if j + 4 < i and self.lemmas[j:j + 5] == ["εἰμί", "γάρ", "ὡς", "πρόβατον", "πλανάω"]
                          and self.parses[j][:6] == "2IAI-P" and self.parses[j + 4][3:6] == "PNP"), None)
            if flock is not None and self.parses[i + 1][:6] == "2API-P" and self.case(i + 5) == "A":
                return "H", "return_to_shepherd_contrasts_with_explicit_former_wandering", [
                    flock, flock + 3, flock + 4, i + 1, i + 2, i + 5]
        return None

    def correction_in_expressly_enumerated_contrast(self, i, earlier):
        if self.lemmas[i + 1:i + 6] == ["ἀπολούομαι", "ἀλλά", "ἁγιάζω", "ἀλλά", "δικαιόω"] and i >= 3:
            if (self.lemmas[i - 3:i] == ["οὗτος", "τις", "εἰμί"] and self.parses[i - 1][:6] == "2IAI-P"
                    and self.parses[i + 1][:6] == "2AMI-P"
                    and self.parses[i + 3][:6] == self.parses[i + 5][:6] == "2API-P"):
                return "H", "opening_contrast_joins_former_state_to_parallel_positive_actions", [
                    i - 3, i - 2, i - 1, i + 1, i + 3, i + 5]
        if (i >= 6 and self.lemmas[i - 6:i] == ["οὐ", "πᾶς", "σάρξ", "ὁ", "αὐτός", "σάρξ"]
                and self.lemmas[i + 1:i + 8] == ["ἄλλος", "μέν", "ἄνθρωπος", "ἄλλος", "δέ", "σάρξ", "κτῆνος"]
                and self.agrees(i - 4, i + 1) and self.agrees(i + 1, i + 6) and self.case(i + 3) == self.case(i + 7) == "G"):
            return "H", "explicit_members_correct_denied_uniformity_of_same_head", [
                i - 6, i - 4, i - 2, i - 1, i + 1, i + 3, i + 4, i + 6, i + 7]
        if self.lemmas[i + 1:i + 7] == ["ἕτερος", "μέν", "ὁ", "ὁ", "ἐπουράνιος", "δόξα"]:
            return self.correction_distinguishes_overtly_paired_subgroups(i, earlier)
        return None

    def correction_distinguishes_overtly_paired_subgroups(self, i, earlier):
        if (self.lemmas[i + 7:i + 12] != ["ἕτερος", "δέ", "ὁ", "ὁ", "ἐπίγειος"]
                or not self.agrees(i + 1, i + 6) or not self.agrees(i + 6, i + 7)):
            return None
        heads = next((j for j in earlier if j + 4 < i and self.lemmas[j:j + 5] == [
            "σῶμα", "ἐπουράνιος", "καί", "σῶμα", "ἐπίγειος",
        ] and self.agrees(j, j + 1) and self.agrees(j + 3, j + 4)), None)
        if heads is not None and self.parses[i + 5][4:6] == self.parses[i + 11][4:6] == "GP":
            return "H", "matching_genitives_distinguish_glories_of_overtly_paired_subgroups", [
                heads, heads + 1, heads + 3, heads + 4, i + 1, i + 5, i + 6, i + 7, i + 11]
        return None

    def correction_rejection_repeats_theme_of_reception(self, i, earlier):
        if (self.lemmas[i + 1:i + 8] != ["ὁ", "φιλοπρωτεύω", "αὐτός", "διοτρέφης", "οὐ", "ἐπιδέχομαι", "ἐγώ"]
                or self.parses[i + 6][:6] != "3PMI-S" or self.lemmas[earlier.start:earlier.start + 4] != [
                    "γράφω", "τις", "ὁ", "ἐκκλησία",
                ]):
            return None
        preceding = self.preceding_sentence(earlier.start, limit=26)
        welcome = next((j for j in preceding if j + 3 < earlier.start and self.lemmas[j:j + 4] == [
            "ὀφείλω", "ὑπολαμβάνω", "ὁ", "τοιοῦτος",
        ] and self.parses[j][:6] == "1PAI-P" and self.parses[j + 1][3] == "N"), None)
        rejection = next((j for j in range(i + 8, min(self.end, i + 39)) if self.lemmas[j:j + 5] == [
            "οὔτε", "αὐτός", "ἐπιδέχομαι", "ὁ", "ἀδελφός",
        ] and self.parses[j + 2][:6] == "3PMI-S" and self.case(j + 4) == "A"), None)
        if welcome is not None and rejection is not None:
            return "H", "written_appeal_contrasted_with_explicit_refusal_of_reception", [
                welcome, welcome + 1, earlier.start, earlier.start + 3, i + 4, i + 5, i + 6, rejection + 2, rejection + 4]
        return None

    def correction_with_alternative_arguments(self, i, earlier, following):
        if self.lemmas[i + 1:i + 3] == ["ὁ", "πνεῦμα"] and self.case(i + 2) == "A":
            return self.correction_replaces_source_of_shared_object(i, earlier)
        if self.lemmas[i + 1:i + 4] == ["ὁ", "οἰκέω", "ἐν"] and self.parses[i + 2][3:6] == "PNS":
            return self.correction_changes_agent_for_same_action(i, earlier, following)
        if self.lemmas[i + 1:i + 4] == ["ὅς", "οὐ", "θέλω"]:
            return self.correction_of_two_explicit_objects_of_will(i, earlier)
        if self.case(i + 1) == "D" and self.lemmas[i + 1] in {"μάρτυς", "πνεῦμα"}:
            return self.correction_changes_recipient_or_instrument(i, earlier, following)
        if self.case(i + 1) == "A" and self.pos[i + 1] in {"A-", "N-", "RA"}:
            return self.correction_replaces_object_of_overt_transitive_verb(i, earlier, following)
        if self.lemmas[i + 1:i + 4] == ["ἐπί", "λυχνία", "τίθημι"]:
            return self.correction_changes_placement_under_repeated_verb(i, earlier)
        if i >= 5 and self.lemmas[i - 5:i + 5] == [
            "λαλέω", "οὐ", "ὡς", "ἄνθρωπος", "ἀρέσκω", "ἀλλά", "θεός", "ὁ", "δοκιμάζω", "ὁ",
        ]:
            if (self.parses[i - 5][:6] == "1PAI-P" and self.parses[i - 1][3:6] == "PNP"
                    and self.case(i - 2) == self.case(i + 1) == "D" and self.agrees(i + 1, i + 3)):
                return "H", "positive_dative_replaces_negated_recipient_of_pleasing", [
                    i - 5, i - 4, i - 3, i - 2, i - 1, i + 1, i + 3]
        if i >= 4 and self.lemmas[i - 4:i + 5] == [
            "ἀπέχω", "οὐκέτι", "ὡς", "δοῦλος", "ἀλλά", "ὑπέρ", "δοῦλος", "ἀδελφός", "ἀγαπητός",
        ]:
            if (self.parses[i - 4][:6] == "2AAS-S" and self.case(i - 1) == "A"
                    and self.agrees(i - 1, i + 2) and self.agrees(i + 2, i + 3) and self.agrees(i + 3, i + 4)):
                return "H", "repeated_role_is_replaced_by_explicit_kinship_description", [
                    i - 4, i - 3, i - 2, i - 1, i + 1, i + 2, i + 3, i + 4]
        if i >= 4 and self.lemmas[i - 4:i + 3] == ["μή", "εἰμί", "ἄνομος", "θεός", "ἀλλά", "ἔννομος", "χριστός"]:
            if (self.parses[i - 3][3:6] == "PNS" and self.agrees(i - 3, i - 2) and self.agrees(i - 2, i + 1)
                    and self.case(i - 1) == self.case(i + 2) == "G"):
                return "H", "contrasted_adjectives_share_participle_and_each_governs_genitive", [
                    i - 4, i - 3, i - 2, i - 1, i + 1, i + 2]
        return None

    def correction_replaces_source_of_shared_object(self, i, earlier):
        if self.lemmas[i + 3:i + 7] != ["ὁ", "ἐκ", "ὁ", "θεός"] or not self.agrees(i + 2, i + 3):
            return None
        denied = next((j for j in earlier if j + 5 < i and self.lemmas[j:j + 6] == [
            "οὐ", "ὁ", "πνεῦμα", "ὁ", "κόσμος", "λαμβάνω",
        ] and self.parses[j + 5][:6] == "1AAI-P" and self.agrees(j + 2, i + 2)), None)
        if denied is not None and self.case(i + 6) == "G":
            return "H", "same_direct_object_head_changes_its_marked_source", [
                denied, denied + 2, denied + 4, denied + 5, i + 2, i + 4, i + 6]
        return None

    def correction_changes_agent_for_same_action(self, i, earlier, following):
        if self.lemmas[i + 3:i + 6] != ["ἐν", "ἐγώ", "ἁμαρτία"] or not self.agrees(i + 1, i + 5):
            return None
        inactive = next((j for j in earlier if j + 3 < i and self.lemmas[j:j + 4] == [
            "οὐκέτι", "ἐγώ", "κατεργάζομαι", "αὐτός",
        ] and self.parses[j + 2][:6] == "1PMI-S" and self.case(j + 3) == "A"), None)
        if inactive is not None and not any(j in self.finite for j in following):
            return "H", "expressed_subject_replaces_speaker_of_same_action", [
                inactive, inactive + 1, inactive + 2, inactive + 3, i + 2, i + 4, i + 5]
        return None

    def correction_of_two_explicit_objects_of_will(self, i, earlier):
        if self.lemmas[i + 4:i + 7] != ["κακός", "οὗτος", "πράσσω"] or self.parses[i + 6][:6] != "1PAI-S":
            return None
        good = next((j for j in earlier if j + 5 < i and self.lemmas[j:j + 6] == [
            "οὐ", "γάρ", "ὅς", "θέλω", "ποιέω", "ἀγαθός",
        ] and self.parses[j + 3][:6] == self.parses[i + 3][:6] == "1PAI-S" and self.agrees(j + 5, i + 4)), None)
        if good is not None and self.parses[good + 4][:6] == "1PAI-S":
            return "H", "repeated_relative_and_willing_oppose_good_and_bad_actions", [
                good, good + 3, good + 4, good + 5, i + 2, i + 3, i + 4, i + 6]
        return None

    def correction_changes_recipient_or_instrument(self, i, earlier, following):
        prior = next((j for j in earlier if j + 1 < i and self.lemmas[j] in NEGATION
                      and self.case(j + 1) == "D"), None)
        if prior is None or any(j in self.finite for j in following):
            return None
        if self.lemmas[i + 1:i + 4] == ["μάρτυς", "ὁ", "προχειροτονέω"]:
            earlier_action = self.preceding_sentence(earlier.start, limit=24)
            if (self.lemmas[prior + 1:i] == ["πᾶς", "ὁ", "λαός"] and self.agrees(prior + 1, prior + 3)
                    and self.agrees(i + 1, i + 3) and self.parses[i + 3][3] == "P"):
                visible = next((j for j in range(earlier_action.start, prior) if self.lemmas[j:j + 2] == ["ἐμφανής", "γίνομαι"]
                                and self.parses[j + 1][3] == "N"), None)
                if visible is not None:
                    return "H", "marked_recipient_is_replaced_by_restricted_witnesses", [
                        visible, visible + 1, prior, prior + 3, i + 1, i + 3]
        if (self.lemmas[i + 1:i + 4] == ["πνεῦμα", "θεός", "ζάω"] and self.agrees(i + 2, i + 3)
                and self.lemmas[prior + 1:i] == ["μέλαν"]):
            writing = next((j for j in earlier if j < prior and self.lemmas[j] == "ἐγγράφω" and self.parses[j][1:4] == "XPP"), None)
            if writing is not None:
                return "H", "same_participle_governs_two_contrasted_instruments", [
                    writing, prior, prior + 1, i + 1, i + 2, i + 3]
        return None

    def correction_replaces_object_of_overt_transitive_verb(self, i, earlier, following):
        if any(j in self.finite and not (self.lemmas[j - 1:j + 1] == ["εἰ", "τυγχάνω"]
                                        and self.parses[j][3] == "O") for j in following):
            return None
        selector = next((j for j in reversed(earlier) if self.lemmas[j] in {"γινώσκω", "κηρύσσω", "σπείρω"}
                         and self.parses[j][3] == "I"), None)
        if selector is None:
            return None
        right = next((member for member in self.right_members(i + 1)
                      if member[0] is None and self.case(member[2]) == "A"), None)
        if right is None:
            return None
        negative = next((j for j in reversed(earlier) if j + 1 < i and self.lemmas[j] in NEGATION), None)
        if negative is None:
            return None
        first = negative + (2 if self.lemmas[negative + 1] == "γάρ" else 1)
        if self.pos[first] == "RA":
            first += 1
        if first >= i or self.case(first) != "A" or self.pos[first] not in {"N-", "RP"}:
            return None
        if any(self.pos[j] in {"P-", "C-", "RR"} for j in range(first + 1, i)):
            return None
        head = right[2]
        if self.lemmas[first] != self.lemmas[head] and (selector == i - 1 or selector == negative - 1):
            return "H", "shared_transitive_predicate_selects_contrasted_accusatives", [
                selector, negative, first, *right[3]]
        return None

    def correction_changes_placement_under_repeated_verb(self, i, earlier):
        placement = next((j for j in earlier if j + 2 < i and self.lemmas[j:j + 3] == ["ὑποκάτω", "κλίνη", "τίθημι"]
                          and self.parses[j + 2][:6] == self.parses[i + 3][:6] == "3PAI-S"), None)
        prohibition = next((j for j in earlier if placement is not None and j < placement and self.lemmas[j] == "οὐδείς"
                            and self.case(j) == "N"), None)
        if prohibition is not None and self.case(placement + 1) == self.case(i + 2) == "G":
            return "H", "repeated_placement_verb_opposes_two_explicit_locations", [
                prohibition, placement, placement + 1, placement + 2, i + 1, i + 2, i + 3]
        return None

    def correction_with_repeated_or_shared_predicate(self, i, earlier, following):
        if self.lemmas[i + 1:i + 3] == ["ὅτι", "οἶδα"] and self.parses[i + 2][:6] == "2XAI-P":
            denied = next((j for j in earlier if self.lemmas[j:j + 5] == ["ὅτι", "οὐ", "οἶδα", "ὁ", "ἀλήθεια"]
                           and self.parses[j + 2][:6] == self.parses[i + 2][:6] and j + 4 < i), None)
            if denied is not None and self.lemmas[i + 3:i + 4] == ["αὐτός"] and self.agrees(denied + 4, i + 3):
                return "H", "matched_content_clauses_reverse_polarity_with_same_object", [
                    denied, denied + 1, denied + 2, denied + 4, i + 1, i + 2, i + 3]
        if (i >= 3 and self.lemmas[i - 3] in NEGATION and self.lemmas[i - 2:i] in (["ἐγώ", "δέχομαι"], ["ἐγώ", "πιστεύω"])
                and self.parses[i - 1][:6] in {"3PMI-S", "3PAI-S"} and self.case(i - 2) == "A"
                and self.pos[i + 1] == "RA" and self.case(i + 1) == "A"):
            return self.correction_replaces_object_with_sender(i, following)
        if self.pos[i + 1:i + 3] == ["RA", "V-"] and self.agrees(i + 1, i + 2):
            corrects = i + 2
            if self.lemmas[corrects] == "ποιέω" and self.parses[corrects][3:6] == "PNS":
                return self.correction_of_agent_with_elliptical_predicate(i, earlier, corrects)
        if (self.lemmas[i + 1] in {"ἕνεκα", "ἕνεκεν"}
                and self.pos[i + 2:i + 4] == ["RA", "V-"] and self.parses[i + 3][3] == "N"):
            return self.correction_replaces_two_excluded_motives(i, earlier)
        return None

    def correction_replaces_object_with_sender(self, i, following):
        sender = i + 2
        if (sender + 1 < following.stop and self.lemmas[sender] in {"πέμπω", "ἀποστέλλω"}
                and self.parses[sender][3:6] == "PAS" and self.agrees(i + 1, sender)
                and self.lemmas[sender + 1] == "ἐγώ" and self.case(sender + 1) == "A"):
            return "H", "articular_sender_replaces_marked_direct_object", [
                i - 3, i - 2, i - 1, i + 1, sender, sender + 1]
        return None

    def correction_of_agent_with_elliptical_predicate(self, i, earlier, corrects):
        # The two vocatives can form a quoted address inside the negative subject.
        previous = (self.preceding_sentence(earlier.start, limit=12)
                    if self.lemmas[earlier.start:earlier.start + 2] == ["κύριος", "κύριος"]
                    and all(self.case(j) == "V" for j in range(earlier.start, earlier.start + 2)) else earlier)
        prior = next((j for j in range(previous.start, i - 3) if self.lemmas[j:j + 4] == ["οὐ", "πᾶς", "ὁ", "λέγω"]
                      and self.agrees(j + 2, j + 3) and self.agrees(j + 3, corrects)), None)
        entry = next((j for j in earlier if prior is not None and j > prior + 3 and self.lemmas[j] == "εἰσέρχομαι"
                      and self.parses[j][:6] == "3FMI-S"), None)
        if entry is not None and self.lemmas[corrects + 1:corrects + 3] == ["ὁ", "θέλημα"]:
            return "H", "elliptical_positive_agent_shares_overt_verb_of_entry", [
                prior, prior + 3, entry, corrects, corrects + 2]
        return None

    def correction_replaces_two_excluded_motives(self, i, earlier):
        excluded = [j for j in earlier if j + 3 < i and self.lemmas[j] in NEGATION | {"οὐδέ"}
                    and self.lemmas[j + 1] in {"ἕνεκα", "ἕνεκεν"} and self.lemmas[j + 2:j + 4] == ["ὁ", "ἀδικέω"]
                    and self.parses[j + 3][3:5] == "PG" and self.agrees(j + 2, j + 3)]
        if ({self.parses[j + 3][2] for j in excluded} == {"A", "P"}
                and self.lemmas[i + 3] == "φανερόω" and self.case(i + 2) == "G"):
            return "H", "repeated_preposition_introduces_positive_motive_after_two_exclusions", [
                *(j + offset for j in excluded for offset in (0, 1, 3)), i + 1, i + 2, i + 3]
        return None

    def correction_with_explicit_temporal_limits(self, i, earlier, following):
        if self.lemmas[i + 1:i + 2] == ["οὔπω"] or self.lemmas[i + 1:i + 3] == ["οὐ", "εὐθέως"]:
            needed = next((j for j in earlier if self.lemmas[j] == "δέω" and self.parses[j][:6] == "3PAI-S"
                           and greek_key(self.sources[j]["word"]) == "δεῖ"), None)
            events = next((j for j in earlier if needed is not None and j > needed and self.lemmas[j] == "γίνομαι"
                           and self.parses[j][3] == "N"), None)
            ending = next((j for j in following if self.lemmas[j] == "τέλος" and self.case(j) == "N"
                           and self.pos[j - 1] == "RA" and self.agrees(j - 1, j)), None)
            if events is not None and ending is not None:
                return "H", "contrast_distinguishes_required_events_from_the_end", [
                    needed, events, i + 1, ending]
        if self.lemmas[i + 1:i + 4] == ["εἰμί", "ἔτι", "ἐν"] and self.parses[i + 1][:6] == "3IAI-S":
            not_yet = next((j for j in earlier if j + 2 < i and self.lemmas[j:j + 3] == ["οὔπω", "δέ", "ἔρχομαι"]
                            and self.parses[j + 2][:6] == "3YAI-S"), None)
            village = next((j for j in earlier if not_yet is not None and j > not_yet
                            and self.lemmas[j:j + 3] == ["εἰς", "ὁ", "κώμη"]), None)
            if village is not None and self.lemmas[i + 4:i + 7] == ["ὁ", "τόπος", "ὅπου"]:
                return "H", "not_yet_at_destination_contrasts_with_still_at_named_place", [
                    not_yet, not_yet + 2, village, village + 2, i + 1, i + 2, i + 3, i + 5, i + 6]
        return None

    def correction_between_contrasted_actions(self, i, earlier, following):
        if self.lemmas[i + 1:i + 4] == ["ὡς", "ἐν", "κρυπτός"] and i >= 3:
            ascended = next((j for j in earlier if self.lemmas[j] == "ἀναβαίνω"
                             and self.parses[j][:6] == "3AAI-S"), None)
            if ascended is not None and self.lemmas[i - 2:i] == ["οὐ", "φανερῶς"] and self.case(i + 3) == "D":
                return "H", "negative_manner_replaced_by_explicit_contrast_of_visibility", [
                    ascended, i - 2, i - 1, i + 1, i + 2, i + 3]
        if "γαμίζω" in self.lemmas[earlier.start:i] and "οὔτε" in self.lemmas[earlier.start:i]:
            return self.correction_contrasts_resurrection_predicates(i, earlier, following)
        if self.lemmas[i + 1:i + 5] == ["ὁ", "πνεῦμα", "ὁ", "ἅγιος"]:
            return self.correction_replaces_subject_of_speaking(i, earlier)
        return None

    def correction_contrasts_resurrection_predicates(self, i, earlier, following):
        rejected = next((j for j in earlier if j + 3 < i and self.lemmas[j:j + 4] == [
            "οὔτε", "γαμέω", "οὔτε", "γαμίζω",
        ] and self.parses[j + 1][:6] == "3PAI-P" and self.parses[j + 3][3:6] == "I-P"), None)
        likeness = next((j for j in following if self.lemmas[j:j + 2] == ["ὡς", "ἄγγελος"]
                         and self.case(j + 1) == "N" and j <= i + 2), None)
        copula = next((j for j in following if self.lemmas[j] == "εἰμί" and self.parses[j][:6] == "3PAI-P"), None)
        if rejected is not None and likeness is not None and copula is not None:
            return "H", "two_negated_predicates_contrast_with_explicit_copular_benchmark", [
                rejected, rejected + 1, rejected + 2, rejected + 3, likeness, likeness + 1, copula]
        return None

    def correction_replaces_subject_of_speaking(self, i, earlier):
        denied = next((j for j in earlier if j + 5 < i and self.lemmas[j:j + 6] == [
            "οὐ", "γάρ", "εἰμί", "σύ", "ὁ", "λαλέω",
        ] and self.parses[j + 2][:6] == "2PAI-P" and self.parses[j + 5][3:6] == "PNP"
                       and self.agrees(j + 4, j + 5)), None)
        if denied is not None and self.case(i + 2) == "N" and self.agrees(i + 2, i + 4):
            return "H", "overt_nominative_replaces_denied_speaker_under_shared_predicate", [
                denied, denied + 2, denied + 3, denied + 5, i + 2, i + 4]
        return None

    def correction_with_explicit_complaint_after_praise(self, i, earlier):
        if (self.lemmas[i + 1:i + 4] != ["ἔχω", "κατά", "σύ"]
                or self.parses[i + 1][:6] != "1PAI-S" or self.case(i + 3) != "G"
                or not consecutive_sentence(self.rows[i - 1])):
            return None
        content = i + 5 if self.lemmas[i + 4:i + 5] == ["ὀλίγος"] else i + 4
        if self.lemmas[content:content + 1] != ["ὅτι"]:
            return None
        rebuke = next((j for j in range(content + 1, self.sentence_stop(content, 19))
                       if self.lemmas[j] in {"ἀφίημι", "ἔχω"} and self.parses[j][0] == "2" and self.parses[j][3:6] == "I-S"), None)
        praise = next((j for j in earlier if j + 1 < i and self.lemmas[j:j + 2] == ["ὑπομονή", "ἔχω"]
                       and self.parses[j + 1][:6] == "2PAI-S"), None)
        if praise is None:
            praise = next((j for j in earlier if j + 3 < i and self.lemmas[j:j + 4] == ["οὐ", "ἀρνέομαι", "ὁ", "πίστις"]
                           and self.parses[j + 1][:6] == "2AMI-S"), None)
        if praise is None:
            praise = next((j for j in earlier if j + 3 < i and self.lemmas[j:j + 4] == ["ἔργον", "σύ", "ὁ", "ἔσχατος"]
                           and self.lemmas[j + 4:j + 5] == ["πολύς"] and self.agrees(j, j + 4)), None)
        if praise is not None and rebuke is not None:
            return "H", "explicit_complaint_qualifies_preceding_praise_to_same_addressee", [
                praise, praise + 1, i + 1, i + 2, i + 3, content, rebuke]
        return None

    def correction_between_governed_terms(self, i, earlier, following):
        heads = {"N-", "A-", "RP"}
        before = next((j for j in reversed(earlier) if j in self.finite), None)
        if before is not None and before > earlier.start + 1 and before == i - 1:
            first, second = before - 1, i + 1
            if (self.lemmas[first - 1] in NEGATION and self.pos[first] in heads and self.pos[second] in heads
                    and self.case(first) == self.case(second) == "D"
                    and self.lemmas[first] != self.lemmas[second]
                    and self.lemmas[before] in {"λαλέω", "λέγω", "ἀρέσκω", "ὑπακούω"}):
                return "H", "same_predicate_governs_opposed_indirect_objects", [first - 1, first, before, second]
        if self.pos[i + 1] == "RA" and self.case(i + 1) == "A":
            return self.correction_between_articular_objects(i, earlier, following, before)
        if self.pos[i + 1] == "V-" and self.parses[i + 1][3] == "N":
            return self.correction_between_selected_infinitives(i, earlier)
        return None

    def correction_with_overt_selected_prepositions(self, i, earlier, following):
        positive = i + 1
        if self.lemmas[positive:positive + 1] == ["ὡς"]:
            positive += 1
        if positive not in following or self.pos[positive] != "P-":
            return None
        second = self.prepositional_complement(positive, following.stop)
        if second is None:
            return None
        negative = next((j for j in reversed(earlier) if self.lemmas[j] in NEGATION | {"μηδέ", "οὐδέ"}), None)
        if negative is None or "ἀλλά" in self.lemmas[negative + 1:i]:
            return None
        first_prep = next((j for j in range(negative + 1, i) if self.pos[j] == "P-"), None)
        if first_prep is None:
            return None
        if any(self.pos[j] in {"RR", "RI"} or self.lemmas[j] in SUBORDINATE_MARKERS | {"εἰ"}
               for j in range(negative + 1, i) if j != first_prep):
            return None
        first = self.prepositional_complement(first_prep, i)
        if first is None or second == positive + 1 and self.pos[second] == "V-":
            return None
        verb = next((j for j in self.finite if negative < j < i), None)
        root = self.lemmas[first_prep], self.lemmas[positive]
        if (root[0] == root[1] and self.case(first) == self.case(second)
                and not any(is_finite(self.parses[j]) for j in following)
                and all(self.lemmas[j] in {"γάρ", "δέ", "ποτέ", "ὡς"} or self.pos[j] != "C-"
                        for j in range(negative + 1, first_prep))
                and not any(self.pos[j] == "P-" for j in range(first_prep + 1, i))):
            if self.lemmas[first] != self.lemmas[second]:
                return "H", "parallel_prepositional_terms_oppose_their_marked_sources_or_means", [
                    negative, *([] if verb is None else [verb]), first_prep, first, positive, second]
            return self.correction_with_repeated_prepositional_head(i, negative, first, second, verb)
        if (root == ("κατά", "ὑπέρ") and self.lemmas[first] == self.lemmas[second]
                and self.case(first) == self.case(second) == "G" and verb is not None
                and self.lemmas[verb] == "δύναμαι" and self.lemmas[first] == "ἀλήθεια"):
            return "H", "opposed_prepositions_repeat_same_complement", [
                negative, verb, first_prep, first, positive, second]
        return None

    def correction_with_repeated_prepositional_head(self, i, negative, first, second, verb):
        if (first + 1 >= i or second + 1 >= self.end or self.case(first + 1) != self.case(second + 1)
                or self.lemmas[first + 1] == self.lemmas[second + 1]
                or self.pos[first + 1] != self.pos[second + 1] or self.pos[first + 1] not in {"N-", "A-"}):
            return None
        if self.case(first + 1) == "G" or self.agrees(first, first + 1) and self.agrees(second, second + 1):
            return "H", "shared_prepositional_head_with_opposed_nominal_dependents", [
                negative, *([] if verb is None else [verb]), first, first + 1, second, second + 1]
        return None

    def correction_between_agreeing_participial_members(self, i, earlier, following):
        if not following or self.lemmas[i + 1] in NEGATION:
            return None
        second = next((j for j in following if self.pos[j] == "V-" and self.parses[j][3] == "P"), None)
        if second is None or any(j in self.finite or self.pos[j] in {"RR", "RI", "C-"} for j in range(i + 1, second)):
            return None
        first = next((j for j in reversed(earlier) if self.parses[j][3] == "P" and self.agrees(j, second)), None)
        if first is None or self.lemmas[first] == self.lemmas[second]:
            return None
        negative = next((j for j in range(max(earlier.start, first - 4), first)
                         if self.lemmas[j] in {"μή", "μηδέ", "οὐ", "οὐδέ"}), None)
        if negative is None or any(self.pos[j] in {"RR", "RI", "C-"} or j in self.finite
                                   for j in range(negative + 1, i)):
            return None
        if self.pos[negative - 1] == "RA" and negative > earlier.start and self.agrees(negative - 1, first):
            return "H", "same_article_governs_both_opposed_participial_members", [
                negative - 1, negative, first, second]
        if (self.case(first) in {"A", "N"} and second - i <= 5
                and any(self.case(j) in {"A", "D"} for j in range(first + 1, i))
                and (self.sources[i - 1]["text"].translate(APPARATUS_MARKS).endswith(",")
                     or any(self.case(j) in {"A", "D"} for j in range(i + 1, second)))):
            return "H", "negative_participial_member_replaced_under_same_agreement", [
                negative, first, second]
        return None

    def correction_between_articular_objects(self, i, earlier, following, verb):
        if verb is None or not any(self.lemmas[j] in NEGATION for j in range(earlier.start, verb)):
            return None
        after = i + 1
        if self.parses[after][4:7] == "APN" and self.lemmas[verb] == "φρονέω":
            first = verb + 1
            if (i == first + 3 and following.stop == after + 3
                    and self.pos[first:i] == self.pos[after:following.stop] == ["RA", "RA", "N-"]
                    and self.agrees(first, after) and self.case(first + 1) == self.case(after + 1) == "G"
                    and self.agrees(first + 1, first + 2) and self.agrees(after + 1, after + 2)
                    and self.lemmas[first + 2] != self.lemmas[after + 2]):
                return "H", "negated_thought_replaced_by_parallel_articular_possessor", [
                    verb, first, first + 2, after, after + 2]
        if (verb + 2 < i and after + 2 < following.stop and self.pos[verb + 1:verb + 3] == ["RA", "N-"]
                and self.pos[after + 1] == "N-" and self.lemmas[verb + 2] == self.lemmas[after + 1]
                and self.agrees(verb + 1, verb + 2) and self.agrees(verb + 2, after)
                and self.agrees(after, after + 1)):
            modifier = i - 1
            new_owner = after + 2
            if (self.pos[modifier] == "A-" and self.agrees(modifier, verb + 2)
                    and self.pos[new_owner] == "RA" and self.case(new_owner) == "G"
                    and self.lemmas[verb] in {"ποιέω", "ζητέω", "τηρέω"}):
                return "H", "same_object_with_corrected_possessor", [
                    verb, verb + 2, modifier, after + 1, new_owner]
        return None

    def correction_between_selected_infinitives(self, i, earlier):
        proposed = i + 1
        matrix = next((j for j in reversed(earlier) if j in self.finite and
                       self.lemmas[j] in {"ἀποστέλλω", "δεῖ", "ἐπιτρέπω", "παραγγέλλω"}), None)
        if matrix is None:
            return None
        if self.lemmas[matrix - 1] in NEGATION | {"οὐδέ", "μηδέ"} and matrix > earlier.start:
            negative = matrix - 1
        elif matrix > earlier.start + 1 and self.lemmas[matrix - 2:matrix] in (["οὐ", "γάρ"], ["μή", "γάρ"]):
            negative = matrix - 2
        else:
            return None
        denied = next((j for j in reversed(range(matrix + 1, i)) if self.parses[j][3] == "N"), None)
        if (denied is not None and self.lemmas[denied] != self.lemmas[proposed]
                and not any(j in self.finite or self.pos[j] in {"RR", "RI"} or self.lemmas[j] in SUBORDINATE_MARKERS
                            for j in range(matrix + 1, i))):
            if self.lemmas[matrix] == "ἐπιτρέπω" and self.lemmas[denied - 1] == "οὐδέ":
                return "H", "positive_infinitival_alternative_follows_prohibition", [
                    negative, matrix, denied - 1, denied, proposed]
            return "H", "overt_selector_takes_negative_and_replacement_infinitives", [negative, matrix, denied, proposed]
        return None

    def correction_between_purposes(self, i, earlier, following):
        proposed = next((j for j in following if self.parses[j][3] == "S" and j in self.finite), None)
        if proposed is None or any(j in self.finite or self.pos[j] in {"C-", "RR", "RI"}
                                   for j in range(i + 1, proposed)):
            return None
        denied = next((j for j in reversed(earlier) if j in self.finite and self.parses[j][3] == "S"), None)
        if denied is None or denied <= earlier.start or self.lemmas[denied - 1] != "μή":
            return None
        if (self.parses[denied][0] != self.parses[proposed][0]
                or self.parses[denied][5] != self.parses[proposed][5]
                or any(j in self.finite or self.pos[j] in {"C-", "RI"} for j in range(denied + 1, i))):
            return None
        purpose = next((j for j in reversed(range(earlier.start, denied - 1)) if self.lemmas[j] == "ἵνα"), None)
        if purpose is None or any(j in self.finite and self.pos[j - 1] != "RR" for j in range(purpose + 1, denied)):
            return None
        return "H", "same_purpose_frame_contains_negated_and_replacement_actions", [
            purpose, denied - 1, denied, proposed]

    def correction_with_polarity_and_repeated_roles(self, i, following):
        if (i >= 6 and self.pos[i - 5:i] == ["D-", "RP", "RA", "N-", "V-"]
                and self.pos[i + 1:i + 4] == ["RA", "N-", "RP"] and self.lemmas[i - 5] in NEGATION
                and self.agrees(i - 3, i - 2) and self.agrees(i + 1, i + 2)
                and self.lemmas[i - 2] == self.lemmas[i + 2]
                and self.lemmas[i - 4] == self.lemmas[i + 3]
                and self.case(i - 4) == self.case(i + 2) == "N"
                and self.case(i - 2) == self.case(i + 3) == "A" and self.parses[i - 1][3] == "I"):
            return "H", "overt_subject_and_object_reverse_under_same_predicate", [
                i - 5, i - 4, i - 2, i - 1, i + 2, i + 3]
        first, second = i - 1, i + 1
        if (i >= 3 and self.pos[first] == self.pos[second] == "A-" and self.agrees(first, second)
                and self.case(first) == "N" and self.lemmas[first] != self.lemmas[second]
                and self.lemmas[i - 3] in NEGATION and self.lemmas[i - 2] in {"εἰμί", "γίνομαι"}
                and self.parses[i - 2][3] in {"D", "I"} and following.stop == second + 1):
            return "H", "negated_copular_adjective_replaced_by_agreeing_adjective", [i - 3, i - 2, first, second]
        return None

    def correction_in_parallel_participles(self, i):
        if i < 1 or i + 2 >= self.end:
            return None
        if (self.lemmas[i + 1] in NEGATION and self.parses[i - 1][3:6] == self.parses[i + 2][3:6] == "PNP"
                and self.agrees(i - 1, i + 2)):
            pairs = []
            for peer in (i - 4, i + 4):
                if (0 < peer < self.end - 2 and self.lemmas[peer] == "ἀλλά" and self.lemmas[peer + 1] in NEGATION
                        and self.parses[peer - 1][3:6] == self.parses[peer + 2][3:6] == "PNP"
                        and self.agrees(i - 1, peer - 1) and self.agrees(i - 1, peer + 2)
                        and not any(consecutive_sentence(self.rows[j]) for j in range(min(i, peer), max(i, peer)))):
                    pairs.extend([peer - 1, peer, peer + 1, peer + 2])
            if pairs:
                return "H", "parallel_series_denies_the_outcome_of_each_participle", [i - 1, i + 1, i + 2, *pairs]
        if (i >= 3 and self.lemmas[i - 3] in NEGATION and self.parses[i - 2][3] == "P"
                and self.case(i - 2) == "N"):
            right = i + 1
            if self.pos[right] == "D-":
                right += 1
            if (right < self.end and self.parses[right][3] == "P" and self.agrees(i - 2, right)
                    and self.lemmas[i - 2] in {"λαμβάνω", "ἐγκαταλείπω", "τηρέω"}
                    and self.lemmas[right] in {"ὁράω", "παρακαλέω", "ἀπολείπω"}):
                return "H", "affirmative_participle_replaces_negative_with_agreement", [i - 3, i - 2, right]
        return None

    def correction_with_personal_roles(self, i, earlier, following):
        negative = next((j for j in reversed(earlier) if self.lemmas[j] in NEGATION), None)
        if negative is None or "ἀλλά" in self.lemmas[negative + 1:i]:
            return None
        if (self.pos[i + 1:i + 3] == ["N-", "P-"] and self.case(i + 1) == "N"
                and self.lemmas[i + 2] in {"ἐκ", "διά"}):
            return self.correction_with_reciprocal_source(i, negative, following.stop)
        if (self.pos[i + 1:i + 3] == ["RA", "N-"] and self.case(i + 2) == "N"
                and self.agrees(i + 1, i + 2)):
            return self.correction_with_reciprocal_beneficiary(i, negative, following.stop)
        return None

    def correction_with_reciprocal_source(self, i, negative, stop):
        first, prep = i + 1, i + 2
        complement = self.prepositional_complement(prep, stop)
        if complement is None or self.pos[complement] != "N-":
            return None
        previous = next((j for j in range(negative + 1, i - 1) if self.pos[j] == "N-" and self.case(j) == "N"
                         and self.lemmas[j] == self.lemmas[complement] and self.lemmas[j + 1] == self.lemmas[prep]), None)
        if previous is None:
            return None
        former = self.prepositional_complement(previous + 1, i)
        verb = next((j for j in self.finite if negative < j < previous and self.lemmas[j] in {"εἰμί", "κτίζω", "γίνομαι"}), None)
        if former is not None and verb is not None and self.lemmas[former] == self.lemmas[first]:
            return "H", "subject_and_prepositional_complement_reverse_under_same_predicate", [
                negative, verb, previous, previous + 1, former, first, prep, complement]
        return None

    def correction_with_reciprocal_beneficiary(self, i, negative, stop):
        first = i + 2
        if self.pos[first + 1:first + 3] != ["RA", "N-"] or first + 2 >= stop or self.case(first + 2) != "D":
            return None
        if not self.agrees(first + 1, first + 2):
            return None
        former_subject = next((j for j in range(negative + 1, i - 3)
                               if self.pos[j] == "N-" and self.case(j) == "N"
                               and self.lemmas[j] == self.lemmas[first + 2]), None)
        if former_subject is None:
            return None
        beneficiary = next((j for j in range(former_subject + 1, i) if self.pos[j] == "N-" and self.case(j) == "D"
                            and self.lemmas[j] == self.lemmas[first] and self.pos[j - 1] == "RA"), None)
        verb = next((j for j in range(former_subject + 1, i) if self.lemmas[j] == "θησαυρίζω"
                     and self.parses[j][3] == "N"), None)
        if beneficiary is not None and verb is not None and "ὀφείλω" in self.lemmas[negative + 1:former_subject]:
            return "H", "subject_and_beneficiary_reverse_under_same_predicate", [
                negative, former_subject, beneficiary, verb, first, first + 2]
        return None

    def correction_after_explicit_denial(self, i, earlier, following):
        denial = i - 1
        if self.lemmas[denial] == "οὐχί":
            return self.correction_in_short_reply(i, denial, earlier, following)
        if (i >= 4 and self.lemmas[i - 3:i] == ["οὐχί", "λέγω", "σύ"]
                and self.lemmas[i + 1:i + 3] == ["ἤ", "διαμερισμός"] and self.case(i + 2) == "A"
                and self.parses[i - 2][:6] == "1PAI-S"):
            question = self.preceding_sentence(earlier.start, limit=25)
            offered_peace = next((j for j in range(question.start, i - 3) if self.lemmas[j:j + 3] == [
                "εἰρήνη", "παραγίνομαι", "δίδωμι",
            ] and self.case(j) == "A" and self.parses[j + 2][3] == "N"), None)
            if offered_peace is not None:
                return "H", "exception_after_answer_replaces_object_of_shared_infinitive", [
                    offered_peace, offered_peace + 2, i - 3, i - 2, i + 1, i + 2]
        return None

    def correction_in_short_reply(self, i, denial, earlier, following):
        verb = next((j for j in following if j in self.finite and self.parses[j][3] == "I"), None)
        if verb is None:
            return None
        history = self.preceding_sentence(earlier.start, limit=22) if earlier else range(0)
        span = range(history.start if history else earlier.start, denial)
        if self.lemmas[verb] == "καλέω" and self.parses[verb][:6] == "3FPI-S" and verb + 1 < following.stop:
            named = verb + 1
            proposal = next((j for j in reversed(span) if self.lemmas[j] == "καλέω" and self.parses[j][:6] == "3IAI-P"
                             and j + 1 < denial and self.case(j + 1) == "A"), None)
            if (proposal is not None and self.pos[named] == "N-" and self.case(named) == "N"
                    and self.sources[named]["lemma"][:1].isupper()
                    and self.lemmas[named] != self.lemmas[proposal + 1]):
                return "H", "reply_replaces_proposed_name", [proposal, proposal + 1, denial, verb, named]
        if self.lemmas[i + 1:i + 4] == ["ὅμοιος", "αὐτός", "εἰμί"] and self.case(i + 2) == "D":
            prior = next((j for j in reversed(span) if self.lemmas[j:j + 2] == ["οὗτος", "εἰμί"]
                          and self.parses[j][4:6] == "NS" and self.parses[j + 1][:6] == "3PAI-S"), None)
            if prior is not None:
                return "H", "reply_replaces_asserted_identity_with_likeness", [prior, prior + 1, denial, i + 1, i + 2, i + 3]
        return None

    def correction_of_copular_possession(self, i, earlier, following):
        if (i < 4 or self.pos[i + 1] != "RA" or self.case(i + 1) != "G"
                or self.lemmas[i - 3:i - 1] != ["οὐ", "εἰμί"]
                or self.pos[i - 1] != "A-" or self.lemmas[i - 1] not in {"ἐμός", "σός", "ἡμέτερος", "ὑμέτερος"}
                or self.parses[i - 2][:6] != "3PAI-S"):
            return None
        old = i - 1
        source = next((j for j in range(i + 2, following.stop) if self.parses[j][3:5] == "PG"
                       and self.lemmas[j] in {"πέμπω", "ἀποστέλλω"} and self.agrees(i + 1, j)), None)
        if source is not None and self.lemmas[source + 1:source + 2] == ["ἐγώ"] and self.case(source + 1) == "A":
            subject = next((j for j in earlier if j < i - 3 and self.pos[j] == "N-"
                            and self.agrees(j, old) and self.lemmas[j] in {"διδαχή", "λόγος"}), None)
            if subject is not None:
                return "H", "possessive_predicate_replaced_by_articular_genitive", [
                    subject, i - 3, i - 2, old, source, source + 1]
        return None

    def correction_between_former_and_present_status(self, i, earlier):
        if (self.lemmas[i + 1:i + 3] != ["τότε", "μέν"] or not earlier
                or not consecutive_sentence(self.rows[i - 1])):
            return None
        former = next((j for j in range(i + 3, self.sentence_stop(i, 17))
                       if self.lemmas[j] == "δουλεύω" and self.parses[j][:6] in {"2AAI-P", "2IAI-P"}), None)
        if former is None:
            return None
        history = range(max(0, earlier.start - 18), i)
        preceding = next((j for j in history if self.lemmas[j:j + 5] == ["οὐκέτι", "εἰμί", "δοῦλος", "ἀλλά", "υἱός"]
                          and self.parses[j + 1][:6] == "2PAI-S"), None)
        present = next((j for j in range(former + 1, min(self.end, former + 22))
                        if self.lemmas[j:j + 3] == ["νῦν", "δέ", "γινώσκω"]
                        and self.parses[j + 2][3:6] == "PNP"), None)
        if preceding is not None and present is not None:
            return "H", "former_service_contrasts_with_explicit_present_sonship", [
                preceding, preceding + 2, preceding + 4, i + 1, former, present, present + 2]
        return None

    def support_with_recoverable_scope(self, i, start):
        if not start or not start < i <= start + 5:
            return None
        earlier = self.preceding_sentence(start, limit=40)
        current = range(start, self.sentence_stop(i, 28))
        return (self.support_from_occupation_or_possessions(i, start, earlier)
                or self.support_from_perception_and_explained_action(i, start, earlier, current)
                or self.support_from_lexically_repeated_example(i, start, earlier, current)
                or self.support_confirmed_by_explicit_restatement(i, start, earlier, current)
                or self.support_from_overtly_paired_outcomes(i, start, earlier, current)
                or self.support_from_repeated_scope_under_speech(i, start, earlier, current)
                or self.support_from_overt_circumstance(i, start, earlier, current)
                or self.support_from_quoted_assertion_or_command(i, start, earlier, current)
                or self.support_from_specific_grounds(i, start, earlier, current)
                or self.support_from_explicitly_repeated_terms(i, start, earlier)
                or self.support_in_action_or_crowd_report(i, start, earlier, current)
                or self.support_in_inner_question_or_repeated_testimony(i, start, earlier, current)
                or self.support_in_repeated_law_and_sin_contrast(i, start, earlier)
                or self.support_with_two_levels_of_explanation(i, start, earlier, current))

    def support_in_inner_question_or_repeated_testimony(self, i, start, earlier, current):
        if i != start + 1 or self.pos[start] != "RA":
            return None
        if self.lemmas[i + 1:i + 5] == ["βούλημα", "αὐτός", "τίς", "ἀνθίστημι"] and self.agrees(start, i + 1):
            if (start >= 4 and self.lemmas[start - 4:start] == ["τίς", "οὖν", "ἔτι", "μέμφομαι"]
                    and self.parses[start - 1][:6] == "3PMI-S" and self.parses[i + 4][:6] == "3XAI-S"
                    and self.case(i + 1) == "D"):
                return "S", "question_about_resisting_will_grounds_the_quoted_objection", [
                    start - 4, start - 1, start, i + 1, i + 3, i + 4]
        if self.lemmas[i + 1:i + 4] == ["ἔργον", "ὅς", "δίδωμι"] and self.parses[i + 3][:6] == "3XAI-S":
            return self.support_with_reiterated_subject_of_testimony(i, start, earlier, current)
        return None

    def support_with_reiterated_subject_of_testimony(self, i, start, earlier, current):
        superior = next((j for j in earlier if j + 5 < start and self.lemmas[j:j + 6] == [
            "ἔχω", "ὁ", "μαρτυρία", "μέγας", "ὁ", "ἰωάννης",
        ] and self.parses[j][:6] == "1PAI-S" and self.parses[j + 3][7] == "C"), None)
        subject = next((j for j in current if j > i + 3 and self.lemmas[j:j + 4] == ["αὐτός", "ὁ", "ἔργον", "ὅς"]
                        and self.agrees(j, j + 2) and self.agrees(i + 1, j + 2)), None)
        testimony = next((j for j in current if subject is not None and j > subject + 3
                          and self.lemmas[j:j + 3] == ["μαρτυρέω", "περί", "ἐγώ"] and self.parses[j][2:4] == "AI"), None)
        if superior is not None and testimony is not None:
            return "S", "reiterated_works_supply_preceding_explicit_testimony_claim", [
                superior, superior + 2, superior + 3, superior + 5, i + 1, i + 3, subject, subject + 2, testimony, testimony + 2]
        return None

    def support_in_repeated_law_and_sin_contrast(self, i, start, earlier):
        if (i != start + 1 or self.lemmas[start:i + 6] != ["οἶδα", "γάρ", "ὅτι", "ὁ", "νόμος", "πνευματικός", "εἰμί"]
                or self.parses[start][:6] != "1XAI-P" or not self.agrees(i + 3, i + 4)):
            return None
        if self.lemmas[i + 6:i + 14] != ["ἐγώ", "δέ", "σάρκινος", "εἰμί", "πιπράσκω", "ὑπό", "ὁ", "ἁμαρτία"]:
            return None
        sin = next((j for j in earlier if j + 5 < start and self.lemmas[j:j + 6] == [
            "ἁμαρτωλός", "ὁ", "ἁμαρτία", "διά", "ὁ", "ἐντολή",
        ] and self.agrees(j, j + 2)), None)
        law = next((j for j in range(max(0, start - 63), earlier.start) if self.lemmas[j:j + 2] == ["νόμος", "ἅγιος"]
                    and self.agrees(j, j + 1)), None)
        if sin is not None and law is not None and self.parses[i + 10][1:6] == "XPPNS" and self.case(i + 13) == "A":
            return "S", "paired_assessments_of_law_and_sin_ground_preceding_distinction", [
                law, law + 1, sin + 2, sin + 5, start, i + 3, i + 4, i + 8, i + 10, i + 13]
        return None

    def support_from_explicitly_repeated_terms(self, i, start, earlier):
        if i != start + 1:
            return None
        if self.lemmas[start] == "πίνω" and self.parses[start][:6] == "3IAI-P":
            return self.support_spells_out_source_of_same_drink(i, start, earlier)
        if self.lemmas[start] == "ὥσπερ" and self.lemmas[i + 1:i + 4] == ["ὁ", "γυνή", "ἐκ"]:
            return self.support_in_reciprocal_source_analogy(i, start, earlier)
        if self.lemmas[start:i + 4] == ["οὐ", "γάρ", "ὅς", "θέλω", "οὗτος"] or self.lemmas[start:i + 4] == [
            "οὐ", "γάρ", "ὅς", "θέλω", "ποιέω",
        ]:
            return self.support_from_opposed_will_and_action(i, start, earlier)
        if self.lemmas[start:i + 4] == ["ὅς", "γάρ", "κατεργάζομαι", "οὐ", "γινώσκω"]:
            sold = next((j for j in earlier if j + 3 < start and self.lemmas[j:j + 4] == ["πιπράσκω", "ὑπό", "ὁ", "ἁμαρτία"]
                         and self.parses[j][1:6] == "XPPNS"), None)
            if sold is not None and self.parses[i + 1][:6] == "1PMI-S" and self.parses[i + 3][:6] == "1PAI-S":
                return "S", "explicit_lack_of_understanding_supports_prior_enslavement_claim", [
                    sold, sold + 3, start, i + 1, i + 2, i + 3]
        return None

    def support_spells_out_source_of_same_drink(self, i, start, earlier):
        drunk = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["πνευματικός", "πίνω", "πόμα"]
                      and self.agrees(j, j + 2) and self.parses[j + 1][:6] == "3AAI-P"), None)
        if (drunk is not None and self.lemmas[i + 1:i + 5] == ["ἐκ", "πνευματικός", "ἀκολουθέω", "πέτρα"]
                and self.case(i + 4) == "G" and self.agrees(i + 2, i + 4) and self.agrees(i + 3, i + 4)):
            return "S", "repeated_drinking_predicate_shows_explicit_source", [
                drunk, drunk + 1, drunk + 2, start, i + 1, i + 2, i + 4]
        return None

    def support_in_reciprocal_source_analogy(self, i, start, earlier):
        if self.lemmas[i + 4:i + 15] != ["ὁ", "ἀνήρ", "οὕτω(ς)", "καί", "ὁ", "ἀνήρ", "διά", "ὁ", "γυνή", "ὁ", "δέ"]:
            return None
        previous = next((j for j in earlier if j + 7 < start and self.lemmas[j:j + 8] == [
            "οὔτε", "γυνή", "χωρίς", "ἀνήρ", "οὔτε", "ἀνήρ", "χωρίς", "γυνή",
        ] and self.case(j + 3) == self.case(j + 7) == "G"), None)
        if previous is not None and self.case(i + 5) == self.case(i + 12) == "G":
            return "S", "reciprocal_source_statements_ground_repeated_roles", [
                previous + 1, previous + 3, previous + 5, previous + 7, start, i + 2, i + 5, i + 6, i + 9, i + 12]
        return None

    def support_from_opposed_will_and_action(self, i, start, earlier):
        if self.parses[i + 2][:6] != "1PAI-S" or self.case(i + 1) != "A":
            return None
        if self.lemmas[i + 3:i + 10] == ["οὗτος", "πράσσω", "ἀλλά", "ὅς", "μισέω", "οὗτος", "ποιέω"]:
            unknown = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["κατεργάζομαι", "οὐ", "γινώσκω"]
                            and self.parses[j][:6] == "1PMI-S"), None)
            if unknown is not None and self.parses[i + 4][:6] == self.parses[i + 9][:6] == "1PAI-S":
                return "S", "explicit_conflict_of_actions_explains_previous_lack_of_understanding", [
                    unknown, unknown + 2, start, i + 2, i + 4, i + 7, i + 9]
        if self.lemmas[i + 3:i + 12] == ["ποιέω", "ἀγαθός", "ἀλλά", "ὅς", "οὐ", "θέλω", "κακός", "οὗτος", "πράσσω"]:
            fail = next((j for j in earlier if j + 3 < start and self.lemmas[j:j + 4] == ["κατεργάζομαι", "ὁ", "καλός", "οὔ"]
                         and self.parses[j][3] == "N"), None)
            wish = next((j for j in earlier if fail is not None and j < fail and self.lemmas[j:j + 2] == ["θέλω", "παράκειμαι"]
                         and self.parses[j][3] == "N"), None)
            if wish is not None and self.parses[i + 3][:6] == self.parses[i + 11][:6] == "1PAI-S":
                return "S", "explicit_contrary_conduct_grounds_distinction_between_will_and_action", [
                    wish, wish + 1, fail, fail + 2, fail + 3, start, i + 3, i + 4, i + 9, i + 11]
        return None

    def support_in_action_or_crowd_report(self, i, start, earlier, current):
        if i != start + 1:
            return None
        if self.lemmas[start:i + 2] == ["εἰμί", "γάρ", "προοράω"] and self.parses[start][:6] == "3IAI-P":
            return self.support_reports_source_of_temple_accusation(i, start, earlier, current)
        if self.lemmas[start:i + 5] == ["εἰμί", "γάρ", "ὁ", "ἐκκλησία", "συγχέω", "καί"]:
            return self.support_explains_divergent_cries(i, start, earlier, current)
        if self.lemmas[start:i + 8] == ["ξενίζω", "γάρ", "τις", "εἰσφέρω", "εἰς", "ὁ", "ἀκοή", "ἐγώ", "βούλομαι"]:
            question = next((j for j in earlier if j + 4 < start and self.lemmas[j:j + 5] == ["δύναμαι", "γινώσκω", "τίς", "ὁ", "καινός"]
                             and self.parses[j][:6] == "1PMI-P" and self.parses[j + 1][3] == "N"), None)
            if question is not None and self.parses[i + 2][:6] == "2PAI-S" and self.agrees(start, i + 1):
                return "S", "experience_of_hearing_unfamiliar_things_explains_question", [
                    question, question + 1, question + 4, start, i + 1, i + 2, i + 5]
        if self.lemmas[start] == "ἀκολουθέω" and self.parses[start][:6] == "3IAI-S":
            return self.support_shows_crowd_pressure_through_overt_demand(i, start, earlier)
        return None

    def support_reports_source_of_temple_accusation(self, i, start, earlier, current):
        charge = next((j for j in earlier if j + 4 < start and self.lemmas[j:j + 5] == ["ἕλλην", "εἰσάγω", "εἰς", "ὁ", "ἱερός"]
                       and self.case(j) == "A" and self.parses[j + 1][:6] == "3AAI-S"), None)
        if charge is None or self.lemmas[i + 2:i + 6] != ["τρόφιμος", "ὁ", "ἐφέσιος", "ἐν"]:
            return None
        inference = next((j for j in current if self.lemmas[j:j + 7] == ["ὅς", "νομίζω", "ὅτι", "εἰς", "ὁ", "ἱερός", "εἰσάγω"]
                          and self.parses[j + 1][:6] == "3IAI-P" and self.parses[j + 6][:6] == "3AAI-S"), None)
        if inference is not None and self.parses[i + 1][1:6] == "XAPNP" and self.agrees(i + 2, i + 4):
            return "S", "grounds_of_accusation_repeat_same_location_and_verb_under_belief", [
                charge, charge + 1, charge + 4, start, i + 1, i + 2, inference + 1, inference + 5, inference + 6]
        return None

    def support_explains_divergent_cries(self, i, start, earlier, current):
        cries = next((j for j in earlier if j + 5 < start and self.lemmas[j:j + 6] == [
            "ἄλλος", "μέν", "οὖν", "ἄλλος", "τις", "κράζω",
        ] and self.case(j) == "N" and self.case(j + 3) == "A" and self.parses[j + 5][:6] == "3IAI-P"), None)
        ignorant = next((j for j in current if self.lemmas[j:j + 6] in (
            ["πολύς", "οὐ", "οἶδα", "τίς", "ἕνεκα", "συνέρχομαι"],
            ["πολύς", "οὐ", "οἶδα", "τίς", "ἕνεκεν", "συνέρχομαι"],
        ) and self.parses[j + 2][:6] == "3YAI-P"), None)
        if cries is not None and ignorant is not None and self.agrees(i + 2, i + 3):
            return "S", "explicit_confusion_and_ignorance_explain_divergent_cries", [
                cries, cries + 3, cries + 5, start, i + 2, i + 3, ignorant + 2, ignorant + 5]
        return None

    def support_shows_crowd_pressure_through_overt_demand(self, i, start, earlier):
        if self.lemmas[i + 1:i + 8] != ["ὁ", "πλῆθος", "ὁ", "λαός", "κράζω", "αἴρω", "αὐτός"]:
            return None
        carried = next((j for j in earlier if self.lemmas[j:j + 5] == ["βαστάζω", "αὐτός", "ὑπό", "ὁ", "στρατιώτης"]
                        and self.parses[j][1:4] == "PPN"), None)
        crowd = next((j for j in earlier if carried is not None and j > carried and self.lemmas[j:j + 4] == ["ὁ", "βία", "ὁ", "ὄχλος"]), None)
        if crowd is not None and self.parses[i + 5][3:6] == "PNP" and self.parses[i + 6][:6] == "2PAD-S":
            return "S", "crowd_action_and_direct_demand_explain_need_for_soldiers_to_carry", [
                carried, carried + 4, crowd + 1, crowd + 3, start, i + 2, i + 5, i + 6]
        return None

    def support_from_quoted_assertion_or_command(self, i, start, earlier, current):
        if i != start + 1:
            return None
        if self.lemmas[start] == "λέγω" and self.parses[start][:6] == "1PAI-S":
            if self.lemmas[i + 1:i + 4] == ["σύ", "ὅτι", "δύναμαι"]:
                return self.support_challenges_quoted_descent(i, start, earlier, current)
            if self.lemmas[i + 1:i + 4] == ["σύ", "ὅτι", "πολύς"]:
                return self.support_repeats_perception_with_opposed_access(i, start, earlier, current)
        if self.lemmas[start] in {"λέγω", "παραγγέλλω"} and self.parses[start][3:6] == "I-S":
            return self.support_explains_plea_by_explicit_command(i, start, earlier)
        if self.lemmas[start] == "τίς" and self.case(start) == "A":
            return self.support_in_trial_challenges_prior_demand(i, start, earlier)
        return None

    def support_challenges_quoted_descent(self, i, start, earlier, current):
        if (start < 4 or self.lemmas[start - 4:start] != ["πατήρ", "ἔχω", "ὁ", "ἀβραάμ"]
                or self.parses[start - 3][:6] != "1PAI-P"):
            return None
        alternative = next((j for j in current if self.lemmas[j:j + 4] == ["ἐγείρω", "τέκνον", "ὁ", "ἀβραάμ"]
                            and self.parses[j][3] == "N" and self.case(j + 1) == "A" and self.case(j + 3) == "D"), None)
        stones = next((j for j in current if alternative is not None and j < alternative
                       and self.lemmas[j:j + 4] == ["ἐκ", "ὁ", "λίθος", "οὗτος"] and self.case(j + 2) == "G"), None)
        preceding = self.preceding_sentence(earlier.start, limit=17)
        prohibited = next((j for j in range(preceding.start, start - 6) if self.lemmas[j] == "μή"
                           and self.lemmas[j + 1] in {"δοκέω", "ἄρχω"} and self.parses[j + 1][3] == "S"
                           and self.lemmas[j + 2] == "λέγω" and self.parses[j + 2][3] == "N"), None)
        if stones is not None and prohibited is not None:
            return "S", "overt_alternative_to_claimed_descent_grounds_speech_prohibition", [
                prohibited, prohibited + 2, start - 4, start - 1, start, i + 3, stones + 2, alternative, alternative + 1, alternative + 3]
        return None

    def support_repeats_perception_with_opposed_access(self, i, start, earlier, current):
        if self.lemmas[i + 4:i + 11] != ["προφήτης", "καί", "βασιλεύς", "θέλω", "ὁράω", "ὅς", "σύ"]:
            return None
        seen = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["βλέπω", "ὅς", "βλέπω"]
                     and self.parses[j][3:6] == "PNP" and self.parses[j + 2][:6] == "2PAI-P"), None)
        blessed = next((j for j in earlier if seen is not None and j < seen and self.lemmas[j] == "μακάριος"
                        and self.parses[j][4:6] == "NP"), None)
        lack = next((j for j in current if j >= i + 11 and self.lemmas[j:j + 3] == ["βλέπω", "καί", "οὐ"]
                     and self.lemmas[j + 3:j + 4] == ["ὁράω"] and self.parses[j][:6] == "2PAI-P"), None)
        if blessed is not None and lack is not None:
            return "S", "shared_object_of_seeing_contrasts_access_and_explains_blessing", [
                blessed, seen, seen + 2, start, i + 4, i + 7, i + 8, lack, lack + 2, lack + 3]
        return None

    def support_explains_plea_by_explicit_command(self, i, start, earlier):
        feared = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["μή", "ἐγώ", "βασανίζω"]
                       and self.parses[j + 2][:6] == "2AAS-S"), None)
        if feared is None:
            return None
        if (self.lemmas[start] == "λέγω" and self.lemmas[i + 2:i + 7] == ["ἐξέρχομαι", "ὁ", "πνεῦμα", "ὁ", "ἀκάθαρτος"]
                and self.parses[i + 2][:6] == "2AAD-S" and self.agrees(i + 4, i + 6)):
            return "S", "direct_command_to_depart_explains_preceding_plea", [
                feared, feared + 2, start, i + 2, i + 4, i + 6]
        if self.lemmas[start] == "παραγγέλλω" and self.lemmas[i + 1:i + 6] == ["ὁ", "πνεῦμα", "ὁ", "ἀκάθαρτος", "ἐξέρχομαι"]:
            if self.case(i + 2) == "D" and self.agrees(i + 2, i + 4) and self.parses[i + 5][3] == "N":
                return "S", "reported_command_to_depart_explains_preceding_plea", [
                    feared, feared + 2, start, i + 2, i + 4, i + 5]
        return None

    def support_in_trial_challenges_prior_demand(self, i, start, earlier):
        if self.lemmas[i + 1:i + 3] not in (["ποιέω", "κακός"], ["κακός", "ποιέω"]):
            return None
        verb, crime = (i + 1, i + 2) if self.lemmas[i + 1] == "ποιέω" else (i + 2, i + 1)
        if self.parses[verb][:6] != "3AAI-S" or not self.agrees(start, crime):
            return None
        history = self.preceding_sentence(earlier.start, limit=22)
        demand = next((j for j in range(history.start, start) if j + 1 < start
                       and self.lemmas[j] in {"σταυρόω", "σταυρόομαι"} and self.parses[j][3] == "D"
                       and self.lemmas[j + 1] in {"αὐτός", "σταυρόω", "σταυρόομαι"}), None)
        introduced = next((j for j in earlier if self.lemmas[j] in SPEECH_VERBS and self.parses[j][3:6] == "I-S"), None)
        if demand is not None and introduced is not None:
            return "S", "question_about_crime_refers_back_to_explicit_demand_for_execution", [
                demand, demand + 1, introduced, start, verb, crime]
        return None

    def support_from_specific_grounds(self, i, start, earlier, current):
        if i != start + 1:
            return None
        if self.lemmas[start] == "δύναμαι" and self.parses[start][:6] == "3IMI-S":
            return self.support_explains_why_something_counts_as_waste(i, start, earlier, current)
        if self.lemmas[start] == "ἀγαπάω" and self.parses[start][:6] == "3PAI-S":
            if self.lemmas[i + 1:i + 4] == ["ὁ", "ἔθνος", "ἐγώ"] and self.case(i + 2) == "A":
                return self.support_grounds_explicit_worthiness(i, start, earlier, current)
        return None

    def support_explains_why_something_counts_as_waste(self, i, start, earlier, current):
        wasted = next((j for j in earlier if j + 3 < start and self.lemmas[j:j + 4] == ["εἰς", "τίς", "ὁ", "ἀπώλεια"]
                       and self.case(j + 3) == "N"), None)
        if wasted is None or self.lemmas[i + 1:i + 2] != ["οὗτος"] or self.case(i + 1) != "N":
            return None
        sale = next((j for j in current if self.lemmas[j] == "πιπράσκω" and self.parses[j][1:4] == "APN"), None)
        donation = next((j for j in current if sale is not None and j > sale and self.lemmas[j] == "δίδωμι"
                         and self.parses[j][1:4] == "APN"), None)
        recipients = next((j for j in current if donation is not None and j > donation and self.lemmas[j] == "πτωχός"
                           and self.case(j) == "D"), None)
        if recipients is not None:
            return "S", "overt_sale_and_gift_explain_disputed_waste_in_same_speech", [
                wasted, wasted + 1, wasted + 3, start, i + 1, sale, donation, recipients]
        return None

    def support_grounds_explicit_worthiness(self, i, start, earlier, current):
        worth = next((j for j in earlier if j + 3 < start and self.lemmas[j:j + 4] == ["ἄξιος", "εἰμί", "ὅς", "παρέχω"]
                      and self.parses[j + 3][:6] == "2FMI-S"), None)
        synagogue = next((j for j in current if self.lemmas[j:j + 4] == ["συναγωγή", "αὐτός", "οἰκοδομέω", "ἐγώ"]
                          and self.case(j) == "A" and self.parses[j + 2][:6] == "3AAI-S" and self.case(j + 3) == "D"), None)
        if worth is not None and synagogue is not None:
            return "S", "benefaction_grounds_explicit_statement_of_worthiness", [
                worth, worth + 3, start, i + 2, synagogue, synagogue + 2, synagogue + 3]
        return None

    def support_from_occupation_or_possessions(self, i, start, earlier):
        if i != start + 1 or self.lemmas[start] != "εἰμί" or self.parses[start][:4] != "3IAI":
            return None
        state = i + 1
        if self.lemmas[state:state + 1] == ["ἁλιεύς"] and self.parses[state][4:6] == "NP":
            activity = next((j for j in reversed(earlier) if self.parses[j][3:6] == "PAP"
                             and (self.lemmas[j] == "ἀμφιβάλλω" or self.lemmas[j:j + 2] == ["βάλλω", "ἀμφίβληστρον"])), None)
            shore = next((j for j in earlier if activity is not None and j > activity and self.lemmas[j] == "θάλασσα"), None)
            if shore is not None:
                return "S", "occupation_explains_object_participial_activity", [activity, shore, start, state]
        condition = self.lemmas[state:state + 3]
        grief = next((j for j in earlier if self.lemmas[j] in {"λυπέω", "περίλυπος"}
                      and self.parses[j][4:6] == "NS"), None)
        if (grief is not None and (condition[:1] == ["πλούσιος"] or condition == ["ἔχω", "κτῆμα", "πολύς"])
                and self.parses[start][5] == "S"):
            history = self.preceding_sentence(earlier.start, limit=40)
            disposal = next((j for j in history if self.lemmas[j] == "πωλέω" and self.parses[j][:6] == "2AAD-S"), None)
            poor = next((j for j in history if disposal is not None and j > disposal and self.lemmas[j] == "πτωχός"
                         and self.case(j) == "D"), None)
            if poor is not None:
                return "S", "wealth_explains_reaction_to_command_to_sell", [
                    disposal, poor, grief, start, state, *([state + 1] if condition[0] == "ἔχω" else [])]
        if (self.lemmas[state:state + 2] == ["μέγας", "σφόδρα"]
                and self.parses[start][:6] == "3IAI-S"):
            stone = next((j for j in reversed(earlier) if self.lemmas[j] == "λίθος" and self.agrees(j, state)
                          and self.lemmas[j - 2:j] == ["ἀποκυλίω", "ὁ"]), None)
            if stone is not None:
                question = self.preceding_sentence(earlier.start, limit=30)
                removed = next((j for j in question if self.lemmas[j] == "ἀποκυλίω"
                                and self.parses[j][:6] == "3FAI-S"), None)
                repeated = next((j for j in question if removed is not None and j > removed and self.lemmas[j] == "λίθος"), None)
                if repeated is not None:
                    return "S", "scale_of_repeated_object_explains_preceding_concern", [
                        removed, repeated, stone - 2, stone, start, state]
        return None

    def support_from_perception_and_explained_action(self, i, start, earlier, current):
        if i != start + 1 or self.lemmas[i + 1:i + 2] != ["ὅτι"]:
            return None
        verb = self.lemmas[start]
        first = i + 2
        if verb in {"οἶδα", "γινώσκω", "ἐπιγινώσκω"} and self.parses[start][3:6] == "I-S":
            if (self.lemmas[first:first + 4] == ["διά", "φθόνος", "παραδίδωμι", "αὐτός"]
                    and self.parses[first + 2][3:6] == "I-P" and self.case(first + 3) == "A"):
                choice = next((j for j in earlier if self.lemmas[j] == "ἀπολύω" and self.parses[j][0] == "1"
                               and self.parses[j][3] == "S"), None)
                accused = next((j for j in earlier if choice is not None and j > choice
                                and self.lemmas[j] in {"ἰησοῦς", "βασιλεύς"} and self.case(j) == "A"), None)
                if accused is not None:
                    return "S", "knowledge_of_motive_grounds_prior_release_question", [
                        choice, accused, start, first + 1, first + 2]
            return None
        if verb == "γινώσκω" and self.parses[start][:6] == "3AAI-P":
            return self.support_from_recognizing_parable(start, earlier, current)
        if (verb in SPEECH_VERBS and self.parses[start][:6] == "3IAI-P"
                and self.lemmas[first:first + 1] == ["ἐξίστημι"] and self.parses[first][:6] == "3AAI-S"):
            seizure = next((j for j in reversed(earlier) if self.lemmas[j:j + 3] == ["ἐξέρχομαι", "κρατέω", "αὐτός"]
                            and self.parses[j][:6] == "3AAI-P" and self.parses[j + 1][3] == "N"), None)
            if seizure is not None:
                return "S", "stated_belief_grounds_purpose_to_restrain", [seizure, seizure + 1, seizure + 2, start, first]
        return None

    def support_from_recognizing_parable(self, start, earlier, current):
        target = next((j for j in current if j > start and self.lemmas[j:j + 2] == ["πρός", "αὐτός"]
                       and self.parses[j + 1][4:6] == "AP"), None)
        parable = next((j for j in current if self.lemmas[j] == "παραβολή" and self.case(j) == "A"), None)
        spoken = next((j for j in current if j > start and self.lemmas[j] in SPEECH_VERBS and self.parses[j][:6] == "3AAI-S"), None)
        if target is None or parable is None or spoken is None:
            return None
        sought = next((j for j in earlier if self.lemmas[j] == "ζητέω" and self.parses[j][3:6] == "I-P"), None)
        action = next((j for j in earlier if sought is not None and j > sought and self.lemmas[j] in {"κρατέω", "ἐπιβάλλω"}
                       and self.parses[j][3] == "N"), None)
        fear = next((j for j in earlier if action is not None and j > action and self.lemmas[j] == "φοβέομαι"
                     and self.parses[j][3:6] == "I-P"), None)
        if fear is not None:
            return "S", "recognized_target_of_parable_explains_attempt_to_seize", [
                sought, action, fear, start, target + 1, spoken, parable]
        return None

    def support_from_lexically_repeated_example(self, i, start, earlier, current):
        if i != start + 1:
            return None
        if self.lemmas[start] == "ἀνάγκη":
            incoming = next((j for j in current if j > i and self.lemmas[j] == "ἔρχομαι" and self.parses[j][3] == "N"), None)
            offense = next((j for j in current if incoming is not None and j > incoming and self.lemmas[j] == "σκάνδαλον"
                            and self.case(j) == "A"), None)
            prior = next((j for j in earlier if self.lemmas[j] == "σκάνδαλον" and self.case(j) == "G"), None)
            if offense is not None and prior is not None and self.lemmas[earlier.start] == "οὐαί":
                return "S", "necessary_event_grounds_woe_with_repeated_subject", [
                    earlier.start, prior, start, incoming, offense]
        if self.lemmas[start] == "ἔρχομαι" and self.parses[start][:6] == "1AAI-S":
            division = next((j for j in current if j > i and self.lemmas[j] == "διχάζω" and self.parses[j][3] == "N"), None)
            mission = next((j for j in earlier if self.lemmas[j] == "ἔρχομαι" and self.parses[j][:6] == "1AAI-S"), None)
            sword = next((j for j in earlier if mission is not None and j > mission and self.lemmas[j:j + 2] == ["ἀλλά", "μάχαιρα"]), None)
            if division is not None and sword is not None and self.lemmas[mission - 1] in NEGATION:
                return "S", "repeated_mission_verb_links_figurative_contrast_to_example", [mission, sword + 1, start, division]
        return None

    def support_confirmed_by_explicit_restatement(self, i, start, earlier, current):
        if i != start + 1 or self.lemmas[start] != "ἔτι":
            return None
        love = next((j for j in earlier if self.lemmas[j] == "ἀγάπη" and self.case(j) == "N"), None)
        poured = next((j for j in earlier if love is not None and j > love and self.lemmas[j] == "ἐκχέω"
                       and self.parses[j][:6] == "3XPI-S"), None)
        first = next((j for j in current if self.lemmas[j:j + 3] == ["ὑπέρ", "ἀσεβής", "ἀποθνῄσκω"]
                      and self.parses[j + 2][:6] == "3AAI-S"), None)
        if poured is None or first is None or self.lemmas[i + 1:i + 2] != ["χριστός"]:
            return None
        follow = range(current.stop, min(self.end, first + 38))
        reiterated = next((j for j in follow if j + 2 < follow.stop
                           and self.lemmas[j:j + 3] == ["ὑπέρ", "ἐγώ", "ἀποθνῄσκω"]
                           and self.parses[j + 2][:6] == "3AAI-S"), None)
        if reiterated is not None:
            recalled = next((j for j in follow if j < reiterated and self.lemmas[j] == "ἀγάπη" and self.case(j) == "A"), None)
            if recalled is not None:
                return "S", "subsequent_restatement_confirms_grounds_for_preceding_claim", [
                    love, poured, i + 1, first + 1, first + 2, recalled, reiterated + 1, reiterated + 2]
        return None

    def support_from_overtly_paired_outcomes(self, i, start, earlier, current):
        if self.pos[start] != "RA" or len(current) < 7 or self.case(start) != "N":
            return None
        first = i + 1
        second = next((j for j in current if j > first and self.lemmas[j:j + 2] == ["ὁ", "δέ"]
                       and j + 2 < current.stop and self.case(j) == "N"), None)
        if second is None:
            return None
        if (self.lemmas[first:first + 2] == ["ὀψώνιον", "ὁ"]
                and self.lemmas[second + 2:second + 7] == ["χάρισμα", "ὁ", "θεός", "ζωή", "αἰώνιος"]):
            death = next((j for j in range(first + 2, second) if self.lemmas[j] == "θάνατος" and self.case(j) == "N"), None)
            life = next((j for j in earlier if self.lemmas[j:j + 2] == ["ζωή", "αἰώνιος"]
                         and self.agrees(j, j + 1)), None)
            earlier_end = next((j for j in earlier if life is not None and j < life and self.lemmas[j] == "τέλος"), None)
            if death is not None and earlier_end is not None:
                return "S", "final_life_and_death_recast_the_preceding_outcome", [
                    earlier_end, life, life + 1, first, death, second + 2, second + 5, second + 6]
        if (self.lemmas[first:first + 4] == ["φρόνημα", "ὁ", "σάρξ", "θάνατος"]
                and self.lemmas[second + 2:second + 6] == ["φρόνημα", "ὁ", "πνεῦμα", "ζωή"]):
            flesh = next((j for j in earlier if self.lemmas[j:j + 2] == ["κατά", "σάρξ"] and self.case(j + 1) == "A"), None)
            spirit = next((j for j in earlier if self.lemmas[j:j + 2] == ["κατά", "πνεῦμα"] and self.case(j + 1) == "A"), None)
            attitude = next((j for j in earlier if self.lemmas[j] == "φρονέω" and self.parses[j][:6] == "3PAI-P"), None)
            if flesh is not None and spirit is not None and attitude is not None:
                return "S", "parallel_verbless_outcomes_develop_two_repeated_orientations", [
                    flesh + 1, spirit + 1, attitude, first, first + 2, first + 3, second + 4, second + 5]
        if (self.lemmas[first:first + 4] == ["κρίμα", "ἐκ", "εἷς", "εἰς"]
                and self.lemmas[second + 2:second + 5] == ["χάρισμα", "ἐκ", "πολύς"]):
            prior_count = next((j for j in earlier if self.lemmas[j:j + 3] == ["διά", "εἷς", "ἁμαρτάνω"]
                                and self.parses[j + 2][3] == "P"), None)
            gift = next((j for j in earlier if self.lemmas[j] == "δώρημα" and self.case(j) == "N"), None)
            if prior_count is not None and gift is not None:
                return "S", "paired_verbless_outcomes_explain_first_contrast", [
                    prior_count + 1, prior_count + 2, gift, first, first + 2, second + 2, second + 4]
        return None

    def support_from_repeated_scope_under_speech(self, i, start, earlier, current):
        if i != start + 1:
            return None
        if self.lemmas[start] == "πᾶς" and self.lemmas[i + 1:i + 4] == ["ὅς", "ἄν", "ἐπικαλέω"]:
            promise = next((j for j in current if j > i and self.lemmas[j] == "σῴζω" and self.parses[j][:6] == "3FPI-S"), None)
            universal = next((j for j in earlier if self.lemmas[j:j + 3] == ["πᾶς", "ὁ", "ἐπικαλέω"]
                              and self.parses[j + 2][3:6] == "PAP"), None)
            lord = next((j for j in earlier if self.lemmas[j] == "κύριος" and self.case(j) == "N"), None)
            if promise is not None and universal is not None and lord is not None and "κύριος" in self.lemmas[i + 4:promise]:
                return "S", "promise_repeats_universal_calling_and_its_recipient", [
                    lord, universal, universal + 2, start, i + 3, promise]
        if self.lemmas[start] == "ὅταν":
            works = next((j for j in current if self.lemmas[j] == "ποιέω" and self.parses[j][:6] == "3PAS-P"
                          and self.lemmas[j - 1] == "νόμος"), None)
            rule = next((j for j in earlier if self.lemmas[j:j + 3] == ["ποιητής", "νόμος", "δικαιόω"]
                         and self.parses[j + 2][:6] == "3FPI-P"), None)
            if works is not None and rule is not None:
                return "S", "conditional_example_repeats_doing_and_object_of_rule", [rule, rule + 1, rule + 2, start, works - 1, works]
        if self.lemmas[start] == "οἶδα" and self.lemmas[i + 1:i + 5] == ["ὅτι", "οὐ", "οἰκέω", "ἐν"]:
            within = next((j for j in earlier if self.lemmas[j:j + 4] == ["οἰκέω", "ἐν", "ἐγώ", "ἁμαρτία"]
                           and self.parses[j][3:6] == "PNS"), None)
            goodness = next((j for j in current if self.lemmas[j] == "ἀγαθός" and self.parses[j][4:7] == "NSN"
                             and "σάρξ" in self.lemmas[i + 5:j]), None)
            if within is not None and goodness is not None:
                return "S", "negated_counterpart_explains_preceding_indwelling", [
                    within, within + 2, within + 3, start, i + 2, i + 3, goodness]
        return None

    def support_from_overt_circumstance(self, i, start, earlier, current):
        if i != start + 1 or self.lemmas[start] != "εἰμί" or self.parses[start][:4] != "3IAI":
            return None
        span = range(i + 1, current.stop)
        if self.parses[start][5] == "S":
            return self.support_from_explicit_desire_or_resistance(start, earlier, span)
        many = next((j for j in span if self.lemmas[j] == "πολύς" and self.parses[j][4:6] == "NP"), None)
        if self.lemmas[i + 1:i + 4] == ["ὡσεί", "ἀνήρ", "πεντακισχίλιοι"]:
            buy = next((j for j in earlier if self.lemmas[j] == "ἀγοράζω" and self.parses[j][:6] == "1AAS-P"), None)
            food = next((j for j in earlier if buy is not None and j > buy and self.lemmas[j] == "βρῶμα"), None)
            if food is not None:
                return "S", "crowd_size_explains_problem_of_provision", [buy, food, start, i + 2, i + 3]
        if many is not None:
            presence = next((j for j in span if j > many and self.lemmas[j] == "ἀκολουθέω" and self.parses[j][:6] == "3IAI-P"), None)
            table = next((j for j in earlier if self.lemmas[j] == "συνανάκειμαι" and self.parses[j][:6] == "3IMI-P"), None)
            eligible = next((j for j in earlier if self.lemmas[j] in {"τελώνης", "ἁμαρτωλός"} and self.case(j) == "N"), None)
            if presence is not None and table is not None and eligible is not None:
                return "S", "number_and_following_explain_group_at_meal", [eligible, table, start, many, presence]
        return None

    def support_from_explicit_desire_or_resistance(self, start, earlier, span):
        look = next((j for j in span if self.lemmas[j:j + 3] == ["θέλω", "ὁράω", "αὐτός"]
                     and self.parses[j][3:6] == "PNS" and self.parses[j + 1][3] == "N"), None)
        joy = next((j for j in earlier if self.lemmas[j] == "χαίρω" and self.parses[j][:6] == "3API-S"), None)
        saw = next((j for j in earlier if joy is not None and j < joy and self.lemmas[j] == "ὁράω"
                    and self.parses[j][3:6] == "PNS"), None)
        if look is not None and saw is not None:
            return "S", "prior_desire_to_see_explains_joy_upon_seeing", [saw, joy, start, look, look + 1, look + 2]
        wind = next((j for j in span if self.lemmas[j:j + 3] == ["ἄνεμος", "ἐναντίος", "αὐτός"]
                     and self.agrees(j, j + 1) and self.case(j + 2) == "D"), None)
        hardship = next((j for j in earlier if self.lemmas[j:j + 4] == ["βασανίζω", "ἐν", "ὁ", "ἐλαύνω"]
                         and self.parses[j][3:6] == "PAP" and self.parses[j + 3][3] == "N"), None)
        if wind is not None and hardship is not None:
            return "S", "contrary_wind_explains_explicit_difficulty_rowing", [
                hardship, hardship + 3, start, wind, wind + 1, wind + 2]
        return None

    def support_with_two_levels_of_explanation(self, i, start, earlier, current):
        if i != start + 1:
            return None
        if (self.lemmas[start] == "εἰμί" and self.parses[start][:6] == "3PAI-S"
                and self.lemmas[i + 1:i + 4] == ["ὥρα", "τρίτος", "ὁ"]
                and self.agrees(i + 1, i + 2)):
            sober = next((j for j in earlier if self.lemmas[j] == "μεθύω"
                          and self.parses[j][:6] == "3PAI-P"), None)
            denied = next((j for j in earlier if self.lemmas[j:j + 3] == ["οὐ", "γάρ", "ὡς"]), None)
            if sober is not None and denied is not None and denied < sober and self.lemmas[i + 4:i + 5] == ["ἡμέρα"]:
                return "S", "stated_hour_grounds_prior_denial_in_same_speech", [
                    denied, denied + 2, sober, start, i + 1, i + 2, i + 4]
        if self.lemmas[start] == "κρίνω" and self.parses[start][:6] == "3YAI-S":
            return self.support_from_stated_route_choice(start, earlier, current)
        if self.lemmas[start] == "σπεύδω" and self.parses[start][:6] == "3IAI-S":
            return self.support_from_stated_journey_deadline(i, start, earlier, current)
        return None

    def support_from_stated_route_choice(self, start, earlier, current):
        bypass = next((j for j in current if self.lemmas[j:j + 3] == ["παραπλέω", "ὁ", "ἔφεσος"]
                       and self.parses[j][3] == "N"), None)
        if bypass is None:
            return None
        previous = next((j for j in earlier if self.lemmas[j:j + 3] == ["ἔρχομαι", "εἰς", "μίλητος"]
                         and self.parses[j][:6] == "1AAI-P"), None)
        avoided = next((j for j in range(bypass + 3, current.stop) if self.lemmas[j:j + 3] == ["ὅπως", "μή", "γίνομαι"]), None)
        delay = next((j for j in current if avoided is not None and j > avoided and self.lemmas[j] == "χρονοτριβέω"
                      and self.parses[j][3] == "N"), None)
        if previous is not None and delay is not None:
            return "S", "explicit_bypass_decision_grounds_preceding_itinerary", [
                previous, previous + 2, start, bypass, bypass + 2, avoided, delay]
        return None

    def support_from_stated_journey_deadline(self, i, start, earlier, current):
        delay = next((j for j in earlier if self.lemmas[j] == "χρονοτριβέω" and self.parses[j][3] == "N"), None)
        bypass = next((j for j in earlier if delay is not None and j < delay and self.lemmas[j] == "παραπλέω"
                       and self.parses[j][3] == "N"), None)
        feast = next((j for j in current if j > i and self.lemmas[j] == "πεντηκοστή" and self.case(j) == "G"), None)
        arrival = next((j for j in current if feast is not None and j > feast and
                        self.lemmas[j:j + 3] == ["γίνομαι", "εἰς", "ἱεροσόλυμα"]
                        and self.parses[j][3] == "N"), None)
        if bypass is not None and arrival is not None:
            return "S", "journey_deadline_grounds_the_stated_avoidance_of_delay", [
                bypass, delay, start, feast, arrival, arrival + 2]
        return None

    def inference_with_recoverable_premise(self, i, start):
        if not start or not start < i <= start + 7 or i + 1 >= self.end:
            return None
        earlier = self.preceding_sentence(start, limit=52)
        history = range(max(0, earlier.start - 58), start)
        return (self.inference_repeats_terms_in_same_argument(i, start, earlier, history)
                or self.inference_rephrases_overt_terms(i, start, earlier)
                or self.inference_reports_prepared_action(i, start, earlier, history)
                or self.inference_applies_repeated_command(i, start, history)
                or self.inference_before_echo_in_quoted_turn(i, start, history)
                or self.inference_in_repeated_questions(i, start, history)
                or self.inference_reprises_quoted_words(i, start, earlier, history)
                or self.inference_in_material_response(i, start, history)
                or self.inference_at_argument_or_scene_transition(i, start, earlier)
                or self.inference_in_resumed_narrative(i, start, earlier)
                or self.inference_in_temporal_question(i, start, earlier))

    def inference_reprises_quoted_words(self, i, start, earlier, history):
        if i != start + 1:
            return None
        if (self.lemmas[start:i + 6] == ["λέγω", "οὖν", "αὐτός", "ὁ", "ἰησοῦς", "πάλιν", "εἰρήνη"]
                and self.parses[start][:6] == "3AAI-S" and self.lemmas[i + 6:i + 7] == ["σύ"]):
            greeting = next((j for j in reversed(history) if j + 1 < start and self.lemmas[j:j + 2] == ["εἰρήνη", "σύ"]
                             and self.case(j + 1) == self.case(i + 6) == "D"), None)
            response = next((j for j in earlier if greeting is not None and j > greeting
                             and self.lemmas[j] == "χαίρω" and self.parses[j][:6] == "3API-P"), None)
            if response is not None:
                return "H", "explicitly_repeated_greeting_resumes_speech_after_reaction", [
                    greeting, greeting + 1, response, start, i + 3, i + 4, i + 5, i + 6]
        if self.lemmas[start:i + 7] == ["σίμων", "οὖν", "πέτρος", "ἀκούω", "ὅτι", "ὁ", "κύριος", "εἰμί"]:
            if (start >= 3 and self.lemmas[start - 3:start] == ["ὁ", "κύριος", "εἰμί"]
                    and self.parses[start - 1][:6] == self.parses[i + 6][:6] == "3PAI-S"
                    and self.parses[i + 2][3:6] == "PNS"):
                return "H", "overt_hearing_participle_repeats_the_immediately_preceding_identification", [
                    start - 2, start - 1, start, i + 1, i + 2, i + 3, i + 5, i + 6]
        if self.lemmas[start:i + 8] == [
            "τότε", "οὖν", "λέγω", "αὐτός", "ὁ", "ἰησοῦς", "παρρησία", "λάζαρος", "ἀποθνῄσκω",
        ]:
            return self.inference_follows_explicit_narrative_clarification(i, start, earlier)
        if self.lemmas[start:i + 11] == [
            "λέγω", "οὖν", "αὐτός", "μή", "καί", "σύ", "ἐκ", "ὁ", "μαθητής", "αὐτός", "εἰμί", "ἀρνέομαι",
        ]:
            return self.inference_reprises_question_about_same_membership(i, start)
        return None

    def inference_follows_explicit_narrative_clarification(self, i, start, earlier):
        prior = self.preceding_sentence(earlier.start, limit=15)
        death = next((j for j in range(prior.start, start - 2) if self.lemmas[j:j + 3] == ["περί", "ὁ", "θάνατος"]
                      and self.case(j + 2) == "G"), None)
        mistaken_sleep = next((j for j in earlier if death is not None and j > death
                               and self.lemmas[j:j + 3] == ["κοίμησις", "ὁ", "ὕπνος"]), None)
        if mistaken_sleep is not None and self.parses[i + 1][:6] == self.parses[i + 7][:6] == "3AAI-S":
            return "H", "explicit_clarification_repeats_narrated_meaning_after_misunderstanding", [
                death + 2, mistaken_sleep, mistaken_sleep + 2, start, i + 1, i + 5, i + 6, i + 7]
        return None

    def inference_reprises_question_about_same_membership(self, i, start):
        history = range(max(0, start - FOLLOWUP_HISTORY), start)
        previous = next((j for j in reversed(history) if j + 6 < start and self.lemmas[j:j + 7] == [
            "μή", "καί", "σύ", "ἐκ", "ὁ", "μαθητής", "εἰμί",
        ] and self.parses[j + 6][:6] == self.parses[i + 9][:6] == "2PAI-S"), None)
        if (previous is not None and previous >= 6 and self.lemmas[previous - 6:previous - 4] == ["ὁ", "πέτρος"]
                and self.lemmas[start - 5:start - 3] == ["σίμων", "πέτρος"]
                and self.parses[i + 10][:6] == "3AMI-S" and self.parses[start][:6] == "3AAI-P"):
            return "H", "renewed_interrogation_repeats_same_membership_question", [
                previous - 5, previous, previous + 2, previous + 5, previous + 6, start - 4, start, i + 2, i + 4, i + 7, i + 9, i + 10]
        return None

    def inference_rephrases_overt_terms(self, i, start, earlier):
        if self.lemmas[start:i] == ["ἐάν", "τέ"]:
            return self.inference_sums_paired_conditions(i, start, earlier)
        if self.lemmas[start:i] == ["ὅς", "ἐάν"]:
            return self.inference_turns_paired_roles_into_condition(i, start, earlier)
        if i != start + 1:
            return None
        if self.lemmas[start] == "πῶς" and self.lemmas[i + 1:i + 3] == ["λογίζομαι", "ἐν"]:
            return self.inference_interrogates_repeated_quotation_predicate(i, start, earlier)
        if self.lemmas[start] == "τίς" and self.lemmas[i + 1:i + 3] == ["εἰμί", "προσεύχομαι"]:
            return self.inference_reconciles_two_explicit_faculties(i, start, earlier)
        if self.lemmas[start] == "ὅς" and self.lemmas[i + 1:i + 4] == ["ἀγνοέω", "εὐσεβέω", "οὗτος"]:
            return self.inference_equates_explicit_inscription_and_object(i, start, earlier)
        if self.lemmas[start] == "προσδέχομαι" and self.lemmas[i + 1:i + 5] == ["αὐτός", "ἐν", "κύριος", "μετά"]:
            return self.inference_in_reception_request_with_stated_purpose(i, start, earlier)
        if self.lemmas[start:i + 6] == ["βούλομαι", "οὖν", "γινώσκω", "τίς", "θέλω", "οὗτος", "εἰμί"] and start >= 8:
            if (self.lemmas[start - 8:start] == ["ξενίζω", "γάρ", "τις", "εἰσφέρω", "εἰς", "ὁ", "ἀκοή", "ἐγώ"]
                    and self.parses[start][:6] == "1PMI-P" and self.parses[i + 1][3] == "N"):
                return "H", "request_for_meaning_follows_explicit_report_of_unfamiliar_speech", [
                    start - 8, start - 5, start - 2, start, i + 1, i + 2, i + 5]
        return None

    def inference_sums_paired_conditions(self, i, start, earlier):
        if self.lemmas[i + 1:i + 8] != ["ζάω", "ἐάν", "τέ", "ἀποθνῄσκω", "ὁ", "κύριος", "εἰμί"]:
            return None
        life = next((j for j in earlier if j + 4 < start and self.lemmas[j:j + 5] == ["ζάω", "ὁ", "κύριος", "ζάω", "ἐάν"]
                     and self.parses[j][:6] == self.parses[i + 1][:6] == "1PAS-P" and self.case(j + 2) == "D"), None)
        death = next((j for j in earlier if life is not None and life < j < start - 3
                      and self.lemmas[j:j + 4] == ["ἀποθνῄσκω", "ὁ", "κύριος", "ἀποθνῄσκω"]
                      and self.parses[j][:6] == self.parses[i + 4][:6] == "1PAS-P" and self.case(j + 2) == "D"), None)
        if death is not None and self.case(i + 6) == "G" and self.parses[i + 7][:6] == "1PAI-P":
            return "H", "conclusion_repeats_paired_conditions_and_changes_dative_to_genitive", [
                life, life + 2, death, death + 2, start, i + 1, i + 4, i + 6, i + 7]
        return None

    def inference_turns_paired_roles_into_condition(self, i, start, earlier):
        if self.lemmas[i + 1:i + 10] != ["βούλομαι", "φίλος", "εἰμί", "ὁ", "κόσμος", "ἐχθρός", "ὁ", "θεός", "καθίστημι"]:
            return None
        statement = next((j for j in earlier if j + 6 < start and self.lemmas[j:j + 7] == [
            "φιλία", "ὁ", "κόσμος", "ἔχθρα", "ὁ", "θεός", "εἰμί",
        ] and self.case(j) == self.case(j + 3) == "N"), None)
        if statement is not None and self.parses[i + 1][:6] == "3APS-S" and self.parses[i + 9][:6] == "3PPI-S":
            return "H", "condition_rephrases_both_relations_of_preceding_assertion", [
                statement, statement + 2, statement + 3, statement + 5, start, i + 2, i + 5, i + 6, i + 8, i + 9]
        return None

    def inference_interrogates_repeated_quotation_predicate(self, i, start, earlier):
        if self.lemmas[i + 3:i + 9] != ["περιτομή", "εἰμί", "ἤ", "ἐν", "ἀκροβυστία", "οὐ"]:
            return None
        quoted = next((j for j in earlier if j + 5 < start and self.lemmas[j:j + 6] == [
            "λογίζομαι", "ὁ", "ἀβραάμ", "ὁ", "πίστις", "εἰς",
        ] and self.parses[j][:6] == self.parses[i + 1][:6] == "3API-S"), None)
        if quoted is not None and self.case(i + 3) == self.case(i + 7) == "D":
            return "H", "question_reuses_quoted_predicate_and_states_two_alternatives", [
                quoted, quoted + 2, quoted + 4, start, i + 1, i + 3, i + 7]
        return None

    def inference_reconciles_two_explicit_faculties(self, i, start, earlier):
        if self.lemmas[i + 2:i + 10] != ["προσεύχομαι", "ὁ", "πνεῦμα", "προσεύχομαι", "δέ", "καί", "ὁ", "νοῦς"]:
            return None
        spirit = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["πνεῦμα", "ἐγώ", "προσεύχομαι"]
                       and self.case(j) == "N" and self.parses[j + 2][:6] == "3PMI-S"), None)
        mind = next((j for j in earlier if spirit is not None and spirit < j < start - 3
                     and self.lemmas[j:j + 4] == ["νοῦς", "ἐγώ", "ἄκαρπος", "εἰμί"] and self.agrees(j, j + 2)), None)
        if mind is not None and self.parses[i + 2][:6] == self.parses[i + 5][:6] == "1FMI-S":
            return "H", "answer_to_deliberative_question_repeats_both_faculties", [
                spirit, spirit + 2, mind, mind + 2, start, i + 2, i + 4, i + 5, i + 9]
        return None

    def inference_equates_explicit_inscription_and_object(self, i, start, earlier):
        if (self.lemmas[i + 4:i + 7] != ["ἐγώ", "καταγγέλλω", "σύ"]
                or self.parses[i + 1][3:6] != "PNP" or self.parses[i + 5][:6] != "1PAI-S"):
            return None
        prior = self.preceding_sentence(earlier.start, limit=20)
        inscribed = next((j for j in range(prior.start, start - 2) if self.lemmas[j:j + 3] == ["ἐπιγράφω", "ἄγνωστος", "θεός"]
                         and self.parses[j][:6] == "3YPI-S" and self.agrees(j + 1, j + 2)), None)
        if inscribed is None:
            return None
        before_quote = range(prior.start, inscribed)
        altar = next((j for j in before_quote if self.lemmas[j:j + 3] == ["βωμός", "ἐν", "ὅς"] and self.case(j) == "A"), None)
        if altar is not None and self.case(i + 3) == "A":
            return "H", "relative_and_demonstrative_recast_the_explicit_altar_inscription", [
                altar, inscribed, inscribed + 1, inscribed + 2, start, i + 1, i + 2, i + 3, i + 5]
        return None

    def inference_in_reception_request_with_stated_purpose(self, i, start, earlier):
        if (self.lemmas[i + 5:i + 7] != ["πᾶς", "χαρά"] or self.parses[start][:6] != "2PMD-P"
                or not self.agrees(i + 5, i + 6)):
            return None
        sending = next((j for j in earlier if j + 5 < start and self.lemmas[j:j + 6] == ["πέμπω", "αὐτός", "ἵνα", "ὁράω", "αὐτός", "πάλιν"]
                        and self.parses[j][:6] == "1AAI-S" and self.parses[j + 3][3:6] == "PNP"), None)
        if sending is not None and self.lemmas[sending + 6] == "χαίρω" and self.parses[sending + 6][:6] == "2APS-P":
            return "H", "command_to_receive_repeats_stated_object_and_purpose_of_sending", [
                sending, sending + 1, sending + 2, sending + 3, sending + 6, start, i + 1, i + 6]
        return None

    def inference_reports_prepared_action(self, i, start, earlier, history):
        if self.lemmas[start:i + 2] == ["ὁ", "μέν", "οὖν", "προπέμπω"]:
            return self.inference_actualizes_commanded_journey(i, start, earlier)
        if i != start + 1:
            return None
        if self.lemmas[start] == "ἀποστέλλω" and self.parses[start][:6] == "1XAI-P":
            return self.inference_confirms_dispatch_of_same_named_people(i, start, history)
        if self.lemmas[start] == "ὁ" and self.lemmas[i + 1:i + 3] == ["ἐπαύριον", "ἔρχομαι"]:
            return self.inference_carries_out_explicit_next_day_appointment(i, start, history)
        if (self.lemmas[start] == "λέγω" and self.parses[start][:6] == "3AAI-P"
                and self.lemmas[i + 1:i + 9] == ["πρός", "ἀλλήλων", "μή", "σχίζω", "αὐτός", "ἀλλά", "λαγχάνω", "περί"]):
            seamless = next((j for j in earlier if j + 1 < start and self.lemmas[j:j + 2] == ["χιτών", "ἄραφος"]
                             and self.agrees(j, j + 1) and self.case(j) == "N"), None)
            if seamless is not None and self.parses[i + 4][:6] == self.parses[i + 7][:6] == "1AAS-P":
                return "H", "spoken_proposal_preserves_garment_whose_construction_was_stated", [
                    seamless, seamless + 1, start, i + 3, i + 4, i + 5, i + 7]
        return None

    def inference_actualizes_commanded_journey(self, i, start, earlier):
        if (self.lemmas[i + 2:i + 6] != ["ὑπό", "ὁ", "ἐκκλησία", "διέρχομαι"]
                or self.parses[i + 1][1:6] != "APPNP" or self.parses[i + 5][:6] != "3IMI-P"):
            return None
        directive = next((j for j in earlier if j + 4 < start and self.lemmas[j:j + 5] == ["τάσσω", "ἀναβαίνω", "παῦλος", "καί", "βαρναβᾶς"]
                          and self.parses[j][:6] == "3AAI-P" and self.parses[j + 1][3] == "N"), None)
        destination = next((j for j in earlier if directive is not None and j > directive and self.lemmas[j:j + 2] == ["εἰς", "ἰερουσαλήμ"]
                            and self.case(j + 1) == "A"), None)
        if destination is not None:
            return "H", "sent_group_carried_out_assigned_journey", [
                directive, directive + 1, directive + 2, directive + 4, destination + 1, i + 1, i + 4, i + 5]
        return None

    def inference_confirms_dispatch_of_same_named_people(self, i, start, history):
        if (self.lemmas[i + 1:i + 4] != ["ἰούδας", "καί", "σίλας"]
                or self.lemmas[i + 4:i + 11] != ["καί", "αὐτός", "διά", "λόγος", "ἀπαγγέλλω", "ὁ", "αὐτός"]):
            return None
        decision = next((j for j in reversed(history) if j + 2 < start and self.lemmas[j:j + 3] == ["ἐκλέγομαι", "ἀνήρ", "πέμπω"]
                         and self.parses[j][3:6] == "PDP" and self.parses[j + 2][3] == "N"), None)
        if decision is None:
            return None
        naming = next((j for j in reversed(range(max(0, decision - 62), decision))
                       if self.lemmas[j:j + 6] == ["ἰούδας", "ὁ", "καλέω", "βαρσαββᾶς", "καί", "σίλας"]
                       and self.case(j) == self.case(j + 5) == "A"), None)
        if naming is not None and self.parses[i + 8][3:6] == "PAP":
            return "H", "confirmed_dispatch_repeats_the_earlier_named_delegation", [
                naming, naming + 5, decision, decision + 2, start, i + 1, i + 3, i + 8]
        return None

    def inference_carries_out_explicit_next_day_appointment(self, i, start, history):
        if not (self.case(start) == "D" and self.parses[i + 2][3:6] == "PGS"):
            return None
        appointment = next((j for j in reversed(history) if j + 3 < start and self.lemmas[j:j + 4] == ["αὔριον", "φημί", "ἀκούω", "αὐτός"]
                            and self.parses[j + 2][:6] == "2FMI-S"), None)
        attendee = next((j for j in range(i + 3, self.sentence_stop(i + 2, 23)) if self.lemmas[j:j + 3] == ["ἀγρίππας", "καί", "ὁ"]
                         and self.case(j) == "G"), None)
        if appointment is not None and attendee is not None:
            return "H", "next_day_arrival_implements_tomorrow_appointment", [
                appointment, appointment + 2, i + 1, i + 2, attendee]
        return None

    def inference_repeats_terms_in_same_argument(self, i, start, earlier, history):
        if i == start + 1 and self.lemmas[start] == "πᾶς" and self.lemmas[i + 1:i + 3] == ["δένδρον", "μή"]:
            tree = next((j for j in reversed(earlier) if self.lemmas[j] == "δένδρον" and self.case(j) == "G"
                         and self.lemmas[j - 2] == "ῥίζα"), None)
            fruit = next((j for j in history if self.lemmas[j] == "καρπός" and self.case(j) == "A"
                          and self.lemmas[j - 2] == "ποιέω" and self.parses[j - 2][3] == "D"), None)
            if (tree is not None and fruit is not None and
                    self.lemmas[i + 3:i + 9] == ["ποιέω", "καρπός", "καλός", "ἐκκόπτω", "καί", "εἰς"]
                    and self.parses[i + 3][3:6] == "PNS" and self.agrees(i + 1, i + 3)):
                return "H", "judgment_combines_the_two_preceding_images", [
                    fruit - 2, fruit, tree - 2, tree, i + 1, i + 3, i + 4, i + 6]
        if i == start + 1 and self.lemmas[start] == "πόθεν":
            return self.origin_question_after_incompatible_premise(i, start, earlier)
        if i == start + 1 and self.lemmas[start] == "οὗτος" and self.case(start) == "N":
            if (self.lemmas[i + 1:i + 6] == ["ὁ", "χαρά", "ὁ", "ἐμός", "πληρόω"]
                    and self.parses[i + 5][:6] == "3XPI-S"
                    and self.agrees(start, i + 2)):
                rejoiced = next((j for j in earlier if self.lemmas[j:j + 2] == ["χαρά", "χαίρω"]
                                 and self.case(j) == "D" and self.parses[j + 1][3] == "I"), None)
                if rejoiced is not None:
                    return "H", "demonstrative_recasts_prior_emotion_as_speakers_own", [
                        rejoiced, rejoiced + 1, start, i + 2, i + 4, i + 5]
        return None

    def origin_question_after_incompatible_premise(self, i, start, earlier):
        if self.lemmas[i + 1:i + 2] != ["ἔχω"] or self.parses[i + 1][3] != "I":
            return None
        if self.lemmas[i + 2:i + 3] == ["ζιζάνιον"] and self.case(i + 2) == "A":
            planted = next((j for j in earlier if self.lemmas[j - 2:j + 1] == ["καλός", "σπέρμα", "σπείρω"]
                            and self.parses[j][:6] == "2AAI-S" and self.agrees(j - 2, j - 1)), None)
            if planted is not None:
                return "H", "origin_question_infers_mismatch_with_explicit_seed", [
                    planted - 2, planted - 1, planted, start, i + 1, i + 2]
        if self.lemmas[i + 2:i + 5] == ["ὁ", "ὕδωρ", "ὁ"]:
            prior = next((j for j in earlier if self.lemmas[j:j + 3] == ["οὔτε", "ἄντλημα", "ἔχω"]
                          and self.parses[j + 2][:6] == "2PAI-S"), None)
            deep = next((j for j in earlier if prior is not None and j > prior and
                         self.lemmas[j:j + 3] == ["φρέαρ", "εἰμί", "βαθύς"]), None)
            if deep is not None:
                return "H", "origin_question_follows_denied_means_and_overt_obstacle", [
                    prior, prior + 1, prior + 2, deep, deep + 2, start, i + 1, i + 3]
        return None

    def inference_applies_repeated_command(self, i, start, history):
        if i != start + 1 or self.parses[start][:6] not in {"3AAI-P", "3AAI-S", "3AMI-S"}:
            return None
        if self.lemmas[start] in {"αἴρω", "ἀναπίπτω"}:
            return self.completed_action_echoes_request(i, start, history)
        if self.lemmas[start] == "ἀπέρχομαι" and self.lemmas[i + 1:i + 3] == ["καί", "νίπτω"]:
            washing = i + 2
            if self.parses[washing][:6] != "3AMI-S" or self.lemmas[washing + 1:washing + 4] != ["καί", "ἔρχομαι", "βλέπω"]:
                return None
            command = next((j for j in reversed(history) if self.lemmas[j:j + 4] == ["ὑπάγω", "νίπτω", "εἰς", "ὁ"]
                            and self.parses[j][:6] == "2PAD-S" and self.parses[j + 1][:6] == "2AMD-S"), None)
            if command is not None and self.parses[washing + 3][3:6] == "PNS":
                return "H", "compliance_repeats_washing_command_through_named_place_aside", [
                    command, command + 1, start, washing, washing + 2, washing + 3]
        return None

    def completed_action_echoes_request(self, i, start, history):
        if self.lemmas[start] == "ἀναπίπτω":
            ordered = next((j for j in reversed(history) if j + 3 < start
                            and self.lemmas[j:j + 4] == ["ποιέω", "ὁ", "ἄνθρωπος", "ἀναπίπτω"]
                            and self.parses[j][:6] == "2AAD-P" and self.parses[j + 3][3] == "N"), None)
            if (ordered is not None and self.lemmas[i + 1:i + 3] == ["ὁ", "ἀνήρ"]
                    and self.parses[i + 2][4:6] == "NP" and self.parses[start][:6] == "3AAI-P"):
                return "H", "narration_performs_infinitive_under_overt_command", [
                    ordered, ordered + 2, ordered + 3, start, i + 2]
            return None
        for command in reversed(history):
            if self.lemmas[command] != "αἴρω" or self.parses[command][:6] != "2AAD-P":
                continue
            if (self.lemmas[command + 1:command + 3] == self.lemmas[i + 1:i + 3] == ["ὁ", "λίθος"]
                    and self.parses[start][5] == "P"):
                return "H", "narration_reports_overt_command_with_same_object", [command, command + 2, start, i + 2]
        return None

    def inference_before_echo_in_quoted_turn(self, i, start, history):
        if (i != start + 1 or self.lemmas[start] not in SPEECH_VERBS | {"ἐρωτάω", "ἀποκρίνομαι"}
                or self.parses[start][3:6] != "I-P"):
            return None
        reply = self.sentence_stop(i, 14)
        if reply >= self.end or not self.sources[reply - 1]["text"].translate(APPARATUS_MARKS).endswith("·"):
            return None
        if self.lemmas[reply:reply + 2] == ["μή", "τις"]:
            return self.inference_asks_about_repeated_consumption(start, history, reply)
        if self.lemmas[reply] == "τίς":
            return self.inference_repeats_quoted_healing_command(start, history, reply)
        return None

    def inference_asks_about_repeated_consumption(self, start, history, reply):
        if (self.lemmas[reply + 2:reply + 5] != ["φέρω", "αὐτός", "ἐσθίω"]
                or self.parses[reply + 2][:6] != "3AAI-S" or self.case(reply + 3) != "D"
                or self.parses[reply + 4][3] != "N"):
            return None
        meal = next((j for j in reversed(history) if self.lemmas[j:j + 3] == ["βρῶσις", "ἔχω", "ἐσθίω"]
                     and self.case(j) == "A" and self.parses[j + 1][:6] == "1PAI-S"), None)
        if meal is not None:
            return "H", "question_repeats_consumption_from_preceding_speech", [
                meal, meal + 1, meal + 2, start, reply + 2, reply + 3, reply + 4]
        return None

    def inference_repeats_quoted_healing_command(self, start, history, reply):
        quote = self.sentence_stop(reply, 15)
        if (quote + 2 >= self.end or not self.sources[quote - 1]["text"].translate(APPARATUS_MARKS).endswith("·")
                or self.lemmas[quote:quote + 3] != ["αἴρω", "καί", "περιπατέω"]
                or any(self.parses[j][3] != "D" for j in (quote, quote + 2))):
            return None
        earlier = next((j for j in reversed(history) if self.lemmas[j] == "αἴρω" and self.parses[j][3] == "D"
                        and self.lemmas[j + 1:j + 6] == ["ὁ", "κράβαττος", "σύ", "καί", "περιπατέω"]
                        and self.parses[j + 5][3] == "D" and j + 5 < start), None)
        if earlier is not None:
            return "H", "question_quotes_two_commands_with_explicit_object", [
                earlier, earlier + 2, earlier + 5, start, reply, quote, quote + 2]
        return None

    def inference_in_repeated_questions(self, i, start, history):
        if self.lemmas[start:i] == ["πάλιν"]:
            if self.lemmas[i + 1:i + 5] == ["ἐπερωτάω", "αὐτός", "τίς", "ζητέω"]:
                previous = next((j for j in reversed(history) if j + 1 < start
                                 and self.lemmas[j:j + 2] == ["τίς", "ζητέω"]
                                 and self.parses[j + 1][:6] == self.parses[i + 4][:6] == "2PAI-P"), None)
                if previous is not None and self.parses[i + 1][:6] == "3AAI-S":
                    return "H", "explicitly_reopened_question_repeats_the_same_words", [
                        previous, previous + 1, start, i + 1, i + 3, i + 4]
            if self.lemmas[i + 1:i + 3] == ["ἀρνέομαι", "πέτρος"] and self.parses[i + 1][:6] == "3AMI-S":
                prior = next((j for j in reversed(history) if j + 3 < start
                              and self.lemmas[j:j + 4] == ["ἀρνέομαι", "ἐκεῖνος", "καί", "λέγω"]
                              and self.parses[j][:6] == "3AMI-S"), None)
                question = next((j for j in reversed(history) if prior is not None and prior < j < start - 1
                                 and self.lemmas[j:j + 2] == ["σύ", "ὁράω"] and self.parses[j + 1][:6] == "1AAI-S"), None)
                if question is not None:
                    return "H", "repeated_denial_follows_a_new_explicit_challenge", [
                        prior, question, question + 1, start, i + 1, i + 2]
        if (self.lemmas[start:i] == ["βούλομαι"] and self.lemmas[i + 1:i + 3] == ["ἀπολύω", "σύ"]
                and self.parses[start][:6] == "2PMI-P" and self.parses[i + 1][:6] == "1AAS-S"):
            release = next((j for j in reversed(history) if j + 2 < start
                            and self.lemmas[j:j + 3] == ["εἷς", "ἀπολύω", "σύ"]
                            and self.parses[j + 1][:6] == "1AAS-S" and self.case(j + 2) == "D"), None)
            custom = next((j for j in reversed(history) if release is not None and j < release
                           and self.lemmas[j] == "συνήθεια" and self.case(j) == "N"), None)
            if custom is not None:
                return "H", "question_repeats_explicit_release_custom_and_recipient", [
                    custom, release, release + 1, release + 2, start, i + 1, i + 2]
        return None

    def inference_in_material_response(self, i, start, history):
        if i == start + 1 and self.lemmas[start] in SPEECH_VERBS and self.parses[start][:6] == "3AAI-S":
            address = self.sentence_stop(i, 14)
            if self.lemmas[address:address + 3] == ["βάλλω", "ὁ", "μάχαιρα"] and self.parses[address][:6] == "2AAD-S":
                sword = next((j for j in reversed(history) if j + 2 < start
                              and self.lemmas[j:j + 3] == ["ἔχω", "μάχαιρα", "ἕλκω"]
                              and self.parses[j][3:6] == "PNS" and self.parses[j + 2][:6] == "3AAI-S"), None)
                if sword is not None and "πέτρος" in self.lemmas[i + 1:address]:
                    return "H", "command_reverses_use_of_explicitly_drawn_weapon", [
                        sword + 1, sword + 2, start, address, address + 2]
        if i == start + 1 and self.lemmas[start] in {"ἔρχομαι", "παραλαμβάνω"}:
            return self.inference_in_implemented_action(i, start, history)
        if self.lemmas[start:i] == ["σπόγγος"] and self.lemmas[i + 1:i + 4] == ["μεστός", "ὁ", "ὄξος"]:
            contents = next((j for j in reversed(history) if j + 3 < start
                             and self.lemmas[j:j + 4] == ["σκεῦος", "κεῖμαι", "ὄξος", "μεστός"]
                             and self.agrees(j, j + 3)), None)
            applied = next((j for j in range(i + 4, self.clause_stop(i + 4, 13))
                            if self.lemmas[j] == "προσφέρω" and self.parses[j][:6] == "3AAI-P"), None)
            if contents is not None and applied is not None and self.agrees(start, i + 1):
                return "H", "narrated_response_uses_contents_of_named_vessel", [
                    contents, contents + 2, contents + 3, start, i + 1, i + 3, applied]
        return None

    def inference_in_implemented_action(self, i, start, history):
        if self.lemmas[start] == "παραλαμβάνω" and self.lemmas[i + 1:i + 3] == ["ὁ", "ἰησοῦς"]:
            transfer = next((j for j in reversed(history) if j + 4 < start
                             and self.lemmas[j:j + 5] == ["παραδίδωμι", "αὐτός", "αὐτός", "ἵνα", "σταυρόω"]
                             and self.parses[j][:6] == "3AAI-S" and self.case(j + 2) == "D"), None)
            if transfer is not None and self.parses[start][:6] == "3AAI-P" and self.case(i + 2) == "A":
                return "H", "recipients_take_the_person_just_handed_over", [
                    transfer, transfer + 1, transfer + 2, transfer + 4, start, i + 2]
        if (self.lemmas[start] == "ἔρχομαι" and self.parses[start][:6] == "3AAI-P"
                and self.lemmas[i + 1:i + 3] == ["ὁ", "στρατιώτης"]):
            request = next((j for j in reversed(history) if j + 4 < start
                            and self.lemmas[j:j + 5] == ["ἵνα", "κατάγνυμι", "αὐτός", "ὁ", "σκέλος"]
                            and self.parses[j + 1][:6] == "3APS-P"), None)
            act = next((j for j in range(i + 3, self.clause_stop(i + 3, 14))
                        if self.lemmas[j:j + 3] == ["κατάγνυμι", "ὁ", "σκέλος"] and self.parses[j][:6] == "3AAI-P"), None)
            if request is not None and act is not None:
                return "H", "action_repeats_requested_predicate_and_object", [
                    request, request + 1, request + 4, start, i + 2, act, act + 2]
        if (self.lemmas[start] == "ἔρχομαι" and self.parses[start][:6] == "3AAI-S"
                and self.lemmas[i + 1:i + 5] == ["καί", "αἴρω", "ὁ", "σῶμα"]):
            allowed = next((j for j in reversed(history) if self.lemmas[j] == "ἐπιτρέπω" and self.parses[j][:6] == "3AAI-S"), None)
            object_requested = next((j for j in reversed(history) if allowed is not None and j + 3 < allowed
                                     and self.lemmas[j:j + 4] == ["ἵνα", "αἴρω", "ὁ", "σῶμα"]
                                     and self.parses[j + 1][:6] == "3AAS-S"), None)
            if object_requested is not None and self.parses[i + 2][:6] == "3AAI-S":
                return "H", "narrated_permission_followed_by_the_requested_action", [
                    object_requested + 1, object_requested + 3, allowed, start, i + 2, i + 4]
        return None

    def inference_in_resumed_narrative(self, i, start, earlier):
        if self.lemmas[start:i] == ["ὁ", "μέν"] and self.parses[i + 1][3:6] == "PNP":
            return self.named_return_reaches_back_to_dispatch(i, start)
        if (self.lemmas[start:i] == ["οὐ", "πιστεύω"] and self.parses[start + 1][:6] == "3AAI-P"):
            return self.disbelief_resumes_explicit_healing_inquiry(i, start, earlier)
        if self.lemmas[start:i] == ["πολύς"] and self.parses[start][4:6] == "NP":
            return self.reaction_to_witnessed_departure_from_tomb(i, start, earlier)
        return None

    def inference_at_argument_or_scene_transition(self, i, start, earlier):
        if self.lemmas[start:i + 2] == ["εἰ", "μέν", "οὖν", "τελείωσις"]:
            return self.inference_in_counterfactual_about_priesthood(i, start, earlier)
        if i != start + 1:
            return None
        if self.lemmas[start:i + 3] == ["τίς", "οὖν", "ἔτι", "μέμφομαι"]:
            return self.inference_embedded_objection_after_explicit_will(i, start)
        if (self.lemmas[start] == "ἔχω" and self.parses[start][3:7] == "PNPM"
                and self.lemmas[i + 1:i + 4] == ["ἀδελφός", "παρρησία", "εἰς"]):
            return self.inference_in_delayed_hortatory_under_sacrifice(i, start, earlier)
        if self.lemmas[start:i + 4] == ["εἰ", "οὖν", "ἐγώ", "ἔχω", "κοινωνός"]:
            return self.inference_in_appeal_with_overt_equivalent(i, start, earlier)
        if self.lemmas[start:i + 4] == ["ἰησοῦς", "οὖν", "γινώσκω", "ὅτι", "μέλλω"]:
            return self.inference_in_withdrawal_after_crowd_response(i, start, earlier)
        if self.lemmas[start:i + 4] == ["ὁ", "οὖν", "ἰουδαῖος", "ἐπεί", "παρασκευή"]:
            return self.inference_in_petition_after_death(i, start, earlier)
        if self.lemmas[start:i + 4] == ["βαστάζω", "οὖν", "πάλιν", "λίθος", "ὁ"]:
            return self.inference_in_stoning_after_explicit_claim(i, start, earlier)
        return None

    def inference_in_counterfactual_about_priesthood(self, i, start, earlier):
        if (self.lemmas[i + 2:i + 7] != ["διά", "ὁ", "λευιτικός", "ἱερωσύνη", "εἰμί"]
                or not self.agrees(i + 4, i + 5) or self.case(i + 5) != "G" or self.parses[i + 6][:6] != "3IAI-S"):
            return None
        encounter = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["συναντάω", "αὐτός", "μελχισέδεκ"]
                          and self.parses[j][:6] == "3AAI-S"), None)
        if encounter is None:
            return None
        earlier_tithe = range(max(0, start - 42), encounter)
        levi = next((j for j in earlier_tithe if self.lemmas[j:j + 5] == ["λευί", "ὁ", "δεκάτη", "λαμβάνω", "δεκατόω"]
                     and self.parses[j + 4][:6] == "3XPI-S"), None)
        alternative = next((j for j in range(i + 7, self.sentence_stop(i + 7, 27)) if self.lemmas[j:j + 8] == [
            "χρεία", "κατά", "ὁ", "τάξις", "μελχισέδεκ", "ἕτερος", "ἀνίστημι", "ἱερεύς",
        ] and self.parses[j + 6][3] == "N"), None)
        if levi is not None and alternative is not None:
            return "H", "counterfactual_reuses_named_priestly_line_and_prior_encounter", [
                levi, levi + 2, levi + 4, encounter, encounter + 2, start, i + 4, i + 5, alternative, alternative + 4, alternative + 7]
        return None

    def inference_in_stoning_after_explicit_claim(self, i, start, earlier):
        claim = next((j for j in earlier if j + 5 < start and self.lemmas[j:j + 6] == ["ἐγώ", "καί", "ὁ", "πατήρ", "εἷς", "εἰμί"]
                      and self.parses[j + 5][:6] == "1PAI-P"), None)
        if (claim is None or self.lemmas[i + 4:i + 8] != ["ἰουδαῖος", "ἵνα", "λιθάζω", "αὐτός"]
                or self.parses[start][:6] != "3AAI-P" or self.parses[i + 6][:6] != "3AAS-P"):
            return None
        # The immediate cause is stated in the reply. πάλιν has a separate narrative antecedent.
        reply = range(i + 8, min(self.end, i + 54))
        objection = next((j for j in reply if self.lemmas[j:j + 5] == ["λιθάζω", "σύ", "ἀλλά", "περί", "βλασφημία"]
                          and self.parses[j][:6] == "1PAI-P"), None)
        claim_recast = next((j for j in reply if objection is not None and j > objection and
                             self.lemmas[j:j + 3] == ["ποιέω", "σεαυτοῦ", "θεός"] and self.parses[j][:6] == "2PAI-S"), None)
        if claim_recast is not None:
            return "H", "attempt_follows_explicit_claim_and_reiterated_objection_in_reply", [
                claim, claim + 3, claim + 4, claim + 5, start, i + 2, i + 6, objection, objection + 4, claim_recast, claim_recast + 2]
        return None

    def inference_embedded_objection_after_explicit_will(self, i, start):
        if (start < 3 or self.lemmas[start - 3:start] != ["λέγω", "ἐγώ", "οὖν"]
                or self.parses[start - 3][:6] != "2FAI-S" or self.parses[i + 2][:6] != "3PMI-S"
                or not self.sources[start - 1]["text"].translate(APPARATUS_MARKS).endswith("·")):
            return None
        previous = self.preceding_sentence(start - 3, limit=23)
        choices = next((j for j in previous if j + 6 < start - 3 and self.lemmas[j:j + 7] == [
            "ὅς", "θέλω", "ἐλεάω", "ὅς", "δέ", "θέλω", "σκληρύνω",
        ] and self.parses[j + 1][:6] == self.parses[j + 5][:6] == "3PAI-S"), None)
        if choices is not None and self.lemmas[i + 3:i + 9] == ["ὁ", "γάρ", "βούλημα", "αὐτός", "τίς", "ἀνθίστημι"]:
            return "H", "embedded_objection_answers_paired_expressions_of_will", [
                choices + 1, choices + 2, choices + 5, choices + 6, start - 3, start, i + 2, i + 5, i + 8]
        return None

    def inference_in_delayed_hortatory_under_sacrifice(self, i, start, earlier):
        span = range(i + 4, self.sentence_stop(i + 1, 52))
        blood = next((j for j in span if self.lemmas[j:j + 2] == ["αἷμα", "ἰησοῦς"]
                      and self.case(j) == "D" and self.case(j + 1) == "G"), None)
        approach = next((j for j in span if blood is not None and j > blood and self.lemmas[j] == "προσέρχομαι"
                         and self.parses[j][:6] == "1PMS-P"), None)
        final_offering = next((j for j in earlier if j + 3 < start and self.lemmas[j:j + 4] == ["οὐκέτι", "προσφορά", "περί", "ἁμαρτία"]), None)
        if approach is None or final_offering is None:
            return None
        offered_body = next((j for j in range(max(0, start - 135), earlier.start)
                             if self.lemmas[j:j + 5] == ["προσφορά", "ὁ", "σῶμα", "ἰησοῦς", "χριστός"]
                             and self.case(j) == self.case(j + 2) == self.case(j + 3) == "G"), None)
        if offered_body is not None and "ἱερεύς" in self.lemmas[blood + 2:approach]:
            return "H", "delayed_hortatory_follows_explicit_offering_and_access", [
                offered_body, offered_body + 2, offered_body + 3, final_offering, final_offering + 1, start, i + 2, blood, blood + 1, approach]
        return None

    def inference_in_appeal_with_overt_equivalent(self, i, start, earlier):
        if (self.lemmas[i + 4:i + 8] != ["προσλαμβάνομαι", "αὐτός", "ὡς", "ἐγώ"]
                or self.parses[i + 4][:6] != "2AMD-S" or self.case(i + 7) != "A"):
            return None
        brother = next((j for j in earlier if self.lemmas[j:j + 5] == ["ἀδελφός", "ἀγαπητός", "μάλιστα", "ἐγώ", "πόσος"]
                        and self.agrees(j, j + 1) and self.case(j) == "A" and self.case(j + 3) == "D"), None)
        share = next((j for j in earlier if brother is not None and j > brother
                       and self.lemmas[j:j + 3] == ["μᾶλλον", "σύ", "καί"] and self.case(j + 1) == "D"), None)
        if share is not None:
            return "H", "charge_to_receive_follows_explicit_shared_relationship", [
                brother, brother + 1, brother + 3, share, share + 1, start, i + 3, i + 4, i + 7]
        return None

    def inference_in_withdrawal_after_crowd_response(self, i, start, earlier):
        if self.parses[i + 1][3:6] != "PNS" or self.parses[i + 3][:6] != "3PAI-P":
            return None
        acclamation = next((j for j in earlier if j + 4 < start and self.lemmas[j:j + 5] == [
            "οὗτος", "εἰμί", "ἀληθῶς", "ὁ", "προφήτης",
        ] and self.case(j + 4) == "N"), None)
        crowd = next((j for j in earlier if acclamation is not None and j < acclamation
                      and self.lemmas[j:j + 2] == ["ἄνθρωπος", "ὁράω"] and self.agrees(j, j + 1)), None)
        royal = next((j for j in range(i + 4, self.sentence_stop(i + 3, 22))
                      if self.lemmas[j:j + 4] == ["ἵνα", "ποιέω", "βασιλεύς", "ἀναχωρέω"]
                      and self.parses[j + 1][:6] == "3AAS-P" and self.parses[j + 3][:6] == "3AAI-S"), None)
        if crowd is not None and royal is not None:
            return "H", "withdrawal_follows_crowd_acclamation_and_explicit_royal_intent", [
                crowd, crowd + 1, acclamation + 4, start, i + 1, i + 3, royal + 1, royal + 2, royal + 3]
        return None

    def inference_in_petition_after_death(self, i, start, earlier):
        death = next((j for j in earlier if j + 2 < start and self.lemmas[j:j + 3] == ["παραδίδωμι", "ὁ", "πνεῦμα"]
                      and self.parses[j][:6] == "3AAI-S" and self.case(j + 2) == "A"), None)
        if (death is None or self.lemmas[i + 4:i + 5] != ["εἰμί"]
                or self.parses[i + 4][:6] != "3IAI-S"):
            return None
        span = range(i + 5, self.sentence_stop(i + 4, 39))
        on_cross = next((j for j in span if self.lemmas[j:j + 5] == ["μένω", "ἐπί", "ὁ", "σταυρός", "ὁ"]
                         and self.lemmas[j + 5:j + 6] == ["σῶμα"] and self.case(j + 5) == "N"), None)
        ask = next((j for j in span if on_cross is not None and j > on_cross + 5
                    and self.lemmas[j:j + 4] == ["ἐρωτάω", "ὁ", "πιλᾶτος", "ἵνα"]
                    and self.parses[j][:6] == "3AAI-P"), None)
        removal = next((j for j in span if ask is not None and j > ask + 3
                        and self.lemmas[j] == "αἴρω" and self.parses[j][:6] == "3APS-P"), None)
        if removal is not None:
            return "H", "death_and_preparation_frame_request_to_remove_bodies", [
                death, death + 2, i + 1, i + 3, on_cross, on_cross + 3, on_cross + 5, ask, ask + 2, removal]
        return None

    def named_return_reaches_back_to_dispatch(self, i, start):
        returned = next((j for j in range(i + 2, self.clause_stop(i + 1, 17))
                         if self.lemmas[j:j + 2] == ["ὑποστρέφω", "εἰς"]
                         and self.parses[j][:6] in {"3IAI-P", "3AAI-P"}), None)
        if returned is None or returned + 2 >= self.end:
            return None
        place = returned + 2
        if self.pos[place] != "N-" or self.case(place) != "A" or not self.sources[place]["lemma"][:1].isupper():
            return None
        history = range(max(1, start - 180), start)
        for origin in reversed(history):
            if (self.lemmas[origin] != self.lemmas[place] or self.case(origin) != "D"
                    or self.lemmas[origin - 1] != "ἐν" or self.lemmas[origin + 1] != "ἀπόστολος"):
                continue
            dispatch = next((j for j in range(origin + 2, min(start, origin + 16))
                             if self.lemmas[j:j + 3] == ["ἀποστέλλω", "πρός", "αὐτός"]
                             and self.parses[j][:6] == "3AAI-P"), None)
            if dispatch is None or dispatch + 5 >= start or self.lemmas[dispatch + 4] != "καί":
                continue
            agents = (dispatch + 3, dispatch + 5)
            if all(self.pos[j] == "N-" and self.case(j) == "A" and self.sources[j]["lemma"][:1].isupper() for j in agents):
                return "H", "return_to_named_place_resumes_explicit_dispatch", [
                    origin, origin + 1, dispatch, *agents, i + 1, returned, place]
        return None

    def disbelief_resumes_explicit_healing_inquiry(self, i, start, earlier):
        denial = next((j for j in range(i + 1, self.sentence_stop(i, 25))
                       if self.lemmas[j:j + 5] == ["ὅτι", "εἰμί", "τυφλός", "καί", "ἀναβλέπω"]
                       and self.parses[j + 1][:6] == "3IAI-S" and self.parses[j + 4][:6] == "3AAI-S"), None)
        if denial is None:
            return None
        previous = range(max(0, earlier.start - 45), start)
        question = next((j for j in reversed(previous) if self.lemmas[j:j + 4] == ["ἀνοίγω", "σύ", "ὁ", "ὀφθαλμός"]
                         and self.parses[j][:6] == "3AAI-S"
                         and self.sources[j + 3]["text"].translate(APPARATUS_MARKS).endswith((";", "?"))), None)
        identified = next((j for j in previous if question is not None and j < question and j > previous.start
                           and self.lemmas[j] == "τυφλός" and self.pos[j - 1] == "RA"
                           and self.agrees(j - 1, j) and self.case(j) == "D"), None)
        if identified is not None:
            return "H", "disbelief_takes_up_prior_inquiry_about_the_same_healing", [
                identified, question, question + 3, start, start + 1, denial + 2, denial + 4]
        return None

    def reaction_to_witnessed_departure_from_tomb(self, i, start, earlier):
        released = next((j for j in earlier if self.lemmas[j:j + 2] == ["λύω", "αὐτός"]
                         and self.parses[j][:6] == "2AAD-P" and self.case(j + 1) == "A"), None)
        if released is None:
            return None
        prior = range(max(0, earlier.start - 50), earlier.start)
        emerged = next((j for j in prior if self.lemmas[j:j + 3] == ["ἐξέρχομαι", "ὁ", "θνῄσκω"]
                        and self.parses[j][:6] == "3AAI-S" and self.parses[j + 2][3:6] == "PNS"), None)
        witnessed = next((j for j in range(i + 1, self.sentence_stop(i, 22)) if
                          self.lemmas[j:j + 4] == ["θεάομαι", "ὅς", "ποιέω", "πιστεύω"]
                          and self.parses[j][3:6] == "PNP" and self.parses[j + 3][:6] == "3AAI-P"), None)
        if emerged is not None and witnessed is not None:
            return "H", "belief_follows_witnessing_the_explicit_narrated_event", [
                emerged, emerged + 2, released, start, witnessed, witnessed + 2, witnessed + 3]
        return None

    def inference_in_temporal_question(self, i, start, earlier):
        if self.lemmas[start:i + 4] != ["ὁ", "μέν", "οὖν", "συνέρχομαι", "ἐρωτάω", "αὐτός"]:
            return None
        quotation = self.sentence_stop(i + 4, 10)
        if quotation >= self.end or not self.sources[quotation - 1]["text"].translate(APPARATUS_MARKS).endswith("·"):
            return None
        after = next((j for j in range(quotation, self.sentence_stop(quotation, 12))
                      if self.lemmas[j:j + 5] == ["ἐν", "ὁ", "χρόνος", "οὗτος", "ἀποκαθίστημι"]
                      and self.agrees(j + 1, j + 2) and self.agrees(j + 2, j + 3)), None)
        promise = next((j for j in earlier if self.lemmas[j] == "βαπτίζω" and self.parses[j][:6] == "2FPI-P"), None)
        if after is None or promise is None:
            return None
        timing = next((j for j in earlier if j > promise and j + 4 < earlier.stop
                       and self.lemmas[j:j + 5] == ["οὐ", "μετά", "πολύς", "οὗτος", "ἡμέρα"]), None)
        if timing is not None:
            return "H", "question_reprises_explicit_near_time_of_preceding_promise", [
                promise, timing, timing + 3, timing + 4, i + 2, after + 2, after + 3, after + 4]
        return None


class GreekContext:
    """Rules for one punctuation-bounded Greek context."""

    def __init__(self, rows, *, extended):
        self.rows = rows
        self.extended = extended
        self.sources = [row["source"] for row in rows]
        self.pos = [source["pos"] for source in self.sources]
        self.parses = [source["parsing"] for source in self.sources]
        self.lemmas = [greek_key(source["lemma"]) for source in self.sources]
        self.agreement = [parse[4:7] for parse in self.parses]
        self.references = [source["reference"] for source in self.sources]
        self.finite = [i for i, parse in enumerate(self.parses) if is_finite(parse)]
        self.participles = {i for i, parse in enumerate(self.parses) if parse[3] == "P"}

    def agrees(self, *indices):
        first = self.agreement[indices[0]]
        return "-" not in first and all(self.agreement[i] == first for i in indices)

    def nominal_competitor(self, i):
        return any(j != i and self.pos[j] in {"N-", "RA", "RD", "RP"}
                   and self.parses[j][4:6] == self.parses[i][4:6]
                   and self.parses[j][6] in {self.parses[i][6], "-"} for j in range(len(self.rows)))

    def record(self, i, feature, value, rule, pattern, anchors, review, *, refine=False):
        row = self.rows[i]
        crosses = any(self.references[j] != self.references[i] for j in anchors)
        if self.extended and not refine:
            if feature in row["features"]:
                return False
            if not crosses and pattern not in {
                "article_modifier_chain_noun", "article_embedded_genitive_noun",
                "articular_modifier_chain_participle", "article_modifier_chain_adjective",
                "finite_subject_across_licensed_gap", "postnominal_demonstrative",
                "coordinated_attributive_adjectives", "coordinated_predicate_adjectives",
                "coordinated_substantive_adjectives",
                "object_controlled_participle", "genitive_absolute",
                "quantifier_with_articular_noun", "prep_article_substantive_adjective",
                "relative_clause_overt_antecedent", "relative_finite_argument",
                "oblique_third_person_autos", "articular_identifying_autos",
                "autos_with_personal_pronoun", "reflexive_with_matrix_subject",
                "overt_subject_participle",
                "infinitive_with_intervening_modifiers", "article_with_elliptical_subject",
                "article_with_prepositional_phrase", "copular_participle", "mello_infinitive",
                "direct_prohibition",
                "prepositional_noun_modifier", "preposed_demonstrative",
                "articular_object_adjective", "demonstrative_or_interrogative_argument",
                "anarthrous_oblique_modifier", "preposition_standalone_pronominal",
                "bounded_articular_participle", "generic_modal_relative",
                "quantifier_standalone_argument", "partitive_genitive_argument",
                "copular_descriptor", "asyndetic_predicate_adjective", "pronominal_noun_modifier",
                "terminal_headless_article", "articular_infinitive_with_overt_subject",
                "postnominal_descriptor", "intensive_autos_with_articular_noun",
                "nominative_autos_with_finite", "reflexive_in_selected_preposition",
                "participle_in_marked_subclause",
                "article_with_postpositive",
                "bounded_articular_adjective", "elliptical_subject_with_participle",
                "attracted_relative_object",
                "articular_prepositional_modifier", "articular_possessive_modifier",
                "argument_position_articular_nominal", "isolated_vocative_adjective",
                "quantifier_with_articular_nominal", "preposition_with_standalone_quantifier",
                "indefinite_subject_in_clause", "become_with_adjectival_predicate",
                "articular_naming_participle", "possessor_between_adjective_and_head",
                "demonstrative_equative_subject", "anaphoric_dative_recipient",
                "object_participle_across_nominal_gap", "reflexive_with_participial_subject",
                "reflexive_before_imperative", "personal_subject_participial_series",
                "oblique_participle_with_agreeing_noun", "articular_participle_with_prepositional_modifier",
                "repeated_article_with_nominal_head", "participle_in_direct_address",
                "articular_participle_with_embedded_object", "articular_participle_with_resumptive_pronoun",
                "preverbal_participial_series", "subject_participle_before_coordinated_predicate",
                "dative_or_genitive_object_participle",
                "coordinated_articular_infinitives",
                "preposition_with_bare_person_adjective", "indefinite_modifier_before_appositive_name",
                "repeated_article_with_prepositional_modifier", "articular_participle_with_own_object",
                "articular_participle_with_predicate",
                "paired_nominal_predicates", "separate_verbal_objects", "nominal_predicate_after_participle",
            }:
                return False
        if refine:
            row["review"] = [flag for flag in row["review"] if flag not in {
                f"verify_cross_verse_{feature}", f"verify_long_range_{feature}",
            }]
        record_context(self.rows, i, feature, value, rule, pattern, anchors, review, extended=self.extended)
        return True

    def adjective(self, i, role, pattern, anchors, *, refine=False):
        if not self.record(i, "adjective_role", role, "R06", pattern, anchors, "adjective_role", refine=refine):
            return False
        row = self.rows[i]
        subtype = row["features"].get("adjective_type")
        # An unmarked source adjective gives a plain subtype candidate. Its
        # unresolved lexical subtype flag remains visible.
        if subtype is None and self.pos[i] == "A-":
            subtype = "-"
        if subtype is not None and "-" not in self.agreement[i]:
            family = "AP" if role == "substantive" else "A-"
            case, number, gender = self.agreement[i]
            row["base_tag"] = f"{family}{subtype}{case}{gender}-{number}"
            row["features"]["family"] = family
            row["feature_rules"]["family"] = "R06"
        return True

    def article(self, i, scope, pattern, anchors, *, refine=False):
        return self.record(i, "article_scope", scope, "R10", pattern, anchors, "article_scope_and_function",
                           refine=refine)

    def controller(self, i, person, pattern, anchors):
        if not self.record(i, "controller_person", person, "R12", pattern, anchors, "participle_controller"):
            return False
        if person in ("1", "2"):
            row = self.rows[i]
            row["features"]["person"] = person
            row["feature_rules"]["person"] = "R12"
            if row["base_tag"]:
                row["base_tag"] = row["base_tag"][:6] + person + row["base_tag"][7:]
        return True

    def pronoun(self, i, person, pattern, anchors):
        if not self.record(i, "person", person, "R05", pattern, anchors, "pronoun_controller_and_person"):
            return
        row = self.rows[i]
        case, number, gender = self.agreement[i]
        row["features"]["family"] = "NP"
        row["feature_rules"]["family"] = "R05"
        row["base_tag"] = f"NP{case}{gender}{person}{number}"
        if "pronoun_or_adjective_function" in row["review"]:
            row["review"].remove("pronoun_or_adjective_function")
        row["review"].append("verify_pronoun_function_and_referent")

    def nominal_preposition(self, i):
        start = i - 1
        if start >= 0 and self.pos[start] == "RA" and self.agrees(start, i):
            start -= 1
        if (start >= 0 and self.pos[start] == "P-"
                and self.agreement[i][0] in governed_cases(self.lemmas[start])
                and all(consecutive(self.sources[j], self.sources[j + 1]) for j in range(start, i))):
            return start
        return None

    def competing_relative_reading(self, i, antecedent, verb):
        """Identify local reasons to leave the antecedent open."""
        if self.pos[antecedent] == "RP" and (
            self.agreement[antecedent][0] == "G"
            or self.lemmas[antecedent] == "αὐτός" and comma_boundary(self.sources[antecedent], self.sources[i])
        ):
            return True
        if self.agreement[antecedent][0] == "V" and self.parses[verb][0] != "2":
            return True
        genitive_start = antecedent - 1
        if genitive_start >= 0 and self.pos[genitive_start] == "RA" and self.agrees(genitive_start, antecedent):
            genitive_start -= 1
        if (self.agreement[antecedent][0] == "G" and genitive_start >= 0
                and self.pos[genitive_start] in {"N-", "RP", "A-"}
                and not (self.lemmas[genitive_start] == "ὄνομα"
                         and self.sources[antecedent]["lemma"][:1].isupper())):
            return True
        if (antecedent >= 2 and self.lemmas[antecedent - 1] == "καί"
                and self.pos[antecedent - 2] in ADJECTIVAL | {"N-", "RP"}
                and self.agrees(antecedent - 2, antecedent) and self.agreement[i][1] == "P"):
            return True
        if comma_boundary(self.sources[antecedent], self.sources[i]):
            if self.relative_embedded_object(antecedent):
                return True
            if (self.lemmas[verb] == "εἰμί"
                    and any(self.lemmas[j] in {"ἐντολή", "μάρτυς"}
                            for j in range(verb + 1, min(verb + 3, len(self.rows))))):
                return True
            if (self.agreement[antecedent][0] == "A" and self.agreement[i][0] == "N"
                    and self.lemmas[verb] == "λαμβάνω"):
                preceding = range(max(0, antecedent - 5), antecedent)
                if (any(self.lemmas[j] == "δίδωμι" for j in preceding if j in self.finite)
                        and any(self.pos[j] in {"RP", "N-"} and self.agreement[j] == "D" + self.agreement[i][1:]
                                for j in preceding)):
                    return True
        if (antecedent >= 2 and self.lemmas[antecedent - 1] == "καί"
                and self.agreement[i] == "NSN" and self.agreement[antecedent][0] == "D"
                and verb == i + 1 and self.lemmas[verb] == "εἰμί"
                and comma_boundary(self.sources[antecedent], self.sources[i])):
            return True
        prep = self.nominal_preposition(antecedent)
        if prep is not None:
            if any(self.pos[j] in ADJECTIVAL | {"N-", "RP"}
                   and self.agreement[j][1:] == self.agreement[i][1:]
                   for j in range(max(0, prep - 8), prep)):
                return True
            if (prep >= 2 and self.lemmas[prep - 1] == "καί" and self.agreement[i][0] == "N"
                    and self.lemmas[verb] == "εἰμί"):
                return True
        if self.agreement[i][0] != "N":
            return any(self.pos[j] == "N-" and self.agreement[j][0] == "N"
                       and self.lemmas[j] == self.lemmas[antecedent]
                       for j in range(i + 1, min(verb + 4, len(self.rows))))
        return False

    def relative_embedded_object(self, antecedent):
        part = antecedent - 1
        if part >= 0 and self.pos[part] == "RA" and self.agrees(part, antecedent):
            part -= 1
        if (part not in self.participles or self.agreement[antecedent][0] != "A"
                or self.parses[part][2] != "A" and self.lemmas[part] not in {"σέβομαι", "ἀσπάζομαι"}):
            return False
        return any(self.pos[n] in {"N-", "RP"} and self.agrees(n, part)
                   and self.agreement[n][1:] == self.agreement[antecedent][1:]
                   for n in range(max(0, part - 4), part))

    def relative(self, i, antecedent):
        finite = next((j for j in self.finite if i < j <= i + 6), None)
        if (self.pos[i] == "RR" and self.pos[antecedent] in {"N-", "RP", "RD"}
                and "-" not in self.agreement[i][1:] and self.agreement[i][1:] == self.agreement[antecedent][1:]
                and finite is not None
                and not (i + 1 < len(self.rows) and self.pos[i + 1] == "N-" and self.agrees(i, i + 1))):
            if self.competing_relative_reading(i, antecedent, finite):
                self.rows[i]["review"].append("verify_competing_relative_readings")
                return
            if self.record(i, "relative_antecedent", self.rows[antecedent]["id"], "R10",
                      "relative_clause_overt_antecedent", [antecedent], "relative_antecedent_and_attraction"):
                row = self.rows[i]
                row["review"].append("verify_relative_antecedent_and_case_attraction")
                if row["features"].get("relative_status") == "free_candidate":
                    row["review"].append("verify_competing_relative_readings")
            self.adjective(i, "substantive", "relative_clause_overt_antecedent", [antecedent])
            row = self.rows[i]
            verb = i + 1
            if (row["base_tag"] and row["base_tag"].startswith("APR")
                    and self.agreement[i][0] in "GD" and self.agreement[i][0] == self.agreement[antecedent][0]
                    and verb in self.finite and self.parses[verb][2] == "A"
                    and self.lemmas[verb] in {"γράφω", "ποιέω", "βλέπω", "ἔχω", "ὁράω"}
                    and not any(self.parses[j][4] == "A" and self.pos[j] in {"N-", "RP", "RA", "A-", "RD", "RI"}
                                for j in range(verb + 1, len(self.rows)))
                    and not any(self.pos[j] in {"RR", "C-"} for j in range(verb + 1, len(self.rows)))):
                if self.record(i, "relative_function_case", "A", "R10", "attracted_relative_object",
                               [antecedent, verb], "relative_antecedent_and_attraction"):
                    row["review"].append("verify_relative_argument_case")

    def nominal_person(self, n, part):
        """Return person when the overt noun or personal pronoun agrees."""
        if self.parses[n][4:6] != self.parses[part][4:6] or "-" in self.parses[n][4:6]:
            return None
        if self.pos[n] == "N-" and self.agrees(n, part):
            return "3"
        if self.pos[n] == "RP":
            personal = PRONOUNS.get(self.lemmas[n])
            if personal and personal[1]:
                return personal[0]
            if self.lemmas[n] == "αὐτός" and self.agrees(n, part):
                return "3"
        return None

    def absolute(self, start, stop, matrix):
        """Look for an overt genitive subject at the front of an adjunct."""
        if not start < stop or len(matrix) != 1:
            return
        verb = matrix[0]
        if verb >= stop and any(self.lemmas[j] in SUBORDINATE_MARKERS for j in range(start, verb)):
            return
        candidates = []
        window = range(start, min(start + 5, stop))
        for part in window:
            if (part not in self.participles or self.agreement[part][0] != "G"
                    or (part > start and self.pos[part - 1] == "RA" and self.agrees(part - 1, part))):
                continue
            for subject in window:
                person = self.nominal_person(subject, part)
                if (not person and self.pos[subject] in {"A-", "RD"} and self.agrees(subject, part)
                        and self.lemmas[subject] in QUANTIFIERS | {"τοσοῦτος"}
                        and not any(self.pos[j] in {"N-", "RA"} and self.agrees(j, subject)
                                    for j in range(start, min(stop, start + 8)))):
                    person = "3"
                if not person or (person != "3" and person == self.parses[verb][0]):
                    continue
                # Allow an article on the subject, postpositive particles and
                # bounded adjunct material. A preposition or another lexical
                # noun before either anchor makes the attachment uncertain.
                end = max(part, subject)
                intervening = [j for j in range(start, end) if j not in (part, subject)]
                if any(not (self.pos[j] == "D-"
                            or (self.pos[j] in {"C-", "X-"} and self.lemmas[j] in {"δέ", "τε", "καί", "οὖν"})
                            or (self.pos[j] == "RA" and self.agrees(j, subject))
                            or (self.pos[j] in {"RP", "RD"} and self.parses[j][4] in "AD"))
                       for j in intervening):
                    continue
                if any(self.lemmas[j] == self.lemmas[subject] and self.parses[j][4] == "N" for j in range(len(self.rows))):
                    continue
                candidates.append((part, subject, person, intervening))
        if len(candidates) == 1:
            part, subject, person, intervening = candidates[0]
            if self.controller(part, person, "genitive_absolute", [subject, verb, *intervening]):
                self.rows[part]["review"].append("verify_absolute_vs_dependent_genitive")
                if verb < start and any(self.pos[j] == "RR" or self.lemmas[j] in SUBORDINATE_MARKERS
                                        for j in range(max(0, verb - 6), verb)):
                    self.rows[part]["review"].append("verify_genitive_absolute_matrix_scope")

    def at_comma(self, comma_at, absolute_sides):
        left_finite = [v for v in self.finite if v < comma_at]
        right_finite = [v for v in self.finite if v >= comma_at]
        explanation = any(self.lemmas[j] == "γάρ" for j in range(comma_at, min(comma_at + 3, len(self.rows))))
        if absolute_sides[0] and not left_finite and not explanation:
            self.absolute(0, comma_at, right_finite)
        if absolute_sides[1] and not right_finite:
            self.absolute(comma_at, len(self.rows), left_finite)
        self.parallel_predicate_after_comma(comma_at)
        self.relative(comma_at, comma_at - 1)
        if comma_boundary(self.sources[comma_at - 1], self.sources[comma_at]):
            if comma_at + 7 == len(self.rows):
                self.enumerated_pair(comma_at, refine=True)
                self.enumerated_pair(comma_at + 4, refine=True)
            if comma_at == 1 and right_finite:
                self.isolated_vocative_adjective(0, [right_finite[0]])
                self.vocative_participle_with_imperative(0, right_finite[0])
            if comma_at == len(self.rows) - 1 and left_finite:
                self.isolated_vocative_adjective(comma_at, [left_finite[-1]])
                self.vocative_participle_with_imperative(comma_at, left_finite[-1])
        if self.references[comma_at - 1] == self.references[comma_at]:
            return
        # An oblique noun may be resumed by an agreeing article and adjective.
        # Require the noun just before the comma and no competing head in
        # the adjectival phrase. This covers appositional resumption as a
        # candidate without extending ordinary noun phrases through commas.
        n, a = comma_at - 1, comma_at
        if self.pos[n] == "N-" and self.pos[a] == "RA" and self.agrees(n, a) and self.agreement[n][0] in "AG":
            for adj in range(a + 1, min(a + 5, len(self.rows))):
                if self.pos[adj] == "A-" and self.agrees(n, a, adj):
                    if not any(self.pos[j] in {"RA", "N-"} and self.agrees(n, j)
                               for j in range(adj + 1, len(self.rows))):
                        self.article(a, "resumptive_modifier_article", "oblique_noun_resumed_after_comma", [n, adj])
                        self.adjective(adj, "attributive", "oblique_noun_resumed_after_comma", [n, a])
                    break
                adverb = self.pos[adj] == "D-" or (self.pos[adj] == "X-" and self.lemmas[adj] in ADVERBS)
                if not adverb and not (self.pos[adj] == "RP" and self.parses[adj][4] == "D"):
                    break
        # Also consider a participial adjunct with a single matching finite
        # verb on the opposite side and no competing overt nominative.
        if len(self.finite) == 1 and "RR" not in self.pos:
            verb = self.finite[0]
            i = comma_at if verb < comma_at else comma_at - 1
            matrix_clear = (absolute_sides[1] if verb < comma_at else
                            absolute_sides[0] and not explanation and self.lemmas[comma_at] not in {"εἰ", "ἐάν"})
            if (i in self.participles and self.agreement[i][0] == "N"
                    and matrix_clear
                    and 0 < abs(verb - i) <= 8 and self.parses[verb][5] == self.parses[i][5]
                    and not (i and self.pos[i - 1] == "RA") and not self.nominal_competitor(i)):
                if self.controller(i, self.parses[verb][0], "finite_subject_across_verse_comma", [verb]):
                    self.rows[i]["review"].append("verify_implicit_participle_controller")

    def article_and_verb_extensions(self):
        for a, category in enumerate(self.pos):
            if category != "RA":
                continue
            article_case, article_number, article_gender = self.agreement[a]
            n = a + 1
            if (n in self.participles and self.agrees(a, n) and "article_scope" not in self.rows[a]["features"]
                    and not any(j != n and self.pos[j] in {"N-", "RD"} and self.agrees(a, j)
                                for j in range(max(0, a - 5), min(n + 9, len(self.rows))))
                    and self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", ";", "?", "!"))):
                matrix = None
                if (a - 1 in self.finite and self.parses[a - 1][0] == "3"
                        and self.parses[a - 1][2] == "P" and self.parses[a - 1][5] == article_number):
                    matrix = a - 1
                else:
                    matrix = next((j for j in self.finite if n < j <= n + 8 and self.parses[j][0] == "3"
                                   and self.parses[j][5] == article_number), None)
                if (article_case == "N" and matrix is not None and not any(
                        self.pos[j] in {"RR", "C-"} or self.lemmas[j] in SUBORDINATE_MARKERS | {"κἄν", "εἰ"}
                        for j in range(n + 1, matrix))):
                    self.article(a, "headless_participle", "bounded_articular_participle", [n, matrix])
                    self.controller(n, "3", "bounded_articular_participle", [a, matrix])
                elif a and self.pos[a - 1] == "P-":
                    gov = governed_cases(self.lemmas[a - 1])
                    if article_case in gov:
                        self.article(a, "headless_participle", "bounded_articular_participle", [a - 1, n])
            if (article_case in "AGD" and (article_number, article_gender) == ("S", "N")
                    and a + 2 < len(self.rows)):
                # Permit a small number of clearly nonfinite modifiers
                # before the expected infinitive.
                for v in range(a + 1, min(a + 5, len(self.rows))):
                    if self.parses[v][3] == "N":
                        if v > a + 1 and "article_scope" not in self.rows[a]["features"]:
                            self.inherit_infinitive_case(a, v, "infinitive_with_intervening_modifiers",
                                                         list(range(a + 1, v)))
                        break
                    if not (self.pos[v] == "D-" or self.lemmas[v] in NEGATION
                            or (self.pos[v] == "RP" and self.parses[v][4] in "AD")):
                        break
            if (a and article_case in "AGD" and (article_number, article_gender) == ("S", "N")
                    and "article_scope" not in self.rows[a]["features"]
                    and self.pos[a - 1] == "P-" and n < len(self.rows)
                    and article_case in governed_cases(self.lemmas[a - 1])):
                subject = n + (self.pos[n] == "RA")
                infinitive = subject + 1
                if (infinitive < len(self.rows) and self.parses[infinitive][3] == "N"
                        and self.pos[subject] in {"N-", "RP"} and self.parses[subject][4] == "A"
                        and not self.agrees(a, subject)
                        and (subject == n or self.agrees(n, subject))):
                    self.inherit_infinitive_case(a, infinitive, "articular_infinitive_with_overt_subject",
                                                 [a - 1, *range(a + 1, infinitive)])
            if a + 2 >= len(self.rows):
                self.terminal_headless_article(a)
                continue
            if (article_case == "N" and article_gender in "MF" and "article_scope" not in self.rows[a]["features"]
                    and self.lemmas[a + 1] in {"δέ", "μέν"} and a + 2 in self.finite
                    and self.parses[a + 2][0] == "3" and self.parses[a + 2][5] == article_number
                    and not any(self.pos[j] in {"N-", "RA", "RD", "RP"} and self.parses[j][4:6] == self.parses[a][4:6]
                                for j in range(a + 3, len(self.rows)))):
                if self.article(a, "elliptical_subject", "article_with_elliptical_subject", [a + 1, a + 2]):
                    self.rows[a]["review"].append("verify_article_subject_vs_delayed_head")
            if (self.pos[a + 1] == "P-" and article_case == "N" and "-" not in self.agreement[a]
                    and "article_scope" not in self.rows[a]["features"] and (a == 0 or self.lemmas[a - 1] == "καί")):
                n = a + 2
                gov = governed_cases(self.lemmas[a + 1])
                determiner = []
                if self.pos[n] == "RA":
                    determiner = [n]
                    n += 1
                if (n + 1 in self.finite and self.pos[n] in {"N-", "RP"} and self.parses[n][4] in gov
                        and (not determiner or self.agrees(determiner[0], n))
                        and self.parses[n + 1][0] == "3" and self.parses[n + 1][5] == article_number
                        and not any(self.pos[j] in {"N-", "RA", "RD", "RP"} and self.parses[j][4:6] == self.parses[a][4:6]
                                    for j in range(n + 2, len(self.rows)))):
                    self.article(a, "headless_prepositional_phrase", "article_with_prepositional_phrase",
                            [a + 1, *determiner, n, n + 1])
            self.terminal_headless_article(a)
        for v in self.finite:
            if self.lemmas[v] not in {"εἰμί", "μέλλω"}:
                continue
            if self.lemmas[v] == "μέλλω":
                partners = [j for j in (v - 1, v + 1) if 0 <= j < len(self.rows) and self.parses[j][3] == "N"
                            and not (j and self.pos[j - 1] == "RA")]
                pattern = "mello_infinitive"
            else:
                partners = [j for j in (v - 1, v + 1)
                            if j in self.participles and self.agreement[j][0] == "N" and self.parses[j][5] == self.parses[v][5]
                            and not self.participle_has_article(j)]
                pattern = "copular_participle"
                if (v and self.lemmas[v - 1] in NEGATION and self.parses[v][0] == "3"
                        and not any(self.pos[j] in {"N-", "RP", "RD"} and self.agreement[j][0] == "N"
                                    for j in range(len(self.rows)))):
                    continue
            if len(partners) != 1 or len(self.finite) != 1:
                continue
            partner = partners[0]
            if any("periphrastic_partner" in self.rows[j]["features"] for j in (v, partner)):
                continue
            for j, other in ((v, partner), (partner, v)):
                if self.record(j, "periphrastic_partner", self.rows[other]["id"], "R15", pattern, [other],
                          "periphrastic_partner"):
                    self.rows[j]["review"].append("verify_periphrastic_vs_independent_predication")
        if (len(self.finite) == 1 and len(self.rows) >= 2 and self.lemmas[0] == "μή" and self.finite[0] == 1
                and self.parses[1][:2] == "2A" and self.parses[1][3] == "S"
                and self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((".", "·", "!"))):
            if self.record(1, "verbal_function", "prohibition", "R16", "direct_prohibition", [0],
                      "exceptional_verbal_function"):
                self.rows[1]["review"].append("verify_direct_vs_embedded_prohibition")

    def participle_has_article(self, part):
        before = part - 1
        if before >= 0 and self.lemmas[before] in POSTPOSITIVES:
            before -= 1
        return before >= 0 and self.pos[before] == "RA" and self.agrees(before, part)

    def inherit_infinitive_case(self, article, infinitive, pattern, preparation):
        if "case" in self.rows[infinitive]["features"]:
            return
        if not self.article(article, "infinitive", pattern, [*preparation, infinitive]):
            return
        case = self.agreement[article][0]
        self.set_infinitive_case(infinitive, case, pattern, [article, *preparation])

    def set_infinitive_case(self, index, case, pattern, anchors):
        token = self.rows[index]
        if self.record(index, "case", case, "R11", pattern, anchors, "articular_infinitive_case"):
            if token["base_tag"]:
                token["base_tag"] += case
            token["review"].append("verify_nonadjacent_article_scope")

    def coordinated_articular_infinitives(self):
        for i in range(3, len(self.rows)):
            if (self.parses[i][3] != "N" or self.parses[i - 2][3] != "N" or self.pos[i - 1] != "C-"
                    or self.lemmas[i - 1] not in {"καί", "ἤ"}
                    or self.rows[i - 2]["feature_rules"].get("case") != "R11"):
                continue
            case = self.rows[i - 2]["features"]["case"]
            articles = [a for a in range(max(0, i - 7), i - 2) if self.pos[a] == "RA"
                        and self.agreement[a] == case + "SN"
                        and self.rows[a]["features"].get("article_scope") == "infinitive"
                        and self.rows[i - 2]["id"] in self.rows[a].get("context", {}).get("article_scope", {}).get("tokens", [])]
            if len(articles) == 1:
                a = articles[0]
                self.set_infinitive_case(i, case, "coordinated_articular_infinitives", [a, i - 2, i - 1])

    def terminal_headless_article(self, a):
        if (self.agreement[a][0] not in "AN" or self.agreement[a][2] != "N"
                or "article_scope" in self.rows[a]["features"]
                or a + 1 >= len(self.rows)
                or not self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", ";"))):
            return
        tail = list(range(a + 1, len(self.rows)))
        if any(self.pos[j] in {"RA", "N-", "A-", "RD"} and self.agrees(a, j) for j in tail):
            return
        if len(tail) == 1 and self.pos[tail[0]] == "D-" and self.lemmas[tail[0]] in ADVERBS:
            scope = "headless_adverb"
        elif ((len(tail) == 1 and self.pos[tail[0]] in {"RP", "N-"} and self.parses[tail[0]][4] == "G")
              or (len(tail) == 2 and [self.pos[j] for j in tail] == ["RA", "N-"]
                  and self.parses[tail[0]][4] == "G" and self.agrees(*tail))):
            scope = "headless_genitive_phrase"
        else:
            return
        if self.article(a, scope, "terminal_headless_article", tail):
            self.rows[a]["review"].append("verify_ellipsis_vs_delayed_head")

    def relative_and_pronoun_extensions(self):
        for i, lemma in enumerate(self.lemmas):
            if self.pos[i] == "RR" and i:
                self.relative(i, i - 1)
            if (self.pos[i] == "RR" and lemma in {"ὅς", "ὅστις"} and self.agreement[i][0] == "N"
                    and i + 1 in self.finite
                    and (self.parses[i + 1][5] == self.parses[i][5]
                         or (self.agreement[i] == "NPN" and self.parses[i + 1][5] == "S"))
                    and not any(self.pos[j] in {"RA", "N-"} and self.agrees(i, j)
                                for j in range(i + 2, min(i + 5, len(self.rows))))):
                self.adjective(i, "substantive", "relative_finite_argument", [i + 1])
            if (self.pos[i] == "RR" and lemma in {"ὅς", "ὅστις"}
                    and self.agreement[i][0] == "A" and i + 1 < len(self.rows)):
                verb = i + 1
                if self.pos[verb] == "RP" and self.parses[verb][4] == "N":
                    verb += 1
                if (verb in self.finite and self.parses[verb][2] == "A" and self.lemmas[verb] in RELATIVE_OBJECT_VERBS
                        and not any(self.pos[j] in {"RA", "N-", "RP", "RD", "RI", "A-"} and self.parses[j][4] == "A"
                                    for j in range(verb + 1, len(self.rows)))):
                    self.adjective(i, "substantive", "relative_finite_argument", list(range(i + 1, verb + 1)))
            if (self.pos[i] == "RR" and lemma in {"ὅς", "ὅστις"} and "-" not in self.agreement[i]
                    and "relative_antecedent" not in self.rows[i]["features"]
                    and i + 1 < len(self.rows) and self.lemmas[i + 1] in {"ἄν", "ἐάν"}
                    and (i == 0 or (i == 1 and self.lemmas[0] in {"καί", "δέ"}))
                    and (relative_verb := next((j for j in self.finite if i + 1 < j <= i + 6
                                                and self.parses[j][3] == "S"), None)) is not None):
                if self.record(i, "relative_status", "free_candidate", "R10", "generic_modal_relative",
                          [i + 1, relative_verb], "relative_antecedent_and_attraction"):
                    self.adjective(i, "substantive", "generic_modal_relative", [i + 1, relative_verb])
                    self.rows[i]["review"].append("verify_free_relative_vs_overt_antecedent")
            if self.pos[i] == "A-" and lemma in QUANTIFIERS:
                if i + 2 < len(self.rows) and self.pos[i + 1:i + 3] == ["RA", "N-"] and self.agrees(i, i + 1, i + 2):
                    self.adjective(i, "attributive", "quantifier_with_articular_noun", [i + 1, i + 2])
                elif i >= 2 and self.pos[i - 2:i] == ["RA", "N-"] and self.agrees(i - 2, i - 1, i):
                    self.adjective(i, "attributive", "quantifier_with_articular_noun", [i - 2, i - 1])
            if (i >= 2 and self.pos[i] in {"A-", "RD"} and self.pos[i - 2:i] == ["P-", "RA"]
                    and self.agrees(i - 1, i) and i == len(self.rows) - 1
                    and self.sources[i]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", ";", "?", "!"))):
                cases = governed_cases(self.lemmas[i - 2])
                if cases and self.parses[i][4] in cases:
                    phrase = [i - 2, i - 1]
                    self.adjective(i, "substantive", "prep_article_substantive_adjective", phrase)
                    self.article(i - 1, "substantive_adjective", "prep_article_substantive_adjective", [i - 2, i])
            if lemma == "αὐτός" and self.pos[i] in {"RP", "A-"} and "-" not in self.agreement[i]:
                if i and self.pos[i - 1] == "RA" and self.agrees(i - 1, i):
                    if i + 1 < len(self.rows) and self.pos[i + 1] == "N-" and self.agrees(i, i + 1):
                        self.adjective(i, "attributive", "articular_identifying_autos", [i - 1, i + 1])
                        self.article(i - 1, "overt_noun", "articular_identifying_autos", [i, i + 1])
                    continue
                explicit = []
                for j in (i - 1, i + 1):
                    if 0 <= j < len(self.rows) and self.pos[j] == "RP" and self.parses[j][4:6] == self.parses[i][4:6]:
                        person = PRONOUNS.get(self.lemmas[j])
                        if person and person[1]:
                            explicit.append((j, person[0]))
                if len(explicit) == 1:
                    j, person = explicit[0]
                    self.pronoun(i, person, "autos_with_personal_pronoun", [j])
                elif self.agreement[i][0] != "G" and not explicit and (
                    (i + 2 < len(self.rows) and self.pos[i + 1:i + 3] == ["RA", "N-"] and self.agrees(i, i + 1, i + 2))
                    or (i >= 2 and self.pos[i - 2:i] == ["RA", "N-"] and self.agrees(i - 2, i - 1, i))
                ):
                    nominal = [i + 1, i + 2] if i + 2 < len(self.rows) and self.pos[i + 1:i + 3] == ["RA", "N-"] and self.agrees(i, i + 1, i + 2) else [i - 2, i - 1]
                    self.pronoun(i, "3", "intensive_autos_with_articular_noun", nominal)
                elif self.pos[i] == "RP" and self.agreement[i][0] == "N" and len(self.finite) == 1:
                    verb = self.finite[0]
                    if (0 < abs(verb - i) <= 2 and self.parses[verb][5] == self.parses[i][5]
                            and not any(j != i and self.pos[j] in {"N-", "RA", "RP", "RD"}
                                        and self.parses[j][4:6] == self.parses[i][4:6]
                                        for j in range(len(self.rows)))):
                        self.pronoun(i, self.parses[verb][0], "nominative_autos_with_finite", [verb])
                elif self.pos[i] == "RP" and self.agreement[i][0] in "AGD" and not explicit:
                    # A local oblique personal use needs a governing verb,
                    # preposition, or a noun whose possessor is expressed.
                    if i and (i - 1 in self.finite or self.pos[i - 1] == "P-"
                              or (self.agreement[i][0] == "G" and self.pos[i - 1] == "N-")):
                        self.pronoun(i, "3", "oblique_third_person_autos", [i - 1])
                    elif self.agreement[i][0] == "D":
                        self.anaphoric_dative_recipient(i)
            elif (self.pos[i] == "RP" and lemma in {"ἑαυτοῦ", "ἀλλήλων"} and "-" not in self.agreement[i]
                  and self.agreement[i][0] in "AD" and len(self.finite) == 1 and i - 1 == self.finite[0]
                  and len(self.participles) == 0 and not any(parse[3] == "N" for parse in self.parses)
                  and (lemma != "ἀλλήλων" or self.parses[i - 1][5] == "P")):
                self.pronoun(i, self.parses[i - 1][0], "reflexive_with_matrix_subject", [i - 1])
            elif (self.pos[i] == "RP" and lemma in {"ἑαυτοῦ", "ἀλλήλων"} and "-" not in self.agreement[i]
                  and i >= 2 and self.pos[i - 1] == "P-" and self.finite == [i - 2]
                  and self.parses[i][4] in governed_cases(self.lemmas[i - 1])
                  and not self.participles and not any(parse[3] == "N" for parse in self.parses)
                  and (lemma != "ἀλλήλων" or self.parses[i - 2][5] == "P")):
                self.pronoun(i, self.parses[i - 2][0], "reflexive_in_selected_preposition", [i - 2, i - 1])

    def anaphoric_dative_recipient(self, i):
        verb = i + 1
        if verb < len(self.rows) and self.lemmas[verb] in NEGATION | {"δέ", "γάρ", "οὖν"}:
            verb += 1
        if (verb in self.finite and self.lemmas[verb] in DATIVE_RECIPIENT_VERBS
                and not self.nominal_competitor(i)):
            self.pronoun(i, "3", "anaphoric_dative_recipient", list(range(i + 1, verb + 1)))

    def object_and_absolute_extensions(self):
        # Active verbs of perception/discovery can take an accusative object
        # with a supplementary participle. Require agreement and a bounded
        # order with an overt object. Only adverbs can intervene.
        for verb in self.finite:
            if self.parses[verb][2] == "A" and self.lemmas[verb] in OBLIQUE_OBJECT_CONTROL:
                self.oblique_object_participle(verb)
            if self.lemmas[verb] == "ἔχω" and self.parses[verb][2] == "A":
                self.object_state_after_have(verb)
            if self.lemmas[verb] not in OBJECT_CONTROL_VERBS | {"ἀκούω"} or self.parses[verb][2] != "A":
                continue
            start = verb + 1
            if start >= len(self.rows):
                continue
            self.object_participle_across_nominal_gap(verb)
            if self.lemmas[verb] == "ἀκούω":
                continue
            subject = start + (self.pos[start] == "RA")
            if start in self.participles and self.agreement[start][0] == "A":
                options = []
                if verb and self.nominal_preposition(verb - 1) is None:
                    if person := self.nominal_person(verb - 1, start):
                        options.append((person, [verb, verb - 1]))
                if start + 1 < len(self.rows):
                    obj = start + 1 + (self.pos[start + 1] == "RA")
                    if (obj < len(self.rows) and (obj == start + 1 or self.agrees(start + 1, obj))
                            and (person := self.nominal_person(obj, start))):
                        options.append((person, [verb, *range(start + 1, obj + 1)]))
                if len(options) == 1:
                    person, anchors = options[0]
                    if self.controller(start, person, "object_controlled_participle", anchors):
                        self.rows[start]["review"].append("verify_object_complement_attachment")
                continue
            for part in range(subject + 1, min(subject + 4, len(self.rows))):
                if (part in self.participles and self.agreement[part][0] == "A"
                        and (subject == start or self.agrees(start, subject))
                        and (person := self.nominal_person(subject, part))):
                    if self.controller(part, person, "object_controlled_participle", [verb, *range(start, part)]):
                        self.rows[part]["review"].append("verify_object_complement_attachment")
                    break
                if self.pos[part] != "D-":
                    break
        if len(self.finite) == 1:
            verb = self.finite[0]
            # Without a comma, positively identify the separate matrix
            # clause by its own subject or a syntactically impersonal verb.
            if verb >= 3 and self.pos[verb - 1] in {"N-", "RP"} and self.parses[verb - 1][4] == "N":
                self.absolute(0, verb - 1, self.finite)
            elif verb >= 2 and self.independent_genitive_matrix(verb):
                self.absolute(0, verb, self.finite)
            if (self.lemmas[verb] in {"ἔρχομαι", "εἰσέρχομαι", "ἐξέρχομαι", "πορεύομαι", "παραγίνομαι", "ἀπέρχομαι"}
                    and any(self.pos[j] in {"N-", "RP"} and self.parses[j][4:6] == "N" + self.parses[verb][5]
                            for j in range(max(0, verb - 5), verb))):
                self.absolute(verb + 1, len(self.rows), self.finite)
            self.temporal_genitive_tail(verb)

    def oblique_object_participle(self, verb):
        start = verb + 1
        if start + 1 >= len(self.rows):
            return
        obj = start + (self.pos[start] == "RA")
        part = obj + 1
        case = OBLIQUE_OBJECT_CONTROL[self.lemmas[verb]]
        if (part not in self.participles or self.agreement[part][0] != case
                or (obj > start and not self.agrees(start, obj))):
            return
        if person := self.nominal_person(obj, part):
            pattern = "dative_or_genitive_object_participle"
            if self.controller(part, person, pattern, [verb, *range(start, part)]):
                self.rows[part]["review"].append("verify_object_complement_attachment")

    def independent_genitive_matrix(self, verb):
        if any(self.pos[j] in {"N-", "RP"} and self.parses[j][4:6] == "N" + self.parses[verb][5]
               for j in range(verb + 1, min(verb + 5, len(self.rows)))):
            return True
        return (self.lemmas[verb] == "εἰμί" and self.parses[verb][:6] == "3PAI-S"
                and self.lemmas[verb - 1] in NEGATION
                and any(self.parses[j][3] == "N" for j in range(verb + 1, min(verb + 6, len(self.rows)))))

    def temporal_genitive_tail(self, verb):
        if verb >= len(self.rows) - 2:
            return
        n, part = len(self.rows) - 2, len(self.rows) - 1
        if (self.lemmas[n] in {"ὀψία", "ἡμέρα", "νύξ"} and self.pos[n] == "N-"
                and self.agreement[n][0] == "G" and part in self.participles
                and self.lemmas[part] in {"γίνομαι", "εἰμί"} and self.agrees(n, part)):
            self.absolute(n, len(self.rows), [verb])

    def object_state_after_have(self, verb):
        obj, part = verb + 1, verb + 2
        if (part not in self.participles or self.parses[part][1:3] not in {"XP", "XM"}
                or self.agreement[part][0] != "A" or self.pos[obj] != "RP"):
            return
        if person := self.nominal_person(obj, part):
            if self.controller(part, person, "object_controlled_participle", [verb, obj]):
                self.rows[part]["review"].append("verify_object_complement_attachment")

    def object_participle_across_nominal_gap(self, verb):
        start = verb + 1
        if self.pos[start] == "RA" and self.agreement[start][0] == "A":
            obj = start + 1
            while (obj < min(start + 4, len(self.rows)) and self.pos[obj] in ADJECTIVAL and self.agrees(start, obj)):
                obj += 1
            if obj >= len(self.rows) or self.pos[obj] != "N-" or not self.agrees(start, obj):
                return
        elif (self.pos[start] in {"N-", "RP"} or self.pos[start] == "RI" and self.lemmas[start] == "τις") and self.agreement[start][0] == "A":
            obj = start
        else:
            return
        part = obj + 1
        if part < len(self.rows) and self.pos[part] == "P-" and part + 1 < len(self.rows):
            prep = part
            head = prep + 1 + (self.pos[prep + 1] == "RA")
            if (head >= len(self.rows) or self.pos[head] not in {"N-", "RP"}
                    or self.agreement[head][0] not in governed_cases(self.lemmas[prep])
                    or self.agreement[head][0] == "A"
                    or (head > prep + 1 and not self.agrees(prep + 1, head))):
                return
            part = head + 1
        if part not in self.participles or self.agreement[part][0] != "A":
            return
        if part - obj == 1 and obj - start <= 1 and self.lemmas[verb] != "ἀκούω":
            return
        person = self.nominal_person(obj, part)
        if not person and self.pos[obj] == "RI" and self.agrees(obj, part):
            person = "3"
        if person:
            if self.controller(part, person, "object_participle_across_nominal_gap", [verb, *range(start, part)]):
                self.rows[part]["review"].append("verify_object_complement_attachment")

    def locally_bound_reflexives(self):
        for i, lemma in enumerate(self.lemmas):
            if (self.pos[i] != "RP" or lemma not in {"ἑαυτοῦ", "ἀλλήλων"} or self.agreement[i][0] not in "AD"
                    or "-" in self.agreement[i] or "person" in self.rows[i]["features"]):
                continue
            if i - 1 in self.participles:
                part = i - 1
                person = self.rows[part]["features"].get("controller_person")
                same_number = self.parses[part][5] == self.parses[i][5]
                if person and same_number and (lemma != "ἀλλήλων" or self.parses[part][5] == "P"):
                    self.pronoun(i, person, "reflexive_with_participial_subject", [part])
            elif len(self.finite) == 1:
                verb = self.finite[0]
                interveners = range(i + 1, verb)
                if (i < verb <= i + 6 and self.parses[verb][3] == "D" and self.parses[verb][5] == self.parses[i][5]
                        and (lemma != "ἀλλήλων" or self.parses[verb][5] == "P")
                        and not any(j in self.participles or self.parses[j][3] == "N" for j in range(i))
                        and not any(j in self.participles or self.pos[j] in {"C-", "RR"} or self.parses[j][3] == "N"
                                    for j in interveners)):
                    self.pronoun(i, self.parses[verb][0], "reflexive_before_imperative", [verb])

    def coordinated_adjectives(self):
        for first in range(1, len(self.rows)):
            if self.pos[first] != "A-":
                continue
            conjunction = first + 1
            members = [first]
            while (conjunction + 1 < min(first + 8, len(self.rows))
                   and self.pos[conjunction] == "C-" and self.lemmas[conjunction] in {"καί", "ἤ"}
                   and self.pos[conjunction + 1] == "A-" and self.agrees(first, conjunction + 1)):
                members.append(conjunction + 1)
                conjunction += 2
            if len(members) < 2:
                continue
            a = first - 1
            if (self.pos[a] == "RA" and conjunction < len(self.rows) and self.pos[conjunction] == "N-"
                    and self.agrees(a, first, conjunction)):
                head = conjunction
                pattern = "coordinated_attributive_adjectives"
                self.article(a, "overt_noun", pattern, [*range(first, head + 1)])
                for adj in members:
                    self.adjective(adj, "attributive", pattern, [a, *[j for j in range(first, head + 1) if j != adj]])
            elif (self.pos[a] == "RA" and a >= 2 and self.pos[a - 2:a] == ["RA", "N-"]
                  and self.agrees(a - 2, a - 1, a, first)
                  and (conjunction == len(self.rows) or self.pos[conjunction] not in {"RA", "N-"})):
                pattern = "coordinated_attributive_adjectives"
                self.article(a, "repeated_modifier_article", pattern, [a - 1, *members])
                for adj in members:
                    self.adjective(adj, "attributive", pattern, [a - 1, a, *[j for j in members if j != adj]])
            elif (a == 0 and self.pos[a] == "RA" and self.agrees(a, first) and self.agreement[a][0] == "N"
                  and self.finite == [conjunction] and conjunction == len(self.rows) - 1
                  and self.parses[conjunction][0] == "3" and self.parses[conjunction][5] == self.parses[a][5]
                  and self.lemmas[conjunction] != "εἰμί"):
                pattern = "coordinated_substantive_adjectives"
                self.article(a, "substantive_adjective", pattern, [*members, conjunction])
                for adj in members:
                    self.adjective(adj, "substantive", pattern, [a, *[j for j in members if j != adj], conjunction])
            elif (self.rows[first]["features"].get("adjective_role") == "predicative"
                  and (conjunction == len(self.rows) or self.pos[conjunction] not in {"RA", "N-"})):
                for adj in members[1:]:
                    self.adjective(adj, "predicative", "coordinated_predicate_adjectives", [first, adj - 1])

    def long_nominal_phrases(self):
        # An article can enclose agreeing modifiers or an embedded articular
        # genitive before its overt head.
        for i, category in enumerate(self.pos):
            if category != "RA":
                continue
            self.possessor_between_adjective_and_head(i)
            head = i + 1
            embedded = []
            if head + 1 < len(self.rows):
                if (self.pos[head] in {"RP", "N-"} and self.parses[head][4] == "G"
                        and self.pos[head + 1] == "N-" and not self.agrees(i, head)
                        and self.agrees(i, head + 1)):
                    self.article(i, "overt_noun", "articular_possessive_modifier", [head, head + 1])
                if self.pos[head] == "P-":
                    governed = governed_cases(self.lemmas[head])
                    complement = head + 1 + (self.pos[head + 1] == "RA")
                    if (complement + 1 < len(self.rows) and self.pos[complement] in {"RP", "N-"}
                            and self.parses[complement][4] in governed and self.pos[complement + 1] == "N-"
                            and self.agrees(i, complement + 1) and not self.agrees(i, complement)
                            and (complement == head + 1 or self.agrees(head + 1, complement))):
                        if i >= 2 and self.pos[i - 2:i] == ["RA", "N-"] and self.agrees(i - 2, i - 1, i):
                            self.article(i, "repeated_modifier_article", "repeated_article_with_prepositional_modifier",
                                         [i - 1, *range(head, complement + 1)])
                        elif (self.agreement[i][0] == "N" and i <= 2 and "εἰ" in self.lemmas[:i]
                              and complement + 2 == len(self.rows)):
                            self.article(i, "headless_prepositional_phrase", "article_with_prepositional_phrase",
                                         list(range(head, complement + 2)))
                            self.rows[i]["review"].append("verify_headless_phrase_vs_overt_nominal")
                        else:
                            self.article(i, "overt_noun", "articular_prepositional_modifier",
                                         list(range(head, complement + 2)))
            if (head + 1 < len(self.rows) and self.lemmas[head] in POSTPOSITIVES
                    and self.pos[head] in {"C-", "X-"}):
                following = head + 1
                if self.pos[following] == "N-" and self.agrees(i, following):
                    self.article(i, "overt_noun", "article_with_postpositive", [head, following])
                elif (self.pos[following] in ADJECTIVAL and following + 1 < len(self.rows)
                      and self.pos[following + 1] == "N-" and self.agrees(i, following, following + 1)):
                    self.article(i, "overt_noun", "article_with_postpositive", [head, following, following + 1])
                    self.adjective(following, "attributive", "article_with_postpositive", [i, head, following + 1])
            if (head + 1 < len(self.rows) and self.pos[head:head + 2] == ["RA", "N-"]
                    and self.agreement[i][0] in "NDA" and self.agreement[head][0] == "G"
                    and self.agrees(head, head + 1)):
                embedded = [head, head + 1]
                head += 2
            modifiers = []
            while (head < min(i + 5, len(self.rows)) and self.agrees(i, head)
                   and (self.pos[head] in ADJECTIVAL or head in self.participles)):
                modifiers.append(head)
                head += 1
            if ((not embedded and len(modifiers) < 2) or head >= len(self.rows) or self.pos[head] != "N-"
                    or not self.agrees(i, head)):
                continue
            if (not embedded and len(modifiers) == 2 and self.pos[modifiers[0]] == "A-"
                    and modifiers[1] in self.participles and self.lemmas[modifiers[1]] == "καλέω"
                    and self.parses[modifiers[1]][2] == "P" and head + 1 in self.finite
                    and self.lemmas[head + 1] == "εἰμί" and self.agreement[head][0] == "N"):
                adjective, part = modifiers
                pattern = "nominal_predicate_after_participle"
                self.article(i, "substantive_adjective", pattern, [adjective, part, head + 1])
                self.adjective(adjective, "substantive", pattern, [i, part, head + 1])
                self.controller(part, "3", pattern, [i, adjective])
                continue
            pattern = "article_embedded_genitive_noun" if embedded else "article_modifier_chain_noun"
            self.article(i, "overt_noun", pattern, [*embedded, *modifiers, head])
            for j in modifiers:
                if j in self.participles:
                    self.controller(j, "3", "articular_modifier_chain_participle", [i, *embedded, head])
                else:
                    self.adjective(j, "attributive", "article_modifier_chain_adjective", [i, *embedded, head])
        for i in range(2, len(self.rows)):
            # Postnominal demonstrative in predicate position, attached to the
            # overt articular noun. Allow one possessive genitive pronoun.
            n = i - 1
            possessive = []
            if self.pos[n] == "RP" and self.parses[n][4] == "G":
                possessive = [n]
                n -= 1
            if (n >= 1 and self.pos[n - 1:n + 1] == ["RA", "N-"] and self.pos[i] == "RD"
                    and self.lemmas[i] in {"οὗτος", "ὅδε", "ἐκεῖνος"}
                    and self.agrees(n - 1, n, i)):
                self.adjective(i, "attributive", "postnominal_demonstrative", [n - 1, n, *possessive])

    def possessor_between_adjective_and_head(self, article):
        adjective, possessor, noun = article + 1, article + 2, article + 3
        if noun >= len(self.rows) or self.pos[adjective] != "A-" or self.pos[noun] != "N-":
            return
        if (not self.agrees(article, adjective, noun) or self.pos[possessor] != "RP"
                or self.parses[possessor][4] != "G" or self.agrees(possessor, noun)
                or self.lemmas[adjective] in ADJECTIVES_WITH_COMPLEMENTS):
            return
        if self.lemmas[possessor] not in PRONOUNS and self.lemmas[possessor] not in {"αὐτός", "ἑαυτοῦ"}:
            return
        pattern = "possessor_between_adjective_and_head"
        if self.article(article, "overt_noun", pattern, [adjective, possessor, noun]):
            self.adjective(adjective, "attributive", pattern, [article, possessor, noun])

    def local_articles(self):
        for i, category in enumerate(self.pos):
            if category != "RA" or i + 1 == len(self.rows):
                continue
            next_index = i + 1
            if self.pos[next_index] == "N-" and self.agrees(i, next_index):
                self.article(i, "overt_noun", "article_noun", [next_index])
            elif self.parses[next_index][3] == "N" and self.rows[next_index]["feature_rules"].get("case") == "R11":
                self.article(i, "infinitive", "article_adjacent_infinitive", [next_index])
            elif (i + 2 < len(self.rows) and self.pos[i + 2] == "N-"
                  and self.agrees(i, next_index, i + 2)
                  and (self.pos[next_index] in ADJECTIVAL or next_index in self.participles)):
                if next_index in self.participles:
                    self.articular_participle_before_agreeing_noun(i, next_index, i + 2)
                elif self.enumerated_pair(i) or self.distributed_verb_objects(i):
                    continue
                else:
                    self.article(i, "overt_noun", "article_modifier_noun", [next_index, i + 2])
                    self.adjective(next_index, "attributive", "article_adjective_noun", [i, i + 2])
            elif (i >= 2 and self.pos[i - 2:i] == ["RA", "N-"]
                  and self.agrees(i - 2, i - 1, i, next_index)
                  and (self.pos[next_index] == "A-" or next_index in self.participles)):
                if self.article(i, "repeated_modifier_article", "article_noun_repeated_article_modifier",
                           [i - 2, i - 1, next_index]):
                    self.rows[i]["review"].append("verify_repeated_article_attachment")
                if next_index in self.participles:
                    self.controller(next_index, "3", "postposed_articular_participle", [i - 1, i])
                else:
                    self.adjective(next_index, "attributive", "postposed_articular_adjective", [i - 1, i])
            elif next_index in self.participles and self.agrees(i, next_index):
                self.repeated_participle_with_nominal_head(i, next_index)

    def enumerated_pair(self, i, *, refine=False):
        first = i - 4 if self.lemmas[i + 1] == "ἕτερος" else i
        if first < 0 or first + 6 >= len(self.rows) or first == 0:
            return False
        pair = next((j for j in range(max(1, first - 10), first)
                     if self.lemmas[j] == "δύο" and self.pos[j - 1] == "N-"
                     and self.agreement[j - 1][1:] == "P" + self.agreement[first][2]), None)
        if (self.pos[first:first + 7] != ["RA", "A-", "N-", "C-", "RA", "A-", "N-"]
                or self.lemmas[first + 1:first + 6:2] != ["εἷς", "καί", "ἕτερος"]
                or not self.agrees(first, first + 1, first + 4, first + 5)
                or self.agreement[first][:2] != "NS"
                or pair is None):
            return False
        pattern = "paired_nominal_predicates"
        self.article(i, "substantive_adjective", pattern, [pair - 1, pair, i + 1, i + 2], refine=refine)
        self.adjective(i + 1, "substantive", pattern, [pair - 1, pair, i, i + 2], refine=refine)
        return True

    def distributed_verb_objects(self, i):
        verb = i + 3
        if (i > 0 and i - 1 in self.participles and self.lemmas[i - 1] == "ἀγαπάω"
                and self.parses[i - 1][2] == "A" and verb in self.finite
                and self.lemmas[i + 1:verb + 1] == ["ἕτερος", "νόμος", "πληρόω"]
                and self.agreement[i][0] == "A"):
            pattern = "separate_verbal_objects"
            self.article(i, "substantive_adjective", pattern, [i - 1, i + 1, verb])
            self.adjective(i + 1, "substantive", pattern, [i - 1, i, verb])
            return True
        return False

    def articular_participle_before_agreeing_noun(self, article, part, noun):
        if self.articular_naming_participle(article, part, noun):
            return
        if (self.agreement[noun][0] == "A" and self.parses[part][2] == "A"
                and self.lemmas[part] in {"πωλέω", "ἀγοράζω"}
                and noun + 2 < len(self.rows) and self.lemmas[noun + 1] == "καί"
                and self.pos[noun + 2] == "N-" and self.agreement[noun + 2][0] == "A"
                and not self.agrees(noun, noun + 2)):
            pattern = "articular_participle_with_own_object"
            if self.article(article, "headless_participle", pattern, list(range(part, noun + 3))):
                self.controller(part, "3", pattern, [article, noun, noun + 2])
            return
        if (self.lemmas[part] == "γίνομαι" and article and self.pos[article - 1] == "N-"
                and self.agrees(article - 1, article)):
            pattern = "articular_participle_with_predicate"
            if self.article(article, "repeated_modifier_article", pattern, [article - 1, part, noun]):
                self.controller(part, "3", pattern, [article - 1, article])
            return
        if (self.lemmas[part] == "δοκέω" and noun + 1 < len(self.rows)
                and self.lemmas[noun + 1] == "εἰμί" and self.parses[noun + 1][3] == "N"):
            pattern = "articular_participle_with_predicate"
            if self.article(article, "headless_participle", pattern, [part, noun, noun + 1]):
                self.controller(part, "3", pattern, [article, noun + 1])
            return
        if (self.agreement[article][0] == "N"
                and (noun + 1 in self.finite and self.lemmas[noun + 1] == "εἰμί"
                     or article == 0 and self.lemmas[part] == "εἰμί")):
            self.rows[article]["review"].append("verify_nominal_predicate_vs_attribution")
            return
        self.article(article, "overt_noun", "article_modifier_noun", [part, noun])
        self.controller(part, "3", "articular_participle_modifies_noun", [article, noun])

    def articular_naming_participle(self, article, part, label):
        label_is_name = self.sources[label]["lemma"][:1].isupper() or self.lemmas[label] == "χριστός"
        if (self.lemmas[part] not in {"λέγω", "καλέω", "ἐπικαλέω"}
                or self.parses[part][2] not in "MP" or not label_is_name):
            return False
        anchors = [part, label]
        controller = article - 1
        pattern = "articular_naming_participle"
        if controller >= 0 and self.pos[controller] == "N-" and self.agrees(article, controller):
            if self.article(article, "repeated_modifier_article", pattern, [controller, *anchors]):
                self.controller(part, "3", pattern, [article, controller])
        else:
            self.article(article, "headless_participle", pattern, anchors)
        self.rows[article]["review"].append("verify_named_complement_and_article_scope")
        return True

    def repeated_participle_with_nominal_head(self, article, part):
        before = article - 1
        if before < 1:
            return
        head = before
        if self.pos[before] == "RP" and self.parses[before][4] == "G":
            head -= 1
        if head < 1 or not self.agrees(head, article):
            return
        determiner = head - 1
        if self.pos[head] == "N-" and self.pos[determiner] in ADJECTIVAL and self.agrees(determiner, head):
            determiner -= 1
        if determiner < 0 or self.pos[determiner] != "RA" or not self.agrees(determiner, head):
            return
        pattern = "repeated_article_with_nominal_head"
        if self.pos[head] == "A-" and head == before:
            if any(self.pos[j] == "N-" and self.agrees(j, head)
                   for j in range(max(0, determiner - 3), min(part + 5, len(self.rows)))):
                return
            self.article(determiner, "substantive_adjective", pattern, [head, article, part])
            self.adjective(head, "substantive", pattern, [determiner, article, part])
        elif self.pos[head] != "N-":
            return
        if self.article(article, "repeated_modifier_article", pattern, [*range(determiner, article), part]):
            self.controller(part, "3", pattern, [head, article])
            self.rows[article]["review"].append("verify_repeated_article_attachment")

    def longer_articular_participles(self):
        for a, category in enumerate(self.pos):
            if category != "RA" or not self.agreement[a][0] in "NAGD":
                continue
            second = a + 1
            if second >= len(self.rows):
                continue
            if self.pos[second] == "P-" and second + 1 < len(self.rows):
                h = second + 1 + (self.pos[second + 1] == "RA")
                part = h + 1
                if (part in self.participles and self.agrees(a, part) and not self.agrees(a, h)
                        and self.pos[h] in {"N-", "RP"}
                        and self.agreement[h][0] in governed_cases(self.lemmas[second])
                        and (h == second + 1 or self.agrees(second + 1, h))
                        and not any(j != a and self.pos[j] in {"N-", "RA", "RD"} and self.agrees(a, j)
                                    for j in range(max(0, a - 4), min(part + 6, len(self.rows))))):
                    pattern = "articular_participle_with_prepositional_modifier"
                    anchors = list(range(second, part + 1))
                    if self.article(a, "headless_participle", pattern, anchors):
                        self.controller(part, "3", pattern, [a, *anchors[:-1]])
            if second + 3 < len(self.rows) and self.pos[second:second + 2] == ["RA", "N-"]:
                obj, part, head = second + 1, second + 2, second + 3
                if (self.agreement[obj][0] == "A" and self.agrees(second, obj) and not self.agrees(a, obj)
                        and part in self.participles and self.parses[part][2] == "A"
                        and self.pos[head] == "N-" and self.agrees(a, part, head)):
                    pattern = "articular_participle_with_embedded_object"
                    if self.article(a, "overt_noun", pattern, [second, obj, part, head]):
                        self.controller(part, "3", pattern, [a, obj, head])
            if (second in self.participles and self.agrees(a, second) and self.agreement[a][0] == "N"
                    and second + 2 < len(self.rows) and second + 1 in self.finite
                    and self.parses[second + 1][0] in {"1", "2"}
                    and self.pos[second + 2] == "RP" and self.lemmas[second + 2] == "αὐτός"
                    and self.agreement[a][1:] == self.agreement[second + 2][1:]
                    and self.agreement[second + 2][0] in "AD"):
                pattern = "articular_participle_with_resumptive_pronoun"
                if self.article(a, "headless_participle", pattern, [second, second + 1, second + 2]):
                    self.controller(second, "3", pattern, [a, second + 2])
                    self.rows[a]["review"].append("verify_nominative_resumption")

    def noun_controlled_oblique_participles(self):
        for part in sorted(self.participles):
            if self.agreement[part][0] not in "AGD" or part == 0 or "controller_person" in self.rows[part]["features"]:
                continue
            head = part - 1
            if self.pos[head] == "A-" and self.agrees(head, part):
                head -= 1
            if (head < 1 or self.pos[head] != "N-" or not self.agrees(head, part)
                    or self.pos[head - 1] not in {"RA", "V-", "C-"}
                    or (self.pos[head - 1] == "RA" and not self.agrees(head - 1, head))
                    or self.nominal_preposition(head) is not None
                    or any(j != head and self.pos[j] in {"N-", "RP", "RD"} and self.agrees(j, part)
                           for j in range(max(0, head - 4), min(part + 4, len(self.rows))))):
                continue
            if self.pos[head - 1] == "C-" and self.lemmas[head - 1] not in {"καί", "ὡς", "ὥσπερ"}:
                continue
            if (self.lemmas[head - 1] in {"ὡς", "ὥσπερ"}
                    and any(self.pos[j] == "N-" and self.agreement[j][1:] == self.agreement[head][1:]
                            for j in range(max(0, head - 7), head - 1))):
                continue
            anchors = list(range(head - 1, part))
            if self.controller(part, "3", "oblique_participle_with_agreeing_noun", anchors):
                self.rows[part]["review"].append("verify_modifier_supplement_or_absolute")

    def bounded_articular_adjectives(self):
        for a, category in enumerate(self.pos[:-1]):
            if category != "RA" or "article_scope" in self.rows[a]["features"]:
                continue
            i = a + 1
            case, number, _ = self.agreement[a]
            if (self.pos[i] in {"A-", "RD", "RI"} and self.agrees(a, i)
                    and not any(j not in (a, i) and self.pos[j] in {"N-", "RA", "RD"} and self.agrees(a, j)
                                for j in range(max(0, a - 3), min(i + 7, len(self.rows))))):
                following = next((j for j in self.finite if i < j <= i + 5), None)
                preceding = a - 1
                if (case == "N" and following is not None and self.parses[following][0] == "3"
                        and self.parses[following][5] == number and self.lemmas[following] != "εἰμί"
                        and not any(self.pos[j] in {"RR", "C-"} for j in range(i + 1, following))):
                    anchors = [following]
                elif (preceding >= 0 and self.pos[preceding] == "P-" and case in governed_cases(self.lemmas[preceding])
                      and (i + 1 == len(self.rows) or self.pos[i + 1] in {"P-", "D-"} or i + 1 in self.finite
                           or self.parses[i + 1][4] == "G")):
                    anchors = [preceding]
                else:
                    continue
                if self.article(a, "substantive_adjective", "bounded_articular_adjective", [i, *anchors]):
                    self.adjective(i, "substantive", "bounded_articular_adjective", [a, *anchors])
            elif (case == "N" and self.lemmas[i] in {"δέ", "μέν"} and i + 2 in self.finite
                  and i + 1 in self.participles and self.agrees(a, i + 1)
                  and self.parses[i + 2][0] == "3" and self.parses[i + 2][5] == number
                  and not any(self.pos[j] in {"N-", "RA", "RD", "RP"} and self.agrees(a, j)
                              for j in range(i + 2, len(self.rows)))):
                if self.article(a, "elliptical_subject_with_participle", "elliptical_subject_with_participle",
                                [i, i + 1, i + 2]):
                    self.controller(i + 1, "3", "elliptical_subject_with_participle", [a, i + 2])
                    self.rows[a]["review"].append("verify_article_substantivization_vs_anaphora")

    def argument_position_articular_nominals(self):
        if not self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", ";", "?", "!")):
            return
        for a, category in enumerate(self.pos[:-1]):
            if category != "RA" or "article_scope" in self.rows[a]["features"]:
                continue
            k = a + 1
            while (k < min(a + 3, len(self.rows))
                   and (self.pos[k] == "D-" or self.lemmas[k] in POSTPOSITIVES)):
                k += 1
            if (k == len(self.rows) or not self.agrees(a, k)
                    or (self.pos[k] not in ADJECTIVAL and k not in self.participles)
                    or any(j not in (a, k) and self.pos[j] in {"N-", "RA", "RD"} and self.agrees(a, j)
                           for j in range(max(0, a - 4), min(k + 9, len(self.rows))))):
                continue
            case = self.agreement[a][0]
            before = a - 1
            if before >= 0 and self.pos[before] == "P-" and case in governed_cases(self.lemmas[before]):
                slot = before
            elif before in self.finite and case == "A" and self.lemmas[before] != "εἰμί":
                slot = before
            elif (case == "N" and len(self.finite) == 1 and k - 2 <= self.finite[0] <= k + 6
                  and self.parses[self.finite[0]][5] == self.parses[a][5]
                  and self.parses[self.finite[0]][0] == "3"):
                slot = self.finite[0]
            elif (case == "N" and k == len(self.rows) - 1 and a >= 1 and self.pos[a - 1] == "A-"
                  and self.agrees(a - 1, a) and self.lemmas[a - 1] == "μακάριος"):
                slot = a - 1
            else:
                continue
            pattern = "argument_position_articular_nominal"
            scope = "headless_participle" if k in self.participles else "substantive_adjective"
            if self.article(a, scope, pattern, [*range(a + 1, k + 1), slot]):
                self.rows[a]["review"].append("verify_ellipsis_vs_delayed_head")
                if k not in self.participles:
                    self.adjective(k, "substantive", pattern, [a, slot])

    def copular_and_articular_subjects(self):
        # A bounded copular clause with an overt subject and an unarticulated
        # descriptive adjective. Identifying predicates remain a review category.
        if len(self.finite) == 1 and self.lemmas[self.finite[0]] == "εἰμί" and self.parses[self.finite[0]][0] == "3":
            verb = self.finite[0]
            for offset, a, n, adj in ((-2, 0, 1, 3), (-3, 0, 1, 2), (-1, 2, 3, 0)):
                start = verb + offset
                if start < 0 or start + 4 > len(self.rows):
                    continue
                a, n, adj = start + a, start + n, start + adj
                if (self.pos[a] == "RA" and self.pos[n] == "N-" and self.pos[adj] == "A-"
                        and self.agrees(a, n, adj) and self.agreement[n][0] == "N"
                        and self.parses[verb][5] == self.parses[n][5]
                        and self.lemmas[adj] not in CARDINALS and self.lemmas[adj] not in ORDINALS
                        and "adjective_role" not in self.rows[adj]["features"]
                        and not any(self.pos[j] in {"RA", "N-"} and self.agrees(adj, j)
                                    for j in range(start + 4, len(self.rows)))):
                    if self.adjective(adj, "predicative", "copula_with_overt_subject", [a, n, verb]):
                        self.rows[adj]["review"].append("verify_predicate_quality_vs_identity")

        if (len(self.rows) >= 3 and self.pos[0] == "RA" and self.finite == [2]
                and self.agrees(0, 1) and self.agreement[0][0] == "N"
                and self.parses[2][0] == "3" and self.parses[2][5] == self.parses[1][5]
                and self.lemmas[2] != "εἰμί"
                and not any(self.pos[j] in {"RA", "N-", "RP", "RD"}
                            and self.parses[j][4:6] == self.parses[1][4:6] for j in range(3, len(self.rows)))
                and self.sources[-1]["text"].translate(APPARATUS_MARKS).endswith((".", "·", ";", "?", "!"))):
            if self.pos[1] in {"A-", "RD"}:
                self.article(0, "substantive_adjective", "articular_adjective_subject", [1, 2])
                self.adjective(1, "substantive", "articular_adjective_subject", [0, 2])
            elif 1 in self.participles:
                self.article(0, "headless_participle", "articular_participle_subject", [1, 2])
                self.controller(1, "3", "articular_participle_subject", [0, 2])

    def copular_descriptors(self):
        copulas = [i for i, lemma in enumerate(self.lemmas)
                   if lemma == "εἰμί" and (i in self.finite or self.parses[i][3] == "N")]
        if len(copulas) != 1 or len(self.finite) > 1:
            return
        verb = copulas[0]
        infinitive = self.parses[verb][3] == "N"
        case = "A" if infinitive else "N"
        for adj in range(max(0, verb - 2), min(verb + 3, len(self.rows))):
            if (self.pos[adj] != "A-" or self.agreement[adj][0] != case
                    or self.lemmas[adj] in CARDINALS | ORDINALS
                    or (adj and self.pos[adj - 1] == "RA")
                    or (adj + 1 < len(self.rows) and self.pos[adj + 1] == "N-" and self.agrees(adj, adj + 1))):
                continue
            subjects = [j for j in range(max(0, verb - 2), min(verb + 3, len(self.rows)))
                        if self.nominal_person(j, adj) and
                        (infinitive or self.nominal_person(j, adj) == self.parses[verb][0])]
            if len(subjects) == 1 and abs(subjects[0] - adj) <= 2:
                anchors = [subjects[0], verb]
            elif (not subjects and not infinitive and self.parses[verb][0] in "12"
                  and self.parses[adj][5] == self.parses[verb][5] and abs(adj - verb) == 1):
                anchors = [verb]
            else:
                continue
            if self.adjective(adj, "predicative", "copular_descriptor", anchors):
                self.rows[adj]["review"].append("verify_predicate_quality_vs_identity")

    def become_with_adjectival_predicate(self):
        if len(self.finite) != 1:
            return
        verb = self.finite[0]
        adj = verb - 1
        if (self.lemmas[verb] != "γίνομαι" or self.parses[verb][0] != "3" or adj < 2
                or self.pos[adj] != "A-" or self.agreement[adj][0] != "N"
                or self.parses[adj][5] != self.parses[verb][5] or self.pos[adj - 1] == "RA"):
            return
        nouns = [i for i in range(max(1, adj - 5), adj)
                 if self.pos[i - 1:i + 1] == ["RA", "N-"] and self.agrees(i - 1, i, adj)]
        if (len(nouns) != 1
                or any(self.pos[i] in {"RR", "C-"} or self.parses[i][3] in "NP"
                       for i in range(nouns[0] + 1, adj))
                or any(self.pos[i] in {"RA", "N-", "RD"} and self.agrees(i, adj)
                       for i in range(verb + 1, len(self.rows)))):
            return
        if self.adjective(adj, "predicative", "become_with_adjectival_predicate", [nouns[0], verb]):
            self.rows[adj]["review"].append("verify_predicate_quality_vs_identity")

    def parallel_predicate_after_comma(self, boundary):
        trailing = range(boundary, len(self.rows))
        if len(trailing) == 1:
            adj = boundary
        elif len(trailing) == 2 and self.lemmas[boundary] in NEGATION:
            adj = boundary + 1
        else:
            return
        if self.pos[adj] != "A-":
            return
        for previous in range(boundary - 1, max(-1, boundary - 3), -1):
            if self.rows[previous]["features"].get("adjective_role") == "predicative" and self.agrees(previous, adj):
                self.adjective(adj, "predicative", "asyndetic_predicate_adjective", [previous])
                break
            if self.lemmas[previous] != "εἰμί":
                break

    def other_adjective_evidence(self):
        for i, lemma in enumerate(self.lemmas):
            if self.pos[i] == "RD" and lemma in {"οὗτος", "ὅδε", "ἐκεῖνος"}:
                self.demonstrative_equative_subject(i)
            if (self.pos[i] == "RD" and lemma in {"οὗτος", "ὅδε", "ἐκεῖνος"}
                    and i + 2 < len(self.rows) and self.pos[i + 1:i + 3] == ["RA", "N-"] and self.agrees(i, i + 1, i + 2)):
                self.adjective(i, "attributive", "preposed_demonstrative", [i + 1, i + 2])
            if self.pos[i] in {"A-", "RD", "RI"} and "-" not in self.agreement[i]:
                case, number, _ = self.agreement[i]
                left, right = i - 1, i + 1
                if (self.pos[i] == "RI" and lemma in {"τις", "τίς", "ποῖος", "πόσος", "ποταπός"}
                        and right < len(self.rows) and self.pos[right] == "N-" and self.agrees(i, right)
                        and (left < 0 or not (self.pos[left] == "N-" and self.agrees(left, i)))):
                    self.pronominal_nominal_attachment(i, right)
                if (self.pos[i] == "RI" and lemma == "τις" and case == "N" and right in self.finite
                        and self.parses[right][0] == "3" and self.parses[right][5] == number
                        and (i == 0 or self.lemmas[left] in {"εἰ", "ἐάν", "δέ"})
                        and not self.nominal_competitor(i)):
                    self.adjective(i, "substantive", "indefinite_subject_in_clause", [right])
                if self.pos[i] == "A-" and lemma in QUANTIFIERS and i + 2 < len(self.rows):
                    if (self.pos[right] == "RA" and self.agrees(i, right, i + 2)
                            and (i + 2 in self.participles or
                                 self.rows[right]["features"].get("article_scope") == "substantive_adjective")):
                        self.adjective(i, "attributive", "quantifier_with_articular_nominal", [right, i + 2])
                if self.pos[i] == "A-" and lemma in PARTITIVE_HEADS and i == len(self.rows) - 1:
                    prep = left - (left >= 0 and self.lemmas[left] in POSTPOSITIVES)
                    if (prep >= 0 and self.pos[prep] == "P-" and case in governed_cases(self.lemmas[prep])
                            and self.sources[i]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", ";"))):
                        self.adjective(i, "substantive", "preposition_with_standalone_quantifier",
                                       list(range(prep, i)))
                if lemma in PARTITIVE_HEADS and right < len(self.rows):
                    n = right + (self.pos[right] == "RA")
                    if (case in "ADN" and n < len(self.rows) and self.pos[n] in {"N-", "RP"} and self.parses[n][4:6] == "GP"
                            and (n == right or self.agrees(right, n))):
                        self.adjective(i, "substantive", "partitive_genitive_argument", list(range(right, n + 1)))
                if (self.pos[i] == "A-" and lemma in {"οὐδείς", "μηδείς", "ἕκαστος", "πᾶς", "πολύς"}
                        and case == "N" and right in self.finite and self.parses[right][5] == number
                        and self.parses[right][0] == "3"
                        and (i == 0 or self.lemmas[i - 1] in {"καί", "γάρ", "δέ"})
                        and not any(self.pos[j] in {"RA", "N-", "RP", "RD"} and self.agrees(i, j)
                                    for j in range(right + 1, len(self.rows)))):
                    self.adjective(i, "substantive", "quantifier_standalone_argument", [right])
                if left >= 0 and right < len(self.rows) and case in "AGD":
                    # An oblique agreeing pair immediately after a preposition
                    # cannot introduce an independent finite predication.
                    noun, prep = (right, left) if self.pos[right] == "N-" else (left, left - 1)
                    if (prep >= 0 and self.pos[noun] == "N-" and self.pos[prep] == "P-" and self.agrees(i, noun)
                            and lemma not in ADJECTIVES_WITH_COMPLEMENTS):
                        governed = governed_cases(self.lemmas[prep])
                        if case in governed:
                            self.adjective(i, "attributive", "prepositional_noun_modifier", [prep, noun])
                    if (self.pos[i] == "A-" and self.pos[right] == "N-" and self.agrees(i, right)
                            and lemma not in ADJECTIVES_WITH_COMPLEMENTS
                            and not (self.pos[left] == "N-" and self.agrees(left, i))
                            and self.pos[left] not in {"RA", "A-", "P-", "C-"} and not any(self.lemmas[j] == "εἰμί" for j in self.finite)
                            and not (right + 1 < len(self.rows) and self.pos[right + 1] == "N-" and self.agrees(i, right + 1))):
                        self.adjective(i, "attributive", "anarthrous_oblique_modifier", [right])
                if self.pos[i] == "A-" and left >= 0 and case in "AGD":
                    if (self.pos[left] == "N-" and self.agrees(left, i)
                            and lemma not in ADJECTIVES_WITH_COMPLEMENTS
                            and not (right < len(self.rows) and self.pos[right] in {"N-", "RA"} and self.agrees(i, right))
                            and (left == 0 or self.pos[left - 1] != "A-")):
                        self.adjective(i, "attributive", "postnominal_descriptor", [left])
                if (i >= 2 and self.pos[i - 1] == "RA" and self.agrees(i - 1, i)
                        and case == "A" and i - 2 in self.finite and self.lemmas[i - 2] != "εἰμί"
                        and i == len(self.rows) - 1
                        and self.sources[i]["text"].translate(APPARATUS_MARKS).endswith((",", ".", "·", ";", "?", "!"))):
                    self.adjective(i, "substantive", "articular_object_adjective", [i - 2, i - 1])
                    self.article(i - 1, "substantive_adjective", "articular_object_adjective", [i - 2, i])
                typed = self.rows[i]["features"].get("adjective_type")
                if (self.pos[i] in {"RD", "RI"} and typed in {"D", "T"} and (i == 0 or self.lemmas[i - 1] in {"γάρ", "δέ"})
                        and right in self.finite and (case == "A" or
                            (case == "N" and self.parses[right][5] == number and self.parses[right][0] == "3"))
                        and not any(self.pos[j] in {"RA", "N-"} and self.agrees(i, j)
                                    for j in range(right + 1, min(right + 5, len(self.rows))))):
                    self.adjective(i, "substantive", "demonstrative_or_interrogative_argument", [right])
                if (self.pos[i] in {"RD", "RI"} and left >= 0 and self.pos[left] == "P-" and case in "AGD"
                        and (right in self.finite or right == len(self.rows)
                             or (self.pos[right] == "N-" and not self.agrees(i, right)))):
                    governed = governed_cases(self.lemmas[left])
                    if case in governed:
                        self.adjective(i, "substantive", "preposition_standalone_pronominal", [left])

    def pronominal_nominal_attachment(self, i, noun):
        lemma = self.lemmas[i]
        if (lemma == "τις" and i >= 2 and self.lemmas[i - 1] in POSTPOSITIVES
                and self.pos[i - 2] in {"N-", "A-"} and self.agrees(i - 2, i)
                and self.sources[noun]["lemma"][:1].isupper()):
            self.adjective(i, "attributive", "indefinite_modifier_before_appositive_name", [i - 2, i - 1])
            return
        verb = next((j for j in self.finite if noun < j <= noun + 4), None)
        case = self.agreement[i][0]
        copula = self.lemmas[verb] if verb is not None else None
        nominal_question = lemma == "τίς" and case == "N" and copula in {None, "εἰμί", "γίνομαι"}
        copular_indefinite = lemma == "τις" and case == "N" and copula == "εἰμί"
        possible_prepositional_object = (lemma == "τις" and i and self.pos[i - 1] == "P-"
                                         and any(self.lemmas[j] == "ἔχω" for j in self.finite if 0 < i - j <= 3))
        if nominal_question or copular_indefinite or possible_prepositional_object:
            self.rows[i]["review"].append("verify_pronominal_modifier_vs_independent_argument")
            return
        self.adjective(i, "attributive", "pronominal_noun_modifier", [noun])

    def demonstrative_equative_subject(self, i):
        verb, article = i + 1, i + 2
        if (article >= len(self.rows) or verb not in self.finite or self.lemmas[verb] != "εἰμί"
                or self.pos[article] != "RA" or self.agreement[article][0] != "N"
                or self.agreement[i][0] != "N" or self.parses[i][5] != self.parses[verb][5]
                or self.parses[verb][0] != "3" or self.parses[article][5] != self.parses[i][5]):
            return
        if i and self.pos[i - 1] in {"RA", "N-"} and self.agrees(i - 1, i):
            return
        self.adjective(i, "substantive", "demonstrative_equative_subject", [verb, article])

    def subject_participles(self):
        for i in sorted(self.participles):
            if "controller_person" in self.rows[i]["features"] or (i and self.pos[i - 1] == "RA"):
                continue
            case, number, _ = self.agreement[i]
            if number == "-":
                continue
            # First/second personal pronouns have no gender slot.
            if case == "N" and i and self.pos[i - 1] == "RP" and self.parses[i - 1][4:6] == case + number:
                personal = PRONOUNS.get(self.lemmas[i - 1])
                if personal and personal[1]:
                    self.controller(i, personal[0], "adjacent_nominative_pronoun", [i - 1])
                    continue
            if case != "N" or len(self.finite) != 1:
                continue
            verb = self.finite[0]
            if (self.extended and "RR" not in self.pos and self.parses[verb][5] == number
                and abs(verb - i) <= 6 and not any(self.pos[j] == "C-" and self.lemmas[j] not in POSTPOSITIVES
                                                  for j in range(min(i, verb), max(i, verb)))):
                subjects = [(j, self.nominal_person(j, i)) for j in range(max(0, i - 4), min(i + 5, len(self.rows)))
                            if j != i and self.pos[j] in {"N-", "RP"}]
                subjects = [(j, p) for j, p in subjects if p]
                if len(subjects) == 1 and subjects[0][1] == self.parses[verb][0]:
                    subject, person = subjects[0]
                    if (self.lemmas[verb] == "εἰμί" and subject == verb - 1 and self.pos[subject] == "N-"
                            and subject > 0 and self.pos[subject - 1] == "RD" and self.agrees(subject - 1, i)):
                        subject = subject - 1
                    if not any(self.pos[j] == "C-" and self.lemmas[j] not in POSTPOSITIVES
                               for j in range(min(i, subject), max(i, subject))):
                        if self.controller(i, person, "overt_subject_participle", [subject, verb]):
                            self.rows[i]["review"].append("verify_overt_subject_attachment")
                        continue
            start, end = sorted((i, verb))
            # For nonadjacent control, cross at most four intervening tokens.
            # Permit only adverbs/negation or one explicit prepositional phrase.
            gap = range(start + 1, end)
            government = GOVERNMENT.get(self.lemmas[start + 1]) if gap else None
            simple_pp = (len(gap) in (2, 3) and self.pos[gap.start] == "P-" and government
                         and self.pos[end - 1] == "N-" and self.parses[end - 1][4] == government
                         and (len(gap) == 2 or (self.pos[end - 2] == "RA" and self.agrees(end - 2, end - 1))))
            local_gap = (self.extended and 1 <= len(gap) <= 4
                         and (simple_pp or all(self.pos[j] == "D-" or self.lemmas[j] in NEGATION for j in gap)))
            if ((not gap or local_gap)
                    and self.parses[self.finite[0]][5] == number and "RR" not in self.pos
                    and not self.nominal_competitor(i)):
                pattern = "finite_subject_across_licensed_gap" if gap else "adjacent_finite_subject"
                if self.controller(i, self.parses[verb][0], pattern, [verb, *gap]):
                    self.rows[i]["review"].append("verify_implicit_participle_controller")

    def connected_nominative_participles(self):
        if not self.finite or "RR" in self.pos:
            return
        verb = self.finite[0]
        if verb < 1 or self.parses[verb][5] == "-":
            return
        if len(self.finite) > 1:
            later = self.finite[1]
            if not any(self.pos[j] == "C-" and self.lemmas[j] in {"καί", "δέ", "ἵνα", "ὅτι", "ὅπως"}
                       for j in range(verb + 1, later)):
                return
        tail = verb - 1
        if (tail not in self.participles or self.agreement[tail][0] != "N"
                or self.parses[tail][5] != self.parses[verb][5] or (tail and self.pos[tail - 1] == "RA")):
            return
        candidates = [j for j in range(max(0, tail - 6), tail) if j in self.participles and self.agrees(j, tail)]
        if self.nominal_competitor(tail):
            return
        person = self.parses[verb][0]
        if len(self.finite) > 1:
            if self.controller(tail, person, "subject_participle_before_coordinated_predicate", [verb]):
                self.rows[tail]["review"].append("verify_coordination_scope")
        for part in candidates:
            if ((not part or self.pos[part - 1] != "RA")
                    and all(self.pos[j] in {"N-", "RP", "RA", "A-", "D-", "P-"} or j in self.participles
                            or self.lemmas[j] in {"καί", "δέ", "τε"} for j in range(part + 1, tail))):
                if self.controller(part, person, "preverbal_participial_series", [tail, verb]):
                    self.rows[part]["review"].append("verify_participial_series_scope")

    def marked_subclause_participles(self):
        introducers = {"ὅτι", "ἵνα", "ὅπως", "ἐάν", "ὅταν", "ὅτε", "διότι"}
        boundaries = [i for i, lemma in enumerate(self.lemmas) if lemma in introducers and self.pos[i] == "C-"]
        if not boundaries or len(self.finite) < 2:
            return
        for marker, end in zip(boundaries, [*boundaries[1:], len(self.rows)]):
            verbs = [v for v in self.finite if marker < v < end]
            if len(verbs) != 1 or "RR" in self.pos[marker + 1:end]:
                continue
            verb = verbs[0]
            for i in sorted(self.participles):
                if (not marker < i < end or self.agreement[i][0] != "N" or self.parses[i][5] != self.parses[verb][5]
                        or abs(verb - i) > 4 or self.pos[i - 1] == "RA"):
                    continue
                gap = range(min(i, verb) + 1, max(i, verb))
                if not all(self.pos[j] == "D-" or self.lemmas[j] in NEGATION for j in gap):
                    continue
                subjects = [j for j in range(marker + 1, end)
                            if self.pos[j] in {"N-", "RP", "RD"} and self.parses[j][4:6] == self.parses[i][4:6]]
                if len(subjects) > 1 or (subjects and self.nominal_person(subjects[0], i) != self.parses[verb][0]):
                    continue
                if self.controller(i, self.parses[verb][0], "participle_in_marked_subclause",
                                   [marker, verb, *subjects]):
                    self.rows[i]["review"].append("verify_subclause_extent_and_controller")

    def direct_address(self):
        for marker in range(len(self.rows) - 1):
            if self.lemmas[marker] != "ὦ" or self.pos[marker] not in {"I-", "X-"}:
                continue
            for i in range(marker + 1, min(marker + 5, len(self.rows))):
                if self.pos[i] == "C-" and self.lemmas[i] == "καί":
                    continue
                if not (self.pos[i] in {"N-", "RA", "A-"} or i in self.participles):
                    break
                if self.agreement[i][0] != "V":
                    break
                record_context(self.rows, i, "address_marker", self.rows[marker]["id"],
                               "R12", "explicit_vocative_marker", [marker], "direct_address", extended=True)
                if i in self.participles:
                    self.controller(i, "2", "participle_in_direct_address", [marker])
            if marker + 1 == len(self.rows) - 1:
                self.isolated_vocative_adjective(marker + 1, [marker])
        for i in sorted(self.participles):
            if i and self.agreement[i][0] == "V" and self.pos[i - 1] == "N-" and self.agrees(i - 1, i):
                self.controller(i, "2", "participle_in_direct_address", [i - 1])

    def vocative_participle_with_imperative(self, i, verb):
        if (i in self.participles and self.agreement[i][0] == "V"
                and self.parses[verb][0] == "2" and self.parses[verb][3] == "D"
                and self.parses[verb][5] == self.parses[i][5]):
            self.controller(i, "2", "participle_in_direct_address", [verb])

    def isolated_vocative_adjective(self, i, anchors):
        if self.pos[i] == "A-" and self.agreement[i][0] == "V":
            self.adjective(i, "substantive", "isolated_vocative_adjective", anchors)


def contextual_segment(rows: list[dict], *, extended: bool = False, comma_at=None,
                       absolute_sides=(True, True)) -> None:
    scope = GreekContext(rows, extended=extended)
    if comma_at is not None:
        scope.at_comma(comma_at, absolute_sides)
        return
    if extended:
        scope.article_and_verb_extensions()
        scope.relative_and_pronoun_extensions()
        scope.object_and_absolute_extensions()
        scope.coordinated_adjectives()
        scope.long_nominal_phrases()
        scope.longer_articular_participles()
    scope.local_articles()
    scope.copular_and_articular_subjects()
    if extended:
        scope.coordinated_articular_infinitives()
        scope.copular_descriptors()
        scope.become_with_adjectival_predicate()
        scope.bounded_articular_adjectives()
        scope.argument_position_articular_nominals()
        scope.other_adjective_evidence()
        scope.noun_controlled_oblique_participles()
    scope.subject_participles()
    if extended:
        scope.marked_subclause_participles()
        scope.connected_nominative_participles()
        scope.direct_address()


def contextual_parallel_participles(rows):
    for i in range(2, len(rows)):
        row = rows[i]
        parse = row["source"]["parsing"]
        connector = i - 1
        if greek_key(rows[connector]["source"]["lemma"]) in NEGATION:
            connector -= 1
        conjunction = rows[connector]["source"]
        if (parse[3] != "P" or "controller_person" in row["features"]
                or connector < 1 or conjunction["pos"] != "C-"
                or greek_key(conjunction["lemma"]) not in {"καί", "ἤ"}):
            continue
        previous = connector - 1
        if previous and rows[previous]["source"]["pos"] in {"N-", "RP"}:
            candidate = rows[previous - 1]
            evidence = candidate.get("context", {}).get("controller_person", {})
            if rows[previous]["id"] in evidence.get("tokens", []):
                previous -= 1
        if parse[4] == "G" and rows[previous]["source"]["parsing"][3] != "P":
            for j in range(previous - 1, max(-1, previous - 6), -1):
                if rows[j + 1]["source"]["pos"] not in {"RA", "N-", "RP", "A-", "D-"}:
                    break
                candidate = rows[j]
                if candidate.get("context", {}).get("controller_person", {}).get("pattern") == "genitive_absolute":
                    previous = j
                    break
        other = rows[previous]
        person = other["features"].get("controller_person")
        other_parse = other["source"]["parsing"]
        if not person or other_parse[3] != "P" or "-" in parse[4:7] or parse[4:7] != other_parse[4:7]:
            continue
        record_context(rows, i, "controller_person", person, "R12", "coordinated_participle_controller",
                       list(range(previous, i)), "participle_controller", extended=True)
        if person in {"1", "2"}:
            row["features"]["person"] = person
            row["feature_rules"]["person"] = "R12"
            if row["base_tag"]:
                row["base_tag"] = row["base_tag"][:6] + person + row["base_tag"][7:]
        row["review"].append("verify_participial_coordination")


def contextual_personal_participle_series(segment, chunks):
    """Connect comma-delimited participial adjuncts to an overt personal subject."""
    if len(chunks) < 2 or len(segment) > 45:
        return
    context = GreekContext(segment, extended=True)
    if len(context.finite) != 1 or "RR" in context.pos:
        return
    verb = context.finite[0]
    person, number = context.parses[verb][0], context.parses[verb][5]
    if person not in {"1", "2"} or context.parses[verb][3] not in {"D", "I"}:
        return
    subjects = [i for i in range(verb) if context.pos[i] == "RP" and context.parses[i][4:6] == "N" + number
                and PRONOUNS.get(context.lemmas[i]) == (person, True)]
    if len(subjects) != 1:
        return
    subject = subjects[0]
    if any(context.pos[i] == "C-" and context.lemmas[i] not in {"καί", "δέ", "γάρ", "τέ", "τε", "οὖν"}
           for i in range(subject + 1, verb)):
        return
    if any(context.pos[i] in {"RA", "N-", "RP", "RD"} and context.parses[i][4:6] == "N" + number
           for i in range(subject + 1, verb)):
        return
    for part in sorted(context.participles):
        if (subject < part < verb and context.parses[part][4:6] == "N" + number
                and context.controller(part, person, "personal_subject_participial_series", [subject, verb])):
            segment[part]["review"].append("verify_participial_series_scope")


def contextual_numbered_nominals(segment, starts):
    """Find numbered predicate labels that share an explicitly stated head."""
    if len(starts) < 4:
        return
    context = None
    for chunk, (start, end) in enumerate(zip(starts, starts[1:])):
        if end - start < 5 or greek_key(segment[end - 2]["source"]["lemma"]) != "πρῶτος":
            continue
        if context is None:
            context = GreekContext(segment, extended=True)
        determiner, head, article, ordinal, label = range(end - 5, end)
        if (context.pos[determiner:end] != ["RA", "N-", "RA", "A-", "N-"]
                or context.agreement[head][:2] != "NS"
                or not context.agrees(determiner, head, article, ordinal)
                or context.agreement[label][:2] != "NS"):
            continue
        members = [(article, ordinal, label)]
        continuation = zip(starts[chunk + 1:], starts[chunk + 2:], ORDINAL_SEQUENCE[1:])
        for left, right, expected in continuation:
            if (right - left != 3 or context.pos[left:right] != ["RA", "A-", "N-"]
                    or context.lemmas[left + 1] != expected or not context.agrees(head, left, left + 1)
                    or context.agreement[left + 2][:2] != "NS"
                    or not comma_boundary(context.sources[left - 1], context.sources[left])):
                break
            members.append((left, left + 1, left + 2))
        # A label of a different gender confirms the predicate structure.
        if len(members) < 3 or all(context.agrees(head, name) for _, _, name in members):
            continue
        pattern = "numbered_predicates_with_shared_head"
        for article, ordinal, label in members:
            explicit = article == head + 1
            scope = "repeated_modifier_article" if explicit else "substantive_adjective"
            role = "attributive" if explicit else "substantive"
            context.article(article, scope, pattern, [head, ordinal, label], refine=True)
            context.adjective(ordinal, role, pattern, [head, article, label], refine=True)


def apply_context(segment: list[dict], prior=()) -> None:
    starts = [0]
    starts.extend(i for i in range(1, len(segment))
                  if not consecutive(segment[i - 1]["source"], segment[i]["source"]))
    starts.append(len(segment))
    chunks = [segment[a:b] for a, b in zip(starts, starts[1:]) if a != b]
    for chunk in chunks:
        for _, verse in groupby(chunk, lambda row: row["source"]["reference"]):
            contextual_segment(list(verse))
        contextual_segment(chunk, extended=True)
        contextual_function_words(chunk, segment[-1]["source"])
        contextual_voice_evidence(chunk)
    has_finite = [any(is_finite(row["source"]["parsing"]) for row in chunk) for chunk in chunks]
    for i, (left, right) in enumerate(zip(chunks, chunks[1:])):
        # With finite verbs on both sides of an adjunct, a comma alone
        # cannot establish which clause it belongs to.
        allow_left = i == 0 or not has_finite[i - 1]
        allow_right = i + 2 == len(chunks) or not has_finite[i + 2]
        contextual_segment(left + right, extended=True, comma_at=len(left),
                           absolute_sides=(allow_left, allow_right))
    for chunk in chunks:
        contextual_parallel_participles(chunk)
    contextual_personal_participle_series(segment, chunks)
    contextual_numbered_nominals(segment, starts)
    for chunk in chunks:
        if any(greek_key(row["source"]["lemma"]) in {"ἑαυτοῦ", "ἀλλήλων"} for row in chunk):
            GreekContext(chunk, extended=True).locally_bound_reflexives()
    contextual_negative_addition(segment)
    contextual_correlatives(segment)
    contextual_conjunctions(chunks, prior)
    contextual_command_series(segment)
    contextual_passage_discourse(segment, prior)
    contextual_impersonal_dei(segment)
    contextual_semitic_expressions(segment)


def paradigm_witnesses(files):
    """Index positive active and present-infinitive evidence from MorphGNT."""
    witnesses = {}
    infinitives = {}
    ordinals = Counter()
    for path in files:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                values = line.split()
                if len(values) != len(COLUMNS):
                    continue
                reference, pos, parse, _, _, normalized, lemma = values
                ordinals[reference] += 1
                if pos != "V-" or not PARSING.fullmatch(parse):
                    continue
                token = f"{reference}.{ordinals[reference]}"
                key = greek_key(lemma)
                if parse[2] == "A":
                    tense = TENSE.get(parse[1], parse[1])
                    witnesses.setdefault((key, tense), token)
                if parse[1] == "P" and parse[3] == "N":
                    forms = infinitives.setdefault((key, parse[2]), {})
                    forms.setdefault(greek_key(normalized), token)
    return witnesses, infinitives


def citation_candidate(row, profile, infinitives):
    source = row["source"]
    lemma = greek_key(source["lemma"])
    parse = source["parsing"]
    if source["pos"] != "V-":
        return
    form = greek_key(source["word"])
    witness = None
    if lemma == "δέω" and parse[:4] == "3PAI" and form == "δεῖ":
        candidate, evidence = "δεῖ", "impersonal_lexeme_by_inflection"
    elif profile == "innovating":
        headword = unicodedata.normalize("NFD", lemma)
        headword = "".join(c for c in headword if not unicodedata.combining(c))
        voices = ("M", "P") if headword.endswith("μαι") else ("A",)
        forms = {}
        for voice in voices:
            forms.update(infinitives.get((lemma, voice), {}))
        if len(forms) != 1 or lemma == "δέω":
            return
        candidate, witness = next(iter(forms.items()))
        evidence = "attested_present_infinitive"
    else:
        return
    row["features"]["target_lemma_candidate"] = candidate
    row["feature_rules"]["target_lemma_candidate"] = "R19"
    row["lemma_evidence"] = {"pattern": evidence}
    if witness:
        row["lemma_evidence"]["token"] = witness
    row["review"].append("verify_target_citation_form")


def token_order(token_id):
    ref, ordinal = token_id.split(".")
    return ref, int(ordinal)


def contextual_tag(row):
    """Serialize a simple tag's independently recorded construction features."""
    features = row["features"]
    components = features.get("crasis_component_tags")
    if components:
        return "&".join(components)
    base = row["base_tag"]
    if base is None:
        return None

    tag = base
    scope = features.get("article_scope", "")
    if scope.startswith("headless_"):
        tag += "+"
    if features.get("relative_status") == "free_candidate" and "relative_antecedent" not in features:
        tag = "-" + tag
    correlative = row.get("context", {}).get("correlative_partner")
    if (correlative and correlative["pattern"] == "repeated_correlative_marker"
            and token_order(row["id"]) < token_order(features["correlative_partner"])):
        tag += "+"
    partner = features.get("periphrastic_partner")
    if partner:
        tag = tag + "+" if token_order(row["id"]) < token_order(partner) else "+" + tag

    if scope == "elliptical_subject":
        tag += f"^APD{features['case']}{features['gender']}-{features['number']}"
    elif case := features.get("relative_function_case"):
        tag += f"^{base[:3]}{case}{base[4:]}"
    elif features.get("verbal_function") == "prohibition":
        tag += "^VM" + base[2:]
    return tag if tag != base else None


def contextual_targets(source):
    """Report the eligible source populations for the main review queues."""
    pos = source["pos"]
    if pos in ADJECTIVAL:
        yield "adjective_role", {"adjective_role"}
    if pos == "RA":
        yield "article_scope", {"article_scope"}
    if source["parsing"][3] == "P":
        yield "participle_controller", {"controller_person"}
    if pos == "C-":
        yield "conjunctive_type", {"conjunctive_type"}
    if pos == "P-":
        yield "governed_case", {"governed_case"}
    if pos == "RR":
        yield "relative_reference", {"relative_antecedent", "relative_status"}


def sbl_word_key(word):
    return greek_key(word.replace("'", "’").replace("ʼ", "’"))


def aligned_paragraph_starts(source, xml_dir):
    """Read editorial paragraph starts from whole-verse aligned Greek words."""
    source_words = defaultdict(list)
    with source.open(encoding="utf-8") as stream:
        for line in stream:
            columns = line.split()
            if len(columns) != len(COLUMNS) or not re.fullmatch(r"[0-9]{6}", columns[0]):
                raise ValueError(f"{source}: invalid MorphGNT row")
            source_words[columns[0]].append(sbl_word_key(columns[4]))
    if not source_words:
        return set(), Counter()
    book = next(iter(source_words))[:2]
    if not 1 <= int(book) <= len(SBL_BOOKS):
        raise ValueError(f"{source}: unknown SBLGNT book {book}")
    xml = xml_dir / (SBL_BOOKS[int(book) - 1] + ".xml")
    edition_words = defaultdict(list)
    boundaries = set()
    reference = None
    for child in ET.parse(xml).getroot().findall("p"):
        first_word = True
        for node in child.iter():
            if node.tag == "verse-number":
                match = re.search(r"([0-9]+):([0-9]+)$", node.get("id", ""))
                if match is None:
                    raise ValueError(f"{xml}: verse number without chapter and verse")
                chapter, verse = map(int, match.groups())
                reference = f"{book}{chapter:02}{verse:02}"
            elif node.tag == "w" and node.text and reference:
                edition_words[reference].append(sbl_word_key(node.text))
                if first_word:
                    boundaries.add((reference, len(edition_words[reference])))
                    first_word = False
    aligned = {ref for ref, words in source_words.items() if words == edition_words.get(ref)}
    matches = {f"{ref}.{ordinal}" for ref, ordinal in boundaries if ref in aligned}
    counts = Counter(aligned_verses=len(aligned), aligned_tokens=sum(len(source_words[ref]) for ref in aligned),
                     aligned_paragraph_starts=len(matches),
                     unaligned_paragraph_starts=len(boundaries) - len(matches))
    return matches, counts


def read_source_rows(path, verse_ordinals):
    with path.open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            values = line.split()
            if (len(values) != len(COLUMNS) or not re.fullmatch(r"[0-9]{6}", values[0])
                    or values[1] not in POS_CODES or not PARSING.fullmatch(values[2])):
                raise ValueError(f"{path}:{line_number}: invalid MorphGNT row")
            source = dict(zip(COLUMNS, values))
            reference = source["reference"]
            verse_ordinals[reference] += 1
            yield {"source": source, "id": f"{reference}.{verse_ordinals[reference]}",
                   "source_file": path.name, "source_line": line_number, "source_row": line.rstrip("\r\n")}


def record_named_places(rows, places):
    """Keep source witnesses for place names that explicitly include their region."""
    for i in range(1, len(rows) - 2):
        place, article, region = (row["source"] for row in rows[i:i + 3])
        if ([place["pos"], article["pos"], region["pos"]] != ["N-", "RA", "N-"]
                or region["parsing"][4] != "G" or article["parsing"][4:7] != region["parsing"][4:7]
                or not all(source["lemma"][:1].isupper() for source in (place, region))):
            continue
        prep = i - (2 if i >= 2 and rows[i - 1]["source"]["pos"] == "RA" else 1)
        preposition = rows[prep]["source"]
        if preposition["pos"] != "P-" or greek_key(preposition["lemma"]) not in {"ἐν", "εἰς", "ἐκ", "ἀπό"}:
            continue
        key = (greek_key(place["lemma"]), greek_key(region["lemma"]))
        places.setdefault(key, (rows[i], rows[i + 2]))


def annotate(files: list[Path], output: Path, profile: str, paragraph_xml: Path | None = None) -> dict:
    totals = Counter()
    by_pos = Counter()
    review = Counter()
    contextual = Counter()
    cross_verse = Counter()
    long_range = Counter()
    lemma_candidates = Counter()
    foreign_tokens = Counter()
    no_tag_by_pos = Counter()
    no_tag_lemmas = {pos: Counter() for pos in POS_CODES}
    no_tag_reasons = Counter()
    tag_status = Counter()
    feature_coverage = Counter()
    per_book = {}
    layout = Counter()
    paragraph_crossings = Counter()
    verse_ordinals = Counter()
    active_forms, infinitives = paradigm_witnesses(files)
    with ((output / "annotations.jsonl").open("w", encoding="utf-8") as sink,
          (output / "needs-tag-review.jsonl").open("w", encoding="utf-8") as queue):
        for path in files:
            book = Counter()
            previous = None
            prior = ()
            segment = []
            history = deque(maxlen=TOPIC_HISTORY)
            source_rows = read_source_rows(path, verse_ordinals)
            lookahead = deque()
            narrative_witnesses = {}
            named_places = {}
            paragraph_starts = set()
            if paragraph_xml is not None:
                paragraph_starts, stats = aligned_paragraph_starts(path, paragraph_xml)
                layout.update(stats)

            def flush_segment(next_row=None):
                nonlocal prior
                apply_context(segment, prior)
                if any(row["source"]["pos"] == "C-" and greek_key(row["source"]["lemma"]) in PASSAGE_CONNECTORS
                       and (not row["base_tag"] or greek_key(row["source"]["lemma"]) == "οὖν") for row in segment):
                    preceding = list(history)
                    local_history = preceding[-PASSAGE_HISTORY:]
                    passage = local_history + segment
                    local_start = len(local_history)
                    if len(preceding) > PASSAGE_HISTORY and any(
                        greek_key(left["source"]["lemma"]) == "ἔχω" and right["source"]["pos"] == "C-"
                        and greek_key(right["source"]["lemma"]) == "οὖν" and not right["base_tag"]
                        for left, right in zip(segment, segment[1:])
                    ):
                        PassageConjunctions(preceding + segment, paragraph_starts).resume_argument_with_named_topic(
                            len(preceding))
                    pending = {greek_key(row["source"]["lemma"]) for row in segment
                               if row["source"]["pos"] == "C-" and not row["base_tag"]}
                    separator = previous["text"].translate(APPARATUS_MARKS)
                    quotation = (next_row is not None and separator.endswith("·")
                                 and ("οὖν" in pending or greek_key(previous["lemma"]) == "γάρ"
                                      and "γάρ" in pending))
                    split_question = (next_row is not None and separator.endswith((";", "?"))
                                      and greek_key(previous["lemma"]) == "οὖν" and "οὖν" in pending)
                    interrupted_inference = next_row is not None and separator.endswith("—") and "οὖν" in pending
                    temporal = next_row is not None and separator.endswith(("—", "·")) and "ὡς" in pending
                    if temporal:
                        lookahead.extend(islice(source_rows, max(0, CONJUNCTION_LOOKAHEAD - 1 - len(lookahead))))
                        preview = islice(lookahead, CONJUNCTION_LOOKAHEAD - 1)
                        extended = PassageConjunctions([*passage, next_row, *preview], paragraph_starts)
                        extended.interrupted_temporal_frame(local_start, len(passage) - 1)
                        extended.split_hypothetical_comparison(local_start, len(passage) - 1)
                        extended.split_temporal_speech(local_start, len(passage) - 1)
                    PassageConjunctions(passage, paragraph_starts).resolve_passage(local_start, narrative_witnesses)
                    if quotation or split_question or interrupted_inference:
                        lookahead.extend(islice(source_rows, max(0, QUOTATION_LOOKAHEAD - 1 - len(lookahead))))
                        preview = islice(lookahead, QUOTATION_LOOKAHEAD - 1)
                        extended = PassageConjunctions([*passage, next_row, *preview], paragraph_starts)
                        extended.resolve_after_editorial_separator(local_start, len(passage) - 1)
                    if "οὖν" in pending and any(row["source"]["pos"] == "C-" and not row["base_tag"]
                                                and greek_key(row["source"]["lemma"]) == "οὖν" for row in segment):
                        future = [next_row, *islice(lookahead, QUOTATION_LOOKAHEAD - 1)] if quotation else []
                        wider = PassageConjunctions([*preceding, *segment, *future], paragraph_starts)
                        wider.resolve_narrative_reprises(len(preceding), len(preceding) + len(segment), named_places)
                    if pending & FOLLOWUP_CONNECTORS and any(
                        row["source"]["pos"] == "C-" and not row["base_tag"]
                        and greek_key(row["source"]["lemma"]) in FOLLOWUP_CONNECTORS for row in segment
                    ):
                        future = []
                        if next_row is not None:
                            lookahead.extend(islice(source_rows, max(0, QUOTATION_LOOKAHEAD - 1 - len(lookahead))))
                            future = [next_row, *islice(lookahead, QUOTATION_LOOKAHEAD - 1)]
                        history_for_followup = preceding[-FOLLOWUP_HISTORY:]
                        followup = RemainingConjunctions([*history_for_followup, *segment, *future], paragraph_starts)
                        followup_start = len(history_for_followup)
                        followup_stop = followup_start + len(segment)
                        followup.resolve_remaining_relations(followup_start, followup_stop)
                        if any(followup.pos[i] == "C-" and followup.lemmas[i] in FOLLOWUP_CONNECTORS
                               and not followup.rows[i]["base_tag"] for i in range(followup_start, followup_stop)):
                            if next_row is not None:
                                needed = max(0, CONJUNCTION_REVIEW_LOOKAHEAD - 1 - len(lookahead))
                                lookahead.extend(islice(source_rows, needed))
                                future = [next_row, *islice(lookahead, CONJUNCTION_REVIEW_LOOKAHEAD - 1)]
                            review_context = ConjunctionReview(
                                [*history_for_followup, *segment, *future], paragraph_starts)
                            review_context.resolve_unassigned_relations(followup_start, followup_stop)
                for row in segment:
                    if tag := contextual_tag(row):
                        row["contextual_tag"] = tag
                    row["review"] = sorted(set(row["review"]))
                    if row["base_tag"]:
                        tag_status["base_candidate"] += 1
                    elif row.get("contextual_tag"):
                        tag_status["contextual_candidate_only"] += 1
                    else:
                        tag_status["no_serialized_candidate"] += 1
                        source = row["source"]
                        no_tag_by_pos[source["pos"]] += 1
                        no_tag_lemmas[source["pos"]][source["lemma"]] += 1
                        no_tag_reasons.update(row["review"])
                        book["no_serialized_candidate"] += 1
                        item = {"id": row["id"], "pos": source["pos"], "word": source["word"],
                                "lemma": source["lemma"], "review": row["review"]}
                        queue.write(json.dumps(item, ensure_ascii=False) + "\n")
                    if "lemma_evidence" in row:
                        lemma_candidates[row["lemma_evidence"]["pattern"]] += 1
                    if expression := row["features"].get("foreign_expression"):
                        foreign_tokens[expression["kind"]] += 1
                    sink.write(json.dumps(row, ensure_ascii=False) + "\n")
                    book["tokens"] += 1
                    by_pos[row["source"]["pos"]] += row["base_tag"] is not None
                    book["with_base_tag"] += row["base_tag"] is not None
                    review.update(row["review"])
                    for feature, evidence in row.get("context", {}).items():
                        contextual[(feature, evidence["pattern"])] += 1
                        if "verify_cross_paragraph_" + feature in row["review"]:
                            paragraph_crossings[feature] += 1
                        if "verify_cross_verse_" + feature in row["review"]:
                            cross_verse[feature] += 1
                        elif "verify_long_range_" + feature in row["review"]:
                            long_range[feature] += 1
                    for target, fields in contextual_targets(row["source"]):
                        status = "assigned" if fields.intersection(row["features"]) else "unassigned"
                        feature_coverage[(target, status)] += 1
                prior = tuple(segment[-8:])
                record_named_places(segment, named_places)
                history.extend(segment)
                segment.clear()

            while True:
                raw = lookahead.popleft() if lookahead else next(source_rows, None)
                if raw is None:
                    break
                source = raw["source"]
                if segment and not (consecutive(previous, source) or comma_boundary(previous, source)):
                    flush_segment(raw)
                row = convert(source, profile, previous, active_forms)
                previous = source
                row.update(raw)
                citation_candidate(row, profile, infinitives)
                if row["features"].get("voice_evidence") == "morphgnt_active_witness":
                    lemma, tense = greek_key(source["lemma"]), row["features"]["tense"]
                    row["voice_witness"] = active_forms.get((lemma, tense)) or active_forms[(lemma, NEIGHBOR_TENSE.get(tense))]
                segment.append(row)
            flush_segment()
            book["without_base_tag"] = book["tokens"] - book["with_base_tag"]
            per_book[path.name] = {key: book[key] for key in
                                   ("tokens", "with_base_tag", "without_base_tag", "no_serialized_candidate")}
            totals.update(book)
    summary = {
        "schema_version": 1,
        "profile": f"friberg-revised-{profile}",
        "tokens": totals["tokens"],
        "with_base_tag": totals["with_base_tag"],
        "without_base_tag": totals["without_base_tag"],
        "base_tags_by_source_pos": dict(sorted(by_pos.items())),
        "lemma_candidates": dict(sorted(lemma_candidates.items())),
        "foreign_expression_tokens": dict(sorted(foreign_tokens.items())),
        "tag_status": dict(sorted(tag_status.items())),
        "no_serialized_candidate_by_source_pos": dict(no_tag_by_pos.most_common()),
        "top_unassigned_lemmas_by_source_pos": {
            pos: dict(no_tag_lemmas[pos].most_common(12)) for pos in sorted(no_tag_by_pos)
        },
        "review_reasons_without_serialized_candidate": dict(no_tag_reasons.most_common()),
        "contextual_coverage": {
            target: {status: feature_coverage[(target, status)] for status in ("assigned", "unassigned")}
            for target in sorted({target for target, _ in feature_coverage})
        },
        "cross_verse_candidates": dict(sorted(cross_verse.items())),
        "long_range_candidates_within_verse": dict(sorted(long_range.items())),
        "contextual_candidates": {
            feature: {pattern: count for (name, pattern), count in sorted(contextual.items())
                      if name == feature}
            for feature in sorted({name for name, _ in contextual})
        },
        "review_candidates": dict(review.most_common()),
        "review_counts_overlap": True,
        "corpus_wide_review": [CITATION_REVIEW, "supported_alternatives_and_editorial_variants"],
        "files": per_book,
    }
    if paragraph_xml is not None:
        summary["paragraph_layout"] = {"edition": "SBLGNT", **layout}
        summary["cross_paragraph_candidates"] = dict(sorted(paragraph_crossings.items()))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="directory containing *-morphgnt.txt")
    parser.add_argument("output", type=Path, help="new directory for annotations, coverage, and the missing-tag review queue")
    parser.add_argument("--profile", choices=PROFILES, default="traditional")
    parser.add_argument("--paragraph-xml", type=Path, help="optional directory of official SBLGNT per-book text XML")
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.absolute()
    if source == output.resolve() or source in output.resolve().parents:
        parser.error("choose an output directory outside the input directory")
    files = sorted(source.glob("*-morphgnt.txt"))
    if not files:
        parser.error(f"no *-morphgnt.txt files in {source}")
    try:
            # Validate and write before reserving the final destination.
        with TemporaryDirectory(prefix=".morphgnt-", dir=output.parent) as scratch:
            complete = Path(scratch) / "complete"
            complete.mkdir()
            summary = annotate(files, complete, args.profile, args.paragraph_xml)
            (complete / "coverage.json").write_text(
                json.dumps(summary, indent=2) + "\n", encoding="utf-8"
            )
            output.mkdir()
            try:
                complete.rename(output)
            except OSError:
                output.rmdir()
                raise
    except (OSError, ValueError, ET.ParseError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{summary['tokens']:,} tokens, {summary['with_base_tag']:,} base tags: {output}")


if __name__ == "__main__":
    main()
