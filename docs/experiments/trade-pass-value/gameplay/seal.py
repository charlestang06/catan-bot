"""Pin the fitted gate before unblinding or playing any candidate panel."""
import json
from games import HERE, MODEL, identity_lock, model_digest, sha


def seal():
    named = (HERE.parent/"protocol.json", MODEL/"protocol.json", HERE/"summarize.py", HERE/"verify.py", HERE/"decision.py")
    checks = {p.relative_to(HERE.parent).as_posix():sha(p) for p in named}
    stamp = {"source":identity_lock(), "learned_gate":model_digest(), "evaluation":checks}
    path = HERE / "inference-lock.json"
    raw = json.dumps(stamp,indent=2,sort_keys=True) + "\n"
    if path.exists() and raw != path.read_text():
        raise ValueError("inference lock differs")
    path.write_text(raw)
    return sha(path)


if __name__ == "__main__":
    print(seal())
