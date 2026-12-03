"""Score observed human choices on the exact legal settlement menus of replayed drafts.

From the project worktree: .venv/bin/python score.py facts.jsonl --out results.json
Pass --repo /path/to/checkout when running from elsewhere.
"""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean, median
import subprocess
import sys


SNAKE = (1, 2, 3, 4, 4, 3, 2, 1)
FIXTURE = "-NrqMyIjUkStdkp6r89N"


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def initialize(repo, use_funded):
    global trusted, brazil, recipe, raw_policy, slate, Building, Road, ZERO, RESOURCES, funded
    from importlib.util import module_from_spec, spec_from_file_location
    here = Path(repo) / "docs/experiments/competitive-opening-2026-12-02"
    sys.path.insert(0, str(Path(repo) / "src"))
    sys.path.insert(0, str(here))
    spec = spec_from_file_location("tournament_trusted_opening_audit", here / "d1/audit.py")
    trusted = module_from_spec(spec)
    spec.loader.exec_module(trusted)
    import audit_brazil_final as brazil
    from colonist_rl.contracts import Building, Road, ZERO, RESOURCES
    from colonist_rl.multi_plan_policy import MultiPlanPolicy, recipe_placement as recipe
    from colonist_rl.planner.opening_position_value import opening_slate as slate
    raw_policy = MultiPlanPolicy()
    funded = None
    if use_funded:
        path = Path(repo) / "docs/experiments/fifth-opening-candidate/fallback.py"
        spec = spec_from_file_location("tournament_frozen_funded_fallback",path)
        funded = module_from_spec(spec)
        spec.loader.exec_module(funded)


def board_of(raw):
    tiles = sorted(raw["tiles"], key=lambda t: (t[1], t[0]))
    positions = [(2*t.q+t.r, 3*t.r) for t in trusted.BoardSpec.standard().tiles]
    require([tuple(t[:2]) for t in tiles] == positions, "unexpected terrain center or order")
    rows = defaultdict(list)
    for x, y, terrain, number in tiles:
        require(type(x) is int and type(y) is int and type(number) is int, "invalid tile")
        require((terrain == "desert") == (number == 0), "invalid desert/token")
        rows[y].append((terrain.upper(), number))
    ports = [{"resource": None if r == "generic" else r.upper(), "vertices": (a,b)}
             for r,a,b in raw["ports"]]
    return trusted.add_ports(trusted.board_from_rows(list(rows.values())), ports)


def snapshots(first, all_eight, colors):
    stages = []
    for group, prefix in (("buildings", "settlement-def-"), ("roads", "road-def-")):
        by_stage = []
        for state, n in ((first, 4), (all_eight, 8)):
            pieces = state[group]
            require(state["at"] == 2*n and len(pieces) == n, "incorrect setup snapshot")
            require(all(isinstance(k, str) and k.startswith(prefix) and k[len(prefix):]
                        and type(x) is int and type(y) is int for k,x,y in pieces), "invalid piece")
            require(len({(x,y) for _,x,y in pieces}) == n, "duplicate piece")
            by_stage.append({(k[len(prefix):], (x,y)) for k,x,y in pieces})
        a,b = by_stage
        require(a.issubset(b), "changed first-round placement")
        rounds = [dict(a), dict(b-a)]
        require(len(rounds[0]) == len(rounds[1]) == 4 and rounds[0].keys() == rounds[1].keys(), "seat multiplicity")
        stages.append(rounds)
    known = set(stages[0][0])
    require(known == set(stages[1][0]), "settlement and road owners disagree")
    require(isinstance(colors, list) and len(colors) == 4, "missing seat colors")
    seen = [c for c in colors if c in known]
    require(len(seen) == len(set(seen)) and len(seen)>=3, "ambiguous seat colors")
    if len(seen) == 3:
        unused, = known - set(seen)
        colors = [c if c in known else unused for c in colors]
    return ([(seat, stages[0][i//4][colors[seat-1]], stages[1][i//4][colors[seat-1]])
             for i,seat in enumerate(SNAKE)], len(seen))


def opening_log(events):
    # Keep only the reported setup prefix. Outcomes and midgame events never enter a score.
    cut = next((i for i,e in enumerate(events) if e and e[0] == "roll"), None)
    require(cut is not None, "absent opening boundary")
    pre = events[:cut]
    require(all(isinstance(e, list) and len(e)>=2 and type(e[1]) is int for e in pre), "unknown setup actor")
    require([(e[1],e[2]) for e in pre if e[0]=="build"] ==
            [(s,k) for s in SNAKE for k in ("settlement", "road")], "build log is not snake order")
    require([e[1] for e in pre if e[0]=="end"] == list(SNAKE), "turn log is not snake order")
    granted = defaultdict(Counter)
    for e in pre:
        if e[0] == "production_or_grant":
            require(e[1] in SNAKE and all(r.upper() in RESOURCES for r in e[2:]), "bad grant event")
            granted[e[1]].update(r.upper() for r in e[2:])
    return granted


def rank(scores, expert):
    x = scores[expert]
    return {"rank": 1+sum(value>x for value in scores.values()), "ties": sum(value==x for value in scores.values())}


def score_game(row):
    try:
        board = board_of(row["board"])
        draft, direct = snapshots(row["firstFour"], row["allEight"], row["pieceColors"])
        expected_grants = opening_log(row["events"])
        edge_ids = {}
        for i,(a,b) in enumerate(board.edges):
            edge_ids[tuple(x+y for x,y in zip(board.vertices[a],board.vertices[b]))] = i
        require(len(edge_ids)==72, "ambiguous edge midpoint")
        pips = [brazil.features(board,v)[2] for v in range(len(board.vertices))]
        buildings, roads, grants, picks = [], [], [ZERO]*4, []
        for i,(seat,xy,midpoint) in enumerate(draft):
            vertex = board.vertices.index(xy)
            edge = edge_ids[midpoint]
            legal = brazil.legal_sites(board, buildings)
            require(vertex in legal and vertex in board.edges[edge] and all(r.edge != edge for r in roads), "illegal setup action")
            view = trusted.public_view(board, seat, i, buildings, roads, grants, "BUILD_SETTLEMENT", legal)
            raw = raw_policy.act(view)
            pool = slate(view, raw, include_remaining=True)
            require(len(pool)==len(legal) and {id(c.action) for c in pool}=={id(a) for a in view.legal_actions}, "menu mismatch")
            scores = {c.action.target:c.recipe_score for c in pool}
            # Same action and deterministic tie order as recipe_placement, which
            # takes a maximum over this exact four-entry prefix.
            chosen = max(pool[:4], key=lambda c:c.recipe_score).action.target
            require(scores[chosen]==max(scores.values()), "recipe slate missed its maximum")
            ordering = [c.action.target for c in pool]
            picks.append({"pick":i+1,"seat":seat,"stage":1+i//4,"legal":len(legal),"vertex":vertex,"edge":edge,
                          "recipe":rank(scores,vertex),"pip":rank({v:pips[v] for v in legal},vertex),
                          "recipe_selected":chosen,"recipe_selected_human":chosen==vertex,
                          "raw_selected_human":raw.target==vertex,"four_slate_human":vertex in ordering[:4],
                          "ordinary_fifth_adds_human":i<4 and vertex==ordering[4],
                          "human_faces":[[t.resource,t.number] for t,vs in zip(board.tiles,board.tile_vertices) if vertex in vs],
                          "recipe_faces":[[t.resource,t.number] for t,vs in zip(board.tiles,board.tile_vertices) if chosen in vs]})
            if funded and i<4:
                evaluation = funded.evaluate_root(view,raw)
                require(evaluation["arms"]["recipe"]==chosen and evaluation["slate4"]==ordering[:4]
                        and evaluation["recipe_extra"]==ordering[4], "frozen candidate disagreement")
                picks[-1]["funded"] = {"root_nominations":evaluation["arms"],"targeted_extra":evaluation["fallback_extra"],
                                       "targeted_fifth_adds_human":evaluation["fallback_extra"]==vertex}
            buildings.append(Building(vertex,seat-1))
            roads.append(Road(edge,seat-1))
            if i>=4:
                grants[seat-1] = brazil.features(board,vertex)[1]
                require(expected_grants[seat]==Counter({r:n for r,n in zip(RESOURCES,grants[seat-1]) if n}), "grant/coordinate mismatch")
        return {"id":row["id"],"color_direct":direct,"picks":picks}
    except (ValueError,IndexError,KeyError,TypeError) as err:
        return {"id":row["id"],"excluded":str(err)}


def summarize(picks):
    result = {"picks":len(picks)}
    if not picks:
        return result
    for model in ("pip", "recipe"):
        x = [p[model] for p in picks]
        result[model]={"median_rank":median([v["rank"] for v in x]),"mean_rank":mean(v["rank"] for v in x),
                       "median_ties":median([v["ties"] for v in x])}
        for k in (1,3,4,5):
            result[model][f"top{k}_including_ties"] = sum(v["rank"]<=k for v in x)
            # Expected hit count if ties crossing the k-boundary are broken at random.
            result[model][f"top{k}_fractional_hits"] = sum(max(0,min(1,(k+1-v["rank"])/v["ties"])) for v in x)
    for key in ("recipe_selected_human","raw_selected_human","four_slate_human","ordinary_fifth_adds_human"):
        result[key]=sum(p[key] for p in picks)
    roots=[p for p in picks if "funded" in p]
    if roots:
        arms = ("recipe","slate4","recipe5","fallback5")
        result["first_nomination_agreement"] = {
            "roots":len(roots), "exact_hits":{a:sum(p["funded"]["root_nominations"][a]==p["vertex"] for p in roots) for a in arms},
            "targeted_fifth_adds_human":sum(p["funded"]["targeted_fifth_adds_human"] for p in roots),
            "distinct_nomination_vs_four":{a:sum(p["funded"]["root_nominations"][a]!=p["funded"]["root_nominations"]["slate4"] for p in roots)
                                          for a in ("recipe5","fallback5")}
        }
    return result


def opening_row(row):
    raw_events=row["events"]
    until_roll=next((i+1 for i,e in enumerate(raw_events) if e and e[0]=="roll"), len(raw_events))
    return {**{k:row.get(k) for k in ("id","board","firstFour","allEight","pieceColors")},
            "events":raw_events[:until_roll]}


def reused_cases(path, source, current, revision, funded_mode):
    if not path:
        return {}
    previous=json.loads(path.read_text())
    require(previous["repo_revision"]==revision and previous["funded_first_nominees_evaluated"]==funded_mode,
            "reuse requires identical policy revision and scorer mode")
    # Reconstruct the exact older byte prefix. Repeated captures in the newer
    # file may repair an opening. Only identical score inputs cross the boundary.
    old={}
    digest=sha256()
    for line in source.splitlines(keepends=True):
        digest.update(line)
        doc=json.loads(line)
        if isinstance(doc,dict) and "events" in doc and "id" in doc:
            old[doc["id"]]=opening_row(doc)
        if digest.hexdigest()==previous["input_sha256"]:
            break
    else:
        raise ValueError("previous input is not a verified prefix of this transfer")
    return {g["id"]:g for g in previous["games"] if g["id"] in old and current.get(g["id"])==old[g["id"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=1)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--funded", action="store_true",
                        help="Also replay the four frozen first-site nominations from the funded-fallback study")
    parser.add_argument("--reuse", type=Path,
                        help="Reuse equal public opening inputs from a verified earlier prefix of this transfer")
    args=parser.parse_args()
    repo = args.repo.resolve()
    source = args.input.read_bytes()
    if source.startswith(b"\x1f\x8b"):
        source = gzip.decompress(source)
    games,duplicates = {},0
    for line in source.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if isinstance(row,dict) and "id" in row and "events" in row:
            if row["id"] in games:
                duplicates+=1
            # Deliberately discard score, winner, and all events after setup.
            games[row["id"]] = opening_row(row)
    sample=sorted(games.values(),key=lambda r:(r["id"]!=FIXTURE, r["id"]))
    if args.limit is not None:
        sample=sample[:args.limit]
    revision=subprocess.check_output(["git","-C",repo,"rev-parse","HEAD"],text=True).strip()
    cached=reused_cases(args.reuse,source,games,revision,args.funded)
    pending=[r for r in sample if r["id"] not in cached]
    if args.jobs==1:
        initialize(repo,args.funded)
        new=list(map(score_game,pending))
    else:
        with ProcessPoolExecutor(args.jobs,initializer=initialize,initargs=(repo,args.funded)) as worker:
            new=list(worker.map(score_game,pending))
    by_id={**cached,**{r["id"]:r for r in new}}
    rows=[by_id[r["id"]] for r in sample]
    valid=[g for g in rows if "picks" in g]
    picks=[p for g in valid for p in g["picks"]]
    old=json.loads((repo/"docs/experiments/competitive-opening-2026-12-02/d1/result.json").read_text())
    known=next((g for g in rows if g["id"]==FIXTURE),None)
    matched=None
    if known:
        matched=bool("picks" in known and len(known["picks"])==len(old["picks"])==8 and all(
            (p["vertex"],p["edge"],p["legal"],p["recipe"]["rank"],p["pip"]["rank"],p["recipe_selected"],p["four_slate_human"])==
            (q["vertex"],q["road_edge"],q["legal_count"],q["recipe"]["expert_vertex_recipe_rank"],q["pip_rank"]["rank"],
             q["recipe"]["recipe_choice_vertex"],bool(q["recipe"]["expert_shortlist_slots"]))
            for p,q in zip(known["picks"],old["picks"])))
        require(matched, "existing hand-audit fixture disagreement")
    data={"input_sha256":sha256(source).hexdigest(),"repo_revision":revision,
          "counts":{"input_unique_games":len(games),"duplicate_capture_rows":duplicates,"attempted":len(sample),
                    "eligible_games":len(valid),"excluded":len(rows)-len(valid),"scored_exact_legal_menus":len(picks)},
          "excluded":{g["id"]:g["excluded"] for g in rows if "excluded" in g},
          "known_fixture_agreed_all_eight":matched,"seat_colors_by_direct_match_count":dict(Counter(g["color_direct"] for g in valid)),
          "all":summarize(picks),
          "by_stage":{s:summarize([p for p in picks if p["stage"]==s]) for s in (1,2)},
          "by_pick_seat":{i:summarize([p for p in picks if p["pick"]==i]) for i in range(1,9)},
          "outcomes_used":False,"funded_first_nominees_evaluated":args.funded,
          "method":"One plus count of strictly higher scoring legal actions. Fractional hits break score ties uniformly. Four-slate membership uses distinct raw/pip/recipe/frontier nominees. The ordinary fifth is the best remaining recipe nominee and is measured only on first settlements. Optional funded arms are the archived experiment's first-site nominations before seat four's pair-order rule. Each observed human prefix is replayed as played; results describe agreement, not outcomes or strength.",
          "games":valid}
    args.out.write_text(json.dumps(data,indent=2,allow_nan=False)+"\n")
    print(json.dumps({"counts":data["counts"],"known_fixture":matched,"all":data["all"]}))


if __name__=="__main__":
    main()
