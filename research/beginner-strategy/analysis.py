"""Descriptive readouts for the beginner paper. Each observation retains its board."""

from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
import numpy as np

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
DATA = HERE / "data"
HUMAN = ROOT / "docs/experiments/tournament-replays-2026-12-02/data"
RES = ("wood", "brick", "sheep", "wheat", "ore")
BUY = {
    "BUILD_ROAD": "Road",
    "BUY_DEVELOPMENT_CARD": "Development card",
    "BUILD_SETTLEMENT": "Settlement",
    "BUILD_CITY": "City",
}
COST = {
    "BUILD_ROAD": (1, 1, 0, 0, 0),
    "BUILD_CITY": (0, 0, 0, 2, 3),
    "BUILD_SETTLEMENT": (1, 1, 1, 1, 0),
    "BUY_DEVELOPMENT_CARD": (0, 0, 1, 1, 1),
}
CHANNEL = ("Player", "2:1 port", "3:1 port", "4:1 bank")
PERIODS = ("1–5", "6–10", "11–15", "16–20", "21+")


def readlines(path):
    with gzip.open(path, "rt") as stream:
        return [json.loads(line) for line in stream]


def phase(round_no):
    return PERIODS[min((round_no - 1) // 5, 4)]


def tiles(board, v):
    return [t for t, c in zip(board["tiles"], board["tile_vertices"]) if v in c]


def pips(t):
    return max(0, 6 - abs(7 - t["number"])) if t["number"] else 0


def opening_tables(old, fresh, human, drafts):
    out = {}
    # Distinct human boards, with complete, ordered placements.
    profiles = defaultdict(list)
    grant_order = Counter()
    for game in drafts.values():
        opening = game["opening"]
        grants = opening["seat_four"]
        road = {"wood", "brick"}
        actual = road.issubset(grants["actual_grant"])
        reverse = road.issubset(grants["reverse_grant"])
        grant_order[actual, reverse] += 1
        seq = opening["picks"]
        for s in range(1, 5):
            a, b = [v for v in seq if v["seat"] == s]
            profiles["Tournament", s].append(
                (
                    a["pips"],
                    b["pips"],
                    len(set(a["resources"] + b["resources"]) - {"desert"}),
                    len(b["resources"]) - b["resources"].count("desert"),
                )
            )
    for row in fresh:
        tr = row["paper"]
        s = row["seat"]
        chosen = [tiles(tr["board"], v[2]) for v in tr["setup"] if v[:2] == [s, "BUILD_SETTLEMENT"]]
        a, b = chosen
        profiles["V13", s + 1].append(
            (
                sum(map(pips, a)),
                sum(map(pips, b)),
                len({t["resource"] for t in a + b} - {"DESERT"}),
                sum(t["resource"] in [k.upper() for k in RES] for t in b),
            )
        )
    out["draft"] = [
        dict(
            group=g,
            seat=s,
            games=len(vals),
            first_pips=np.mean(vals, 0)[0],
            second_pips=np.mean(vals, 0)[1],
            resource_types=np.mean(vals, 0)[2],
            starting_cards=np.mean(vals, 0)[3],
        )
        for (g, s), vals in sorted(profiles.items())
    ]
    out["grant_order"] = [
        dict(actual_order_funds_road=a, reverse_order_funds_road=b, games=grant_order[a, b])
        for a in (True, False)
        for b in (True, False)
    ]
    chosen = "-Nrm7BoVvcNpjphoWSgU"
    example = [
        next(g for g in human if g["id"] == chosen)["board"],
        drafts[chosen]["opening"],
    ]
    sequences = Counter()
    milestones = Counter()
    for row in old:
        s = row["seat"]
        moves = row["focal_paid_builds"]
        names = [BUY[m["kind"]] for m in moves[:2]] + ["none"] * 2
        sequences[s + 1, " → ".join(names[:2])] += 1
        for kind in ("BUILD_CITY", "BUILD_SETTLEMENT"):
            first = next((1 + (m["turn"] - 6 - s) // 4 for m in moves if m["kind"] == kind), 9999)
            for turn in range(1, 21):
                milestones[s + 1, BUY[kind], turn] += int(first <= turn)
    out["purchases"] = [
        dict(
            seat=s,
            sequence=k,
            games=v,
            total=sum(n for (seat, _), n in sequences.items() if seat == s),
        )
        for (s, k), v in sorted(sequences.items())
    ]
    out["timing"] = [
        dict(
            seat=s,
            build=k,
            personal_turn=t,
            games=n,
            total=sum(row["seat"] == s - 1 for row in old),
        )
        for (s, k, t), n in sorted(milestones.items())
    ]
    return out, example


def paired_tables(paired):
    out = {}
    out["paired"] = []
    out["first_hand"] = []
    for seat in (0, 3):
        rows = [r for r in paired if r["seat"] == seat]
        assert len(rows) == 64
        for key, label in [
            ("roadgrant", "Wood + brick grant"),
            ("funded", "Hand before rolling"),
            ("first", "Purchased on turn one"),
            ("fourth", "Scoring build by turn four"),
            ("win", "Won the game"),
        ]:
            good = [
                r
                for r in rows
                if all(
                    r[a]["terminated"] and not r[a]["truncated"] for a in ("stock", "alternative")
                )
            ]
            assert len(good) == len(rows)
            a = np.array([int(r["stock"][key]) for r in rows])
            b = np.array([int(r["alternative"][key]) for r in rows])
            delta = b - a
            draws = np.random.default_rng(81347).choice(delta, (10000, len(rows))).mean(axis=1)
            lo, hi = np.percentile(draws, [2.5, 97.5]) * 100
            out["paired"].append(
                dict(
                    seat=seat + 1,
                    outcome=label,
                    stock=int(a.sum()),
                    alternative=int(b.sum()),
                    gains=int((delta > 0).sum()),
                    losses=int((delta < 0).sum()),
                    delta_pp=100 * delta.mean(),
                    low_pp=lo,
                    high_pp=hi,
                    boards=len(rows),
                    changed=sum(r["changed"] for r in rows),
                    stock_pct=100 * a.mean(),
                    alternative_pct=100 * b.mean(),
                )
            )
        if seat == 0:
            for label in (
                "starting hand covered it",
                "first roll covered the shortfall",
                "exchange needed",
                "steal or exchange needed",
                "no paid purchase",
            ):
                out["first_hand"].append(
                    dict(
                        source=label,
                        stock=sum(r["stock"]["source"] == label for r in rows),
                        alternative=sum(r["alternative"]["source"] == label for r in rows),
                        boards=len(rows),
                    )
                )
    return out


def estimates(values, prices_boards, games_playing):
    output = []
    for (cohort, resource, t), points in sorted(values.items()):
        ids = sorted(prices_boards[cohort, t])
        sums = Counter()
        counts = Counter()
        for board, v in points:
            sums[board] += v
            counts[board] += 1
        supported = len(counts) >= 4 and len(points) >= 8
        if supported:
            idx = np.random.default_rng(81347).integers(0, len(ids), (10000, len(ids)))
            num = np.array([sums[i] for i in ids])[idx].sum(axis=1)
            den = np.array([counts[i] for i in ids])[idx].sum(axis=1)
            lo, hi = np.percentile(num[den > 0] / den[den > 0], [2.5, 97.5])
        else:
            lo = hi = None
        output.append(
            dict(
                group=cohort,
                resource=resource,
                rounds=t,
                mean=np.mean([v for _, v in points]) if points else None,
                low=lo,
                high=hi,
                observations=len(points),
                boards=len(counts),
                boards_still_playing=len(ids),
                games_still_playing=len(games_playing[cohort, t]),
                draw=supported,
            )
        )
    return output


def recorded_tables(fresh, human, drafts):
    out = {}
    examples = {}
    price = defaultdict(list)
    fill = defaultdict(list)
    routes = Counter()
    prices_boards = defaultdict(set)
    games_playing = defaultdict(set)
    for g in human:
        game = g["id"]
        rnd = 0
        owner = None
        for e in g["events"][drafts[game]["events"]["first_post_setup_index"] :]:
            if e[0] == "roll":
                owner = e[1]
                rnd += 1
                period = phase(1 + (rnd - 1) // 4)
                prices_boards["Tournament", period].add(game)
                games_playing["Tournament", period].add(game)
            if e[0] == "trade" and e[2] != "bank":
                assert e[1] == owner
                if len(set(e[4])) == 1 and e[3] and set(e[3]) != set(e[4]):
                    price["Tournament", e[4][0], phase(1 + (rnd - 1) // 4)].append(
                        (game, len(e[3]) / len(e[4]))
                    )
    risk = Counter()
    rob = Counter()
    spend = Counter()
    wins_turns = []
    for row in fresh:
        game = row["board_seed"]
        s = row["seat"]
        tr = row["paper"]
        moves = tr["moves"]
        board = tr["board"]
        own = [m for m in moves if m["a"] == s]
        for m in moves:
            if m["k"] == "ROLL":
                period = phase(1 + (m["t"] - 6) // 4)
                prices_boards["V13", period].add(game)
                games_playing["V13", period].add((game, s))
        neighbors = defaultdict(set)
        for a, b in board["edges"]:
            neighbors[a].add(b)
            neighbors[b].add(a)
        for i, m in enumerate(moves):
            t = m["t"]
            period = phase(1 + (t - 6) // 4)
            if m["a"] != s:
                continue
            if m["k"] == "END_TURN" and m["sites"]:
                for site, threat in m["sites"]:
                    status = "Game ended"
                    for nxt in moves[i + 1 :]:
                        if nxt["a"] == s and nxt["k"] == "ROLL":
                            status = "Still open"
                            break
                        if nxt["a"] != s and nxt["k"] == "BUILD_SETTLEMENT":
                            if nxt["v"] == site:
                                status = "Claimed"
                                break
                            if nxt["v"] in neighbors[site]:
                                status = "Blocked next door"
                                break
                    risk[threat, status] += 1
            if m["k"] == "MOVE_ROBBER":
                victims = {v for _, v in m["options"] if v is not None}
                if len(victims) >= 2:
                    top_score = max(m["scores"])
                    leaders = {j for j, x in enumerate(m["scores"]) if x == top_score}
                    if leaders & victims and victims - leaders:
                        unique = "Sole leader" if len(leaders) == 1 else "Tied leaders"
                        rob[
                            unique,
                            (
                                "Leader"
                                if m["victim"] in leaders
                                else "Other rival"
                                if m["victim"] is not None
                                else "No steal"
                            ),
                        ] += 1
                        if (
                            "robber" not in examples
                            and len(leaders) == 1
                            and m["victim"] is not None
                        ):
                            examples["robber"] = [game, s, board, m]
            if m["k"] in BUY and not m.get("free"):
                band = (
                    "2–3"
                    if m["vp"] < 4
                    else "4–5"
                    if m["vp"] < 6
                    else "6–7"
                    if m["vp"] < 8
                    else "8+"
                )
                spend[band, BUY[m["k"]]] += 1
            if m["k"] == "MARITIME_TRADE":
                ratio = sum(m["give"]) / sum(m["get"])
                assert ratio in (2, 3, 4)
                routes[period, ("Port" if m["ports"] else "No port"), CHANNEL[int(ratio) - 1]] += 1
        for d in tr["deals"]:
            if d["owner"] != s:
                continue
            period = phase(1 + (d["t"] - 6) // 4)
            get = d["get"]
            payment = d["payment"]
            if sum(v > 0 for v in get) == 1:
                idx = next(i for i, v in enumerate(get) if v)
                filled = bool(payment and payment[2][idx])
                fill["V13", RES[idx], period].append((game, int(filled)))
            if payment:
                _, give, get = payment
                routes[period, ("Port" if d["ports"] else "No port"), "Player"] += 1
                if sum(v > 0 for v in get) == 1:
                    idx = next(i for i, v in enumerate(get) if v)
                    price["V13", RES[idx], period].append((game, sum(give) / sum(get)))
                if (
                    "trade" not in examples
                    and d["ports"]
                    and len([x for x in give if x]) == 1
                    and sum(get) == 1
                ):
                    target = next(i for i, v in enumerate(get) if v)
                    subsequent = [m for m in own if m["t"] == d["t"] and m["k"] in BUY]
                    same_turn = [
                        v
                        for v in tr["deals"]
                        if v["owner"] == s and v["t"] == d["t"] and v["payment"]
                    ]
                    # Demand a single deal and the next build hand to verify the transition.
                    after = [h - g + r for h, g, r in zip(d["hand"], give, get)]
                    partner_turn = [
                        m
                        for m in moves
                        if m["a"] == payment[0] and m["k"] in BUY and m["t"] > d["t"]
                    ]
                    if (
                        len(same_turn) == 1
                        and subsequent
                        and subsequent[0]["h"] == after
                        and d["hand"][target] < COST[subsequent[0]["k"]][target]
                        and any(
                            h
                            >= (
                                2
                                if RES[i].upper() in d["ports"]
                                else 3
                                if "any" in d["ports"]
                                else 4
                            )
                            for i, h in enumerate(d["hand"])
                            if i != target
                        )
                    ):
                        examples["trade"] = [game, s, d, after, subsequent[0], partner_turn[:1]]
        if row["won"]:
            crossings = {}
            for i, m in enumerate(own):
                last = i + 1 == len(own)
                next_public = row["final_public"][s]["public_vp"] if last else own[i + 1]["vp"]
                next_score = row["final_actual_vp"][s] if last else own[i + 1]["true_vp"]
                hidden_delta = (next_score - next_public) - (m["true_vp"] - m["vp"])
                assert hidden_delta in (0, 1) and (
                    not hidden_delta or m["k"] == "BUY_DEVELOPMENT_CARD"
                )
                gain = int(m["k"] in ("BUILD_CITY", "BUILD_SETTLEMENT")) + hidden_delta
                for kind in ("road", "army"):
                    for h in row[kind + "_award_history"]:
                        same = h["turn"] == m["t"] and h["actor"] == s
                        if kind == "road":
                            same = same and h["action"] == m["k"] and h["target"] == m.get("v")
                        else:
                            same = same and m["k"] == "PLAY_KNIGHT_CARD"
                        if same:
                            gain += 2 * (int(h["after"] == s) - int(h["before"] == s))
                before = m["true_vp"]
                after = before + gain
                for target in (9, 10):
                    if before < target <= after:
                        crossings[target] = (m["t"], m["k"], before, after)
                    if after < target <= next_score:
                        crossings[target] = (m["t"], "OFF_TURN_AWARD", after, next_score)
            assert set(crossings) == {9, 10}
            wins_turns.append((game, s, list(dict.fromkeys(crossings.values()))))
    out["risk"] = [
        dict(rival_distance=t, status=k, opportunities=risk[t, k])
        for t in ("direct", "one road", "farther")
        for k in ("Still open", "Claimed", "Blocked next door", "Game ended")
    ]
    out["robber"] = [
        dict(leader=t, victim=k, decisions=rob[t, k])
        for t in ("Sole leader", "Tied leaders")
        for k in ("Leader", "Other rival", "No steal")
    ]
    out["spend"] = [
        dict(visible_points=t, purchase=k, purchases=spend[t, k])
        for t in ("2–3", "4–5", "6–7", "8+")
        for k in BUY.values()
    ]
    out["channels"] = [
        dict(rounds=t, access=a, channel=k, exchanges=routes[t, a, k])
        for t in PERIODS
        for a in ("Port", "No port")
        for k in CHANNEL
    ]

    for resource in RES:
        for period in PERIODS:
            for group in ("Tournament", "V13"):
                price.setdefault((group, resource, period), [])
            fill.setdefault(("V13", resource, period), [])
    out["price"] = estimates(price, prices_boards, games_playing)
    out["fill"] = estimates(fill, prices_boards, games_playing)
    out["last_points"] = [
        dict(board=g, seat=s + 1, source=m, turn=t, from_points=a, to_points=b)
        for g, s, seq in wins_turns
        for t, m, a, b in seq
    ]
    examples["closing"] = next(
        ((g, s, seq) for g, s, seq in wins_turns if len(seq) >= 2 and seq[-1][0] == seq[-2][0]),
        next(iter(wins_turns), None),
    )
    if examples["closing"]:
        game, seat, seq = examples["closing"]
        tape = next(r["paper"] for r in fresh if r["board_seed"] == game and r["seat"] == seat)
        examples["closing"] = [game, seat, seq, tape]
    return out, examples


def archived_finishes(old):
    out = {}
    claims = Counter(c["threat"] for game in old for c in game["settlement_claims"])
    out["claims"] = [
        dict(rival_distance=label, settlements=claims[key])
        for key, label in (("direct", "direct"), ("one_road", "one road"), (None, "farther"))
    ]
    # Retained terminal actions throughout the 752 games; ambiguity is explicit.
    finishes = Counter()
    award = Counter()
    for r in old:
        for k in ("road", "army"):
            hist = r[k + "_award_history"]
            claimed = [x for x in hist if x["after"] is not None]
            if claimed:
                award[k, "Awarded"] += 1
                award[k, "Changed holder"] += int(len({x["after"] for x in claimed}) > 1)
        if not r["won"]:
            continue
        s = r["seat"]
        t = r["final_table_turn"]
        moves = [m for m in r["focal_paid_builds"] if m["turn"] == t]
        titles = [
            k
            for k in ("road", "army")
            if any(v["turn"] == t and v["after"] == s for v in r[k + "_award_history"])
        ]
        if titles:
            key = " + ".join(k.title() for k in titles) + " award"
        elif moves:
            key = BUY[moves[-1]["kind"]]
        else:
            key = "Other finish"
        finishes[key] += 1
    out["finish"] = [dict(route=k, wins=n) for k, n in finishes.most_common()]
    out["awards"] = [
        dict(award=k, awarded=award[k, "Awarded"], changed_holder=award[k, "Changed holder"])
        for k in ("road", "army")
    ]
    return out


def metrics():
    old = readlines(DATA / "released.jsonl.gz")
    fresh = readlines(DATA / "observed.jsonl.gz")
    paired = readlines(DATA / "pairs.jsonl.gz")
    human = readlines(HUMAN / "champs-s35-d1.jsonl.gz")[1:]
    drafts = {g["id"]: g for g in readlines(HUMAN / "champs-s35-d1-openings.jsonl.gz")}
    out, opening = opening_tables(old, fresh, human, drafts)
    recorded, examples = recorded_tables(fresh, human, drafts)
    examples["opening"] = opening
    out.update(paired_tables(paired))
    out.update(recorded)
    out.update(archived_finishes(old))
    return out, examples
