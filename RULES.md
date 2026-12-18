# Chroma NCERT — Rules & Usage Guidelines

Welcome to **Chroma NCERT**. Please follow these simple rules and guidelines when installing and using the application.

---

## 1. Intended Use
- **Educational & Personal Study Only:** Chroma NCERT is designed for reading, highlighting, and annotating NCERT textbooks and study PDFs (e.g., NEET / school exam preparation).
- **Respect Content Rights:** Only open and annotate PDF files you own or are permitted to use (such as official free NCERT PDFs). Do not redistribute copyrighted books or paid coaching material using the app.

## 2. Gemini API Key Rules (For AI Auto-Highlight)
- **Use Your Own Key:** Each user must generate and use their own Gemini API key from Google AI Studio. Do not share your personal API key with others.
- **Respect Rate Limits:** Free-tier Gemini keys have per-minute and daily request limits. If you hit a quota limit (`429`), wait before retrying or add a backup key in the **API Key Vault** (`Auto-switch on 429`).
- **Keep Keys Private:** Your API keys are saved locally on your computer (`~/.ncert_highlighter_config.json`) and are never uploaded to GitHub or shared with the developer.

## 3. Data, Storage & Privacy
- **Local-First Storage:** Your imported PDFs, highlights, Text Boxes, inserted note pages, and custom book covers are stored locally on your PC in:
  - `%USERPROFILE%\.chroma_ncert_library`
  - `%USERPROFILE%\.ncert_highlighter_config.json`
- **What Gets Sent Online:**
  - **Nothing** is sent online during manual reading, highlighting, Text Box editing, or PDF export.
  - **Only** the text of the pages you choose is sent to Google's Gemini API when you click **Auto-Highlight**.
  - The app checks GitHub Releases (`aarush230908-lgtm/chroma-ncert`) for newer app versions if auto-update check is enabled.

## 4. Installation & Self-Update Rules
- **Download Only from Official Releases:** Only install Chroma NCERT from the official release page:
  - https://github.com/aarush230908-lgtm/chroma-ncert/releases
- **Install in User Folder:** Use the default install location (`%LocalAppData%\ChromaNCERT`) so automatic updates can replace the app cleanly without Windows permission errors.
- **Do Not Interrupt Updates:** When updating and restarting, wait a few seconds for the app to reopen automatically. Your saved books and API keys are preserved across all updates.

## 5. Quick Controls & Shortcuts
- **Highlight Colours:** Keys `1`–`9`, `0`, `L`, `M`, `A`, `S` (plus any custom shortcut keys you assign).
- **Save in App:** `Ctrl + S` (auto-save also runs automatically after edits).
- **Undo / Redo:** `Ctrl + Z` / `Ctrl + Y` (or `Ctrl + Shift + Z`).
- **Move AI Flowcharts:** Drag any flowchart/mnemonic card to reposition it on the page; click in **Eraser** mode to remove it.
- **Text Boxes:** Switch to **Text Box** mode, click or drag anywhere on a page, and start typing.
