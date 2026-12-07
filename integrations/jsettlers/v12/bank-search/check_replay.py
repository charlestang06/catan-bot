"""Replay seat one's recorded port decision at move 363 with each advertised menu."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from colonist_rl.adapters.compact256_practice import practice_command

JOURNAL_SHA256 = "ac21e0811c9584287e017bc849e368cfc34c7b4d77f939351ff22fa01f2e6fd0"


def replay(records, allow_four):
    original, *events, last = records
    before = dict(original, seat=1, public_practice_observations=True,
                  budget={"decide_ms": 120000, "game_ms": None, "threads": 1, "gpu": True})
    before.pop("jsettlers_first", None)
    if allow_four:
        before["ruleset"] = dict(before["ruleset"], bank_rates="all")
    packets = [{"type": "handshake", "protocol": "osp", "version": 2}, before]
    for decision, step in zip(events[::2], events[1::2], strict=True):
        state = decision["state"]
        if decision["seat"] == 1:
            request = dict(decision)
            if state["prompt"] == "main":
                request["trades"] = {"offer": {"to": [0, 2, 3], "left": None}}
            elif state["prompt"] == "answer_offer":
                request["trades"] = {"counter": {}}
            if decision["n"] == 363 and allow_four:
                request["legal"] = [*request["legal"], *[
                    ["bank_trade", {"give": {"wool": 4}, "get": move[1]["get"]}]
                    for move in request["legal"] if move[0] == "bank_trade"
                ]]
            if len(request["legal"]) > 1 or "trades" in request:
                packets.append(request)
        if decision["n"] == 363:
            break
        packets.append(dict(step, state=state))
    packets.append({key: last[key] for key in ("type", "game_id", "winner", "vp", "truncated", "result")})
    process = subprocess.run(practice_command(), input="".join(json.dumps(p) + "\n" for p in packets),
                             text=True, capture_output=True, timeout=120, check=True)
    answer = json.loads(process.stdout.splitlines()[-1])
    (stats,) = [row for line in process.stderr.splitlines() if line.startswith("{")
                if (row := json.loads(line)).get("type") == "stats"]
    cost = 4 if allow_four else 3
    if (answer["n"] != 363 or answer["action"] != ["bank_trade", {"give": {"wool": cost}, "get": {"ore": 1}}]
            or stats["fallbacks"] or stats["lost"] or stats["rebuilds"]
            or not stats["searches"] or stats["iterations"] != 256 * stats["searches"]):
        raise RuntimeError(f"Unexpected port search result: {answer}, {stats}")
    return {"move": answer["n"], "action": answer["action"], "fallbacks": stats["fallbacks"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("journal", type=Path)
    raw = parser.parse_args().journal.read_bytes()
    if hashlib.sha256(raw).hexdigest() != JOURNAL_SHA256:
        parser.error("Supply the recorded native-port-rate/_botsOnly_1.jsonl fixture")
    records = [json.loads(line) for line in raw.splitlines()]
    print(json.dumps({"best_only": replay(records, False), "all_rates": replay(records, True)}, indent=2))
