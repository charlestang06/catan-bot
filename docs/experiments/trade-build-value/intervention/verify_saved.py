"""Authenticate saved endpoints and reproduce the three public follow-ups."""
import gzip
import hashlib
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
ANALYSES = {
    "first_road.py": "first-road.json",
    "refused_offer.py": "refused-offer.json",
    "recipient_outcomes.py": "recipient-outcomes.json",
}


def read_rows(filename):
    with gzip.open(HERE / filename, "rt") as stream:
        return list(map(json.loads, stream))


def run():
    subprocess.run([sys.executable, HERE / "study.py", "verify"], check=True)
    for script, filename in ANALYSES.items():
        path = HERE / filename
        saved = path.read_bytes()
        try:
            subprocess.run([sys.executable, HERE / script], check=True)
            assert path.read_bytes() == saved, f"Replayed artifact differed: {filename}"
        finally:
            if not path.exists() or path.read_bytes() != saved:
                path.write_bytes(saved)

    roots = read_rows("roots.jsonl.gz")
    cases = read_rows("cases.jsonl.gz")
    tapes = [t for case in cases for t in case["tapes"]]
    road = json.loads((HERE / "first-road.json").read_bytes())
    refusal = json.loads((HERE / "refused-offer.json").read_bytes())
    filenames = ["manifest.json", "study.py", "roots.jsonl.gz", "cases.jsonl.gz", "summary.json",
                 Path(__file__).name, *ANALYSES.keys(), *ANALYSES.values()]
    verification = {
        "checked_assignments": len(roots),
        "qualifying_roots": len(cases),
        "stored_terminal_outcomes_used_to_recompute_all_summary_statistics":
            sum(len(t["arms"]) for t in tapes),
        "first_root_terminal_traces_rerun_across_all_arms": sum(len(t["arms"]) for t in cases[0]["tapes"]),
        "first_road_followup_terminal_traces_authenticated": len(road["tapes"]),
        "declined_offer_followup_terminal_traces_authenticated": len(refusal["authenticated_terminal_results"]),
        "recomputed_analysis_files_equal_to_saved_bytes": list(ANALYSES.values()),
        "sha256": {name:hashlib.sha256((HERE / name).read_bytes()).hexdigest() for name in filenames},
    }
    (HERE / "verification.json").write_text(json.dumps(verification, indent=2) + "\n")
    print(f"Reproduced {len(cases)} roots' aggregate results and all {len(ANALYSES)} follow-up artifacts.")


if __name__ == "__main__":
    run()
