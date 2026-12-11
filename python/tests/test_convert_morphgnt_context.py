"""Regression tests for local Greek syntax in the standalone converter."""
import json
from pathlib import Path
import subprocess
import sys


SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "convert_morphgnt.py"


def convert(tmp_path, text, profile="traditional", *, paragraph_xml=None):
    source = tmp_path / "source"
    source.mkdir()
    fixture = source / "61-Mt-morphgnt.txt"
    fixture.write_text(text, encoding="utf-8")
    original = fixture.read_bytes()
    output = tmp_path / "output"
    command = [sys.executable, str(SCRIPT), str(source), str(output), "--profile", profile]
    if paragraph_xml is not None:
        edition = tmp_path / "edition"
        edition.mkdir()
        (edition / "Matt.xml").write_text(paragraph_xml, encoding="utf-8")
        command.extend(["--paragraph-xml", str(edition)])
    subprocess.run(command, check=True, cwd=tmp_path)
    assert fixture.read_bytes() == original
    return list(map(json.loads, (output / "annotations.jsonl").read_text().splitlines()))


def test_article_scope_distinguishes_modifier_and_substantive(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 A- ----NSM- σοφὸς σοφὸς σοφός σοφός
010101 N- ----NSM- ⸀ἀνήρ ἀνήρ ἀνήρ ἀνήρ
010101 V- 3PAI-S-- βαδίζει. βαδίζει βαδίζει βαδίζω
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 A- ----NSM- σοφὸς σοφὸς σοφός σοφός
010102 V- 3PAI-S-- βαδίζει. βαδίζει βαδίζει βαδίζω
010103 RA ----NSM- ὁ ὁ ὁ ὁ
010103 V- -PAPNSM- τρέχων τρέχων τρέχων τρέχω
010103 V- 3PAI-S-- βλέπει βλέπει βλέπει βλέπω
010103 N- ----ASM- λίθον. λίθον λίθον λίθος
010104 RA ----NSM- ὁ ὁ ὁ ὁ
010104 N- ----NSM- ἀνὴρ ἀνὴρ ἀνήρ ἀνήρ
010104 V- 3PAI-S-- ἐστι ἐστι ἐστί εἰμί
010104 A- ----NSM- σοφός. σοφός σοφός σοφός
""")
    assert rows[0]["features"]["article_scope"] == "overt_noun"
    assert rows[1]["base_tag"] == "A--NM-S"
    assert rows[1]["context"]["adjective_role"]["tokens"] == ["010101.1", "010101.3"]
    assert rows[4]["features"]["article_scope"] == "substantive_adjective"
    assert rows[5]["base_tag"] == "AP-NM-S"
    assert rows[7]["base_tag"] == "DNMS"
    assert rows[7]["contextual_tag"] == "DNMS+"
    assert rows[8]["features"]["controller_person"] == "3"
    assert rows[14]["features"]["adjective_role"] == "predicative"


def test_participle_controller_respects_syntax_and_boundaries(tmp_path):
    rows = convert(tmp_path, """010101 V- 1AAI-S-- εἶδον εἶδον εἶδον ὁράω
010101 RP ----AP-- ὑμᾶς ὑμᾶς ὑμᾶς σύ
010101 V- -PAPAPM- τρέχοντας. τρέχοντας τρέχοντας τρέχω
010102 RP ----NS-- ἐγώ ἐγώ ἐγώ ἐγώ
010102 V- -PAPNSM- τρέχων τρέχων τρέχων τρέχω
010102 V- 1PAI-S-- γράφω. γράφω γράφω γράφω
010103 V- 1PAI-S-- γράφω, γράφω γράφω γράφω
010103 V- -PAPNSM- τρέχων. τρέχων τρέχων τρέχω
010104 V- 1PAI-S-- γράφω γράφω γράφω γράφω
010105 V- -PAPNSM- τρέχων. τρέχων τρέχων τρέχω
010106 V- 1PAI-S-- γράφω γράφω γράφω γράφω
010106 V- -PAPNSM- τρέχων τρέχων τρέχων τρέχω
010106 V- 3PAI-S-- βαδίζει. βαδίζει βαδίζει βαδίζω
010107 RP ----NS-- σύ σύ σύ σύ
010107 V- -PMPNSM- γραφόμενος γραφόμενος γραφόμενος γράφομαι
""")
    assert rows[2]["base_tag"] == "VPPAAM2P"
    assert rows[4]["base_tag"] == "VPPANM1S"
    assert rows[9]["features"]["controller_person"] == "1"
    assert rows[9]["context"]["controller_person"]["tokens"] == ["010104.1"]
    assert "verify_cross_verse_controller_person" in rows[9]["review"]
    for index in (7, 11):
        assert "participle_controller" in rows[index]["review"]
        assert "controller_person" not in rows[index]["features"]
    assert rows[14]["features"]["controller_person"] == "2"
    assert rows[14]["base_tag"] is None
    assert "traditional_voice_and_deponency" in rows[14]["review"]


def test_cross_verse_bounded_attachment_and_control(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 A- ----NSM- σοφὸς σοφὸς σοφός σοφός
010102 A- ----NSM- νέος νέος νέος νέος
010102 N- ----NSM- ἀνήρ. ἀνήρ ἀνήρ ἀνήρ
010103 RA ----NSF- ἡ ἡ ἡ ἡ
010103 RA ----GSM- τοῦ τοῦ τοῦ ὁ
010103 N- ----GSM- παιδὸς παιδὸς παιδός παῖς
010104 N- ----NSF- μήτηρ. μήτηρ μήτηρ μήτηρ
010105 V- 1PAI-S-- βαδίζω βαδίζω βαδίζω βαδίζω
010105 P- -------- ἐν ἐν ἐν ἐν
010106 RA ----DSF- τῇ τῇ τῇ ὁ
010106 N- ----DSF- ὁδῷ ὁδῷ ὁδῷ ὁδός
010106 V- -PAPNSM- ψάλλων. ψάλλων ψάλλων ψάλλω
010107 RA ----NSM- ὁ, ὁ ὁ ὁ
010108 A- ----NSM- σοφὸς σοφὸς σοφός σοφός
010108 N- ----NSM- ἀνήρ. ἀνήρ ἀνήρ ἀνήρ
010109 RA ----GSN- τοῦ τοῦ τοῦ ὁ
010110 V- -AAN---- γράψαι. γράψαι γράψαι γράφω
010111 V- 1PAI-S-- βαδίζω, βαδίζω βαδίζω βαδίζω
010112 V- -PAPNSM- ψάλλων. ψάλλων ψάλλων ψάλλω
010113 RA ----ASM- τὸν τὸν τόν ὁ
010113 N- ----ASM- λόγον λόγον λόγον λόγος
010114 RD ----ASM- τοῦτον. τοῦτον τοῦτον οὗτος
010115 V- 1AAI-S-- εἶδον εἶδον εἶδον ὁράω
010115 N- ----ASM- Δίωνα, Δίωνα Δίωνα Δίων
010116 RA ----ASM- τὸν τὸν τόν ὁ
010116 X- -------- ποτέ ποτέ ποτέ ποτέ
010116 A- ----ASM- πιστόν. πιστόν πιστόν πιστός
""")
    assert rows[0]["context"]["article_scope"]["tokens"] == ["010101.2", "010102.1", "010102.2"]
    assert [rows[i]["base_tag"] for i in (1, 2)] == ["A--NM-S", "A--NM-S"]
    assert rows[4]["context"]["article_scope"]["pattern"] == "article_embedded_genitive_noun"
    assert rows[5]["features"]["article_scope"] == "overt_noun"
    assert rows[12]["base_tag"] == "VPPANM1S"
    assert rows[12]["context"]["controller_person"]["pattern"] == "finite_subject_across_licensed_gap"
    assert "article_scope_and_function" in rows[13]["review"]
    assert "adjective_role" in rows[14]["review"]
    assert rows[16]["features"]["article_scope"] == "infinitive"
    assert rows[17]["base_tag"] == "VNAAG"
    assert rows[19]["context"]["controller_person"]["pattern"] == "finite_subject_across_verse_comma"
    assert rows[19]["base_tag"] == "VPPANM1S"
    assert rows[22]["context"]["adjective_role"]["tokens"] == ["010113.1", "010113.2"]
    assert rows[22]["base_tag"] == "A-DAM-S"
    assert rows[25]["context"]["article_scope"]["tokens"] == ["010115.2", "010116.3"]
    assert rows[27]["base_tag"] == "A--AM-S"
    assert "verify_cross_verse_adjective_role" in rows[27]["review"]


def test_coordinated_adjectives_share_an_overt_head(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 A- ----NSM- πιστὸς πιστὸς πιστός πιστός
010101 C- -------- καὶ καὶ καί καί
010102 A- ----NSM- σοφὸς σοφὸς σοφός σοφός
010102 N- ----NSM- ἀνήρ. ἀνήρ ἀνήρ ἀνήρ
010103 RA ----NPM- οἱ οἱ οἱ ὁ
010103 A- ----NPM- πιστοὶ πιστοὶ πιστοί πιστός
010103 C- -------- καὶ καὶ καί καί
010103 A- ----NPM- σοφοὶ σοφοὶ σοφοί σοφός
010103 V- 3PAI-P-- βαδίζουσιν. βαδίζουσιν βαδίζουσι βαδίζω
010104 A- ----NSM- σοφὸς σοφὸς σοφός σοφός
010104 C- -------- καὶ καὶ καί καί
010104 A- ----NSM- ἀγαθός. ἀγαθός ἀγαθός ἀγαθός
""")
    assert rows[0]["features"]["article_scope"] == "overt_noun"
    assert [rows[i]["base_tag"] for i in (1, 3)] == ["A--NM-S", "A--NM-S"]
    assert rows[1]["context"]["adjective_role"]["tokens"][-1] == "010102.2"
    assert rows[5]["features"]["article_scope"] == "substantive_adjective"
    assert [rows[i]["base_tag"] for i in (6, 8)] == ["AP-NM-P", "AP-NM-P"]
    assert all("adjective_role" in rows[i]["review"] for i in (10, 12))


def test_overt_object_and_genitive_absolute_controllers(tmp_path):
    rows = convert(tmp_path, """010101 V- 1AAI-S-- εἶδον εἶδον εἶδον ὁράω
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- ἄνδρα ἄνδρα ἄνδρα ἀνήρ
010101 D- -------- ἔτι ἔτι ἔτι ἔτι
010101 V- -PAPASM- τρέχοντα. τρέχοντα τρέχοντα τρέχω
010102 V- 1AAI-S-- ἔγραψα ἔγραψα ἔγραψα γράφω
010102 RP ----AS-- σε σε σε σύ
010102 V- -PAPASM- τρέχοντα. τρέχοντα τρέχοντα τρέχω
010103 RP ----GS-- σοῦ σοῦ σοῦ σύ
010103 V- -PAPGSM- τρέχοντος, τρέχοντος τρέχοντος τρέχω
010104 V- 1AAI-S-- ἔγραψα. ἔγραψα ἔγραψα γράφω
010105 P- -------- ἀπὸ ἀπὸ ἀπό ἀπό
010105 RA ----GSM- τοῦ τοῦ τοῦ ὁ
010105 V- -PAPGSM- τρέχοντος, τρέχοντος τρέχοντος τρέχω
010105 V- 1AAI-S-- ἔφυγον. ἔφυγον ἔφυγον φεύγω
010106 V- 1AAI-S-- ἔγραψα, ἔγραψα ἔγραψα γράφω
010106 RP ----GS-- σοῦ σοῦ σοῦ σύ
010106 V- -PAPGSM- τρέχοντος, τρέχοντος τρέχοντος τρέχω
010106 V- 1AAI-S-- ἔφυγον. ἔφυγον ἔφυγον φεύγω
""")
    assert rows[4]["context"]["controller_person"]["pattern"] == "object_controlled_participle"
    assert rows[4]["features"]["controller_person"] == "3"
    assert "verify_object_complement_attachment" in rows[4]["review"]
    assert "participle_controller" in rows[7]["review"]
    assert rows[9]["base_tag"] == "VPPAGM2S"
    assert rows[9]["context"]["controller_person"]["pattern"] == "genitive_absolute"
    assert rows[9]["context"]["controller_person"]["tokens"] == ["010103.1", "010104.1"]
    assert "verify_absolute_vs_dependent_genitive" in rows[9]["review"]
    assert all("participle_controller" in rows[i]["review"] for i in (13, 17))


def test_function_words_follow_greek_case_and_clause_cues(tmp_path):
    rows = convert(tmp_path, """010101 P- -------- διὰ διὰ διά διά
010101 RA ----GSF- τῆς τῆς τῆς ὁ
010101 N- ----GSF- ὁδοῦ. ὁδοῦ ὁδοῦ ὁδός
010102 P- -------- διὰ διὰ διά διά
010102 RA ----ASF- τὴν τὴν τήν ὁ
010102 N- ----ASF- πόλιν. πόλιν πόλιν πόλις
010103 D- -------- οὐ οὐ οὐ οὐ
010103 V- 2PAI-S-- βλέπεις; βλέπεις βλέπεις βλέπω
010104 D- -------- οὐ οὐ οὐ οὐ
010104 V- 2PAI-S-- βλέπεις. βλέπεις βλέπεις βλέπω
010105 N- ----NSM- ἀνὴρ ἀνὴρ ἀνήρ ἀνήρ
010105 C- -------- καὶ καὶ καί καί
010105 N- ----NSF- γυνή. γυνή γυνή γυνή
010106 C- -------- ἵνα ἵνα ἵνα ἵνα
010106 V- 3AAS-S-- γράψῃ. γράψῃ γράψῃ γράφω
010107 P- -------- διὰ, διὰ διά διά
010107 N- ----GSF- ὁδοῦ. ὁδοῦ ὁδοῦ ὁδός
""")
    assert [rows[i]["base_tag"] for i in (0, 3, 6, 8, 11, 13)] == ["PG", "PA", "QT", "QN", "CC", "CS"]
    assert rows[0]["context"]["governed_case"]["tokens"] == ["010101.2"]
    assert "governed_case" in rows[15]["review"] and rows[15]["base_tag"] is None


def test_prepositions_with_idioms_focus_and_coordinated_complements(tmp_path):
    rows = convert(tmp_path, """010101 P- -------- κατ’ κατ’ κατά κατά
010101 A- ----ASF- ἰδίαν. ἰδίαν ἰδίαν ἴδιος
010102 P- -------- διά διά διά διά
010102 X- -------- γε γε γε γέ
010102 RA ----ASF- τὴν τὴν τήν ὁ
010102 N- ----ASF- ὁδόν. ὁδόν ὁδόν ὁδός
010103 P- -------- ἐπὶ ἐπὶ ἐπί ἐπί
010103 A- ----APM- πονηροὺς πονηροὺς πονηρούς πονηρός
010103 C- -------- καὶ καὶ καί καί
010103 A- ----APM- ἀγαθούς. ἀγαθούς ἀγαθούς ἀγαθός
010104 P- -------- ἐπὶ ἐπὶ ἐπί ἐπί
010104 D- -------- τρίς. τρίς τρίς τρίς
010105 P- -------- ὑπὸ ὑπὸ ὑπό ὑπό
010105 A- ----GPM- Ἰουδαίων. Ἰουδαίων Ἰουδαίων Ἰουδαῖος
""")
    assert [rows[i]["base_tag"] for i in (0, 2, 6, 10, 12)] == ["PA", "PA", "PA", None, "PG"]
    assert rows[0]["context"]["governed_case"]["pattern"] == "preposition_with_case_marked_idiom"
    assert rows[2]["context"]["governed_case"]["tokens"] == ["010102.2", "010102.3"]
    assert rows[6]["context"]["governed_case"]["tokens"] == ["010103.2", "010103.3", "010103.4"]
    assert all(rows[i]["features"]["adjective_role"] == "substantive" for i in (7, 9, 13))


def test_voice_and_innovating_citation_record_positive_witnesses(tmp_path):
    text = """010101 V- 3PAI-S-- γράφει. γράφει γράφει γράφω
010102 V- 3PPI-S-- γράφεται. γράφεται γράφεται γράφω
010103 V- -PAN---- γράφειν. γράφειν γράφειν γράφω
010104 V- 3PPI-S-- πέμπεται. πέμπεται πέμπεται πέμπω
010105 V- 3API-S-- ἐπορεύθη. ἐπορεύθη ἐπορεύθη πορεύομαι
010106 V- 3PAI-S-- δεῖ. δεῖ δεῖ δέω
"""
    traditional = tmp_path / "traditional"
    innovating = tmp_path / "innovating"
    traditional.mkdir()
    innovating.mkdir()
    rows = convert(traditional, text)
    assert rows[1]["base_tag"] == "VIPP--3S"
    assert rows[1]["voice_witness"] == "010101.1"
    assert "verify_voice_sense_and_active_counterpart" in rows[1]["review"]
    assert rows[3]["base_tag"] is None and "traditional_voice_and_deponency" in rows[3]["review"]
    assert rows[4]["base_tag"] == "VIAO--3S"
    assert rows[5]["features"]["target_lemma_candidate"] == "δεῖ"
    rows = convert(innovating, text, "innovating")
    assert rows[1]["base_tag"] == "VIPM--3S"
    assert rows[1]["features"]["target_lemma_candidate"] == "γράφειν"
    assert rows[1]["lemma_evidence"]["token"] == "010103.1"
    assert "target_lemma_candidate" not in rows[3]["features"]


def test_periphrasis_serializes_enriched_person_and_scope(tmp_path):
    rows = convert(tmp_path, """010101 V- 1IAI-P-- ἦμεν ἦμεν ἦμεν εἰμί
010101 V- -PAPNPM- γράφοντες. γράφοντες γράφοντες γράφω
010102 P- -------- διὰ διὰ διά διά
010102 RA ----ASN- τὸ τὸ τό ὁ
010102 D- -------- μὴ μὴ μή μή
010102 V- -PAN---- γράφειν. γράφειν γράφειν γράφω
010103 RR ----NSM- ὃς ὃς ὅς ὅς
010103 X- -------- ἂν ἂν ἄν ἄν
010103 V- 3AAS-S-- γράψῃ. γράψῃ γράψῃ γράφω
""")
    assert rows[0]["contextual_tag"] == "VIIA--1P+"
    assert rows[1]["contextual_tag"] == "+VPPANM1P"
    assert rows[3]["features"]["article_scope"] == "infinitive"
    assert rows[5]["base_tag"] == "VNPAA"
    assert rows[6]["contextual_tag"] == "-APRNM-S"
    assert "verify_free_relative_vs_overt_antecedent" in rows[6]["review"]


def test_relative_attraction_retains_the_form_case(tmp_path):
    rows = convert(tmp_path, """010101 N- ----GPM- λόγων, λόγων λόγων λόγος
010102 RR ----GPM- ὧν ὧν ὧν ὅς
010102 V- 2PAI-S-- γράφεις. γράφεις γράφεις γράφω
010103 N- ----GPM- λόγων, λόγων λόγων λόγος
010103 RR ----GPM- ὧν ὧν ὧν ὅς
010103 V- 2PAI-S-- ἀκούεις. ἀκούεις ἀκούεις ἀκούω
""")
    assert rows[1]["base_tag"] == "APRGM-P"
    assert rows[1]["contextual_tag"] == "APRGM-P^APRAM-P"
    assert rows[1]["features"]["case"] == "G"
    assert rows[1]["features"]["relative_function_case"] == "A"
    assert "relative_function_case" not in rows[4]["features"]


def test_ambiguous_relative_antecedent_and_prepositional_object(tmp_path):
    rows = convert(tmp_path, """010101 V- 1AAI-S-- εἶδον εἶδον εἶδον ὁράω
010101 N- ----ASM- θησαυρὸν θησαυρὸν θησαυρόν θησαυρός
010101 P- -------- ἐν ἐν ἐν ἐν
010101 RA ----DSM- τῷ τῷ τῷ ὁ
010101 N- ----DSM- ἀγρῷ, ἀγρῷ ἀγρῷ ἀγρός
010101 RR ----ASM- ὃν ὃν ὅν ὅς
010101 V- 1AAI-S-- ἔκρυψα. ἔκρυψα ἔκρυψα κρύπτω
010102 P- -------- πρὸς πρὸς πρός πρός
010102 RA ----APM- τοὺς τοὺς τούς ὁ
010102 N- ----APM- μαθητὰς μαθητὰς μαθητάς μαθητής
010102 V- 1AAI-S-- εὗρον εὗρον εὗρον εὑρίσκω
010102 V- -PAPAPM- τρέχοντας τρέχοντας τρέχοντας τρέχω
010102 RP ----AP-- ὑμᾶς. ὑμᾶς ὑμᾶς σύ
""")
    assert "relative_antecedent" not in rows[5]["features"]
    assert "verify_competing_relative_readings" in rows[5]["review"]
    assert rows[11]["features"]["controller_person"] == "2"
    assert rows[11]["context"]["controller_person"]["tokens"] == ["010102.4", "010102.6"]


def test_pronominal_roles_require_more_than_agreement(tmp_path):
    rows = convert(tmp_path, """010101 RI ----NSM- τίς τίς τίς τίς
010101 N- ----NSM- σύμβουλος σύμβουλος σύμβουλος σύμβουλος
010101 RP ----GSM- αὐτοῦ αὐτοῦ αὐτοῦ αὐτός
010101 V- 3AMI-S-- ἐγένετο; ἐγένετο ἐγένετο γίνομαι
010102 N- ----NSM- ἀνὴρ ἀνὴρ ἀνήρ ἀνήρ
010102 C- -------- δέ δέ δέ δέ
010102 RI ----NSM- τις τις τις τις
010102 N- ----NSM- Δίων Δίων Δίων Δίων
010102 N- ----DSN- ὀνόματι ὀνόματι ὀνόματι ὄνομα
010102 V- 3AAI-S-- ἔγραψεν. ἔγραψεν ἔγραψεν γράφω
010103 N- ----NSM- ἀνὴρ ἀνὴρ ἀνήρ ἀνήρ
010103 V- 3PAI-S-- γράφει γράφει γράφει γράφω
010103 P- -------- ἐν ἐν ἐν ἐν
010103 RA ----DSM- τῷ τῷ τῷ ὁ
010103 N- ----DSM- οἴκῳ οἴκῳ οἴκῳ οἶκος
010103 RR ----NSM- ὃς ὃς ὅς ὅς
010103 V- 3PAI-S-- βαδίζει. βαδίζει βαδίζει βαδίζω
""")
    assert "adjective_role" not in rows[0]["features"]
    assert "verify_pronominal_modifier_vs_independent_argument" in rows[0]["review"]
    assert rows[6]["context"]["adjective_role"]["tokens"] == ["010102.1", "010102.2"]
    assert "relative_antecedent" not in rows[15]["features"]
    assert "verify_competing_relative_readings" in rows[15]["review"]


def test_article_with_a_named_complement_and_a_vocative(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 V- -PPPNSM- καλούμενος καλούμενος καλούμενος καλέω
010101 N- ----NSM- Δίων Δίων Δίων Δίων
010101 V- 3PAI-S-- βαδίζει. βαδίζει βαδίζει βαδίζω
010102 A- ----VSM- Ἀγαπητέ, Ἀγαπητέ Ἀγαπητέ ἀγαπητός
010102 V- 2PAD-S-- γράφε. γράφε γράφε γράφω
""")
    assert rows[0]["features"]["article_scope"] == "headless_participle"
    assert rows[0]["contextual_tag"] == "DNMS+"
    assert rows[0]["context"]["article_scope"]["tokens"] == ["010101.2", "010101.3"]
    assert rows[4]["base_tag"] == "AP-VM-S"


def test_article_heads_exclude_predicates_and_participial_objects(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSN- τὸ τὸ τό ὁ
010101 N- ----NSN- φῶς φῶς φῶς φῶς
010101 RA ----NSN- τὸ τὸ τό ὁ
010101 P- -------- ἐν ἐν ἐν ἐν
010101 RP ----DS-- σοὶ σοὶ σοί σύ
010101 N- ----NSN- σκότος σκότος σκότος σκότος
010101 V- 3PAI-S-- ἐστίν. ἐστίν ἐστίν εἰμί
010102 V- 3AAI-S-- εὗρεν εὗρεν εὗρεν εὑρίσκω
010102 RA ----APM- τοὺς τοὺς τούς ὁ
010102 V- -PAPAPM- πωλοῦντας πωλοῦντας πωλοῦντας πωλέω
010102 N- ----APM- βόας βόας βόας βοῦς
010102 C- -------- καὶ καὶ καί καί
010102 N- ----APN- πρόβατα. πρόβατα πρόβατα πρόβατον
""")
    assert rows[2]["features"]["article_scope"] == "repeated_modifier_article"
    assert rows[2]["context"]["article_scope"]["tokens"] == ["010101.2", "010101.4", "010101.5"]
    assert rows[8]["features"]["article_scope"] == "headless_participle"
    assert rows[9]["context"]["controller_person"]["pattern"] == "articular_participle_with_own_object"


def test_numbered_subjects_recover_their_overt_head_across_verses(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 N- ----NSM- λίθος λίθος λίθος λίθος
010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 A- ----NSM- πρῶτος πρῶτος πρῶτος πρῶτος
010101 N- ----NSF- ἴασπις, ἴασπις ἴασπις ἴασπις
010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 A- ----NSM- δεύτερος δεύτερος δεύτερος δεύτερος
010101 N- ----NSM- σάπφειρος, σάπφειρος σάπφειρος σάπφειρος
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 A- ----NSM- τρίτος τρίτος τρίτος τρίτος
010102 N- ----NSM- βήρυλλος. βήρυλλος βήρυλλος βήρυλλος
""")
    assert rows[2]["features"]["article_scope"] == "repeated_modifier_article"
    assert rows[5]["features"]["article_scope"] == rows[8]["features"]["article_scope"] == "substantive_adjective"
    assert rows[9]["base_tag"] == "APONM-S"
    assert rows[9]["context"]["adjective_role"]["tokens"] == ["010101.2", "010102.1", "010102.3"]
    assert "verify_cross_verse_adjective_role" in rows[9]["review"]


def test_articular_participle_uses_own_matrix_not_reported_clause(tmp_path):
    rows = convert(tmp_path, """010101 V- 3APS-S-- πληρωθῇ πληρωθῇ πληρωθῇ πληρόω
010101 RA ----NSN- τὸ τὸ τό ὁ
010101 V- -APPNSN- ῥηθὲν ῥηθὲν ῥηθέν λέγω
010101 D- -------- ὅτι ὅτι ὅτι ὅτι
010101 V- 3FPI-S-- κληθήσεται. κληθήσεται κληθήσεται καλέω
""")
    assert rows[2]["features"]["controller_person"] == "3"
    assert rows[2]["context"]["controller_person"]["tokens"] == ["010101.2", "010101.1"]


def test_context_keeps_crasis_components_and_nominal_attachments(tmp_path):
    rows = convert(tmp_path, """010101 RP ----DS-- κἀμοὶ κἀμοὶ κἀμοί κἀγώ
010101 V- 3AAI-S-- ἔδωκεν. ἔδωκεν ἔδωκεν δίδωμι
010102 RD ----NSM- οὗτός οὗτός οὗτος οὗτος
010102 V- 3PAI-S-- ἐστιν ἐστιν ἐστίν εἰμί
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- φίλος. φίλος φίλος φίλος
010103 RA ----GSF- τῆς τῆς τῆς ὁ
010103 A- ----GSF- καλῆς καλῆς καλῆς καλός
010103 RP ----GP-- ἡμῶν ἡμῶν ἡμῶν ἐγώ
010103 N- ----GSF- οἰκίας. οἰκίας οἰκίας οἰκία
010104 RP ----DSM- αὐτῷ αὐτῷ αὐτῷ αὐτός
010104 D- -------- μὴ μὴ μή μή
010104 V- 2PAD-P-- λέγετε. λέγετε λέγετε λέγω
""")
    assert rows[0]["features"]["crasis_components"] == ["καί", "ἐμοί"]
    assert rows[0]["features"]["crasis_partial_component_tags"] == [None, "NPD-1S"]
    assert rows[0]["base_tag"] is None
    assert rows[2]["base_tag"] == "APDNM-S"
    assert rows[6]["context"]["article_scope"]["tokens"] == ["010103.2", "010103.3", "010103.4"]
    assert rows[7]["base_tag"] == "A--GF-S"
    assert rows[10]["base_tag"] == "NPDM3S"


def test_longer_object_control_and_reflexives_in_participial_series(tmp_path):
    rows = convert(tmp_path, """010101 V- 1PAI-S-- ἀκούω ἀκούω ἀκούω ἀκούω
010101 RA ----APN- τὰ τὰ τά ὁ
010101 A- ----APN- ἐμὰ ἐμὰ ἐμά ἐμός
010101 N- ----APN- τέκνα τέκνα τέκνα τέκνον
010101 P- -------- ἐν ἐν ἐν ἐν
010101 RA ----DSF- τῇ τῇ τῇ ὁ
010101 N- ----DSF- ὁδῷ ὁδῷ ὁδῷ ὁδός
010101 V- -PAPAPN- τρέχοντα. τρέχοντα τρέχοντα τρέχω
010102 RP ----NP-- ὑμεῖς, ὑμεῖς ὑμεῖς σύ
010102 A- ----VPM- φίλοι, φίλοι φίλοι φίλος
010102 V- -PAPNPM- δοκιμάζοντες δοκιμάζοντες δοκιμάζοντες δοκιμάζω
010102 RP ----APM- ἑαυτούς, ἑαυτούς ἑαυτούς ἑαυτοῦ
010103 RP ----APM- ἑαυτοὺς ἑαυτοὺς ἑαυτούς ἑαυτοῦ
010103 P- -------- ἐν ἐν ἐν ἐν
010103 N- ----DSF- ἀγάπῃ ἀγάπῃ ἀγάπῃ ἀγάπη
010103 V- 2AAD-P-- τηρήσατε. τηρήσατε τηρήσατε τηρέω
""")
    assert rows[7]["features"]["controller_person"] == "3"
    assert rows[7]["context"]["controller_person"]["pattern"] == "object_participle_across_nominal_gap"
    assert rows[10]["features"]["controller_person"] == "2"
    assert rows[10]["context"]["controller_person"]["tokens"] == ["010102.1", "010103.4"]
    assert rows[11]["base_tag"] == rows[12]["base_tag"] == "NPAM2P"


def test_discourse_and_lexicalized_formula_get_distinct_review(tmp_path):
    rows = convert(tmp_path, """010101 V- 2AAI-S-- ἔπταισας. ἔπταισας ἔπταισας πταίω
010102 V- 2AAD-S-- μετανόησον μετανόησον μετανόησον μετανοέω
010102 C- -------- οὖν. οὖν οὖν οὖν
010103 X- -------- ἀμήν. ἀμήν ἀμήν ἀμήν
010104 V- 2AAD-S-- γράψον γράψον γράψον γράφω
010104 C- -------- οὖν. οὖν οὖν οὖν
""")
    assert rows[2]["base_tag"] == "CH"
    assert rows[2]["context"]["conjunctive_type"]["tokens"] == ["010101.1", "010102.1"]
    assert rows[3]["base_tag"] == "QS"
    assert "verify_foreign_expression_and_affirmation_policy" in rows[3]["review"]
    assert rows[5]["base_tag"] is None
    assert rows[5]["features"]["discourse_scope"] == "inference_with_preceding_command"


def test_conjunction_pairs_use_overt_parallel_constituents(tmp_path):
    rows = convert(tmp_path, """010101 RA ----ASF- τήν τήν τήν ὁ
010101 C- -------- τε τε τε τέ
010101 N- ----ASF- Μαριὰμ Μαριὰμ Μαριάμ Μαριάμ
010101 C- -------- καὶ καὶ καί καί
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- Ἰωσήφ. Ἰωσήφ Ἰωσήφ Ἰωσήφ
010102 RA ----NSN- τὸ τὸ τό ὁ
010102 C- -------- μὲν μὲν μέν μέν
010102 N- ----NSN- πνεῦμα πνεῦμα πνεῦμα πνεῦμα
010102 A- ----NSN- πρόθυμον, πρόθυμον πρόθυμον πρόθυμος
010103 RA ----NSF- ἡ ἡ ἡ ὁ
010103 C- -------- δὲ δὲ δέ δέ
010103 N- ----NSF- σὰρξ σὰρξ σάρξ σάρξ
010103 A- ----NSF- ἀσθενής. ἀσθενής ἀσθενής ἀσθενής
""")
    assert [rows[i]["base_tag"] for i in (1, 3, 7, 11)] == ["CC"] * 4
    assert rows[1]["context"]["conjunctive_type"]["pattern"] == "te_kai_nominal_pair"
    assert rows[11]["context"]["conjunctive_type"]["pattern"] == "parallel_verbless_men_de"
    assert "verify_cross_verse_conjunctive_type" in rows[7]["review"]


def test_marked_dependent_clauses_respect_quotations_and_exceptions(tmp_path):
    rows = convert(tmp_path, """010101 C- -------- ὅταν ὅταν ὅταν ὅταν
010101 C- -------- οὖν οὖν οὖν οὖν
010101 V- 2AAS-S-- γράψῃς, γράψῃς γράψῃς γράφω
010102 V- 2AAD-S-- λέγε. λέγε λέγε λέγω
010103 V- -AAPNSM- ἰδὼν ἰδὼν ἰδών ὁράω
010103 C- -------- ὅτι ὅτι ὅτι ὅτι
010103 V- 3IAI-S-- ἔφευγεν, ἔφευγεν ἔφευγεν φεύγω
010103 V- 3AAI-S-- ἐδίωξεν. ἐδίωξεν ἐδίωξεν διώκω
010104 V- 3AAI-S-- εἶπεν εἶπεν εἶπεν λέγω
010104 C- -------- ὅτι ὅτι ὅτι ὅτι
010104 V- 1FAI-S-- Γράψω. Γράψω γράψω γράφω
010105 D- -------- οὐκ οὐκ οὐκ οὐ
010105 V- 3AAI-S-- ἦλθεν ἦλθεν ἦλθεν ἔρχομαι
010105 C- -------- εἰ εἰ εἰ εἰ
010105 D- -------- μὴ μὴ μή μή
010105 RA ----NSM- ὁ ὁ ὁ ὁ
010105 N- ----NSM- φίλος. φίλος φίλος φίλος
010106 V- 2PAD-S-- μένε μένε μένε μένω
010106 C- -------- ἕως ἕως ἕως ἕως
010106 RR ----GSN- οὗ οὗ οὗ ὅς
010106 V- 1AAS-S-- γράψω. γράψω γράψω γράφω
010107 C- -------- ὥστε ὥστε ὥστε ὥστε
010107 RA ----NSM- ὁ ὁ ὁ ὁ
010107 V- -PAPNSM- δοκῶν δοκῶν δοκῶν δοκέω
010107 V- -XAN---- ἑστάναι ἑστάναι ἑστάναι ἵστημι
010107 V- 3PAD-S-- βλεπέτω. βλεπέτω βλεπέτω βλέπω
010108 D- -------- οὐκ οὐκ οὐκ οὐ
010108 V- 3AAI-S-- ἦλθεν ἦλθεν ἦλθεν ἔρχομαι
010108 V- -AAN---- καταλῦσαι καταλῦσαι καταλῦσαι καταλύω
010108 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010108 V- -AAN---- πληρῶσαι. πληρῶσαι πληρῶσαι πληρόω
""")
    assert [rows[i]["base_tag"] for i in (0, 5, 18)] == ["CS"] * 3
    assert rows[1]["base_tag"] is None
    assert rows[9]["base_tag"] is None and rows[13]["base_tag"] is None
    assert rows[21]["base_tag"] is None
    assert rows[29]["base_tag"] == "CH"
    assert rows[29]["context"]["conjunctive_type"]["pattern"] == "negated_infinitive_replaced"


def test_passage_connectives_across_verses_use_repeated_syntax_and_selection(tmp_path):
    rows = convert(tmp_path, """010101 N- ----NSM- Ἀβραὰμ Ἀβραὰμ Ἀβραάμ Ἀβραάμ
010101 V- 3AAI-S-- ἐγέννησεν ἐγέννησεν ἐγέννησεν γεννάω
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- Ἰσαάκ, Ἰσαάκ Ἰσαάκ Ἰσαάκ
010102 N- ----NSM- Ἰσαὰκ Ἰσαὰκ Ἰσαάκ Ἰσαάκ
010102 C- -------- δὲ δὲ δέ δέ
010102 V- 3AAI-S-- ἐγέννησεν ἐγέννησεν ἐγέννησεν γεννάω
010102 RA ----ASM- τὸν τὸν τόν ὁ
010102 N- ----ASM- Ἰακώβ. Ἰακώβ Ἰακώβ Ἰακώβ
010103 V- 3AAI-S-- ἔγνω ἔγνω ἔγνω γινώσκω
010103 RA ----NSM- ὁ ὁ ὁ ὁ
010103 N- ----NSM- ἀνὴρ ἀνὴρ ἀνήρ ἀνήρ
010104 C- -------- ὅτι ὅτι ὅτι ὅτι
010104 V- 3IAI-P-- ἔγραφον. ἔγραφον ἔγραφον γράφω
010105 V- 3AAI-S-- εἶπεν· εἶπεν εἶπεν λέγω
010106 C- -------- ὅτι ὅτι ὅτι ὅτι
010106 V- 1FAI-S-- Γράψω. Γράψω γράψω γράφω
""")
    assert rows[5]["base_tag"] == "CC"
    assert rows[12]["base_tag"] == "CS"
    assert rows[15]["base_tag"] is None
    assert all("verify_cross_verse_conjunctive_type" in rows[i]["review"] for i in (5, 12))


def test_sblgnt_paragraph_word_alignment_controls_presentational_tag(tmp_path):
    text = """010101 V- 3AAI-S-- ἦλθεν. ἦλθεν ἦλθεν ἔρχομαι
010102 C- -------- Καὶ Καὶ καί καί
010102 X- -------- ἰδοὺ ἰδοὺ ἰδού ἰδού
010102 N- ----NSM- ἄνθρωπος ἄνθρωπος ἄνθρωπος ἄνθρωπος
010102 V- 3AAI-S-- ἀνέστη. ἀνέστη ἀνέστη ἀνίστημι
"""
    xml = """<book id="Mt">
<p><verse-number id="Matthew 1:1"/><w>ἦλθεν</w></p>
<p><verse-number id="Matthew 1:2"/><w>Καὶ</w><w>ἰδοὺ</w><w>ἄνθρωπος</w><w>ἀνέστη</w></p>
</book>"""
    aligned = tmp_path / "aligned"
    aligned.mkdir()
    rows = convert(aligned, text, paragraph_xml=xml)
    assert rows[1]["base_tag"] == "CH"
    assert rows[1]["context"]["conjunctive_type"]["paragraph_start"] == "010102.1"
    assert "verify_cross_paragraph_conjunctive_type" in rows[1]["review"]
    mismatch = tmp_path / "mismatch"
    mismatch.mkdir()
    rows = convert(mismatch, text, paragraph_xml=xml.replace("ἄνθρωπος", "γυνή"))
    assert rows[1]["base_tag"] is None
    assert "paragraph_relation" not in rows[1]["features"]


def test_passage_correction_and_speech_response(tmp_path):
    rows = convert(tmp_path, """010101 D- -------- μὴ μὴ μή μή
010101 V- 2PAD-S-- κρῖνε. κρῖνε κρῖνε κρίνω
010102 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010102 V- 2PAD-S-- γράφε. γράφε γράφε γράφω
010103 V- -PAPNSM- λέγων· λέγων λέγων λέγω
010103 V- 3PAI-S-- ἔρχεται. ἔρχεται ἔρχεται ἔρχομαι
010104 RD ----NSM- οὗτος οὗτος οὗτος οὗτος
010104 C- -------- οὖν οὖν οὖν οὖν
010104 V- -AAPNSM- ἀκούσας ἀκούσας ἀκούσας ἀκούω
010104 RA ----APM- τοὺς τοὺς τούς ὁ
010104 N- ----APM- λόγους λόγους λόγους λόγος
010104 RD ----APM- τούτους τούτους τούτους οὗτος
010104 V- 3AAI-S-- ἀπῆλθεν. ἀπῆλθεν ἀπῆλθε(ν) ἀπέρχομαι
""")
    assert rows[2]["base_tag"] == rows[7]["base_tag"] == "CH"
    correction = rows[2]["context"]["conjunctive_type"]
    response = rows[7]["context"]["conjunctive_type"]
    assert correction["pattern"] == "replacement_of_negated_predicate"
    assert response["pattern"] == "response_to_explicitly_recalled_speech"
    assert response["tokens"][:2] == ["010103.1", "010103.2"]


def test_passage_temporal_frame_spans_two_verses(tmp_path):
    rows = convert(tmp_path, """010101 V- 3AAI-S-- ἔμεινεν. ἔμεινεν ἔμεινε(ν) μένω
010102 C- -------- ὡς ὡς ὡς ὡς
010102 C- -------- δὲ δὲ δέ δέ
010102 V- 3AAI-S-- ἐγένετο ἐγένετο ἐγένετο γίνομαι
010102 N- ----NSF- ὁρμὴ ὁρμὴ ὁρμή ὁρμή
010102 RA ----GPM- τῶν τῶν τῶν ὁ
010102 N- ----GPM- ἐχθρῶν, ἐχθρῶν ἐχθρῶν ἐχθρός
010103 V- -AAPNPM- συνιδόντες συνιδόντες συνιδόντες συνοράω
010103 V- 3AAI-P-- κατέφυγον. κατέφυγον κατέφυγον καταφεύγω
""")
    assert rows[1]["base_tag"] == "CS"
    assert rows[1]["context"]["conjunctive_type"]["tokens"] == ["010102.3", "010103.2"]
    assert "verify_cross_verse_conjunctive_type" in rows[1]["review"]


def test_temporal_frame_crosses_only_a_paired_marked_aside(tmp_path):
    text = """010101 C- -------- ὡς ὡς ὡς ὡς
010101 C- -------- οὖν οὖν οὖν οὖν
010101 V- 3AAI-S-- ἔγνω ἔγνω ἔγνω γινώσκω
010101 C- -------- ὅτι ὅτι ὅτι ὅτι
010101 V- 3IAI-S-- ἔμενεν— ἔμενεν ἔμενε(ν) μένω
010102 C- -------- καίτοιγε καίτοιγε καίτοιγε καίτοιγε
010102 D- -------- οὐκ οὐκ οὐ οὐ
010102 V- 3IAI-S-- ἔγραφεν— ἔγραφεν ἔγραφε(ν) γράφω
010103 V- 3AAI-S-- ἀπῆλθεν. ἀπῆλθεν ἀπῆλθε(ν) ἀπέρχομαι
"""
    aside = tmp_path / "aside"
    aside.mkdir()
    rows = convert(aside, text)
    assert rows[0]["base_tag"] == "CS"
    assert rows[0]["context"]["conjunctive_type"] == {
        "pattern": "temporal_frame_through_parenthetical_content",
        "tokens": ["010101.3", "010101.4", "010101.5", "010102.1", "010102.3", "010103.1"],
    }
    assert "verify_cross_verse_conjunctive_type" in rows[0]["review"]
    ordinary = tmp_path / "ordinary"
    ordinary.mkdir()
    assert convert(ordinary, text.replace("ἔγραφεν—", "ἔγραφεν."))[0]["base_tag"] is None


def test_negative_addition_accepts_surface_adverb_with_adjectival_source_lemma(tmp_path):
    text = """010101 D- -------- οὐ οὐ οὐ οὐ
010101 A- ----ASN- μόνον μόνον μόνον μόνος
010101 V- -AAN---- γράψαι γράψαι γράψαι γράφω
010101 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010101 D- -------- καὶ καὶ καί καί
010101 V- -AAN---- ἀναγνῶναι. ἀναγνῶναι ἀναγνῶναι ἀναγινώσκω
"""
    for name, fixture in (
        ("adjective", text),
        ("adverb", text.replace("A- ----ASN- μόνον μόνον μόνον μόνος",
                                "D- -------- μόνον μόνον μόνον μόνον")),
    ):
        case = tmp_path / name
        case.mkdir()
        rows = convert(case, fixture)
        assert rows[3]["base_tag"] == "CC"
        assert rows[3]["context"]["conjunctive_type"]["pattern"] == "not_only_but_also"


def test_hypothetical_comparison_resumes_with_correlative_after_high_stop(tmp_path):
    text = """010101 C- -------- ὡς ὡς ὡς ὡς
010101 C- -------- ἐὰν ἐὰν ἐάν ἐάν
010101 N- ----NSF- τροφὸς τροφὸς τροφός τροφός
010101 V- 3PAS-S-- θάλπῃ θάλπῃ θάλπῃ θάλπω
010101 N- ----APN- τέκνα· τέκνα τέκνα τέκνον
010102 D- -------- οὕτως οὕτως οὕτως οὕτω(ς)
010102 V- 1IAI-P-- εὐδοκοῦμεν. εὐδοκοῦμεν εὐδοκοῦμεν εὐδοκέω
"""
    matched = tmp_path / "matched"
    matched.mkdir()
    rows = convert(matched, text)
    assert rows[0]["base_tag"] == "CS"
    assert rows[0]["context"]["conjunctive_type"]["tokens"] == ["010101.2", "010101.4", "010102.1", "010102.2"]
    unmatched = tmp_path / "unmatched"
    unmatched.mkdir()
    assert convert(unmatched, text.replace("οὕτως οὕτως οὕτως οὕτω(ς)", "νῦν νῦν νῦν νῦν"))[0]["base_tag"] is None


def test_temporal_speech_frame_resumes_a_repeated_utterance(tmp_path):
    text = """010101 V- 3AAI-S-- εἶπεν· εἶπεν εἶπε(ν) λέγω
010101 RP ----NS-- ἐγὼ ἐγὼ ἐγώ ἐγώ
010101 V- 1PAI-S-- μένω. μένω μένω μένω
010102 C- -------- ὡς ὡς ὡς ὡς
010102 C- -------- οὖν οὖν οὖν οὖν
010102 V- 3AAI-S-- εἶπεν· εἶπεν εἶπε(ν) λέγω
010102 RP ----NS-- ἐγὼ ἐγὼ ἐγώ ἐγώ
010102 V- 1PAI-S-- μένω, μένω μένω μένω
010102 V- 3AAI-P-- ἀπῆλθον. ἀπῆλθον ἀπῆλθον ἀπέρχομαι
"""
    repeated = tmp_path / "repeated"
    repeated.mkdir()
    rows = convert(repeated, text)
    assert [rows[i]["base_tag"] for i in (3, 4)] == ["CS", "CH"]
    assert rows[4]["context"]["conjunctive_type"]["tokens"][:2] == ["010101.2", "010101.3"]
    assert "verify_cross_verse_conjunctive_type" in rows[4]["review"]
    different = tmp_path / "different"
    different.mkdir()
    rows = convert(different, text.replace("μένω. μένω μένω μένω", "γράφω. γράφω γράφω γράφω"))
    assert [rows[i]["base_tag"] for i in (3, 4)] == ["CS", None]


def test_hortatory_clause_resumes_a_named_topic_beyond_local_history(tmp_path):
    first = """010101 V- 2AAD-P-- ἴδετε ἴδετε ἴδετε ὁράω
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- ἱερέα ἱερέα ἱερέα ἱερεύς
010101 RA ----GSF- τῆς τῆς τῆς ὁ
010101 N- ----GSF- διαθήκης διαθήκης διαθήκης διαθήκη
010101 N- ----ASM- Ἰάκωβον. Ἰάκωβον Ἰάκωβον Ἰάκωβος
"""
    aside = "010102 V- 3IAI-P-- ἔμενον. ἔμενον ἔμενον μένω\n" * 70
    last = """010103 V- -PAPNPM- ἔχοντες ἔχοντες ἔχοντες ἔχω
010103 C- -------- οὖν οὖν οὖν οὖν
010103 RA ----ASM- τὸν τὸν τόν ὁ
010103 N- ----ASM- ἱερέα ἱερέα ἱερέα ἱερεύς
010103 N- ----ASM- Ἰάκωβον, Ἰάκωβον Ἰάκωβον Ἰάκωβος
010103 V- 1PAS-P-- κρατῶμεν κρατῶμεν κρατῶμεν κρατέω
010103 RA ----GSF- τῆς τῆς τῆς ὁ
010103 N- ----GSF- διαθήκης. διαθήκης διαθήκης διαθήκη
"""
    rows = convert(tmp_path, first + aside + last)
    particle = next(row for row in rows if row["id"] == "010103.2")
    assert particle["base_tag"] == "CH"
    assert particle["context"]["conjunctive_type"]["tokens"][:3] == ["010101.3", "010101.5", "010101.6"]
    assert "verify_cross_verse_conjunctive_type" in particle["review"]


def test_repeated_narrative_pair_resumes_after_intervening_passage(tmp_path):
    first = """010101 RA ----NPM- οἱ οἱ οἱ ὁ
010101 C- -------- μὲν μὲν μέν μέν
010101 C- -------- οὖν οὖν οὖν οὖν
010101 V- -APPNPM- σκορπισθέντες σκορπισθέντες σκορπισθέντες σκορπίζω
010101 V- 3AAI-P-- διῆλθον. διῆλθον διῆλθον διέρχομαι
"""
    aside = "010102 V- 3IAI-P-- ἔμενον. ἔμενον ἔμενον μένω\n" * 70
    last = """010103 RA ----NPM- οἱ οἱ οἱ ὁ
010103 C- -------- μὲν μὲν μέν μέν
010103 C- -------- οὖν οὖν οὖν οὖν
010103 V- -APPNPM- σκορπισθέντες σκορπισθέντες σκορπισθέντες σκορπίζω
010103 P- -------- ἀπὸ ἀπὸ ἀπό ἀπό
010103 RA ----GSM- τοῦ τοῦ τοῦ ὁ
010103 N- ----GSM- κινδύνου κινδύνου κινδύνου κίνδυνος
010103 V- 3AAI-P-- διῆλθον. διῆλθον διῆλθον διέρχομαι
"""
    rows = convert(tmp_path, first + aside + last)
    particle = next(row for row in rows if row["id"] == "010103.3")
    assert particle["base_tag"] == "CH"
    assert particle["context"]["conjunctive_type"]["tokens"] == ["010101.4", "010101.5", "010103.4", "010103.8"]


def test_gar_reaches_back_through_a_temporal_tail_to_the_directive(tmp_path):
    rows = convert(tmp_path, """010101 V- 2PAD-S-- μένε μένε μένε μένω
010101 D- -------- ἐκεῖ ἐκεῖ ἐκεῖ ἐκεῖ
010101 C- -------- ἕως ἕως ἕως ἕως
010101 X- -------- ἂν ἂν ἄν ἄν
010101 V- 1AAS-S-- ἔλθω. ἔλθω ἔλθω ἔρχομαι
010102 V- 3AAI-S-- ἀπῆλθεν ἀπῆλθεν ἀπῆλθε(ν) ἀπέρχομαι
010102 C- -------- γὰρ γὰρ γάρ γάρ
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- ἀνήρ. ἀνήρ ἀνήρ ἀνήρ
""")
    assert rows[6]["base_tag"] == "CS"
    assert rows[6]["context"]["conjunctive_type"]["tokens"] == ["010101.1", "010101.5", "010102.1"]


def test_comparative_participle_needs_an_explicit_genitive_subject(tmp_path):
    text = """010101 V- 1PAI-P-- γράφομεν γράφομεν γράφομεν γράφω
010101 C- -------- ὡς ὡς ὡς ὡς
010101 RA ----GSM- τοῦ τοῦ τοῦ ὁ
010101 N- ----GSM- ἀνδρὸς ἀνδρὸς ἀνδρός ἀνήρ
010101 V- -PAPGSM- λέγοντος. λέγοντος λέγοντος λέγω
"""
    agreed = tmp_path / "agreed"
    agreed.mkdir()
    rows = convert(agreed, text)
    assert rows[1]["base_tag"] == "CS"
    assert rows[1]["context"]["conjunctive_type"]["tokens"] == ["010101.1", "010101.4", "010101.5"]
    disagreed = tmp_path / "disagreed"
    disagreed.mkdir()
    assert convert(disagreed, text.replace("-PAPGSM-", "-PAPGPM-"))[1]["base_tag"] is None


def test_passage_support_resumes_explicit_name_without_nearby_finite_verb(tmp_path):
    text = """010101 V- 3AAI-S-- ἦλθεν ἦλθεν ἦλθε(ν) ἔρχομαι
010101 P- -------- πρὸς πρὸς πρός πρός
010101 N- ----ASM- Ἰάκωβον. Ἰάκωβον Ἰάκωβον Ἰάκωβος
010102 RD ----NSM- Οὗτος Οὗτος οὗτος οὗτος
010102 C- -------- γὰρ γὰρ γάρ γάρ
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- Ἰάκωβος, Ἰάκωβος Ἰάκωβος Ἰάκωβος
010102 N- ----NSM- πρεσβύτερος. πρεσβύτερος πρεσβύτερος πρεσβύτερος
"""
    xml = """<book id="Mt">
<p><verse-number id="Matthew 1:1"/><w>ἦλθεν</w><w>πρὸς</w><w>Ἰάκωβον</w></p>
<p><verse-number id="Matthew 1:2"/><w>Οὗτος</w><w>γὰρ</w><w>ὁ</w><w>Ἰάκωβος</w><w>πρεσβύτερος</w></p>
</book>"""
    aligned = tmp_path / "aligned"
    aligned.mkdir()
    rows = convert(aligned, text, paragraph_xml=xml)
    evidence = rows[4]["context"]["conjunctive_type"]
    assert rows[4]["base_tag"] == "CS"
    assert evidence["tokens"] == ["010101.3", "010102.1", "010102.4"]
    assert evidence["paragraph_start"] == "010102.1"
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    rows = convert(unrelated, text.replace(
        "Ἰάκωβον. Ἰάκωβον Ἰάκωβον Ἰάκωβος", "Ἰωάννην. Ἰωάννην Ἰωάννην Ἰωάννης"))
    assert rows[4]["base_tag"] is None


def test_dialogue_uses_words_on_both_sides_of_quotation_separator(tmp_path):
    text = """010101 V- 2AAD-P-- Λύσατε Λύσατε λύσατε λύω
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- ναόν ναόν ναόν ναός
010101 C- -------- καὶ καὶ καί καί
010101 V- 1FAI-S-- ἐγερῶ ἐγερῶ ἐγερῶ ἐγείρω
010101 RP ----ASM- αὐτόν. αὐτόν αὐτόν αὐτός
010102 V- 3AAI-P-- εἶπαν εἶπαν εἶπαν λέγω
010102 C- -------- οὖν οὖν οὖν οὖν
010102 RP ----DSM- αὐτῷ· αὐτῷ αὐτῷ αὐτός
010103 RP ----NS-- Σὺ Σὺ σύ σύ
010103 RA ----ASM- τὸν τὸν τόν ὁ
010103 N- ----ASM- ναὸν ναὸν ναόν ναός
010103 V- 2FAI-S-- ἐγερεῖς; ἐγερεῖς ἐγερεῖς ἐγείρω
"""
    rows = convert(tmp_path, text)
    evidence = rows[7]["context"]["conjunctive_type"]
    assert rows[7]["base_tag"] == "CH"
    assert evidence["pattern"] == "dialogue_turn_echoes_preceding_utterance"
    assert {"010101.3", "010101.5", "010103.3", "010103.4"} <= set(evidence["tokens"])
    assert "verify_cross_verse_conjunctive_type" in rows[7]["review"]
    changed = tmp_path / "changed"
    changed.mkdir()
    unrelated = convert(changed, text.replace("010103 N- ----ASM- ναὸν ναὸν ναόν ναός",
                                             "010103 N- ----ASM- οἶκον οἶκον οἶκον οἶκος"))
    assert unrelated[7]["base_tag"] is None


def test_citation_anchor_stays_within_the_first_quotation(tmp_path):
    rows = convert(tmp_path, """010101 RA ----NSF- Ἡ Ἡ ἡ ὁ
010101 N- ----NSF- σοφία σοφία σοφία σοφία
010101 N- ----NSF- μωρία μωρία μωρία μωρία
010101 V- 3PAI-S-- ἐστιν· ἐστιν ἐστί(ν) εἰμί
010101 V- 3XPI-S-- γέγραπται γέγραπται γέγραπται γράφω
010101 C- -------- γάρ· γάρ γάρ γάρ
010102 RA ----NSM- Ὁ Ὁ ὁ ὁ
010102 V- -PMPNSM- δρασσόμενος δρασσόμενος δρασσόμενος δράσσομαι
010102 RA ----APM- τοὺς τοὺς τούς ὁ
010102 A- ----APM- σοφούς· σοφούς σοφούς σοφός
010104 C- -------- καὶ καὶ καί καί
010104 D- -------- πάλιν· πάλιν πάλιν πάλιν
010104 N- ----NSM- Κύριος Κύριος κύριος κύριος
010104 V- 3PAI-S-- γινώσκει. γινώσκει γινώσκει γινώσκω
""")
    assert rows[5]["base_tag"] == "CS"
    assert rows[5]["context"]["conjunctive_type"]["tokens"] == ["010101.4", "010101.5", "010102.1", "010102.2"]


def test_repeated_preposition_demands_shared_scope(tmp_path):
    text = """010101 P- -------- ἐν ἐν ἐν ἐν
010101 N- ----DSF- οἰκίᾳ οἰκίᾳ οἰκίᾳ οἰκία
010101 D- -------- οὐκ οὐκ οὐκ οὐ
010101 V- 3IAI-S-- ἔμενεν, ἔμενεν ἔμενε(ν) μένω
010102 C- -------- ἀλλ’ ἀλλ’ ἀλλά ἀλλά
010102 P- -------- ἐν ἐν ἐν ἐν
010102 RA ----DPN- τοῖς τοῖς τοῖς ὁ
010102 N- ----DPN- μνήμασιν. μνήμασιν μνήμασι(ν) μνῆμα
"""
    rows = convert(tmp_path, text)
    evidence = rows[4]["context"]["conjunctive_type"]
    assert rows[4]["base_tag"] == "CH"
    assert evidence["pattern"] == "replacement_with_repeated_preposition"
    assert "010101.4" in evidence["tokens"]
    changed = tmp_path / "changed"
    changed.mkdir()
    distinct = convert(changed, text.replace("μνήμασιν. μνήμασιν μνήμασι(ν) μνῆμα",
        "μνήμασιν μνήμασιν μνήμασι(ν) μνῆμα\n010102 V- 3IMI-S-- ἐκάθητο. ἐκάθητο ἐκάθητο κάθημαι"))
    assert distinct[4].get("context", {}).get("conjunctive_type", {}).get("pattern") != evidence["pattern"]


def test_marked_comparison_preserves_earlier_benchmark_links(tmp_path):
    rows = convert(tmp_path, """010101 D- -------- οὐκ οὐκ οὐκ οὐ
010101 V- 3PAI-S-- ἔστιν ἔστιν ἔστι(ν) εἰμί
010101 N- ----NSM- μαθητὴς μαθητὴς μαθητής μαθητής
010101 P- -------- ὑπὲρ ὑπὲρ ὑπέρ ὑπέρ
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- διδάσκαλον διδάσκαλον διδάσκαλον διδάσκαλος
010101 C- -------- οὐδὲ οὐδὲ οὐδέ οὐδέ
010101 N- ----NSM- δοῦλος δοῦλος δοῦλος δοῦλος
010101 P- -------- ὑπὲρ ὑπὲρ ὑπέρ ὑπέρ
010101 RA ----ASM- τὸν τὸν τόν ὁ
010101 N- ----ASM- κύριον κύριον κύριον κύριος
010101 RP ----GSM- αὐτοῦ. αὐτοῦ αὐτοῦ αὐτός
010102 A- ----NSN- ἀρκετὸν ἀρκετὸν ἀρκετόν ἀρκετός
010102 RA ----DSM- τῷ τῷ τῷ ὁ
010102 N- ----DSM- μαθητῇ μαθητῇ μαθητῇ μαθητής
010102 C- -------- ἵνα ἵνα ἵνα ἵνα
010102 V- 3AMS-S-- γένηται γένηται γένηται γίνομαι
010102 C- -------- ὡς ὡς ὡς ὡς
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- διδάσκαλος διδάσκαλος διδάσκαλος διδάσκαλος
010102 RP ----GSM- αὐτοῦ, αὐτοῦ αὐτοῦ αὐτός
010102 C- -------- καὶ καὶ καί καί
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- δοῦλος δοῦλος δοῦλος δοῦλος
010102 C- -------- ὡς ὡς ὡς ὡς
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- κύριος κύριος κύριος κύριος
010102 RP ----GSM- αὐτοῦ. αὐτοῦ αὐτοῦ αὐτός
""")
    comparisons = [row for row in rows if row["source"]["lemma"] == "ὡς"]
    assert all(row["base_tag"] == "CS" for row in comparisons)
    assert comparisons[0]["context"]["conjunctive_type"]["pattern"] == "comparison_resuming_preceding_benchmark"
    assert comparisons[0]["id"] in comparisons[1]["context"]["conjunctive_type"]["tokens"]


def test_named_place_reprise_uses_previous_location_and_explicit_recall(tmp_path):
    text = """010101 N- ----NSM- γάμος γάμος γάμος γάμος
010101 V- 3AMI-S-- ἐγένετο ἐγένετο ἐγένετο γίνομαι
010101 P- -------- ἐν ἐν ἐν ἐν
010101 N- ----DSF- Κανὰ Κανὰ Κανά Κανά
010101 RA ----GSF- τῆς τῆς τῆς ὁ
010101 N- ----GSF- Γαλιλαίας. Γαλιλαίας Γαλιλαίας Γαλιλαία
010102 V- 3AAI-S-- Ἦλθεν Ἦλθεν ἦλθε(ν) ἔρχομαι
010102 C- -------- οὖν οὖν οὖν οὖν
010102 D- -------- πάλιν πάλιν πάλιν πάλιν
010102 P- -------- εἰς εἰς εἰς εἰς
010102 RA ----ASF- τὴν τὴν τήν ὁ
010102 N- ----ASF- Κανὰ Κανὰ Κανά Κανά
010102 RA ----GSF- τῆς τῆς τῆς ὁ
010102 N- ----GSF- Γαλιλαίας, Γαλιλαίας Γαλιλαίας Γαλιλαία
010102 D- -------- ὅπου ὅπου ὅπου ὅπου
010102 V- 3AAI-S-- ἐποίησεν ἐποίησεν ἐποίησε(ν) ποιέω
010102 RA ----ASN- τὸ τὸ τό ὁ
010102 N- ----ASN- ὕδωρ ὕδωρ ὕδωρ ὕδωρ
010102 N- ----ASM- οἶνον. οἶνον οἶνον οἶνος
"""
    edition = """<book id="Mt">
<p><verse-number id="Matthew 1:1"/><w>γάμος</w><w>ἐγένετο</w><w>ἐν</w><w>Κανὰ</w><w>τῆς</w><w>Γαλιλαίας</w></p>
<p><verse-number id="Matthew 1:2"/><w>Ἦλθεν</w><w>οὖν</w><w>πάλιν</w><w>εἰς</w><w>τὴν</w><w>Κανὰ</w><w>τῆς</w><w>Γαλιλαίας</w>
<w>ὅπου</w><w>ἐποίησεν</w><w>τὸ</w><w>ὕδωρ</w><w>οἶνον</w></p>
</book>"""
    rows = convert(tmp_path, text, paragraph_xml=edition)
    evidence = rows[7]["context"]["conjunctive_type"]
    assert rows[7]["base_tag"] == "CH"
    assert evidence["pattern"] == "return_to_named_place_with_explicit_recall"
    assert evidence["paragraph_start"] == "010102.1"
    assert evidence["tokens"][:2] == ["010101.4", "010101.6"]
    assert "verify_cross_paragraph_conjunctive_type" in rows[7]["review"]


def test_correction_resumes_prohibition_after_intervening_conditional(tmp_path):
    text = """010101 C- -------- οὐδὲ οὐδὲ οὐδέ οὐδέ
010101 V- 3PAI-P-- βάλλουσιν βάλλουσιν βάλλουσι(ν) βάλλω
010101 N- ----ASM- οἶνον οἶνον οἶνον οἶνος
010101 A- ----ASM- νέον νέον νέον νέος
010101 P- -------- εἰς εἰς εἰς εἰς
010101 N- ----APM- ἀσκοὺς ἀσκοὺς ἀσκούς ἀσκός
010101 A- ----APM- παλαιούς· παλαιούς παλαιούς παλαιός
010101 C- -------- εἰ εἰ εἰ εἰ
010101 C- -------- δὲ δὲ δέ δέ
010101 D- -------- μή, μή μή μή
010101 V- 3FPI-P-- ῥαγήσονται. ῥαγήσονται ῥαγήσονται ῥήγνυμι
010102 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010102 V- 3PAI-P-- βάλλουσιν βάλλουσιν βάλλουσι(ν) βάλλω
010102 N- ----ASM- οἶνον οἶνον οἶνον οἶνος
010102 A- ----ASM- νέον νέον νέον νέος
010102 P- -------- εἰς εἰς εἰς εἰς
010102 N- ----APM- ἀσκοὺς ἀσκοὺς ἀσκούς ἀσκός
010102 A- ----APM- καινούς. καινούς καινούς καινός
"""
    rows = convert(tmp_path, text)
    evidence = rows[11]["context"]["conjunctive_type"]
    assert rows[11]["base_tag"] == "CH"
    assert evidence["pattern"] == "correction_resumes_prohibition_after_explicit_exception"
    assert {"010101.6", "010101.7", "010102.6", "010102.7"} <= set(evidence["tokens"])
    different = tmp_path / "different"
    different.mkdir()
    rows = convert(different, text.replace("καινούς. καινούς καινούς καινός", "παλαιούς. παλαιούς παλαιούς παλαιός"))
    assert rows[11]["base_tag"] is None


def test_emphatic_alla_series_shares_accusative_governor(tmp_path):
    rows = convert(tmp_path, """010101 V- 3AMI-S-- κατειργάσατο κατειργάσατο κατειργάσατο κατεργάζομαι
010101 RP ----DP-- ὑμῖν ὑμῖν ὑμῖν σύ
010101 N- ----ASF- σπουδήν, σπουδήν σπουδήν σπουδή
010101 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010101 N- ----ASM- φόβον, φόβον φόβον φόβος
010102 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010102 N- ----ASM- ζῆλον, ζῆλον ζῆλον ζῆλος
010102 C- -------- ἀλλὰ ἀλλὰ ἀλλά ἀλλά
010102 N- ----ASF- ἐκδίκησιν. ἐκδίκησιν ἐκδίκησιν ἐκδίκησις
""")
    assert [rows[i]["base_tag"] for i in (3, 5, 7)] == ["CC", "CC", "CC"]
    assert rows[3]["context"]["conjunctive_type"]["tokens"] == [
        "010101.1", "010101.3", "010101.5", "010102.2", "010102.4",
    ]


def test_oun_question_recalls_predicate_adjective_across_paragraph(tmp_path):
    text = """010101 RA ----NSF- Ἡ Ἡ ἡ ὁ
010101 N- ----NSF- ἐντολὴ ἐντολὴ ἐντολή ἐντολή
010101 A- ----NSF- ἀγαθή. ἀγαθή ἀγαθή ἀγαθός
010102 RA ----NSN- Τὸ Τὸ τό ὁ
010102 C- -------- οὖν οὖν οὖν οὖν
010102 A- ----NSN- ἀγαθὸν ἀγαθὸν ἀγαθόν ἀγαθός
010102 RP ----DS-- ἐμοὶ ἐμοὶ ἐμοί ἐγώ
010102 V- 3AMI-S-- ἐγένετο ἐγένετο ἐγένετο γίνομαι
010102 N- ----NSM- θάνατος; θάνατος θάνατος θάνατος
010102 D- -------- μὴ μὴ μή μή
010102 V- 3AMO-S-- γένοιτο. γένοιτο γένοιτο γίνομαι
"""
    edition = """<book id="Mt">
<p><verse-number id="Matthew 1:1"/><w>Ἡ</w><w>ἐντολὴ</w><w>ἀγαθή</w></p>
<p><verse-number id="Matthew 1:2"/><w>Τὸ</w><w>οὖν</w><w>ἀγαθὸν</w><w>ἐμοὶ</w>
<w>ἐγένετο</w><w>θάνατος</w><w>μὴ</w><w>γένοιτο</w></p>
</book>"""
    rows = convert(tmp_path, text, paragraph_xml=edition)
    assert rows[4]["base_tag"] == "CH"
    evidence = rows[4]["context"]["conjunctive_type"]
    assert evidence["pattern"] == "rebutted_inference_recasts_earlier_adjective_as_subject"
    assert evidence["paragraph_start"] == "010102.1"
    assert "010101.3" in evidence["tokens"]
    changed = tmp_path / "changed"
    changed.mkdir()
    rows = convert(changed, text.replace("ἀγαθή. ἀγαθή ἀγαθή ἀγαθός", "ἁγία. ἁγία ἁγία ἅγιος"))
    assert rows[4]["base_tag"] is None


def test_oun_directive_uses_name_from_short_answer(tmp_path):
    rows = convert(tmp_path, """010101 V- 3PAI-P-- λέγουσιν λέγουσιν λέγουσι(ν) λέγω
010101 RP ----DSM- αὐτῷ· αὐτῷ αὐτῷ αὐτός
010101 N- ----GSM- Καίσαρος. Καίσαρος Καίσαρος Καῖσαρ
010102 V- 3PAI-S-- λέγει λέγει λέγει λέγω
010102 RP ----DPM- αὐτοῖς· αὐτοῖς αὐτοῖς αὐτός
010102 V- 2AAD-P-- Ἀπόδοτε Ἀπόδοτε ἀπόδοτε ἀποδίδωμι
010102 C- -------- οὖν οὖν οὖν οὖν
010102 RA ----APN- τὰ τὰ τά ὁ
010102 N- ----GSM- Καίσαρος Καίσαρος Καίσαρος Καῖσαρ
010102 N- ----DSM- Καίσαρι. Καίσαρι Καίσαρι Καῖσαρ
""")
    assert rows[6]["base_tag"] == "CH"
    assert rows[6]["context"]["conjunctive_type"]["tokens"] == [
        "010101.3", "010102.3", "010102.6", "010102.7",
    ]


def test_hos_purpose_infinitive_selects_motion_verb(tmp_path):
    text = """010101 V- 3AAI-P-- εἰσῆλθον εἰσῆλθον εἰσῆλθον εἰσέρχομαι
010101 P- -------- εἰς εἰς εἰς εἰς
010101 N- ----ASF- κώμην, κώμην κώμην κώμη
010102 C- -------- ὡς ὡς ὡς ὡς
010102 V- -AAN---- ἑτοιμάσαι ἑτοιμάσαι ἑτοιμάσαι ἑτοιμάζω
010102 RP ----DSM- αὐτῷ. αὐτῷ αὐτῷ αὐτός
"""
    rows = convert(tmp_path, text)
    assert rows[3]["base_tag"] == "CS"
    assert rows[3]["context"]["conjunctive_type"]["tokens"] == ["010101.1", "010102.2"]
    changed = tmp_path / "changed"
    changed.mkdir()
    rows = convert(changed, text.replace("εἰσῆλθον εἰσῆλθον εἰσῆλθον εἰσέρχομαι", "ἔγραψαν ἔγραψαν ἔγραψαν γράφω"))
    assert rows[3]["base_tag"] is None


def test_gar_modal_reason_repeats_predicted_verb(tmp_path):
    text = """010101 V- 3FPI-S-- σταθήσεται σταθήσεται σταθήσεται ἵστημι
010101 C- -------- δέ, δέ δέ δέ
010102 V- 3PAI-S-- δυνατεῖ δυνατεῖ δυνατεῖ δυνατέω
010102 C- -------- γὰρ γὰρ γάρ γάρ
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- κύριος κύριος κύριος κύριος
010102 V- -AAN---- στῆσαι στῆσαι στῆσαι ἵστημι
010102 RP ----ASM- αὐτόν. αὐτόν αὐτόν αὐτός
"""
    rows = convert(tmp_path, text)
    assert rows[3]["base_tag"] == "CS"
    assert rows[3]["context"]["conjunctive_type"]["tokens"] == ["010101.1", "010102.1", "010102.5"]
    different = tmp_path / "different"
    different.mkdir()
    rows = convert(different, text.replace("στῆσαι στῆσαι στῆσαι ἵστημι", "σῶσαι σῶσαι σῶσαι σῴζω"))
    assert rows[3]["base_tag"] is None


def test_gar_question_recalls_seeing_and_hoping(tmp_path):
    text = """010101 N- ----NSF- ἐλπὶς ἐλπὶς ἐλπίς ἐλπίς
010101 C- -------- δὲ δὲ δέ δέ
010101 V- -PPPNSF- βλεπομένη βλεπομένη βλεπομένη βλέπω
010101 D- -------- οὐκ οὐκ οὐ οὐ
010101 V- 3PAI-S-- ἔστιν ἔστιν ἔστι(ν) εἰμί
010101 N- ----NSF- ἐλπίς, ἐλπίς ἐλπίς ἐλπίς
010102 RR ----ASN- ὃ ὃ ὅ ὅς
010102 C- -------- γὰρ γὰρ γάρ γάρ
010102 V- 3PAI-S-- βλέπει βλέπει βλέπει βλέπω
010102 RI ----NSM- τίς τίς τίς τίς
010102 V- 3PAI-S-- ἐλπίζει; ἐλπίζει ἐλπίζει ἐλπίζω
"""
    rows = convert(tmp_path, text)
    assert rows[7]["base_tag"] == "CS"
    assert rows[7]["context"]["conjunctive_type"]["pattern"] == "question_explains_prior_denial_with_same_seeing_and_hoping"
    different = tmp_path / "different"
    different.mkdir()
    rows = convert(different, text.replace("βλέπει βλέπει βλέπει βλέπω", "ζητεῖ ζητεῖ ζητεῖ ζητέω"))
    assert rows[7]["base_tag"] is None


def test_hos_compares_repeated_act_with_overt_participant(tmp_path):
    text = """010101 V- 2AAD-P-- Ἀπόδοτε Ἀπόδοτε ἀπόδοτε ἀποδίδωμι
010101 RP ----DSF- αὐτῇ, αὐτῇ αὐτῇ αὐτός
010102 C- -------- ὡς ὡς ὡς ὡς
010102 D- -------- καὶ καὶ καί καί
010102 RP ----NSF- αὐτὴ αὐτὴ αὐτή αὐτός
010102 V- 3AAI-S-- ἀπέδωκεν. ἀπέδωκεν ἀπέδωκε(ν) ἀποδίδωμι
"""
    rows = convert(tmp_path, text)
    assert rows[2]["base_tag"] == "CS"
    evidence = rows[2]["context"]["conjunctive_type"]
    assert evidence["pattern"] == "overt_recipient_is_actor_of_repeated_comparison_predicate"
    assert evidence["tokens"] == ["010101.1", "010101.2", "010102.2", "010102.3", "010102.4"]
    different = tmp_path / "different"
    different.mkdir()
    rows = convert(different, text.replace("010102 RP ----NSF- αὐτὴ αὐτὴ αὐτή αὐτός",
                                           "010102 RP ----NSM- αὐτὸς αὐτὸς αὐτός αὐτός"))
    assert rows[2]["base_tag"] is None


def test_gar_recovers_same_offender_through_paired_aside(tmp_path):
    text = """010101 C- -------- ἵνα ἵνα ἵνα ἵνα
010101 V- 3APS-S-- ἀρθῇ ἀρθῇ ἀρθῇ αἴρω
010101 RA ----NSM- ὁ ὁ ὁ ὁ
010101 RA ----ASN- τὸ τὸ τό ὁ
010101 N- ----ASN- ἔργον ἔργον ἔργον ἔργον
010101 RD ----ASN- τοῦτο τοῦτο τοῦτο οὗτος
010101 V- -AAPNSM- ποιήσας; ποιήσας ποιήσας ποιέω
010102 RP ----NS-- Ἐγὼ Ἐγὼ ἐγώ ἐγώ
010102 X- -------- μὲν μὲν μέν μέν
010102 C- -------- γάρ, γάρ γάρ γάρ
010102 V- -PAPNSM- ἀπὼν ἀπὼν ἀπών ἄπειμι
010102 V- -PAPNSM- παρὼν παρὼν παρών πάρειμι
010102 C- -------- δέ, δέ δέ δέ
010102 V- 1XAI-S-- κέκρικα κέκρικα κέκρικα κρίνω
010102 RA ----ASM- τὸν τὸν τόν ὁ
010102 RD ----ASN- τοῦτο τοῦτο τοῦτο οὗτος
010102 V- -AMPASM- κατεργασάμενον. κατεργασάμενον κατεργασάμενον κατεργάζομαι
"""
    edition = """<book id="Mt">
<p><verse-number id="Matthew 1:1"/><w>ἵνα</w><w>ἀρθῇ</w><w>ὁ</w><w>τὸ</w>
<w>ἔργον</w><w>τοῦτο</w><w>ποιήσας</w></p>
<p><verse-number id="Matthew 1:2"/><w>Ἐγὼ</w><w>μὲν</w><w>γάρ</w>
<w>ἀπὼν</w><w>παρὼν</w><w>δέ</w><w>κέκρικα</w><w>τὸν</w><w>τοῦτο</w><w>κατεργασάμενον</w></p>
</book>"""
    rows = convert(tmp_path, text, paragraph_xml=edition)
    assert rows[9]["base_tag"] == "CS"
    evidence = rows[9]["context"]["conjunctive_type"]
    assert evidence["pattern"] == "judgment_explains_prior_removal_of_same_offender"
    assert evidence["paragraph_start"] == "010102.1"
    assert {"010101.2", "010101.6", "010102.7", "010102.9"} <= set(evidence["tokens"])
    different = tmp_path / "different"
    different.mkdir()
    rows = convert(different, text.replace("τοῦτο τοῦτο τοῦτο οὗτος\n010102", "ἐκεῖνο ἐκεῖνο ἐκεῖνο ἐκεῖνος\n010102"))
    assert rows[9]["base_tag"] is None


def test_oun_recovers_washing_command_across_named_place_aside(tmp_path):
    text = """010101 C- -------- καὶ καὶ καί καί
010101 V- 3AAI-S-- εἶπεν εἶπεν εἶπε(ν) λέγω
010101 RP ----DSM- αὐτῷ· αὐτῷ αὐτῷ αὐτός
010101 V- 2PAD-S-- Ὕπαγε Ὕπαγε ὕπαγε ὑπάγω
010101 V- 2AMD-S-- νίψαι νίψαι νίψαι νίπτω
010101 P- -------- εἰς εἰς εἰς εἰς
010101 RA ----ASF- τὴν τὴν τήν ὁ
010101 N- ----ASF- κολυμβήθραν κολυμβήθραν κολυμβήθραν κολυμβήθρα
010101 RA ----GSM- τοῦ τοῦ τοῦ ὁ
010101 N- ----GSM- Σιλωάμ Σιλωάμ Σιλωάμ Σιλωάμ
010101 RR ----NSN- (ὃ ὃ ὅ ὅς
010101 V- 3PPI-S-- ἑρμηνεύεται ἑρμηνεύεται ἑρμηνεύεται ἑρμηνεύω
010101 V- -XPPNSM- Ἀπεσταλμένος). Ἀπεσταλμένος ἀπεσταλμένος ἀποστέλλω
010102 V- 3AAI-S-- ἀπῆλθεν ἀπῆλθεν ἀπῆλθε(ν) ἀπέρχομαι
010102 C- -------- οὖν οὖν οὖν οὖν
010102 C- -------- καὶ καὶ καί καί
010102 V- 3AMI-S-- ἐνίψατο, ἐνίψατο ἐνίψατο νίπτω
010102 C- -------- καὶ καὶ καί καί
010102 V- 3AAI-S-- ἦλθεν ἦλθεν ἦλθε(ν) ἔρχομαι
010102 V- -PAPNSM- βλέπων. βλέπων βλέπων βλέπω
"""
    rows = convert(tmp_path, text)
    answer = next(row for row in rows if row["source"]["lemma"] == "οὖν")
    assert answer["base_tag"] == "CH"
    evidence = answer["context"]["conjunctive_type"]
    assert evidence["pattern"] == "compliance_repeats_washing_command_through_named_place_aside"
    assert evidence["tokens"] == ["010101.4", "010101.5", "010102.1", "010102.4", "010102.6", "010102.7"]
    changed = tmp_path / "changed"
    changed.mkdir()
    alternative = text.replace("νίψαι νίψαι νίψαι νίπτω", "λούσαι λούσαι λούσαι λούω")
    rows = convert(changed, alternative)
    assert next(row for row in rows if row["source"]["lemma"] == "οὖν")["base_tag"] is None


def test_hos_uses_governing_predicates_on_each_side_of_parallel_conditions(tmp_path):
    text = """010101 C- -------- εἴ εἴ εἰ εἰ
010101 RI ----NSM- τις τις τὶς τις
010101 V- 3PAI-S-- λαλεῖ, λαλεῖ λαλεῖ λαλέω
010101 C- -------- ὡς ὡς ὡς ὡς
010101 N- ----APN- λόγια λόγια λόγια λόγιον
010101 N- ----GSM- θεοῦ· θεοῦ θεοῦ θεός
010102 C- -------- εἴ εἴ εἰ εἰ
010102 RI ----NSM- τις τις τὶς τις
010102 V- 3PAI-S-- διακονεῖ, διακονεῖ διακονεῖ διακονέω
010102 C- -------- ὡς ὡς ὡς ὡς
010102 P- -------- ἐξ ἐξ ἐκ ἐκ
010102 N- ----GSF- ἰσχύος ἰσχύος ἰσχύος ἰσχύς
010102 RR ----GSF- ⸀ἧς ἧς ἧς ὅς
010102 V- 3PAI-S-- χορηγεῖ χορηγεῖ χορηγεῖ χορηγέω
"""
    rows = convert(tmp_path, text)
    comparisons = [row for row in rows if row["source"]["lemma"] == "ὡς"]
    assert [row["base_tag"] for row in comparisons] == ["CS", "CS"]
    for row in comparisons:
        evidence = row["context"]["conjunctive_type"]
        assert evidence["pattern"] == "matched_conditional_exhortations_show_two_elliptical_activities"
        assert {"010101.3", "010102.3", "010102.8"} <= set(evidence["tokens"])
    changed = tmp_path / "changed"
    changed.mkdir()
    rows = convert(changed, text.replace("λαλεῖ, λαλεῖ λαλεῖ λαλέω", "γράφει, γράφει γράφει γράφω"))
    assert all(row["base_tag"] is None for row in rows if row["source"]["lemma"] == "ὡς")


def test_nested_gar_has_two_separate_antecedents(tmp_path):
    text = """010101 V- 1AAI-P-- ἤλθομεν ἤλθομεν ἤλθομεν ἔρχομαι
010101 P- -------- εἰς εἰς εἰς εἰς
010101 N- ----ASF- Μίλητον· Μίλητον Μίλητον Μίλητος
010102 V- 3YAI-S-- ⸀κεκρίκει κεκρίκει κεκρίκει κρίνω
010102 C- -------- γὰρ γὰρ γάρ γάρ
010102 RA ----NSM- ὁ ὁ ὁ ὁ
010102 N- ----NSM- Παῦλος Παῦλος Παῦλος Παῦλος
010102 V- -AAN---- παραπλεῦσαι παραπλεῦσαι παραπλεῦσαι παραπλέω
010102 RA ----ASF- τὴν τὴν τήν ὁ
010102 N- ----ASF- Ἔφεσον, Ἔφεσον Ἔφεσον Ἔφεσος
010102 C- -------- ὅπως ὅπως ὅπως ὅπως
010102 D- -------- μὴ μὴ μή μή
010102 V- 3AMS-S-- γένηται γένηται γένηται γίνομαι
010102 RP ----DSM- αὐτῷ αὐτῷ αὐτῷ αὐτός
010102 V- -AAN---- χρονοτριβῆσαι χρονοτριβῆσαι χρονοτριβῆσαι χρονοτριβέω
010102 P- -------- ἐν ἐν ἐν ἐν
010102 RA ----DSF- τῇ τῇ τῇ ὁ
010102 N- ----DSF- Ἀσίᾳ, Ἀσίᾳ Ἀσίᾳ Ἀσία
010102 V- 3IAI-S-- ἔσπευδεν ἔσπευδεν ἔσπευδε(ν) σπεύδω
010102 C- -------- γὰρ γὰρ γάρ γάρ
010102 C- -------- εἰ εἰ εἰ εἰ
010102 A- ----NSN- δυνατὸν δυνατὸν δυνατόν δυνατός
010102 V- 3PAO-S-- ⸀εἴη εἴη εἴη εἰμί
010102 RP ----DSM- αὐτῷ αὐτῷ αὐτῷ αὐτός
010102 RA ----ASF- τὴν τὴν τήν ὁ
010102 N- ----ASF- ἡμέραν ἡμέραν ἡμέραν ἡμέρα
010102 RA ----GSF- τῆς τῆς τῆς ὁ
010102 N- ----GSF- πεντηκοστῆς πεντηκοστῆς πεντηκοστῆς πεντηκοστή
010102 V- -AMN---- γενέσθαι γενέσθαι γενέσθαι γίνομαι
010102 P- -------- εἰς εἰς εἰς εἰς
010102 N- ----APN- Ἱεροσόλυμα. Ἱεροσόλυμα Ἱεροσόλυμα Ἱεροσόλυμα
"""
    rows = convert(tmp_path, text)
    explanations = [row for row in rows if row["source"]["lemma"] == "γάρ"]
    assert [row["base_tag"] for row in explanations] == ["CS", "CS"]
    itinerary, deadline = [row["context"]["conjunctive_type"] for row in explanations]
    assert itinerary["pattern"] == "explicit_bypass_decision_grounds_preceding_itinerary"
    assert {"010101.1", "010101.3", "010102.5"} <= set(itinerary["tokens"])
    assert deadline["pattern"] == "journey_deadline_grounds_the_stated_avoidance_of_delay"
    assert {"010102.5", "010102.12", "010102.25"} <= set(deadline["tokens"])
    assert all(not token.startswith("010101.") for token in deadline["tokens"])


def test_coordinated_infinitives_share_overt_article_case(tmp_path):
    rows = convert(tmp_path, """010101 P- -------- εἰς εἰς εἰς εἰς
010101 RA ----ASN- τὸ τὸ τό ὁ
010101 V- -PAN---- γράφειν γράφειν γράφειν γράφω
010101 C- -------- καὶ καὶ καί καί
010101 V- -PAN---- λέγειν. λέγειν λέγειν λέγω
""")
    assert rows[2]["base_tag"] == rows[4]["base_tag"] == "VNPAA"
    assert rows[3]["base_tag"] == "CC"
    assert rows[4]["context"]["case"]["pattern"] == "coordinated_articular_infinitives"


def test_quoted_expression_and_necessity_need_positive_context(tmp_path):
    rows = convert(tmp_path, """010101 V- 3IAI-S-- ἔδει ἔδει ἔδει δέω
010101 RP ----AS-- με με με ἐγώ
010101 V- -PAN---- γράφειν. γράφειν γράφειν γράφω
010102 V- 3IAI-S-- ἔδει. ἔδει ἔδει δέω
010103 N- -------- Ἠλί. Ἠλί Ἠλί Ἠλί
010104 X- -------- ταλιθὰ ταλιθὰ ταλιθά ταλιθά
010104 X- -------- κούμ. κούμ κούμ κούμ
""")
    assert rows[0]["features"]["target_lemma_candidate"] == "δεῖ"
    assert "target_lemma_candidate" not in rows[3]["features"]
    assert "foreign_expression" not in rows[4]["features"]
    assert rows[5]["features"]["foreign_expression"] == rows[6]["features"]["foreign_expression"]
    assert rows[5]["features"]["foreign_expression"]["token_ids"] == ["010104.1", "010104.2"]
