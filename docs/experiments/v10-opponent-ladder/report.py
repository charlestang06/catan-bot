"""Verify frozen game assignments and calculate the personalized-minus-plain development result."""

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path
from random import Random

HERE = Path(__file__).resolve().parent
STUDIES = HERE.parent / "v10-strength"
sys.path.insert(0, str(STUDIES))

from analyze import FIELDS, paired, panel, stats
from package_stage import archive, collect

from colonist_rl.dynamic_play import dynamic_v9_identity
from colonist_rl.v9_research import identity


def verify_inputs(protocol):
    if identity() != protocol["runtime"]:
        raise ValueError("Current package or execution environment differs from the frozen study")
    commit = protocol["source_commit"]
    repo = HERE.parents[2]
    if subprocess.run(
        ["git", "diff", "--quiet", commit, "--", "src/colonist_rl", "uv.lock", "pyproject.toml"],
        cwd=repo,
        check=False,
    ).returncode:
        raise ValueError("Current playing source differs from the frozen commit")
    for record in protocol["selectors"].values():
        if dynamic_v9_identity(record["name"]) != record["identity"]:
            raise ValueError("Player or market constructor identity differs")
    drawn = Random(protocol["board_seed"]).sample(
        range(*protocol["range"]), len(FIELDS) * protocol["boards_per_field"]
    )
    actual = []
    for field in FIELDS:
        path = STUDIES / "inputs" / "opponent-ladder" / f"{field}.json"
        if hashlib.sha256(path.read_bytes()).hexdigest() != protocol["manifests_sha256"][field]:
            raise ValueError("Field manifest differs from its predeclaration")
        spec = json.loads(path.read_bytes())
        if (
            spec["role"] != "development"
            or spec["reference"] != "reference"
            or spec["arms"] != {a: r["name"] for a, r in protocol["selectors"].items()}
        ):
            raise ValueError("Unexpected field, reference or policy")
        actual.extend(spec["boards"])
    if drawn != actual:
        raise ValueError("Board generator and supplied assignments disagree")


def render(table, counters, digest):
    lines = [
        "# Opponent-specific price ladder",
        "",
        "The personalized and plain ladders played each of 15 development boards from all four seats. The third arm used pinned V9. A win gain or loss compares the two ladders on the same board and seat. The interval resamples boards within each field. The two-sided sign-flip test reverses all four seat differences on a board together.",
        "",
        "| Field | Personalized wins | Plain ladder wins | V9 wins | Gained / lost | Difference, pp [95% CI] | Exact p | Unresolved, personalized / plain / V9 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    pooled = table["pooled"]
    primary = pooled["paired"]
    if not primary["unresolved"]:
        lo, hi = primary["board_bootstrap_95_pp"]
        first = (
            f"The personalized ladder won {pooled['personalized']['wins']}/{pooled['personalized']['n']} games. "
            f"The plain ladder won {pooled['reference']['wins']} and pinned V9 won {pooled['v9']['wins']}. "
            f"The paired change from the plain ladder was {primary['difference_pp']:+.2f} percentage points "
            f"(95% board-bootstrap interval {lo:+.2f} to {hi:+.2f})."
        )
        lines[2:2] = [first, ""]
    for field, data in table.items():
        a, b, c = (data[k] for k in ("personalized", "reference", "v9"))
        p = data["paired"]
        if p["unresolved"]:
            changes, effect, prob = "—", "—", "—"
        else:
            lower, upper = p["board_bootstrap_95_pp"]
            changes = f"{p['gained']} / {p['lost']}"
            effect = f"{p['difference_pp']:+.1f} [{lower:+.1f}, {upper:+.1f}]"
            prob = f"{p['board_sign_flip_p']:.4f}"
        scores = [f"{x['wins']}/{x['n']}" for x in (a, b, c)]
        lines.append(
            "| "
            + " | ".join(
                [
                    field,
                    *scores,
                    changes,
                    effect,
                    prob,
                    " / ".join(str(x["unresolved"]) for x in (a, b, c)),
                ]
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "The secondary comparison pairs the personalized ladder with pinned V9 on the same boards and seats.",
            "",
            "| Field | Gained / lost against V9 | Personalized minus V9, pp [95% CI] | Exact p | Unresolved pairs |",
            "| --- | ---: | ---: | ---: | ---: |",
        ]
    )
    for field, data in table.items():
        p = data["paired_v9"]
        if p["unresolved"]:
            lines.append(f"| {field} | — | — | — | {p['unresolved']} |")
        else:
            lower, upper = p["board_bootstrap_95_pp"]
            lines.append(
                f"| {field} | {p['gained']} / {p['lost']} | {p['difference_pp']:+.1f} [{lower:+.1f}, {upper:+.1f}] | {p['board_sign_flip_p']:.4f} | 0 |"
            )
    lines.extend(
        [
            "",
            "| Field | Personalized action / offer p95, ms | Plain ladder action / offer p95, ms | V9 action / offer p95, ms |",
            "| --- | ---: | ---: | ---: |",
        ]
    )
    for field, data in table.items():
        lines.append(
            "| "
            + field
            + " | "
            + " | ".join(
                f"{data[k]['median_p95_ms']:.2f} / {data[k]['median_quote_p95_ms']:.2f}"
                for k in ("personalized", "reference", "v9")
            )
            + " |"
        )
    lines.extend(
        [
            "",
            "Latency is the median of each game's focal p95. The personalized planner prices the original and adjusted invitation from the same purchase scores to record disagreements in the timed call.",
            "",
            "## Changes to bargaining",
            "",
            "| Field | Reached offer opportunities | Changed | Changed terms | Changed audience | Reordered shared recipients | Added / withheld | Games with a first change |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for field, counts in counters.items():
        n = counts["matched_offer_opportunities"]
        d = counts["changed_opportunities"]
        lines.append(
            f"| {field} | {n} | {d} ({100 * d / max(1, n):.1f}%) | {counts['changed_price']} | {counts['changed_audience']} | {counts['changed_recipient_order']} | {counts['added_offers']} / {counts['withheld_offers']} | {counts['first_changes']} |"
        )
    lines.extend(
        [
            "",
            "| Pooled outgoing trades | Invitations | Settlements | Cards paid | Cards acquired | Paid per acquired |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for arm, label in (
        ("personalized", "Personalized"),
        ("reference", "Plain ladder"),
        ("v9", "Pinned V9"),
    ):
        a = table["pooled"][arm]
        price = (
            f"{a['focal_cards_paid'] / a['focal_cards_acquired']:.3f}"
            if a["focal_cards_acquired"]
            else "—"
        )
        lines.append(
            f"| {label} | {a['focal_offers']} | {a['focal_offers_accepted']} | {a['focal_cards_paid']} | {a['focal_cards_acquired']} | {price} |"
        )
    c = counters["pooled"]
    lines.extend(
        [
            "",
            f"The learner observed {c['observed_settlements']} settlements and {c['observed_refusals']} explicit refusals. Its neutral shadow compared all {c['matched_quote_calls']} quote calls on the personalized player's actual observations and turn histories. The table counts a reached offer opportunity whenever either policy proposed an invitation. Changes to terms, audience and order can overlap.",
            "",
            f"The first differing invitation in each game occurred on a shared history. After those divergences the personalized player reached {c['opportunities_after_first_change']} further offer opportunities. The neutral shadow disagreed on {c['later_changes']} of them. On a turn whose earlier offer had changed, it reached {c['followup_opportunities_on_changed_turn']} later offer opportunities. These subsequent comparisons use the observed personalized history. The paired terminal results include the consequences of both policies' choices across their separate trajectories.",
            "",
            f"Original manifests, result packets and four-seat cache blocks are in the [receipt archive](receipts.tar.gz), SHA-256 `{digest}`. [Frozen source, selectors, seeds and analysis](protocol.json) · [Numeric results](summary.json)",
        ]
    )
    return "\n".join(lines) + "\n"


def trade_totals(rows):
    totals = stats(rows)
    for key in (
        "focal_offers",
        "focal_offers_accepted",
        "focal_cards_paid",
        "focal_cards_acquired",
    ):
        totals[key] = sum(r[key] for r in rows)
    return totals


def main(records, cache, output):
    protocol = json.loads((HERE / "protocol.json").read_bytes())
    verify_inputs(protocol)
    files, manifests, _ = collect(
        "opponent-ladder", records, cache, reference_policy="v10-ladder-market"
    )
    if any(m["identity"] != protocol["runtime"] for m in manifests.values()):
        raise ValueError("Unexpected production runtime")
    panels = {f: panel(records / f, cache) for f in FIELDS}
    for field in FIELDS:
        for key, game in panels[field]["personalized"].items():
            counts = Counter(game["trade_changes"])
            if (
                counts["observed_settlements"] != game["focal_offers_accepted"]
                or counts["matched_quote_calls"] != game["focal_quote_calls"]
                or counts["matched_offer_opportunities"] - counts["withheld_offers"]
                != game["focal_offers"]
                or counts["first_changes"] + counts["later_changes"]
                != counts["changed_opportunities"]
            ):
                raise ValueError(
                    f"Personalized counters disagree with public market receipts on {field} {key}"
                )
    table, counters = {}, {}
    for field in (*FIELDS, "pooled"):
        fields = FIELDS if field == "pooled" else (field,)
        data = {
            k: trade_totals([r for f in fields for r in panels[f][k].values()])
            for k in protocol["selectors"]
        }
        data["paired"] = paired(
            [(panels[f]["reference"], panels[f]["personalized"]) for f in fields]
        )
        data["paired_v9"] = paired([(panels[f]["v9"], panels[f]["personalized"]) for f in fields])
        table[field] = data
        counters[field] = Counter(data["personalized"]["changes"])
    output.mkdir(parents=True, exist_ok=True)
    archive(output / "receipts.tar.gz", files)
    digest = hashlib.sha256((output / "receipts.tar.gz").read_bytes()).hexdigest()
    (output / "summary.json").write_text(
        json.dumps(
            {
                "statistics": table,
                "evidence": counters,
                "source": protocol["runtime"]["source"],
                "archive_sha256": digest,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    (output / "REPORT.md").write_text(render(table, counters, digest))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("cache", type=Path)
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    main(args.records, args.cache, args.output)
