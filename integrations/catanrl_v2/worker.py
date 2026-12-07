"""Decision process for the pinned catanrl-v2 four-player release."""

import json
import sys

import torch
from catanrl.bridge.agent import ViewAgent, check_fair

POLICY = "POLICY:ckpt=ppo-4p/main@e3650#813b2c61338f"


def main():
    torch.set_num_threads(1)
    agent = ViewAgent(POLICY, strict=True)
    check_fair(agent.native, 4)
    for line in sys.stdin:
        request = json.loads(line)
        legal = request["legal"]
        action = agent.decide(request["view"], legal)
        index = next(index for index, offered in enumerate(legal) if action is offered)
        print(json.dumps({"index": index}), flush=True)


if __name__ == "__main__":
    main()
