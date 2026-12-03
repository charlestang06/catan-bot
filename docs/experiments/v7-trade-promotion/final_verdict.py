"""Apply the two registered experiments and their independent deployment checks."""

from hashlib import sha256
import json
from pathlib import Path

from primary_verdict import evaluate

HERE = Path(__file__).resolve().parent


def read(relative):
    return json.loads((HERE / relative).read_bytes())


def authenticated_summary(directory):
    result = read(f"{directory}/summary.json")
    assert (
        sha256((HERE / directory / "cases.jsonl.gz").read_bytes()).hexdigest()
        == result["cases_sha256"]
    )
    return result


def decide():
    primary = evaluate()
    assert primary == read("primary-verdict.json")
    provisional = primary["provisional_policy"]
    primary_adoption = None
    if provisional:
        deployment = authenticated_summary("adoption")
        assert deployment["adopted_policy"] == provisional
        assert deployment["boards"] == 96 and deployment["games_per_arm"] == 384
        primary_adoption = deployment["ci95"][0] > -0.04
        assert primary_adoption == deployment["deployment_criterion_met"]
    assert read("partner/validation-results.json")["advance"]
    second = authenticated_summary("partner-evaluation/confirmation")
    reference = "candidate" if provisional == "candidate" else "learned"
    assert (
        reference == second["reference"]
        and second["boards"] == 256
        and second["games_per_arm"] == 1024
    )
    vs_default = second["contrasts"]["partner_minus_default"]
    vs_reference = second["contrasts"][f"partner_minus_{reference}"]
    assert len(vs_default["by_lineup"]) == 2
    followup = {
        "four_points_above_protected": vs_default["delta"] >= 0.04,
        "two_points_above_reference": vs_reference["delta"] >= 0.02,
        "simultaneous_lower_endpoints_positive": min(
            vs_default["simultaneous"][0], vs_reference["simultaneous"][0]
        )
        > 0,
        "improves_on_protected_in_both_lineups": all(
            row["delta"] > 0 for row in vs_default["by_lineup"].values()
        ),
    }
    assert all(followup.values()) == second["eligible"]
    partner_adoption = None
    if second["eligible"]:
        deployment = authenticated_summary("partner-evaluation/adoption")
        assert deployment["boards"] == 96 and deployment["games_per_arm"] == 384
        partner_adoption = deployment["contrasts"]["partner_minus_default"]["ci95"][0] > -0.04
        assert partner_adoption == deployment["deployment_criterion_met"]
    selected = "partner" if partner_adoption else (provisional if primary_adoption else "default")
    return dict(
        selected_price_policy=selected,
        primary=primary["conditions"],
        provisional_primary=provisional,
        primary_deployment_gate=primary_adoption,
        recipient_reference=reference,
        recipient_confirmation=followup,
        recipient_deployment_gate=partner_adoption,
    )


if __name__ == "__main__":
    result = decide()
    (HERE / "final-verdict.json").write_text(json.dumps(result, indent=2) + "\n")
    print(result)
