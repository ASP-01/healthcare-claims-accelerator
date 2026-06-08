"""
Claim data normalizer — cleans and standardizes ICD-10 and CPT codes
before LLM classification and adjudication routing.
"""
import re
import logging

logger = logging.getLogger(__name__)


def normalize_code(code: str) -> str:
    """Uppercase, strip whitespace, remove invalid characters."""
    return re.sub(r"[^A-Z0-9.]", "", code.strip().upper())


def normalize_codes(raw: str | None) -> str | None:
    """Normalize a comma-separated list of codes."""
    if not raw:
        return None
    codes = [normalize_code(c) for c in raw.split(",") if c.strip()]
    valid = [c for c in codes if c]
    return ",".join(valid) if valid else None


def normalize_claim(
    diagnosis_codes: str | None,
    procedure_codes: str | None,
    amount: float,
) -> dict:
    """
    Normalize all claim fields.
    Returns cleaned dict ready for LLM classification.
    """
    normalized_dx = normalize_codes(diagnosis_codes)
    normalized_cpt = normalize_codes(procedure_codes)

    if diagnosis_codes and not normalized_dx:
        logger.warning("Diagnosis codes normalized to empty: raw=%s", diagnosis_codes)

    return {
        "diagnosis_codes": normalized_dx,
        "procedure_codes": normalized_cpt,
        "amount": round(amount, 2),
    }
