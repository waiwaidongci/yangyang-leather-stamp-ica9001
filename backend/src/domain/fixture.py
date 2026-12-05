"""Generate three independent synthetic influences mixed across four coupon readings."""
import numpy as np


MIXING = np.array([[0.12, 0.09, 1.0, 1.0], [0.08, -0.075, 1.6, -1.3], [-0.02, 0.05, 2.5, 3.4]])
BASELINE = np.array([1.20, 0.88, 47.0, 32.0])


def sample_rows():
    rng = np.random.default_rng(13187)
    sources = np.column_stack((
        rng.laplace(0, 1.0, 180), rng.uniform(-1.8, 1.8, 180), rng.exponential(1.20, 180) - 1.2,
    ))
    noise = rng.normal(0, (0.004, 0.004, 0.11, 0.11), size=(180, 4))
    readings = BASELINE + sources @ MIXING + noise
    return [{
        "id": f"qy-emboss-{i + 1:03d}", "hide_lot": f"QY-{i % 8 + 1:02d}",
        **dict(zip(("center_depth_mm", "edge_depth_mm", "ridge_contrast", "gap_shadow"), map(float, sample))),
    } for i, sample in enumerate(np.round(readings, 4))]
