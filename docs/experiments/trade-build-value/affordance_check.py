"""Explain human forecast errors using the restored actor's own post-exchange resources."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.incoming_trade_risk import hand_after_trade

from human_transfer import CLASSES, HERE, MODELS, SPENDS, extract, load_games

sys.path.insert(0, str(HERE.parent / "trade-scorer-replay"))
from learned_trade import build_kinds, spend_options


def check(partition):
    deals, _ = extract(partition)
    source = {}
    for game, rows in load_games(partition).items():
        for d, _ in rows:
            source[game, d["event_index"]] = d["observation"]
    by_type = Counter()
    models = {k: Counter() for k in MODELS}
    never_ready = []
    masked_nll_support = 0
    masked_sums = np.zeros(3)
    for r in deals:
        v = view_from_dict(source[r["game"], r["source_event"]])
        hand = hand_after_trade(v.hand, tuple(r["give"]), tuple(r["receive"]))
        allowed = {"no_build", *(SPENDS[k] for k in build_kinds(hand, spend_options(v)))}
        target = r["target"]
        by_type[target, target in allowed] += 1
        if target not in allowed:
            never_ready.append([r["game"], r["source_event"], r["label_event"], target, sorted(allowed)])
        else:
            masked_nll_support += 1
        mask = np.array([c in allowed for c in CLASSES])
        for j, name in enumerate(MODELS):
            p = np.asarray(r["p"][name])
            m = np.where(mask, p, 0)
            top, restricted = CLASSES[p.argmax()], CLASSES[m.argmax()]
            stats = models[name]
            stats["argmax_purchase_unavailable"] += top not in allowed
            stats["unrestricted_correct"] += top == target
            stats["restricted_correct"] += restricted == target
            stats["changed"] += top != restricted
            stats["unavailable_probability_sum"] += p[~mask].sum()
            if target in allowed:
                masked_sums[j] += -np.log(m[CLASSES.index(target)] / m.sum())
    return dict(n=len(deals), records_with_target_in_immediate_set=masked_nll_support,
                target_availability={c: {"available": by_type[c, True], "outside": by_type[c, False]} for c in CLASSES},
                models={k: {**dict(stats), "mean_mass_on_unavailable_purchase": stats["unavailable_probability_sum"]/len(deals),
                            "restricted_nll_only_where_target_in_set": float(masked_sums[j]/masked_nll_support)}
                        for j,(k,stats) in enumerate(models.items())},
                future_spends_outside_immediate_set=never_ready)


if __name__ == "__main__":
    result = {
        "scope": "Exploratory diagnosis after the main human transport scores. Use the same conservative public stock and geometry tests as the frozen trade gate. After applying only the resource transfer, take the best-scoring immediately affordable kind or no spend. Further exchanges, card plays and road construction can open different possibilities later in the turn. No restricted probability is used in the gameplay scorer.",
        "development": check("development"), "holdout": check("holdout")
    }
    (HERE / "human-transfer" / "affordance-check.json").write_text(json.dumps(result, indent=2) + "\n")
