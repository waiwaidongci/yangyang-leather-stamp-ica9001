"""Choose the best sealed model from its original blind-field score.

The field is frozen when the blind batch is first revealed: every model sealed
before that point keeps the gain it earned on the whole blind batch.  A late
hide-cut record can remove a model, and the next-best original score takes its
place; scores are never recomputed for the remaining field.
"""

from src.domain.contract import BLIND_RULE

PRECISION = 6


def eligible(seal):
    return seal["disqualified_at"] is None and round(float(seal["gain"]), PRECISION) >= BLIND_RULE["threshold"]


def decide(seals):
    """Return the selection over the original field, ignoring disqualified models."""
    field = [seal for seal in seals if eligible(seal)]
    if not field:
        return {"state": "none", "seal_id": None, "top_gain": None, "tied_ids": []}
    top_gain = max(round(float(seal["gain"]), PRECISION) for seal in field)
    winners = [seal for seal in field if round(float(seal["gain"]), PRECISION) == top_gain]
    if len(winners) > 1:
        return {
            "state": "deferred", "seal_id": None, "top_gain": round(top_gain, PRECISION),
            "tied_ids": sorted(str(seal["id"]) for seal in winners),
        }
    return {"state": "selected", "seal_id": str(winners[0]["id"]), "top_gain": round(top_gain, PRECISION), "tied_ids": []}
