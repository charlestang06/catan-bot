"""Combine the two independent tests of the exact same full-second treatment."""

import gzip
import hashlib
import json

from analyze import FIELDS, HERE, contrast, published_rows


def main():
    previous = HERE.parents[1] / "v7-parallel-studies" / "trade"
    raw = gzip.decompress((previous / "confirmation-games.jsonl.gz").read_bytes())
    old_meta = json.loads((previous / "confirmation-summary.json").read_bytes())
    assert hashlib.sha256(raw).hexdigest() == old_meta["journal_sha256"]
    old = list(map(json.loads, raw.splitlines()))
    new, new_digest = published_rows()
    for r in old:
        r["cohort"] = 926481
        r["arms"]["full_second"] = r["arms"]["second"]
    for r in new:
        r["cohort"] = 941360
    assert len(old) == len(new) == 256
    rows = old + new
    assert len({r["board"] for r in rows}) == 512

    def summary(subset):
        arms = ("base", "full_second")
        return {
            "boards": len(subset),
            "wins": {a: sum(r["arms"][a]["winner"] == r["seat"] for r in subset) for a in arms},
            "full_second_vs_base": contrast(subset, "full_second", "base"),
        }

    out = {
        "journal_sha256": [old_meta["journal_sha256"], new_digest],
        "pooled": summary(rows),
        "fields": {f: summary([r for r in rows if r["field"] == f]) for f in FIELDS},
        "cohorts": {926481: summary(old), 941360: summary(new)},
    }
    (HERE / "replication.json").write_text(json.dumps(out, indent=2) + "\n")


if __name__ == "__main__":
    main()
