"""Time only the incremental veto on the same 152 development prices."""
import gzip
import json
from time import perf_counter_ns

import numpy as np
from games import HERE, MODEL, write_file
from colonist_rl.adapters.observation_io import view_from_dict
from colonist_rl.contracts import TradeOffer
import sys
sys.path.insert(0,str(MODEL))
from pass_model import should_pass


if __name__=="__main__":
    with gzip.open(MODEL/"development.jsonl.gz","rt") as stream:
        roots=[root for row in map(json.loads,stream) for root in row["roots"]]
    jobs=[]
    for root in roots:
        view=view_from_dict(root["view"])
        o=root["offer"]
        jobs.append((view,TradeOffer("timing",view.player_id,o["recipient"],tuple(o["give"]),tuple(o["receive"]))))
    expected=[should_pass(view,offer) for view,offer in jobs]
    times=[]
    for i in range(3):
        order=range(len(jobs)) if i%2==0 else reversed(range(len(jobs)))
        for j in order:
            start=perf_counter_ns()
            answer=should_pass(*jobs[j])
            times.append((perf_counter_ns()-start)/1e6)
            assert answer==expected[j]
    output=dict(eligible_development_prices=len(jobs),vetoes=sum(expected),timed_calls=len(times),
                veto_only_ms_median_p95=np.quantile(times,[.5,.95]).tolist())
    write_file(HERE/"confirmation/latency.json",(json.dumps(output,indent=2)+"\n").encode())
    print(output)
