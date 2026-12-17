"""
You Got Mail, on your own computer.
Serves the same page as the website (site/index.html), plus the parts that touch a real inbox.
Run: .venv/bin/python web_app.py   then open http://127.0.0.1:5002
"""

import json
import os
import queue
import threading
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory, stream_with_context

from cleaner import (
    BATCH_SIZE,
    DEFAULT_CHECKPOINT_PATH,
    checkpoint_config,
    connect,
    decode_str,
    find_trash_folder,
    list_folders,
    load_checkpoint,
    move_to_trash,
    new_checkpoint,
    parse_date,
    save_checkpoint,
    triage_batch,
)

load_dotenv()

SITE = Path(__file__).resolve().parent / "site"
app = Flask(__name__, static_folder=None)

# ── Global run state ──────────────────────────────────────────────────────────
_run = {
    "status": "idle",   # idle | running | done | error
    "events": None,
    "decisions": [],
    "error": None,
    "lock": threading.Lock(),
    "credentials": {},  # stored for the delete step
}


def _emit(q, event_type, **kwargs):
    if q:
        q.put({"type": event_type, **kwargs})


def _fetch_chunk(imap, folder, msg_ids):
    try:
        data = imap.fetch(
            msg_ids,
            ["ENVELOPE", "FLAGS", "RFC822.SIZE",
             "BODY.PEEK[HEADER.FIELDS (LIST-UNSUBSCRIBE)]"],
        )
    except Exception:
        return []

    emails = []
    for uid, msg_data in data.items():
        env = msg_data.get(b"ENVELOPE")
        if not env:
            continue

        subject = decode_str(env.subject) if env.subject else "(no subject)"
        sender = ""
        if env.from_:
            addr = env.from_[0]
            name = decode_str(addr.name) if addr.name else ""
            mailbox = addr.mailbox.decode() if isinstance(addr.mailbox, bytes) else (addr.mailbox or "")
            host = addr.host.decode() if isinstance(addr.host, bytes) else (addr.host or "")
            sender = f"{name} <{mailbox}@{host}>".strip()

        date_obj = None
        if env.date:
            raw = env.date.decode() if isinstance(env.date, bytes) else env.date
            date_obj = parse_date(raw)

        flags = msg_data.get(b"FLAGS", ())
        is_read = b"\\Seen" in flags
        size = msg_data.get(b"RFC822.SIZE", 0)
        has_unsub = bool(msg_data.get(b"BODY[HEADER.FIELDS (LIST-UNSUBSCRIBE)]", b"").strip())

        emails.append({
            "uid": uid,
            "folder": folder,
            "subject": subject[:120],
            "sender": sender[:100],
            "date": date_obj.isoformat() if date_obj else None,
            "is_read": is_read,
            "size_kb": round(size / 1024, 1),
            "has_unsub_header": has_unsub,
        })
    return emails


def _run_cleaner(email, password, folders, checkpoint_path, event_queue):
    try:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        claude = anthropic.Anthropic(api_key=api_key)
        imap = connect(email, password)

        run_cfg = checkpoint_config(None, None, folders)
        checkpoint = load_checkpoint(checkpoint_path, run_cfg) or new_checkpoint(run_cfg)

        # ── Fetch phase ───────────────────────────────────────────────────────
        all_emails = list(checkpoint.get("emails", []))
        fetched = set(checkpoint.get("fetched_folders", []))

        if not checkpoint.get("fetch_complete"):
            for folder in folders:
                if folder in fetched:
                    _emit(event_queue, "fetch_skip", folder=folder, count=sum(1 for e in all_emails if e["folder"] == folder))
                    continue

                imap.select_folder(folder, readonly=True)
                msg_ids = imap.search(["ALL"])
                total = len(msg_ids)
                _emit(event_queue, "fetch_start", folder=folder, total=total)

                folder_emails = []
                chunk_size = 200
                for i in range(0, total, chunk_size):
                    chunk = msg_ids[i:i + chunk_size]
                    batch = _fetch_chunk(imap, folder, chunk)
                    folder_emails.extend(batch)
                    _emit(event_queue, "fetch_progress", folder=folder, done=min(i + chunk_size, total), total=total)

                all_emails.extend(folder_emails)
                checkpoint["emails"] = all_emails
                checkpoint["fetched_folders"].append(folder)
                checkpoint["fetched_folders"] = list(set(checkpoint["fetched_folders"]))
                save_checkpoint(checkpoint_path, checkpoint)
                _emit(event_queue, "fetch_done", folder=folder, count=len(folder_emails))

            checkpoint["fetch_complete"] = True
            save_checkpoint(checkpoint_path, checkpoint)

        total_emails = len(all_emails)
        _emit(event_queue, "fetch_all_done", total=total_emails)

        # ── Triage phase ──────────────────────────────────────────────────────
        triaged = min(checkpoint.get("triaged_count", 0), total_emails)
        all_decisions = list(checkpoint.get("decisions", []))[:triaged]
        total_batches = (total_emails + BATCH_SIZE - 1) // BATCH_SIZE

        _emit(event_queue, "triage_start", total=total_emails, resuming=triaged, total_batches=total_batches)

        for i in range(triaged, total_emails, BATCH_SIZE):
            batch = all_emails[i:i + BATCH_SIZE]
            decisions = triage_batch(claude, batch)
            all_decisions.extend(decisions)
            checkpoint["decisions"] = all_decisions
            checkpoint["triaged_count"] = min(i + len(batch), total_emails)
            save_checkpoint(checkpoint_path, checkpoint)

            done_count = min(i + BATCH_SIZE, total_emails)
            to_del = sum(1 for d in all_decisions if d["action"] == "DELETE")
            to_keep = sum(1 for d in all_decisions if d["action"] == "KEEP")
            batch_num = (i // BATCH_SIZE) + 1
            _emit(event_queue, "triage_progress",
                  done=done_count, total=total_emails,
                  to_delete=to_del, to_keep=to_keep,
                  batch_num=batch_num, total_batches=total_batches)

        imap.logout()
        _run["decisions"] = all_decisions
        _run["status"] = "done"

        to_del = sum(1 for d in all_decisions if d["action"] == "DELETE")
        to_keep = sum(1 for d in all_decisions if d["action"] == "KEEP")
        _emit(event_queue, "complete", total=total_emails, to_delete=to_del, to_keep=to_keep)

    except Exception as e:
        _run["status"] = "error"
        _run["error"] = str(e)
        _emit(event_queue, "error", message=str(e))
    finally:
        event_queue.put(None)  # sentinel → SSE stream closes


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return send_from_directory(SITE, "index.html")


@app.route("/<path:name>")
def site_file(name):
    return send_from_directory(SITE, name)


@app.route("/api/mode")
def mode():
    return jsonify({"mode": "local"})


@app.route("/api/folders", methods=["POST"])
def get_folders():
    data = request.json or {}
    email = data.get("email") or os.getenv("ICLOUD_EMAIL")
    password = data.get("password") or os.getenv("ICLOUD_APP_PASSWORD")
    try:
        imap = connect(email, password)
        all_folders = list_folders(imap)
        imap.logout()
        skip = ["sent", "draft", "trash", "deleted", "junk", "spam", "archive"]
        clean = [f for f in all_folders if not any(k in f.lower() for k in skip)]
        return jsonify({"folders": clean})
    except Exception as e:
        return jsonify({"error": str(e)}), 400


@app.route("/api/run", methods=["POST"])
def start_run():
    with _run["lock"]:
        if _run["status"] == "running":
            return jsonify({"error": "A run is already in progress"}), 400

        data = request.json or {}
        email = data.get("email") or os.getenv("ICLOUD_EMAIL")
        password = data.get("password") or os.getenv("ICLOUD_APP_PASSWORD")
        folders = data.get("folders", [])
        fresh = data.get("fresh", False)

        if not email or not password:
            return jsonify({"error": "Missing email or password"}), 400
        if not folders:
            return jsonify({"error": "Select at least one folder"}), 400

        checkpoint_path = DEFAULT_CHECKPOINT_PATH
        if fresh and Path(checkpoint_path).exists():
            Path(checkpoint_path).unlink()

        _run["credentials"] = {"email": email, "password": password}
        q = queue.Queue()
        _run["events"] = q
        _run["status"] = "running"
        _run["decisions"] = []
        _run["error"] = None

        t = threading.Thread(
            target=_run_cleaner,
            args=(email, password, folders, checkpoint_path, q),
            daemon=True,
        )
        t.start()
        return jsonify({"ok": True})


@app.route("/api/stream")
def stream():
    def generate():
        q = _run.get("events")
        if not q:
            yield 'data: {"type":"error","message":"No active run"}\n\n'
            return
        while True:
            try:
                event = q.get(timeout=25)
                if event is None:
                    yield 'data: {"type":"stream_end"}\n\n'
                    break
                yield f"data: {json.dumps(event)}\n\n"
            except queue.Empty:
                yield 'data: {"type":"ping"}\n\n'

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.route("/api/results")
def get_results():
    decisions = _run.get("decisions", [])
    to_delete = [d for d in decisions if d["action"] == "DELETE"]
    to_keep = [d for d in decisions if d["action"] == "KEEP"]
    return jsonify({
        "total": len(decisions),
        "to_delete": len(to_delete),
        "to_keep": len(to_keep),
        "decisions": decisions,
    })


def pick_trash(decisions, requested):
    """The person's final list wins, but it can only name emails this run actually read."""
    read = {(d["folder"], d["uid"]): d for d in decisions}
    picked, seen = [], set()
    for item in requested or []:
        key = (item.get("folder"), item.get("uid"))
        if key in read and key not in seen:
            seen.add(key)
            picked.append(read[key])
    return picked


@app.route("/api/delete", methods=["POST"])
def delete_emails():
    data = request.json or {}
    to_delete = pick_trash(_run.get("decisions", []), data.get("trash"))
    if not to_delete:
        return jsonify({"error": "Nothing left in trash to move."}), 400

    creds = _run.get("credentials", {})
    email = creds.get("email") or os.getenv("ICLOUD_EMAIL")
    password = creds.get("password") or os.getenv("ICLOUD_APP_PASSWORD")

    try:
        imap = connect(email, password)
        trash = find_trash_folder(imap)
        by_folder: dict[str, list] = {}
        for d in to_delete:
            by_folder.setdefault(d["folder"], []).append(d)
        moved = move_to_trash(imap, by_folder, trash, dry_run=False)
        imap.logout()
        cp = Path(DEFAULT_CHECKPOINT_PATH)
        if cp.exists():
            cp.unlink()
        return jsonify({"ok": True, "moved": moved, "trash": trash})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5002, debug=False)  # this computer only
