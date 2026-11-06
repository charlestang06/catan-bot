"""Make a choice-blind public-only packet from the hash-bound TRAIN selection."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import RESOURCES
from colonist_rl.public_round_forecast import _public_roll_demands


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_judge_packet(selection: list[dict], selection_sha256: str) -> dict:
    """Expose only public before views and opaque IDs, with no selected arm action."""
    cases = []
    for row in selection:
        before = row["before"]
        opaque = hashlib.sha256(
            json.dumps(
                [selection_sha256, row["capture_index"], before],
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()[:16]
        cases.append({"id": opaque, "before": before})
    return {
        "role": "choice_blind_public_review",
        "selection_sha256": selection_sha256,
        "case_count": len(cases),
        "cases": cases,
    }


def _vector(vector) -> str:
    return ", ".join(
        f"{name.lower()} {count}" for name, count in zip(RESOURCES, vector) if count
    ) or "none"


def _card(case: dict) -> str:
    view = view_from_dict(case["before"])
    own = next(player for player in view.players if player.player_id == view.player_id)
    cities = sum(
        building.owner == view.player_id and building.level == 1
        for building in view.buildings
    )
    own_demand = _public_roll_demands(
        view.board, view.buildings, view.robber_tile, view.player_id
    )
    lines = [
        f"## Case {case['id']}",
        "",
        (f"Turn {view.context.turn_number}; public own VP {own.victory_points}; "
         f"hand: {_vector(view.hand)}."),
        (f"Available pieces: {own.settlements_left} settlements, "
         f"{own.cities_left} cities; current own settlements that could be upgraded: {cities}."),
        "",
        "Own fixed-board production by roll (public buildings and current robber):",
        "",
    ]
    for number, (_, production) in enumerate(own_demand, start=2):
        if number != 7 and any(production):
            lines.append(f"- {number}: {_vector(production)}")
    if lines[-1] == "":
        lines.append("- none")
    lines.extend(("", "Exact current legal menu:", ""))
    for index, action in enumerate(view.legal_actions):
        if action.kind == "MARITIME_TRADE":
            description = f"bank give {_vector(action.give)}; receive {_vector(action.receive)}"
        else:
            description = action.kind.lower()
            if action.target is not None:
                description += f" target {action.target}"
        lines.append(f"- {index}: {description}")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    probe_dir = args.probe_dir.expanduser().resolve(strict=True)
    summary = json.loads((probe_dir / "probe-summary.json").read_text())
    selected_path = probe_dir / "selection-first12-root-only.json"
    selection_sha = _sha(selected_path)
    if selection_sha != summary["artifact_sha256"]["selection-first12-root-only.json"]:
        raise ValueError("TRAIN selection artifact hash changed")
    if _sha(probe_dir / "raw-before.jsonl") != summary["artifact_sha256"]["raw-before.jsonl"]:
        raise ValueError("full public before artifact hash changed")
    selection = json.loads(selected_path.read_text())
    packet = build_judge_packet(selection, selection_sha)
    packet_path = probe_dir / "judge-packet.json"
    cards_path = probe_dir / "judge-cards.md"
    if packet_path.exists() or cards_path.exists():
        raise FileExistsError("choice-blind packet already exists")
    packet_path.write_text(json.dumps(packet, sort_keys=True, indent=2) + "\n")
    cards_path.write_text(
        "# Choice-blind public review cards\n\n"
        + "\n".join(_card(case) for case in packet["cases"])
    )
    print(json.dumps({
        "packet": str(packet_path),
        "packet_sha256": _sha(packet_path),
        "cards": str(cards_path),
        "cards_sha256": _sha(cards_path),
        "selection_sha256": selection_sha,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
