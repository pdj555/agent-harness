"""Run the frozen requests against an installed model on the loopback interface."""

import argparse
import json
import signal
from contextlib import closing
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from time import monotonic

MODEL = "gpt-oss:20b"
VERDICTS = ["accept", "reject", "abstain"]


def request(path: str, timeout: float, body: dict | None = None) -> dict:
    with closing(HTTPConnection("127.0.0.1", 11434, timeout=timeout)) as conn:
        if body is None:
            conn.request("GET", path)
        else:
            conn.request("POST", path, json.dumps(body), {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"Local model returned HTTP {response.status}")
        return json.load(response)


def expire(signum, frame):
    raise TimeoutError


def judge(prompt: str, content: str, timeout: float) -> str:
    body = {
        "model": MODEL,
        "stream": False,
        "think": "low",
        "options": {"seed": 7, "temperature": 0, "num_predict": 2048},
        "messages": [{"role": "system", "content": prompt}, {"role": "user", "content": content}],
        "format": {
            "type": "object",
            "required": ["verdict"],
            "additionalProperties": False,
            "properties": {"verdict": {"type": "string", "enum": VERDICTS}},
        },
    }
    # A socket timeout alone allows a slow stream of bytes to run past the deadline.
    previous = signal.signal(signal.SIGALRM, expire)
    try:
        signal.setitimer(signal.ITIMER_REAL, timeout)
        reply = request("/api/chat", timeout, body)
        if reply["done"] is True and reply["done_reason"] == "stop":
            # Preserve duplicate keys. Only a single verdict is valid.
            fields = json.loads(reply["message"]["content"], object_pairs_hook=tuple)
            for verdict in VERDICTS:
                if fields == (("verdict", verdict),):
                    return verdict
    except (OSError, HTTPException):
        return "error"
    except (KeyError, ValueError, TypeError):
        pass
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
    return "malformed"


def run(manifest: dict, digest: str, out: Path) -> None:
    models = request("/api/tags", 10)["models"]
    if not any(m["name"] == MODEL and m["digest"] == digest for m in models):
        raise ValueError("Installed model does not match the frozen digest")
    deadline = monotonic() + 2700
    with out.open("x") as stream:
        for q in manifest["requests"]:
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            verdict = judge(manifest["prompt"], q["content"], remaining)
            if monotonic() >= deadline:
                verdict = "error"
            record = dict(key=q["key"], view=q["view"], verdict=verdict)
            print(json.dumps(record), file=stream, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("digest")
    parser.add_argument("answers", type=Path)
    args = parser.parse_args()
    run(json.loads(args.manifest.read_text()), args.digest, args.answers)


if __name__ == "__main__":
    main()
