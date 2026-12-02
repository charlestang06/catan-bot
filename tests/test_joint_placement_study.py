import pytest

from tools.joint_placement_study import validate_pair


def _game(target=7, rolls=((8, 3), (9, 6)), trace="city4"):
    return {
        "first_pick": target,
        "rolls": rolls,
        "trace_sha256": trace,
        "setup": (),
        "winner": 0,
        "focal_vp": 10,
    }


def test_placement_pair_checks_shared_dice_even_after_picks_diverge():
    raw = _game()
    recipe = _game(8, ((8, 3),))
    validate_pair(raw, recipe)
    with pytest.raises(ValueError, match="shared rolls"):
        validate_pair(raw, _game(8, ((8, 4),)))


def test_unchanged_pick_requires_the_exact_full_trace():
    validate_pair(_game(), _game())
    with pytest.raises(ValueError, match="unchanged first pick"):
        validate_pair(_game(), _game(trace="city5"))
