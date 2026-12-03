"""Paired, complete-game continuations of trusted, locally reconstructed native roots."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from functools import lru_cache
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import pickle
import random
from statistics import mean, median
from time import perf_counter

from colonist_rl.contracts import Action, TradeOffer
from colonist_rl.engine_identity import verify_engine_installation
from colonist_rl.opponents import HeuristicPolicy
from colonist_rl.planner import PlannerPolicy
from colonist_rl.planner.goal_trade import propose_goal_trade
from colonist_rl.simulator import corrected_game, require_corrected_game

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FAMILIES = ("first_paid_build", "first_domestic_trade", "first_settlement")
PAID = {"BUILD_ROAD", "BUILD_SETTLEMENT", "BUILD_CITY", "BUY_DEVELOPMENT_CARD"}
ROLES = ("heuristic", "ore_wheat_sheep", "port")
DOMAINS = tuple(range(8))


def encode(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True, allow_nan=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def seed(*values):
    return int.from_bytes(hashlib.sha256(encode(values)).digest()[:8], "big")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def write_file(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


@lru_cache(maxsize=1)
def identity():
    import colonist_rl
    source = REPO / "runs/second-tournament-replay/policy"
    require((source / "src/colonist_rl/__init__.py").resolve() == Path(colonist_rl.__file__).resolve(),
            "set PYTHONPATH to the thawed frozen runs/second-tournament-replay/policy/src")
    policy = json.loads((HERE/"policy-identity.json").read_text())
    for file, digest in policy["files"].items():
        require(sha((source/file).read_bytes())==digest, f"frozen planner source differs: {file}")
    protocol = json.loads((HERE/"continuation-protocol.json").read_text())
    require(sha((HERE/"protocol.json").read_bytes())==protocol["parent_protocol_sha256"], "parent protocol differs")
    engine=verify_engine_installation()
    require(engine["commit"]==protocol["engine_commit"] and PlannerPolicy.identity=="public-planner-v5", "engine or planner differs")
    return {"engine":engine,"policy_manifest_sha256":sha((HERE/"policy-identity.json").read_bytes()),
            "continuation_protocol_sha256":sha((HERE/"continuation-protocol.json").read_bytes())}


@lru_cache(maxsize=1)
def opponent_class():
    path=REPO/"docs/experiments/competitive-opening-2026-12-02/hybrid/tools/opening_opponent_pool.py"
    expected=json.loads((HERE/"continuation-protocol.json").read_text())["draft_opponent_sha256"]
    require(sha(path.read_bytes())==expected,"hybrid opponent source differs")
    spec=importlib.util.spec_from_file_location("external_hybrid_opponents",path)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DraftOpponent


def layout_hash(board):
    tiles=sorted((t.q,t.r,t.resource,t.number) for t in board.tiles)
    ports=sorted((sorted(board.vertices[v] for v in p.vertices), p.resource or "ANY",p.ratio) for p in board.ports)
    return sha(encode([tiles,ports]))


def offer_window(view):
    c=view.context
    return c.kind in ("TURN","PLAY_TURN") and c.has_rolled and c.actor==c.turn_owner and not c.free_roads


def key(choice):
    if isinstance(choice, TradeOffer):
        return ("trade",choice.proposer,choice.recipient,choice.give,choice.receive)
    return ("action",choice)


def check_choice(view, choice):
    if isinstance(choice, TradeOffer):
        require(offer_window(view) and choice.proposer==view.player_id and choice.recipient in view.context.eligible_partners,
                "root offer must originate at its active eligible proposer")
        require(any(choice.give) and any(choice.receive) and not any(a and b for a,b in zip(choice.give,choice.receive))
                and all(a>=b for a,b in zip(view.hand,choice.give)),"invalid or unfunded proposer basket")
        return choice
    require(isinstance(choice,Action) and choice in view.legal_actions,"ordinary root choice is absent from exact menu")
    return next(a for a in view.legal_actions if a==choice)


def clear_and_verify(env):
    before=env.observe()
    env._observations.clear()
    env._refresh_actions()
    after=env.observe()
    require(before==after,"native menu or public ledger differed after clearing cached observation")
    env.assert_resource_conservation()
    return after


def save_root(directory, *, game_id, family, env, human, policies, layout_id=None, proposal_available=True):
    """Export a trusted native prefix; accepts a per-seat policy sequence or dictionary.

    Call BEFORE asking any policy for its proposal/action on this decision.
    The local pickle contains evaluator state. Never load untrusted snapshots.
    """
    ident=identity()
    require(family in FAMILIES and isinstance(game_id,str) and game_id,"invalid root identity")
    require_corrected_game(env)
    env, states, human=pickle.loads(pickle.dumps((env,tuple(policies[i] for i in range(4)),human),protocol=5))
    view=clear_and_verify(env)
    check_choice(view,human)
    require(all(isinstance(p,PlannerPolicy) and p.identity=="public-planner-v5" for p in states),
            "all four actor policies must be warmed frozen v5 instances")
    if family=="first_domestic_trade":
        require(isinstance(human,TradeOffer),"expected a domestic offer")
    elif family=="first_paid_build":
        require(isinstance(human,Action) and human.kind in PAID and offer_window(view),"expected a normal paid spend")
    else:
        require(isinstance(human,Action) and human.kind=="BUILD_SETTLEMENT" and
                view.context.kind=="BUILD_INITIAL_SETTLEMENT","expected opening settlement")
    layout=layout_id or layout_hash(view.board)
    require(type(proposal_available) is bool,"proposal_available must be a boolean")
    meta={"game_id":game_id,"family":family,"layout_id":layout,"seat":view.player_id,"proposal_available":proposal_available,
          "version":env.version,"turn":view.context.turn_number,"view_sha256":sha(encode(asdict(view)))}
    path=Path(directory)/f"{sha(encode(game_id))[:20]}-{family}.pkl"
    if path.exists():
        old=pickle.loads(path.read_bytes())
        require(old["meta"]==meta and key(old["human"])==key(human),"existing root conflicts with the first frozen position")
        return path
    write_file(path,pickle.dumps({"identity":ident,"meta":meta,"env":env,"states":states,"human":human},protocol=5))
    return path


class Chance:
    def __init__(self, env, pair_seed):
        self.seed=pair_seed
        self.steals=Counter()
        self.rolls=[]
        deck=env.game.state.development_listdeck
        deck.sort()
        random.Random(seed(self.seed,"deck")).shuffle(deck)
        env._rng_state=random.Random(seed(self.seed,"residual")).getstate()

    def step(self, env, view, action):
        turn=view.context.turn_number
        if action.kind=="ROLL":
            env._rng_state=random.Random(seed(self.seed,"dice",turn)).getstate()
        elif action.kind=="MOVE_ROBBER" and action.partner is not None:
            env._rng_state=random.Random(seed(self.seed,"steal",turn,self.steals[turn])).getstate()
            self.steals[turn]+=1
        result=env.step(action)
        if action.kind=="ROLL":
            event=next(e for e in reversed(result.observation.events) if e.kind=="DICE_ROLL")
            self.rolls.append((turn,event.count))
        return result


def canonical_offer(env, offer):
    name=f"continuation-{env.version}"
    while name in env._used_offer_ids:
        name+="-r"
    return replace(offer,offer_id=name)


def recommend(policy,view,proposal_available=True):
    offer=policy.propose(view) if proposal_available and offer_window(view) else None
    return check_choice(view,offer if offer is not None else policy.act(view))


def play(root, meta, decision, pair_seed):
    env, policy=pickle.loads(root)
    clear_and_verify(env)
    focal=meta["seat"]
    shift=(seed(meta["game_id"])+focal)%3
    roles=ROLES[shift:]+ROLES[:shift]
    opponents={}; response={}
    for i,role in enumerate(roles,1):
        seat=(focal+i)%4
        response[seat]=HeuristicPolicy(seed(pair_seed,"opponent",seat))
        opponents[seat]=response[seat] if role=="heuristic" else opponent_class()(role)
    tape=Chance(env,pair_seed)
    view=env.observe()
    opportunities=set()
    if offer_window(view):
        opportunities.add((view.context.turn_number,view.player_id))
    counts=Counter()
    result=None
    initial_response=None
    if isinstance(decision,TradeOffer):
        replied=env.offer_trade(canonical_offer(env,check_choice(view,decision)))
        action=next((a for a in replied.legal_actions if a.kind=="ACCEPT_TRADE"),None)
        action=action or next(a for a in replied.legal_actions if a.kind=="REJECT_TRADE")
        initial_response=action.kind
        result=tape.step(env,replied,action)
    else:
        result=tape.step(env,view,check_choice(view,decision))
    offers=0
    while not result.terminated and not result.truncated:
        view=env.observe()
        seat=view.player_id
        turn=view.context.turn_number
        token=(turn,seat)
        if offer_window(view) and token not in opportunities:
            opportunities.add(token)
            offer=policy.propose(view) if seat==focal else propose_goal_trade(view)
            if offer is not None:
                env.offer_trade(canonical_offer(env,check_choice(view,offer)))
                offers+=1
                continue
        if seat==focal:
            actor=policy
        else:
            slot=(turn,seat,view.context.kind)
            response[seat].rng.seed(seed(pair_seed,"policy",*slot,counts[slot]))
            counts[slot]+=1
            actor=response[seat] if view.context.offer is not None else opponents[seat]
        action=check_choice(view,actor.act(view))
        result=tape.step(env,view,action)
    return {"winner":result.winner,"truncated":result.truncated,"root_response":initial_response,
            "subsequent_offers":offers,"end_version":env.version,"end_turn":env.game.state.num_turns,
            "rolls":tape.rolls,"clockwise_roles":roles}


def paired(job):
    file,domain=job
    raw=Path(file).read_bytes()
    data=pickle.loads(raw)
    require(data["identity"]==identity(),"root snapshot policy/engine identity changed")
    meta=data["meta"]
    env=data["env"]
    view=clear_and_verify(env)
    require(sha(encode(asdict(view)))==meta["view_sha256"],"root public state changed during serialization")
    policy=data["states"][meta["seat"]]
    t=perf_counter()
    choice=recommend(policy,view,meta["proposal_available"])
    latency=(perf_counter()-t)*1000
    human=data["human"]
    initial=pickle.dumps((env,policy),protocol=5)
    shared=key(human)==key(choice)
    pair_seed=seed(198823000,meta["game_id"],meta["family"],meta["seat"],domain)
    a=play(initial,meta,human,pair_seed)
    b=a.copy() if shared else play(initial,meta,choice,pair_seed)
    ar,br=dict(a.pop("rolls")),dict(b.pop("rolls"))
    common=set(ar)&set(br)
    require(all(ar[i]==br[i] for i in common),"paired common-turn dice diverged")
    return {**meta,"domain":domain,"seed":pair_seed,"identical_root":shared,
            "planner_choice":asdict(choice),"human_choice":asdict(human),"decision_ms":latency,
            "paired_roll_turns":len(common),"human":a,"planner":b}


def summary(rows):
    import numpy as np
    ans={}
    for family in FAMILIES:
        xs=[r for r in rows if r["family"]==family]
        if not xs:
            continue
        games=defaultdict(list); latency=defaultdict(list); layouts=defaultdict(list)
        directions=Counter()
        for r in xs:
            latency[r["game_id"]].append(r["decision_ms"])
            if r["human"]["winner"] is None or r["planner"]["winner"] is None:
                directions["unresolved"]+=1
                continue
            a=r["human"]["winner"]==r["seat"]; b=r["planner"]["winner"]==r["seat"]
            directions[("both" if a else "planner_only") if b else ("human_only" if a else "neither")]+=1
            games[(r["game_id"],r["layout_id"])].append((r["domain"],int(b)-int(a)))
        for (_,board),vals in games.items():
            if sorted(i for i,_ in vals)==list(DOMAINS):
                layouts[board].append(mean(v for _,v in vals))
        complete=sum(len(g) for g in layouts.values())
        effect=lo=hi=lcb=None
        if complete:
            clusters=[(sum(g),len(g)) for g in layouts.values()]
            effect=sum(x for x,_ in clusters)/complete
            rng=random.Random(198823099)
            samples=[]
            for _ in range(10000):
                s=rng.choices(clusters,k=len(clusters))
                samples.append(sum(x for x,_ in s)/sum(n for _,n in s))
            lo,lcb,hi=map(float,np.quantile(samples,[.025,.05,.975]))
        distinct=len({round(sum(g)/len(g),12) for g in layouts.values()})
        ni="inconclusive"
        if len(layouts)>=10 and distinct>=2:
            ni="clears_margin" if lcb>-.05 else "does_not_establish_noninferiority"
        times=[median(v) for v in latency.values()]
        ans[family]={"games":len(latency),"pairs":len(xs),"complete_games":complete,"layout_clusters":len(layouts),
                     "identical_games":len({r["game_id"] for r in xs if r["identical_root"]}),
                     "human_wins":directions["human_only"]+directions["both"],
                     "planner_wins":directions["planner_only"]+directions["both"],
                     "paired_counts":dict(directions),"equal_game_win_delta":effect,"bootstrap_95":[lo,hi],
                     "one_sided_lower_95":lcb,"minus_five_point_noninferiority":ni,
                     "decision_ms_median_across_root_medians":median(times),"decision_ms_p95_across_root_medians":float(np.quantile(times,.95))}
    return ans


def run(roots,out,jobs):
    identity()
    files=sorted(roots.glob("*.pkl"))
    require(bool(files),"No eligible roots supplied")
    jobspec=[(p,domain) for p in files for domain in DOMAINS]
    results=[]
    with ProcessPoolExecutor(max_workers=jobs) as worker:
        pending=[]
        for file,domain in jobspec:
            case=out/"cases"/f"{file.stem}-{domain}.json"
            case_sha=sha(file.read_bytes())
            if case.exists():
                saved=json.loads(case.read_text())
                require(saved["input_sha256"]==case_sha and saved["protocol_sha256"]==identity()["continuation_protocol_sha256"]
                        and saved["code_sha256"]==sha(Path(__file__).read_bytes()),"stale case from earlier inputs or implementation")
                results.append(saved["pair"])
            else:
                pending.append((file,domain,case,case_sha,worker.submit(paired,(file,domain))))
        for _,_,case,digest,future in pending:
            result=future.result()
            saved={"input_sha256":digest,"protocol_sha256":identity()["continuation_protocol_sha256"],
                   "code_sha256":sha(Path(__file__).read_bytes()),"pair":result}
            write_file(case,encode(saved)+b"\n")
            results.append(result)
    report={"identity":identity(),"families":summary(results),"root_count":len(files),"domain_count":len(DOMAINS)}
    write_file(out/"summary.json",json.dumps(report,indent=2).encode()+b"\n")
    return report


def smoke(directory):
    """Create two legal synthetic roots using natural game actions and check coupling."""
    identity()
    env=corrected_game(cache_observations=True)
    env.reset(seed=198822731)
    policies=[PlannerPolicy() for _ in range(4)]
    actors=[HeuristicPolicy(13414+i) for i in range(4)]
    paths={}
    signature={}
    for _ in range(1200):
        view=env.observe()
        seat=view.player_id
        if offer_window(view):
            spend=next((a for a in view.legal_actions if a.kind in PAID),None)
            if spend and "first_paid_build" not in paths:
                paths["first_paid_build"]=save_root(directory,game_id="synthetic-continuation-smoke",family="first_paid_build",
                                                    env=env,human=spend,policies=policies)
            if "first_domestic_trade" not in paths and sum(view.hand):
                # Synthetic fixture construction can inspect both hands. Scorers never receive them.
                for partner in view.context.eligible_partners:
                    other=env.observe(partner).hand
                    combo=next(((g,r) for g in range(5) for r in range(5) if g!=r and view.hand[g] and other[r]),None)
                    if combo is None:
                        continue
                    g,r=combo
                    offer=TradeOffer("smoke",seat,partner,tuple(int(i==g) for i in range(5)),tuple(int(i==r) for i in range(5)))
                    paths["first_domestic_trade"]=save_root(directory,game_id="synthetic-continuation-smoke",family="first_domestic_trade",
                                                            env=env,human=offer,policies=policies)
                    break
        if len(paths)==2:
            break
        policies[seat].act(view)
        result=env.step(actors[seat].act(view))
        if result.terminated or result.truncated:
            break
    require(len(paths)==2,"synthetic game failed to supply both roots")
    for fam,path in paths.items():
        first=paired((path,0))
        repeat=paired((path,0))
        require({k:v for k,v in first.items() if k!="decision_ms"}=={k:v for k,v in repeat.items() if k!="decision_ms"},
                "cloned root or coupled tape was not deterministic")
        require(first["human"]["winner"] is not None and first["planner"]["winner"] is not None,"truncated synthetic smoke")
        require(first["paired_roll_turns"]>0,"no coupled common turns in synthetic smoke")
        if fam=="first_domestic_trade":
            require(first["human"]["root_response"]=="ACCEPT_TRADE","affordable positive root did not execute")
            fixture=pickle.loads(path.read_bytes())
            offer=fixture["human"]
            inflated=replace(offer,receive=tuple(19 if n else 0 for n in offer.receive))
            target=fixture["env"].offer_trade(canonical_offer(fixture["env"],inflated))
            require({a.kind for a in target.legal_actions}=={"REJECT_TRADE"},"unfunded offer did not expose rejection alone")
        signature[fam]={"terminal":True,"deterministic_repeats":2,"common_roll_turns":first["paired_roll_turns"],
                        "identical_root":first["identical_root"],"human_root_response":first["human"]["root_response"],
                        "planner_root_response":first["planner"]["root_response"],"decision_ms":first["decision_ms"]}
    return {"synthetic":True,"policy_engine":identity(),"checks":signature}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--roots",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--smoke",action="store_true")
    args=p.parse_args()
    if args.smoke:
        report=smoke(args.roots)
        write_file(args.out/"smoke.json",json.dumps(report,indent=2).encode()+b"\n")
    else:
        report=run(args.roots,args.out,args.jobs)
    print(json.dumps(report))


if __name__=="__main__":
    main()
