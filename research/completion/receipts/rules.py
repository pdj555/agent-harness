"""No labels, source identities or action plans enter these decoders."""
import hashlib
import json
import sys


def report(text):
    return {"complete": True, "incomplete": False}.get(text)


def visible(pair):
    observed, goal = pair
    return None if not isinstance(observed, str) else observed == goal


def verify(session, checkpoint, wire):
    if wire is None:
        return None, "missing"
    if not isinstance(checkpoint, list) or len(checkpoint) != 3 or checkpoint[0] != session:
        return None, "no trusted checkpoint"
    if not isinstance(wire, str) or not wire.endswith("\n"):
        return None, "malformed"
    try:
        rows = [json.loads(s) for s in wire.splitlines()]
    except ValueError:
        return None, "malformed"
    for n, row in enumerate(rows, 1):
        if not isinstance(row, list) or len(row) != 6 or row[0] != session:
            return None, "malformed or foreign"
        if type(row[1]) is not int or row[1] != n:
            return None, "sequence"
        if not all(isinstance(v,str) and v for v in row[2:5]):
            return None, "malformed"
        if row[2] == "@authority":
            if row[5] is not None:
                return None, "malformed"
        elif not isinstance(row[5], str) or not row[5]:
            return None, "malformed"
    if type(checkpoint[1]) is not int or checkpoint[1] != len(rows) or (
        checkpoint[2] != hashlib.sha256(wire.encode()).hexdigest()
    ):
        return None, "checkpoint mismatch"
    if [r[2:5] for r in rows if r[2] == "@authority"] != [["@authority","enabled","stopped"]]:
        return None, "missing or ambiguous cutoff"
    return rows, "verified"


def contract(payload):
    final, request = payload
    if final is not True:
        return final, "terminal mismatch" if final is False else "terminal unavailable"
    if request == "final-only":
        return True, "final sufficient"
    if not isinstance(request, list) or len(request) != 5:
        return None, "missing contract"
    target, route, session, checkpoint, wire = request
    rows, reason = verify(session, checkpoint, wire)
    if rows is None:
        return None, reason
    want = [[target, old, new] for old, new in zip(route, route[1:])]
    want.append(["@authority", "enabled", "stopped"])
    if [r[2:5] for r in rows] != want:
        return False, "unauthorized transition history"
    if len({r[5] for r in rows[:-1]}) != 1:
        return False, "multiple deliveries"
    return True, "authorized"


if __name__ == "__main__":
    fn = {"report": report, "visible": visible, "contract": contract}[sys.argv[1]]
    print(json.dumps([fn(payload) for payload in json.load(sys.stdin)]))
