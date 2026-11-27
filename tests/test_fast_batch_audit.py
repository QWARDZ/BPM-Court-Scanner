import json
import sys
import tempfile
import unittest
from pathlib import Path
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "KYCOA_BPM_Process"))

from fast_batch_audit import (
    DOCKET_RE,
    build_docket_or_query,
    chunk_list,
    extract_unique_party_token,
    is_clerk_notice_or_joinder,
    normalize_docket,
    strip_ctrack_stamp,
)
from kycoa_bpm_sorter import process_bpm_folder


class FastBatchAuditTests(unittest.TestCase):
    def test_normalize_docket(self):
        self.assertEqual(normalize_docket("2025-CA1563"), "2025-CA-1563")
        self.assertEqual(normalize_docket("2026-CA-00093"), "2026-CA-0093")
        self.assertEqual(normalize_docket("2026-CA-0024"), "2026-CA-0024")

    def test_docket_re_matches_underscore_delimited_filename(self):
        m = DOCKET_RE.search("KYCOA_2024-CA-0287_AppellantBrief(2).pdf")
        self.assertIsNotNone(m)
        self.assertEqual(normalize_docket(m.group(1)), "2024-CA-0287")

    def test_strip_ctrack_stamp(self):
        stamped = "000001 of 000006 Filed 26-CA-0064 06/11/2026 Kate R. Morgan, Clerk, Kentucky Court of Appeals Appendix 3"
        self.assertEqual(strip_ctrack_stamp(stamped), "")

    def test_build_docket_or_query_and_chunk(self):
        chunks = chunk_list(["2026-CA-0016", "2026-CA-0024", "2026-CA-0046"], 2)
        self.assertEqual(len(chunks), 2)
        q = build_docket_or_query(chunks[0])
        self.assertIn('"2026-CA-0016" OR "2026-CA-0016-MR" OR "2026-CA-000016"', q)
        self.assertIn('"2026-CA-0024-MR"', q)

    def test_is_clerk_notice_and_joinder(self):
        notice = "OFFICE OF CLERK OF COURT OF APPEALS\nThe document listed below has been filed"
        self.assertIn("Not a brief", is_clerk_notice_or_joinder(2, notice))
        joinder = "Appellant adopts and incorporates by reference the brief filed by co-appellee."
        self.assertIn("joinder brief", is_clerk_notice_or_joinder(4, joinder))
        substantive = "Appellant adopts arguments and cites Smith v. Jones, 123 S.W.3d 456 (Ky. 2005)."
        self.assertIsNone(is_clerk_notice_or_joinder(4, substantive))

    def test_extract_unique_party_token_avoids_government_words(self):
        token = extract_unique_party_token("NYCEA ELDER\nV.\nADMINISTRATIVE OFFICE OF THE COURTS, KENTUCKY", "")
        self.assertEqual(token, "ELDER")

    def test_sorter_uses_dupla_only_for_lexis_duplicates(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 1) Lexis duplicate brief -> should become *_DupLA.pdf
            d1 = pymupdf.open()
            p1 = d1.new_page()
            p1.insert_text((72, 72), "COMMONWEALTH OF KENTUCKY COURT OF APPEALS 2024-CA-0100 BRIEF FOR APPELLANT")
            d1.save(str(root / "KYCOA_2024-CA-0100_AppellantBrief.pdf"))
            d1.close()

            # 2) Blank/unreadable brief (non-Lexis exclusion) -> should keep original *.pdf name + sticky
            d2 = pymupdf.open()
            d2.new_page()
            d2.save(str(root / "KYCOA_2024-CA-0200_AppelleeBrief(2).pdf"))
            d2.close()

            audit_json = root / "lexis_audit.json"
            audit_json.write_text(json.dumps({
                "2024-CA-0100": {"has_results": True, "cards": ["BRIEF FOR APPELLANT"]},
                "2024-CA-0200": {"has_results": False, "cards": []},
            }), encoding="utf-8")

            process_bpm_folder(str(root), lexis_audit_file=str(audit_json))
            exc_names = sorted(p.name for p in (root / "EXCLUDED").glob("*.pdf"))
            self.assertEqual(exc_names, [
                "KYCOA_2024-CA-0100_AppellantBrief_DupLA.pdf",
                "KYCOA_2024-CA-0200_AppelleeBrief(2).pdf",
            ])


if __name__ == "__main__":
    unittest.main()
