"""Fast parallel audit pipeline for KYCOA BPM brief batches.

Combines single-pass PyMuPDF inspection, parallel WinRT OCR for image-only pages,
8-worker KYCOA C-Track REST verification, and chunked-OR live Lexis Advance Chrome
CDP duplicate checking so 100+ PDF batches complete in minutes instead of 30+ min.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path

import pymupdf

KY_CT_API = "https://appellatepublic.kycourts.net/api/api/v1"
DOCKET_RE = re.compile(r"(?<![A-Za-z0-9])(20\d{2}-CA-?\d{4,6})(?:-MR|-ME)?(?![A-Za-z0-9])", re.IGNORECASE)
CLERK_STAMP_RE = re.compile(
    r"(?:Filed|Tendered)\s+\d{2}-CA-\d{4}\s+\d{2}/\d{2}/\d{4}[^\n]*?(?:Appeals|Clerk)(?:\s*,\s*Kentucky\s+Court\s+of\s+Appeals)?|\d{6}\s+of\s+\d{6}",
    re.IGNORECASE,
)

# High-signal appendix & privacy patterns (matches team SOP rules)
PATTERNS = {
    "WESTLAW_CASETEX": re.compile(r"(?:westlaw|thomson\s*reuters|casetext|cocounsel|202\d\s+WL\s+\d+)", re.I),
    "MEDICAL": re.compile(
        r"(?:medical\s+record|history\s*&\s*physical|postmortem|autopsy|"
        r"chief\s+medical\s+examiner|discharge\s+summary|toxicology|ME-\d{2}-\d+|hepatic\s+function)",
        re.I,
    ),
    "VITAL_CERT": re.compile(r"(?:registrar\s+of\s+vital\s+statistics|certificate\s+of\s+(?:death|live\s+birth))", re.I),
    "RAW_SSN": re.compile(r"\b(?!000|666|9\d\d)\d{3}-\d{2}-\d{4}\b"),
    "FINANCIAL": re.compile(
        r"(?:account\s*(?:no\.?|number|#)\s*[:#]?[ \t]*[\dxX*-]{4,}|"
        r"routing\s*(?:no\.?|number|#)\s*[:#]?[ \t]*[\dxX*-]{4,}|"
        r"charles\s+schwab|voya\s+financial|benefit\s+verification\s+letter|medicare\s+claim)",
        re.I,
    ),
    "PRIVACY": re.compile(
        r"(?:termination\s+of\s+parental|juvenile\s+delinquen|dependency,\s*neglect|"
        r"rape|sodomy|sexual\s+abuse|child\s+abuse)",
        re.I,
    ),
}


def normalize_docket(raw: str) -> str:
    """Normalize '2025-CA1563' or '2026-CA-00093' style strings to canonical 'YYYY-CA-XXXX'."""
    up = raw.upper().strip()
    m = re.match(r"^(20\d{2})-CA-?0*(\d{4,})$", up)
    if m:
        yr, num = m.group(1), m.group(2)
        return f"{yr}-CA-{num.zfill(4)}"
    m2 = re.match(r"^(20\d{2})-CA-(\d{4})$", up)
    return up if m2 else up


def strip_ctrack_stamp(text: str) -> str:
    """Remove KYCOA Clerk electronic stamps so true body/image-only pages are detected accurately."""
    cleaned = CLERK_STAMP_RE.sub(" ", text or "")
    cleaned = re.sub(r"\b(?:Appendix|Exhibit)\s+[A-Z0-9]+\b", " ", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip()


def chunk_list(items: list, size: int) -> list[list]:
    """Split a list into evenly sized chunks of at most `size` elements."""
    if size <= 0:
        raise ValueError("chunk size must be positive")
    return [items[i : i + size] for i in range(0, len(items), size)]


def build_docket_or_query(dockets: list[str]) -> str:
    """Build a single Lexis Advance OR query covering base, -MR, 6-digit, 5-digit, and -ME variants."""
    clauses = []
    for d in dockets:
        if "-CA-" in d:
            yr, num = d.split("-CA-", 1)
            padded6 = f"{yr}-CA-{num.zfill(6)}"
            padded5 = f"{yr}-CA-{num.zfill(5)}"
            clauses.append(f'"{d}" OR "{d}-MR" OR "{padded6}" OR "{padded5}" OR "{d}-ME"')
        else:
            clauses.append(f'"{d}"')
    return " OR ".join(clauses)


def is_clerk_notice_or_joinder(page_count: int, full_text: str) -> str | None:
    """Detect non-brief KYCOA clerk notices and pure non-substantive joinder briefs."""
    up = " ".join((full_text or "").upper().split())
    if page_count <= 3 and "OFFICE OF" in up and "CLERK OF COURT OF APPEALS" in up and (
        "THE DOCUMENT LISTED BELOW HAS BEEN FILED" in up or "RECEIPT NOT" in up
    ):
        return "Exclude: Not a brief (KYCOA Clerk Filing Notice letter)"
    if page_count <= 6 and (
        "ADOPTS AND INCORPORATES" in up or "JOINS AND ADOPTS" in up or "INCORPORATES BY REFERENCE" in up
    ) and up.count("S.W.") == 0 and up.count("U.S.") == 0:
        return "Exclude: Non-substantive joinder brief (adopts/incorporates co-party brief with no legal argument)"
    return None


def extract_unique_party_token(ctrack_title: str, p1_text: str) -> str:
    """Extract a distinctive party surname/entity for Lexis fallback (never Commonwealth/Kentucky)."""
    banned = {"COMMONWEALTH", "KENTUCKY", "APPELLANT", "APPELLEE", "ET", "AL", "COUNTY", "CITY", "ADMINISTRATIVE", "CABINET"}
    src = ctrack_title or p1_text or ""
    lines = [re.sub(r"[^A-Za-z0-9 '&.-]", " ", ln).strip() for ln in src.splitlines() if ln.strip()]
    for ln in lines:
        ln_clean = re.sub(r"\([^)]*\)", " ", ln).strip()
        up_ln = ln_clean.upper()
        if any(skip in up_ln for skip in ("COURT OF APPEALS", "CASE NO", "FILE NO", "APPEAL FROM", "V.", "VS.")):
            continue
        words = [w.strip(".,") for w in ln_clean.split() if len(w.strip(".,")) >= 4 and w.strip(".,").upper() not in banned]
        if words:
            return words[-1] if len(words) <= 3 else " ".join(words[:2])
    return ""


def fetch_ctrack_case(docket: str) -> dict:
    """Query C-Track API with retries for canonical case number, title, caseType, and brief count."""
    def _get(url: str, hdrs: dict | None = None):
        h = {"Accept": "application/json", "User-Agent": "Mozilla/5.0", "Connection": "close"}
        if hdrs:
            h.update(hdrs)
        last_exc = None
        for attempt in range(4):
            try:
                req = urllib.request.Request(url, headers=h)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    return json.loads(resp.read().decode("utf-8", errors="replace"))
            except Exception as exc:
                last_exc = exc
                time.sleep(0.4 * (2 ** attempt))
        raise last_exc

    try:
        for query_val in (docket, f"{docket}-MR"):
            ep = (
                f"{KY_CT_API}/publicaccessdocuments/search?queryString=true"
                f"&searchFields%5B0%5D.indexFieldName=caseHeader.caseNumber"
                f"&searchFields%5B0%5D.operation=%3D&searchFields%5B0%5D.values%5B0%5D={urllib.parse.quote(query_val)}"
            )
            res = _get(ep, {"X-CTrack-Paging-StartIndex": "1", "X-CTrack-Paging-MaxResults": "40"})
            items = res.get("resultItems") or []
            if items:
                cid = str((items[0].get("rowMap") or {}).get("caseHeader.caseID") or "")
                info = _get(f"{KY_CT_API}/cases/{cid}") if cid else {}
                briefs = [
                    {
                        "type": (it["rowMap"].get("parentSubtype") or it["rowMap"].get("parentType") or ""),
                        "date": str(it["rowMap"].get("parentDate") or "")[:10],
                    }
                    for it in items
                    if "BRIEF" in str(it["rowMap"].get("parentType") or "").upper()
                    or "BRIEF" in str(it["rowMap"].get("parentSubtype") or "").upper()
                ]
                return {
                    "case_number": info.get("caseNumber"),
                    "short_title": info.get("shortTitle") or "",
                    "case_type": info.get("caseType") or "",
                    "brief_count": len(briefs),
                }
        return {"error": "Not found on C-Track"}
    except Exception as exc:
        return {"error": str(exc)}


def inspect_single_pdf(args: tuple[Path, Path]) -> dict:
    """Inspect one PDF locally: hash, body signature, quality, text patterns, image pages."""
    pdf_path, root = args
    rel = str(pdf_path.relative_to(root))
    m = DOCKET_RE.search(pdf_path.name) or DOCKET_RE.search(pdf_path.parent.name)
    docket = normalize_docket(m.group(1)) if m else pdf_path.parent.name
    md5 = hashlib.md5(pdf_path.read_bytes()).hexdigest()

    doc = pymupdf.open(pdf_path)
    n_pages = len(doc)
    if n_pages == 0:
        doc.close()
        return {"rel": rel, "docket": docket, "md5": md5, "pages": 0, "auto_exclude": "Exclude: Zero-page corrupted PDF"}

    dark_or_blank = []
    image_pages = []
    hits = defaultdict(list)
    full_text_parts = []
    sig_parts = []

    for idx, pg in enumerate(doc, 1):
        txt = pg.get_text("text") or ""
        full_text_parts.append(txt)
        if idx <= 5:
            sig_parts.append(strip_ctrack_stamp(txt))
        body_clean = strip_ctrack_stamp(txt)
        if len(body_clean) < 40 and len(pg.get_images()) > 0:
            image_pages.append(idx)
        if len(txt.strip()) < 80:
            pix = pg.get_pixmap(dpi=36, colorspace=pymupdf.csGRAY)
            samples = pix.samples
            ln = max(len(samples), 1)
            if sum(1 for b in samples if b < 40) / ln > 0.65:
                dark_or_blank.append(f"p.{idx} DARK")
            elif sum(1 for b in samples if b > 248) / ln > 0.997 and len(pg.get_images()) == 0:
                dark_or_blank.append(f"p.{idx} BLANK")
        for key, rx in PATTERNS.items():
            if rx.search(txt):
                hits[key].append(idx)

    full_text = "\n".join(full_text_parts)
    body_sig = f"{n_pages}|{' '.join(sig_parts)[:1000]}"
    p1_text = full_text_parts[0] if full_text_parts else ""
    doc.close()

    nonbrief = is_clerk_notice_or_joinder(n_pages, full_text)
    return {
        "rel": rel,
        "name": pdf_path.name,
        "docket": docket,
        "md5": md5,
        "body_sig": hashlib.md5(body_sig.encode("utf-8", errors="ignore")).hexdigest(),
        "pages": n_pages,
        "p1_preview": p1_text.strip()[:350],
        "dark_or_blank": dark_or_blank,
        "image_pages": image_pages,
        "hits": dict(hits),
        "auto_exclude": nonbrief,
    }


WINRT_OCR_WORKER_PS1 = r"""
param([string]$ImageListFile)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Await($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$ocrEngine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
foreach ($imgPath in Get-Content $ImageListFile) {
    if (-not (Test-Path $imgPath)) { continue }
    $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
    $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $res = Await ($ocrEngine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    Write-Output "===FILE:$([System.IO.Path]::GetFileName($imgPath))==="
    Write-Output $res.Text
    $stream.Dispose()
}
"""


def run_parallel_ocr(root: Path, records: list[dict], workers: int = 4) -> dict[str, dict[int, str]]:
    """Render all image-only pages once and OCR them across `workers` parallel WinRT processes."""
    tasks = [(r["rel"], pg) for r in records for pg in r.get("image_pages", [])]
    if not tasks:
        return {}

    tmp_dir = Path(tempfile.mkdtemp(prefix="kycoa_fast_ocr_"))
    try:
        ps_script = tmp_dir / "worker.ps1"
        ps_script.write_text(WINRT_OCR_WORKER_PS1, encoding="utf-8")

        rendered_paths: list[Path] = []
        by_rel = defaultdict(list)
        for rel, pg in tasks:
            by_rel[rel].append(pg)
        for idx, (rel, pgs) in enumerate(sorted(by_rel.items()), 1):
            doc = pymupdf.open(root / rel)
            stem = f"{idx:03d}__{Path(rel).stem}"
            for pg in pgs:
                out_png = tmp_dir / f"{stem}__p{pg:04d}.png"
                doc[pg - 1].get_pixmap(dpi=110).save(str(out_png))
                rendered_paths.append(out_png)
            doc.close()

        chunks = chunk_list([str(p) for p in rendered_paths], max(1, (len(rendered_paths) + workers - 1) // workers))
        procs = []
        for wi, ch in enumerate(chunks):
            lst_file = tmp_dir / f"list_{wi}.txt"
            lst_file.write_text("\n".join(ch), encoding="utf-8")
            procs.append(
                subprocess.Popen(
                    ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps_script), "-ImageListFile", str(lst_file)],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                )
            )

        ocr_map: dict[str, dict[int, str]] = defaultdict(dict)
        rel_lookup = {f"{idx:03d}__{Path(rel).stem}": rel for idx, rel in enumerate(sorted(by_rel.keys()), 1)}
        for proc in procs:
            out_txt, _ = proc.communicate()
            cur_rel, cur_pg = None, None
            for line in out_txt.splitlines():
                m = re.match(r"^===FILE:(.+?)__p(\d+)\.png===$", line.strip())
                if m:
                    cur_rel = rel_lookup.get(m.group(1))
                    cur_pg = int(m.group(2))
                    if cur_rel:
                        ocr_map[cur_rel][cur_pg] = ""
                elif cur_rel and cur_pg is not None:
                    ocr_map[cur_rel][cur_pg] = (ocr_map[cur_rel][cur_pg] + " " + line).strip()
        return ocr_map
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


def run_chunked_lexis_cdp(dockets: list[str], party_tokens: dict[str, str], cdp_port: int = 9222) -> dict:
    """Run ultra-fast chunked-OR Lexis Advance queries via live authenticated Chrome CDP."""
    from playwright.sync_api import sync_playwright

    def _goto_bpm(page, query_str: str) -> dict:
        q = urllib.parse.quote(query_str)
        url = f"https://advance.lexis.com/search/?pdmfid=1000516&pdsearchterms={q}&pdstartin=urn%3Ahlct%3A4"
        prev_title = ""
        try:
            prev_title = page.title() or ""
        except Exception:
            pass
        page.goto(url, wait_until="domcontentloaded", timeout=35000)
        for _ in range(20):
            time.sleep(0.35)
            ready = page.evaluate(
                """(prev) => {
                    const t = document.title || '';
                    if (t && t === prev) return false;
                    return /^\\d[\\d,+]*\\s+results?/i.test(t)
                        || t.toLowerCase().includes('no results')
                        || document.body.innerText.includes('No documents found');
                }""",
                prev_title,
            )
            if ready:
                break
        switched = page.evaluate("""() => {
            const active = document.querySelector('li[data-id="urn:hlct:4"].active');
            if (active) return false;
            const h2s = Array.from(document.querySelectorAll('h2')).map(e => e.innerText.trim());
            if (h2s.some(t => t.startsWith('Briefs, Pleadings and Motions'))) return false;
            const cur = document.querySelector('#selectcategory, .selectcategorylabel, #startincontentbutton');
            if (cur) cur.click();
            const item = document.querySelector('li[data-id="urn:hlct:4"] button, li[data-id="urn:hlct:4"] a, [data-id="urn:hlct:4"]');
            if (item) { item.click(); return true; }
            return false;
        }""")
        if switched:
            time.sleep(2.2)
        return page.evaluate("""() => ({
            title: document.title,
            cards: Array.from(document.querySelectorAll('ol li')).filter(li => li.querySelector('h2')).map(li => ({
                title: (li.querySelector('h2')?.innerText || '').trim(),
                meta: li.innerText.trim().split('\\n').filter(Boolean).slice(0, 4)
            }))
        })""")

    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(f"http://127.0.0.1:{cdp_port}")
        ctx = browser.contexts[0]
        page = next((pg for pg in ctx.pages if "lexis.com" in pg.url), ctx.pages[0])

        # 1. Chunked OR docket queries scoped strictly to KY APP. CT. BRIEFS LEXIS (Briefs only, never Cases)
        docket_hits = {}
        for ci, chunk in enumerate(chunk_list(dockets, 6), 1):
            q = f'({build_docket_or_query(chunk)}) AND "KY APP. CT. BRIEFS LEXIS"'
            res = _goto_bpm(page, q)
            ky_cards = [c for c in res["cards"] if "KY APP. CT. BRIEFS LEXIS" in " ".join(c["meta"])]
            print(f"  Lexis docket chunk {ci}: {res['title']} (ky_cards={len(ky_cards)})", flush=True)
            if ky_cards:
                for d in chunk:
                    r_single = _goto_bpm(page, f'({build_docket_or_query([d])}) AND "KY APP. CT. BRIEFS LEXIS"')
                    docket_hits[d] = [c for c in r_single["cards"] if "KY APP. CT. BRIEFS LEXIS" in " ".join(c["meta"])]
            else:
                for d in chunk:
                    docket_hits[d] = []

        # 2. Chunked OR Party Name fallback scoped to batch docket years + recent years
        docket_years = sorted({int(d[:4]) for d in dockets if len(d) >= 4 and d[:4].isdigit()})
        yr_now = time.localtime().tm_year
        target_years = sorted({y for dy in docket_years for y in (dy, dy + 1)} | {yr_now - 1, yr_now})
        cite_terms = [f'"{y} KY APP. CT. BRIEFS LEXIS"' for y in target_years if y <= yr_now]
        recent_cite_filter = f'({" OR ".join(cite_terms)})' if cite_terms else '"KY APP. CT. BRIEFS LEXIS"'
        remaining = [d for d in dockets if not docket_hits.get(d) and party_tokens.get(d)]
        party_hits = {}
        for chunk in chunk_list(remaining, 6):
            p_clause = " OR ".join(f'"{party_tokens[d]}"' for d in chunk)
            q = f'({p_clause}) AND {recent_cite_filter}'
            res = _goto_bpm(page, q)
            recent = [c for c in res["cards"] if "KY APP. CT. BRIEFS LEXIS" in " ".join(c["meta"])]
            if recent:
                for d in chunk:
                    r_p = _goto_bpm(page, f'"{party_tokens[d]}" AND {recent_cite_filter}')
                    party_hits[d] = [c for c in r_p["cards"] if "KY APP. CT. BRIEFS LEXIS" in " ".join(c["meta"])]
            else:
                for d in chunk:
                    party_hits[d] = []

        return {"docket_hits": docket_hits, "party_hits": party_hits}


def main():
    parser = argparse.ArgumentParser(description="Fast parallel audit for KYCOA BPM batch folders")
    parser.add_argument("batch_dir", help="Target KYCOA batch folder")
    parser.add_argument("--out-json", help="Output audit JSON path", default=None)
    parser.add_argument("--cdp-port", type=int, default=9222)
    parser.add_argument("--skip-lexis", action="store_true", help="Skip Chrome CDP Lexis check")
    args = parser.parse_args()

    t0 = time.time()
    root = Path(args.batch_dir)
    skip_dirs = {"INCLUDED", "EXCLUDED", "NEEDS_REVIEW", "FOR_DELETION"}
    pdfs = sorted(
        p for p in root.rglob("*.pdf")
        if not p.name.endswith(("_DupLA.pdf", "_Exclude.pdf"))
        and not (skip_dirs & set(p.relative_to(root).parts))
        and not any("With pages for deletion" in part for part in p.relative_to(root).parts)
    )
    print(f"[1/4] Local PyMuPDF inspection on {len(pdfs)} PDFs...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
        records = list(ex.map(inspect_single_pdf, [(p, root) for p in pdfs]))

    # Flag internal consolidated/MD5 duplicates
    by_md5 = defaultdict(list)
    by_sig = defaultdict(list)
    for r in records:
        by_md5[r["md5"]].append(r["rel"])
        by_sig[r["body_sig"]].append(r["rel"])

    dockets = sorted({r["docket"] for r in records})
    print(f"[2/4] Parallel C-Track check on {len(dockets)} dockets + 4-worker OCR...")
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        ctrack_map = dict(zip(dockets, ex.map(fetch_ctrack_case, dockets)))
    ocr_map = run_parallel_ocr(root, records, workers=4)

    # Scan OCR'd pages with PATTERNS
    for r in records:
        ocr_pages = ocr_map.get(r["rel"], {})
        for pg, txt in ocr_pages.items():
            for key, rx in PATTERNS.items():
                if rx.search(txt):
                    r["hits"].setdefault(key, []).append(pg)
        if 1 in ocr_pages and len(ocr_pages[1]) > len(r["p1_preview"]):
            r["p1_preview"] = ocr_pages[1][:350]

    lexis_res = {"skipped": True}
    if not args.skip_lexis:
        print(f"[3/4] Turbo Chunked-OR Lexis Advance CDP check ({len(dockets)} dockets)...")
        party_tokens = {}
        for r in records:
            d = r["docket"]
            if d not in party_tokens or not party_tokens[d]:
                party_tokens[d] = extract_unique_party_token((ctrack_map.get(d) or {}).get("short_title", ""), r["p1_preview"])
        lexis_res = run_chunked_lexis_cdp(dockets, party_tokens, cdp_port=args.cdp_port)

    out_path = Path(args.out_json) if args.out_json else (root / "_fast_audit_report.json")
    payload = {
        "elapsed_sec": round(time.time() - t0, 2),
        "total_pdfs": len(records),
        "unique_dockets": len(dockets),
        "md5_duplicates": {k: v for k, v in by_md5.items() if len(v) > 1},
        "body_sig_duplicates": {k: v for k, v in by_sig.items() if len(v) > 1},
        "ctrack": ctrack_map,
        "lexis": lexis_res,
        "records": records,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"[4/4] Fast audit finished in {payload['elapsed_sec']}s -> {out_path}")


if __name__ == "__main__":
    main()
