"""Build board-paired records from the native Arena logs and V10 seat receipts."""

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from paired import summarize


GAME = re.compile(
    r"game (\d+) \(\d+ done\): challenger in seat (\d+), winner (.*?), VP ([\d/]+),"
    r" (\d+) rounds, (\d+)s; offers C (\d+) \((\d+) traded\),"
    r" B (\d+) \((\d+) traded, (\d+) with C\); counters C (\d+) B (\d+)"
)


def latency(values):
    values = sorted(round(t * 1000) for t in values)
    count = len(values)
    return {"count": count, "sum_us": sum(values),
            "p95_us": values[(95 * count + 99) // 100 - 1] if count else None,
            "max_us": values[-1] if count else None}


def read_arm(boards, focal, logs):
    rows = {}
    other = "V" if focal == "L" else "L"
    for log in logs:
        receipts = log.with_name(f"{log.stem}-receipts")
        text = log.read_text()
        native = {}
        for line in text.splitlines():
            if "bench-latency " in line:
                item = json.loads(line.split("bench-latency ", 1)[1])
                native[item["assignment"] - 1] = item["latency"]
        for found in GAME.finditer(text):
            game, seat, winner, scores, *numbers = found.groups()
            index, seat = int(game) - 1, int(seat) - 1
            if index % 4 != seat or index in rows:
                raise ValueError(f"Invalid or duplicate assignment {index + 1} in {log}")
            seed = boards[index // 4]
            lineup = "".join(focal if i == seat else other for i in range(4))
            vp = list(map(int, scores.split("/")))
            winner = None if winner == "none" else seat if winner == "challenger" else int(winner[-2]) - 1
            rounds, seconds, c_offers, c_deals, b_offers, b_deals, partners, c_counters, b_counters = map(int, numbers)
            receipt_seed = boards[0] + index
            times = [latency([]) for _ in lineup]
            matched_hash = None
            moves = None
            missing_receipts = []
            for i, bot in enumerate(lineup):
                if winner is None:
                    continue
                if bot != "V":
                    if index in native:
                        times[i] = native[index][i]
                    continue
                receipt = receipts / f"{receipt_seed}-{i}.json"
                if not receipt.is_file():
                    missing_receipts.append(i)
                    continue
                record = json.loads(receipt.read_text())
                seat_stats = record["result"]["seats"][i]
                if record["winner"] != winner or record["vp"] != vp or seat_stats["failures"] or seat_stats["fallbacks"]:
                    raise ValueError(f"Open Seat receipt disagrees for {index + 1} seat {i}")
                if matched_hash is not None and record["board_sha256"] != matched_hash:
                    raise ValueError(f"Open Seat receipt board disagrees for {index + 1} seat {i}")
                matched_hash = record["board_sha256"]
                moves = record["result"]["moves"]
                times[i] = latency(record["decision_ms"])
            row = dict(seed=seed, lineup=lineup, winner=winner, vp=vp, rounds=rounds,
                       steps=moves, game_seconds=seconds, seat=seat, latency=times, trading=[{} for _ in lineup],
                       missing_v10_receipts=missing_receipts,
                       trade_by_role={"focal_offers": c_offers, "focal_settlements": c_deals, "field_offers": b_offers,
                                      "field_settlements": b_deals, "field_settlements_with_focal": partners,
                                      "focal_counters": c_counters, "field_counters": b_counters})
            if matched_hash is not None:
                row["board_sha256"] = matched_hash
            rows[index] = row
    return [rows[index] for index in sorted(rows)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    root = args.directory
    manifest = json.loads((root / "reciprocal.manifest.json").read_text())
    boards = manifest["board_seeds"]
    rows = []
    for focal, field in (("V", "forward"), ("L", "reciprocal")):
        rows.extend(read_arm(boards, focal, sorted(root.glob(f"{field}*.log"))))
    lineups = [
        "".join(focal if seat == i else other for i in range(4))
        for focal, other in (("V", "L"), ("L", "V")) for seat in range(4)
    ]
    analysis = summarize({"boards": boards, "lineups": lineups}, rows)
    for stats in analysis["activity"]:
        games = [r for r in rows if r["lineup"].count(stats["lone"]) == 1 and r["winner"] is not None]
        totals = Counter()
        for game in games:
            totals.update(game["trade_by_role"])
        stats["trade_by_role"] = dict(totals)
        stats["median_game_seconds"] = statistics.median(r["game_seconds"] for r in games) if games else None
    (root / "games.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    (root / "summary.json").write_text(json.dumps(analysis, indent=2) + "\n")


if __name__ == "__main__":
    main()
