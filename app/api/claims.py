"""
Claims API routes — submission, status polling, bulk ingest.
"""
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from typing import Optional
import uuid

from app.db.database import get_db
from app.models.claim import Claim, ClaimStatus
from app.tasks.claims_tasks import process_claim, bulk_ingest

router = APIRouter()


class ClaimSubmitRequest(BaseModel):
    idempotency_key: str   = Field(..., max_length=128)
    patient_id:      str   = Field(..., max_length=64)
    provider_id:     str   = Field(..., max_length=64)
    payer_id:        str   = Field(..., max_length=64)
    diagnosis_codes: Optional[str] = Field(None, description="Comma-separated ICD-10 codes")
    procedure_codes: Optional[str] = Field(None, description="Comma-separated CPT codes")
    raw_amount:      float = Field(..., gt=0)
    currency:        str   = Field("USD", min_length=3, max_length=3)
    claim_date:      Optional[str] = None


class BulkIngestRequest(BaseModel):
    claims: list[ClaimSubmitRequest] = Field(..., min_length=1, max_length=1000)


@router.post("/submit", status_code=202)
def submit_claim(req: ClaimSubmitRequest, db: Session = Depends(get_db)):
    """Submit a single claim for async processing. Idempotent."""
    existing = db.query(Claim).filter(Claim.idempotency_key == req.idempotency_key).first()
    if existing:
        return {"claim_id": str(existing.id), "status": existing.status.value, "idempotent": True}

    claim = Claim(
        id=uuid.uuid4(),
        idempotency_key=req.idempotency_key,
        patient_id=req.patient_id,
        provider_id=req.provider_id,
        payer_id=req.payer_id,
        diagnosis_codes=req.diagnosis_codes,
        procedure_codes=req.procedure_codes,
        raw_amount=req.raw_amount,
        currency=req.currency,
        claim_date=req.claim_date,
        status=ClaimStatus.RECEIVED,
    )
    db.add(claim)
    db.commit()

    task = process_claim.apply_async(args=[str(claim.id)], queue="claims")
    claim.celery_task_id = task.id
    db.commit()

    return {"claim_id": str(claim.id), "task_id": task.id, "status": ClaimStatus.RECEIVED.value}


@router.get("/{claim_id}")
def get_claim(claim_id: str, db: Session = Depends(get_db)):
    """Get claim status and classification result."""
    claim = db.query(Claim).filter(Claim.id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    return {
        "claim_id": str(claim.id),
        "status": claim.status.value,
        "claim_type": claim.claim_type.value if claim.claim_type else None,
        "llm_confidence": claim.llm_confidence,
        "adjudication_queue": claim.adjudication_queue,
        "approved_amount": claim.approved_amount,
        "denial_reason": claim.denial_reason,
        "retry_count": claim.retry_count,
        "created_at": claim.created_at.isoformat() if claim.created_at else None,
        "updated_at": claim.updated_at.isoformat() if claim.updated_at else None,
    }


@router.post("/bulk", status_code=202)
def bulk_submit(req: BulkIngestRequest, db: Session = Depends(get_db)):
    """Bulk claim submission — up to 1000 claims per request."""
    claim_ids = []
    for r in req.claims:
        existing = db.query(Claim).filter(Claim.idempotency_key == r.idempotency_key).first()
        if existing:
            claim_ids.append(str(existing.id))
            continue
        claim = Claim(id=uuid.uuid4(), **r.model_dump())
        db.add(claim)
        claim_ids.append(str(claim.id))
    db.commit()

    task = bulk_ingest.apply_async(args=[claim_ids], queue="bulk")
    return {"queued": len(claim_ids), "task_id": task.id}


@router.get("/queue/stats")
def queue_stats(db: Session = Depends(get_db)):
    """Return counts per status for dashboard observability."""
    counts = {}
    for status in ClaimStatus:
        counts[status.value] = db.query(Claim).filter(Claim.status == status).count()
    return {"counts": counts, "total": sum(counts.values())}
