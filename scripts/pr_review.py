"""Review a pull request diff and print the findings as Markdown.

Used by .github/workflows/review.yml. Reads the diff from the path given, sends it with
AGENTS.md to the model, and prints only the review: no header, no signature.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

MODEL = os.environ.get("REVIEW_MODEL", "claude-opus-5-5")
MAX_DIFF_CHARS = 400_000
INSTRUCTIONS = """You review a pull request for the repository whose rules follow.
Report only real problems: bugs, wrong results, broken tests, security holes, and rule
breaks. For each one give the file and line, what goes wrong, and the smallest fix.
Skip style and praise. Plain words, short sentences. If you find nothing, answer exactly:
No problems found."""


def main(diff_path: str) -> int:
    diff = Path(diff_path).read_text(encoding="utf-8", errors="replace")
    if len(diff) > MAX_DIFF_CHARS:
        diff = diff[:MAX_DIFF_CHARS] + "\n[diff cut here: too long to review whole]\n"
    rules = Path("AGENTS.md").read_text(encoding="utf-8") if Path("AGENTS.md").exists() else ""
    request = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=json.dumps(
            {
                "model": MODEL,
                "max_tokens": 4000,
                "system": f"{INSTRUCTIONS}\n\n<rules>\n{rules}\n</rules>",
                "messages": [{"role": "user", "content": f"<diff>\n{diff}\n</diff>"}],
            }
        ).encode(),
        headers={
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=600) as response:  # noqa: S310 - fixed https URL
        answer = json.load(response)
    text = "".join(block.get("text", "") for block in answer.get("content", []))
    print(text.strip() or "No problems found.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
