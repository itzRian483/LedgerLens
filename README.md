# LedgerLens

[![CI](https://github.com/itzRian483/LedgerLens/actions/workflows/ci.yml/badge.svg)](https://github.com/itzRian483/LedgerLens/actions/workflows/ci.yml)

LedgerLens is a local payment reconciliation application for importing CSV
transactions, recording expected incoming payments, and comparing the two with
transparent, deterministic rules.

Matching is rule-based. No AI, LLM, or machine-learning functionality is
currently implemented.

## Overview

Reconciling incoming payments usually means comparing what a business expected
to receive with what actually arrived. LedgerLens turns that into a repeatable
workflow:

1. Upload a CSV of actual transactions, validate it, preview it, and confirm the
   import.
2. Record expected incoming payments through a form or a CSV upload.
3. Run reconciliation to group the results into matched payments, amount
   discrepancies, missing expected payments, ambiguous matches, and unmatched
   actual transactions.
4. Review the results in a read-only dashboard or through the API.

The backend owns validation and reconciliation logic. Amounts are stored and
returned as integer cents so money calculations do not depend on floating-point
arithmetic.

## Features

- **CSV transaction import with preview**
  - Validates file type, size, encoding, headers, and row values.
  - Shows validation errors and valid rows before anything is saved.
  - Saves a valid import as one batch and its transactions in a single database
    transaction.
- **Duplicate import detection**
  - Rejects a file whose SHA-256 content hash has already been imported.
  - Detection is based on the uploaded file contents, not the filename.
- **Transaction storage and listing**
  - Stores transactions with source batch information.
  - Lists saved transactions newest first with API pagination and UI
    pagination.
- **Expected payment entry**
  - Add one expected payment through the manual form.
  - Import expected payments from CSV in an all-or-nothing request.
- **Payment reconciliation**
  - Matches expected payments to actual transactions using references first,
    then a conservative fallback rule.
  - Reports matched payments, amount discrepancies, missing expected payments,
    ambiguous matches, and unmatched actual transactions.
- **Read-only reconciliation dashboard**
  - Displays summary counts and detailed result sections.
  - Refreshes after an import or expected payment is saved, and can be refreshed
    manually.

## Screenshots

Screenshots are not included in the repository yet. Planned captures are the CSV
import preview, saved transactions list, expected-payment entry, and the
reconciliation summary and detail sections populated with representative demo
data.

## Technology Stack

### Backend

- Python 3.12
- FastAPI
- SQLAlchemy 2.x
- SQLite
- Pydantic
- Uvicorn
- Standard-library `csv`, `decimal`, and `hashlib` modules for CSV parsing,
  money conversion, and file hashing

The backend requirements currently list Pandas, but no current application code
imports or uses it.

### Frontend

- Vue 3
- TypeScript
- Vite
- Native `fetch` API

### Testing and Quality

- pytest
- Ruff
- `vue-tsc`
- GitHub Actions CI

## Architecture and Project Structure

### Request flow

```text
Browser (Vue 3 single-page UI)
    |
    | fetch("/api/...")
    v
Vite dev server on port 5173
    |
    | /api proxy
    v
FastAPI backend on port 8001
    |
    +-- API routers (request/response handling)
    +-- Pydantic schemas (validation and response models)
    +-- Service layer (CSV parsing, expected-payment validation, reconciliation)
    +-- SQLAlchemy ORM models and sessions
    |
    v
SQLite database
```

The reconciliation service is a pure deterministic function over expected
payments and transactions. The `GET /api/reconciliation` endpoint loads the
current database rows and computes a fresh result on each request; results are
not persisted.

On startup, the backend creates missing database tables with SQLAlchemy
`create_all`. There is no migration system.

### Project tree

```text
LedgerLens/
├── .github/
│   └── workflows/ci.yml
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── imports.py
│   │   │   ├── transactions.py
│   │   │   ├── expected_payments.py
│   │   │   └── reconciliation.py
│   │   ├── schemas/
│   │   │   ├── imports.py
│   │   │   ├── transactions.py
│   │   │   ├── expected_payments.py
│   │   │   └── reconciliation.py
│   │   ├── services/
│   │   │   ├── csv_importer.py
│   │   │   ├── expected_payments.py
│   │   │   └── reconciliation.py
│   │   ├── database.py
│   │   ├── main.py
│   │   └── models.py
│   ├── tests/
│   ├── pyproject.toml
│   ├── requirements.txt
│   └── requirements-dev.txt
├── frontend/
│   ├── src/
│   │   ├── api/
│   │   ├── components/
│   │   │   ├── CsvImportScreen.vue
│   │   │   ├── TransactionListScreen.vue
│   │   │   ├── ExpectedPaymentPanel.vue
│   │   │   └── ReconciliationScreen.vue
│   │   ├── App.vue
│   │   ├── main.ts
│   │   └── style.css
│   ├── package.json
│   └── vite.config.ts
└── README.md
```

### Data model

- **`import_batches`** stores one confirmed CSV import: filename, unique
  SHA-256 file hash, source, row count, total amount in cents, and creation
  time. Each batch owns its transactions.
- **`transactions`** stores an imported actual transaction: batch reference,
  row number, date, description, signed amount in cents, currency, optional
  reference, and creation time. Deleting an import batch cascades to its
  transactions.
- **`expected_payments`** stores an expected incoming payment: expected date,
  description, positive amount in cents, currency, optional reference, and
  creation time.

## Setup and Installation

### Prerequisites

- Python 3.12 (the version used in CI)
- Node.js 22 and npm (Node 22 is used in CI)
- Git
- SQLite is embedded with Python; no separate database server is required

### Backend setup

Windows PowerShell:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

If PowerShell prevents virtual-environment activation, you can run commands
with the environment's executables directly, for example
`.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`.

macOS or Linux:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements-dev.txt
```

### Frontend setup

Run from the `frontend/` directory on any platform:

```bash
cd frontend
npm install
```

For a clean, lockfile-reproducible install such as the one used in CI, use
`npm ci` instead.

### Configuration

The backend reads these optional environment variables:

- `DATABASE_URL` — SQLAlchemy database URL. Default:
  `sqlite:///./ledgerlens.db`. The relative path is resolved from the working
  directory where Uvicorn starts, so start the backend from `backend/` to keep
  the database at `backend/ledgerlens.db`.
- `CORS_ORIGINS` — comma-separated allowed browser origins. Default:
  `http://localhost:5173`.

Environment variables must be set in the shell or process environment; the
project does not load a `.env` file automatically.

On backend startup, missing tables in the configured database are created
automatically.

## Running the Application

Use two terminals: one for the FastAPI backend and one for the Vite frontend.

### Terminal 1: backend

From `backend/` with the virtual environment activated:

```bash
python -m uvicorn app.main:app --reload --port 8001
```

Without activating the environment on Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8001
```

Without activating the environment on macOS or Linux:

```bash
.venv/bin/python -m uvicorn app.main:app --reload --port 8001
```

The backend must listen on port **8001** because the frontend Vite proxy
forwards `/api` requests to `http://127.0.0.1:8001`.

Backend URLs:

- API base: `http://127.0.0.1:8001`
- Health check: `http://127.0.0.1:8001/health`
- Interactive API docs (Swagger UI): `http://127.0.0.1:8001/docs`
- OpenAPI schema: `http://127.0.0.1:8001/openapi.json`

### Terminal 2: frontend

From `frontend/`:

```bash
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` requests to the backend on
port 8001.

If port 5173 is already in use, Vite prints the URL it selected; use that URL.
If the UI reports that it cannot reach an API, confirm the backend is running
on port 8001 and that both terminals are still active.

### A quick walkthrough

1. Under **Upload a CSV file**, choose a transaction CSV and click
   **Preview file**. Preview validation does not write to the database.
2. Fix any reported errors, then click **Confirm import**. A valid import saves
   the batch and its transactions together.
3. Review the imported rows in **Saved transactions**.
4. Under **Record an expected payment**, enter one expected payment and save it,
   or import an expected-payments CSV. The reconciliation dashboard refreshes
   after a successful save or expected-payment import.
5. Review **Payment reconciliation** at the bottom of the page, or click
   **Refresh** to recompute the read-only snapshot.

### Example CSV files

Actual transactions CSV:

```csv
date,description,amount,currency,reference
2026-12-01,Office supplies,-1500.00,BDT,TXN-001
2026-12-02,Client payment,5000.00,BDT,INV-001
```

Expected payments CSV:

```csv
expected_date,description,amount,currency,reference
2026-12-02,Client payment,5000.00,BDT,INV-001
```

### CSV rules and constraints

Transaction CSV imports:

- File must have a `.csv` extension, be UTF-8 encoded (a UTF-8 BOM is
  accepted), and be no larger than 5 MB.
- Required columns: `date` (or the alias `transaction_date`), `description`,
  and `amount`. Optional columns: `currency` and `reference`.
- Dates must use ISO `YYYY-MM-DD` format.
- Amounts must be plain decimal numbers without currency symbols or thousands
  separators, with at most two decimal places. Positive, negative, and zero
  amounts are allowed for actual transactions and are stored as signed integer
  cents.
- Currency, when the column is present, must be `USD` or `BDT` on every row.
  When the column is absent, amounts default to `USD`. Mixed currencies in one
  transaction CSV are rejected.
- Descriptions are limited to 500 characters and references to 255 characters.
- Preview shows up to the first 50 valid rows in the UI. An invalid file cannot
  be confirmed.
- Duplicate detection compares the SHA-256 hash of the entire file content with
  previously confirmed imports.

Expected-payments CSV imports:

- Required columns: `expected_date`, `description`, and `amount`. Optional
  columns: `currency` and `reference`.
- Same `.csv`, UTF-8, and 5 MB file limits.
- Expected dates use `YYYY-MM-DD`; expected amounts must be greater than zero
  with at most two decimal places.
- Supported currencies are `USD` and `BDT`. When the currency column is absent,
  it defaults to `USD`; when present, every row needs a value.
- Description and reference length limits are 500 and 255 characters.
- The whole file is validated before saving. If any row or file check fails,
  the request returns a validation error and nothing is imported.
- The UI imports expected-payments CSV directly without a preview or
  confirmation step.

## Testing and Linting

### Backend

With the backend virtual environment activated, run from `backend/`:

```bash
python -m pytest
python -m ruff check .
```

Direct commands without activation:

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
```

macOS or Linux:

```bash
.venv/bin/python -m pytest
.venv/bin/python -m ruff check .
```

The backend test suite covers CSV parsing and validation, import APIs, duplicate
detection, transaction listing, expected-payment APIs and CSV import, database
constraints, reconciliation rules, and the read-only reconciliation API.

### Frontend

From `frontend/`:

```bash
npm run typecheck
npm run build
```

The production build writes static assets to `frontend/dist`. The backend does
not serve those assets, and the Vite development proxy is not included in the
build; production hosting requires serving `frontend/dist` and routing `/api`
requests to the backend.

There is currently no automated frontend unit or end-to-end test suite. CI
checks frontend type safety and the production build.

### Continuous Integration

`.github/workflows/ci.yml` runs on pushes and pull requests targeting `main`:

- Backend: installs `requirements-dev.txt`, runs `ruff check .`, and runs
  `pytest -v` on Python 3.12.
- Frontend: installs with `npm ci`, runs `npm run typecheck`, and runs
  `npm run build` on Node 22.

## API Overview

Interactive documentation is available at `http://127.0.0.1:8001/docs` while
the backend is running.

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Return service status and version. |
| `POST` | `/api/imports/preview` | Validate an uploaded transaction CSV and return preview rows and errors without database writes. Multipart field: `file`. |
| `POST` | `/api/imports/confirm` | Revalidate and atomically save a transaction CSV as an import batch and transactions. Returns `201`; `422` for validation errors; `409` for an already-imported file hash. Multipart field: `file`. |
| `GET` | `/api/transactions` | List saved transactions newest first. Query parameters: `limit` (1–100, default 50) and `offset` (default 0). |
| `GET` | `/api/expected-payments` | List expected payments newest first. Query parameters: `limit` (1–100, default 50) and `offset` (default 0). |
| `POST` | `/api/expected-payments` | Validate and save one expected payment. Returns `201` on success and `422` on validation errors. |
| `POST` | `/api/expected-payments/import` | Validate an expected-payments CSV and atomically save all rows or none. Returns `201` on success and `422` on validation errors. Multipart field: `file`. |
| `GET` | `/api/reconciliation` | Compute and return the current read-only reconciliation result and summary. |

### Manual expected-payment request example

`POST /api/expected-payments` accepts JSON. The `amount` field is a decimal
string, not a JSON number:

```json
{
  "expected_date": "2026-12-15",
  "description": "December client payment",
  "amount": "5000.50",
  "currency": "BDT",
  "reference": "CLIENT-DEC-001"
}
```

`reference` may be `null` or omitted. Supported currencies are `USD` and `BDT`.

### Reconciliation response sections

`GET /api/reconciliation` returns:

- `summary` — counts for expected payments evaluated, matched, amount
  discrepancies, missing expected payments, ambiguous matches, and unmatched
  transactions.
- `matched` — uniquely matched expected/actual pairs with their match method.
- `amount_discrepancies` — reference-linked pairs whose amounts differ.
- `missing` — expected payments with no matching actual transaction.
- `ambiguous` — expected payments that could not be matched to exactly one
  actual transaction, with candidate transactions and a reason.
- `unmatched_transactions` — actual transactions not assigned to any expected
  payment.

## Reconciliation Rules

Matching is deterministic and runs in two global passes over positive amounts.
Only expected payments and actual transactions with amounts greater than zero
participate in matching. Negative and zero actual transactions are never
matched and remain available for review as unmatched transactions.

### Pass 1: reference matching

1. References are compared after trimming whitespace and ignoring letter case.
   Blank references are treated as absent.
2. An expected payment with a non-empty reference looks for positive actual
   transactions with the same currency and the same normalized reference.
3. If an expected payment has multiple candidate transactions, or a candidate
   transaction is claimed by multiple expected payments, all competing expected
   payments are classified as **ambiguous**. Ambiguous items are never counted
   as matched.
4. If there is exactly one candidate:
   - Equal amounts produce a **matched** result with method `reference`.
   - Different amounts produce an **amount discrepancy**. The difference is
     calculated as `actual amount - expected amount`: positive means the
     actual payment was higher, negative means it was lower.
5. Actual transactions involved in any reference claim are reserved and cannot
   be reused by fallback matching, even if the reference claim was ambiguous.

### Pass 2: fallback matching

Unresolved expected payments are checked against positive actual transactions
that were not reserved in the reference pass. A transaction is a fallback
candidate when:

- The currencies match.
- The amounts match exactly.
- The transaction date is within 7 days of the expected date, inclusive.
- At least one side has no reference. If both sides have non-empty references,
  they are not fallback candidates.

If a unique candidate exists, the pair is **matched** with method `fallback`.
If an expected payment has multiple fallback candidates, or one transaction is
claimed by multiple expected payments, the affected expected payments are
classified as **ambiguous**.

### Remaining items

- Expected payments with no matching candidate are reported as **missing**.
- Actual transactions not assigned to a matched pair or an amount discrepancy
  are reported as **unmatched**. This includes negative, zero, and
  ambiguous-only transactions.

Results are sorted deterministically. The endpoint does not write match results
back to the database.

## Current Limitations and Future Improvements

### Current limitations

- Reconciliation is deterministic and rule-based; no AI/LLM or machine-learning
  functionality is implemented.
- SQLite is the only configured database, and schema creation uses
  `Base.metadata.create_all` rather than migrations.
- The application is designed as a local single-user tool. There is no
  authentication, authorization, user model, or audit trail.
- There are no edit or delete flows for transactions or expected payments, and
  no endpoint to delete or roll back an import batch.
- There is no UI or API workflow for manually resolving ambiguous or unmatched
  items; source data or the database must be corrected outside the current
  application.
- Expected payments can be created and listed through the API and included in
  reconciliation, but the UI has no dedicated expected-payments list screen.
- Duplicate import detection is whole-file SHA-256 matching only. It does not
  perform row-level or semantic duplicate detection, so a modified copy of the
  same transactions can be imported again.
- Only `USD` and `BDT` are supported. A single transaction CSV cannot mix
  currencies.
- Expected-payments CSV upload has no preview/confirmation step.
- The frontend is a single scrolling page with no client-side routing, and it
  has no automated unit or end-to-end tests.
- Production deployment is not configured. The Vite `/api` proxy is for local
  development only; serving the built frontend requires a reverse proxy or
  equivalent `/api` routing.
- Pandas is listed in `backend/requirements.txt` but is not used by the current
  code.
- No license file is currently included in the repository.

### Possible future improvements

- Add database migrations for schema changes.
- Add authentication and multi-user support.
- Add edit/delete and import-batch management flows.
- Add a manual reconciliation resolution workflow for ambiguous and unmatched
  items.
- Add frontend unit and end-to-end tests.
- Add row-level or semantic duplicate detection.
- Add more supported currencies and multi-currency import support.
- Add production deployment configuration with a reverse proxy for `/api`.
