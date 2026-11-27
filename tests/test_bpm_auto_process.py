import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "KYCOA_BPM_Process"))

from bpm_auto_process import run_auto_process
from bpm_lexis_matcher import match_docket_pdfs_to_lexis
from bpm_page_classifier import (
    classify_appendix_page,
    classify_document,
    compute_word_ratio,
    format_page_ranges,
    needs_page_ocr,
)


def _make_pdf(path: Path, pages_text: list[str]) -> None:
    doc = pymupdf.open()
    for txt in pages_text:
        pg = doc.new_page(width=612, height=792)
        if txt:
            pg.insert_textbox(pymupdf.Rect(40, 40, 570, 750), txt, fontsize=10)
    doc.save(str(path))
    doc.close()


class BpmAutoProcessTests(unittest.TestCase):
    def test_garbled_font_layer_triggers_ocr(self):
        garbled = "A  ! # $ % & ' ( ) * + , - . / 0 1 2 3 4 5 : ; < = > ? @ [ \\ ] ^ _ ` { | } ~ " * 8
        self.assertLess(compute_word_ratio(garbled), 0.56)
        self.assertTrue(needs_page_ocr(garbled, image_count=0))

        clean_english = (
            "COMMONWEALTH OF KENTUCKY COURT OF APPEALS BRIEF FOR APPELLANT "
            "The circuit court erred when it granted summary judgment on the contract claim."
        )
        self.assertGreater(compute_word_ratio(clean_english), 0.70)
        self.assertFalse(needs_page_ocr(clean_english, image_count=0))

    def test_false_positive_guardrails_retain_lexis_cv_cr26_and_last4_ssn(self):
        # 1. Lexis printout must NEVER be flagged for deletion
        lexis_page = (
            "No Shepard's Signal As of: February 4, 2025 Becker v. Baptist Health "
            "2023 Ky. App. Unpub. LEXIS 410 *; 2023 WL 4375123 Page 2 of 7"
        )
        self.assertIsNone(classify_appendix_page(40, lexis_page, in_appendix=True))

        # 2. Doctor CV must NEVER be flagged as clinical medical record
        cv_page = (
            "CURRICULUM VITAE OF JOHN SMITH, M.D. Education: Harvard Medical School. "
            "Licensure: Kentucky Medical Board. Hospital Course Director, Radiology, Emergency Department."
        )
        self.assertIsNone(classify_appendix_page(47, cv_page, in_appendix=True))

        # 3. Attorney CR 26 Expert Disclosure must NEVER be flagged
        cr26_page = (
            "PLAINTIFF'S CR 26.02 EXPERT WITNESS DISCLOSURES Dr. Yoo is expected to testify "
            "within a reasonable degree of medical probability regarding patient vital signs and chief complaint."
        )
        self.assertIsNone(classify_appendix_page(66, cr26_page, in_appendix=True))

        # 4. Compliant last-4 SSN must NEVER be flagged
        last4_page = "JUDGMENT OF CONVICTION Defendant DOB: 10/11/1978 SSN: 5301 Masked: ***-**-2204"
        self.assertIsNone(classify_appendix_page(43, last4_page, in_appendix=True))

    def test_true_positive_deletions_westlaw_wolters_medical_and_space_ssn(self):
        wl = "Sparks v. Henson, 2012 WL 5463877 WESTLAW © 2025 Thomson Reuters. No claim to original U.S. Government Works."
        hit_wl = classify_appendix_page(27, wl, in_appendix=True)
        self.assertIsNotNone(hit_wl)
        self.assertEqual(hit_wl.category, "Westlaw printout")

        wk = "State Tax Reporter VitalLaw © 2024 CCH Incorporated and Wolters Kluwer"
        hit_wk = classify_appendix_page(38, wk, in_appendix=True)
        self.assertIsNotNone(hit_wk)
        self.assertIn("Wolters Kluwer", hit_wk.category)

        space_ssn = "BUTLER CIRCUIT COURT JUDGMENT Date of Birth October 14, 1993, Social Security No. 590 37 5511"
        hit_ssn = classify_appendix_page(20, space_ssn, in_appendix=True)
        self.assertIsNotNone(hit_ssn)
        self.assertEqual(hit_ssn.category, "Full unredacted SSN")

        med_pages = [f"Brief body page {i} discussing contract law." for i in range(1, 10)] + [
            "APPENDIX 1",
            "SAINT JOSEPH HOSPITAL HISTORY AND PHYSICAL Patient: JANE DOE MRN: 360931 Chief Complaint: dyspnea",
            "PATIENT NAME: JANE DOE Vital Signs BP 120/80 Allergies: Penicillin Hospital Course: stable",
        ]
        cls = classify_document(med_pages, [0] * len(med_pages), [], None, "CIVIL")
        self.assertEqual([h.page for h in cls.deletion_hits], [11, 12])

    def test_conservative_zero_leak_routes_high_risk_aoc_form_to_needs_review(self):
        pages = [f"Substantive typed civil brief argument page {i} citing 500 S.W.3d 100." for i in range(1, 10)] + [
            "APPENDIX 1",
            "AOC-740 Doc. Code: PDD PETITION TO DETERMINE IF DISABLED Commonwealth of Kentucky Floyd District Court",
        ]
        cls = classify_document(pages, [0] * len(pages), [], None, "CIVIL")
        self.assertEqual(cls.deletion_hits, [])
        self.assertTrue(any("High-risk court/discovery form" in r for r in cls.review_reasons))

    def test_lexis_document_matcher_handles_single_and_multi_appellee_disambiguation(self):
        recs = [
            {"rel": "a.pdf", "name": "KYCOA_2024-CA-0264_AppellantBrief.pdf", "p1_preview": "BRIEF FOR APPELLANTS SUSAN CARTER", "sig_preview": ""},
            {"rel": "b1.pdf", "name": "KYCOA_2024-CA-0264_AppelleeBrief1.pdf", "p1_preview": "BRIEF FOR APPELLEE SEAN PARIS", "sig_preview": ""},
            {"rel": "b2.pdf", "name": "KYCOA_2024-CA-0264_AppelleeBrief2.pdf", "p1_preview": "RESPONSE BRIEF FOR APPELLEE UNKNOWN CO-PARTY", "sig_preview": ""},
        ]
        d_cards = [
            {"title": "BRIEF FOR APPELLANTS", "meta": ["2024 KY APP. CT. BRIEFS LEXIS 120 SUSAN CARTER"]},
            {"title": "APPELLEE BRIEF OF SEAN PARIS", "meta": ["2024 KY APP. CT. BRIEFS LEXIS 518"]},
        ]
        res = match_docket_pdfs_to_lexis("2024-CA-0264", recs, d_cards, [], "SUSAN CARTER V. SEAN PARIS")
        self.assertTrue(res["a.pdf"].is_confirmed_dupla)
        self.assertTrue(res["b1.pdf"].is_confirmed_dupla)
        self.assertFalse(res["b2.pdf"].is_confirmed_dupla)
        self.assertIsNotNone(res["b2.pdf"].ambiguous_review_note)

    def test_end_to_end_auto_process_sorts_included_dupla_consolidated_deletion_and_review(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clean_body = [
                f"COMMONWEALTH OF KENTUCKY COURT OF APPEALS 2024-CA-0100 BRIEF page {i} citing 600 S.W.3d 123."
                for i in range(1, 10)
            ]
            # 1) Confirmed Lexis duplicate -> EXCLUDED/*_DupLA.pdf + sticky note
            _make_pdf(root / "KYCOA_2024-CA-0100_AppellantBrief.pdf", clean_body)
            # 2) Clean commercial brief -> INCLUDED/
            clean_200 = [p.replace("2024-CA-0100", "2024-CA-0200") for p in clean_body]
            _make_pdf(root / "KYCOA_2024-CA-0200_AppellantBrief.pdf", clean_200)
            # 3) Identical consolidated companion copy -> EXCLUDED/*.pdf (original name) + sticky note
            _make_pdf(root / "KYCOA_2024-CA-0201_AppellantBrief.pdf", clean_200)
            # 4) Brief with Westlaw appendix -> FOR_DELETION/ + formal manifest
            wl_brief = [p.replace("2024-CA-0100", "2024-CA-0300") for p in clean_body] + [
                "APPENDIX A",
                "Smith v. Jones, 2022 WL 999999 WESTLAW © 2025 Thomson Reuters. No claim to original U.S. Government Works.",
            ]
            _make_pdf(root / "KYCOA_2024-CA-0300_AppellantBrief.pdf", wl_brief)
            # 5) Brief with AOC-450 form (no OCR SSN) -> NEEDS_REVIEW/
            rev_brief = [p.replace("2024-CA-0100", "2024-CA-0400") for p in clean_body] + [
                "APPENDIX A",
                "AOC-450 JUDGMENT AND SENTENCE ON PLEA OF NOT GUILTY Laurel Circuit Court",
            ]
            _make_pdf(root / "KYCOA_2024-CA-0400_AppellantBrief.pdf", rev_brief)

            lexis_file = root / "mock_lexis.json"
            lexis_file.write_text(
                json.dumps({
                    "docket_hits": {
                        "2024-CA-0100": [{"title": "APPELLANT'S BRIEF", "meta": ["2024 KY APP. CT. BRIEFS LEXIS 10"]}],
                    },
                    "party_hits": {},
                }),
                encoding="utf-8",
            )

            with patch("bpm_auto_process.fetch_ctrack_case", return_value={"short_title": "ACME CORP V. BETA LLC", "case_type": "CIVIL"}):
                ledger = run_auto_process(root, lexis_json=lexis_file)

            self.assertEqual(ledger["included"], ["KYCOA_2024-CA-0200_AppellantBrief.pdf"])
            self.assertEqual(len(ledger["excluded_dupla"]), 1)
            self.assertTrue((root / "EXCLUDED" / "KYCOA_2024-CA-0100_AppellantBrief_DupLA.pdf").exists())
            self.assertTrue((root / "EXCLUDED" / "KYCOA_2024-CA-0201_AppellantBrief.pdf").exists())
            self.assertTrue((root / "FOR_DELETION" / "KYCOA_2024-CA-0300_AppellantBrief.pdf").exists())
            self.assertTrue((root / "FOR_DELETION" / "pages_for_deletion_list.txt").exists())
            self.assertTrue((root / "NEEDS_REVIEW" / "KYCOA_2024-CA-0400_AppellantBrief.pdf").exists())
            self.assertTrue((root / "NEEDS_REVIEW" / "needs_review_list.txt").exists())

            # Verify sticky notes exist on BOTH excluded files and NOT on INCLUDED
            for fn in ("KYCOA_2024-CA-0100_AppellantBrief_DupLA.pdf", "KYCOA_2024-CA-0201_AppellantBrief.pdf"):
                d = pymupdf.open(root / "EXCLUDED" / fn)
                self.assertTrue(any(a.type[0] == 0 for a in (d[0].annots() or [])))
                d.close()
            d_inc = pymupdf.open(root / "INCLUDED" / "KYCOA_2024-CA-0200_AppellantBrief.pdf")
            self.assertFalse(any(a.type[0] == 0 for a in (d_inc[0].annots() or [])))
            d_inc.close()

            self.assertEqual(format_page_ranges([11, 12, 13, 20, 25, 26]), "11-13, 20, 25-26")


if __name__ == "__main__":
    unittest.main()
