"""Only anonymized public A/B data may enter the pilot decision review."""


def _packet():
    from dataclasses import asdict

    from tools.render_opening_case import _digest
    from tools.second_settlement_counterfactual import capture_second_root

    root = capture_second_root(7, 3)
    view = asdict(root.view)
    raw, alternative = root.candidate_indices[:2]
    return {
        "format": "second-settlement-h-blind-packet/1",
        "role": "H_PILOT",
        "manifest_sha256": "a" * 64,
        "source_public_root_pairs_sha256": "b" * 64,
        "review_prompt": "Review both options on the public board.",
        "cases": [
            {
                "case_token": "c" * 24,
                "public_observation": view,
                "public_observation_sha256": _digest(view),
                "ordered_menu_sha256": _digest(view["legal_actions"]),
                "options": {"A": raw, "B": alternative},
            }
        ],
    }


def test_blind_renderer_draws_only_public_options_without_arm_hints():
    from tools.render_blind_h_panel import render_packet

    page = render_packet(_packet())
    assert "Option A" in page and "Option B" in page
    assert "Catan board" in page
    assert "raw_index" not in page
    assert "candidate_indices" not in page
    assert "Chosen" not in page
    assert "winner" not in page
    assert "board_seed" not in page


def test_blind_renderer_rejects_extra_fields_and_tampered_menu():
    import pytest

    from tools.render_blind_h_panel import render_packet

    packet = _packet()
    packet["cases"][0]["raw_index"] = packet["cases"][0]["options"]["A"]
    with pytest.raises(ValueError, match="blind|field"):
        render_packet(packet)
    del packet["cases"][0]["raw_index"]
    packet["cases"][0]["ordered_menu_sha256"] = "d" * 64
    with pytest.raises(ValueError, match="menu|digest"):
        render_packet(packet)


def test_blind_renderer_cli_requires_exact_packet_bytes(tmp_path):
    import hashlib
    import json

    import pytest

    from tools.render_blind_h_panel import main

    source = tmp_path / "blind.json"
    source.write_text(json.dumps(_packet()))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    output = tmp_path / "blind.html"
    main(["--packet", str(source), "--packet-sha256", digest, "--output", str(output)])
    assert output.exists()
    with pytest.raises(ValueError, match="SHA-256"):
        main(
            [
                "--packet",
                str(source),
                "--packet-sha256",
                "0" * 64,
                "--output",
                str(tmp_path / "wrong.html"),
            ]
        )
