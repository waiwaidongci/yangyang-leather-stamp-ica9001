"""Score a sealed separation model against an untouched blind coupon batch.

The model is the one a succeeded run already fitted; this module never refits
it.  It only transforms the blind coupons with that model, so the separation
gain reported here is what the sealed model actually achieves on the whole
blind batch.  Fitting and blind coupons come from separate hides.
"""
import numpy as np

from src.domain.algorithm import FIELDS, dependence, fit, number, transform


def blind_gain(dataset_rows, blind_rows):
    """Reuse the run's exact fit, then report gain on the whole blind batch."""
    model, scaler, fitting, _ = fit(dataset_rows)
    sources, _, scaled_blind = transform(model, scaler, blind_rows)
    raw_dependence = dependence(scaled_blind)
    component_dependence = dependence(sources)
    return {
        "blind_separation_gain": number(raw_dependence - component_dependence),
        "blind_raw_dependence": number(raw_dependence),
        "blind_component_dependence": number(component_dependence),
        "fit_rows": len(fitting),
        "blind_rows": len(blind_rows),
        "iterations": model.n_iter_,
    }


def record_blind_for_run(dataset_rows, blind_rows, review_quantile):
    """Apply the run's model to the blind batch and describe every coupon.

    The reprint cutoff is taken over the blind batch being served, so the
    highest-strength blind coupons are the ones sent to the reprint press.
    """
    model, scaler, _, _ = fit(dataset_rows)
    sources, aligned_loading, _ = transform(model, scaler, blind_rows)
    strength = np.abs(sources).max(axis=1)
    cutoff = float(np.quantile(strength, review_quantile))
    dominant = np.abs(sources).argmax(axis=1)
    channel_by_component = np.abs(aligned_loading).argmax(axis=0)
    return [{
        "id": row["id"], "hide_lot": row["hide_lot"], "dominant_component": f"C{dominant[i] + 1}",
        "signal_strength": number(strength[i]), "signed_dominant_score": number(sources[i, dominant[i]]),
        "read_again": FIELDS[channel_by_component[dominant[i]]],
        "center_depth_mm": row["center_depth_mm"], "edge_depth_mm": row["edge_depth_mm"],
        "review": bool(strength[i] > cutoff),
    } for i, row in enumerate(blind_rows)]
