"""Read the explicit visible-state format served by the local browser fixture."""

from __future__ import annotations

import hashlib
import json
from urllib.parse import urlsplit

from ...contracts import Action
from ..capture import CaptureObservation
from ..errors import PerceptionError
from ..observation_io import _envelope, view_from_dict
from .browser import PlaywrightTransport
from .staged_execution import ActionStage, LocatedUIControl, StagedCapture
from .ui import UIControl, UIState, UITradeResponse, UITradeRow

_READ_FRAME = """
panel => {
    function visible(element) {
        if (!element.getClientRects().length) return false;
        for (let node = element; node; node = node.parentElement) {
            const style = getComputedStyle(node);
            if (style.visibility !== "visible" || style.display === "none"
                || Number(style.opacity) === 0 || node.hidden || node.inert) return false;
        }
        return true;
    }
    if (!visible(panel)) throw Error("state panel is not rendered");
    const controls = [];
    for (const el of document.querySelectorAll("[data-browser-control]")) {
        if (!visible(el) || el.matches(":disabled") || el.getAttribute("aria-disabled") === "true")
            continue;
        const rect = el.getBoundingClientRect();
        const x = rect.left + rect.width / 2;
        const y = rect.top + rect.height / 2;
        if (el.contains(document.elementFromPoint(x, y)))
            controls.push([el.getAttribute("data-browser-control"), [x, y]]);
    }
    return {text: panel.innerText, controls};
}
"""


def _control(mapping: dict) -> UIControl:
    return UIControl(**{**mapping, "action": Action(**mapping["action"])})


def _ui(mapping: dict) -> UIState:
    values = dict(mapping)
    if values.get("selected_action") is not None:
        values["selected_action"] = Action(**values["selected_action"])
    if values.get("confirmation") is not None:
        values["confirmation"] = _control(values["confirmation"])
    values["trade_rows"] = tuple(
        UITradeRow(
            **{
                **row,
                "controls": tuple(_control(control) for control in row.get("controls", ())),
                "responses": tuple(UITradeResponse(**item) for item in row.get("responses", ())),
            }
        )
        for row in values.get("trade_rows", ())
    )
    return UIState(**values)


class RenderedFixtureReader:
    """Read a loopback page exposing an observation and action bindings in rendered HTML.

    The browser grabs control centers from the visible DOM. The section and
    hit-testable locations must remain identical around a matching screenshot.
    The page producer is responsible for the accuracy of the rendered evidence.
    """

    def __init__(self, transport: PlaywrightTransport):
        self.transport = transport
        self.origin = self._origin()

    def _origin(self) -> str:
        origin = self.transport._check()
        if urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
            raise PerceptionError("the rendered fixture reader requires a loopback page")
        return origin

    def _sample(self) -> dict:
        if self._origin() != self.origin:
            raise PerceptionError("rendered frame changed origin")
        sample = self.transport.page.locator("pre#browser-observation").evaluate(
            _READ_FRAME,
            timeout=self.transport.timeout_ms,
        )
        if self._origin() != self.origin:
            raise PerceptionError("rendered frame changed origin")
        return sample

    def read(self, screenshot: bytes) -> StagedCapture:
        try:
            sample = self._sample()
            if self.transport.screenshot() != screenshot or self._sample() != sample:
                raise PerceptionError("screen or visible controls changed during the read")
            payload = json.loads(sample["text"])
            _envelope(payload, "colonist-rl.rendered-browser-frame")
            view = view_from_dict(payload["observation"])
            ui = _ui(payload["ui"])
            points = dict(sample["controls"])
            if len(points) != len(sample["controls"]):
                raise PerceptionError("duplicate visible DOM control IDs")
            controls = tuple(
                LocatedUIControl(control, points[control.control_id])
                for control in map(_control, payload.get("controls", ()))
            )
            stages = []
            for item in payload.get("stages", ()):
                control = _control(item["control"])
                stages.append(
                    ActionStage(
                        LocatedUIControl(control, points[control.control_id]),
                        index=item["index"],
                        drag_to=points[item["drop_control_id"]]
                        if "drop_control_id" in item
                        else None,
                    )
                )
            return StagedCapture(
                CaptureObservation(
                    observation=view,
                    verified=True,
                    stable=True,
                    confidence=1.0,
                    screenshot_sha256=hashlib.sha256(screenshot).hexdigest(),
                    target_mode=payload.get("target_mode"),
                ),
                ui,
                controls,
                tuple(stages),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise PerceptionError(
                "invalid rendered evidence or missing actionable control"
            ) from error
