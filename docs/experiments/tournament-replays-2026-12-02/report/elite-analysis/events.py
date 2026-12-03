"""Summarize the anonymized public TwoSheep facts export. Python standard library."""

from collections import Counter, defaultdict
from statistics import median


SEATS = (1, 2, 3, 4)
SNAKE = (1, 2, 3, 4, 4, 3, 2, 1)
RESOURCES = {"wood", "brick", "sheep", "wheat", "ore"}
PIECES = {"road", "settlement", "city"}
ACTORLESS = {"bank_shortage"}


def _seat(value):
    # A boolean in JSON is never a seat, including true == 1 in Python.
    return value if type(value) is int and value in SEATS else None


def _kind(event):
    if isinstance(event, list) and event and isinstance(event[0], str):
        return event[0]
    return "unknown_event"


def _at(event, index):
    return event[index] if isinstance(event, list) and len(event) > index else None


def _setup_boundary(events):
    turn = 0
    pieces = []
    for index, event in enumerate(events):
        kind = _kind(event)
        actor = _seat(_at(event, 1))
        if kind == "build":
            pieces.append((actor, _at(event, 2)))
        elif kind == "production_or_grant" and actor == SNAKE[turn] and turn >= 4:
            continue
        elif kind == "end" and actor == SNAKE[turn]:
            if pieces != [(actor, "settlement"), (actor, "road")]:
                return None
            turn += 1
            pieces = []
            if turn == 8:
                return index + 1
        else:
            return None
    return None


def _outcome(row):
    pairs = row.get("scoresBySeat")
    scores = {}
    if isinstance(pairs, list):
        for pair in pairs:
            if not isinstance(pair, list) or len(pair) != 2:
                continue
            seat, score = pair
            if _seat(seat) and type(score) is int and score >= 0:
                scores[seat] = score
    winner = _seat(row.get("winner"))
    unique_four = len(scores) == 4 and len(pairs) == 4
    checked = bool(unique_four and winner and scores[winner] >= 10 and
                   all(score < scores[winner] for seat, score in scores.items() if seat != winner))
    return {"winner_seat": winner, "scores_by_seat": {str(k): v for k, v in sorted(scores.items())},
            "four_unique_scores_present": unique_four, "winner_agrees_with_scores": checked}


def _basket(value):
    return isinstance(value, list) and bool(value) and all(
        isinstance(card, str) and card in RESOURCES for card in value
    )


def _turn_classification(expected_actor, rolled, actor):
    if actor != expected_actor:
        return "turn_owner_unknown"
    return "post_roll" if rolled else "pre_roll"


def analyze_events(row):
    """Analyze one game; an unverified setup suppresses all post-setup metrics."""
    events = row.get("events") or []
    boundary = _setup_boundary(events)
    kinds = Counter()
    by_actor = defaultdict(Counter)
    subtypes = defaultdict(Counter)
    subtypes_by_actor = defaultdict(lambda: defaultdict(Counter))
    trades = Counter()
    basket_shapes = defaultdict(Counter)
    examples = {}
    first = {}
    first_nonroad = {}
    ambiguous_first = set()
    ambiguous_nonroad = set()
    own_rolls = Counter()
    integrity = Counter()
    active = 1
    rolled = False
    timing_complete = True
    if boundary is not None:
        for index in range(boundary, len(events)):
            event = events[index]
            kind = _kind(event)
            actor = _seat(_at(event, 1))
            slot = str(actor) if actor else ("none" if kind in ACTORLESS else "unknown")
            kinds[kind] += 1
            by_actor[kind][slot] += 1
            if actor is None and kind not in ACTORLESS:
                integrity["unknown_event_actor"] += 1
            example = {"game_id": row["id"], "event_index_zero_based": index, "acting_seat": actor}
            subtype = None
            if kind == "roll":
                if actor:
                    if actor != active or rolled:
                        integrity["turn_sequence_mismatch"] += 1
                        timing_complete = False
                    active, rolled = actor, True
                    own_rolls[actor] += 1
                else:
                    timing_complete = False
            elif kind == "end":
                if actor:
                    if actor != active:
                        integrity["turn_sequence_mismatch"] += 1
                        timing_complete = False
                    active, rolled = actor % 4 + 1, False
                else:
                    timing_complete = False
            elif kind == "build":
                piece = _at(event, 2)
                subtype = piece if isinstance(piece, str) and piece in PIECES else "unknown"
            elif kind == "play_dev":
                card = _at(event, 2)
                subtype = card if isinstance(card, str) else "unknown"
            elif kind == "rob":
                target = _seat(_at(event, 2))
                subtype = "known_other_seat" if target and actor and actor != target else "unknown_or_invalid_counterpart"
            elif kind == "trade":
                target = _at(event, 2)
                if target == "bank":
                    subtype = "bank"
                elif _seat(target) and actor and target != actor:
                    subtype = "domestic_known_pair"
                else:
                    subtype = "unknown_or_invalid_counterpart"
                trades["completed_rows"] += 1
                trades[subtype] += 1
                give, receive = _at(event, 3), _at(event, 4)
                have_baskets = _basket(give) and _basket(receive)
                identical = have_baskets and Counter(give) == Counter(receive)
                if subtype == "bank":
                    if identical:
                        trades["bank_duplicate_baskets"] += 1
                    if have_baskets and not identical and actor is not None:
                        trades["bank_usable_baskets"] += 1
                        basket_shapes["bank"][f"{len(give)}_for_{len(receive)}"] += 1
                        example.update({"other_seat": "bank", "actor_gave": dict(Counter(give)),
                                        "actor_received": dict(Counter(receive))})
                    else:
                        trades["bank_baskets_excluded"] += 1
                elif subtype == "domestic_known_pair":
                    if have_baskets and not identical:
                        trades["domestic_usable_baskets"] += 1
                        basket_shapes["domestic"][f"{len(give)}_for_{len(receive)}"] += 1
                        example.update({"other_seat": target, "actor_gave": dict(Counter(give)),
                                        "actor_received": dict(Counter(receive))})
                    else:
                        trades["domestic_unusable_baskets"] += 1
            if subtype:
                subtypes[kind][subtype] += 1
                subtypes_by_actor[kind][slot][subtype] += 1
                label = f"{kind}/{subtype}"
            else:
                label = kind
            examples.setdefault(label, example)
            if kind in {"build", "buy_dev"} and (actor is None or (kind == "build" and subtype == "unknown")):
                possible = [str(s) for s in ([actor] if actor else SEATS)]
                ambiguous_first.update(s for s in possible if s not in first)
                if not (kind == "build" and subtype == "road"):
                    ambiguous_nonroad.update(s for s in possible if s not in first_nonroad)
            if actor and (kind == "buy_dev" or (kind == "build" and subtype in PIECES)):
                action = "buy_dev" if kind == "buy_dev" else subtype
                if action != "road" or str(actor) not in first:
                    phase = _turn_classification(active, rolled, actor)
                    item = {"type": action, "event_index_zero_based": index, "own_rolls_seen": own_rolls[actor],
                            "phase": phase, "timing_valid": timing_complete and phase != "turn_owner_unknown"}
                    if str(actor) not in ambiguous_first:
                        first.setdefault(str(actor), item)
                    if action != "road" and str(actor) not in ambiguous_nonroad:
                        first_nonroad.setdefault(str(actor), item)
    # If the viewer stopped early, earlier first actions are usable; missing late
    # actions are right censored, not "never built". Do not impute labels.
    end = row.get("sliderAtEnd")
    maximum = row.get("sliderMax")
    terminal = type(end) is int and type(maximum) is int and maximum > 0 and end == maximum
    markers = row.get("explicitOfferRows")
    return {"id": row["id"], "setup_verified": boundary is not None, "first_post_setup_index": boundary,
            "terminal_slider": terminal, "outcome": _outcome(row), "events": dict(kinds),
            "events_by_actor": {k: dict(v) for k, v in by_actor.items()},
            "subtypes": {k: dict(v) for k, v in subtypes.items()},
            "subtypes_by_actor": {k: {s: dict(w) for s, w in v.items()} for k, v in subtypes_by_actor.items()},
            "trades": dict(trades), "usable_trade_basket_card_counts":
            {k: dict(v) for k, v in basket_shapes.items()}, "explicit_offer_or_reply_marker_rows":
            markers if type(markers) is int and markers >= 0 else None,
            "first_build_or_buy": first, "first_nonroad_build_or_buy": first_nonroad,
            "first_action_ambiguous_seats": sorted(ambiguous_first),
            "first_nonroad_ambiguous_seats": sorted(ambiguous_nonroad),
            "integrity": dict(integrity), "examples": examples}


def _merge_counts(games, field, depth):
    def merge(values, levels):
        if levels == 1:
            answer = Counter()
            for value in values:
                answer.update(value)
            return dict(sorted(answer.items()))
        children = defaultdict(list)
        for value in values:
            for key, child in value.items():
                children[key].append(child)
        return {key: merge(group, levels - 1) for key, group in sorted(children.items())}
    return merge([g[field] for g in games], depth)


def _first_summary(games, key):
    by_seat = {}
    for seat in SEATS:
        obs = [g[key][str(seat)] for g in games if str(seat) in g[key]]
        valid = [item for item in obs if item["timing_valid"]]
        by_seat[str(seat)] = {
            "observed": len(obs), "eligible_games": len(games),
            "right_censored_or_unobserved": len(games) - len(obs),
            "type": dict(sorted(Counter(item["type"] for item in obs).items())),
            "phase": dict(sorted(Counter(item["phase"] for item in obs).items())),
            "valid_timing_n": len(valid), "own_rolls_seen_histogram":
                dict(sorted(Counter(item["own_rolls_seen"] for item in valid).items())),
            "median_own_rolls_seen": median([item["own_rolls_seen"] for item in valid]) if valid else None,
        }
    return by_seat


def summarize_events(game_metrics):
    """Combine distinct game analyses. Counts are event rows, never decision opportunities."""
    games = sorted(game_metrics, key=lambda g: g["id"])
    if len({g["id"] for g in games}) != len(games):
        raise ValueError("Duplicate game IDs in the aggregate")
    eligible = [g for g in games if g["setup_verified"]]
    examples = {}
    for game in eligible:
        for key, item in game["examples"].items():
            examples.setdefault(key, item)
    outcomes = [g["outcome"] for g in games]
    markers = [g["explicit_offer_or_reply_marker_rows"] for g in games
               if g["explicit_offer_or_reply_marker_rows"] is not None]
    return {"games": len(games), "setup_verified": len(eligible),
            "terminal_slider": sum(g["terminal_slider"] for g in games),
            "outcomes": {"four_unique_scores_present": sum(o["four_unique_scores_present"] for o in outcomes),
                         "winner_agrees_with_scores": sum(o["winner_agrees_with_scores"] for o in outcomes),
                         "verified_wins_by_seat": dict(sorted(Counter(o["winner_seat"] for o in outcomes
                                                                      if o["winner_agrees_with_scores"]).items()))},
            "events": _merge_counts(eligible, "events", 1), "events_by_actor": _merge_counts(eligible, "events_by_actor", 2),
            "subtypes": _merge_counts(eligible, "subtypes", 2), "subtypes_by_actor": _merge_counts(eligible, "subtypes_by_actor", 3),
            "trades": _merge_counts(eligible, "trades", 1),
            "usable_trade_basket_card_counts": _merge_counts(eligible, "usable_trade_basket_card_counts", 2),
            "explicit_offer_or_reply_markers": {"games_measured": len(markers), "rows": sum(markers)},
            "first_build_or_buy_by_seat": _first_summary(eligible, "first_build_or_buy"),
            "first_nonroad_build_or_buy_by_seat": _first_summary(eligible, "first_nonroad_build_or_buy"),
            "integrity": _merge_counts(eligible, "integrity", 1), "examples": examples}
