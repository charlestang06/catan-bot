"""Compare all original and final-source game records, including action digests."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(before, after, data, source):
    out = {}
    for role in ("smoke", "evaluation"):
        old_dir, new_dir = before/role, after/role
        frozen, current = (json.loads((d/"manifest.json").read_text()) for d in (old_dir,new_dir))
        assert frozen["jobs"] == current["jobs"] and frozen["engine"] == current["engine"]
        for name, digest in current["sha256"].items():
            assert sha((source if name in {"replay.py", "protocol.json"} else data)/name) == digest
        old = sorted(p.name for p in (old_dir/"cases").glob("*.json"))
        new = sorted(p.name for p in (new_dir/"cases").glob("*.json"))
        assert old == new and len(old) == len(current["jobs"])
        digest = hashlib.sha256()
        for filename in old:
            first = (old_dir/"cases"/filename).read_bytes()
            second = (new_dir/"cases"/filename).read_bytes()
            assert first == second, filename
            digest.update(filename.encode()+b"\0"+hashlib.sha256(first).digest())
        assert sha(old_dir/"summary.json") == sha(new_dir/"summary.json")
        out[role] = {
            "identical_paired_case_files": len(old), "identical_game_records": 2*len(old),
            "sorted_filename_and_case_digest_sha256": digest.hexdigest(),
            "identical_summary_sha256": sha(new_dir/"summary.json"),
            "original_manifest_sha256": sha(old_dir/"manifest.json"),
            "final_manifest_sha256": sha(new_dir/"manifest.json"),
            "source_hash_changes": {
                k: {"original": frozen["sha256"][k], "final": v}
                for k,v in current["sha256"].items() if v != frozen["sha256"][k]
            },
        }
    return out


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before", type=Path, default=here/"original-runs")
    parser.add_argument("--after", type=Path, default=here)
    args=parser.parse_args()
    result=verify(args.before,args.after,here.parent,here)
    print(json.dumps(result,indent=2))
