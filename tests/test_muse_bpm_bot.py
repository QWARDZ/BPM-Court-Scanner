"""Unit tests for muse_bpm_bot.py (deep-scan, non-destructive MUSE_UPDATES staging, and verify)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
PROCESS_DIR = ROOT / "KYCOA_BPM_Process"
if str(PROCESS_DIR) not in sys.path:
    sys.path.insert(0, str(PROCESS_DIR))

from muse_bpm_bot import (
    get_sticky_notes,
    run_deep_scan,
    stage_muse_updates,
    stamp_clean_sticky_note,
    verify_folder_ready,
)


def _make_pdf(path: Path, pages_spec: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    for spec in pages_spec:
        page = doc.new_page(width=612, height=792)
        bg = spec.get("bg")
        if bg is not None:
            page.draw_rect(page.rect, color=bg, fill=bg)
        txt = spec.get("text", "")
        if txt:
            color = spec.get("text_color", (0, 0, 0))
            page.insert_textbox(pymupdf.Rect(50, 60, 560, 740), txt, fontsize=12, color=color)
    doc.save(str(path))
    doc.close()


class MuseBpmBotTests(unittest.TestCase):
    def test_deep_scan_distinguishes_inverted_negative_from_solid_black(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            # 1. Legible white-on-black negative scan on Page 1
            _make_pdf(
                batch / "NEEDS_REVIEW" / "KYCOA_2023-CA-1421_AppellantBrief.pdf",
                [
                    {
                        "bg": (0, 0, 0),
                        "text_color": (1, 1, 1),
                        "text": "KENTUCKY COURT OF APPEALS\n2023-CA-1421\nSMITH v. JONES\nAPPELLANT BRIEF\nTENDERED",
                    },
                    {"text": "ARGUMENT\n" + ("Substantive legal argument text. " * 25)},
                ],
            )
            # 2. Genuinely solid black Page 1 with zero ink
            _make_pdf(
                batch / "NEEDS_REVIEW" / "KYCOA_2023-CA-1468_AppellantBrief.pdf",
                [
                    {"bg": (0, 0, 0), "text": ""},
                    {"text": "ARGUMENT\n" + ("Substantive legal argument text. " * 25)},
                ],
            )
            # Strip extractable text from both Page 1s by rasterizing Page 1 as image-only PDFs
            for pdf_file in (batch / "NEEDS_REVIEW").glob("*.pdf"):
                src = pymupdf.open(str(pdf_file))
                pix = src[0].get_pixmap(dpi=100)
                p2_txt = src[1].get_text("text")
                src.close()
                rebuilt = pymupdf.open()
                pg1 = rebuilt.new_page(width=612, height=792)
                pg1.insert_image(pg1.rect, pixmap=pix)
                pg2 = rebuilt.new_page(width=612, height=792)
                pg2.insert_textbox(pymupdf.Rect(50, 60, 560, 740), p2_txt, fontsize=11)
                rebuilt.save(str(pdf_file))
                rebuilt.close()

            cards = batch / "_cards"
            summary = run_deep_scan(batch, render_dir=cards)
            by_name = {it["file"]: it for it in summary["items"]}

            inv_item = by_name["KYCOA_2023-CA-1421_AppellantBrief.pdf"]
            self.assertTrue(any("INVERTED_NEGATIVE_SCAN" in d["note"] for d in inv_item["page_diagnostics"]))
            self.assertTrue(any(p.endswith("_INVERTED.png") for p in inv_item["visual_cards"]))

            blk_item = by_name["KYCOA_2023-CA-1468_AppellantBrief.pdf"]
            self.assertTrue(any("SOLID_BLACK_ILLEGIBLE" in d["note"] for d in blk_item["page_diagnostics"]))
            self.assertTrue(any("p.1 SOLID_BLACK" in r for r in blk_item["classifier_review_reasons"]))

    def test_stage_updates_is_non_destructive_and_passes_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            p_rev_inc = batch / "NEEDS_REVIEW" / "KYCOA_2024-CA-0101_AppellantBrief.pdf"
            p_rev_exc = batch / "NEEDS_REVIEW" / "KYCOA_2024-CA-0102_AppellantBrief.pdf"
            p_false_exc = batch / "EXCLUDED" / "KYCOA_2024-CA-0103_AppelleeBrief_Exclude.pdf"
            p_del = batch / "FOR_DELETION" / "KYCOA_2024-CA-0104_AppellantBrief.pdf"

            for p in (p_rev_inc, p_rev_exc, p_false_exc, p_del):
                _make_pdf(p, [{"text": "KENTUCKY COURT OF APPEALS 2024-CA-0101 BRIEF"} for _ in range(10)])
            stamp_clean_sticky_note(p_false_exc, p_false_exc, "Exclude: Old wrong note")

            spec = {
                "batch_label": "TEST_BATCH_2024",
                "changes": [
                    {"file": "KYCOA_2024-CA-0101_AppellantBrief.pdf", "target_folder": "INCLUDED", "reason": "Verified clean"},
                    {
                        "file": "KYCOA_2024-CA-0102_AppellantBrief.pdf",
                        "target_folder": "EXCLUDED",
                        "sticky_note": "Exclude: Page 1 solid black / illegible — caption page content missing",
                        "reason": "Solid black p.1",
                    },
                    {
                        "file": "KYCOA_2024-CA-0103_AppelleeBrief_Exclude.pdf",
                        "target_folder": "INCLUDED",
                        "reason": "Stripped legacy _Exclude and sticky note",
                    },
                ],
                "deletion_manifest": [
                    {
                        "name": "KYCOA_2024-CA-0104_AppellantBrief.pdf",
                        "pages": [8, 9, 10],
                        "summary_cat": "Westlaw printout",
                        "notes": ["Delete Pages 8-10 (3 pages): Westlaw printout (Smith v. Com., © Thomson Reuters)."],
                    }
                ],
            }
            spec_file = batch / "decisions.json"
            spec_file.write_text(json.dumps(spec), encoding="utf-8")

            updates_dir = stage_muse_updates(batch, spec_file)

            # Original files remain 100% untouched!
            self.assertTrue(p_rev_inc.exists())
            self.assertTrue(p_rev_exc.exists())
            self.assertTrue(p_false_exc.exists())

            # Staged MUSE_UPDATES uses standard INCLUDED/, EXCLUDED/, FOR_DELETION/
            staged_inc_clean = updates_dir / "INCLUDED" / "KYCOA_2024-CA-0103_AppelleeBrief.pdf"
            self.assertTrue(staged_inc_clean.exists())
            self.assertEqual(get_sticky_notes(staged_inc_clean), [])

            staged_exc = updates_dir / "EXCLUDED" / "KYCOA_2024-CA-0102_AppellantBrief.pdf"
            self.assertTrue(staged_exc.exists())
            self.assertIn("solid black", get_sticky_notes(staged_exc)[0])

            manifest_txt = (updates_dir / "FOR_DELETION" / "pages_for_deletion_list.txt").read_text(encoding="utf-8")
            self.assertIn("KYCOA_2024-CA-0104_AppellantBrief.pdf", manifest_txt)
            self.assertNotIn("Intern", manifest_txt)

            ok, errs = verify_folder_ready(updates_dir, allow_partial_staging=True)
            self.assertTrue(ok, errs)

    def test_verify_catches_informal_manifest_and_missing_sticky(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            batch = Path(tmp)
            p_exc = batch / "EXCLUDED" / "KYCOA_2024-CA-0500_AppellantBrief.pdf"
            p_del = batch / "FOR_DELETION" / "KYCOA_2024-CA-0501_AppellantBrief.pdf"
            _make_pdf(p_exc, [{"text": "Excluded without sticky"}])
            _make_pdf(p_del, [{"text": "Brief with deletion"}])
            (batch / "FOR_DELETION" / "pages_for_deletion_list.txt").write_text(
                "Prepared by: John Edward Bearneza (Intern)\nHi Ma'am, good day po!\n",
                encoding="utf-8",
            )
            ok, errs = verify_folder_ready(batch)
            self.assertFalse(ok)
            self.assertTrue(any("Missing Page 1 Yellow Sticky Note" in e for e in errs))
            self.assertTrue(any("Prohibited informal/personal/SSN text" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
