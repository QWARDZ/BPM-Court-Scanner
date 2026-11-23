# ⚖️ Kentucky Court of Appeals (KYCOA) BPM Sorter & Sticky Note Tool
### Reed Elsevier / LexisNexis Briefs, Pleadings & Motions (BPM) Collection

A standalone automation tool and operational pipeline engineered for sorting, auditing, and packaging Kentucky Court of Appeals legal brief batches according to LexisNexis BPM editorial, statutory, and privacy standards.

---

## 📁 Package Contents

| File | Description |
|---|---|
| `kycoa_bpm_sorter.py` | Master Python script that audits minor privacy, renames excluded files with clean `_Exclude.pdf` suffixes, and injects Page 1 yellow Adobe Acrobat sticky notes. |
| `Run_Sorter.bat` | 1-Click Windows batch launcher supporting drag-and-drop execution without touching the command line. |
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
   * **`[1] Standard Mode`**: Automatically audits text, sorts PDFs into `INCLUDED` and `EXCLUDED`, applies `_Exclude.pdf` suffixes, and injects Page 1 yellow sticky notes.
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

### 3. Human-like Suffix Naming (Option 2 Standard)
* **Inside `INCLUDED/`**: Files retain their clean, original standard SOP filename:
  * Format: `KYCOA_[Docket]_[BriefType].pdf` *(e.g., `KYCOA_2024-CA-0160_AppellantBrief.pdf`)*.
  * No tags, no modifications, zero alterations.
* **Inside `EXCLUDED/`**: Files uniformly use the clean human suffix:
  * Format: `KYCOA_[Docket]_[BriefType]_Exclude.pdf` *(e.g., `KYCOA_2024-CA-0160_AppellantBrief1_Exclude.pdf`)*.
* **Why avoid long descriptive tags?** Tags like `_ChildSexualAbuse_Exclude` or `_Duplicate_Exclude` appear obviously automated and robotic to reviewers. Clean `_Exclude.pdf` reflects standard human intern filing.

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
2. `EXCLUDED/`: Contains only PDFs ending in `_Exclude.pdf`, each displaying a yellow sticky note on Page 1 when opened in Adobe Acrobat.
3. `bpm_sorting_ledger.json`: Generated in your root collection folder summarizing all classifications and reasons.

---
*Created by John Edward Bearneza for the Reed Elsevier / LexisNexis BPM Legal Research Team.*
