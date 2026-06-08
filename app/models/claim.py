"""
SQLAlchemy ORM models for healthcare claims pipeline.
"""
from sqlalchemy import Column, String, Integer, Float, DateTime, Enum, Text, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
import uuid
import enum

from app.db.database import Base


class ClaimStatus(str, enum.Enum):
    RECEIVED      = "RECEIVED"
    NORMALIZING   = "NORMALIZING"
    CLASSIFYING   = "CLASSIFYING"
    ROUTING       = "ROUTING"
    ADJUDICATED   = "ADJUDICATED"
    DENIED        = "DENIED"
    MANUAL_REVIEW = "MANUAL_REVIEW"
    ERROR         = "ERROR"


class ClaimType(str, enum.Enum):
    MEDICAL       = "MEDICAL"
    DENTAL        = "DENTAL"
    VISION        = "VISION"
    PHARMACY      = "PHARMACY"
    MENTAL_HEALTH = "MENTAL_HEALTH"
    AMBULANCE     = "AMBULANCE"
    UNKNOWN       = "UNKNOWN"


class Claim(Base):
    __tablename__ = "claims"

    id               = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    idempotency_key  = Column(String(128), unique=True, nullable=False, index=True)
    patient_id       = Column(String(64), nullable=False, index=True)
    provider_id      = Column(String(64), nullable=False)
    payer_id         = Column(String(64), nullable=False)
    diagnosis_codes  = Column(Text)          # Comma-separated ICD-10 codes
    procedure_codes  = Column(Text)          # Comma-separated CPT codes
    raw_amount       = Column(Float, nullable=False)
    approved_amount  = Column(Float)
    currency         = Column(String(3), default="USD")
    claim_date       = Column(String(32))
    status           = Column(Enum(ClaimStatus), default=ClaimStatus.RECEIVED, nullable=False, index=True)
    claim_type       = Column(Enum(ClaimType), default=ClaimType.UNKNOWN)
    llm_confidence   = Column(Float)         # LLM classification confidence 0.0–1.0
    adjudication_queue= Column(String(64))   # Which queue it was routed to
    denial_reason    = Column(Text)
    error_message    = Column(Text)
    retry_count      = Column(Integer, default=0)
    celery_task_id   = Column(String(64))
    created_at       = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at       = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    __table_args__ = (
        Index("idx_claims_status_created", "status", "created_at"),
        Index("idx_claims_patient_status", "patient_id", "status"),
    )

    def __repr__(self):
        return f"<Claim id={self.id} type={self.claim_type} status={self.status}>"
