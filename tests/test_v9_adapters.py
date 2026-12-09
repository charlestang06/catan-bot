"""Exercise the shipped V9 policy across adapter boundaries with real game views."""

import hashlib
import io
import json

from PIL import Image

from catan_bot.adapters.calibration import ScreenCalibration
from catan_bot.adapters.capture import AnnotatedCaptureReader
from catan_bot.adapters.colonist.execution import BrowserAdapter
from catan_bot.adapters.observation_io import observation_to_dict, view_from_dict
from catan_bot.adapters.physical import PhysicalBoardAdapter
from catan_bot.planner.v9 import V9Policy
from catan_bot.simulator import FourPlayerGame


def capture_reader(view, color="white"):
    image = io.BytesIO()
    Image.new("RGB", (4, 4), color).save(image, format="PNG")
    photo = image.getvalue()
    annotation = {
        "format": "colonist-rl.capture",
        "version": 1,
        "verified": True,
        "stable": True,
        "confidence": 1.0,
        "screenshot_sha256": hashlib.sha256(photo).hexdigest(),
        "observation": observation_to_dict(view),
    }
    return photo, AnnotatedCaptureReader([annotation])


def test_v9_plays_simulator_views_through_json_capture_and_physical_adapters(tmp_path):
    # Bounded compatibility smoke, not a policy-strength comparison.
    game = FourPlayerGame(max_steps=40, corrected_topology=True)
    view = game.reset(seed=7)
    policies = [V9Policy() for _ in range(4)]
    contexts, actors = set(), set()
    photo_path = tmp_path / "board.png"
    for _ in range(40):
        restored = view_from_dict(json.loads(json.dumps(observation_to_dict(view))))
        photo, reader = capture_reader(restored)
        photo_path.write_bytes(photo)
        captured = reader.read(photo).observation
        physical = PhysicalBoardAdapter(reader=reader).read_photo(photo_path).observation
        assert restored == captured == physical == view
        assert physical.development_cards_remaining is not None
        contexts.add(view.context.kind)
        actors.add(view.player_id)
        action = policies[physical.player_id].act(physical)
        assert action in view.legal_actions
        result = game.step(action)
        if result.terminated or result.truncated:
            break
        view = result.observation
    assert actors == {0, 1, 2, 3}
    assert {"BUILD_INITIAL_SETTLEMENT", "BUILD_INITIAL_ROAD", "PLAY_TURN"} <= contexts


def test_browser_executes_a_real_v9_roll_and_verifies_simulator_transition():
    game = FourPlayerGame(corrected_topology=True)
    before = game.reset(seed=7)
    policy = V9Policy()
    while before.context.kind != "PLAY_TURN":
        before = game.step(policy.act(before)).observation
    action = policy.act(before)
    assert action.kind == "ROLL"
    after = game.step(action).observation
    before_photo, before_reader = capture_reader(before)
    after_photo, after_reader = capture_reader(after, "black")

    class Reader:
        def read(self, photo):
            reader = before_reader if photo == before_photo else after_reader
            return reader.read(photo)

    class Transport:
        def __init__(self):
            self.clicks = []
            self.photos = iter((before_photo, after_photo))

        def screenshot(self):
            return next(self.photos)

        def click(self, x, y):
            self.clicks.append((x, y))

    transport = Transport()
    adapter = BrowserAdapter(
        calibration=ScreenCalibration(((1, 0, 100), (0, 1, 100))),
        transport=transport,
        reader=Reader(),
        enabled=True,
        authorized=True,
        controls={action: (20, 30)},
    )
    assert adapter.execute(before, action) == after
    assert transport.clicks == [(20, 30)]
    assert not adapter.needs_review
