"""
Celery async task pipeline for claims processing.
Cuts processing from 8-hour batch jobs to a 90-minute pipeline.
"""
import logging
from datetime import datetime
from celery import Celery
from celery.utils.log import get_task_logger

from app.db.database import SessionLocal
from app.models.claim import Claim, ClaimStatus
from app.services.llm_classifier import classify_claim, should_route_to_manual
from app.services.normalizer import normalize_claim
from app.services.adjudication_router import route_to_adjudication_queue

logger = get_task_logger(__name__)

celery_app = Celery(
    "claims_worker",
    broker="redis://localhost:6379/0",
    backend="redis://localhost:6379/1",
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,             # Acknowledge only after task completes (at-least-once delivery)
    task_reject_on_worker_lost=True, # Re-queue if worker dies mid-task
    worker_prefetch_multiplier=1,    # One task at a time per worker for fairness
    task_routes={
        "app.tasks.claims_tasks.process_claim": {"queue": "claims"},
        "app.tasks.claims_tasks.classify_and_route": {"queue": "classification"},
        "app.tasks.claims_tasks.bulk_ingest": {"queue": "bulk"},
    },
)


def _get_claim(db, claim_id: str) -> Claim:
    claim = db.query(Claim).filter(Claim.id == claim_id).first()
    if not claim:
        raise ValueError(f"Claim not found: {claim_id}")
    return claim


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60, name="app.tasks.claims_tasks.process_claim")
def process_claim(self, claim_id: str):
    """
    Main pipeline task: normalize → classify → route.
    Automatically retries on transient failures with exponential backoff.
    """
    logger.info("Processing claim: %s (attempt %d)", claim_id, self.request.retries + 1)
    db = SessionLocal()
    try:
        claim = _get_claim(db, claim_id)

        # Step 1: Normalize raw claim data
        claim.status = ClaimStatus.NORMALIZING
        db.commit()

        normalized = normalize_claim(
            diagnosis_codes=claim.diagnosis_codes,
            procedure_codes=claim.procedure_codes,
            amount=claim.raw_amount,
        )
        claim.diagnosis_codes = normalized["diagnosis_codes"]
        claim.procedure_codes = normalized["procedure_codes"]
        db.commit()

        # Step 2: LLM classification
        claim.status = ClaimStatus.CLASSIFYING
        db.commit()

        classification = classify_claim(
            diagnosis_codes=claim.diagnosis_codes,
            procedure_codes=claim.procedure_codes,
            provider_id=claim.provider_id,
            amount=claim.raw_amount,
            currency=claim.currency,
        )
        claim.claim_type    = classification["claim_type"]
        claim.llm_confidence = classification["confidence"]
        db.commit()

        # Step 3: Route to adjudication queue
        claim.status = ClaimStatus.ROUTING
        db.commit()

        if should_route_to_manual(classification["confidence"], classification["claim_type"]):
            claim.status = ClaimStatus.MANUAL_REVIEW
            claim.adjudication_queue = "manual-review"
            logger.warning("Claim %s routed to manual review (confidence=%.2f)", claim_id, claim.llm_confidence)
        else:
            queue_name = route_to_adjudication_queue(claim)
            claim.adjudication_queue = queue_name
            claim.status = ClaimStatus.ADJUDICATED
            logger.info("Claim %s adjudicated → queue=%s", claim_id, queue_name)

        db.commit()
        return {"claim_id": claim_id, "status": claim.status.value, "queue": claim.adjudication_queue}

    except Exception as exc:
        db.rollback()
        logger.error("process_claim failed for %s: %s", claim_id, exc, exc_info=True)
        # Update error state before retry
        try:
            claim = _get_claim(db, claim_id)
            claim.status = ClaimStatus.ERROR
            claim.error_message = str(exc)
            claim.retry_count = (claim.retry_count or 0) + 1
            db.commit()
        except Exception:
            pass
        raise self.retry(exc=exc, countdown=60 * (2 ** self.request.retries))
    finally:
        db.close()


@celery_app.task(name="app.tasks.claims_tasks.bulk_ingest")
def bulk_ingest(claim_ids: list[str]):
    """Fan-out: kick off individual processing tasks for a batch of claim IDs."""
    logger.info("Bulk ingest: %d claims", len(claim_ids))
    for claim_id in claim_ids:
        process_claim.apply_async(args=[claim_id], queue="claims")
    return {"queued": len(claim_ids)}
