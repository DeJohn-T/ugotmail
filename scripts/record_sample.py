"""
Has Claude read the made-up inbox once, with the tool's real prompt, and saves what it said.
The website demo plays back this recording, so every answer on it is Claude's own, not written by hand.

    .venv/bin/python scripts/record_sample.py            # through the Anthropic API (key or `ant auth login`)
    .venv/bin/python scripts/record_sample.py --cli      # through Claude Code on your plan, no key needed

Writes site/sample.json (what the page reads) and records/sample-replies.json (Claude's raw replies, word for word).
"""

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cleaner import BATCH_SIZE, TRIAGE_MODEL, TRIAGE_SYSTEM, build_triage_prompt, parse_triage_reply  # noqa: E402

INBOX = ROOT / "site" / "sample-inbox.json"
OUT = ROOT / "site" / "sample.json"
RAW = ROOT / "records" / "sample-replies.json"


def ask_api(prompt):
    import anthropic

    client = anthropic.Anthropic()
    response = client.messages.create(
        model=TRIAGE_MODEL,
        max_tokens=16000,
        system=TRIAGE_SYSTEM,
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": prompt}],
    )
    text = "".join(b.text for b in response.content if b.type == "text")
    return text, response.model


def ask_cli(prompt):
    result = subprocess.run(
        ["claude", "-p", "--model", "haiku", "--system-prompt", TRIAGE_SYSTEM,
         "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
         "--disallowed-tools", "Bash,Edit,Write,Read,Glob,Grep,WebFetch,WebSearch,Agent,NotebookEdit"],
        input=prompt, capture_output=True, text=True, timeout=600, cwd="/tmp",
    )
    data = json.loads(result.stdout)
    if data.get("is_error"):
        raise RuntimeError(f"Claude Code said: {data.get('result')}")
    models = list((data.get("modelUsage") or {}).keys())
    return data["result"], (models[0] if models else "haiku")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cli", action="store_true", help="go through Claude Code instead of the API")
    args = parser.parse_args()

    inbox = json.loads(INBOX.read_text())
    emails, today = inbox["emails"], inbox["today"]
    ask = ask_cli if args.cli else ask_api

    decisions, replies, model = [], [], None
    for i in range(0, len(emails), BATCH_SIZE):
        batch = emails[i:i + BATCH_SIZE]
        prompt = build_triage_prompt(batch, today=today)
        text, model = ask(prompt)
        replies.append({"batch": i // BATCH_SIZE + 1, "emails": len(batch), "model": model, "reply": text})
        decisions.extend(parse_triage_reply(text, batch))
        print(f"batch {i // BATCH_SIZE + 1}: {len(batch)} read")

    by_uid = {d["uid"]: d for d in decisions}
    read_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = {
        "today": today,
        "model": model,
        "read_at": read_at,
        "how": "Claude Code on Deej's plan" if args.cli else "Anthropic API",
        "batch_size": BATCH_SIZE,
        "system": TRIAGE_SYSTEM,
        "prompt_example": build_triage_prompt(emails[:3], today=today),
        "emails": [dict(e, action=by_uid[e["uid"]]["action"], reason=by_uid[e["uid"]]["reason"]) for e in emails],
    }
    # The page only needs these fields; the full inputs stay in sample-inbox.json, the raw replies in records/.
    keep = ("uid", "folder", "sender", "subject", "kind", "action", "reason")
    page = {k: out[k] for k in ("model", "read_at", "batch_size", "system", "prompt_example")}
    page["emails"] = [{k: e[k] for k in keep} for e in out["emails"]]
    OUT.write_text(json.dumps(page, ensure_ascii=False, separators=(",", ":")))
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps({"read_at": read_at, "system": TRIAGE_SYSTEM, "replies": replies}, indent=1))

    gone = sum(1 for e in out["emails"] if e["action"] == "DELETE")
    print(f"{len(emails)} read by {model}: {gone} to trash, {len(emails) - gone} kept -> {OUT}")


if __name__ == "__main__":
    main()
