"""Apply the published v7 promotion criteria after verification of the whole panel."""
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def qualifies(summary, name, floor, require_both_pools):
    comp = summary["comparisons"][name]
    conditions = {
        "observed_gain_at_least_floor": comp["delta"] >= floor,
        "simultaneous_lower_endpoint_positive": comp["whole_board"]["bonferroni_ci"][0] > 0,
    }
    if require_both_pools:
        assert set(comp["by_lineup"]) == {"v7+v7+v7","ore_wheat_sheep+port+v7"}
        conditions["both_hard_lineups_positive"] = all(v["delta"] > 0 for v in comp["by_lineup"].values())
    return conditions


def evaluate():
    base = "analysis/confirmation"
    summary = json.loads((HERE/f"{base}.json").read_bytes())
    audit = json.loads((HERE/f"{base}-verification.json").read_bytes())
    assert summary["games_per_arm"] == audit["games_per_arm"] == 1536
    assert summary["boards"] == audit["boards"] == 384
    assert summary["cases_sha256"] == audit["raw_cases_sha256"]
    for k, v in audit["recovered"].items():
        assert v["win_rate_difference"] == summary["comparisons"][k]["delta"]
        assert v["whole_board"] == summary["comparisons"][k]["whole_board"]
    conditions = {
        "learned_minus_default": qualifies(summary,"learned_minus_default",.04,True),
        "candidate_minus_default": qualifies(summary,"candidate_minus_default",.04,True),
        "candidate_minus_learned": qualifies(summary,"candidate_minus_learned",.02,False),
    }
    winner = None
    if all(conditions["candidate_minus_default"].values()) and all(conditions["candidate_minus_learned"].values()):
        winner = "candidate"
    elif all(conditions["learned_minus_default"].values()):
        winner = "learned"
    assert audit["statistical_promotion_rule"]["selection"] == (winner or "default")
    files = ["PROTOCOL.md","games/boards.json","games/controls-lock.json","games/candidate-lock.json",
             "games/confirmation/cases.jsonl.gz",f"{base}.json",f"{base}-verification.json"]
    hashes = {name:sha256((HERE/name).read_bytes()).hexdigest() for name in files}
    assert hashes["games/confirmation/cases.jsonl.gz"] == summary["cases_sha256"]
    return dict(inputs=hashes, conditions=conditions, provisional_policy=winner,
                deployment_check_required=winner is not None)


if __name__ == "__main__":
    result=evaluate()
    (HERE/"primary-verdict.json").write_text(json.dumps(result,indent=2)+"\n")
    print(result)
