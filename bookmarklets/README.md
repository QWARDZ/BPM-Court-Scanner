# 🔖 Browser Bookmarklets & Web Assistants

This directory contains lightweight, zero-dependency browser bookmarklets engineered for Lexis Advance and Kansas Appellate Court research automation.

---

## 📂 Included Bookmarklets

| File | Tool Name | Target Platform | Description |
| :--- | :--- | :--- | :--- |
| `KS_HELPER_BOOKMARKLET.txt` | **KS Checklist Helper** | Kansas Appellate Courts Public Portal | In-browser HUD checklist that auto-populates case numbers, auto-expands docket event/document trees, classifies briefs (Appellant, Appellee, Reply, Petitions for Review), provides one-click TSV copying for Excel trackers, and triggers document downloads. |
| `LEXIS_EXTRACTOR_BOOKMARKLET.txt` | **Lexis RTF Docket Extractor v2** | Lexis Advance (`advance.lexis.com`) | In-browser floating parser that reads downloaded Lexis `.rtf` case law/brief documents, strips RTF control sequences, extracts clean appellate docket numbers (e.g., Kansas `Nos. XX,XXX` and `YYYY-CA-XXXX`), and pipes them directly to the Kansas search queue or clipboard. |

---

## 🚀 How to Install in Your Browser (Chrome / Edge / Brave)

1. Open your browser's **Bookmarks Manager** (`Ctrl + Shift + O`).
2. Right-click on the Bookmarks Bar and select **Add new bookmark** (or **Add page**).
3. **Name**: Enter a clear label (e.g. `KS Helper` or `Lexis Extractor`).
4. **URL**: Copy the entire contents of the `.txt` file (starting with `javascript:(...);`) and paste it into the **URL** / **Location** field.
5. Click **Save**.

---

## 💡 Usage

* **Lexis Extractor:** Navigate to Lexis Advance, open the bookmark from your bookmarks bar, and drag-and-drop your downloaded `.rtf` report into the on-screen drop zone.
* **KS Helper:** Navigate to the Kansas Appellate Courts public search portal, launch the bookmark, paste your extracted docket queue, and proceed through cases with auto-fill and 1-click clipboard capture.
