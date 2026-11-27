"""Cross-Platform KYCOA BPM Appellate Deep-Scan, Non-Destructive Stager & Verifier.

Designed for dual execution:
  1. On Muse's Linux cloud sandbox (cloned directly from GitHub against Google Drive PDFs):
     - `deep-scan`: Inspects EVERY PDF across INCLUDED/, EXCLUDED/, FOR_DELETION/, and
       NEEDS_REVIEW/, runs dark-page inversion diagnostics (distinguishing legible negative
       scans from solid-black pages), runs cross-platform Tesseract OCR when available, and
       renders 150-DPI PNG inspection cards for every scanned/garbled/flagged/ambiguous page.
     - `stage-updates`: Creates a non-destructive `MUSE_UPDATES/` directory containing our
       standard `INCLUDED/`, `EXCLUDED/`, and `FOR_DELETION/` folders (leaving the original
       batch untouched!), automatically stripping or stamping Page 1 Yellow Sticky Notes and
       generating a 100% formal SharePoint-ready `pages_for_deletion_list.txt`.
  2. On both Muse's monitor AND local Windows PC (`Verify_SharePoint_Ready.bat`):
     - `verify`: 10-point zero-error audit proving 100% compliance before SharePoint upload.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import pymupdf

from bpm_auto_process import write_formal_deletion_manifest
from bpm_page_classifier import classify_document, format_page_ranges, needs_page_ocr
from fast_batch_audit import DOCKET_RE, is_clerk_notice_or_joinder, normalize_docket, strip_ctrack_stamp

PROHIBITED_MANIFEST_RE = re.compile(
    r"(?:prepared\s+by|\bintern\b|\bedward\b|delete\s+page\s+lang|hi\s+ma['’]?am|"
    r"qa-audited|added\s+by\s+qa\s+audit|needs_review\s+folder\s+resolutions|"
    r"\b(?!000|666|9\d\d)\d{3}-\d{2}-\d{4}\b)",
    re.IGNORECASE,
)


def strip_sticky_notes_and_save(src_pdf: Path, dst_pdf: Path) -> None:
    """Copy a PDF to dst_pdf while removing any Text/Sticky-Note annotations."""
    dst_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(src_pdf))
    modified = False
    for page in doc:
        annots = list(page.annots() or [])
        for annot in annots:
            if annot.type[0] == pymupdf.PDF_ANNOT_TEXT or "Exclude" in (annot.info.get("content") or ""):
                page.delete_annot(annot)
                modified = True
    if modified:
        tmp = dst_pdf.with_suffix(".clean.tmp.pdf")
        doc.save(str(tmp), deflate=True)
        doc.close()
        tmp.replace(dst_pdf)
    else:
        doc.close()
        if src_pdf.resolve() != dst_pdf.resolve():
            shutil.copy2(src_pdf, dst_pdf)


def stamp_clean_sticky_note(src_pdf: Path, dst_pdf: Path, note_text: str) -> None:
    """Copy src_pdf to dst_pdf, clear old sticky notes, and stamp a Page 1 top-right yellow note."""
    dst_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(str(src_pdf))
    if len(doc) == 0:
        doc.close()
        if src_pdf.resolve() != dst_pdf.resolve():
            shutil.copy2(src_pdf, dst_pdf)
        return
    for page in doc:
        for annot in list(page.annots() or []):
            if annot.type[0] == pymupdf.PDF_ANNOT_TEXT:
                page.delete_annot(annot)
    p1 = doc[0]
    pt = pymupdf.Point(max(p1.rect.width - 55, 20), 40)
    annot = p1.add_text_annot(pt, note_text, icon="Comment")
    annot.set_colors(stroke=(1.0, 0.9, 0.2))
    annot.set_info(title="BPM Exclusion Note", content=note_text)
    annot.update()
    tmp = dst_pdf.with_suffix(".stamped.tmp.pdf")
    doc.save(str(tmp), deflate=True)
    doc.close()
    tmp.replace(dst_pdf)


def get_sticky_notes(pdf_path: Path) -> list[str]:
    """Return text contents of all sticky/text annotations across a PDF."""
    notes: list[str] = []
    doc = pymupdf.open(str(pdf_path))
    for page in doc:
        for annot in page.annots() or []:
            if annot.type[0] == pymupdf.PDF_ANNOT_TEXT:
                notes.append((annot.info.get("content") or "").strip())
    doc.close()
    return notes


def analyze_dark_page(page: pymupdf.Page) -> dict:
    """Distinguish genuinely solid-black pages from legible white-on-black negative scans."""
    pix = page.get_pixmap(dpi=72, colorspace=pymupdf.csGRAY)
    samples = pix.samples
    total = max(len(samples), 1)
    dark_ratio = sum(1 for b in samples if b < 45) / total
    bright_ink_ratio = sum(1 for b in samples if b > 150) / total
    blank_ratio = sum(1 for b in samples if b > 248) / total
    if dark_ratio > 0.65:
        if 0.0005 <= bright_ink_ratio <= 0.38:
            return {"state": "INVERTED_NEGATIVE_SCAN", "dark_ratio": round(dark_ratio, 3), "bright_ratio": round(bright_ink_ratio, 5)}
        return {"state": "SOLID_BLACK_ILLEGIBLE", "dark_ratio": round(dark_ratio, 3), "bright_ratio": round(bright_ink_ratio, 5)}
    if blank_ratio > 0.997 and len(page.get_images()) == 0:
        return {"state": "BLANK_PAGE", "dark_ratio": round(dark_ratio, 3), "bright_ratio": round(bright_ink_ratio, 5)}
    return {"state": "NORMAL", "dark_ratio": round(dark_ratio, 3), "bright_ratio": round(bright_ink_ratio, 5)}


def try_tesseract_ocr(png_path: Path) -> str:
    """Run cross-platform `tesseract` CLI on a rendered PNG if installed."""
    if not shutil.which("tesseract"):
        return ""
    try:
        proc = subprocess.run(
            ["tesseract", str(png_path), "stdout", "--psm", "6"],
            capture_output=True, text=True, timeout=25, check=False,
        )
        return proc.stdout or ""
    except Exception:
        return ""


def render_inspection_png(page: pymupdf.Page, out_png: Path, invert: bool = False) -> str:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    pix = page.get_pixmap(dpi=150)
    if invert:
        pix.invert_irect(pix.irect)
    pix.save(str(out_png))
    return str(out_png)


def run_deep_scan(batch_dir: str | Path, render_dir: str | Path | None = None, json_out: str | Path | None = None) -> dict:
    """Deep-scan every PDF across all batch folders and render visual inspection PNGs."""
    root = Path(batch_dir).resolve()
    cards_dir = Path(render_dir).resolve() if render_dir else root / "_muse_visual_cards"
    report_items: list[dict] = []

    all_pdfs = sorted(
        p for p in root.rglob("*.pdf")
        if "MUSE_UPDATES" not in p.parts and "_muse_visual_cards" not in p.parts
    )

    for pdf_path in all_pdfs:
        rel_parts = pdf_path.relative_to(root).parts
        bucket = rel_parts[0] if len(rel_parts) > 1 else "ROOT"
        is_dupla = pdf_path.name.lower().endswith("_dupla.pdf")
        has_legacy_exclude_suffix = pdf_path.name.lower().endswith("_exclude.pdf")
        stickies = get_sticky_notes(pdf_path)

        if is_dupla and bucket == "EXCLUDED":
            report_items.append({
                "file": pdf_path.name, "bucket": bucket, "pages": 0, "is_dupla": True,
                "sticky_notes": stickies,
                "hygiene_flags": [] if stickies else ["MISSING_STICKY_NOTE_ON_DUPLA"],
                "visual_cards": [],
            })
            continue

        doc = pymupdf.open(str(pdf_path))
        n_pages = len(doc)
        page_texts: list[str] = []
        image_counts: list[int] = []
        dark_flags: list[str] = []
        page_diagnostics: list[dict] = []
        visual_cards: list[str] = []
        safe_stem = re.sub(r"[^A-Za-z0-9_.-]", "_", pdf_path.stem)

        for idx, page in enumerate(doc, 1):
            txt = page.get_text("text") or ""
            img_cnt = len(page.get_images())
            needs_visual = needs_page_ocr(txt, img_cnt)
            visual_state = "NORMAL"

            if len(strip_ctrack_stamp(txt).strip()) < 80:
                diag = analyze_dark_page(page)
                visual_state = diag["state"]
                if visual_state == "SOLID_BLACK_ILLEGIBLE":
                    dark_flags.append(f"p.{idx} SOLID_BLACK")
                    page_diagnostics.append({"page": idx, "note": "SOLID_BLACK_ILLEGIBLE (verify via _INVERTED.png; exclude if caption/body text is unrecoverable)"})
                    needs_visual = True
                elif visual_state == "INVERTED_NEGATIVE_SCAN":
                    page_diagnostics.append({"page": idx, "note": "INVERTED_NEGATIVE_SCAN (check legibility; do NOT auto-exclude if readable)"})
                    needs_visual = True
                elif visual_state == "BLANK_PAGE":
                    dark_flags.append(f"p.{idx} BLANK")

            should_render = (
                needs_visual
                or bucket in ("NEEDS_REVIEW", "FOR_DELETION") and (needs_visual or idx == 1)
                or (bucket == "EXCLUDED" and not is_dupla and idx <= 2)
            )
            if should_render:
                png_file = cards_dir / bucket / f"{safe_stem}_p{idx:03d}.png"
                visual_cards.append(render_inspection_png(page, png_file, invert=False))
                ocr_txt = ""
                if visual_state in ("INVERTED_NEGATIVE_SCAN", "SOLID_BLACK_ILLEGIBLE"):
                    inv_png = cards_dir / bucket / f"{safe_stem}_p{idx:03d}_INVERTED.png"
                    visual_cards.append(render_inspection_png(page, inv_png, invert=True))
                    ocr_txt = try_tesseract_ocr(inv_png)
                elif needs_visual:
                    ocr_txt = try_tesseract_ocr(png_file)
                if ocr_txt.strip():
                    txt = f"{txt}\n{ocr_txt}"

            page_texts.append(txt)
            image_counts.append(img_cnt)

        doc.close()
        full_text = "\n".join(page_texts)
        auto_excl = is_clerk_notice_or_joinder(n_pages, full_text)
        cls = classify_document(page_texts, image_counts, dark_flags, auto_excl)

        # Render any classifier-flagged deletion pages not yet rendered
        if cls.deletion_hits:
            doc = pymupdf.open(str(pdf_path))
            for hit in cls.deletion_hits:
                png_file = cards_dir / bucket / f"{safe_stem}_p{hit.page_num:03d}.png"
                if not png_file.exists():
                    visual_cards.append(render_inspection_png(doc[hit.page_num - 1], png_file))
            doc.close()

        hygiene_flags: list[str] = []
        if has_legacy_exclude_suffix:
            hygiene_flags.append("LEGACY_EXCLUDE_FILENAME_SUFFIX")
        if bucket == "INCLUDED" and stickies:
            hygiene_flags.append("UNEXPECTED_STICKY_NOTE_IN_INCLUDED")
        if bucket == "EXCLUDED" and not stickies:
            hygiene_flags.append("MISSING_STICKY_NOTE_IN_EXCLUDED")
        if bucket == "INCLUDED" and (cls.whole_doc_exclude_reason or cls.deletion_hits or cls.review_reasons):
            hygiene_flags.append("POTENTIAL_ISSUE_IN_INCLUDED_CHECK_NOW")

        m_dk = DOCKET_RE.search(pdf_path.name)
        report_items.append({
            "file": pdf_path.name,
            "rel_path": str(pdf_path.relative_to(root)),
            "bucket": bucket,
            "docket": normalize_docket(m_dk.group(1)) if m_dk else "",
            "pages": n_pages,
            "is_dupla": False,
            "sticky_notes": stickies,
            "hygiene_flags": hygiene_flags,
            "page_diagnostics": page_diagnostics,
            "classifier_exclude": cls.whole_doc_exclude_reason,
            "classifier_deletions": [{"page": h.page_num, "category": h.category, "detail": h.detail} for h in cls.deletion_hits],
            "classifier_review_reasons": cls.review_reasons,
            "visual_cards": visual_cards,
        })

    summary = {
        "batch_dir": str(root),
        "total_pdfs": len(report_items),
        "visual_cards_rendered": sum(len(it["visual_cards"]) for it in report_items),
        "flagged_attention_count": sum(
            1 for it in report_items
            if it["hygiene_flags"] or it["bucket"] == "NEEDS_REVIEW" or it["page_diagnostics"]
        ),
        "items": report_items,
    }
    out_path = Path(json_out).resolve() if json_out else (cards_dir / "deep_scan_report.json")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"[DEEP-SCAN COMPLETE] Scanned {summary['total_pdfs']} PDFs | Rendered {summary['visual_cards_rendered']} visual PNG cards -> {out_path}")
    return summary


def stage_muse_updates(batch_dir: str | Path, spec_path: str | Path) -> Path:
    """Create non-destructive `MUSE_UPDATES/` with INCLUDED/, EXCLUDED/, FOR_DELETION/."""
    root = Path(batch_dir).resolve()
    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    batch_label = spec.get("batch_label") or root.name

    updates_dir = root / "MUSE_UPDATES"
    if updates_dir.exists():
        shutil.rmtree(updates_dir)
    inc_dir = updates_dir / "INCLUDED"
    exc_dir = updates_dir / "EXCLUDED"
    del_dir = updates_dir / "FOR_DELETION"
    for d in (inc_dir, exc_dir, del_dir):
        d.mkdir(parents=True, exist_ok=True)

    pdf_lookup = {
        p.name: p for p in root.rglob("*.pdf")
        if "MUSE_UPDATES" not in p.parts and "_muse_visual_cards" not in p.parts
    }
    change_lines = [
        "=" * 96,
        f"MUSE QA UPDATES STAGING SUMMARY — {batch_label}",
        "Original folders were left 100% UNTOUCHED. Review staged updates below:",
        "=" * 96,
        "",
    ]

    for ch in spec.get("changes", []):
        src_name = ch["file"]
        src_path = pdf_lookup.get(src_name)
        if not src_path:
            raise FileNotFoundError(f"Source PDF not found in batch: {src_name}")
        clean_name = re.sub(r"_Exclude(?=\.pdf$)", "", src_name, flags=re.IGNORECASE)
        target = ch["target_folder"].upper()
        reason = ch.get("reason", "")

        if target == "INCLUDED":
            clean_name = re.sub(r"_DupLA(?=\.pdf$)", "", clean_name, flags=re.IGNORECASE)
            strip_sticky_notes_and_save(src_path, inc_dir / clean_name)
            change_lines.append(f"[-> INCLUDED/]     {clean_name} (from {src_path.parent.name}/) | {reason}")
        elif target == "EXCLUDED":
            is_lexis_dup = bool(ch.get("is_lexis_duplicate", False))
            out_name = clean_name
            if is_lexis_dup and not out_name.lower().endswith("_dupla.pdf"):
                out_name = f"{Path(out_name).stem}_DupLA.pdf"
            elif not is_lexis_dup:
                out_name = re.sub(r"_DupLA(?=\.pdf$)", "", out_name, flags=re.IGNORECASE)
            sticky = ch.get("sticky_note") or "Exclude: Ineligible brief"
            stamp_clean_sticky_note(src_path, exc_dir / out_name, sticky)
            change_lines.append(f"[-> EXCLUDED/]     {out_name} (from {src_path.parent.name}/) | Sticky: {sticky} | {reason}")
        elif target == "FOR_DELETION":
            clean_name = re.sub(r"_DupLA(?=\.pdf$)", "", clean_name, flags=re.IGNORECASE)
            strip_sticky_notes_and_save(src_path, del_dir / clean_name)
            change_lines.append(f"[-> FOR_DELETION/] {clean_name} (from {src_path.parent.name}/) | Pages: {ch.get('pages_str', '')} | {reason}")
        else:
            raise ValueError(f"Unsupported target_folder: {target}")

    manifest_entries: list[dict] = []
    for item in spec.get("deletion_manifest", []):
        fname = item["name"]
        pages_list = sorted(set(int(p) for p in item["pages"]))
        src_pdf = (del_dir / fname) if (del_dir / fname).exists() else pdf_lookup.get(fname)
        total_pages = item.get("total_pages")
        if not total_pages and src_pdf and src_pdf.exists():
            with pymupdf.open(str(src_pdf)) as d:
                total_pages = len(d)
        manifest_entries.append({
            "name": fname,
            "total_pages": total_pages or 0,
            "pages_str": item.get("pages_str") or format_page_ranges(pages_list),
            "count": len(pages_list),
            "summary_cat": item["summary_cat"],
            "notes": item["notes"],
        })

    if manifest_entries:
        write_formal_deletion_manifest(batch_label, del_dir, manifest_entries)

    (updates_dir / "MUSE_CHANGE_LOG.txt").write_text("\n".join(change_lines) + "\n", encoding="utf-8")
    print(f"[STAGED] Created non-destructive MUSE_UPDATES folder at: {updates_dir}")
    return updates_dir


def verify_folder_ready(target_dir: str | Path, allow_partial_staging: bool = False) -> tuple[bool, list[str]]:
    """Run 10-point zero-error audit before SharePoint upload."""
    root = Path(target_dir).resolve()
    errors: list[str] = []

    for sub in root.iterdir():
        if sub.is_dir() and "with pages for deletion" in sub.name.lower():
            errors.append(f"Legacy deletion folder name detected ('{sub.name}') — must be 'FOR_DELETION'")

    rev_dir = root / "NEEDS_REVIEW"
    if not allow_partial_staging and rev_dir.exists() and any(rev_dir.glob("*.pdf")):
        errors.append(f"Unresolved PDFs remain in NEEDS_REVIEW/ ({len(list(rev_dir.glob('*.pdf')))} files)")

    inc_pdfs = sorted((root / "INCLUDED").glob("*.pdf")) if (root / "INCLUDED").exists() else []
    exc_pdfs = sorted((root / "EXCLUDED").glob("*.pdf")) if (root / "EXCLUDED").exists() else []
    del_pdfs = sorted((root / "FOR_DELETION").glob("*.pdf")) if (root / "FOR_DELETION").exists() else []

    seen: dict[str, str] = {}
    for bucket_name, plist in (("INCLUDED", inc_pdfs), ("EXCLUDED", exc_pdfs), ("FOR_DELETION", del_pdfs)):
        for p in plist:
            base = re.sub(r"_(?:DupLA|Exclude)(?=\.pdf$)", "", p.name, flags=re.IGNORECASE).lower()
            if base in seen:
                errors.append(f"Duplicate overlap across folders: {p.name} in {bucket_name} and {seen[base]}")
            seen[base] = bucket_name
            if p.name.lower().endswith("_exclude.pdf"):
                errors.append(f"Forbidden '_Exclude' filename suffix: {bucket_name}/{p.name}")

    for p in inc_pdfs:
        if p.name.lower().endswith("_dupla.pdf"):
            errors.append(f"*_DupLA.pdf misplaced inside INCLUDED/: {p.name}")
        if get_sticky_notes(p):
            errors.append(f"Sticky note found inside INCLUDED/ PDF: {p.name}")

    for p in exc_pdfs:
        notes = get_sticky_notes(p)
        if not notes:
            errors.append(f"Missing Page 1 Yellow Sticky Note in EXCLUDED/: {p.name}")
        is_dupla = p.name.lower().endswith("_dupla.pdf")
        mentions_lexis = any("lexis" in n.lower() for n in notes)
        if is_dupla and notes and not mentions_lexis:
            errors.append(f"Non-Lexis exclusion wrongly carries '_DupLA.pdf' suffix: {p.name}")

    for p in del_pdfs:
        if get_sticky_notes(p):
            errors.append(f"Sticky note found inside FOR_DELETION/ PDF: {p.name}")

    manifest_path = root / "FOR_DELETION" / "pages_for_deletion_list.txt"
    if del_pdfs and not manifest_path.exists():
        errors.append("Missing FOR_DELETION/pages_for_deletion_list.txt")
    if manifest_path.exists():
        txt = manifest_path.read_text(encoding="utf-8", errors="replace")
        bad = PROHIBITED_MANIFEST_RE.search(txt)
        if bad:
            errors.append(f"Prohibited informal/personal/SSN text in pages_for_deletion_list.txt: '{bad.group(0)}'")
        if not allow_partial_staging:
            for p in del_pdfs:
                if p.name not in txt:
                    errors.append(f"FOR_DELETION PDF missing from pages_for_deletion_list.txt: {p.name}")

    ok = len(errors) == 0
    status = "PASS (100% SHAREPOINT READY)" if ok else f"FAIL ({len(errors)} issue(s))"
    print(f"[VERIFY {status}] {root}")
    for err in errors:
        print(f"  [!] {err}")
    return ok, errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Muse & Local KYCOA BPM Appellate Specialist Bot")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("deep-scan", help="Deep-scan all batch folders and render PNG inspection cards")
    p_scan.add_argument("batch_dir")
    p_scan.add_argument("--render-dir", default=None)
    p_scan.add_argument("--json-out", default=None)

    p_stage = sub.add_parser("stage-updates", help="Create non-destructive MUSE_UPDATES/ folder")
    p_stage.add_argument("batch_dir")
    p_stage.add_argument("--spec", required=True)

    p_ver = sub.add_parser("verify", help="Run 10-point zero-error SharePoint readiness check")
    p_ver.add_argument("target_dir")
    p_ver.add_argument("--partial", action="store_true", help="Verify a MUSE_UPDATES staging folder")

    args = parser.parse_args()
    if args.cmd == "deep-scan":
        run_deep_scan(args.batch_dir, args.render_dir, args.json_out)
        return 0
    if args.cmd == "stage-updates":
        stage_muse_updates(args.batch_dir, args.spec)
        return 0
    if args.cmd == "verify":
        ok, _ = verify_folder_ready(args.target_dir, allow_partial_staging=args.partial)
        return 0 if ok else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
