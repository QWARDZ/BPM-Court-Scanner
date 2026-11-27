"""Document-Level Lexis Advance Brief Matcher for KYCOA BPM Batches.

Matches local brief PDFs against live Lexis Advance 'Briefs, Pleadings and Motions'
cards at the individual document level (Brief Role + Party Disambiguation + Appeal Year),
routing ambiguous multi-party co-appellee/co-appellant hits to NEEDS_REVIEW/ instead of guessing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

LEXIS_CITE_YEAR_RE = re.compile(r"\b(20\d{2})\s+KY\s+APP\.?\s+CT\.?\s+BRIEFS\s+LEXIS\b", re.IGNORECASE)

STOP_PARTY_WORDS = {
    "COMMONWEALTH", "KENTUCKY", "COURT", "APPEALS", "APPEAL", "APPELLANT", "APPELLANTS",
    "APPELLEE", "APPELLEES", "PETITIONER", "RESPONDENT", "PLAINTIFF", "DEFENDANT",
    "BRIEF", "RESPONSE", "REPLY", "AMICUS", "CURIAE", "COMBINED", "CROSS", "INITIAL",
    "OPENING", "BEHALF", "COUNTY", "CIRCUIT", "FAMILY", "DIVISION", "HONORABLE", "JUDGE",
    "ACTION", "NUMBER", "ELECTRONICALLY", "FILED", "TENDERED", "CLERK", "OFFICE",
    "ATTORNEY", "GENERAL", "CABINET", "DEPARTMENT", "HEALTH", "SERVICES", "ESTATE",
    "PUBLIC", "ADMINISTRATOR", "INC", "LLC", "CORP", "COMPANY", "ASSOCIATION",
}


@dataclass
class LexisMatchDecision:
    is_confirmed_dupla: bool
    matched_card_title: str = ""
    ambiguous_review_note: str | None = None


def infer_local_role(filename: str, cover_text: str = "") -> str:
    """Classify local KYCOA PDF role from standardized filename (with cover fallback)."""
    up = filename.upper()
    if "COMBINED" in up or "CROSS" in up:
        return "COMBINED_OR_CROSS"
    if "AMICUS" in up:
        return "AMICUS"
    if "REPLY" in up:
        return "REPLY"
    if "APPELLEE" in up or "RESPONSE" in up:
        return "APPELLEE"
    if "APPELLANT" in up:
        return "APPELLANT"

    cov = (cover_text or "").upper()
    if "AMICUS" in cov:
        return "AMICUS"
    if "REPLY BRIEF" in cov:
        return "REPLY"
    if "APPELLEE" in cov and "BRIEF FOR APPELLANT" not in cov:
        return "APPELLEE"
    return "APPELLANT"


def infer_lexis_card_role(card_title: str) -> str:
    """Classify a Lexis Advance brief card's procedural role from its H2 title."""
    up = (card_title or "").upper()
    if "AMICUS" in up:
        return "AMICUS"
    if "CROSS-APPELLANT" in up or "CROSS-APPELLEE" in up or ("REPLY" in up and "RESPONSE BRIEF" in up and "AND" in up):
        return "COMBINED_OR_CROSS"
    if "REPLY" in up:
        return "REPLY"
    if any(k in up for k in ("APPELLEE", "APPELEE", "BRIEF FOR APPELEE", "RESPONSE BRIEF")):
        return "APPELLEE"
    if "APPELLANT" in up or "OPENING BRIEF" in up or "INITIAL BRIEF" in up:
        return "APPELLANT"
    if "COMMONWEALTH OF KENTUCKY" in up:
        return "GENERIC_PARTY_BRIEF"
    if up.startswith("BRIEF FOR ") or up.startswith("BRIEF OF ") or up.startswith("BRIEF ON BEHALF OF "):
        return "GENERIC_PARTY_BRIEF"
    return "UNKNOWN"


def filter_cards_for_docket(docket: str, docket_cards: list[dict], party_cards: list[dict], ctrack_title: str) -> list[dict]:
    """Combine docket cards + verified same-appeal party fallback cards, rejecting older appeals."""
    docket_year = int(docket[:4]) if len(docket) >= 4 and docket[:4].isdigit() else 0
    num = docket.split("-")[-1]

    valid: list[dict] = []
    seen_keys: set[str] = set()

    def _add(card: dict) -> None:
        key = f"{card.get('title', '')}|{' '.join(card.get('meta', []))[:140]}"
        if key not in seen_keys:
            seen_keys.add(key)
            valid.append(card)

    for c in docket_cards:
        blob = " ".join(c.get("meta", []))
        m_yr = LEXIS_CITE_YEAR_RE.search(blob)
        if m_yr and docket_year and int(m_yr.group(1)) < docket_year:
            continue
        _add(c)

    # Party fallback cards must match either the docket digits OR >=2 rare caption words AND cite year >= docket_year
    cap_words = [
        w for w in re.findall(r"[A-Z]{4,}", (ctrack_title or "").upper())
        if w not in STOP_PARTY_WORDS
    ]
    for c in party_cards:
        blob = " ".join(c.get("meta", [])).upper()
        m_yr = LEXIS_CITE_YEAR_RE.search(blob)
        if m_yr and docket_year and int(m_yr.group(1)) < docket_year:
            continue
        has_dk = docket in blob or f"CA-0{num}" in blob or f"CA-00{num}" in blob
        word_hits = sum(1 for w in set(cap_words) if w in blob)
        if has_dk or (len(set(cap_words)) >= 2 and word_hits >= 2):
            _add(c)

    return valid


def _extract_distinct_cover_words(cover_text: str) -> set[str]:
    return {
        w for w in re.findall(r"[A-Z]{4,}", (cover_text or "").upper())
        if w not in STOP_PARTY_WORDS
    }


def match_docket_pdfs_to_lexis(
    docket: str,
    local_records: list[dict],
    docket_cards: list[dict],
    party_cards: list[dict],
    ctrack_title: str = "",
) -> dict[str, LexisMatchDecision]:
    """Match all local PDFs of a single docket against verified Lexis Advance brief cards."""
    decisions: dict[str, LexisMatchDecision] = {}
    cards = filter_cards_for_docket(docket, docket_cards, party_cards, ctrack_title)
    if not cards:
        for rec in local_records:
            decisions[rec["rel"]] = LexisMatchDecision(False)
        return decisions

    # Group local records by role
    by_role: dict[str, list[dict]] = {}
    for rec in local_records:
        role = infer_local_role(rec["name"], rec.get("p1_preview", ""))
        by_role.setdefault(role, []).append(rec)

    # Map generic 'Brief for the Commonwealth / Party' cards using C-Track caption order (Appellant V. Appellee)
    parts = re.split(r"\bV\.?\b|\bVS\.?\b", (ctrack_title or "").upper(), maxsplit=1)
    apt_side = parts[0] if parts else ""
    ape_side = parts[1] if len(parts) > 1 else ""

    role_cards: dict[str, list[dict]] = {}
    for c in cards:
        c_role = infer_lexis_card_role(c.get("title", ""))
        if c_role == "GENERIC_PARTY_BRIEF":
            up_t = (c.get("title", "") or "").upper()
            if "COMMONWEALTH" in up_t:
                if "COMMONWEALTH" in apt_side:
                    c_role = "APPELLANT"
                elif "COMMONWEALTH" in ape_side:
                    c_role = "APPELLEE"
            else:
                t_words = _extract_distinct_cover_words(up_t)
                if t_words and any(w in apt_side for w in t_words) and not any(w in ape_side for w in t_words):
                    c_role = "APPELLANT"
                elif t_words and any(w in ape_side for w in t_words) and not any(w in apt_side for w in t_words):
                    c_role = "APPELLEE"
        role_cards.setdefault(c_role, []).append(c)

    for role, recs in by_role.items():
        matching_cards = role_cards.get(role, [])
        if not matching_cards:
            for rec in recs:
                decisions[rec["rel"]] = LexisMatchDecision(False)
            continue

        # 1-to-1 single brief for this role -> deterministic match!
        if len(recs) == 1:
            decisions[recs[0]["rel"]] = LexisMatchDecision(True, matching_cards[0].get("title", ""))
            continue

        # Multi-brief role (e.g. AppelleeBrief1, AppelleeBrief2, AppelleeBrief3): disambiguate via party tokens
        for rec in recs:
            cov_words = _extract_distinct_cover_words(rec.get("p1_preview", "") + " " + rec.get("sig_preview", ""))
            specific_hit = None
            for c in matching_cards:
                c_title_words = _extract_distinct_cover_words(c.get("title", ""))
                # Words unique to the Lexis card title that also appear in this PDF's cover/signature
                if c_title_words and (c_title_words & cov_words):
                    specific_hit = c
                    break
            if specific_hit:
                decisions[rec["rel"]] = LexisMatchDecision(True, specific_hit.get("title", ""))
            elif len(matching_cards) >= len(recs) and all(
                not _extract_distinct_cover_words(c.get("title", "")) for c in matching_cards
            ):
                decisions[rec["rel"]] = LexisMatchDecision(True, matching_cards[0].get("title", ""))
            else:
                decisions[rec["rel"]] = LexisMatchDecision(
                    False,
                    ambiguous_review_note=(
                        f"Multi-party {role} docket ({len(recs)} local vs {len(matching_cards)} Lexis {role} card(s)) "
                        f"— verify whether this specific co-party brief is on Lexis Advance"
                    ),
                )

    return decisions
