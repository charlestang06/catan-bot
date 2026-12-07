"""Recalculate the four sellers' payments from published invitation-level facts."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ARCHIVE_SHA = "bd7f64803019188e242e0a880ac2c00e82b8ac3185a0e9328af87db0bfe13c15"
ARMS = ("native", "positive", "original", "combined")
EXPECTED = {"v11": (125, (14, 19, 27, 30), (0, 12, 15, 25)),
            "v9": (136, (26, 27, 41, 41), (0, 2, 16, 17))}


def require(condition, error):
    if not condition:
        raise ValueError(error)


def basket(values):
    return len(values) == 5 and all(type(v) is int and v >= 0 for v in values) and sum(values) > 0


def choice_changed(field, row, arm):
    side = row["variants"][arm]
    native = row["variants"]["native"]
    if field == "v11":
        return (side["answer"], side["price"]) != (native["answer"], native["price"])
    # The V9 projection omits unaccepted counter prices. Its funding comparison is
    # present for precisely those submitted actions that differed in typed terms.
    changed = "purchase_family_changes_vs_native" in side
    require(changed or side == native, "unchanged V9 reply altered an answer or settlement")
    return changed


def grade(field, rows):
    nrows, sales, changed = EXPECTED[field]
    coordinates = {(r["board"], r["seat"], r["turn"], r["invitation"]) for r in rows}
    require(len(coordinates) == len(rows) == nrows, "missing or duplicated invitation")
    report = {}
    for arm in ARMS:
        count = Counter()
        for row in rows:
            require(set(row["variants"]) == set(ARMS), "incomplete seller comparison")
            side = row["variants"][arm]
            payment = side["payment"]
            count["changed_replies"] += choice_changed(field, row, arm)
            if payment is None:
                continue
            require(payment["seller"] in range(4) and payment["kind"] in {"original","revision"}
                    and basket(payment["give"]) and basket(payment["receive"]), "invalid settlement")
            require(field != "v9" or payment["kind"] == "original", "V9 buyer paid a revision")
            if payment["seller"] == row["seat"]:
                expected = "ACCEPT_TRADE" if payment["kind"] == "original" else "COUNTER_TRADE"
                require(side["answer"] == expected, "focal settlement contradicts its submitted action")
                if payment["kind"] == "revision":
                    require(side["price"] == {"give":payment["receive"], "receive":payment["give"]},
                            "focal revision settled at a different price")
                count["focal_sales"] += 1
                count["seller_cards_given"] += sum(payment["receive"])
                count["seller_cards_received"] += sum(payment["give"])
        report[arm] = dict(count)
    require(tuple(report[a]["focal_sales"] for a in ARMS) == sales
            and tuple(report[a]["changed_replies"] for a in ARMS) == changed, "seller totals differ")
    switches = [r for r in rows if r["variants"]["combined"]["payment"] != r["variants"]["original"]["payment"]]
    if field == "v11":
        require(len(switches) == 3 and len({r["board"] for r in switches}) == 1
                and len({(r["board"],r["seat"],r["turn"]) for r in switches}) == 2,
                "additional revised payments cover different boards or turns")
        for row in switches:
            extra = row["variants"]["combined"]["payment"]
            require(row["variants"]["original"]["payment"] is None and extra["seller"] == row["seat"]
                    and extra["kind"] == "revision" and row["purchase_family_changes"]["seller_funded"]
                    == {"gained":["development"],"lost":[]}, "extra revision did not fund development")
    else:
        require(not switches, "combined seller changed a payment relative to original acceptance against V9")
        extra = [r for r in rows if choice_changed(field,r,"combined") and not choice_changed(field,r,"original")]
        require(len(extra) == 1 and extra[0]["variants"]["combined"]["answer"] == "COUNTER_TRADE"
                and extra[0]["variants"]["combined"]["payment"] is None, "additional V9 revision differs")
    return {"invitations": nrows, "boards": len({r["board"] for r in rows}), "sellers": report}


def main():
    path = HERE / "evidence.zip"
    require(sha256(path.read_bytes()).hexdigest() == ARCHIVE_SHA, "evidence archive fingerprint differs")
    with ZipFile(path) as archive:
        for line in archive.read("SHA256SUMS").decode().splitlines():
            digest, name = line.split(maxsplit=1)
            require(sha256(archive.read(name)).hexdigest() == digest, f"changed archive member {name}")
        out = {}
        for name in EXPECTED:
            projected = json.loads(archive.read(f"{name}/invitations.json"))
            summary = archive.read(f"{name}/summary.json")
            require(projected["readout_sha256"] == sha256(summary).hexdigest()
                    and projected["protocol_sha256"] == json.loads(summary)["protocol_sha256"],
                    "invitation evidence does not match its source and protocol")
            out[name] = grade(name, projected["rows"])
        actor = json.loads(archive.read("actor-replay.json"))
        require(actor["statuses"]["substituted"] == out["v11"]["sellers"]["combined"]["changed_replies"],
                "production seller disagrees with the detached V11 replay")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
