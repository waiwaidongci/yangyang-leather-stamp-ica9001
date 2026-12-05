"""Separate independent coupon signal mixtures before choosing repeat impressions."""
import warnings

import numpy as np
from sklearn.decomposition import FastICA
from sklearn.exceptions import ConvergenceWarning
from sklearn.preprocessing import StandardScaler

from src.domain.numeric import matrix, number


FIELDS = ("center_depth_mm", "edge_depth_mm", "ridge_contrast", "gap_shadow")
SEED = 13817
COMPONENT_COUNT = 3


def dependence(values):
    centered = values - values.mean(axis=0)
    pairwise = np.corrcoef(np.abs(centered), rowvar=False)
    return float(np.mean(np.abs(pairwise[np.triu_indices(pairwise.shape[0], k=1)])))


def split(rows):
    """Fixed-size sample split by coupon ID with the project seed."""
    ordered = np.array(sorted(range(len(rows)), key=lambda i: rows[i]["id"]))
    shuffled = np.random.default_rng(SEED).permutation(ordered)
    return shuffled[::5], np.delete(shuffled, np.s_[::5])


def fit(rows):
    """Fit the deterministic model a run uses and return it with its split.

    The split order and seed are fixed, so this reproduces the exact model a
    succeeded run reported.  Blind scoring reuses this fit instead of fitting
    again, so the sealed model is the run's model.
    """
    observations = matrix(rows, FIELDS)
    holdout, fitting = split(rows)
    if np.any(np.ptp(observations[fitting], axis=0) <= 1e-10):
        raise ValueError("Each coupon measurement must vary in the fitting set.")
    scaler = StandardScaler().fit(observations[fitting])
    scaled = scaler.transform(observations)
    if np.linalg.matrix_rank(scaled[fitting] - scaled[fitting].mean(axis=0)) < COMPONENT_COUNT:
        raise ValueError("Too few independent coupon signals to resolve three components.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        try:
            model = FastICA(n_components=COMPONENT_COUNT, random_state=SEED, max_iter=900, tol=0.0001)
            model.fit(scaled[fitting])
        except ConvergenceWarning as error:
            raise ValueError("Independent component fitting did not converge on these coupons.") from error
    return model, scaler, fitting, holdout


def aligned(model):
    """Component order and sign alignment shared by every consumer."""
    loading = model.mixing_
    channels = np.abs(loading).argmax(axis=0)
    signs = np.sign(loading[channels, np.arange(COMPONENT_COUNT)])
    order = sorted(range(COMPONENT_COUNT), key=lambda j: (channels[j], tuple(-np.abs(loading[:, j]))))
    return (loading * signs)[:, order], (signs, order)


def transform(model, scaler, rows):
    """Return aligned independent sources for the given coupons."""
    scaled = scaler.transform(matrix(rows, FIELDS))
    if np.any(np.std(scaled, axis=0) < 1e-8):
        raise ValueError("The selected coupon signals have too little variation.")
    sources = model.transform(scaled)
    aligned_loading, (signs, order) = aligned(model)
    return (sources * signs)[:, order], aligned_loading, scaled


def evaluate(rows, params):
    model, scaler, fitting, holdout = fit(rows)
    sources, aligned_loading, scaled = transform(model, scaler, rows)
    if np.any(np.std(sources[holdout], axis=0) < 1e-8) or np.any(np.std(scaled[holdout], axis=0) < 1e-8):
        raise ValueError("The held-out coupon signals have too little variation to estimate dependence.")

    dominant = np.abs(sources).argmax(axis=1)
    strength = np.abs(sources).max(axis=1)
    cutoff = float(np.quantile(strength[fitting], params.review_quantile))
    channel_by_component = np.abs(aligned_loading).argmax(axis=0)
    raw_dependence = dependence(scaled[holdout])
    component_dependence = dependence(sources[holdout])
    records = [{
        "id": row["id"], "hide_lot": row["hide_lot"], "dominant_component": f"C{dominant[i] + 1}",
        "signal_strength": number(strength[i]), "signed_dominant_score": number(sources[i, dominant[i]]),
        "read_again": FIELDS[channel_by_component[dominant[i]]],
        "center_depth_mm": row["center_depth_mm"], "edge_depth_mm": row["edge_depth_mm"],
        "review": bool(strength[i] > cutoff),
    } for i, row in enumerate(rows)]
    return {
        "metrics": {
            "holdout_separation_gain": number(raw_dependence - component_dependence),
            "holdout_raw_dependence": number(raw_dependence),
            "holdout_component_dependence": number(component_dependence),
        },
        "diagnostics": {
            "fit_rows": len(fitting), "holdout_rows": len(holdout), "seed": SEED, "cutoff": number(cutoff),
            "iterations": model.n_iter_, "components": [{
                "component": f"C{j + 1}", "strongest_reading": FIELDS[channel_by_component[j]],
                "reading_loadings": dict(zip(FIELDS, map(number, aligned_loading[:, j]))),
            } for j in range(COMPONENT_COUNT)],
        },
        "records": records,
    }
