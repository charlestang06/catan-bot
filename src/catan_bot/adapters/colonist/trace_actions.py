"""Export the actions and legal menus recorded by the local browser fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from dataclasses import asdict, dataclass
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import BadZipFile, ZipFile

from ...contracts import Action, Observation
from ..observation_io import _envelope, view_from_dict
from .rendered import _control, _ui
from .transitions import verifies_commit
from .ui import UIControl, UIState, UITradeResponse, validate_acknowledgement


class _FixtureHTML(HTMLParser):
    def __init__(self, html: str):
        super().__init__()
        self.links: dict[str, str] = {}
        self.text = {"p": [], "pre": []}
        self._section = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "p" or (tag == "pre" and attrs.get("id") == "browser-observation"):
            self._section = tag
        if tag == "a" and "data-browser-control" in attrs:
            self.links[attrs["href"]] = attrs["data-browser-control"]

    def handle_endtag(self, tag):
        if self._section == tag:
            self._section = None

    def handle_data(self, data):
        if self._section is not None:
            self.text[self._section].append(data)


@dataclass(frozen=True)
class _Frame:
    path: str
    observation: dict
    view: Observation
    ui: UIState
    controls: dict[str, UIControl]
    status: str


def _read_frame(path, html):
    page = _FixtureHTML(html)
    payload = json.loads("".join(page.text["pre"]))
    _envelope(payload, "colonist-rl.rendered-browser-frame")
    observation = payload["observation"]
    view = view_from_dict(observation)
    ui = _ui(payload["ui"])
    if ui.observation_version != view.context.version or ui.phase != view.context.kind:
        raise ValueError("fixture UI and observation disagree")
    raw_controls = [*payload.get("controls", ()), *(s["control"] for s in payload["stages"])]
    controls = {item["control_id"]: _control(item) for item in raw_controls}
    return _Frame(
        path,
        observation,
        view,
        ui,
        {href: controls[key] for href, key in page.links.items()},
        "".join(page.text["p"]),
    )


def _frames(archive):
    logs = [name for name in archive.namelist() if name.endswith(".network")]
    if len(logs) != 1:
        raise ValueError("expected one Playwright trace network log")
    origin = page_id = None
    with archive.open(logs[0]) as source:
        for line in source:
            event = json.loads(line)
            if event.get("type") != "resource-snapshot":
                continue
            snapshot = event["snapshot"]
            content = snapshot["response"]["content"]
            if content["mimeType"].split(";")[0] != "text/html":
                continue
            request = snapshot["request"]
            url = urlsplit(request["url"])
            current = (url.scheme, url.netloc)
            if (
                url.scheme != "http"
                or url.hostname not in ("127.0.0.1", "localhost", "::1")
                or url.username is not None
                or url.password is not None
                or url.query
                or url.fragment
                or request["method"] != "GET"
                or snapshot["response"]["status"] != 200
            ):
                raise ValueError("only successful loopback fixture navigations can be exported")
            if origin is None:
                origin, page_id = current, snapshot["pageref"]
            if current != origin or snapshot["pageref"] != page_id:
                raise ValueError("fixture trace switched pages or origins")
            response = content.get("_file") or f"resources/{content['_sha1']}"
            yield _read_frame(url.path, archive.read(response).decode("utf-8"))


def _actions(archive):
    before = selection = None
    for after in _frames(archive):
        if after.path == f"/{after.view.player_id}":
            if selection is not None:
                raise ValueError("navigation interrupted a staged action")
            if before is not None and after.view.context.version != before.view.context.version:
                raise ValueError("navigation changed game version without an action")
            before = after
            continue
        if before is None or after.path not in before.controls:
            raise ValueError(f"request {after.path!r} has no rendered control in the prior frame")

        control = before.controls[after.path]
        view, action = before.view, control.action
        index = view.legal_actions.index(action)
        seat, operation, *arguments = after.path.strip("/").split("/")
        if (
            seat != str(view.player_id)
            or view.player_id != view.context.actor
            or after.view.player_id != view.player_id
            or before.ui.revision != control.revision
            or after.ui.revision <= before.ui.revision
        ):
            raise ValueError("action request is inconsistent with the acting seat or UI revision")
        expected = (
            [str(view.context.version), str(index)]
            if operation in ("select", "commit")
            else [str(before.ui.revision)]
        )
        if arguments != expected:
            raise ValueError("action request does not match its recorded menu index or revision")
        gesture = {
            "operation": operation,
            "control_id": control.control_id,
            "path": after.path,
            "from_revision": before.ui.revision,
            "to_revision": after.ui.revision,
        }

        if operation == "select":
            if selection is not None or after.view != view or after.ui.selected_action != action:
                raise ValueError("selection did not preserve the position and exact action")
            selection = (before, action, gesture)
            before = after
            continue

        initial, gestures = before, [gesture]
        if selection is not None:
            initial, selected_action, select_gesture = selection
            if operation != "commit" or selected_action != action:
                raise ValueError("confirmation differs from the recorded selection")
            gestures.insert(0, select_gesture)
            selection = None
        if operation in ("commit", "finalize"):
            if not verifies_commit(view, action, after.view):
                raise ValueError(f"missing commitment evidence for {after.path}")
            resolution = "committed"
        elif operation == "post" and action.kind == "OFFER_TRADE":
            old_ids = {row.offer_id for row in before.ui.trade_rows}
            matches = [
                row
                for row in after.ui.trade_rows
                if row.offer_id not in old_ids
                and row.proposer == view.player_id
                and row.give == action.give
                and row.receive == action.receive
            ]
            if len(matches) != 1 or after.view != view:
                raise ValueError("offer did not produce one exact new row with unchanged state")
            resolution = "pending"
        elif operation == "accept" and action.kind == "ACCEPT_TRADE":
            validate_acknowledgement(before.ui, after.ui, view, after.view, action)
            if not any(
                row.offer_id == action.offer_id
                and row.row_id == control.row_id
                and UITradeResponse(view.player_id, "willing") in row.responses
                for row in after.ui.trade_rows
            ):
                raise ValueError("missing willingness marker for the accepted offer")
            resolution = "pending"
        else:
            raise ValueError(f"unsupported fixture action route {after.path}")

        yield {
            "seat": view.player_id,
            "action_index": index,
            "action": asdict(action),
            "observation": initial.observation,
            "gestures": gestures,
            "resolution": resolution,
            "after_version": after.view.context.version,
            "events": [
                asdict(event)
                for event in after.view.events
                if event.sequence > view.context.version
            ],
            "status": after.status,
        }
        before = after
    if selection is not None:
        raise ValueError("fixture trace ended during a staged action")


def review_choices(actions, create_policy, *, selected=None):
    from .seat import BotSeat, move_request

    seats = {}
    for decision, record in enumerate(actions, start=1):
        seat = record["seat"]
        observed = view_from_dict(record["observation"])
        archived_index = record["action_index"]
        if (
            type(record["decision"]) is not int
            or record["decision"] != decision
            or type(seat) is not int
            or seat != observed.player_id
            or type(archived_index) is not int
            or not 0 <= archived_index < len(observed.legal_actions)
            or observed.legal_actions[archived_index] != Action(**record["action"])
        ):
            raise ValueError(f"decision {decision}: inconsistent archived actor or action index")
        if selected is not None and decision not in selected:
            continue
        if seat not in seats:
            seats[seat] = BotSeat(seat, create_policy(seat))
        try:
            reply = seats[seat].handle(move_request(record["observation"], decision))
        except ValueError as error:
            raise ValueError(f"review failed at decision {decision}: {error}") from error
        index = reply["action_index"]
        yield {
            "decision": decision,
            "seat": seat,
            "action_index": index,
            "matches_recorded_action": index == archived_index,
        }


def export_actions(trace_path, *, policy=None):
    """Recover actual actions from recorded controls and preserve their complete menus."""
    trace_path = Path(trace_path)
    with trace_path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
        source.seek(0)
        with ZipFile(source) as archive:
            actions = list(_actions(archive))
    if not actions:
        raise ValueError("trace has no actions")
    for number, record in enumerate(actions, start=1):
        record["decision"] = number
    result = {
        "format": "catan-bot.browser-actions",
        "version": 1,
        "source_file": trace_path.name,
        "source_sha256": digest,
        "outcome": actions[-1]["status"],
        "action_counts": dict(Counter(record["action"]["kind"] for record in actions)),
        "actions": actions,
    }
    if policy is not None:
        from .seat import seat_policy_factory

        with seat_policy_factory(policy) as create_policy:
            result["policy_review"] = {
                "policy": policy,
                "choices": list(review_choices(actions, create_policy)),
            }
    return result


def main(argv=None):
    from .seat import SEAT_POLICIES

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--policy", choices=SEAT_POLICIES, help="also review each decision with this seat policy"
    )
    args = parser.parse_args(argv)
    if args.trace.resolve() == args.output.resolve():
        parser.error("choose an output path separate from the trace archive")
    try:
        playthrough = export_actions(args.trace, policy=args.policy)
        args.output.write_text(
            json.dumps(playthrough, separators=(",", ":")) + "\n", encoding="utf-8"
        )
    except (BadZipFile, OSError, KeyError, TypeError, ValueError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
