"""Input contract for 皮面压花试样混叠分离与复压."""
from pydantic import BaseModel, ConfigDict, Field


SLUG = 'yangyang-leather-stamp-ica'
TITLE = '皮面压花试样混叠分离与复压'
METHOD = 'FastICA 独立成分分析'
TEAM = '栖屿皮具打样间三人校样组，负责不同皮料批次的标章压花样片'
WORKFLOW = '校样员在同规格标章样片上读中心与边缘深度及纹路明暗。每项读数相互串扰，混在一张红绿表时调整方向有歧义，连续返压同一料批又耗尽台位。'
DOWNSTREAM = '向压花校样台发布每片主偏差成分和建议优先比对的读数，按复压台位容量跨材料批次排样。'
RESOURCE = 'leather-emboss-coupons'
SAMPLE_FILE = 'qiyu-leather-relief-R31.csv'
MIN_ROWS = 35


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False, strict=True)
    id: str = Field(min_length=1, max_length=48, pattern=r"^[A-Za-z0-9._-]+$")
    hide_lot: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9._-]+$")
    center_depth_mm: float = Field(ge=0, le=4)
    edge_depth_mm: float = Field(ge=0, le=4)
    ridge_contrast: float = Field(ge=0, le=100)
    gap_shadow: float = Field(ge=0, le=100)


class Parameters(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, strict=True)
    review_quantile: float = Field(0.90, ge=0.80, le=0.98)


def normalize(rows):
    identifiers = {row["id"] for row in rows}
    if len(identifiers) != len(rows):
        raise ValueError("Observation IDs must be unique within a batch.")
    return rows


RULE = {"metric": 'holdout_separation_gain', "operator": '>=', "threshold": 0.025,
        "success_action": 'release_leather_coupon_reprints', "fallback_action": 'check_press_impression_measurements'}

BLIND_RESOURCE = 'blind-coupon-batches'
BLIND_RULE = {"metric": 'blind_separation_gain', "operator": '>=', "threshold": 0.025,
              "success_action": 'issue_reprint_coupons', "fallback_action": 'hold_blind_batch'}
BLIND_METHOD = '整批盲样同场比：首度揭分前封存的模型按原场盲样分离增益取最高分，达标才可用。'


def handoff(result):
    value = result["metrics"][RULE["metric"]]
    eligible = value >= RULE["threshold"]
    return {
        **RULE, "observed": value, "eligible": eligible,
        "action": RULE["success_action"] if eligible else RULE["fallback_action"],
        "review_ids": [row["id"] for row in result["records"] if row["review"]],
    }
