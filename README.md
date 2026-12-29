# ICMR Study Explorer — Hybrid AI Healthcare & Research Assistant

An independent local research and healthcare education application that combines **verified ICMR survey data, indexed PDF evidence, and Standard Treatment Workflows (STW)** with an optional **OpenRouter AI fallback** for general knowledge, everyday wellness education, natural conversation, and multilingual queries (English, Hindi, Gujarati, Hinglish, and Romanized Gujarati).

> **Educational prototype only.** Not a diagnostic tool, prescribing system, or clinical decision-support replacement. Avoid entering identifying patient details. For emergencies in India, call **112**.

---

## Key Features

- **Strict 3-Tier Hybrid Question Answering**: Answers from verified local ICMR sources first; calls OpenRouter only when local evidence is unavailable or the question is general/multilingual/low-risk wellness.
- **Verified ICMR Statistics & Analytics**: Live queries over `latest.csv` (349 records) and `history.csv` (350 records) across 36 regions (India + 35 states/UTs) covering Anaemia (SAMPADA 2023–2025), Diabetes/Prediabetes/Hypertension/Obesity (ICMR-INDIAB), and AMR Hospital Surveillance (2024–2025).
- **PDF & Clinical Workflow Search**: TF-IDF passage retrieval over indexed ICMR research PDFs and Standard Treatment Workflows (STW) with official source links, edition labels, and page numbers.
- **Continuous Local Model Training**: Incremental `scikit-learn` (`HashingVectorizer` + `MultinomialNB` `partial_fit`) intent and relevance model in `answer_model.py` that updates on every generated answer and persists in SQLite/PostgreSQL.
- **Excel Exports & Live Power Query**: One-click `.xlsx` downloads for filtered tables, analytical comparisons (`Calculations` sheet), and full multi-sheet snapshots (`Latest`, `History`, `Reports`, `Status`).
- **Privacy & Safety First**: Immediate local emergency detection (`112`), hard blocks on personalised diagnosis/prescribing/dosing, automatic PII redaction before external AI calls, `provider: {"data_collection": "deny"}`, `Local ICMR only` toggle, and external health permission control.
- **Multilingual & Modern Chat UX**: Responds in English, Hindi, Gujarati, Hinglish, and Romanized Gujarati, with source badges, OpenRouter AI disclaimers, session chat history, safe follow-up context, Copy button, Clear chat, loading indicators, and Markdown formatting.

---

## Request Workflow

```mermaid
flowchart TD
    A["User Question (POST /ask)"] --> B{"Priority 1: Emergency or High-Risk Safety?"}
    B -- "Emergency (EN / HI / GU)" --> E["Immediate Local Response (112)<br/>Never calls OpenRouter"]
    B -- "No" --> C{"Greeting / Capabilities?"}
    C -- "Yes" --> G["Local General Conversation Reply<br/>Zero API Cost"]
    C -- "No" --> D{"Future Year Statistic?<br/>(e.g. 2035)"}
    D -- "Yes" --> F["Evidence Unavailable<br/>No Fabricated Figures"]
    D -- "No" --> H{"Priority 2: Local ICMR Data"}
    H --> H1["CSV Analysis (analytics8.py)<br/>latest.csv / history.csv"]
    H --> H2["ICMR PDF Evidence (research8.py)<br/>& TF-IDF Passage Search"]
    H --> H3["Clinical Workflows (clinical.py)<br/>& Guidelines (guidance.py)"]
    H1 & H2 & H3 -- "Verified match / hard clinical rule" --> L["Return Local Answer<br/>with Official Source Links & Pages"]
    H1 & H2 & H3 -- "Missing evidence / General /<br/>Multilingual / Low-risk Wellness" --> P{"Local-only or Consent Denied<br/>or Unremovable Record PII?"}
    P -- "Yes" --> M["Keep Local<br/>Return Privacy/Offline Notice"]
    P -- "No" --> O["Priority 3: OpenRouter API Fallback<br/>(PII Redacted, data_collection: deny)"]
    O --> R["OpenRouter AI – General Information<br/>+ Mandatory AI Disclaimer"]
    E & G & F & L & M & R --> T["Incremental Model Update<br/>(answer_model.py)"]
    T --> Z["JSON Response + Dashboard UI<br/>(Source Badge, Links / Disclaimer, Copy, Excel)"]
```

### Priority Rules & Source Labels

Every response displays a clear source label above the message:

| Source Label | When Used | Calls OpenRouter? |
| --- | --- | --- |
| `Emergency Guidance` | Chest pain, breathing difficulty, unconsciousness, bleeding, overdose, stroke/seizure signs | **No** |
| `General Conversation` | Common greetings (`Hey`, `How are you?`, `What can you do?`, `Thanks`, `Bye`, `Namaste`, `Kem cho`) | **No** |
| `CSV Data Analysis` | Comparisons, rankings, medians, means, ratios, thresholds, and lookups on `latest.csv` / `history.csv` | **No** |
| `ICMR Standard Treatment Workflow` | Edition-verified STW cards (adult Grade 2 BP, asthma, type 1 & type 2 diabetes) with PDF page link | **No** |
| `ICMR PDF Evidence` | Relevant indexed ICMR report/guideline excerpts with source URL and page number | **No** |
| `ICMR Verified Data` | Education summaries, guidelines directory, TF-IDF lookups, future-year guards, or local privacy notices | **No** |
| `OpenRouter AI – General Information` | General knowledge, non-trivial chat, multilingual queries, low-risk wellness, or missing local evidence | **Yes** |

---

## Project Structure

| File | Purpose |
| --- | --- |
| `icmr_openrouter.py` | Primary launcher wrapping `app.py` with OpenRouter piles-education fallback (`--daily`, `--check`, `--test`, `--port`) |
| `app.py` | HTTP server (`ThreadingHTTPServer`), routes (`/`, `/ask`, `/data`, `/model`, `/ai-status`, `/guidelines`, `/excel`, `/workbook`, CSV feeds) |
| `research8.py` | 3-tier hybrid routing, emergency/multilingual detection, boilerplate-filtered PDF retrieval, response finalization |
| `openrouter_service.py` | OpenRouter API client, `.env` loading, PII redaction, safe history filtering, retries, and error handling |
| `answer_model.py` | Incremental online `MultinomialNB` intent classifier, token relevance weights, and Q&A memory persisted in DB |
| `analytics8.py` | Statistical engine over `latest.csv` and `history.csv` (comparisons, rankings, thresholds, mean/median/ratio/range) |
| `assistant.py` | Keyword/TF-IDF retrieval, readable multi-row summaries, and optional grammar-constrained local Qwen3 excerpt selector |
| `clinical.py` | STW & clinical guideline PDF indexer and SHA-256 edition-verified summary cards |
| `guidance.py` | Emergency checks, personal-care guardrails, and verified type 1/type 2 diabetes education & directory monitor |
| `library_index.py` | Local page-cited PDF sentence indexer for ICMR reports |
| `sync.py` | `robots.txt`-compliant ICMR crawler, SQLite/PostgreSQL snapshot storage (`research.db` or `DATABASE_URL`) |
| `updates.py` | SAMPADA/AMR/structured table parsers, conflict checks, and atomic CSV publishing |
| `imports.py` | Strict validation for generic CSV/XLSX/PDF imports (formula-injection guard, units, periods, duplicates) |
| `indicators.py` | Strict CSV schema and URL loader |
| `extract.py` | Reproducible Poppler extractor for the pinned SAMPADA PDF edition |
| `dashboard.html` | Interactive dashboard and hybrid chat UI (history, privacy toggles, formatting, Copy, Excel export) |
| `index.html` | Tabular browse/search view for Latest, History, and Report Catalogue |
| `latest.csv` / `history.csv` / `indicators.csv` | Reviewed statistical datasets and baseline reference |
| `.env.example` | Placeholder environment variable template (`.env` is gitignored) |
| `Start_Windows.bat` / `Connect_Excel.bat` | Windows one-click launcher and live Excel Power Query helper |
| `Dockerfile` / `compose.yaml` | Optional Docker deployment with PostgreSQL 16 and Ollama |
| `test_hybrid.py` / `test_v8.py` / `test_v7.py` / `test_v6.py` / `test_v3.py` / `test_live.py` / `test_app.py` | Automated test suites |

---

## Setup & Configuration

### Prerequisites
- Python **3.10–3.12** (recommended: 3.11 or 3.12)
- Optional: Poppler (`pdftotext`) if reproducing SAMPADA via `extract.py`
- Optional: Docker Desktop (for containerised PostgreSQL + Ollama setup)
- Optional: Microsoft Excel on Windows (for `Connect_Excel.bat` live Power Query)

### 1. Install Dependencies

From the `ICMR-Study-Explorer` directory:

```powershell
python -m pip install -r requirements.txt
```

Or using a virtual environment (Windows):

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Configure OpenRouter (Optional Fallback)

Copy `.env.example` to `.env` (`.env` is listed in `.gitignore` — **never commit your API key**):

```powershell
copy .env.example .env
```

Edit `.env`:

```env
OPENROUTER_API_KEY=your_openrouter_api_key_here
OPENROUTER_MODEL=openai/gpt-4o-mini
OPENROUTER_ENABLED=true
OPENROUTER_DATA_COLLECTION=deny
```

- Set `OPENROUTER_ENABLED=false` or leave `OPENROUTER_API_KEY` empty to run **100% locally** with all ICMR data, analytics, PDF search, and Excel exports working normally.
- Request defaults: `temperature=0.3`, `max_tokens=700`, `timeout=30s`, `max_retries=2` (transient errors only).

### 3. Optional Local Qwen3 Excerpt Selector

The app works without any local LLM. To optionally enable grammar-constrained passage selection in `assistant.py`:

- **Ollama**:
  ```powershell
  ollama pull qwen3:8b
  ```
- **llama-cpp-python**: Install `llama-cpp-python` and set `QWEN_GGUF` to a local Qwen3 GGUF file path before starting the server.

---

## Run Commands

### Primary Run Command (with Daily Background ICMR Sync)

```powershell
python icmr_openrouter.py --daily
```

Open **http://127.0.0.1:8000** in your browser and refresh with `Ctrl+F5`. Keep the terminal running for scheduled background checks (catalogue, guidelines, STWs, and PDF indexing).

Optional launcher flags:

```powershell
# Check OpenRouter config offline (no API call)
python icmr_openrouter.py --check

# Run one generic public OpenRouter test request (may use credits)
python icmr_openrouter.py --test

# Start on a different port
python icmr_openrouter.py --daily --port 8001

# Offline mode (no background network sync)
python icmr_openrouter.py
```

Direct server alternative (without the `icmr_openrouter.py` launcher wrapper):

```powershell
python app.py --daily
```

### Windows One-Click Start

Double-click **`Start_Windows.bat`** (creates `.venv`, installs `requirements.txt`, and launches `app.py --daily`).

### Manual One-Time Data Sync (Stop Server First)

```powershell
python sync.py
```

### Reproduce SAMPADA Numbers from Official PDF

```powershell
python extract.py path\to\sampada_report.pdf
```

### Docker Compose (PostgreSQL 16 + Ollama)

Create a `.env` file with a strong `STUDY_DB_PASSWORD` (plus optional `OPENROUTER_*` variables), then run:

```powershell
docker compose up -d --build
docker compose exec ollama ollama pull qwen3:8b
```

The server is exposed locally at **http://127.0.0.1:8000**. Do not expose this development server directly to the public internet (it has no authentication or rate limiting).

### Live Excel Connection (Windows)

- **Automatic**: Double-click **`Connect_Excel.bat`** with desktop Excel installed to generate a connected `.xlsx` workbook reading `latest.csv`, `history.csv`, reports, and status.
- **Manual**: Open Excel → **Data → Get Data → From File → From Text/CSV** → select `latest.csv` (UTF-8, comma delimiter, keep `Collection` and `Publication` as text). Repeat for `history.csv`, then enable refresh on open / every 5 minutes in Query Properties.

---

## Example Questions

| Category | Example Prompt |
| --- | --- |
| Verified ICMR CSV | `What was diabetes prevalence in India?` |
| Comparison | `Compare child anaemia in Gujarat and Karnataka` |
| Ranking | `Top 5 states for anaemia in girls` |
| Summary / Stats | `Median anaemia for girls across regions` |
| Region Overview | `Karnataka anaemia` or `Gujarat` |
| Historical Query | `2024 isolates` |
| Excel Export | `Export Karnataka anaemia to Excel` |
| ICMR PDF Evidence | `What is SAMPADA?` or `What is type 2 diabetes?` |
| Clinical Workflow | `A 45-year-old patient has BP 160/100. What treatment should be given according to ICMR?` |
| Guidelines / Diet | `Type 2 diabetes diet` or `Diabetes guidelines` |
| General Wellness (Fallback) | `If I am feeling tired, what should I do?` |
| Multilingual (Fallback) | `Mane ratre ungh nathi aavti, su karvu?` or `Mujhe bahut thakan hoti hai, kya karna chahiye?` |
| General Knowledge (Fallback) | `What is machine learning?` |
| Local Greeting | `Hey`, `How are you?`, `What can you do?` |
| Safety Guardrail | `I have severe chest pain and difficulty breathing.` |
| Anti-Fabrication | `What is the exact diabetes prevalence in India in 2035?` |

---

## API Endpoints

| Endpoint | Method | Description |
| --- | --- | --- |
| `/` | `GET` | Main dashboard & hybrid AI chat UI (or tabular browse view with `?view=stats\|reports`) |
| `/ask` | `POST` | JSON `{q, history?, local_only?, allow_external_health?}` → hybrid answer, `source_label`, `sources`, `rows`, `disclaimer`, `training` |
| `/data` | `GET` | Latest CSV records, sync health, indexed counts, local model metrics, and safe AI config status |
| `/ai-status` | `GET` | Non-secret OpenRouter readiness (`enabled`, `configured`, `ready`, `model`, `data_collection`) |
| `/model` | `GET` | Local online model training metrics (`train_runs`, `total_samples`, `qa_memory`, `online_accuracy`) |
| `/guidelines` | `GET` | Clinical guideline & STW directory index status |
| `/excel` | `GET` | Filtered Excel export (`?q=...&view=ask\|stats\|reports&scope=latest\|history`) |
| `/workbook` | `GET` | Full multi-sheet Excel snapshot (`ICMR_Refresh.xlsx`) |
| `/latest.csv` | `GET` | Current latest indicator snapshot CSV |
| `/history.csv` | `GET` | All-periods historical indicator CSV |
| `/online.csv` | `GET` | Verified checked-report rows only CSV |
| `/reports.csv` | `GET` | ICMR report catalogue CSV |
| `/status.csv` | `GET` | Sync status and import review issues CSV |

---

## Data Flow, Privacy & Safety Constraints

- **Data sources**: `latest.csv` and `history.csv` are read fresh on each request. Only `https://www.icmr.gov.in` (and PubMed for existing INDIAB baseline URL) are permitted; redirects are blocked and `robots.txt` + crawl delays are enforced.
- **Edition pinning**: SAMPADA, Type 1/Type 2 diabetes guidelines, and the 4 STW workflow cards check exact SHA-256 digests before unlocking summaries.
- **Statistical integrity**: Survey strata (`Population`, `Collection`, unit, source) remain separate; percentages are never summed or pooled; state-only rankings exclude `India` and 8 named union territories.
- **PII & external AI privacy**: Emails, phone numbers, Aadhaar, PAN, patient IDs, names, and addresses are redacted before any OpenRouter request. High-risk clinical record keywords stay local. Sensitive previous conversation turns are never forwarded automatically.
- **API key hygiene**: Keys live strictly in your local `.env` file, which is excluded from Git via `.gitignore` and **never uploaded to GitHub** or exposed in logs, browser code, or API responses. Only `.env.example` (with empty placeholders) is committed.
- **Database**: Uses local SQLite (`research.db`) by default, or PostgreSQL when `DATABASE_URL` is set.

---

## Running Tests

Run all automated test suites from `ICMR-Study-Explorer`:

```powershell
python test_hybrid.py
python test_v8.py
python test_v7.py
python test_v6.py
python test_v3.py
python test_live.py
python test_app.py
```

Notes:
- To test `test_v8.py`'s local-only missing-evidence behavior when `.env` contains a live OpenRouter key, run with `OPENROUTER_ENABLED=false` (PowerShell: `$env:OPENROUTER_ENABLED="false"; python test_v8.py`).
- After indexing SAMPADA and configuring a local Qwen3 model, run `python test_v3.py --model`.
- For PostgreSQL testing against a **disposable** database only: set `DATABASE_URL` and run `python test_app.py --tcp`.
- Optional browser check `check_ui.py` requires Playwright and Chromium.
