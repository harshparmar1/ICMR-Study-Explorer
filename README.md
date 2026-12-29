# Study Explorer 8

## Hybrid AI Assistant (OpenRouter Fallback)
ICMR Study Explorer now runs as a hybrid healthcare education and research assistant with strict priority ordering:
1. **Priority 1 — Emergency & Safety Detection**: Immediate local guidance for emergency signs (112 in India) and clinical safeguards against personalised diagnosis, prescribing, or medication dosing. Never calls external APIs.
2. **Priority 2 — Verified ICMR Data & Local Conversation**: Simple greetings (`Hey`, `How are you?`, `What can you do?`), CSV statistics (`latest.csv`, `history.csv`), Excel exports, indexed PDF passages, Standard Treatment Workflows (STW), and guideline summaries are answered locally with official source links and page numbers. OpenRouter is **not** called for these queries.
3. **Priority 3 — OpenRouter API Fallback**: When local evidence is missing or the user asks general knowledge, conversational, multilingual (English, Hindi, Gujarati, Hinglish, Romanized Gujarati), or low-risk general wellness questions, `openrouter_service.py` calls OpenRouter with PII redaction, provider privacy controls (`data_collection: deny`), and clear AI disclaimers (`OpenRouter AI – General Information`).

### OpenRouter Setup
1. Copy `.env.example` to `.env` (`.env` is gitignored — never commit API keys):
   ```
   copy .env.example .env
   ```
2. Add your API key and desired model in `.env`:
   ```env
   OPENROUTER_API_KEY=your_openrouter_api_key_here
   OPENROUTER_MODEL=openai/gpt-4o-mini
   OPENROUTER_ENABLED=true
   OPENROUTER_DATA_COLLECTION=deny
   ```
3. Install dependencies and start the server:
   ```
   python -m pip install -r requirements.txt
   python app.py --daily
   ```
4. Check `GET /ai-status` to confirm configuration without exposing secrets. Use the **Local ICMR only** checkbox in the dashboard to disable external AI at any time.

### Running Hybrid Tests
```
python test_hybrid.py
```

## V8 question answering
Start with START_HERE.txt. The V8 notes supersede earlier implementation notes below.

The statistics path loads latest.csv for each request and history.csv for historical, trend or year queries. analytics8.py discovers indicator and region names from those rows. It handles English comparison, ranking, threshold, arithmetic mean, median, ratio and range patterns. Percentages stay separate by group and collection period. State-only rankings omit the national row and named union territories. Mean values are unweighted regional summaries. Small differences are descriptive and do not establish statistical significance. Historical changes require comparable rows. Mixed, missing or ambiguous filters may need a more precise question. Check the rows shown before using any result. Excel recomputes at download time, so a source update may change an answer.

research8.py ranks descriptive passages from indexed ICMR PDFs and reports. It shows excerpts with page links, directory suggestions or an evidence gap. This path runs locally without an LLM. The clinical directory starts with 17 indexed PDFs out of 313 links. It adds supported documents in the background and keeps a separate snapshot under clinical8. Selected SAMPADA text is bundled for offline use. Workflow management summaries remain restricted to reviewed versions. No document excerpt establishes a personal diagnosis or treatment. Avoid entering private health details.

Coverage depends on publication schedules, document layout, English keywords and text extraction. The app cannot answer every question, validate clinical decisions or access real-time patient data. A directory entry does not guarantee readable evidence. Check the source edition, population and collection dates. Use test_v8.py to verify HTTP responses, Excel, changed CSV inputs and an unseen synthetic PDF. Test fixtures are separate from the app's data.

## V7 clinical case search

See START_HERE.txt. The case-study route uses local TF-IDF page retrieval and constrained templates, independent of the optional Qwen research passage selector. It works without model downloads. See clinical.py and test_v7.py. No chat messages go to ICMR during indexing.

The initial index covers seven PDFs from a directory of 313 unique links across the guideline and standard workflow tables. It stores page word sets and document fingerprints. The dashboard shows coverage. In --daily mode, the clinical worker checks the workflow table daily and merges the guideline directory. It processes up to eight files each hourly cycle, prioritizing new links and daily verification of supported workflows. Other indexed files are revisited after seven days. First-party text PDFs only, up to 30 MB and the first 200 pages, with bounded extraction per page. Scans without text need OCR and are skipped. The worker stores its current index in the configured snapshot database. No clinical documents are added to latest.csv.

Four source-bound summaries cover adult hypertension, asthma and types 1 and 2 diabetes. A matching page, edition fingerprint and evidence terms are required. The BP range explanation covers adult Grade 2 examples only. This is rule-based English case recognition with limited vocabulary. It cannot reason through arbitrary or complex cases. Other indexed topics may return relevant references only. Page relevance does not establish support for treatment. Publication dates without verified metadata are marked unverified. Source changes require review of the page, edition, digest and wording in CARDS. The clinical worker suppresses these four summaries after 48 hours without document verification or a failed workflow catalogue refresh. Earlier V6 education routes have their own cache rules below.

Independent educational prototype. No clinical validation. Keep it local and avoid entering identifying patient information. Excel exports are for research statistics. Run python test_v7.py for offline case, withdrawal and simulated indexing tests.
Read START_HERE.txt for live Excel setup, data sources and refresh timing.
Independent local research tool. Run from the extracted folder with Python 3.11 or 3.12.

    python -m pip install -r requirements.txt
    python app.py --daily

Open http://127.0.0.1:8000 and try "Karnataka anaemia", "India diabetes", or "tertiary care". Switch to Reports for cancer or cardiovascular research. Download Excel exports the filtered tab. Omit --daily for offline operation. Keep the computer awake and the program running for scheduled checks. No hosted service is included.

## CSV data flow

Current dashboard, numeric answers and Excel exports read latest.csv on each request. The Power Query helper connects directly to latest.csv and history.csv. Postgres or SQLite retains the report catalogue, PDF search index and sync status. indicators.csv is a baseline reference only. The historical view includes current records. The newest collection end year wins per region, indicator and group. AMR annual totals are kept apart from the newest care-level breakdown.

Use START_HERE.txt for instructions. Edits to collection periods must use YYYY or YYYY–YYYY. Avoid manual changes while syncing.

## What the numbers mean
- SAMPADA, ICMR-NIN, published 2026. PDF pages 15–18 contain 9 anaemia point estimates for India and 35 state/UT entries for 2023–2025. NPNL means non-pregnant and non-lactating. Groups overlap. See the original for confidence intervals and sampling details. To reproduce from the linked first report with Poppler installed, run python extract.py path/to/report.pdf. Only the checked edition is accepted.
- ICMR AMR surveillance 2025, PDF page 9. Four network counts, not infection prevalence or unique patients.
- ICMR-INDIAB 17, published 7 June 2023. Five national estimates for adults 20+ from 2008–2020. The link points to the ICMR study abstract on PubMed. Phase I adds 16 historical regional estimates from 2008–2010. These overlap the national study. Do not use them as independent trend points.
- Dates labelled Unverified have no confirmed publication date in this build. Direct sources accompany each result. The app provides aggregate research information only.

## Storage and refresh

Run python app.py --daily for daily checks, or python sync.py once while the server is stopped. Only use authorised public reports. The catalogue is https://www.icmr.gov.in/reports. The built-in parsers handle the recognised SAMPADA and annual AMR summaries. Linked CSV and XLSX data, plus new or renamed PDFs, are checked for labelled tables. A new PDF needs a distinct link or changed catalogue title for generic import. Previously discovered generic sources are tracked for later checks.

Required generic columns are Region, Indicator, Population, Value, Unit and Collection. State, Metric, Group and Year are accepted aliases. Optional fields include Publication, Source, URL and Origin. The importer records the actual linked document and sheet or page. Only percentages (0–100) and nonnegative whole counts are supported. Conflicts, ambiguous columns, unsupported units and failed parses are logged in /status.csv. Validation checks structure and ranges, not scientific accuracy. No OCR. Generic PDFs are limited to the first 20 pages, downloads to 15 MB. Generic table import is not guaranteed for arbitrary report layouts. No patient-level datasets are needed.

The sync stages both files, then replaces history first and latest last. Keep CSVs unlocked. On a write failure check status and retry after closing the locked file. Back up both CSV files regularly. For PostgreSQL set DATABASE_URL to a dedicated database connection URI. A Docker deployment needs persistent storage for both CSVs across container replacement. The Windows Excel helper targets the native Windows setup.

## Tests
Run python test_live.py for isolated CSV integration tests. Run python test_app.py for disposable SQLite tests and to generate ICMR_Explorer.xlsx from bundled data. For PostgreSQL use python test_app.py --tcp with DATABASE_URL set to a disposable test database only. The test writes sample snapshots.

## Dashboard and local model
On Windows double-click Start_Windows.bat with Python installed. The first start installs packages. Open http://127.0.0.1:8000 after the terminal shows the address. Let the initial PDF check finish and refresh the page to see the indexed count. The ZIP includes the catalogue and indicators. It excludes report texts, model weights and passwords.

Try “Export Karnataka anaemia to Excel” for nine rows. Numeric queries use English keywords and direct record lookups. “Latest” selects the most recent collection end year among matched records only. The dashboard and table exports work without a language model.

Ask “What is SAMPADA?” after the first PDF is indexed. For passage questions, the app searches ICMR PDF text using TF-IDF. Qwen3 can choose an excerpt from up to five candidates. The answer is the actual excerpt with its source page. No free-form medical text or model-generated numbers are displayed. Without Qwen the top text match is labelled explicitly. Check every excerpt for context. No chat memory, diagnosis, or automatic validation of new findings.

For local Ollama, start Ollama and run:

    ollama pull qwen3:8b

Alternatively install llama-cpp-python and point QWEN_GGUF at a local Qwen3 GGUF file before starting Python. Tested with Qwen3-0.6B-Q8_0.gguf from https://huggingface.co/Qwen/Qwen3-0.6B-GGUF and llama-cpp-python 0.3.38. No model is trained by this project.

By default each sync tries three PDF links from the official catalogue, rotating oldest attempts first. Set PDF_BATCH to adjust the batch size. Limits per file are 15 MB, 120 pages and 1,500 sentences. Scans, short fragments and long tables may be omitted. Passage indexing is separate from the numerical review queue. Run python test_v3.py for API and Excel tests. After indexing SAMPADA and setting up a model, run python test_v3.py --model. Optional check_ui.py needs Playwright and Chromium.

## Local Docker option
Create a .env file with STUDY_DB_PASSWORD set to a long random alphanumeric password. Run:

    docker compose up -d --build
    docker compose exec ollama ollama pull qwen3:8b

This configuration uses PostgreSQL and keeps the app on the local machine. Do not expose this development server to the public internet. It lacks user authentication, rate limits and production process management. Questions used for downloads appear in local HTTP logs. Keep personal details out of searches.

## V6 health information
With --daily, the background monitor checks https://www.icmr.gov.in/guidelines at startup on first use and approximately daily thereafter. The dashboard reads /guidelines every minute. Online checks during packaging found 124 distinct first-party PDF links in table rows. Directory entries include technical and research documents. Search by topic plus "guidelines". Directory search returns up to six links. Only selected diabetes education topics have summaries. They are fixed paraphrases with page links, separate from the research retrieval model, statistics and spreadsheet exports.

The monitor compares both cited documents against the SHA-256 values in guidance.py. Missing, unreadable or changed PDFs pause affected summaries on a successful directory check. A directory outage retains the last snapshot with a cached label. A new edition at a separate URL may coexist with the old one. The monitor cannot establish clinical currency. Before changing PINS, review the relevant edition, update the wording, URL, pages and tests and regenerate guides.json. Obtain clinical review before patient-facing use.

English keyword checks can miss emergencies and flag benign questions. Never rely on this prototype for triage. Research extracts can include technical clinical content. Emergency contact reference https://112.gov.in/. No clinician validation or model accuracy estimate is included.
