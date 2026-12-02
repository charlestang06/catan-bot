"""Join a sealed public-only review to previously hidden v3 TRAIN choices."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _indices(value: object, size: int, label: str) -> list[int]:
    if not isinstance(value, list) or any(
        type(index) is not int or not 0 <= index < size for index in value
    ) or len(value) != len(set(value)):
        raise ValueError(f"invalid {label} legal-root indices")
    return value


def join_review(probe_dir: Path, review_file: Path) -> dict:
    """Validate the review seal before opening root-only arm choices."""
    probe_dir = Path(probe_dir).expanduser().resolve(strict=True)
    review_file = Path(review_file).expanduser().resolve(strict=True)
    packet_path = probe_dir / "judge-packet.json"
    cards_path = probe_dir / "judge-cards.md"
    packet_sha = _sha(packet_path)
    cards_sha = _sha(cards_path)
    review_sha = _sha(review_file)
    review = json.loads(review_file.read_text())
    if review.get("packet_sha256") != packet_sha:
        raise ValueError("sealed review packet hash does not match")
    if review.get("cards_sha256") != cards_sha:
        raise ValueError("sealed review cards hash does not match")
    packet = json.loads(packet_path.read_text())
    if (
        packet.get("role") != "choice_blind_public_review"
        or packet.get("case_count") != len(packet.get("cases", []))
    ):
        raise ValueError("invalid public-only packet")
    packet_cases = packet["cases"]
    packet_ids = [case["id"] for case in packet_cases]
    if len(packet_ids) != len(set(packet_ids)):
        raise ValueError("duplicate public packet IDs")
    judgments = review.get("cases")
    if not isinstance(judgments, list):
        raise TypeError("sealed review cases must be a list")
    by_id = {row.get("id"): row for row in judgments}
    if len(by_id) != len(judgments) or set(by_id) != set(packet_ids):
        raise ValueError("sealed review IDs differ from packet IDs")

    # This is the first point at which the root-only selection is opened.
    selection_path = probe_dir / "selection-first12-root-only.json"
    selection_sha = _sha(selection_path)
    summary = json.loads((probe_dir / "probe-summary.json").read_text())
    if (
        summary["artifact_sha256"][selection_path.name] != selection_sha
        or packet.get("selection_sha256") != selection_sha
    ):
        raise ValueError("selection hash differs from packet or frozen TRAIN summary")
    selection = json.loads(selection_path.read_text())
    expected_cases = []
    for row in selection:
        opaque = hashlib.sha256(_canonical(
            [selection_sha, row["capture_index"], row["before"]]
        ).encode()).hexdigest()[:16]
        expected_cases.append({"id": opaque, "before": row["before"]})
    if packet_cases != expected_cases:
        raise ValueError("public packet differs from the hash-bound selection")

    joined = []
    for row, case in zip(selection, packet_cases):
        judgment = by_id[case["id"]]
        view = view_from_dict(case["before"])
        size = len(view.legal_actions)
        harmful = _indices(
            judgment.get("clearly_harmful_root_indices"), size, "harmful"
        )
        immediate = _indices(
            judgment.get("immediate_win_root_indices"), size, "immediate win"
        )
        root = row["forecast_root_index"]
        static_root = row["static_root_index"]
        if (
            type(root) is not int or not 0 <= root < size
            or type(static_root) is not int or not 0 <= static_root < size
            or not row["changed"] or root == static_root
            or _canonical(asdict(view.legal_actions[root]))
            != _canonical(row["forecast_action"])
        ):
            raise ValueError("root-only selection is inconsistent with public menu")
        selected_harmful = root in harmful
        missed_win = bool(immediate) and root not in immediate
        joined.append({
            "id": case["id"],
            "capture_index": row["capture_index"],
            "forecast_root_index": root,
            "static_root_index": static_root,
            "clearly_harmful_root_indices": harmful,
            "immediate_win_root_indices": immediate,
            "selected_clearly_harmful": selected_harmful,
            "missed_immediate_win": missed_win,
            "rationale": judgment.get("rationale", ""),
        })
    return {
        "role": "v3_choice_blind_review_join",
        "selection_sha256": selection_sha,
        "packet_sha256": packet_sha,
        "cards_sha256": cards_sha,
        "review_prejoin_sha256": review_sha,
        "case_count": len(joined),
        "clearly_harmful_selected_count": sum(
            row["selected_clearly_harmful"] for row in joined
        ),
        "missed_immediate_win_count": sum(row["missed_immediate_win"] for row in joined),
        "gate_pass": all(
            not row["selected_clearly_harmful"] and not row["missed_immediate_win"]
            for row in joined
        ),
        "cases": joined,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-dir", type=Path, required=True)
    parser.add_argument("--review-file", type=Path)
    args = parser.parse_args(argv)
    probe_dir = args.probe_dir.expanduser().resolve(strict=True)
    review_file = args.review_file or probe_dir / "judge-review-prejoin.json"
    joined = join_review(probe_dir, review_file)
    output = probe_dir / "review-join.json"
    if output.exists():
        raise FileExistsError("review join already exists")
    output.write_text(json.dumps(joined, sort_keys=True, indent=2, allow_nan=False) + "\n")
    print(json.dumps({
        "review_join": str(output),
        "review_join_sha256": _sha(output),
        "gate_pass": joined["gate_pass"],
        "clearly_harmful_selected_count": joined["clearly_harmful_selected_count"],
        "missed_immediate_win_count": joined["missed_immediate_win_count"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
