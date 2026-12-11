"""Watch a verified browser seat and execute its legal decisions."""

import argparse
import json
from contextlib import ExitStack
from dataclasses import asdict, replace
from math import isfinite
from time import monotonic, sleep
from urllib.parse import urlsplit
from uuid import uuid4

from ...contracts import Action
from ..calibration import ScreenCalibration
from ..errors import PerceptionError, PerceptionPending
from ..observation_io import observation_to_dict
from .bridge_worker import BLOCKED_INPUT_EXIT, RELOAD_EXIT
from .browser import PlaywrightSession
from .decision import policy_observation
from .rendered import RenderedFixtureReader
from .seat import SEAT_POLICIES, seat_policy_factory
from .staged_execution import PRE_INPUT_STALE, StagedBrowserAdapter
from .turn_preview import TurnPreview
from .ui import UIExecutionResult
from .win_odds import WinOdds


def watch_seat(
    adapter,
    policy,
    *,
    seat,
    max_actions,
    idle_timeout,
    on_idle=None,
    commits_only=False,
    after_action=None,
    handoff=None,
    handoff_after=None,
    stop_at_checkpoint=None,
    on_wait=None,
    recover_advanced_turn=None,
    decision_audit=None,
    on_observation=None,
    on_selected=None,
    replay_archive=None,
):
    """Yield outcomes, with an optional human handback after a stalled decision."""
    if type(max_actions) is not int or max_actions < 1:
        raise ValueError("max_actions must be positive")
    if idle_timeout is not None and (not isfinite(idle_timeout) or idle_timeout <= 0):
        raise ValueError("idle_timeout must be finite and positive when set")

    def idle_deadline():
        return None if idle_timeout is None else monotonic() + idle_timeout

    def wait_for_state():
        sleep(0.1 if deadline is None else min(0.1, max(0, deadline - monotonic())))

    def recover(reason, result=None):
        nonlocal policy, deadline, stalled_since, last_view
        if on_observation is not None:
            on_observation(None)
        policy = handoff(last_view, reason, result)
        adapter.needs_review = False
        deadline = idle_deadline()
        stalled_since = last_view = None
        pending.clear()

    def recover_on_next_turn(view, result):
        nonlocal policy, deadline, stalled_since, last_view
        if recover_advanced_turn is None:
            return False
        resumed = recover_advanced_turn(view, result)
        if resumed is None:
            return False
        policy = resumed
        adapter.needs_review = False
        pending.clear()
        deadline = idle_deadline()
        stalled_since = last_view = None
        return True

    def retry(reason, result=None):
        nonlocal stalled_since
        if on_wait is not None:
            on_wait("reading_board", None, reason)
        now = monotonic()
        if stalled_since is None:
            stalled_since = now
        if handoff is not None and handoff_after is not None and now - stalled_since >= handoff_after:
            recover(reason, result)
        else:
            wait_for_state()

    pending = set()
    deadline = idle_deadline()
    remaining = max_actions
    last_view = stalled_since = None
    last_audited = None
    while remaining:
        while deadline is None or monotonic() < deadline:
            try:
                frame = adapter.observe()
                view = frame.capture.observation
            except PerceptionPending as error:
                if on_observation is not None:
                    on_observation(None)
                if stop_at_checkpoint is not None and not adapter.needs_review and stop_at_checkpoint():
                    return
                retry(str(error))
                continue
            except PerceptionError as error:
                if handoff is None:
                    if replay_archive is not None:
                        replay_archive.record("worker_error", {"reason": str(error)})
                        replay_archive.failure_evidence(adapter.last_replay_evidence, str(error))
                    raise
                recover(str(error))
                continue
            if view.player_id != seat:
                raise PerceptionError("browser switched to a different seat")
            last_view = view
            if on_observation is not None:
                on_observation(view, ui=frame.ui)
            if view.context.kind == "GAME_END":
                return
            if stop_at_checkpoint is not None and not adapter.needs_review and stop_at_checkpoint():
                return
            key = (view.context.version, view.context.offer, view.legal_actions)
            if decision_audit is not None and view.context.actor == seat:
                bound_actions = tuple(
                    control.control.action
                    for control in (*frame.controls, *(stage.control for stage in frame.stages))
                )
                audit_key = (key, view.context.kind, view.context.turn_owner, frame.ui.dialog_stage, bound_actions)
                if audit_key != last_audited:
                    last_audited = audit_key
                    decision_audit("decision_menu", {
                        "version": view.context.version,
                        "context": asdict(view.context),
                        "hand": view.hand,
                        "development": view.development,
                        "buildings": [asdict(piece) for piece in view.buildings],
                        "roads": [asdict(piece) for piece in view.roads],
                        "effective_bank": view.bank,
                        "effective_deck_size": view.development_cards_remaining,
                        "adapter_actions": [asdict(action) for action in view.legal_actions],
                        "policy_actions": [asdict(action) for action in policy_observation(view).legal_actions],
                        "bound_actions": [asdict(action) for action in bound_actions],
                        "dialog_stage": frame.ui.dialog_stage,
                    })
            if view.context.actor == seat and view.legal_actions and key not in pending:
                break
            if on_idle is not None:
                try:
                    if on_idle(view):
                        deadline = idle_deadline()
                except PerceptionError as error:
                    if handoff is None:
                        raise
                    recover(str(error))
                    continue
            stalled_since = None
            if on_wait is not None:
                reason = "waiting for a verified decision" if view.context.actor == seat else "another seat is acting"
                on_wait("waiting_for_turn", None, reason)
            wait_for_state()
        else:
            if handoff is None:
                return
            recover("No further verified decision appeared before the idle deadline")
            continue

        class CurrentPolicy:
            def __init__(self, watched):
                self.expected = policy_observation(watched)
                self.selected = None

            def act(self, current):
                # The staged adapter reads again before handing the menu to the model.
                if current != self.expected:
                    raise PerceptionPending("the watched decision changed before input")
                if replay_archive is not None:
                    replay_archive.record("policy_observation", {"observation": observation_to_dict(current)})
                self.selected = policy.act(current)
                if on_selected is not None:
                    on_selected(current, self.selected)
                if replay_archive is not None:
                    replay_archive.record("policy_selected", {"version": current.context.version, "action": asdict(self.selected) if isinstance(self.selected, Action) else None})
                if decision_audit is not None:
                    decision_audit("decision_selected", {
                        "version": current.context.version,
                        "selected": asdict(self.selected) if isinstance(self.selected, Action) else None,
                    })
                return self.selected

        current_policy = CurrentPolicy(view)
        try:
            outcome = adapter.play_action(current_policy)
        except PerceptionPending as error:
            # The staged executor owns uncertainty after input. An observation or
            # selection that goes stale here can be refreshed without repeating a click.
            reason = str(error) or "The browser decision has not settled"
            intended = None
            if on_selected is not None:
                on_selected(view, None)
            if handoff is not None and current_policy.selected is not None:
                intended = UIExecutionResult(
                    "blocked", current_policy.selected, view.context.version, frame.ui.revision,
                    reason=reason,
                )
            retry(reason, intended)
            continue
        except PerceptionError as error:
            if handoff is None:
                raise
            recover(str(error))
            continue
        if outcome.status == "blocked" and outcome.reason == PRE_INPUT_STALE:
            if on_selected is not None:
                on_selected(view, None)
            retry(outcome.reason, outcome)
            continue
        if outcome.status == "pending":
            pending.add(key)
        if outcome.status in ("blocked", "ambiguous"):
            if on_selected is not None:
                on_selected(view, None)
            if replay_archive is not None:
                replay_archive.failure_evidence(adapter.last_replay_evidence, outcome.reason)
            if recover_on_next_turn(view, outcome):
                continue
        yield outcome
        if outcome.status in ("blocked", "ambiguous"):
            if handoff is None:
                return
            recover(outcome.reason, outcome)
            continue
        if outcome.status != "pending" or not commits_only:
            remaining -= 1
        if after_action is not None:
            try:
                after_action(outcome)
            except PerceptionError as error:
                if recover_on_next_turn(view, replace(outcome, reason=str(error))):
                    continue
                if handoff is None:
                    raise
                recover(str(error), outcome)
        deadline = idle_deadline()
        stalled_since = None


def add_policy_options(parser, *, policies=SEAT_POLICIES):
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--policy", choices=policies, default="v9")
    source.add_argument("--model-factory", help="importable module:callable accepting the seat ID")
    parser.add_argument("--actions", type=int, default=100)
    parser.add_argument("--idle-timeout", type=float, default=15.0)
    parser.add_argument("--headless", action="store_true")


def run_watcher(
    args,
    transport,
    reader,
    *,
    require_all=False,
    max_captures=8,
    persistent_actions=False,
    after_action=None,
    prepare_policy=None,
    on_idle=None,
    terminal_winner=None,
    terminal_score=None,
    human_handoff=None,
    stop_at_checkpoint=None,
    report_waits=False,
    resume_advanced_turn=None,
    publish_preview=None,
    publish_odds=None,
    replay_archive=None,
    raw_policy=None,
    retry_blocked_input=False,
):
    committed = 0
    human_interventions = 0
    completion = {}
    checkpoint_reached = False
    last_report = monotonic()
    audit_run = uuid4().hex if getattr(args, "decision_audit", False) else None
    development_audit = getattr(reader, "development_audit", None)

    def report_decision(status, fields):
        if status == "decision_menu" and callable(development_audit):
            fields = {**fields, "development_evidence": development_audit()}
        print(json.dumps({"status": status, "audit_run": audit_run, **fields}), flush=True)

    def report_wait(status, action, reason):
        nonlocal last_report
        now = monotonic()
        if now - last_report >= 5:
            if replay_archive is not None:
                replay_archive.record("wait", {"status": status, "action": action, "reason": reason})
            if audit_run is None:
                print(json.dumps({"status": status, "action": action, "reason": reason}), flush=True)
            else:
                report_decision(status, {"action": action, "reason": reason})
            last_report = now

    on_wait = report_wait if report_waits or audit_run is not None or replay_archive is not None else None

    def checkpoint():
        nonlocal checkpoint_reached
        checkpoint_reached = stop_at_checkpoint()
        return checkpoint_reached

    with ExitStack() as extras:
        if raw_policy is None:
            create = extras.enter_context(seat_policy_factory(args.policy, args.model_factory))
            raw_policy = create(args.seat)
        odds = None
        if publish_odds is not None:
            odds = WinOdds(
                getattr(raw_policy, "open_win_scorer", None),
                publish_odds, getattr(reader, "handoff_player_names", None),
                record=replay_archive.record if replay_archive is not None else None,
            )
            extras.callback(odds.close)
        adapter = StagedBrowserAdapter(
            transport=transport,
            reader=reader,
            calibration=ScreenCalibration(((1, 0, 0), (0, 1, 0))),
            enabled=True,
            authorized=True,
            max_captures=max_captures,
            action_timeout=args.idle_timeout if require_all else None,
            persistent_actions=persistent_actions,
            handoff_after=human_handoff.after if human_handoff is not None else None,
            progress_timeout=(args.idle_timeout or (12 if report_waits else None)) if persistent_actions else None,
            on_wait=on_wait,
            replay_archive=replay_archive,
            on_frame=odds.observe if odds is not None else None,
        )
        prepare_preview = getattr(raw_policy, "preview_search", None)
        preview = None
        if publish_preview is not None and callable(prepare_preview):
            preview = TurnPreview(prepare_preview, publish_preview)
            extras.callback(preview.close)
        if audit_run is not None and hasattr(raw_policy, "decision_audit"):
            raw_policy.decision_audit = report_decision
        if replay_archive is not None and hasattr(raw_policy, "replay_audit"):
            raw_policy.replay_audit = replay_archive.record
            replay_archive.record("policy_identity", raw_policy.replay_identity)
        finish = getattr(raw_policy, "finish_game", None)

        def recover(view, reason, result):
            nonlocal human_interventions
            if replay_archive is not None:
                replay_archive.record("handoff", {"reason": reason})
                replay_archive.failure_evidence(adapter.last_replay_evidence, reason)
            resumed = human_handoff.recover(raw_policy, view, reason, result)
            human_interventions += 1
            return resumed

        policy = prepare_policy(raw_policy) if prepare_policy is not None else raw_policy

        def recover_advanced_turn(view, outcome):
            try:
                resumed = resume_advanced_turn(
                    raw_policy, view, action=outcome.action,
                    on_wait=lambda reason: report_wait("recovering", outcome.action.kind, reason),
                )
            except PerceptionError:
                return None
            if replay_archive is not None:
                replay_archive.record("recovery", {
                    "reason": outcome.reason, "action": asdict(outcome.action), "version": outcome.starting_version,
                })
            print(json.dumps({
                "status": "recovered_from_verified_state",
                "action": outcome.action.kind,
                "reason": outcome.reason,
                **({"audit_run": audit_run, "version": outcome.starting_version} if audit_run is not None else {}),
            }), flush=True)
            return resumed

        for result in watch_seat(
            adapter,
            policy,
            seat=args.seat,
            max_actions=args.actions,
            idle_timeout=args.idle_timeout,
            on_idle=on_idle,
            commits_only=require_all,
            after_action=after_action,
            handoff=recover if human_handoff is not None else None,
            handoff_after=human_handoff.after if human_handoff is not None else None,
            stop_at_checkpoint=checkpoint if stop_at_checkpoint is not None else None,
            on_wait=on_wait,
            recover_advanced_turn=recover_advanced_turn if resume_advanced_turn else None,
            decision_audit=report_decision if audit_run is not None else None,
            on_observation=preview.observe if preview is not None else None,
            on_selected=preview.show_opening if preview is not None else None,
            replay_archive=replay_archive,
        ):
            action = result.action
            if replay_archive is not None:
                replay_archive.record("execution", {
                    "status": result.status, "action": asdict(action), "version": result.starting_version,
                    "reason": result.reason, "evidence": result.evidence,
                    "observation": observation_to_dict(result.observation) if result.observation is not None else None,
                }, sync=result.status in ("blocked", "ambiguous") or action.kind == "END_TURN")
            trade = {}
            if action.kind in ("OFFER_TRADE", "COUNTER_TRADE", "ACCEPT_TRADE",
                               "FINALIZE_TRADE", "ACCEPT_COUNTER_TRADE"):
                trade = {"evidence": result.evidence}
                if action.offer_id is not None:
                    trade["offer_id"] = action.offer_id
                if any(action.give) and any(action.receive):
                    trade.update(give=action.give, receive=action.receive)
            print(
                json.dumps(
                    {
                        "status": result.status,
                        "action": result.action.kind,
                        "version": result.starting_version,
                        "reason": result.reason,
                        **({"audit_run": audit_run, "evidence": result.evidence} if audit_run is not None else {}),
                        **({"target": result.action.target} if result.action.target is not None else {}),
                        **({"partner": result.action.partner} if result.action.partner is not None else {}),
                        **trade,
                    }
                ),
                flush=True,
            )
            if result.status in ("blocked", "ambiguous") and human_handoff is None:
                if retry_blocked_input and result.status == "blocked" and not adapter.needs_review:
                    return BLOCKED_INPUT_EXIT
                return 2
            committed += result.status == "committed"
        if checkpoint_reached:
            return RELOAD_EXIT
        if callable(finish) and terminal_winner is not None and (winner := terminal_winner()) is not None:
            completion = finish(winner)
    if terminal_winner is not None and (winner := terminal_winner()) is not None:
        report = {"status": "game_end", "winner": winner, "committed": committed, **completion}
        if human_interventions:
            report["human_interventions"] = human_interventions
        if terminal_score is not None and (score := terminal_score()) is not None:
            report["winner_score"] = score
        print(json.dumps(report), flush=True)
        if replay_archive is not None:
            replay_archive.record("game_end", report, sync=True)
            path = replay_archive.finish()
            print(json.dumps({"status": "replay_archived", "path": str(path)}), flush=True)
        return 0
    if require_all and (committed < args.actions or terminal_winner is not None):
        reason = getattr(reader, "pending_reason", None)
        if committed >= args.actions:
            reason = "action limit reached before a verified final score"
        print(
            json.dumps(
                {
                    "status": "incomplete",
                    "committed": committed,
                    "requested": args.actions,
                    "reason": reason or "no further verified guest action before the idle deadline",
                }
            ),
            flush=True,
        )
        return 2
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url", help="local game page with rendered observation and controls")
    parser.add_argument("--seat", type=int, required=True)
    add_policy_options(parser)
    args = parser.parse_args(argv)
    if urlsplit(args.url).hostname not in ("localhost", "127.0.0.1", "::1"):
        parser.error("this command requires a local rendered game page")
    try:
        with PlaywrightSession(url=args.url, headed=not args.headless) as session:
            return run_watcher(args, session.transport, RenderedFixtureReader(session.transport))
    except (ImportError, OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))
