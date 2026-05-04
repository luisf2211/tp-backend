# Billing Validation API

An AI-powered backend system that validates billing data against contracts and timesheets, detects discrepancies, and uses GPT-4o-mini to explain issues and suggest corrective actions.

---

## Architecture

```
tp/
├── app/
│   ├── __init__.py                   # Flask application factory
│   ├── config/
│   │   └── settings.py               # Centralised config from env vars
│   ├── features/
│   │   └── billing_validation/
│   │       ├── controller.py         # HTTP layer — Flask Blueprint + Swagger
│   │       ├── service.py            # Orchestration layer
│   │       ├── validator.py          # Deterministic validation logic
│   │       └── ai_service.py         # OpenAI integration (explanations only)
│   └── shared/
│       ├── models.py                 # Pydantic data models
│       └── exceptions.py             # Domain exceptions
├── client_rules/
│   ├── default.json                  # Default validation thresholds
│   ├── acme_corp.json                # ACME Corp overrides
│   └── startup_x.json               # Startup X overrides
├── data/                             # Sample CSV files
├── run.py                            # Development entry point
├── Dockerfile                        # Multi-stage production image
├── docker-compose.yml
└── requirements.txt
```

### Layer responsibilities

| Layer | File | Responsibility |
|---|---|---|
| Controller | `controller.py` | Parse HTTP request, call service, return JSON |
| Service | `service.py` | Load rules, parse CSVs, orchestrate validator + AI |
| Validator | `validator.py` | Pure deterministic checks — no AI |
| AI Service | `ai_service.py` | OpenAI call — only explains errors found by validator |
| Models | `shared/models.py` | Typed data contracts (Pydantic) |
| Config | `config/settings.py` | Single source of truth for environment variables |

### AI boundary

The AI is strictly a **post-processing explanation layer**:

```
CSV files → Validator (deterministic) → [ERROR] → AI Service (explain only) → Response
                                       → [OK]   ──────────────────────────→ Response
```

The AI **never** decides whether something is an error.

---

## CSV Format

### billing.csv

| Column | Type | Description |
|---|---|---|
| `employee_id` | string | Unique employee identifier |
| `employee_name` | string | Display name |
| `project_id` | string | Project code |
| `hours_billed` | float | Hours charged to client |
| `billed_rate` | float | Hourly rate charged |

### contracts.csv

| Column | Type | Description |
|---|---|---|
| `employee_id` | string | Matches billing |
| `project_id` | string | Matches billing |
| `contract_rate` | float | Agreed hourly rate |
| `max_hours` | float | Maximum billable hours |

### timesheet.csv

| Column | Type | Description |
|---|---|---|
| `employee_id` | string | Matches billing |
| `project_id` | string | Matches billing |
| `hours_worked` | float | Actual hours logged |

---

## Validation Rules

| Issue | Condition |
|---|---|
| `OVERBILLING` | `hours_billed > max_hours × (1 + overbilling_tolerance)` |
| `RATE_MISMATCH` | `|billed_rate − contract_rate| / contract_rate > rate_tolerance_pct` |
| `HOURS_MISMATCH` | `|hours_billed − hours_worked| > hours_tolerance` |
| `MISSING_CONTRACT` | No matching row in contracts CSV |
| `MISSING_TIMESHEET` | No matching row in timesheet CSV |
| `VALID` | All checks passed |

---

## Multi-Client Support

Add a JSON file to `client_rules/<client_id>.json` to customise thresholds per client — **no code changes required**.

```json
{
  "rate_tolerance_pct": 0.05,
  "hours_tolerance": 2.0,
  "overbilling_tolerance": 0.0
}
```

Pass `?client_id=acme_corp` in the query string to apply that client's rules.  
If the file is not found, the system falls back to `default.json`.

---

## Setup

### Prerequisites

- Python 3.12+
- An OpenAI API key

### Local (development)

```bash
# 1. Clone and enter the project
cd tp

# 2. Create a virtual environment
python -m venv .venv
source .venv/bin/activate       # Windows: .venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env and set OPENAI_API_KEY

# 5. Run
python run.py
```

The server starts on http://localhost:5000.  
Swagger UI is available at http://localhost:5000/docs/.

### Docker (production)

```bash
# 1. Build and start
cp .env.example .env   # set OPENAI_API_KEY
docker compose up --build -d

# 2. Check health
curl http://localhost:5000/health

# 3. Stop
docker compose down
```

---

## API Reference

### Health check

```
GET /health
```

```json
{"status": "ok", "version": "1.0.0"}
```

### Validate billing

```
POST /billing/validate
Content-Type: multipart/form-data

Query params:
  client_id  (optional, default: "default")

Form fields:
  billing    — CSV file
  contracts  — CSV file
  timesheet  — CSV file
```

#### Example curl

```bash
curl -X POST "http://localhost:5000/billing/validate?client_id=default" \
  -F "billing=@data/billing.csv" \
  -F "contracts=@data/contracts.csv" \
  -F "timesheet=@data/timesheet.csv"
```

#### Example curl with ACME Corp rules

```bash
curl -X POST "http://localhost:5000/billing/validate?client_id=acme_corp" \
  -F "billing=@data/billing.csv" \
  -F "contracts=@data/contracts.csv" \
  -F "timesheet=@data/timesheet.csv"
```

#### Response (200 OK)

```json
{
  "client_id": "default",
  "total_records": 7,
  "total_errors": 4,
  "error_rate": 0.5714,
  "results": [
    {
      "employee": "Alice Johnson",
      "project": "PROJ-A",
      "issue": "VALID",
      "status": "OK",
      "details": "All checks passed.",
      "ai_explanation": null,
      "ai_suggestion": null
    },
    {
      "employee": "Bob Smith",
      "project": "PROJ-A",
      "issue": "RATE_MISMATCH",
      "status": "ERROR",
      "details": "Billed rate $85.00/h differs from contract rate $80.00/h by 6.2% (tolerance 0.0%).",
      "ai_explanation": "Bob Smith has been billed at a rate exceeding the agreed contract terms for PROJ-A, indicating either a data entry error or an unauthorised rate adjustment.",
      "ai_suggestion": "Revert the billed rate to $80.00/h and reissue the invoice, or obtain written approval for the amended rate before resubmission."
    }
  ]
}
```

#### Error responses

| Status | Cause |
|---|---|
| 400 | A required CSV file is missing from the request |
| 422 | A CSV cannot be parsed or is missing required columns |
| 500 | Unexpected internal server error |

---

## Swagger UI

Interactive documentation is available at:

```
http://localhost:5000/docs/
```

You can upload files and test the endpoint directly from the browser.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `OPENAI_API_KEY` | — | OpenAI secret key (required for AI explanations) |
| `OPENAI_MODEL` | `gpt-4o-mini` | Chat completion model |
| `OPENAI_MAX_TOKENS` | `300` | Max tokens per AI response |
| `OPENAI_TEMPERATURE` | `0.3` | Sampling temperature |
| `FLASK_DEBUG` | `false` | Enable Flask debug mode |
| `SECRET_KEY` | `change-me` | Flask secret key |
| `CLIENT_RULES_DIR` | `client_rules` | Directory with client JSON rule files |
| `DEFAULT_CLIENT_ID` | `default` | Fallback client when none is specified |
