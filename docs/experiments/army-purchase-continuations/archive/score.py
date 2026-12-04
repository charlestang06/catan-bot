"""Score fixed public quotes against both moves on the original eight paired tapes."""

import argparse
import gzip
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from statistics import fmean

from quote import BOARDS, HERE, PRIOR, digest, read_rows

METRICS = (
    "claimed",
    "held_at_end",
    "city",
    "site",
    "focal_finished",
    "rival_finished",
    "leading_rival_finished",
    "third_party_finished",
    "army_at_finish",
)
SHARED = ("claimed", "held_at_end", "city", "site", "focal_finished", "rival_finished")


def outcome(g, q):
    seat, start, holder = q["seat"], q["turn"], q["root_holder"]
    stop = start + 16
    checkpoint = holder
    claimed = False
    for trans in g["army_transfers"]:
        assert trans["from"] == holder
        holder = trans["to"]
        if trans["turn"] <= stop:
            checkpoint = holder
            claimed |= holder == seat
    assert holder == g["terminal_holder"]
    assert g["points"][g["winner"]] >= 10 and start <= g["turn"]
    now = g["turn"] <= stop
    site = g["site"]
    return {
        "claimed": int(claimed and q["root_holder"] != seat),
        "held_at_end": int(checkpoint == seat),
        "city": int(any(turn <= stop for turn, _ in g["cities"])),
        "site": int(bool(site) and site["status"] == "exact_focal" and site["turn"] <= stop),
        "focal_finished": int(now and g["winner"] == seat),
        "rival_finished": int(now and g["winner"] != seat),
        "leading_rival_finished": int(now and g["winner"] in q["leaders"]),
        "third_party_finished": int(
            now and g["winner"] != seat and g["winner"] not in q["leaders"]
        ),
        "army_at_finish": int(holder == seat),
        "winner": g["winner"],
    }


def binary(predicted, actual, key):
    p = [line[key] for line in predicted]
    y = [o[key] for o in actual]
    assert all(-1e-10 <= value <= 1 + 1e-10 for value in p)
    return {
        "forecast": fmean(p),
        "observed": fmean(y),
        "brier": fmean((a - b) ** 2 for a, b in zip(p, y, strict=True)),
    }


def four_seats(predicted, actual, qrows):
    brier, credit, focal = [], [], []
    p_groups, y_groups = defaultdict(list), defaultdict(list)
    for forecast, out, quote in zip(predicted, actual, qrows, strict=True):
        p = forecast["win_by_seat"]
        assert abs(sum(p) - 1) < 1e-10
        w = out["winner"]
        brier.append(sum((val - int(s == w)) ** 2 for s, val in enumerate(p)))
        ties = [s for s in range(4) if abs(p[s] - max(p)) < 1e-10]
        credit.append(int(w in ties) / len(ties))
        seat, leaders = quote["seat"], quote["leaders"]
        focal.append((p[seat] - int(w == seat)) ** 2)
        for k, indices in (
            ("focal", [seat]),
            ("highest_visible_rivals", leaders),
            ("other_rivals", [i for i in range(4) if i != seat and i not in leaders]),
        ):
            p_groups[k].append(sum(p[i] for i in indices))
            y_groups[k].append(int(w in indices))
    return {
        "four_seat_brier": fmean(brier),
        "tied_mode_accuracy": fmean(credit),
        "focal_brier": fmean(focal),
        "winner_groups": {
            k: {"forecast": fmean(p_groups[k]), "observed": fmean(y_groups[k])} for k in p_groups
        },
    }


def summarize(rows, qmap, *, prior=False):
    predictions, outcomes, quotes = [], [], []
    for r, branch, mode in rows:
        quote = qmap[r["board"]]
        if prior:
            assert mode == "KNIGHT" and branch == "card"
            line = quote["prior"]["price"]["lines"]["card"]
        else:
            est = quote["new"]["quote"]
            line = est["lines"][branch] if mode == "all" else est["by_face"][mode][branch]
        predictions.append(line)
        outcomes.append(r[branch])
        quotes.append(quote["new"])
    return {
        "forecasts_scored": len(rows),
        "positions": len({r["board"] for r, _, _ in rows}),
        "binary": {k: binary(predictions, outcomes, k) for k in (SHARED if prior else METRICS)},
        **({} if prior else four_seats(predictions, outcomes, quotes)),
    }


def percent(x):
    return f"{100 * x:.1f}%"


def guide(summary, quotes):
    knight = summary["first_face_knight"]["card"]
    old = summary["previous_knight_card"]
    lines = [
        "# Repricing the six previously studied Army races",
        "",
        "The frozen public-world estimator was scored on six historical positions, eight matched futures per position, with both legal purchases played to a native finish. Each forecast was generated on a clean export of stock v8. These positions informed the research question. The prospective panels measure generalization.",
        "",
        "## When the card-first branch drew a Knight",
        "",
        "These are the same 22 card-first draws previously used to check the four-turn Army model. A Brier score of zero is perfect. Each draw counts once in this comparison. The journal identifies its position and its paired tape.",
        "",
        "| Event by four own turns | Prior forecast | Native forecast | Observed | Prior Brier | Native Brier |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    labels = {
        "city": "Built a city",
        "site": "Acquired the exact site",
        "claimed": "New Army claim",
        "held_at_end": "Held Army",
        "focal_finished": "Focal seat won",
        "rival_finished": "A rival won",
    }
    for k in ("city", "site", "claimed", "held_at_end", "focal_finished", "rival_finished"):
        a, b = old["binary"][k], knight["binary"][k]
        lines.append(
            f"| {labels[k]} | {percent(a['forecast'])} | {percent(b['forecast'])} | {percent(b['observed'])} | {a['brier']:.3f} | {b['brier']:.3f} |"
        )
    zero_boards = [
        b
        for b in BOARDS
        if summary["by_board"][str(b)]["first_face_knight"]["card"]["binary"]["site"]["forecast"]
        == 0
    ]
    zero_draws = sum(summary["by_board"][str(b)]["knights"] for b in zero_boards)
    zero_observed = sum(
        round(
            summary["by_board"][str(b)]["first_face_knight"]["card"]["binary"]["site"]["observed"]
            * summary["by_board"][str(b)]["knights"]
        )
        for b in zero_boards
    )
    vertices = ", ".join(str(quotes[b]["new"]["target"]) for b in zero_boards)
    lines += [
        "",
        f"The exact-site forecast moved closer to the observed average while losing accuracy by position. The model assigned zero recovery probability at vertices {vertices}. The agent actually reached those sites in {zero_observed} of {zero_draws} Knight futures. Each forecast used only a handful of Knight worlds and restarted public planning memory. These data leave both explanations open.",
        "",
        "## Blind purchases across all first faces",
        "",
        "Each branch has 48 native finishes. The four-seat Brier score sums squared error over four winner probabilities. A uniform forecast scores 0.750 on every game. Winner accuracy splits credit across tied predicted winners. Repeated futures from one position share the same forecast. Six positions limit the strength of comparisons between models.",
        "",
        "| Purchase | Focal win forecast | Focal wins | Highest visible rivals forecast / observed | Other rivals forecast / observed | Four-seat Brier | Winner accuracy |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for arm, title in (("card", "Buy a blind card"), ("settlement", "Build the exact settlement")):
        m = summary["all_first_faces"][arm]
        g = m["winner_groups"]

        def pair(k, g=g):
            return f"{percent(g[k]['forecast'])} / {percent(g[k]['observed'])}"

        lines.append(
            f"| {title} | {percent(g['focal']['forecast'])} | {round(g['focal']['observed'] * 48)}/48 | {pair('highest_visible_rivals')} | {pair('other_rivals')} | {m['four_seat_brier']:.3f} | {percent(m['tied_mode_accuracy'])} |"
        )
    lines += [
        "",
        "| Event by four own turns | Buy forecast / observed | Buy Brier | Settle forecast / observed | Settle Brier |",
        "|---|---:|---:|---:|---:|",
    ]
    for k in ("city", "site", "claimed", "held_at_end", "focal_finished", "rival_finished"):
        a, b = [summary["all_first_faces"][arm]["binary"][k] for arm in ("card", "settlement")]
        lines.append(
            f"| {labels[k]} | {percent(a['forecast'])} / {percent(a['observed'])} | {a['brier']:.3f} | {percent(b['forecast'])} / {percent(b['observed'])} | {b['brier']:.3f} |"
        )
    lines += [
        "",
        "## Choices at each public root",
        "",
        "| Board and exact vertex | Prior Army | Native decision | Native card-minus-settle win estimate | Actual card / settle wins in 8 |",
        "|---|---|---|---:|---:|",
    ]
    for b in BOARDS:
        q = quotes[b]["new"]
        p = q["quote"]
        wins = summary["by_board"][str(b)]["focal_wins"]
        lines.append(
            f"| {b}, vertex {q['target']} | {'Buy' if q['prior_army_buy_card'] else 'Settle'} | {'Buy' if p['buy_card'] else 'Settle'} | {100 * p['margin']:+.1f} pp | {wins['card']} / {wins['settlement']} |"
        )
    w = summary["policy_replay"]
    lines += [
        "",
        f"Across these six selected positions and their 48 paired futures, the new choice won {w['native']['wins']}, compared with {w['previous']['wins']} for the previous Army rule, {w['released']['wins']} for the released waiting-cost rule, and {w['stock']['wins']} for stock v8. The new choice changed the previous Army recommendation on {w['native']['changed_positions_vs_previous']} of the six positions. Selecting these roots for a modeled Army race makes this a conditional comparison.",
    ]
    exp = quotes[998614025]["new"]
    delta = exp["quote"]["margin"]
    decision = "buy" if exp["quote"]["buy_card"] else "settle"
    lines += [
        "",
        f"At vertex 39 on board 998614025, the public model estimated a {100 * delta:+.1f}-point win difference for buying and chose to {decision}. Its rule uses a 12.5-point decision threshold. The historical eight paired futures gave each purchase four wins. The earlier 32-future investigation recorded 24 card-first wins and 20 settlement-first wins. [Original follow-up](../../largest-army-race/depth/README.md)",
        "",
        "| Vertex 39 event by four own turns | Buy forecast / observed | Settle forecast / observed |",
        "|---|---:|---:|",
    ]
    fixed = summary["by_board"]["998614025"]["all_first_faces"]
    for key in ("claimed", "city", "site", "rival_finished"):
        buy, settle = (fixed[arm]["binary"][key] for arm in ("card", "settlement"))
        lines.append(
            f"| {labels[key]} | {percent(buy['forecast'])} / {percent(buy['observed'])} | {percent(settle['forecast'])} / {percent(settle['observed'])} |"
        )
    lines += [
        "",
        f"An independent rerun of vertex 39 reproduced the entire quote and took {summary['independent_timing']['cpu_seconds']:.1f} process CPU seconds and {summary['independent_timing']['wall_seconds']:.1f} wall seconds. These clocks cover the eight public scenario pairs, including all 16 simulated finishes.",
        "",
        "## Reproduction",
        "",
        "Run the commands below from the repository root. Use a clean export of commit `262e7104` with this experiment folder copied into the same relative path, or a checkout with byte-identical tracked stock source. The quote command validates every tracked Python file in the simulator and tools against the commit and verifies the candidate lock. The score command verifies the prior archived inputs and reconstructs the entire table from the six forecasts and native action receipts.",
        "",
        "```sh",
        "PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python docs/experiments/army-purchase-continuations/archive/quote.py --stock-root /path/to/clean-export --workers 2",
        "PYTHONHASHSEED=0 OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 .venv/bin/python docs/experiments/army-purchase-continuations/archive/timing.py --stock-root /path/to/clean-export",
        ".venv/bin/python docs/experiments/army-purchase-continuations/archive/score.py --stock-root /path/to/clean-export",
        "```",
        "",
        "The unweighted per-root secondary scores give each position the same weight after first averaging over its Knight draws. The primary six-root Knight figures above reproduce the earlier draw-weighted observed frequencies. [Paired journal](scored-pairs.jsonl.gz) · [Complete scores](results.json) · [Source fingerprints](source.json)",
        "",
    ]
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stock-root", type=Path, required=True)
    p.add_argument("--out", type=Path, default=HERE)
    a = p.parse_args()
    receipts = json.loads((a.out / "source.json").read_bytes())
    for name, sha in receipts["records_sha256"].items():
        assert digest((a.stock_root / PRIOR / name).read_bytes()) == sha
    assert receipts["quote_script_sha256"] == digest((HERE / "quote.py").read_bytes())
    archived = {r["board"]: r for r in read_rows(a.stock_root / PRIOR / "quotes.jsonl.gz")}
    qmap = {
        b: {"prior": archived[b], "new": json.loads((a.out / f"quote-{b}.json").read_bytes())}
        for b in BOARDS
    }
    records = []
    for row in read_rows(a.stock_root / PRIOR / "pairs.jsonl.gz"):
        if row["board"] not in qmap:
            continue
        assert len(row["futures"]) == 8
        q = qmap[row["board"]]["new"]
        for g in row["futures"]:
            assert (
                g["card"]["deck"] == g["settlement"]["deck"] and g["card"]["first_card"] is not None
            )
            r = {"board": row["board"], "tape": g["seed"], "first_face": g["card"]["first_card"]}
            for arm in ("card", "settlement"):
                r[arm] = outcome(g[arm], q)
            records.append(r)
    assert len(records) == 48 and len({(r["board"], r["tape"]) for r in records}) == 48
    knights = [r for r in records if r["first_face"] == "KNIGHT"]
    assert len(knights) == 22
    summary = {
        "boards": BOARDS,
        "pairs": len(records),
        "knight_pairs": len(knights),
        "by_board": {},
    }
    for b in BOARDS:
        rs = [r for r in records if r["board"] == b]
        q = qmap[b]["new"]
        summary["by_board"][str(b)] = {
            "knights": sum(r["first_face"] == "KNIGHT" for r in rs),
            "focal_wins": {
                arm: sum(r[arm]["winner"] == q["seat"] for r in rs)
                for arm in ("card", "settlement")
            },
        }
        for metric, mode, subrows in (
            ("all_first_faces", "all", rs),
            ("first_face_knight", "KNIGHT", [r for r in rs if r["first_face"] == "KNIGHT"]),
        ):
            summary["by_board"][str(b)][metric] = {
                arm: summarize([(r, arm, mode) for r in subrows], qmap)
                for arm in ("card", "settlement")
            }
    for name, mode, rows in (
        ("all_first_faces", "all", records),
        ("first_face_knight", "KNIGHT", knights),
    ):
        summary[name] = {
            arm: summarize([(r, arm, mode) for r in rows], qmap) for arm in ("card", "settlement")
        }
    summary["policy_replay"] = {}
    for name in ("stock", "released", "previous", "native"):
        wins = changes = 0
        for board in BOARDS:
            q = qmap[board]["new"]
            buys = {
                "stock": False,
                "released": q["released_buy_card"],
                "previous": q["prior_army_buy_card"],
                "native": q["quote"]["buy_card"],
            }
            arm = "card" if buys[name] else "settlement"
            wins += summary["by_board"][str(board)]["focal_wins"][arm]
            changes += int(buys[name] != buys["previous"])
        summary["policy_replay"][name] = {
            "wins": wins,
            "pairs": len(records),
            "changed_positions_vs_previous": changes,
        }
    old = summarize([(r, "card", "KNIGHT") for r in knights], qmap, prior=True)
    summary["previous_knight_card"] = old
    old_published = json.loads((a.stock_root / PRIOR / "summary.json").read_bytes())[
        "evaluated_knight_draws"
    ]
    for k in SHARED:
        for metric in ("observed", "forecast"):
            assert abs(old["binary"][k][metric] - old_published["metrics"][k][metric]) < 1e-10
    summary["equal_position_knight_card"] = {}
    for name, prior in (("previous", True), ("native", False)):
        per_root = [
            summarize(
                [(r, "card", "KNIGHT") for r in knights if r["board"] == b], qmap, prior=prior
            )
            for b in BOARDS
        ]
        summary["equal_position_knight_card"][name] = {
            k: {
                m: fmean(row["binary"][k][m] for row in per_root)
                for m in ("forecast", "observed", "brier")
            }
            for k in SHARED
        }
    records.sort(key=lambda r: (r["board"], r["tape"]))
    raw = "".join(
        json.dumps(r, separators=(",", ":"), sort_keys=True) + "\n" for r in records
    ).encode()
    (a.out / "scored-pairs.jsonl.gz").write_bytes(gzip.compress(raw, mtime=0))
    summary["journal_plaintext_sha256"] = hashlib.sha256(raw).hexdigest()
    timing = json.loads((a.out / "timing.json").read_bytes())
    repeated = qmap[timing["board"]]["new"]["quote"]
    assert timing["quote_sha256"] == digest(
        json.dumps(repeated, separators=(",", ":"), sort_keys=True).encode()
    )
    summary["independent_timing"] = timing
    summary["scorer_sha256"] = digest(Path(__file__).read_bytes())
    summary["quote_sha256"] = {b: digest((a.out / f"quote-{b}.json").read_bytes()) for b in BOARDS}
    (a.out / "results.json").write_text(json.dumps(summary, indent=2) + "\n")
    (a.out / "README.md").write_text(guide(summary, qmap))


if __name__ == "__main__":
    main()
