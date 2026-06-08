"""Routes claims to the appropriate adjudication queue based on type and amount."""
from app.models.claim import Claim, ClaimType

QUEUE_MAP = {
    ClaimType.MEDICAL:       "adjudication.medical",
    ClaimType.DENTAL:        "adjudication.dental",
    ClaimType.VISION:        "adjudication.vision",
    ClaimType.PHARMACY:      "adjudication.pharmacy",
    ClaimType.MENTAL_HEALTH: "adjudication.mental-health",
    ClaimType.AMBULANCE:     "adjudication.ambulance",
    ClaimType.UNKNOWN:       "adjudication.manual-review",
}

HIGH_VALUE_THRESHOLD = 10_000.00


def route_to_adjudication_queue(claim: Claim) -> str:
    """
    Determine the adjudication queue.
    High-value claims (>$10K) go to a priority sub-queue regardless of type.
    """
    base_queue = QUEUE_MAP.get(claim.claim_type, "adjudication.manual-review")

    if claim.raw_amount > HIGH_VALUE_THRESHOLD:
        return f"{base_queue}.high-value"

    return base_queue
