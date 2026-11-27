# ⚖️ Kentucky Court of Appeals (KYCOA) BPM Sorter & Sticky Note Tool
### Reed Elsevier / LexisNexis Briefs, Pleadings & Motions (BPM) Collection

A standalone automation tool and operational pipeline engineered for sorting, auditing, and packaging Kentucky Court of Appeals legal brief batches according to LexisNexis BPM editorial, statutory, and privacy standards.

---

## 📁 Package Contents

| File | Description |
|---|---|
| `bpm_auto_process.py` | **Primary All-in-One Zero-Leak Auto-Processor**: Runs parallel PyMuPDF + WinRT OCR + C-Track + live `urn:hlct:4` Lexis Advance document matching, auto-sorts high-confidence files into `INCLUDED/`, `EXCLUDED/`, `FOR_DELETION/`, and routes tricky forms/privacy edge cases to `NEEDS_REVIEW/`. |
| `Run_Auto_Process.bat` | **1-Click All-in-One Launcher**: Auto-launches Chrome Debug (`port 9222`) if closed and runs `bpm_auto_process.py` on any pasted/dropped batch folder. |
| `bpm_page_classifier.py` | Conservative Zero-Leak page & appendix classifier (garbled-font detector, false-positive guardrails for Lexis/Doctor CV/CR 26/last-4 SSN, high-risk AOC form detector). |
| `bpm_lexis_matcher.py` | Document-level Lexis Advance brief matcher with 1-to-1 and multi-party co-appellee disambiguation. |
| `MUSE_MASTER_PROMPT.txt` | Copy-paste QA prompt for secondary AI review of `FOR_DELETION/` and `NEEDS_REVIEW/` via Google Drive or `.zip`. |
| `kycoa_bpm_sorter.py` | Standalone sorter that audits minor privacy, applies `_DupLA.pdf` strictly to Lexis Advance duplicates, and injects Page 1 yellow Adobe Acrobat sticky notes. |
| `Run_Sorter.bat` | Legacy 1-Click Windows batch launcher supporting drag-and-drop execution without touching the command line. |
| `requirements.txt` | Python runtime dependencies (`pymupdf`, `playwright`). |
| `AI_PROMPT_TEMPLATE.md` | Pre-engineered copy-paste prompt templates for AI assistants (ChatGPT, Claude, Cursor, Devin, Antigravity). |
| `README_GUIDE.md` | This technical guide and standard operating procedure documentation. |

---

## 🚀 Quick Start Guide

### Method 1: 1-Click Drag-and-Drop (Recommended for Non-Coders)
1. Locate your monthly brief folder (e.g., `KYCOA_JULY_2024` or `BPM_OCTOBER_2026`).
2. **Drag and drop** the entire folder directly onto the `Run_Sorter.bat` icon.
3. The launcher will automatically verify Python and `pymupdf` dependencies.
4. When prompted, select your processing mode:
   * **`[1] Standard Mode`**: Automatically audits text, sorts PDFs into `INCLUDED` and `EXCLUDED`, applies `_DupLA.pdf` only to Lexis Advance duplicates, and injects Page 1 yellow sticky notes.
   * **`[2] Live Lexis Mode`**: Connects to an active Chrome browser session logged into Lexis Advance via port `9222` to check each appellate docket in real time.
   * **`[3] Dry Run`**: Previews sorting actions and generates an audit log without moving or modifying files.

---

### Method 2: Command Line Interface (CLI)
1. Ensure dependencies are installed:
   ```bash
   pip install -r requirements.txt
   ```
2. Run the sorter against your target monthly folder:
   ```bash
   python kycoa_bpm_sorter.py "C:\path\to\your\month_folder"
   ```
3. To run with live Chrome CDP Lexis Advance validation:
   ```bash
   python kycoa_bpm_sorter.py "C:\path\to\your\month_folder" --cdp
   ```
4. If you already have a saved Lexis audit JSON file:
   ```bash
   python kycoa_bpm_sorter.py "C:\path\to\your\month_folder" --lexis-audit "path\to\audit.json"
   ```

---

## 📌 Standard Operating Procedure (SOP) Rules

### 1. Lexis Advance Online Duplicate Rule
* **`0 results` on Lexis Advance** *(Briefs, Pleadings and Motions filtered by Kentucky)* ➔ **`INCLUDED`** (Collectible briefs not yet online).
* **`1+ results` matching brief type/title on Lexis Advance** ➔ **`EXCLUDED`** (Already published duplicates).

### 2. Team Lead Privacy Policy (Kentucky vs Georgia Parity)
* **Adult Victims:** Legally permitted in Kentucky Court of Appeals briefs (only Georgia strictly prohibits naming adult victims).
* **Minor Victims (Child Abuse, Rape, Sodomy, Sexual Offenses):**
  * **Permitted:** When identified strictly by **initials** (e.g., `M.J.H.`, `R.M.`, `C.W.`).
  * **Strictly Prohibited & Excluded:** When **full names** of minor victims appear in the brief text.
* **Juvenile Custody & Termination of Parental Rights (TPR):** Strictly **`EXCLUDED`**.

### 3. Official BPM Suffix Naming
* **Inside `INCLUDED/`**: Files retain their clean, original standard SOP filename:
  * Format: `KYCOA_[Docket]_[BriefType].pdf` *(e.g., `KYCOA_2024-CA-0160_AppellantBrief.pdf`)*.
  * No tags, no modifications, zero alterations.
* **Inside `EXCLUDED/`**: Confirmed Lexis Advance duplicates use `_DupLA.pdf`; all other exclusions retain their original `.pdf` filename:
  * Lexis Duplicate Format: `KYCOA_[Docket]_[BriefType]_DupLA.pdf` *(e.g., `KYCOA_2024-CA-0160_AppellantBrief1_DupLA.pdf`)*.
  * Non-Lexis Exclusions: Retain `KYCOA_[Docket]_[BriefType].pdf` (no suffix) + Page 1 yellow sticky note.

### 4. Adobe Acrobat Standard Yellow Sticky Notes
* Every excluded PDF must have a standard yellow comment sticky note injected at the top-right of **Page 1 (Cover Page)**.
* Notes must state the exact, professional rationale:
  * Duplicate: `"Exclude: Duplicate on Lexis Advance"`
  * Minor Privacy: `"Exclude: Sexual offense involving minor"`
  * Juvenile Custody: `"Exclude: Juvenile custody / parental rights proceeding"`
* **Zero sticky notes inside `INCLUDED/`** to preserve unadulterated source documents.

### 5. Flat Folder Structure
* No nested date subfolders (e.g. `JULY 31, 2024/`) inside `INCLUDED/` or `EXCLUDED/`.
* All included PDFs reside directly in the root of `INCLUDED/`, and all excluded PDFs reside directly in the root of `EXCLUDED/`.

---

## 🛠️ Output Verification Checklist
After execution, verify the following:
1. `INCLUDED/`: Contains only clean, untouched PDFs matching the SOP naming convention.
2. `EXCLUDED/`: Confirmed Lexis Advance duplicates end in `_DupLA.pdf`; other excluded files retain their original `.pdf` filename; every file displays a yellow sticky note on Page 1 when opened in Adobe Acrobat.
3. `bpm_sorting_ledger.json`: Generated in your root collection folder summarizing all classifications and reasons.

---
*Created by John Edward Bearneza for the Reed Elsevier / LexisNexis BPM Legal Research Team.*

---

## Sensitive Appendix Pages (Medical Records, Bank Details, Westlaw)

Per Team Lead Stephanie Liwanag, a brief that contains medical records, bank account details, or Westlaw attachments in its appendix is **NOT excluded**. Only those pages are deleted.

The sorter scans every page after the cover page and flags:

| Content | Detection |
|---|---|
| Medical record | 3+ medical terms on one page (patient, diagnosis, physician, discharge summary, ...) |
| Bank / financial | Account or routing number patterns, SSN, bank statement terms |
| Westlaw attachment | Thomson Reuters / Westlaw footer markers |

### Default mode (hold for manual deletion)
Flagged briefs are moved out of `INCLUDED/` into formal `FOR_DELETION/` together with a clean, neutral `pages_for_deletion_list.txt` (filename, exact page ranges, count, category/reason).

```
python kycoa_bpm_sorter.py "C:\path\to\month_folder"
```

### Auto-delete mode
The script deletes the flagged pages itself. The cleaned brief goes to `INCLUDED/` and the untouched original stays in `FOR_DELETION/` for verification.

```
python kycoa_bpm_sorter.py "C:\path\to\month_folder" --auto-delete-pages
```

Safety rules: the cover page is never deleted, and if more than 60% of a brief would be removed the script does **not** auto-delete; it holds the file for manual review. Pages that are scanned images without a text layer cannot be detected, so still skim appendices visually.

---

## Readability Check (Corrupted, Blank, Black, Blurry, Image-Only PDFs)

Before sorting, the script inspects every PDF the way a person would after opening it: it renders sample pages, measures darkness and sharpness, and checks whether a text layer exists.

| Situation | Result | Why |
|---|---|---|
| Corrupted, empty, or zero-page PDF | `EXCLUDED/` (original `.pdf` + sticky note) | Nothing can be collected |
| Every sampled page is blank | `EXCLUDED/` (original `.pdf` + sticky note) | No content |
| Every sampled page is solid black | `EXCLUDED/` (original `.pdf` + sticky note) | Content not visible |
| Scanned image with no text layer (privacy cannot be auto-verified) | `NEEDS_REVIEW/` | A person must read it |
| Scanned image that is also blurry or low-contrast | `NEEDS_REVIEW/` | May be illegible |
| Some pages solid black, or password-protected | `NEEDS_REVIEW/` | A person must decide |

Files in `NEEDS_REVIEW/` keep their original filename and are not modified. `needs_review_list.txt` in that folder states the reason for each file. Open each one, then move it to `INCLUDED/` or `EXCLUDED/` (adding a Page 1 sticky note, and appending `_DupLA.pdf` only if it is a Lexis Advance duplicate).

Sampling note: up to 6 evenly spaced pages are rendered per PDF, so a single bad page in a long brief can be missed.
