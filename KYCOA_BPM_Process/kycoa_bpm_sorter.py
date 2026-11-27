#!/usr/bin/env python3
"""
=============================================================================
KYCOA BPM Automated Sorter & Sticky Note Injector
Jurisdiction: Kentucky Court of Appeals (KYCOA)
Collection: Reed Elsevier (LexisNexis) Briefs, Pleadings & Motions (BPM)
Author: John Edward Bearneza
=============================================================================

Standard Operating Procedure (SOP) Rules Codified:
1. Live Lexis Advance Validation:
   - 0 results on Lexis Advance (Briefs, Pleadings & Motions / Kentucky) -> INCLUDED
   - 1+ results matching brief type/title on Lexis Advance -> EXCLUDED (_DupLA.pdf)
2. Team Lead Rina Revilla Policy (Kentucky Minor & Victim Privacy):
   - Adult victim names are permitted in Kentucky (unlike Georgia).
   - Minor victims are permitted ONLY if abbreviated to initials (e.g. M.J.H., R.M., C.W.).
   - Full names of minor victims in sexual offense, juvenile abuse, or child custody cases
     must be EXCLUDED (original .pdf filename retained + sticky note).
3. Official BPM Suffix Naming:
   - INCLUDED files retain their clean, original filename without tags or suffixes.
   - Confirmed Lexis Advance duplicates ONLY use suffix: `_DupLA.pdf`.
   - Documents excluded for any other reason (privacy, juvenile, readability, handwritten, etc.)
     retain their original `.pdf` filename (NO `_Exclude` or `_DupLA` suffix).
   - The exact reason (Duplicate on Lexis Advance, Minor Privacy, Juvenile, etc.) is
     cleanly recorded in the Page 1 yellow sticky note comment.
4. Adobe Acrobat Standard Yellow Sticky Notes:
   - Page 1 (Cover Page) top-right sticky note injected on every EXCLUDED file.
   - Explains the exact, human-readable exclusion reason.
   - Zero sticky notes or modifications on clean INCLUDED files.
5. Flat Output Packaging:
   - Zero date subfolders inside INCLUDED/ and EXCLUDED/.
   - Original, clean un-altered PDFs preserved in INCLUDED/.
7. Readability Check (acts like a human reviewer opening the file):
    - Corrupted, zero-page, blank, or solid-black PDFs -> EXCLUDED (original .pdf filename + sticky note).
    - Image-only (no text layer), blurry/low-contrast, partially black, or password-protected
      PDFs cannot be verified by the script -> NEEDS_REVIEW/ so a person decides.
6. Sensitive Appendix Pages (Team Lead Stephanie Liwanag policy):
    - Medical records, bank account details, and Westlaw attachments found in an appendix
      do NOT make the brief EXCLUDED. The brief stays collectible; only those pages are deleted.
    - Flagged briefs are collated into `<Intern> - With pages for deletion/` together with
      `pages_for_deletion_list.txt` (filename + page ranges + reason) for the team leads.
    - With --auto-delete-pages the script deletes the flagged pages itself, saves the cleaned
      brief into INCLUDED/, and keeps the untouched original in the deletion folder.
=============================================================================
"""

import os
import sys
import re
import json
import argparse
import time
import shutil
from pathlib import Path

try:
    import pymupdf  # PyMuPDF
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError:
        print("[!] PyMuPDF is not installed. Run: pip install pymupdf")
        sys.exit(1)

# Regular expression for extracting docket from filename (preserves (1), (2), Brief1, etc.)
DOCKET_REGEX = re.compile(r"KYCOA_(\d{4}-CA-\d{4,6})_([A-Za-z0-9()]+?)(?:_DupLA|_Exclude)?\.pdf$", re.IGNORECASE)

# Keywords indicating sensitive proceedings requiring minor privacy review
SENSITIVE_PATTERNS = [
    r"\brape\b",
    r"\bsodomy\b",
    r"\bsexual abuse\b",
    r"\bchild abuse\b",
    r"\bsexual exploitation\b",
    r"\bjuvenile\b",
    r"\btermination of parental rights\b",
    r"\bdependency, neglect\b"
]

def add_acrobat_sticky_note(pdf_path: str, note_text: str) -> bool:
    """
    Injects a standard yellow Adobe Acrobat sticky note annotation on Page 1 (Cover Page).
    Places the note at the top-right corner of the page.
    """
    temp_path = pdf_path + ".tmp"
    try:
        doc = pymupdf.open(pdf_path)
        if len(doc) == 0:
            doc.close()
            return False

        page = doc[0]
        width = page.rect.width
        # Standard letter page is 612 x 792 pt. Top-right point placement:
        point = pymupdf.Point(max(50, width - 100), 50)

        # Add text annotation (Sticky Note icon)
        annot = page.add_text_annot(point, note_text, icon="Comment")
        # Standard Adobe Yellow: RGB (1, 1, 0)
        annot.set_colors(stroke=(1.0, 1.0, 0.0))
        annot.update()

        doc.save(temp_path, garbage=4, deflate=True)
        doc.close()

        os.replace(temp_path, pdf_path)
        return True
    except Exception as exc:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        print(f"[-] Failed to add sticky note to {os.path.basename(pdf_path)}: {exc}")
        return False


def audit_pdf_privacy(pdf_path: str) -> dict:
    """
    Scans PDF text for sensitive offense keywords and audits minor victim naming.
    Kentucky allows adult victim names, but requires initials for minor victims.
    """
    result = {
        "is_sensitive": False,
        "reasons": [],
        "suggested_exclusion": False,
        "note": ""
    }

    try:
        doc = pymupdf.open(pdf_path)
        total_pages = min(len(doc), 15)  # Scan first 15 pages for statement of facts / charges
        sample_text = ""
        for i in range(total_pages):
            sample_text += doc[i].get_text() + "\n"
        doc.close()

        text_lower = sample_text.lower()

        # Check for sensitive categories
        matched_patterns = []
        for pat in SENSITIVE_PATTERNS:
            if re.search(pat, text_lower):
                matched_patterns.append(pat.replace(r"\b", ""))

        if matched_patterns:
            result["is_sensitive"] = True
            result["reasons"] = matched_patterns

            # Check for TPR / Juvenile custody cases
            if "termination of parental rights" in text_lower or "juvenile" in text_lower or "dependency, neglect" in text_lower:
                result["suggested_exclusion"] = True
                result["note"] = "Exclude: Juvenile custody / parental rights proceeding"
            elif any(s in text_lower for s in ["rape", "sodomy", "sexual abuse", "child abuse"]):
                # Flag for manual verification or exclusion if full minor name detected
                result["suggested_exclusion"] = True
                result["note"] = "Exclude: Sexual offense involving minor"

    except Exception as exc:
        result["reasons"].append(f"Scan error: {exc}")

    return result


# ---------------------------------------------------------------------------
# Sensitive appendix page detection (medical records, bank details, Westlaw)
# ---------------------------------------------------------------------------
MEDICAL_TERMS = [
    "patient", "diagnosis", "physician", "medical record", "hospital", "discharge summary",
    "prescription", "treatment plan", "chief complaint", "medical history", "clinical notes",
    "radiology", "lab results", "progress note", "emergency department", "attending",
]
BANK_REGEXES = [
    r"\baccount\s*(?:no\.?|number|#)\s*[:#]?[ \t]*[\dxX*-]{4,}",
    r"\brouting\s*(?:no\.?|number|#)\s*[:#]?[ \t]*[\dxX*-]{4,}",
    r"\b\d{3}[-\s]\d{2}[-\s]\d{4}\b",  # Full SSN digits: 123-45-6789
    r"\b(?:ssn|social security (?:no\.?|number))\s*[:#]?[ \t]*(?:[*xX]{3,}[ \t]*[*xX]{2,}[ \t]*\d{4}|\d{3}[-\s]\d{2}[-\s]\d{4}|[\dxX*-]{4,})",
]
BANK_TERMS = [
    "account balance", "bank statement", "checking account", "savings account",
    "routing number", "beginning balance", "ending balance", "available balance",
]
WESTLAW_MARKERS = [
    "thomson reuters", "westlaw edge", "westlaw next", "no claim to original u.s. government works",
    "only the westlaw citation is currently available",
]
# Pages fraction above which auto-deletion is considered unsafe and left for a human.
MAX_AUTO_DELETE_RATIO = 0.60


def classify_sensitive_page(page_text: str, in_appendix: bool = True) -> str:
    """
    Returns the deletion reason for one page, or an empty string if the page looks clean.
    Westlaw markers are strong enough to flag anywhere; medical and bank/SSN content is only
    flagged inside the appendix, and requires actual numbers/data rather than bare word mentions.
    """
    low = page_text.lower()
    if not low.strip():
        return ""

    if any(marker in low for marker in WESTLAW_MARKERS):
        return "Westlaw attachment"

    if not in_appendix:
        return ""

    # Check for actual SSN, real bank account numbers, or multi-term bank statements
    bank_hit = any(re.search(rx, page_text, re.IGNORECASE) for rx in BANK_REGEXES)
    if bank_hit:
        return "Bank account / financial information"

    # Check actual bank statement balance table
    if "bank statement" in low and ("beginning balance" in low or "ending balance" in low or "available balance" in low):
        return "Bank account / financial information"

    medical_terms = sum(1 for t in MEDICAL_TERMS if t in low)
    if medical_terms >= 4:
        return "Medical record"
    return ""


def find_sensitive_pages(pdf_path: str):
    """
    Scans every page after the cover page (medical/bank only inside the appendix). Returns (total_pages, ranges) where ranges is a list of
    (start_page, end_page, reason) using 1-based page numbers. Adjacent pages with the same reason
    are merged; a single clean page between two flagged pages is bridged (continuation pages).
    """
    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:
        print(f"[-] Could not scan appendix pages of {os.path.basename(pdf_path)}: {exc}")
        return 0, []

    total = len(doc)
    page_texts = []
    for idx in range(total):
        try:
            page_texts.append(doc[idx].get_text())
        except Exception:
            page_texts.append("")

    # The appendix starts at the first later page whose heading mentions "appendix"
    # (the table of contents on early pages is ignored).
    appendix_start = total
    for idx in range(2, total):
        head = page_texts[idx][:300].lower()
        if "appendix" in head and "table of contents" not in head:
            appendix_start = idx
            break

    flagged = {}
    for idx in range(1, total):
        reason = classify_sensitive_page(page_texts[idx], in_appendix=idx >= appendix_start)
        if reason:
            flagged[idx + 1] = reason
    doc.close()

    ranges = []
    for page in sorted(flagged):
        reason = flagged[page]
        if ranges and ranges[-1][2] == reason and page - ranges[-1][1] <= 2:
            ranges[-1] = (ranges[-1][0], page, reason)
        else:
            ranges.append((page, page, reason))
    return total, ranges


def format_page_ranges(ranges) -> str:
    parts = []
    for start, end, reason in ranges:
        span = f"Page {start}" if start == end else f"Pages {start}-{end}"
        parts.append(f"{span} ({reason})")
    return "; ".join(parts)


def is_safe_to_auto_delete(total_pages: int, ranges) -> bool:
    """Never auto-delete when it would leave too little of the brief behind."""
    if total_pages <= 1 or not ranges:
        return False
    removed = sum(end - start + 1 for start, end, _ in ranges)
    return removed < total_pages and (removed / total_pages) <= MAX_AUTO_DELETE_RATIO


def delete_pages_from_pdf(pdf_path: str, ranges) -> bool:
    """Deletes the flagged page ranges in place (atomic temp-file replace)."""
    temp_path = pdf_path + ".tmp"
    try:
        doc = pymupdf.open(pdf_path)
        to_delete = sorted({p - 1 for start, end, _ in ranges for p in range(start, end + 1)})
        to_delete = [p for p in to_delete if 0 < p < len(doc)]
        if not to_delete:
            doc.close()
            return False
        doc.delete_pages(to_delete)
        doc.save(temp_path, garbage=4, deflate=True)
        doc.close()
        os.replace(temp_path, pdf_path)
        return True
    except Exception as exc:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass
        print(f"[-] Failed to delete pages from {os.path.basename(pdf_path)}: {exc}")
        return False


# ---------------------------------------------------------------------------
# Readability / quality inspection (corrupted, blank, black, image-only, blurry)
# ---------------------------------------------------------------------------
QUALITY_SAMPLE_PAGES = 6
DARK_PIXEL_LEVEL = 60
WHITE_PIXEL_LEVEL = 245
BLACK_PAGE_DARK_RATIO = 0.90
BLANK_PAGE_WHITE_RATIO = 0.995
MIN_TEXT_CHARS_PER_PAGE = 40
MIN_SHARPNESS = 2.0


def _sample_indices(total: int) -> list:
    if total <= QUALITY_SAMPLE_PAGES:
        return list(range(total))
    step = (total - 1) / (QUALITY_SAMPLE_PAGES - 1)
    return sorted({round(i * step) for i in range(QUALITY_SAMPLE_PAGES)})


def _page_metrics(page) -> dict:
    """Renders a small grayscale thumbnail and measures darkness, whiteness and edge sharpness."""
    pix = page.get_pixmap(matrix=pymupdf.Matrix(0.5, 0.5), colorspace=pymupdf.csGRAY)
    samples, width, height = pix.samples, pix.width, pix.height
    count = max(1, len(samples))
    dark = sum(1 for v in samples if v < DARK_PIXEL_LEVEL) / count
    white = sum(1 for v in samples if v > WHITE_PIXEL_LEVEL) / count

    edge_sum = 0
    edge_n = 0
    for y in range(0, height, 4):
        row = samples[y * width:(y + 1) * width]
        for i in range(len(row) - 1):
            edge_sum += abs(row[i + 1] - row[i])
        edge_n += max(0, len(row) - 1)
    return {
        "dark": dark,
        "white": white,
        "sharpness": (edge_sum / edge_n) if edge_n else 0.0,
        "has_images": bool(page.get_images()),
    }


def assess_pdf_quality(pdf_path: str):
    """
    Inspects a PDF the way a person would after opening it.
    Returns (verdict, reason) where verdict is "OK", "EXCLUDE" or "REVIEW".
    """
    try:
        doc = pymupdf.open(pdf_path)
    except Exception as exc:
        return "EXCLUDE", f"Exclude: Corrupted / unreadable PDF ({exc.__class__.__name__})"

    try:
        if doc.needs_pass:
            return "REVIEW", "Review: Password-protected PDF - cannot be opened by the script"
        total = len(doc)
        if total == 0:
            return "EXCLUDE", "Exclude: Corrupted PDF (zero readable pages)"

        indices = _sample_indices(total)
        metrics = []
        text_counts = []
        for idx in indices:
            page = doc[idx]
            metrics.append(_page_metrics(page))
            text_counts.append((idx, len(page.get_text().strip())))
    except Exception as exc:
        return "REVIEW", f"Review: Could not fully render the PDF ({exc.__class__.__name__})"
    finally:
        doc.close()

    black_pages = [m for m in metrics if m["dark"] >= BLACK_PAGE_DARK_RATIO]
    blank_pages = [
        (m, c) for m, c in zip(metrics, (c for _, c in text_counts))
        if m["white"] >= BLANK_PAGE_WHITE_RATIO and c == 0
    ]

    if len(black_pages) == len(metrics):
        return "EXCLUDE", "Exclude: Solid black scan - content not visible"
    if len(blank_pages) == len(metrics):
        return "EXCLUDE", "Exclude: Blank pages - no content"
    if black_pages:
        return "REVIEW", "Review: Some pages are solid black - check whether content is missing"

    body = [(i, c) for i, c in text_counts if i >= 1] or text_counts
    avg_chars = sum(c for _, c in body) / max(1, len(body))
    if avg_chars < MIN_TEXT_CHARS_PER_PAGE:
        body_idx = {i for i, _ in body}
        body_metrics = [m for m, idx in zip(metrics, indices) if idx in body_idx] or metrics
        avg_sharp = sum(m["sharpness"] for m in body_metrics) / len(body_metrics)
        if avg_sharp < MIN_SHARPNESS:
            return "REVIEW", "Review: Scanned image with no text layer and low sharpness - may be blurry or illegible"
        return "REVIEW", "Review: Scanned image with no text layer - privacy content cannot be auto-verified"
    return "OK", ""


def query_lexis_cdp(dockets: list[str], cdp_url: str = "http://127.0.0.1:9222") -> dict:
    """
    Connects to an existing Chrome browser session over Chrome DevTools Protocol (CDP),
    queries Lexis Advance in the Briefs, Pleadings and Motions category filtered by Kentucky,
    and returns a docket audit mapping.
    """
    results = {}
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("[-] Playwright not installed. Skipping live CDP query. Run: pip install playwright")
        return results

    try:
        with sync_playwright() as p:
            browser = p.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0]
            lexis_page = None
            for pg in context.pages:
                if "lexis.com" in pg.url:
                    lexis_page = pg
                    break

            if not lexis_page:
                print("[-] No active Lexis Advance tab found on Chrome CDP.")
                return results

            print(f"[+] Connected to Lexis Advance tab: {lexis_page.title()}")

            # Ensure category is Briefs, Pleadings and Motions
            lexis_page.evaluate("""() => {
                const bpmBtn = document.querySelector('li[data-id="urn:hlct:4"] button');
                if (bpmBtn) bpmBtn.click();
            }""")
            time.sleep(2)

            # Query each docket
            for idx, docket in enumerate(dockets, 1):
                print(f"[{idx}/{len(dockets)}] Checking docket: {docket}...")
                lexis_page.evaluate("""(d) => {
                    const ta = document.querySelector('#searchTerms');
                    if (ta) {
                        ta.value = `"${d}"`;
                        ta.dispatchEvent(new Event('input', { bubbles: true }));
                        ta.dispatchEvent(new Event('change', { bubbles: true }));
                    }
                }""", docket)
                time.sleep(0.5)

                lexis_page.locator("#searchTerms").press("Enter")
                time.sleep(4)

                # Check results
                info = lexis_page.evaluate("""() => {
                    const noDoc = document.body.innerText.includes("No documents found in Briefs, Pleadings and Motions");
                    const countElem = document.querySelector('.resultscount, .headlinetitle');
                    const text = countElem ? countElem.innerText : "";

                    const cards = Array.from(document.querySelectorAll('article, .pod, .searchresult')).map(c => {
                        const titleEl = c.querySelector('h2, a[data-action="title"]');
                        return titleEl ? titleEl.innerText.trim() : "";
                    }).filter(Boolean);

                    return { no_doc: noDoc, count_text: text, cards: cards };
                }""")

                results[docket] = {
                    "has_results": not info.get("no_doc", True) and len(info.get("cards", [])) > 0,
                    "cards": info.get("cards", [])
                }
                time.sleep(1)

    except Exception as exc:
        print(f"[-] CDP Error: {exc}")

    return results


def process_bpm_folder(source_dir: str, lexis_audit_file: str = None, run_cdp: bool = False,
                       dry_run: bool = False, intern_name: str = "", auto_delete_pages: bool = False):
    """
    Main processing routine for Kentucky Court of Appeals BPM batches.
    Sorts files into flat INCLUDED/, EXCLUDED/, and FOR_DELETION/ directories,
    applies _DupLA.pdf only to confirmed Lexis Advance duplicates (retaining original .pdf
    filenames for other exclusions), and injects Page 1 yellow sticky notes.
    """
    source_path = Path(source_dir).resolve()
    if not source_path.exists():
        print(f"[!] Source path does not exist: {source_path}")
        return

    included_dir = source_path / "INCLUDED"
    excluded_dir = source_path / "EXCLUDED"

    if not dry_run:
        included_dir.mkdir(exist_ok=True)
        excluded_dir.mkdir(exist_ok=True)

    # 1. Discover all PDF files (skip already-tagged _DupLA / _Exclude files and output folders)
    pdf_files = [p for p in source_path.rglob("*.pdf") if "INCLUDED" not in p.parts and "EXCLUDED" not in p.parts
                 and "NEEDS_REVIEW" not in p.parts and "FOR_DELETION" not in p.parts
                 and not p.name.lower().endswith(("_dupla.pdf", "_exclude.pdf"))
                 and not any("With pages for deletion" in part for part in p.parts)]
    print(f"[+] Found {len(pdf_files)} PDF briefs to evaluate in: {source_path}")

    # Extract unique dockets
    docket_map = {}
    for p in pdf_files:
        m = DOCKET_REGEX.search(p.name)
        if m:
            docket = m.group(1)
            btype = m.group(2)
            docket_map.setdefault(docket, []).append((p, btype))
        else:
            docket_map.setdefault("UNKNOWN", []).append((p, "Brief"))

    print(f"[+] Identified {len(docket_map)} unique appellate dockets.")

    # 2. Load or run Lexis Advance audit
    lexis_data = {}
    if lexis_audit_file and os.path.exists(lexis_audit_file):
        print(f"[+] Loading existing Lexis audit file: {lexis_audit_file}")
        with open(lexis_audit_file, "r", encoding="utf-8") as f:
            lexis_data = json.load(f)
    elif run_cdp:
        print("[+] Initiating live Lexis Advance Chrome CDP audit...")
        lexis_data = query_lexis_cdp(list(docket_map.keys()))

    # 3. Sort, Rename (Option 2), and Inject Notes
    included_count = 0
    excluded_count = 0
    audit_summary = []
    flagged_count = 0
    review_count = 0
    review_log = []
    review_dir = source_path / "NEEDS_REVIEW"
    auto_deleted_count = 0
    deletion_log = []
    deletion_dir = source_path / (f"{intern_name} - With pages for deletion" if intern_name else "FOR_DELETION")

    for docket, file_list in docket_map.items():
        docket_lexis = lexis_data.get(docket, {})
        has_lexis_hits = docket_lexis.get("has_results", False)
        lexis_cards = docket_lexis.get("cards", [])

        for file_path, brief_type in file_list:
            is_excluded = False
            exclude_reason = ""
            exclude_suffix = ""
            deletion_note = ""
            pages_deleted = False
            needs_review = False

            # Check 1: Lexis Duplicate check
            if has_lexis_hits:
                # Document-level matching check against Lexis title cards
                is_duplicate = False
                if lexis_cards:
                    type_term = "appellant" if "appellant" in brief_type.lower() else (
                        "appellee" if "appellee" in brief_type.lower() else (
                            "reply" if "reply" in brief_type.lower() else ""
                        )
                    )
                    if type_term and any(type_term in c.lower() for c in lexis_cards):
                        is_duplicate = True
                    elif not type_term:
                        is_duplicate = True
                else:
                    is_duplicate = True

                if is_duplicate:
                    is_excluded = True
                    exclude_reason = "Exclude: Duplicate on Lexis Advance"
                    exclude_suffix = "_DupLA.pdf"

            # Check 2: Readability check (corrupted / blank / black / image-only / blurry)
            if not is_excluded:
                verdict, quality_reason = assess_pdf_quality(str(file_path))
                if verdict == "EXCLUDE":
                    is_excluded = True
                    exclude_reason = quality_reason
                    exclude_suffix = ".pdf"
                elif verdict == "REVIEW":
                    needs_review = True
                    exclude_reason = quality_reason

            # Check 3: Privacy / Sensitive policy check (Rina Revilla rules)
            if not is_excluded and not needs_review:
                privacy = audit_pdf_privacy(str(file_path))
                if privacy.get("suggested_exclusion"):
                    is_excluded = True
                    exclude_reason = privacy.get("note", "Exclude: Sexual offense involving minor")
                    exclude_suffix = ".pdf"

            # Execute File Placement
            base_clean_name = DOCKET_REGEX.sub(r"KYCOA_\1_\2.pdf", file_path.name)
            if not base_clean_name.endswith(".pdf"):
                base_clean_name = file_path.stem + ".pdf"

            if is_excluded:
                excluded_count += 1
                # Official BPM naming: _DupLA.pdf ONLY for Lexis Advance duplicates; original .pdf for other exclusions
                new_filename = base_clean_name[:-4] + exclude_suffix if base_clean_name.lower().endswith(".pdf") else base_clean_name + exclude_suffix
                target_dest = excluded_dir / new_filename

                print(f"  [EXCLUDE] {file_path.name} -> {new_filename} ({exclude_reason})")
                if not dry_run:
                    # Move file to flat EXCLUDED folder
                    if file_path.resolve() != target_dest.resolve():
                        os.replace(file_path, target_dest)
                    # Inject yellow sticky note on Cover Page
                    add_acrobat_sticky_note(str(target_dest), exclude_reason)
            elif needs_review:
                review_count += 1
                new_filename = base_clean_name
                target_dest = review_dir / new_filename
                print(f"  [NEEDS REVIEW] {file_path.name} ({exclude_reason})")
                review_log.append(f"{new_filename}: {exclude_reason}")
                if not dry_run:
                    review_dir.mkdir(exist_ok=True)
                    if file_path.resolve() != target_dest.resolve():
                        os.replace(file_path, target_dest)
            else:
                included_count += 1
                new_filename = base_clean_name
                target_dest = included_dir / new_filename

                print(f"  [INCLUDE] {file_path.name} -> {new_filename}")
                total_pages, flagged_ranges = find_sensitive_pages(str(file_path))
                can_auto_delete = auto_delete_pages and is_safe_to_auto_delete(total_pages, flagged_ranges)

                if flagged_ranges:
                    flagged_count += 1
                    deletion_note = format_page_ranges(flagged_ranges)
                    action = "auto-deleted" if can_auto_delete else "held for manual deletion"
                    if auto_delete_pages and not can_auto_delete:
                        deletion_note += " [TOO MANY PAGES FLAGGED - MANUAL REVIEW]"
                    print(f"    [PAGES FLAGGED] {deletion_note} -> {action}")
                    deletion_log.append(f"{new_filename}: {deletion_note}")

                if not dry_run:
                    if flagged_ranges:
                        deletion_dir.mkdir(parents=True, exist_ok=True)
                        held_copy = deletion_dir / new_filename
                        if can_auto_delete:
                            # Untouched original stays in the deletion folder for lead verification.
                            shutil.copy2(file_path, held_copy)
                            os.replace(file_path, target_dest)
                            pages_deleted = delete_pages_from_pdf(str(target_dest), flagged_ranges)
                            if pages_deleted:
                                auto_deleted_count += 1
                        else:
                            os.replace(file_path, held_copy)
                            target_dest = held_copy
                    elif file_path.resolve() != target_dest.resolve():
                        os.replace(file_path, target_dest)

            audit_summary.append({
                "original_file": file_path.name,
                "docket": docket,
                "brief_type": brief_type,
                "status": "EXCLUDED" if is_excluded else ("NEEDS_REVIEW" if needs_review else "INCLUDED"),
                "final_filename": new_filename,
                "reason": exclude_reason,
                "pages_for_deletion": deletion_note,
                "pages_auto_deleted": pages_deleted
            })

    # 4. Save pages-for-deletion list (for team leads) and audit ledger
    if deletion_log and not dry_run:
        deletion_dir.mkdir(parents=True, exist_ok=True)
        list_path = deletion_dir / "pages_for_deletion_list.txt"
        header = [
            "KENTUCKY COURT OF APPEALS (KYCOA) — PAGES FOR DELETION",
            "Status: " + ("AUTO-DELETED (cleaned copies in INCLUDED/; originals retained in FOR_DELETION/)"
                          if auto_delete_pages else "PENDING DELETION (originals retained in FOR_DELETION/)"),
            "",
        ]
        list_path.write_text("\n".join(header + deletion_log) + "\n", encoding="utf-8")
        print(f"[+] Pages-for-deletion list saved: {list_path}")

    if review_log and not dry_run:
        review_dir.mkdir(exist_ok=True)
        review_path = review_dir / "needs_review_list.txt"
        review_header = [
            "Files the script could not verify - open each one and decide Include or Exclude",
            "",
        ]
        review_path.write_text("\n".join(review_header + review_log) + "\n", encoding="utf-8")
        print(f"[+] Needs-review list saved: {review_path}")

    # 5. Save Audit Summary Ledger
    ledger_path = source_path / "bpm_sorting_ledger.json"
    if not dry_run:
        with open(ledger_path, "w", encoding="utf-8") as f:
            json.dump(audit_summary, f, indent=2)
        print(f"\n[+] Audit ledger saved: {ledger_path}")

    print("\n==================================================")
    print("           BPM SORTING SUMMARY COMPLETE           ")
    print("==================================================")
    print(f"Total Briefs Evaluated : {len(pdf_files)}")
    print(f"INCLUDED (Untouched)   : {included_count}")
    print(f"EXCLUDED (Annotated)   : {excluded_count}")
    print(f"NEEDS REVIEW (Manual)  : {review_count}")
    print(f"Sensitive pages found  : {flagged_count} brief(s) ({auto_deleted_count} auto-cleaned)")
    print(f"Target Directory       : {source_path}")
    print("==================================================\n")


def main():
    parser = argparse.ArgumentParser(
        description="Kentucky Court of Appeals BPM Automated Sorter & Sticky Note Injector"
    )
    parser.add_argument("folder", help="Path to monthly BPM collection folder")
    parser.add_argument("--lexis-audit", help="Path to existing Lexis JSON audit results", default=None)
    parser.add_argument("--cdp", help="Enable live Chrome CDP Lexis validation", action="store_true")
    parser.add_argument("--intern-name", help="Optional custom prefix for deletion folder (default: formal FOR_DELETION/)", default="")
    parser.add_argument("--auto-delete-pages", help="Automatically delete medical/bank/Westlaw appendix pages", action="store_true")
    parser.add_argument("--dry-run", help="Simulate sorting without moving or modifying files", action="store_true")

    args = parser.parse_args()
    process_bpm_folder(
        source_dir=args.folder,
        lexis_audit_file=args.lexis_audit,
        run_cdp=args.cdp,
        dry_run=args.dry_run,
        intern_name=args.intern_name,
        auto_delete_pages=args.auto_delete_pages
    )

if __name__ == "__main__":
    main()
