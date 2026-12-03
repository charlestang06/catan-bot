"""Describe the frozen pricer's quotes from the saved complete games."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent


def summarize(rows):
    active = [row for row in rows if row["decisions"]["priced"]]
    quoted = [r for r in active if r["decisions"]["priced"]["price"] is not None]
    groups = {}
    for selected in ("BUILD_SETTLEMENT", "BUY_DEVELOPMENT_CARD"):
        cases = [row for row in quoted if row["decisions"]["priced"]["selected"]["kind"] == selected]
        prices = [r["decisions"]["priced"]["price"] for r in cases]
        if not cases:
            groups[selected] = {"boards": 0}
            continue
        groups[selected] = {
            "boards": len(cases),
            "wins": {arm: sum(r[arm]["winner"] == r["seat"] for r in cases)
                     for arm in ("stock", "safety", "priced")},
            "mean_value": {k: mean(p[k] for p in prices) for k in
                           ("settle_value", "card_value", "port_value", "recovery_by_two")},
            "median_margin": median(p["margin"] for p in prices),
            "mean_site_resources": mean(sum(p["lost_site_income"]) for p in prices),
            "mean_site_resources_by_type": [mean(p["lost_site_income"][i] for p in prices)
                                            for i in range(5)],
        }
    decisions = Counter((r["decisions"]["safety"]["selected"]["kind"],
                         r["decisions"]["priced"]["selected"]["kind"]) for r in active)
    patterns = []
    for safety, priced in sorted(decisions):
        cases = [r for r in active if r["decisions"]["safety"]["selected"]["kind"] == safety
                 and r["decisions"]["priced"]["selected"]["kind"] == priced]
        patterns.append({"safety": safety, "priced": priced, "boards": len(cases),
                         "wins": {arm: sum(r[arm]["winner"] == r["seat"] for r in cases)
                                  for arm in ("stock", "safety", "priced")}})
    best = max(quoted, key=lambda r: r["decisions"]["priced"]["price"]["margin"], default=None)
    # A card-first continuation is directly observed when either evaluated policy chose it.
    observed = []
    for row in quoted:
        card_arms = [arm for arm in ("priced", "safety") if row["deferred_sites"][arm] is not None]
        if not card_arms:
            continue
        if len(card_arms) == 2:
            assert row["priced"] == row["safety"]
            assert row["deferred_sites"]["priced"] == row["deferred_sites"]["safety"]
        arm = card_arms[0]
        fate = row["deferred_sites"][arm]
        observed.append((row["decisions"]["priced"]["price"],
                         fate["status"] == "exact_focal" and fate["elapsed_table_turns"] <= 8))
    recovery = {"boards": len(observed)}
    if observed:
        recovery.update(predicted=mean(p["recovery_by_two"] for p, _ in observed),
                        realized=mean(reached for _, reached in observed))
    return {"eligible": len(active), "supported_quotes": len(quoted), "by_action": groups,
            "rule_agreement": patterns, "largest_margin_board": best["board"] if best else None,
            "observed_card_first_recovery_by_two": recovery,
            "changed_table_winner": {f"{a}_vs_{b}": sum(r[a]["winner"] != r[b]["winner"] for r in rows)
                                     for a, b in (("priced", "stock"), ("priced", "safety"), ("safety", "stock"))}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("screen", "confirmation"))
    stage = parser.parse_args().stage
    raw = gzip.decompress((HERE / f"{stage}-games.jsonl.gz").read_bytes())
    score = json.loads((HERE / f"{stage}-summary.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == score["journal_sha256"]
    print(json.dumps(summarize(list(map(json.loads, raw.splitlines()))), indent=2))
