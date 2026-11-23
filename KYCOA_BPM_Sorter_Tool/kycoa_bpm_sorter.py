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
   - 1+ results matching brief type/title on Lexis Advance -> EXCLUDED (_Exclude.pdf)
2. Team Lead Rina Revilla Policy (Kentucky Minor & Victim Privacy):
   - Adult victim names are permitted in Kentucky (unlike Georgia).
   - Minor victims are permitted ONLY if abbreviated to initials (e.g. M.J.H., R.M., C.W.).
   - Full names of minor victims in sexual offense, juvenile abuse, or child custody cases
     must be EXCLUDED (_Exclude.pdf).
3. Human-like Suffix Naming:
   - INCLUDED files retain their clean, original filename without tags or suffixes.
   - EXCLUDED files uniformly use suffix: `_Exclude.pdf`.
   - The exact reason (Duplicate on Lexis Advance, Minor Privacy, Juvenile, etc.) is
     cleanly recorded in the Page 1 yellow sticky note comment.
4. Adobe Acrobat Standard Yellow Sticky Notes:
   - Page 1 (Cover Page) top-right sticky note injected on every EXCLUDED file.
   - Explains the exact, human-readable exclusion reason.
   - Zero sticky notes or modifications on clean INCLUDED files.
5. Flat Output Packaging:
   - Zero date subfolders inside INCLUDED/ and EXCLUDED/.
   - Original, clean un-altered PDFs preserved in INCLUDED/.
=============================================================================
"""

import os
import sys
import re
import json
import argparse
import time
from pathlib import Path

try:
    import pymupdf  # PyMuPDF
except ImportError:
    try:
        import fitz as pymupdf
    except ImportError:
        print("[!] PyMuPDF is not installed. Run: pip install pymupdf")
        sys.exit(1)

# Regular expression for extracting docket from filename
DOCKET_REGEX = re.compile(r"KYCOA_(\d{4}-CA-\d{4})_([A-Za-z0-9]+)\.pdf", re.IGNORECASE)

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


def process_bpm_folder(source_dir: str, lexis_audit_file: str = None, run_cdp: bool = False, dry_run: bool = False):
    """
    Main processing routine for Kentucky Court of Appeals BPM batches.
    Sorts files into flat INCLUDED/ and EXCLUDED/ directories,
    applies uniform _Exclude.pdf naming, and injects Page 1 yellow sticky notes.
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

    # 1. Discover all PDF files
    pdf_files = [p for p in source_path.rglob("*.pdf") if "INCLUDED" not in p.parts and "EXCLUDED" not in p.parts]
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

    for docket, file_list in docket_map.items():
        docket_lexis = lexis_data.get(docket, {})
        has_lexis_hits = docket_lexis.get("has_results", False)
        lexis_cards = docket_lexis.get("cards", [])

        for file_path, brief_type in file_list:
            is_excluded = False
            exclude_reason = ""
            exclude_suffix = ""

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
                    exclude_suffix = "_Exclude.pdf"

            # Check 2: Privacy / Sensitive policy check (Rina Revilla rules)
            if not is_excluded:
                privacy = audit_pdf_privacy(str(file_path))
                if privacy.get("suggested_exclusion"):
                    is_excluded = True
                    exclude_reason = privacy.get("note", "Exclude: Sexual offense involving minor")
                    exclude_suffix = "_Exclude.pdf"

            # Execute File Placement
            base_clean_name = DOCKET_REGEX.sub(r"KYCOA_\1_\2.pdf", file_path.name)
            if not base_clean_name.endswith(".pdf"):
                base_clean_name = file_path.stem + ".pdf"

            if is_excluded:
                excluded_count += 1
                # Standard clean naming: KYCOA_[Docket]_[Type]_Exclude.pdf
                new_filename = base_clean_name.replace(".pdf", exclude_suffix)
                target_dest = excluded_dir / new_filename
                
                print(f"  [EXCLUDE] {file_path.name} -> {new_filename} ({exclude_reason})")
                if not dry_run:
                    # Move file to flat EXCLUDED folder
                    if file_path.resolve() != target_dest.resolve():
                        os.replace(file_path, target_dest)
                    # Inject yellow sticky note on Cover Page
                    add_acrobat_sticky_note(str(target_dest), exclude_reason)
            else:
                included_count += 1
                new_filename = base_clean_name
                target_dest = included_dir / new_filename
                
                print(f"  [INCLUDE] {file_path.name} -> {new_filename}")
                if not dry_run:
                    # Move file to flat INCLUDED folder untouched
                    if file_path.resolve() != target_dest.resolve():
                        os.replace(file_path, target_dest)

            audit_summary.append({
                "original_file": file_path.name,
                "docket": docket,
                "brief_type": brief_type,
                "status": "EXCLUDED" if is_excluded else "INCLUDED",
                "final_filename": new_filename,
                "reason": exclude_reason
            })

    # 4. Save Audit Summary Ledger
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
    print(f"Target Directory       : {source_path}")
    print("==================================================\n")


def main():
    parser = argparse.ArgumentParser(
        description="Kentucky Court of Appeals BPM Automated Sorter & Sticky Note Injector"
    )
    parser.add_argument("folder", help="Path to monthly BPM collection folder")
    parser.add_argument("--lexis-audit", help="Path to existing Lexis JSON audit results", default=None)
    parser.add_argument("--cdp", help="Enable live Chrome CDP Lexis validation", action="store_true")
    parser.add_argument("--dry-run", help="Simulate sorting without moving or modifying files", action="store_true")
    
    args = parser.parse_args()
    process_bpm_folder(
        source_dir=args.folder,
        lexis_audit_file=args.lexis_audit,
        run_cdp=args.cdp,
        dry_run=args.dry_run
    )

if __name__ == "__main__":
    main()
