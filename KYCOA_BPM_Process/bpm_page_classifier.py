"""Conservative Zero-Leak Page & Document Classifier for KYCOA BPM Briefs.

Implements strict false-positive guardrails (retaining LexisNexis printouts, Doctor CVs,
Attorney CR 26 Expert Disclosures, depositions, and last-4 SSNs) alongside zero-leak
conservative routing to NEEDS_REVIEW/ for high-risk court forms, garbled fonts, photo
exhibits, and Family / Criminal-Abuse / Sexual-Offense privacy edge cases.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from fast_batch_audit import strip_ctrack_stamp

WORD_TOKEN_RE = re.compile(r"[A-Za-z]{2,}")
NON_SPACE_RE = re.compile(r"\S")

# Competitor legal research printouts (DELETE in appendix)
WESTLAW_HEADER_RE = re.compile(
    r"(?:©\s*20\d{2}\s*thomson\s*reuters|"
    r"no\s+claim\s+to\s+original\s+u\.?\s*s\.?\s+government\s+works|"
    r"only\s+the\s+westlaw\s+citation\s+is\s+currently\s+available|"
    r"westlaw\s*©|keycite\s+(?:yellow|red|blue|overruling)\s+flag)",
    re.IGNORECASE,
)
CASETEXT_HEADER_RE = re.compile(
    r"(?:casetext\s+search\s*\+\s*citator|cocounsel|\bcasetext\b(?=.*?\b(?:opinion|case\s+details|citations)\b))",
    re.IGNORECASE | re.DOTALL,
)
WOLTERS_HEADER_RE = re.compile(
    r"(?:\bvitallaw\b|wolters\s+kluwer|cch\s+incorporated)",
    re.IGNORECASE,
)

# LexisNexis printouts (MUST RETAIN — never delete unless competitor header is also present)
LEXIS_PRINTOUT_RE = re.compile(
    r"(?:ky\.?\s*app\.?\s*unpub\.?\s*lexis|u\.?\s*s\.?\s*dist\.?\s*lexis|"
    r"ky\.?\s*unpub\.?\s*lexis|no\s+shepard['’]?s\s+signal|"
    r"lexisnexis|copy\s+citation.*?\blexis\b)",
    re.IGNORECASE | re.DOTALL,
)

# False-positive guardrails for medical records
CV_GUARDRAIL_RE = re.compile(
    r"(?:\bcurriculum\s+vitae\b|\bresume\s+of\b|"
    r"(?:\beducation\b.*\blicensure\b)|(?:\bboard\s+certifications?\b.*\bpublications?\b))",
    re.IGNORECASE | re.DOTALL,
)
CR26_GUARDRAIL_RE = re.compile(
    r"(?:\bcr\s*26(?:\.02)?\b|\bexpert\s+witness\s+disclosures?\b|"
    r"expected\s+to\s+testify|reasonable\s+degree\s+of\s+medical\s+(?:probability|certainty))",
    re.IGNORECASE,
)
DEPOSITION_TRANSCRIPT_RE = re.compile(
    r"(?:\bQ\.\s+.{5,200}\bA\.\s+|\bBY\s+MR\.|\bBY\s+MS\.|\bCERTIFICATE\s+OF\s+REPORTER\b)",
    re.DOTALL,
)

# Actual clinical medical chart markers
CLINICAL_MEDICAL_STRONG_RE = re.compile(
    r"(?:\bhistory\s+(?:and|&|ard)\s+p[he]ysical\b|\bpatient\s+progress\s+notes?\b|"
    r"\bprogress\s+note\b.*\b(?:mrn|mr#|dob|patient\s*name)\b|"
    r"\bdischarge\s+summary\b|\bafter\s+visit\s+summary\b|"
    r"\bdata\s+portability\s+for\b|\bencounter\s+assessment\b|"
    r"\bmrn\s*[:#]?\s*\d{4,}|\bmr#\s*[:#]?\s*\d{4,}|"
    r"\bautopsy\s+report\b|\bpostmortem\s+examination\b|\btoxicology\s+report\b|"
    r"\bpharmacy\s+patient\s+profile\b|\brx\s*#\s*\d{4,})",
    re.IGNORECASE | re.DOTALL,
)
CLINICAL_MEDICAL_TERMS_RE = re.compile(
    r"\b(?:chief\s+complaint|vital\s+signs|allergies|hpi\s+notes|lumbar\s+mri|"
    r"radiology\s+report|pathology\s+report|hospital\s+course|attending\s+physician|"
    r"date\s+of\s+service|patient\s+name)\b",
    re.IGNORECASE,
)

# Unredacted 9-digit SSN (hyphenated OR space-separated when near SSN label) — never last-4!
HYPHEN_SSN_RE = re.compile(r"\b(?!000|666|9\d\d)\d{3}-\d{2}-\d{4}\b")
LABELED_SPACE_SSN_RE = re.compile(
    r"(?:ssn|social\s+security(?:\s*(?:no\.?|number|#))?)\s*[:#]?\s*"
    r"(?!000|666|9\d\d)\d{3}[-\s]\d{2}[-\s]\d{4}\b",
    re.IGNORECASE,
)
REAL_BANK_ACCT_RE = re.compile(
    r"(?:(?:bank|checking|savings|routing)\s+(?:account\s*)?(?:no\.?|number|#)|"
    r"account\s*(?:no\.?|number|#))\s*[:#]?\s*(?=[0-9 -]{7,}\b)\d[\d -]{6,}\d\b",
    re.IGNORECASE,
)
VITAL_RECORD_CERT_RE = re.compile(
    r"(?:registrar\s+of\s+vital\s+statistics|kentucky\s+certificate\s+of\s+(?:death|live\s+birth))",
    re.IGNORECASE,
)
DVO_PROTECTIVE_ORDER_RE = re.compile(
    r"\bAOC-275(?:\.[123])?\b|(?:order\s+of\s+protection.*?(?:domestic\s+violence\s+order|emergency\s+protective\s+order))",
    re.IGNORECASE | re.DOTALL,
)

# Whole-document exclusion case types (Rina Revilla / Job Aid)
WHOLE_DOC_CASE_EXCLUDE_RE = re.compile(
    r"(?:in\s+re\s*:?\s*the\s+adoption\s+of|petition\s+for\s+(?:involuntary\s+)?termination\s+of\s+parental\s+rights|"
    r"appeal\s+from.*?juvenile\s+(?:session|court)|juvenile\s+delinquency\s+proceeding)",
    re.IGNORECASE | re.DOTALL,
)
STANDALONE_APPENDIX_P1_RE = re.compile(
    r"^\s*(?:20\d{2}-CA-\d{4}(?:-MR|-ME)?\s+)?(?:response\s+brief\s+|appellant['’]?s?\s+brief\s+)?appendix\s+tab\s+\d+\s+page\s+a-\d+",
    re.IGNORECASE,
)

# High-risk forms & sensitive case topics for Conservative Zero-Leak NEEDS_REVIEW routing
HIGH_RISK_FORM_RE = re.compile(
    r"\b(?:AOC-740|AOC-745|AOC-855|AOC-846|AOC-450|AOC-275(?:\.[123])?|"
    r"answers\s+to\s+(?:first\s+set\s+of\s+)?interrogatories|"
    r"k\s*a\s*s\s*e\s*s\s+.*?\biv-?d\b|certificate\s+of\s+death)\b",
    re.IGNORECASE | re.DOTALL,
)
SENSITIVE_PRIVACY_TOPIC_RE = re.compile(
    r"\b(?:first[- ]degree\s+sexual\s+abuse|sexual\s+abuse|rape|sodomy|incest|"
    r"criminal\s+abuse\s+in\s+the\s+(?:first|second|third)\s+degree|"
    r"child\s+abuse|minor\s+child(?:ren)?|termination\s+of\s+parental\s+rights|adoption)\b",
    re.IGNORECASE,
)


@dataclass
class PageDeletionHit:
    page: int
    category: str
    reason: str


@dataclass
class DocumentClassification:
    whole_doc_exclude_reason: str | None = None
    deletion_hits: list[PageDeletionHit] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)


def compute_word_ratio(text: str) -> float:
    """Return ratio of ASCII alphabetic word chars to all non-whitespace chars.

    Detects garbled font encodings (e.g. `#$%&'()*` Westlaw PDFs with 4,000+ chars)
    that naive `len(text) < 40` checks miss completely.
    """
    cleaned = strip_ctrack_stamp(text or "")
    non_space = len(NON_SPACE_RE.findall(cleaned))
    if non_space == 0:
        return 0.0
    alpha_chars = sum(len(m.group(0)) for m in WORD_TOKEN_RE.finditer(cleaned))
    return alpha_chars / non_space


def needs_page_ocr(raw_text: str, image_count: int) -> bool:
    """Return True if a page is image-only OR has a garbled/corrupted font text layer."""
    cleaned = strip_ctrack_stamp(raw_text or "")
    if len(cleaned) < 45 and image_count > 0:
        return True
    if len(cleaned) >= 80 and compute_word_ratio(cleaned) < 0.56:
        return True
    return False


def format_page_ranges(pages: list[int]) -> str:
    """Format sorted 1-based page integers into compact ranges like '16-22, 40-42'."""
    if not pages:
        return ""
    unique = sorted(set(pages))
    ranges: list[str] = []
    start = end = unique[0]
    for p in unique[1:]:
        if p == end + 1:
            end = p
        else:
            ranges.append(f"{start}-{end}" if start != end else str(start))
            start = end = p
    ranges.append(f"{start}-{end}" if start != end else str(start))
    return ", ".join(ranges)


def find_appendix_start_page(page_texts: list[str]) -> int:
    """Locate the 1-based physical page where the Brief Appendix begins."""
    n = len(page_texts)
    if n <= 6:
        return n + 1
    search_from = max(4, int(n * 0.22))
    for idx in range(search_from, n + 1):
        txt = page_texts[idx - 1] or ""
        stripped = strip_ctrack_stamp(txt).strip()
        if re.match(
            r"^(?:[A-Z]\s+)?(?:APPENDIX|APPENDICES|EXHIBIT\s+[A1]|TAB\s+[A1]|APPENDIX\s+INDEX|APPENDIX\s+TABLE\s+OF\s+CONTENTS)\b",
            stripped,
            re.IGNORECASE,
        ):
            return idx
    return max(8, int(n * 0.45))


def classify_appendix_page(page_num: int, text: str, in_appendix: bool) -> PageDeletionHit | None:
    """Classify a single page for mandatory appendix deletion with false-positive guardrails."""
    if page_num <= 2 or not text:
        return None

    # 1. Competitor legal research printouts (allowed anywhere after cover if actual full printout)
    if WESTLAW_HEADER_RE.search(text):
        return PageDeletionHit(page_num, "Westlaw printout", "Thomson Reuters / Westlaw printout")
    if WOLTERS_HEADER_RE.search(text) and in_appendix:
        return PageDeletionHit(page_num, "VitalLaw / Wolters Kluwer printout", "VitalLaw / Wolters Kluwer printout")
    if CASETEXT_HEADER_RE.search(text) and in_appendix and not LEXIS_PRINTOUT_RE.search(text):
        return PageDeletionHit(page_num, "Casetext printout", "Casetext / CoCounsel printout")

    if not in_appendix:
        return None

    # 2. Full unredacted 9-digit SSNs, Vital Statistics certificates, & real bank numbers
    if VITAL_RECORD_CERT_RE.search(text):
        return PageDeletionHit(page_num, "Vital Statistics record", "Certified Certificate of Death/Birth with PII")
    if HYPHEN_SSN_RE.search(text) or LABELED_SPACE_SSN_RE.search(text):
        return PageDeletionHit(page_num, "Full unredacted SSN", "Unredacted 9-digit Social Security Number")
    if REAL_BANK_ACCT_RE.search(text):
        return PageDeletionHit(page_num, "Unredacted financial account", "Exposed bank/routing account digits")

    # 3. DVO / EPO protective orders exposing DOBs or residential street addresses
    if DVO_PROTECTIVE_ORDER_RE.search(text):
        if re.search(r"\bDOB\s*:\s*\d{1,2}/\d{1,2}/\d{2,4}|\b\d{2,5}\s+[A-Z][A-Za-z0-9 .]+\b(?:DR|ST|AVE|RD|LN|CT|PKWY|BLVD)\b", text, re.I):
            return PageDeletionHit(page_num, "Protective Order PII", "AOC-275 DVO/EPO form exposing DOB or home address")

    # 4. Clinical medical records (strictly guarded against Doctor CVs, CR 26, & depositions)
    if CV_GUARDRAIL_RE.search(text) or CR26_GUARDRAIL_RE.search(text) or DEPOSITION_TRANSCRIPT_RE.search(text):
        return None
    if LEXIS_PRINTOUT_RE.search(text):
        return None

    if CLINICAL_MEDICAL_STRONG_RE.search(text):
        return PageDeletionHit(page_num, "Clinical medical record", "Hospital / clinical patient medical record")

    med_terms = set(m.group(0).lower() for m in CLINICAL_MEDICAL_TERMS_RE.finditer(text))
    if len(med_terms) >= 3:
        return PageDeletionHit(page_num, "Clinical medical record", "Clinical medical chart / diagnostic summary")

    return None


def classify_document(
    page_texts: list[str],
    image_counts: list[int],
    dark_or_blank: list[str],
    auto_exclude_hint: str | None,
    ctrack_case_type: str = "",
) -> DocumentClassification:
    """Run full Conservative Zero-Leak classification across all pages of a brief."""
    result = DocumentClassification()
    n_pages = len(page_texts)
    if n_pages == 0:
        result.whole_doc_exclude_reason = "Exclude: Zero-page corrupted PDF"
        return result

    if auto_exclude_hint:
        result.whole_doc_exclude_reason = auto_exclude_hint
        return result

    p1_clean = strip_ctrack_stamp(page_texts[0] or "")
    if STANDALONE_APPENDIX_P1_RE.search(p1_clean):
        result.whole_doc_exclude_reason = "Exclude: Standalone Appendix without a brief"
        return result

    # Solid dark or 100% blank PDF check
    if len(dark_or_blank) >= n_pages:
        result.whole_doc_exclude_reason = "Exclude: Blank or illegible dark scan"
        return result
    if any("DARK" in flag or "SOLID_BLACK" in flag or flag.startswith("p.1 ") for flag in dark_or_blank):
        result.review_reasons.append(
            f"Dark or blank page(s) detected ({', '.join(dark_or_blank[:5])}) — verify whether legible negative scan or missing/solid-black page"
        )

    first_five = "\n".join(page_texts[: min(5, n_pages)])
    if WHOLE_DOC_CASE_EXCLUDE_RE.search(first_five):
        result.whole_doc_exclude_reason = "Exclude: Juvenile / Adoption / Termination of Parental Rights proceeding"
        return result

    app_start = find_appendix_start_page(page_texts)
    hits_by_page: dict[int, PageDeletionHit] = {}

    for pg_num in range(1, n_pages + 1):
        txt = page_texts[pg_num - 1] or ""
        in_app = pg_num >= app_start
        hit = classify_appendix_page(pg_num, txt, in_app)
        if hit:
            hits_by_page[pg_num] = hit

    # Expand consecutive continuation pages of multi-page Westlaw / Medical printouts
    for pg_num in sorted(list(hits_by_page.keys())):
        base_hit = hits_by_page[pg_num]
        if base_hit.category in {"Westlaw printout", "Casetext printout", "VitalLaw / Wolters Kluwer printout", "Clinical medical record"}:
            nxt = pg_num + 1
            while nxt <= n_pages and nxt not in hits_by_page:
                nxt_txt = page_texts[nxt - 1] or ""
                if LEXIS_PRINTOUT_RE.search(nxt_txt) or DEPOSITION_TRANSCRIPT_RE.search(nxt_txt):
                    break
                if base_hit.category == "Clinical medical record" and len(CLINICAL_MEDICAL_TERMS_RE.findall(nxt_txt)) >= 1:
                    hits_by_page[nxt] = PageDeletionHit(nxt, base_hit.category, "Continuation page of clinical medical record")
                    nxt += 1
                elif "printout" in base_hit.category and re.search(r"\b20\d{2}\s+WL\s+\d+\b|\*\d+\b", nxt_txt):
                    hits_by_page[nxt] = PageDeletionHit(nxt, base_hit.category, f"Continuation page of {base_hit.category}")
                    nxt += 1
                else:
                    break

    result.deletion_hits = [hits_by_page[k] for k in sorted(hits_by_page.keys())]

    # Conservative Zero-Leak NEEDS_REVIEW triggers (catches handwritten SSNs on forms, photo exhibits, & minor privacy)
    high_risk_form_pages: list[int] = []
    sparse_image_exhibit_pages: list[int] = []
    for pg_num in range(app_start, n_pages + 1):
        if pg_num in hits_by_page:
            continue
        txt = page_texts[pg_num - 1] or ""
        if HIGH_RISK_FORM_RE.search(txt):
            high_risk_form_pages.append(pg_num)
        cleaned = strip_ctrack_stamp(txt)
        if image_counts[pg_num - 1] > 0 and len(cleaned) < 35 and not re.search(r"\b(?:appendix|exhibit|tab)\b", txt, re.I):
            sparse_image_exhibit_pages.append(pg_num)

    if high_risk_form_pages:
        result.review_reasons.append(
            f"High-risk court/discovery form in appendix (pp. {format_page_ranges(high_risk_form_pages)}) — verify no handwritten SSN, DOB, or home address"
        )
    if len(sparse_image_exhibit_pages) >= 2:
        result.review_reasons.append(
            f"Image/photo appendix pages with minimal OCR text (pp. {format_page_ranges(sparse_image_exhibit_pages[:10])}) — verify no minor photos or illegible handwritten exhibits"
        )

    body_text = "\n".join(page_texts[: min(app_start - 1, n_pages)])
    if ctrack_case_type.upper() == "FAMILY" or SENSITIVE_PRIVACY_TOPIC_RE.search(body_text):
        if not result.deletion_hits:
            result.review_reasons.append(
                f"Sensitive case topic ({ctrack_case_type or 'Privacy/Minor/Abuse keyword'}) — verify minor initials compliance & no DVO/home address in appendix"
            )

    # Check handwritten pro se / globally low text across body pages
    body_end = max(1, min(10, app_start - 1))
    low_body_pages = sum(
        1 for i in range(body_end) if len(strip_ctrack_stamp(page_texts[i] or "")) < 60
    )
    if body_end >= 4 and low_body_pages >= body_end - 1:
        result.review_reasons.append("Very low extractable text in brief body — verify whether handwritten pro se or clean scanned brief")

    return result
