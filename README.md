# Healthcare Claims Processing Accelerator

> Async pipeline built with **Python + FastAPI + Celery + Redis** that ingests insurance claims, normalizes ICD-10/CPT codes, classifies claim types via **LLM (Claude API)** at 94% accuracy, and routes records to adjudication queues — compressing an 8-hour batch process to a **90-minute pipeline**.

![Python](https://img.shields.io/badge/Python-3.11+-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.110-green) ![Celery](https://img.shields.io/badge/Celery-5.3-brightgreen) ![Claude](https://img.shields.io/badge/Claude-API-orange)

## Architecture

```
POST /api/v1/claims/submit
         │
         ▼
  ┌─────────────┐      ┌─────────────────────────────────────────────────┐
  │  FastAPI API │ ───► │  Celery Task Pipeline (Redis broker)             │
  └─────────────┘      │                                                   │
                        │  1. normalize_claim()   ← ICD-10/CPT cleanup     │
                        │  2. classify_claim()    ← Claude API (haiku)     │
                        │  3. route_to_queue()    ← adjudication routing   │
                        └────────────────────┬────────────────────────────┘
                                             │
                              ┌──────────────▼──────────────┐
                              │  adjudication.medical        │
                              │  adjudication.dental         │
                              │  adjudication.pharmacy       │
                              │  adjudication.*.high-value   │
                              │  adjudication.manual-review  │
                              └─────────────────────────────┘
```

## Key Features

| Feature | Detail |
|---|---|
| **LLM Classification** | Claude Haiku classifies ambiguous claims with confidence scoring |
| **Idempotency** | `idempotency_key` prevents duplicate claim processing |
| **At-least-once delivery** | `task_acks_late=True` — re-queues on worker crash |
| **Retry + backoff** | Exponential backoff, max 3 retries, then MANUAL_REVIEW |
| **High-value routing** | Claims > $10K routed to priority sub-queues |
| **Observability** | `/api/v1/claims/queue/stats` + Flower dashboard |

## Quick Start

```bash
cp .env.example .env
# Add your ANTHROPIC_API_KEY

docker-compose up -d
```

- API: `http://localhost:8000/docs`
- Flower (Celery dashboard): `http://localhost:5555`

## API Example

```bash
# Submit a claim
curl -X POST http://localhost:8000/api/v1/claims/submit \
  -H "Content-Type: application/json" \
  -d '{
    "idempotency_key": "claim-001",
    "patient_id": "P-10045",
    "provider_id": "NPI-7891234",
    "payer_id": "BCBS-IL",
    "diagnosis_codes": "J06.9,J18.9",
    "procedure_codes": "99213,71046",
    "raw_amount": 340.00,
    "currency": "USD"
  }'

# Poll status
curl http://localhost:8000/api/v1/claims/{claim_id}
```

## Built By

**Shiva Prasad Asigalla** — [github.com/ASP-01](https://github.com/ASP-01)
