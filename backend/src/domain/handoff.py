"""Pair selected retests with same-lot reference coupons when available."""
from collections import Counter


def plan(records, capacity):
    ranked = sorted((row for row in records if row["review"]), key=lambda row: (-row["signal_strength"], row["id"]))
    references = {}
    for row in sorted(records, key=lambda row: (row["signal_strength"], row["id"])):
        if not row["review"]:
            references.setdefault((row["hide_lot"], row["dominant_component"]), row["id"])
            references.setdefault((row["hide_lot"], None), row["id"])
    lots = Counter()
    components = Counter()
    items = []
    while ranked and len(items) < capacity:
        index = min(range(len(ranked)), key=lambda i: (
            lots[ranked[i]["hide_lot"]], components[ranked[i]["dominant_component"]],
        ))
        row = ranked.pop(index)
        lot, component = row["hide_lot"], row["dominant_component"]
        lots[lot] += 1
        components[component] += 1
        items.append({
            "id": row["id"], "hide_lot": lot, "dominant_component": component,
            "compare_coupon_id": references.get((lot, component), references.get((lot, None))),
            "read_again": row["read_again"], "signal_strength": row["signal_strength"],
        })
    return {
        "items": items, "capacity_unit": "leather_coupon_reprints", "waiting_coupons": len(ranked),
        "lots_served": len(lots), "components_served": dict(sorted(components.items())),
    }
