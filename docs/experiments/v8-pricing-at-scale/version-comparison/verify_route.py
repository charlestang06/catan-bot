"""Match the published v8 action digest using the v7 prefix and a public winning line."""

import hashlib
import json
from pathlib import Path

import run
import score

HERE = Path(__file__).resolve().parent


def main():
    rows, _ = score.read(HERE / "v7-games.jsonl.gz")
    rivals, _ = score.read(run.PRICING / "games.jsonl.gz")
    run.harness._configure_worker()
    reports = []
    for i, (r, other) in enumerate(zip(rows, rivals, strict=True)):
        new = other["protected"]
        if r["v7"]["trace"] == new["trace"]:
            continue
        encoder = run.harness.encoded
        events = []

        def record(value, events=events, encoder=encoder):
            if isinstance(value, tuple):
                events.append(value)
            return encoder(value)

        run.harness.encoded = record
        try:
            assert run.parent.encode(run.play(i)) == run.parent.encode(r)
        finally:
            run.harness.encoded = encoder
        prefix = hashlib.sha256()
        for event in events:
            prefix.update(encoder(event))
        assert prefix.hexdigest() == r["v7"]["trace"]
        matches = []
        for menu in r["opportunities"]:
            route = menu["winning_route"]
            if not route:
                continue
            pos = next(j for j, e in enumerate(events) if e[0] == menu["version"])
            proposed = [(menu["version"] + j, r["seat"], a) for j, a in enumerate(route)]
            from_prefix = hashlib.sha256()
            for e in [*events[:pos], *proposed]:
                from_prefix.update(encoder(e))
            if from_prefix.hexdigest() == new["trace"]:
                matches.append({"start_version": menu["version"], "menu": menu["menu"],
                                "turn": menu["turn"], "route": route})
        assert matches, "no v7 prefix plus public win matched the entire v8 trace"
        reports.append({"board": r["board"], "v8_trace": new["trace"], "matches": matches})
    (HERE / "route-proof.json").write_text(json.dumps(reports, indent=2) + "\n")


if __name__ == "__main__":
    main()
