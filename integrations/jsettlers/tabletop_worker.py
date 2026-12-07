"""Run the frozen V11 or V13 policy on the four-player JSettlers tabletop protocol."""

import argparse
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def configure():
    if not os.environ.get("COLONIST_V13_EVALUATOR"):
        raise ValueError("Set COLONIST_V13_EVALUATOR to the restored V13 evaluator directory")
    evaluator = Path(os.environ["COLONIST_V13_EVALUATOR"]).expanduser().resolve()
    if not (evaluator / "src/colonist_rl/adapters/native_singleton_buyer.py").is_file():
        raise ValueError(f"Missing released V13 buyer in {evaluator}")
    os.environ.setdefault("COLONIST_COMPACT256_OSP_BRIDGE", str(ROOT / "src/colonist_rl/adapters/osp_catanatron"))
    sys.path[:0] = [str(evaluator / "src"), str(ROOT / "integrations/lanzenbrecher"),
                    str(ROOT / "research/scored-buyer")]
    return evaluator


def score_choice(observer, msg, native_action, ask):
    payable = {move[1]["partner"] for move in msg["legal"] if move[0] == "confirm"}
    answers = msg["state"]["offer"]["answers"]
    if not any(answers.get(str(seat)) == "counter" for seat in payable):
        return native_action, None

    from colonist_rl.adapters.native_counter_price import payable_deals
    from colonist_rl.adapters.native_singleton_buyer import review_menu

    view, quote, willing, counters = observer.prices(msg)
    prices = payable_deals(view, quote, willing, counters)
    if set(prices) != payable:
        raise ValueError("The scorer and the referee disagree about which prices can be paid")
    native = None if native_action == ["cancel"] else prices[native_action[1]["partner"]]
    review = review_menu(view, quote, willing, counters, native, ask)
    choice = review.selection
    wire = ["cancel"] if choice is None else [
        "confirm", {"partner": choice.recipient if choice.proposer == view.player_id else choice.proposer}
    ]
    if wire not in msg["legal"]:
        raise ValueError("Reviewed price left the live desktop menu")
    return wire, review


def scored_worker(incoming, outgoing):
    from colonist_rl.adapters.native_singleton_buyer import VALUE_GPTQ, warm_native_trade
    from tabletop_observer import PublicTable

    package = Path(os.environ["COLONIST_COMPACT256_PACKAGE"]).expanduser().resolve()
    counts = Counter()
    observer = None

    def ask(request):
        return warm_native_trade(model_name=VALUE_GPTQ).ask(request)

    # Keep the original V12 wire stream, including truth packets for its fair
    # replica. The scoring path below separately reconstructs the owner's view.
    with subprocess.Popen([sys.executable, "-B", str(package / "run.py"), "--visits", "256"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1) as native:
        try:
            for line in incoming:
                msg = json.loads(line)
                kind = msg["type"]
                native.stdin.write(line.rstrip("\n") + "\n")
                native.stdin.flush()
                if kind == "step":
                    observer.step(msg)
                    continue
                if kind in ("after", "failure"):
                    print(json.dumps({"type": "v13-tabletop-stats", "game_id": msg["game_id"],
                                      "seat": observer.seat, "finished": kind == "after", **counts}),
                          file=sys.stderr, flush=True)
                    observer = None
                    counts.clear()
                    continue
                reply = json.loads(native.stdout.readline())
                if kind == "handshake" and reply.get("type") == "handshake":
                    if reply["name"] != "lanzenbrecher-ismcts-fair-256it-b16-serial" or reply.get("needs") != "truth":
                        raise ValueError("V13 requires the released fair 256-visit worker")
                    reply = dict(reply, name="compact256-v13-scored-buyer", lean=False)
                elif kind == "before" and reply.get("type") == "ready":
                    observer = PublicTable(msg)
                elif kind == "decide" and reply.get("type") == "decide":
                    if reply.get("game_id") != msg["game_id"] or reply.get("n") != msg["n"]:
                        raise ValueError("Native decision belongs to another game or move")
                    observer.record_main_menu(msg)
                    if msg["state"]["prompt"] == "pick_partner" and reply["action"] in msg["legal"]:
                        choice, review = score_choice(observer, msg, reply["action"], ask)
                        if review is not None:
                            counts[review.status] += 1
                            counts["value_rows"] += review.rows
                            print(json.dumps({"type": "v13-tabletop-review", "game_id": msg["game_id"],
                                              "seat": observer.seat, "n": msg["n"], "native": reply["action"],
                                              "selected": choice, "status": review.status, "rows": review.rows}),
                                  file=sys.stderr, flush=True)
                        reply = dict(reply, action=choice)
                print(json.dumps(reply, separators=(",", ":")), file=outgoing, flush=True)
        finally:
            native.stdin.close()
            try:
                native.wait(timeout=5)
            except subprocess.TimeoutExpired:
                native.kill()
                native.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("policy", choices=("v11", "v13"))
    parser.add_argument("--verify", action="store_true")
    options = parser.parse_args()
    evaluator = configure()
    if options.verify:
        from scored_buyer import verify_installation
        print(json.dumps(verify_installation(evaluator)))
        return
    import torch
    torch.set_num_threads(1)
    if options.policy == "v11":
        from v11_tabletop import run
        return run(sys.stdin, sys.stdout)
    return scored_worker(sys.stdin, sys.stdout)


if __name__ == "__main__":
    raise SystemExit(main())
