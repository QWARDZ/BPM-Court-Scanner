"""All-in-One Conservative Zero-Leak KYCOA BPM Auto-Processor.

Executes end-to-end KYCOA brief sorting locally with near-zero AI token usage:
  1. Parallel PyMuPDF inspection + garbled-font / image-page detection
  2. Parallel KYCOA C-Track verification + 4-worker WinRT OCR
  3. Live Chrome CDP (urn:hlct:4) Lexis Advance check + Document-Level Matching
  4. MD5 / Consolidated duplicate & whole-document exclusion filtering
  5. Conservative Zero-Leak routing into formal INCLUDED/, EXCLUDED/ (*_DupLA.pdf
     or original *.pdf + Page 1 Yellow Sticky Notes), FOR_DELETION/ (+ formal
     pages_for_deletion_list.txt), and NEEDS_REVIEW/ (+ needs_review_list.txt).
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import shutil
import time
import urllib.request
from pathlib import Path

import pymupdf

from bpm_lexis_matcher import match_docket_pdfs_to_lexis
from bpm_page_classifier import classify_document, format_page_ranges, needs_page_ocr
from fast_batch_audit import (
    DOCKET_RE,
    extract_unique_party_token,
    fetch_ctrack_case,
    is_clerk_notice_or_joinder,
    normalize_docket,
    run_chunked_lexis_cdp,
    run_parallel_ocr,
    strip_ctrack_stamp,
)


def add_sticky_note_to_pdf(pdf_path: Path, note_text: str) -> None:
    """Stamp an Adobe-compatible Page 1 top-right yellow sticky note atomically."""
    doc = pymupdf.open(str(pdf_path))
    if len(doc) == 0:
        doc.close()
        return
    page = doc[0]
    pt = pymupdf.Point(max(page.rect.width - 55, 20), 40)
    annot = page.add_text_annot(pt, note_text, icon="Comment")
    annot.set_colors(stroke=(1.0, 0.9, 0.2))
    annot.set_info(title="BPM Exclusion Note", content=note_text)
    annot.update()
    tmp = pdf_path.with_suffix(".tmp.pdf")
    doc.save(str(tmp), deflate=True)
    doc.close()
    tmp.replace(pdf_path)


def inspect_pdf_full(args: tuple[Path, Path]) -> dict:
    """Inspect a single PDF: MD5, body signature, page texts, image counts, OCR targets."""
    pdf_path, root = args
    rel = str(pdf_path.relative_to(root))
    m = DOCKET_RE.search(pdf_path.name) or DOCKET_RE.search(pdf_path.parent.name)
    docket = normalize_docket(m.group(1)) if m else pdf_path.parent.name
    md5 = hashlib.md5(pdf_path.read_bytes()).hexdigest()

    doc = pymupdf.open(pdf_path)
    n_pages = len(doc)
    if n_pages == 0:
        doc.close()
        return {
            "rel": rel, "name": pdf_path.name, "docket": docket, "md5": md5,
            "body_sig": "EMPTY", "pages": 0, "p1_preview": "", "sig_preview": "",
            "page_texts": [], "image_counts": [], "image_pages": [],
            "dark_or_blank": [], "auto_exclude": "Exclude: Zero-page corrupted PDF",
        }

    page_texts: list[str] = []
    image_counts: list[int] = []
    ocr_pages: list[int] = []
    dark_or_blank: list[str] = []
    sig_parts: list[str] = []

    for idx, pg in enumerate(doc, 1):
        txt = pg.get_text("text") or ""
        img_cnt = len(pg.get_images())
        page_texts.append(txt)
        image_counts.append(img_cnt)
        if idx <= 5:
            sig_parts.append(strip_ctrack_stamp(txt))
        if needs_page_ocr(txt, img_cnt):
            ocr_pages.append(idx)
        if len(txt.strip()) < 80:
            pix = pg.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
            samples = pix.samples
            ln = max(len(samples), 1)
            if sum(1 for b in samples if b < 40) / ln > 0.65:
                dark_or_blank.append(f"p.{idx} DARK")
            elif sum(1 for b in samples if b > 248) / ln > 0.997 and img_cnt == 0:
                dark_or_blank.append(f"p.{idx} BLANK")

    p12 = " ".join(page_texts[: min(2, n_pages)])
    last_p = page_texts[-1] if page_texts else ""
    doc.close()

    full_text = "\n".join(page_texts)
    body_sig_raw = f"{n_pages}|{' '.join(sig_parts)[:1000]}"
    return {
        "rel": rel,
        "name": pdf_path.name,
        "docket": docket,
        "md5": md5,
        "body_sig": hashlib.md5(body_sig_raw.encode("utf-8", errors="ignore")).hexdigest(),
        "pages": n_pages,
        "p1_preview": p12[:600],
        "sig_preview": last_p[-500:],
        "page_texts": page_texts,
        "image_counts": image_counts,
        "image_pages": ocr_pages,
        "dark_or_blank": dark_or_blank,
        "auto_exclude": is_clerk_notice_or_joinder(n_pages, full_text),
    }


def check_cdp_ready(cdp_port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{cdp_port}/json/list", timeout=3) as resp:
            tabs = json.loads(resp.read().decode("utf-8"))
            return any(t.get("type") == "page" for t in tabs)
    except Exception:
        return False


def write_formal_deletion_manifest(batch_label: str, del_dir: Path, del_entries: list[dict]) -> None:
    total_files = len(del_entries)
    total_pages = sum(e["count"] for e in del_entries)
    lines = [
        "=" * 106,
        "KENTUCKY COURT OF APPEALS (KYCOA) — PAGES FOR DELETION",
        f"Batch: {batch_label} | Total Files: {total_files} | Total Pages: {total_pages}",
        "=" * 106,
        "",
        f"{'Filename':<48} | {'Pages to Delete':<26} | {'Count':<5} | Category / Reason",
        "-" * 106,
    ]
    for e in sorted(del_entries, key=lambda x: x["name"]):
        lines.append(f"{e['name']:<48} | {e['pages_str']:<26} | {e['count']:<5} | {e['summary_cat']}")
    lines.extend([
        "-" * 106,
        f"{'TOTAL':<48} | {f'{total_files} PDFs':<26} | {total_pages:<5} | Pages for Deletion",
        "",
        "DETAILED NOTES (1-BASED PHYSICAL PDF PAGE NUMBERS)",
        "-" * 106,
    ])
    for idx, e in enumerate(sorted(del_entries, key=lambda x: x["name"]), 1):
        lines.append(f"{idx}. {e['name']} ({e['total_pages']} pages)")
        for note in e["notes"]:
            lines.append(f"   - {note}")
        lines.append("")
    (del_dir / "pages_for_deletion_list.txt").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def write_formal_review_manifest(batch_label: str, rev_dir: Path, rev_entries: list[dict]) -> None:
    lines = [
        "=" * 106,
        "KENTUCKY COURT OF APPEALS (KYCOA) — CONSERVATIVE QA REVIEW QUEUE",
        f"Batch: {batch_label} | Total Files Flagged for Human / Muse QA: {len(rev_entries)}",
        "=" * 106,
        "",
    ]
    for idx, e in enumerate(sorted(rev_entries, key=lambda x: x["name"]), 1):
        lines.append(f"{idx}. {e['name']} ({e['pages']} pages | Docket: {e['docket']})")
        for r in e["reasons"]:
            lines.append(f"   - {r}")
        lines.append("")
    (rev_dir / "needs_review_list.txt").write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")


def run_auto_process(
    batch_dir: str | Path,
    cdp_port: int = 9222,
    skip_lexis: bool = False,
    lexis_json: str | Path | None = None,
    dry_run: bool = False,
    keep_empty_dirs: bool = False,
) -> dict:
    t0 = time.time()
    root = Path(batch_dir).resolve()
    if not root.exists():
        raise FileNotFoundError(f"Batch folder not found: {root}")

    if not skip_lexis and not lexis_json and not check_cdp_ready(cdp_port):
        raise RuntimeError(
            f"Chrome Debug port {cdp_port} is closed. Launch Chrome first:\n"
            f'  chrome.exe --remote-debugging-port={cdp_port} --user-data-dir="C:\\Users\\johne\\ChromeDebug" "https://advance.lexis.com"'
        )

    skip_dirs = {"INCLUDED", "EXCLUDED", "FOR_DELETION", "NEEDS_REVIEW"}
    pdfs = sorted(
        p for p in root.rglob("*.pdf")
        if not p.name.lower().endswith(("_dupla.pdf", "_exclude.pdf"))
        and not (skip_dirs & set(p.relative_to(root).parts))
        and not any("With pages for deletion" in part for part in p.relative_to(root).parts)
    )
    if not pdfs:
        print(f"[!] No unsorted PDFs found in {root}")
        return {"total": 0}

    print(f"[1/5] Inspecting {len(pdfs)} PDFs in parallel...", flush=True)
    with concurrent.futures.ProcessPoolExecutor(max_workers=6) as ex:
        records = list(ex.map(inspect_pdf_full, [(p, root) for p in pdfs]))

    dockets = sorted({r["docket"] for r in records})
    print(f"[2/5] Running C-Track ({len(dockets)} dockets) + WinRT OCR on scanned/garbled pages...", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as tex:
        ct_futs = {d: tex.submit(fetch_ctrack_case, d) for d in dockets}
        ocr_map = run_parallel_ocr(root, records, workers=4)
        ctrack = {d: fut.result() for d, fut in ct_futs.items()}

    # Merge OCR text into garbled/image-only pages
    for r in records:
        if r["rel"] in ocr_map:
            for pg_num, ocr_txt in ocr_map[r["rel"]].items():
                if 1 <= pg_num <= len(r["page_texts"]) and ocr_txt:
                    r["page_texts"][pg_num - 1] = r["page_texts"][pg_num - 1] + "\n" + ocr_txt
                    if pg_num <= 2:
                        r["p1_preview"] = (r["p1_preview"] + " " + ocr_txt)[:600]

    # Lexis Advance live CDP or preloaded JSON
    if lexis_json and Path(lexis_json).exists():
        print(f"[3/5] Loading Lexis results from {lexis_json}...", flush=True)
        lexis_data = json.loads(Path(lexis_json).read_text(encoding="utf-8"))
    elif skip_lexis:
        print("[3/5] Skipping Lexis check (--skip-lexis)...", flush=True)
        lexis_data = {"docket_hits": {}, "party_hits": {}}
    else:
        print(f"[3/5] Running live Lexis Advance urn:hlct:4 check ({len(dockets)} dockets)...", flush=True)
        party_tokens = {}
        for d in dockets:
            ct_title = ctrack.get(d, {}).get("short_title", "")
            first_p1 = next((r["p1_preview"] for r in records if r["docket"] == d), "")
            tok = extract_unique_party_token(ct_title, first_p1)
            if tok:
                party_tokens[d] = tok
        lexis_data = run_chunked_lexis_cdp(dockets, party_tokens, cdp_port=cdp_port)

    print("[4/5] Applying Document-Level Lexis Matcher & Zero-Leak Page Classifier...", flush=True)
    by_docket: dict[str, list[dict]] = {}
    for r in records:
        by_docket.setdefault(r["docket"], []).append(r)

    lex_decisions = {}
    for d, recs in by_docket.items():
        lex_decisions.update(
            match_docket_pdfs_to_lexis(
                docket=d,
                local_records=recs,
                docket_cards=lexis_data.get("docket_hits", {}).get(d, []),
                party_cards=lexis_data.get("party_hits", {}).get(d, []),
                ctrack_title=ctrack.get(d, {}).get("short_title", ""),
            )
        )

    # Identify internal MD5 / body_sig consolidated duplicates (keep lowest docket/filename as primary)
    primary_by_sig: dict[str, dict] = {}
    internal_dup_of: dict[str, str] = {}
    for r in sorted(records, key=lambda x: (x["docket"], x["name"])):
        if r["pages"] == 0:
            continue
        sig_key = r["body_sig"]
        if sig_key in primary_by_sig:
            prim = primary_by_sig[sig_key]
            # If BOTH are confirmed Lexis duplicates, both become *_DupLA.pdf; otherwise secondary is consolidated dup
            if not lex_decisions[r["rel"]].is_confirmed_dupla:
                internal_dup_of[r["rel"]] = prim["docket"] if prim["docket"] != r["docket"] else prim["name"]
        else:
            primary_by_sig[sig_key] = r

    inc_dir = root / "INCLUDED"
    exc_dir = root / "EXCLUDED"
    del_dir = root / "FOR_DELETION"
    rev_dir = root / "NEEDS_REVIEW"
    if not dry_run:
        inc_dir.mkdir(exist_ok=True)
        exc_dir.mkdir(exist_ok=True)

    ledger = {
        "batch": root.name,
        "elapsed_sec": 0.0,
        "included": [],
        "excluded_dupla": [],
        "excluded_other": [],
        "for_deletion": [],
        "needs_review": [],
    }
    del_manifest_entries: list[dict] = []
    rev_manifest_entries: list[dict] = []

    print("[5/5] Packaging sorted files & stamping sticky notes...", flush=True)
    for r in records:
        src = root / r["rel"]
        lex_dec = lex_decisions[r["rel"]]
        ct_type = ctrack.get(r["docket"], {}).get("case_type", "")

        # 1. Confirmed Lexis Advance Duplicate -> EXCLUDED/*_DupLA.pdf + Sticky Note
        if lex_dec.is_confirmed_dupla:
            dst_name = src.stem + "_DupLA.pdf"
            if not dry_run:
                dst = exc_dir / dst_name
                shutil.move(str(src), str(dst))
                add_sticky_note_to_pdf(dst, "Exclude: Duplicate on Lexis Advance")
            ledger["excluded_dupla"].append({"original": r["name"], "final": dst_name, "matched_lexis": lex_dec.matched_card_title})
            continue

        # 2. Internal Consolidated / Batch Duplicate -> EXCLUDED/*.pdf + Sticky Note
        if r["rel"] in internal_dup_of:
            note = f"Exclude: Duplicate consolidated brief (identical to {internal_dup_of[r['rel']]})"
            if not dry_run:
                dst = exc_dir / r["name"]
                shutil.move(str(src), str(dst))
                add_sticky_note_to_pdf(dst, note)
            ledger["excluded_other"].append({"original": r["name"], "final": r["name"], "note": note})
            continue

        # 3. Classify document pages & conservative review triggers
        doc_cls = classify_document(
            page_texts=r["page_texts"],
            image_counts=r["image_counts"],
            dark_or_blank=r["dark_or_blank"],
            auto_exclude_hint=r["auto_exclude"],
            ctrack_case_type=ct_type,
        )
        if lex_dec.ambiguous_review_note:
            doc_cls.review_reasons.insert(0, lex_dec.ambiguous_review_note)

        # 4. Whole-Document Exclusion -> EXCLUDED/*.pdf + Sticky Note
        if doc_cls.whole_doc_exclude_reason:
            if not dry_run:
                dst = exc_dir / r["name"]
                shutil.move(str(src), str(dst))
                add_sticky_note_to_pdf(dst, doc_cls.whole_doc_exclude_reason)
            ledger["excluded_other"].append({"original": r["name"], "final": r["name"], "note": doc_cls.whole_doc_exclude_reason})
            continue

        # 5. Appendix Page Deletions -> FOR_DELETION/ + formal manifest
        if doc_cls.deletion_hits:
            pgs = [h.page for h in doc_cls.deletion_hits]
            pgs_str = format_page_ranges(pgs)
            cats = sorted({h.category for h in doc_cls.deletion_hits})
            summary_cat = "; ".join(cats)
            by_cat: dict[str, list[int]] = {}
            for h in doc_cls.deletion_hits:
                by_cat.setdefault(h.category, []).append(h.page)
            notes = [f"Delete Pages {format_page_ranges(c_pgs)} ({len(c_pgs)} page(s)): {cat}." for cat, c_pgs in sorted(by_cat.items())]
            if doc_cls.review_reasons:
                for rr in doc_cls.review_reasons:
                    notes.append(f"QA Note: {rr}")
            if not dry_run:
                del_dir.mkdir(exist_ok=True)
                shutil.move(str(src), str(del_dir / r["name"]))
            del_manifest_entries.append({
                "name": r["name"],
                "total_pages": r["pages"],
                "pages_str": pgs_str,
                "count": len(pgs),
                "summary_cat": summary_cat,
                "notes": notes,
            })
            ledger["for_deletion"].append({"file": r["name"], "pages": pgs_str, "count": len(pgs), "category": summary_cat})
            continue

        # 6. Conservative Zero-Leak QA Queue -> NEEDS_REVIEW/
        if doc_cls.review_reasons:
            if not dry_run:
                rev_dir.mkdir(exist_ok=True)
                shutil.move(str(src), str(rev_dir / r["name"]))
            rev_manifest_entries.append({
                "name": r["name"],
                "docket": r["docket"],
                "pages": r["pages"],
                "reasons": doc_cls.review_reasons,
            })
            ledger["needs_review"].append({"file": r["name"], "reasons": doc_cls.review_reasons})
            continue

        # 7. High-Confidence Clean Brief -> INCLUDED/
        if not dry_run:
            shutil.move(str(src), str(inc_dir / r["name"]))
        ledger["included"].append(r["name"])

    if not dry_run:
        if del_manifest_entries:
            write_formal_deletion_manifest(root.name, del_dir, del_manifest_entries)
        if rev_manifest_entries:
            write_formal_review_manifest(root.name, rev_dir, rev_manifest_entries)
        if not keep_empty_dirs:
            for sub in sorted([x for x in root.rglob("*") if x.is_dir()], key=lambda x: len(x.parts), reverse=True):
                if sub.name in skip_dirs:
                    continue
                try:
                    if not any(sub.iterdir()):
                        sub.rmdir()
                except OSError:
                    pass

    ledger["elapsed_sec"] = round(time.time() - t0, 2)
    if not dry_run:
        (root / "bpm_sorting_ledger.json").write_text(json.dumps(ledger, indent=2, ensure_ascii=False), encoding="utf-8")

    print("\n" + "=" * 68)
    print(f"KYCOA BPM AUTO-PROCESS COMPLETE ({ledger['elapsed_sec']}s){' [DRY RUN]' if dry_run else ''}")
    print("=" * 68)
    print(f"  Batch Folder   : {root}")
    print(f"  Total Evaluated: {len(records)} PDFs ({len(dockets)} dockets)")
    print(f"  INCLUDED       : {len(ledger['included'])} PDFs (High-confidence clean)")
    print(f"  EXCLUDED       : {len(ledger['excluded_dupla']) + len(ledger['excluded_other'])} PDFs "
          f"({len(ledger['excluded_dupla'])} *_DupLA.pdf + {len(ledger['excluded_other'])} original *.pdf)")
    print(f"  FOR_DELETION   : {len(ledger['for_deletion'])} PDFs "
          f"({sum(x['count'] for x in ledger['for_deletion'])} pages)")
    print(f"  NEEDS_REVIEW   : {len(ledger['needs_review'])} PDFs (Conservative QA queue for Muse/Human)")
    print("=" * 68)
    return ledger


def main() -> None:
    parser = argparse.ArgumentParser(description="Conservative Zero-Leak KYCOA BPM Auto-Processor")
    parser.add_argument("batch_dir", help="Target KYCOA batch folder path")
    parser.add_argument("--cdp-port", type=int, default=9222, help="Chrome remote debugging port (default: 9222)")
    parser.add_argument("--skip-lexis", action="store_true", help="Skip live Chrome CDP Lexis check")
    parser.add_argument("--lexis-json", default=None, help="Optional path to pre-saved Lexis JSON")
    parser.add_argument("--dry-run", action="store_true", help="Preview counts without moving or modifying files")
    parser.add_argument("--keep-empty-dirs", action="store_true", help="Do not remove empty date subfolders")
    args = parser.parse_args()
    run_auto_process(
        batch_dir=args.batch_dir,
        cdp_port=args.cdp_port,
        skip_lexis=args.skip_lexis,
        lexis_json=args.lexis_json,
        dry_run=args.dry_run,
        keep_empty_dirs=args.keep_empty_dirs,
    )


if __name__ == "__main__":
    main()
