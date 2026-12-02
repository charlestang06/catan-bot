from colonist_rl.race_ssl_capture import capture_episode, read_episode, write_episode


def test_capture_roundtrips_public_actions_and_censored_targets(tmp_path):
    episode = capture_episode(board_seed=7, seat=0, arm="raw", max_steps=60)
    out = tmp_path / "excluded.json.gz"
    write_episode(out, episode)
    loaded = read_episode(out)
    assert loaded == episode
    assert loaded.rows
    assert not loaded.terminated
    assert loaded.winner is None
    assert any(row.targets is not None for row in loaded.rows)
    assert all(row.view.bank is None and not row.view.beliefs for row in loaded.rows)
    assert all(row.action is row.view.legal_actions[row.action_index] for row in loaded.rows)
