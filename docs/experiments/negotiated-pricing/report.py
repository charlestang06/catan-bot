"""Authenticate and score all registered games, cash flows and matched opening prices."""

import argparse
import gzip
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OLD = HERE.parent / "dynamic-market-arena"
sys.path.insert(0, str(OLD))
import diagnostics
import score

CONTROL = OLD / "games.jsonl.gz"
CONTROL_HASH = "48290aa5e74efafea4738bdb99a04cad51352fcf19cd281c510b7c1d147ecf66"
PARITY = (32, 37, 42, 47, 48, 53, 58, 63)
OMIT = (0, 1, 6, 16, 18)
STAGES = {"parity": PARITY, "challenger": range(512)}
ARMS = ("incumbent", "challenger")
FROZEN = {
    "candidate_sha256": "bf2fd27310b9c40f05d9e1053562299e76698b0c375abe609e32422a610dd7c9",
    "extended_market": "03ee5899d0778adb6c65f4a543f6da17390d6b226aa66c24fa75af44b804a31e",
    "incumbent_policy": "35d1bcfdbbcb02847cf38687a86290098fa20906399b66f110738d1cbd7861fa",
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def records(path):
    if path.is_dir():
        for stage, indices in STAGES.items():
            for i in indices:
                with gzip.open(path / stage / f"{i:04d}.json.gz", "rt") as f:
                    yield json.load(f)
    else:
        with gzip.open(path, "rt") as f:
            for line in f:
                yield json.loads(line)


def verify(row, old, stage):
    for k in (
        "index",
        "focal",
        "arm",
        "field",
        "roster",
        "profile",
        "board_seed",
        "chance_seed",
        "initial_board_sha256",
        "initial_deck_sha256",
    ):
        require(row[k] == old[k], f"assignment or initial state differs on {k}")
    require(row["stage"] == stage, "unscheduled arm")
    source = row["source"]
    required = {
        **old["source"],
        "files": {**old["source"]["files"], "dynamic_market.py": FROZEN["extended_market"]},
    }
    require(source["control"] == old["source"] and source["runtime"] == required, "runtime differs")
    require(source["candidate_sha256"] == FROZEN["candidate_sha256"], "candidate source differs")
    require(
        source["control"]["files"]["dynamic_trade_policy.py"] == FROZEN["incumbent_policy"],
        "opponent pricing changed",
    )
    require(source["control_archive_sha256"] == CONTROL_HASH, "control source differs")
    require(source["protocol_sha256"] == sha(HERE / "PROTOCOL.md"), "frozen protocol differs")
    require(source["evaluate_sha256"] == sha(HERE / "evaluate.py"), "evaluation harness differs")
    require(len(row["policies"]) == 4, "incomplete roster")
    classes = {
        "stock": "v9.V9Policy",
        "dynamic": "v9.V9Policy",
        "strict": "policy.PlannerPolicy",
        "permissive": "policy.PlannerPolicy",
        "tournament": "human_opponent.HumanTournamentPolicy",
    }
    for seat, p in enumerate(row["policies"]):
        role = row["roster"][seat]
        outgoing = (
            "purchase-market-v2"
            if stage == "challenger" and seat == row["focal"]
            else "purchase-market-v1"
            if role == "dynamic"
            else role
        )
        require(p["seat"] == seat and p["outgoing"] == outgoing, "wrong outgoing seat policy")
        require(
            p["ordinary_and_response"] == "colonist_rl.planner." + classes[role],
            "wrong ordinary/response seat policy",
        )
    require(
        isinstance(row["censored"], bool) and (row["winner"] is None) == row["censored"],
        "invalid terminal result",
    )
    require(row["winner"] is None or row["points"][row["winner"]] >= 10, "winner below threshold")
    first, second = dict(old["rolls"]), dict(row["rolls"])
    common = first.keys() & second.keys()
    require(
        common and len(second) == len(row["rolls"]) and all(first[k] == second[k] for k in common),
        "unmatched dice",
    )
    score.validate_journal(row)
    if stage == "parity":
        for k in old.keys() - {"source", "focal_timing"}:
            require(row[k] == old[k], f"native control parity failed on {k}")
        require(not row["matched_price_probes"], "unexpected parity probe")
    own = [q for q in row["quote_journal"] if q[1] == row["focal"]]
    versions = row["focal_quote_versions"]
    require(len(versions) == len(own) and versions == sorted(versions), "focal version mismatch")
    return len(common)


def measure(row):
    result = Counter()
    retries = defaultdict(list)
    for q in row["quote_journal"]:
        turn, owner, ordinal, _, give, get, _, paid, unlocked = q
        if owner != row["focal"]:
            continue
        retries[turn].append(q)
        if paid is not None:
            result["outgoing_cards_paid"] += sum(give)
            result["outgoing_cards_acquired"] += sum(get)
        if ordinal != 1:
            continue
        result["offer_bearing_turns"] += 1
        k = f"first_{sum(give)}_for_{sum(get)}"
        result[k] += 1
        result[k + "_settled"] += paid is not None
        result[k + "_unlock"] += bool(unlocked)
    for quotes in retries.values():
        first = quotes[0]
        if sum(first[4]) == sum(first[5]) == 1 and first[7] is None:
            result["first_1_for_1_unfilled"] += 1
            result["unfilled_1_for_1_with_a_retry"] += len(quotes) > 1
            result["unfilled_1_for_1_later_filled_same_ask"] += any(
                q[5] == first[5] and q[7] is not None for q in quotes[1:]
            )
            higher = [q for q in quotes[1:] if sum(q[4]) == 2 and q[5] == first[5]]
            result["unfilled_1_for_1_raised_for_same_ask"] += bool(higher)
            result["unfilled_1_for_1_settled_raise_for_same_ask"] += any(
                q[7] is not None for q in higher
            )
    return result


def check_probes(row):
    counts = Counter()
    focal_quotes = [q for q in row["quote_journal"] if q[1] == row["focal"]]
    turns = defaultdict(list)
    versions = {}
    for q, version in zip(focal_quotes, row["focal_quote_versions"], strict=True):
        turns[q[0]].append(q)
        versions[q[0], q[2]] = version
    firsts = {
        t: entries[0]
        for t, entries in turns.items()
        if sum(entries[0][4]) == sum(entries[0][5]) == 1
    }
    probes = row["matched_price_probes"]
    require(
        len(firsts) == len(probes) and set(firsts) == {p["turn"] for p in probes},
        "missing same-position query",
    )
    example = None
    for p in probes:
        t = p["turn"]
        q = firsts[t]
        require(p["version"] == versions[t, 1], "wrong price probe version")
        counts["first_one_for_one_audited"] += 1
        incumbent = p["reference"]
        if incumbent is None or sum(incumbent["give"]) != 2 or incumbent["receive"] != q[5]:
            continue
        ref_paid = incumbent["partner"]
        if ref_paid is not None:
            require([ref_paid, True] in incumbent["replies"], "unwilling reference seller")
        if row["profile"] == "first_accept":
            yes = [s for s, willing in incumbent["replies"] if willing]
            require(
                (ref_paid is None and not yes) or yes == [ref_paid],
                "wrong first-accept reference fill",
            )
        else:
            require(
                {s for s, _ in incumbent["replies"]} == set(incumbent["audience"]),
                "missing reference reply",
            )
        counts["reference_two_for_same_card"] += 1
        cheap_paid = q[7]
        counts["cheaper_quote_settled"] += cheap_paid is not None
        counts["reference_quote_would_settle"] += ref_paid is not None
        if cheap_paid is not None and ref_paid is not None:
            counts["both_filled_one_card_saving"] += 1
            same = cheap_paid == ref_paid
            subset = all(n <= m for n, m in zip(q[4], incumbent["give"], strict=True))
            counts["both_filled_same_seller"] += same
            counts["both_filled_same_seller_and_subset_payment"] += same and subset
            if same and subset and example is None:
                example = {
                    "board_seed": row["board_seed"],
                    "turn": t,
                    "version": p["version"],
                    "proposer": row["focal"],
                    "field": row["field"],
                    "profile": row["profile"],
                    "actual": q,
                    "higher_price_reference": incumbent,
                }
        elif cheap_paid is None:
            counts["cheaper_refused_reference_would_settle"] += ref_paid is not None
            later = [
                r
                for r in turns[t][1:]
                if versions[t, r[2]] == p["version"] and r[5] == q[5] and sum(r[4]) == 2
            ]
            counts["cheaper_refused_same_position_higher_retry"] += bool(later)
            recovered = any(r[7] is not None for r in later)
            counts["cheaper_refused_same_position_higher_retry_settled"] += recovered
            counts["reference_would_fill_after_cheap_refusal_and_retry_recovered"] += (
                ref_paid is not None and recovered
            )
        else:
            counts["cheaper_filled_reference_would_not"] += 1
    return counts, example


def summary(pairs):
    out = score.summarize(pairs)
    # Independently cross-check win intervals, gains/losses and the sign test.
    wins = [
        (a["winner"] == a["focal"], b["winner"] == b["focal"])
        for a, b in pairs
        if not a["censored"] and not b["censored"]
    ]
    gains, losses = sum(not a and b for a, b in wins), sum(a and not b for a, b in wins)
    require(
        (gains, losses) == (out["matched_gains"], out["matched_losses"]), "discordance mismatch"
    )
    require(
        np.isclose(
            out["exact_two_sided_p_on_resolved_pairs"], diagnostics.binomial_test(gains, losses)
        ),
        "incorrect sign test",
    )
    interval = diagnostics.matched_win_interval(pairs, score.RNG_SEED, score.BOOTSTRAPS)
    require(
        np.allclose(interval, out["metrics"]["win"]["paired_95"]), "inconsistent paired interval"
    )
    for k, name in zip(("stock", "dynamic"), ARMS, strict=True):
        out[name + "_censored"] = out.pop(k + "_censored")
        out["latency"][name] = out["latency"].pop(k)
        for m in out["metrics"].values():
            for suffix in ("_total", "_per_game"):
                m[name + suffix] = m.pop(k + suffix)
    extended = [[measure(row) for row in pair] for pair in pairs]
    names = sorted(set().union(*(m.keys() for pair in extended for m in pair)))
    values = np.array(
        [[[m[name] for name in names] for m in pair] for pair in extended], dtype=float
    )
    delta = values[:, 1] - values[:, 0]
    w = score.weights(pairs).astype(float)
    ci = np.quantile(w @ delta / len(pairs), [0.025, 0.975], axis=0)
    for j, name in enumerate(names):
        totals = values[:, :, j].sum(axis=0)
        out["metrics"][name] = {
            **{arm + "_total": int(v) for arm, v in zip(ARMS, totals, strict=True)},
            **{
                arm + "_per_game": float(v / len(pairs))
                for arm, v in zip(ARMS, totals, strict=True)
            },
            "difference_per_game": float(delta[:, j].mean()),
            "paired_95": ci[:, j].tolist(),
        }
    ratios = {}
    for numerator, denominator in (
        ("outgoing_cards_paid", "outgoing_cards_acquired"),
        ("first_2_for_1", "offer_bearing_turns"),
        ("first_2_for_1_settled", "first_2_for_1"),
        ("first_1_for_1_settled", "first_1_for_1"),
    ):
        num, den = values[:, :, names.index(numerator)], values[:, :, names.index(denominator)]
        actual = [
            float(n / d) if d else None
            for n, d in zip(num.sum(axis=0), den.sum(axis=0), strict=True)
        ]
        sample_num, sample_den = w @ num, w @ den
        valid = (sample_den > 0).all(axis=1)
        samples = sample_num[valid] / sample_den[valid]
        ratios[numerator + "_per_" + denominator] = {
            "incumbent": actual[0],
            "challenger": actual[1],
            "difference": actual[1] - actual[0] if None not in actual else None,
            "paired_95": np.quantile(samples[:, 1] - samples[:, 0], [0.025, 0.975]).tolist()
            if len(samples)
            else None,
            "resamples_with_positive_denominators": len(samples),
        }
    out["ratios"] = ratios
    return out


def analyze(input_path):
    require(sha(CONTROL) == CONTROL_HASH, "original archive changed")
    originals, _, _ = score.validate_series(CONTROL, 497620000, 512)
    pairs = []
    audits = []
    checks = []
    probes = Counter()
    example = None
    uninspected_example = None
    common = 0
    signature = None
    archive = []
    stream = records(input_path)
    for stage, indices in STAGES.items():
        for i in indices:
            row = next(stream, None)
            require(row is not None and row["index"] == i, "missing or out-of-order game")
            old = originals[i][1]
            matched = verify(row, old, stage)
            if signature is None:
                signature = row["source"]
            require(signature == row["source"], "source changes within run")
            if stage == "parity":
                checks.append(
                    {
                        "index": i,
                        "field": row["field"],
                        "profile": row["profile"],
                        "focal": row["focal"],
                        "action_trace_sha256": row["action_trace_sha256"],
                        "versions": row["versions"],
                        "matching_rolls": matched,
                    }
                )
            else:
                pairs.append((old, row))
                common += matched
                audited, ex = check_probes(row)
                probes.update(audited)
                audits.append(audited)
                if example is None:
                    example = ex
                if uninspected_example is None and i not in OMIT:
                    uninspected_example = ex
            archive.append(row)
    require(next(stream, None) is None, "extra record")
    require(
        len({a["initial_board_sha256"] for a, b in pairs}) == len(pairs) == 512,
        "physical board count differs",
    )
    return archive, {
        "format": "negotiated-price-v2-v1-1",
        "source": signature,
        "matched_boards": len(pairs),
        "matching_rolls": common,
        "omitted_development_seeds": [497620000 + i for i in OMIT],
        "parity_replays": checks,
        "matched_price_probes": dict(probes),
        "example_first_same_seller_subset_saving": example,
        "example_first_same_seller_subset_saving_omitting_five": uninspected_example,
        "matched_price_probes_omitting_five": dict(
            sum((a for i, a in enumerate(audits) if i not in OMIT), Counter())
        ),
        "bootstrap_resamples": score.BOOTSTRAPS,
        "bootstrap_seed": score.RNG_SEED,
        "analysis_sha256": {
            str(p.name): sha(p) for p in (Path(__file__), OLD / "score.py", OLD / "diagnostics.py")
        },
        "overall": summary(pairs),
        "omitting_five": summary([p for i, p in enumerate(pairs) if i not in OMIT]),
        "fields": {v: summary([p for p in pairs if p[0]["field"] == v]) for v in score.FIELDS},
        "profiles": {
            v: summary([p for p in pairs if p[0]["profile"] == v])
            for v in ("first_accept", "proposer_selects")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--input",
        type=Path,
        required=True,
        help="game directory or complete stage-ordered JSONL.gz",
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    rows, result = analyze(args.input)
    if args.archive:
        with (
            args.archive.open("wb") as f,
            gzip.GzipFile(fileobj=f, filename="", mtime=0, mode="wb") as out,
        ):
            for row in rows:
                out.write(json.dumps(row, sort_keys=True, separators=(",", ":")).encode() + b"\n")
    args.output.write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
