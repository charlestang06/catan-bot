"""Run the live policies on public observations in the shared match evaluator."""

from collections import Counter
from contextlib import contextmanager
from hashlib import sha256
from os import environ
from pathlib import Path
from time import perf_counter

from ..adapters.colonist.v13_live import v13_live_policy
from ..contracts import RESOURCES, Action
from ..settlement_sites import settlement_exclusion, settlement_site_distances


def runtime_identity():
    """Bind the external evaluation source and the verified native assets."""
    with v13_live_policy() as create:
        identity = create(0).replay_identity
    root = Path(environ["COLONIST_V13_EVALUATOR"]).expanduser() / "src" / "colonist_rl"
    digest = sha256()
    for path in sorted(root.rglob("*.py")):
        digest.update(str(path.relative_to(root)).encode() + b"\0" + sha256(path.read_bytes()).digest())
    return {
        "evaluator": digest.hexdigest(), "native": identity["native"],
        "scorer": {key: value for key, value in identity["scorer"].items() if key != "files"},
    }


def invitation_results(events, seat):
    """Count outcomes once per invitation, including payments at revised prices."""
    menus = {}
    revisions = {}
    for event in events:
        quote = event.quote
        if quote.proposer != seat:
            continue
        qid = quote.quote_id
        if event.kind == "posted":
            menus[qid] = (f"{sum(quote.give)}:{sum(quote.receive)}", set())
        elif event.kind == "counter_selected":
            revisions[event.counter.offer_id] = qid
        elif event.kind == "settled":
            flags = menus[revisions.get(qid, qid)][1]
            flags.add("paid_counter" if qid in revisions else "paid_original")
        elif event.kind in ("willing", "countered", "cancelled", "no_partner"):
            menus[qid][1].add(event.kind)
    counts = {}
    for shape, flags in menus.values():
        counts.setdefault(shape, Counter()).update({"posted", *flags})
    return {shape: dict(row) for shape, row in counts.items()}


class PanelSeat:
    """Convert a single native discard batch to the simulator's per-card actions."""

    def __init__(self, policy):
        self.policy = policy
        self.discards = []
        self.changes = Counter()
        self.buyer_seconds = []
        self.rolls = 0
        self.third_site_roll = None
        self.stranded_rolls = 0
        policy.replay_audit = self._record

    def _record(self, kind, data):
        if kind in ("v13_1_move", "v13_1_offer") and data["native"] != data["selected"]:
            self.changes[data.get("phase", "offer")] += 1
        elif kind in (
            "v13_1_race", "v13_1_rival_win", "offer_search_exclusions",
            "buyer_inventory_conflict", "incoming_trade_inventory_conflict",
        ):
            self.changes[kind] += 1

    def act(self, view):
        if view.context.kind == "TRADE_RESPONSE":
            return self.policy.reply_to_offer(view, allow_counter=True)
        if view.context.kind != "DISCARD":
            action = self.policy.act(view)
            if action.kind == "ROLL":
                self.rolls += 1
                if sum(b.owner == view.player_id for b in view.buildings) == 2 and not settlement_site_distances(
                    view, view.player_id, settlement_exclusion(view.board, view.buildings)
                ):
                    self.stranded_rolls += 1
            if action.kind == "BUILD_SETTLEMENT" and sum(
                b.owner == view.player_id for b in view.buildings
            ) == 2:
                self.third_site_roll = self.rolls
            return action
        if not self.discards:
            batch = self.policy.discard(view)
            self.discards = [
                Action("DISCARD_RESOURCE", resource=name)
                for name, count in zip(RESOURCES, batch.give, strict=True) for _ in range(count)
            ]
        if len(self.discards) != view.context.discard_remaining or self.discards[0] not in view.legal_actions:
            raise ValueError("simulator diverged from the chosen discard batch")
        return self.discards.pop(0)

    def propose_quote(self, view, history):
        return self.policy.propose_quote(view, history)

    def choose_partner(self, view, quote, willing):
        choice = self.choose_deal(view, quote, willing, ())
        return choice.recipient if choice else None

    def choose_deal(self, view, quote, willing, counters):
        payable = tuple(
            c for c in counters if all(h >= n for h, n in zip(view.hand, c.receive, strict=True))
        )
        start = perf_counter()
        result = self.policy.choose_visible_deal(view, quote, willing, payable)
        self.buyer_seconds.append(perf_counter() - start)
        return result


@contextmanager
def panel_seat(name, seat):
    with v13_live_policy(name.removeprefix("colonist-")) as create:
        policy = create(seat)
        if not policy.exact_offers or "checkpoint_sha256" not in policy.replay_identity["scorer"]:
            raise ValueError("Colonist panels require the exact offer worker and approved V13 buyer")
        yield PanelSeat(policy)
