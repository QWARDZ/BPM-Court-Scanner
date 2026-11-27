# 🤖 AI Prompt Templates & System Guidelines
### For Reed Elsevier / LexisNexis BPM (Briefs, Pleadings & Motions) Appellate Collection

If you or your teammates use an AI coding tool or assistant (**ChatGPT, Claude, Cursor, Antigravity, Devin, or OpenCode**), simply copy and paste any of the templates below into your session.

---

## 🌟 Master Prompt (Complete End-to-End Execution)

Copy and paste this entire block into your AI assistant:

```markdown
You are an expert legal data engineer assisting with Reed Elsevier (LexisNexis) Briefs, Pleadings and Motions (BPM) appellate court collection for Kentucky (KYCOA).

Please process my Kentucky Court of Appeals briefs folder located at:
"[PASTE_YOUR_FOLDER_PATH_HERE]"

Strictly follow these Standard Operating Procedure (SOP) rules:

1. LIVE LEXIS ADVANCE VERIFICATION:
   - Filter category: Briefs, Pleadings and Motions > Kentucky.
   - 0 results found on Lexis Advance -> INCLUDED (new/collectible document).
   - 1+ results found matching the brief type and docket on Lexis Advance -> EXCLUDED (already published duplicate).

2. KENTUCKY PRIVACY & SENSITIVE OFFENSES (Team Lead Rina Revilla Policy):
   - Adult victim names ARE PERMITTED in Kentucky briefs.
   - Minor victims are permitted ONLY if abbreviated to initials (e.g., M.J.H., R.M., C.W.).
   - Full names of minor victims in child sexual abuse, rape, sodomy, or juvenile custody / termination of parental rights (TPR) proceedings must be strictly EXCLUDED.

3. OFFICIAL BPM NAMING CONVENTIONS:
   - Files in INCLUDED/ must retain their clean, original filename: KYCOA_[Docket]_[BriefType].pdf (NO tags, NO suffixes).
   - Confirmed Lexis Advance duplicates in EXCLUDED/ ONLY use the suffix: _DupLA.pdf (e.g., KYCOA_2024-CA-0160_AppellantBrief1_DupLA.pdf).
   - Files in EXCLUDED/ for any other reason (minor privacy, juvenile, handwritten, non-substantive, internal duplicate) must retain their clean original *.pdf filename (NO _Exclude or _DupLA suffix).

4. ADOBE ACROBAT YELLOW STICKY NOTES:
   - In EXCLUDED/ only: Inject a standard yellow Adobe Acrobat sticky note annotation (Comment icon) at the top-right of Page 1 (Cover Page).
   - The note text must explain the exact human reason:
     * For duplicates: "Exclude: Duplicate on Lexis Advance"
     * For minor privacy: "Exclude: Sexual offense involving minor"
     * For juvenile custody: "Exclude: Juvenile custody / parental rights proceeding"
   - In INCLUDED/: Files must remain 100% untouched and pristine (zero sticky notes, zero annotations).

5. PACKAGING:
   - Flat directory structure: Do NOT create date subfolders inside INCLUDED/ or EXCLUDED/.
   - All included briefs must be directly inside INCLUDED/, and all excluded briefs directly inside EXCLUDED/.

6. SENSITIVE APPENDIX DELETIONS (Page-Deletion Policy):
   - Medical records, bank/financial details, unredacted SSNs, and competitor legal research printouts (Westlaw, Casetext, Wolters Kluwer) in the appendix do NOT make the brief EXCLUDED.
   - The brief remains collectible; only those offending appendix pages are flagged for deletion.
   - Flagged briefs must be collated into formal `FOR_DELETION/` with a neutral, formal `pages_for_deletion_list.txt` documenting filename, exact page ranges, page count, and concise factual reason (zero personal names or informal phrases).

7. READABILITY & PHYSICAL INTEGRITY (Human-Like Inspection):
   - Corrupted, zero-page, 100% blank, or solid black scan PDFs -> EXCLUDED (original .pdf filename + sticky note).
   - Scanned image-only PDFs (no text layer) or blurry/low-contrast files cannot be auto-verified -> place in NEEDS_REVIEW/ with `needs_review_list.txt` for manual human evaluation.

Please run the audit, organize the files, inject the Page 1 sticky notes using PyMuPDF, and provide a clear summary table of the final counts.
```

---

## 🔍 Targeted Modular Prompts

### Prompt A: Live Lexis Advance Cross-Check (Browser / DevTools CDP)
```markdown
I have a list of Kentucky appellate dockets. Please connect to my active Chrome session via DevTools Protocol (127.0.0.1:9222) where Lexis Advance is authenticated. 
Ensure the category is set to 'Briefs, Pleadings and Motions' filtered by Kentucky. 
Query each docket, check whether briefs already exist online, and export an audit ledger indicating which specific documents (Appellant, Appellee, Reply) are duplicates versus missing.
```

### Prompt B: Minor Privacy & Statutory Sensitive Case Audit
```markdown
Please inspect all PDFs in my Kentucky brief collection using PyMuPDF. 
Scan the first 15 pages for sensitive statutory terms: rape, sodomy, sexual abuse, child abuse, juvenile custody, or termination of parental rights.
Verify whether minor victims are referenced strictly by initials (permitted) or by full names (must be excluded).
List any files disclosing full minor names so they can be moved to EXCLUDED with Page 1 yellow sticky notes.
```

### Prompt C: Automated Adobe Acrobat Sticky Note Injection
```markdown
Using Python and PyMuPDF, inject a standard yellow Adobe Acrobat sticky note annotation on Page 1 (Cover Page) at coordinates (width - 100, 50) for all PDF files in my EXCLUDED folder.
Set icon to "Comment" and color to yellow RGB (1, 1, 0).
Save in-place cleanly without corrupting the PDF structure.
Do not modify or annotate any files in the INCLUDED folder.
```

---

## 📋 Standard Rules Cheatsheet

| Scenario | Destination Folder | Filename Convention | Page 1 Sticky Note Required? |
|---|---|---|---|
| **0 Results on Lexis Advance** | `INCLUDED/` | `KYCOA_[Docket]_[Type].pdf` | ❌ None (Untouched original) |
| **Already on Lexis Advance** | `EXCLUDED/` | `KYCOA_[Docket]_[Type]_DupLA.pdf` | ✅ `"Exclude: Duplicate on Lexis Advance"` |
| **Minor with Full Name (Sex Crime / Abuse)** | `EXCLUDED/` | `KYCOA_[Docket]_[Type].pdf` | ✅ `"Exclude: Sexual offense involving minor"` |
| **Minor with Initials Only (e.g., M.J.H.)** | `INCLUDED/` | `KYCOA_[Docket]_[Type].pdf` | ❌ None (Untouched original) |
| **Adult Victim Named** | `INCLUDED/` | `KYCOA_[Docket]_[Type].pdf` | ❌ None (Untouched original) |
| **Juvenile Custody / Termination of Rights** | `EXCLUDED/` | `KYCOA_[Docket]_[Type].pdf` | ✅ `"Exclude: Juvenile custody / parental rights proceeding"` |
