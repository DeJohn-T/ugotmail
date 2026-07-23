"""
iCloud Mail Cleaner — Web UI
Run: .venv2/bin/python web_app.py  →  http://localhost:5002
"""

import json
import os
import queue
import threading
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from flask import Flask, Response, jsonify, render_template, request, stream_with_context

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

app = Flask(__name__)

# ── Demo data ─────────────────────────────────────────────────────────────────
DEMO_EMAILS = [
    ("Substack",          "Your weekly digest from writers you follow",       "2026-05-28", "DELETE", "newsletter"),
    ("Spotify",           "New music — Fresh Finds this week",                "2026-05-27", "DELETE", "promo digest"),
    ("Notion",            "What's new in Notion — May 2026",                  "2026-05-26", "DELETE", "product update"),
    ("LinkedIn",          "You have 3 new profile views",                     "2026-05-25", "DELETE", "social alert"),
    ("Product Hunt",      "Top products this week",                           "2026-05-24", "DELETE", "digest"),
    ("Figma",             "Figma just launched something new",                "2026-05-23", "DELETE", "marketing"),
    ("Stripe",            "Your Stripe summary for April",                    "2026-04-30", "DELETE", "old receipt"),
    ("GitHub",            "Security alert: new sign-in from macOS",           "2026-03-10", "DELETE", "old alert"),
    ("DoorDash",          "20% off your next order",                  "2026-05-20", "DELETE", "promo"),
    ("Medium",            "Stories we think you'll like",                     "2026-05-18", "DELETE", "digest"),
    ("Vercel",            "Deployment succeeded — the-retrospective",         "2026-05-01", "DELETE", "old deploy log"),
    ("Twitter / X",       "Someone liked your post",                          "2026-05-15", "DELETE", "social alert"),
    ("Hacker News",       "Ask HN digest — week of May 19",                   "2026-05-19", "DELETE", "digest"),
    ("Anthropic",         "Claude API — May usage summary",                   "2026-05-31", "DELETE", "usage digest"),
    ("Amazon",            "Your package was delivered",                       "2026-04-12", "DELETE", "old tracking"),
    ("Adobe",             "Your Creative Cloud storage is almost full",       "2026-05-10", "DELETE", "service alert"),
    ("Luma",              "Reminder: AI Demo Night tonight at 7pm",           "2026-05-22", "DELETE", "old event"),
    ("Mom",               "Re: Thanksgiving — can you make it?",              "2026-05-29", "KEEP",   "personal"),
    ("Prof. Reyes",       "Re: your essay draft",           "2026-05-27", "KEEP",   "important"),
    ("Sam at work", "The report looks clean, ship it",          "2026-05-26", "KEEP",   "work message"),
    ("Your Bank",        "Account statement ready — May 2026",               "2026-05-31", "KEEP",   "financial"),
    ("GitHub",            "Pull request review requested",          "2026-05-30", "KEEP",   "code review"),
    ("Brightline Labs",      "Next steps — software engineering role",           "2026-05-28", "KEEP",   "job related"),
]

DEMO_TOTAL   = 247
DEMO_DELETED = 189
DEMO_KEPT    = DEMO_TOTAL - DEMO_DELETED

_PADDING_DELETE = [
    ("Mailchimp",       "Your May campaign report is ready",           "2026-04-28", "digest"),
    ("Morning Brew",    "Good morning. Here's what matters today.",    "2026-05-02", "newsletter"),
    ("Google",          "New sign-in to your account",                 "2026-02-14", "old alert"),
    ("Uber Eats",       "Your order from Raising Cane's is on the way","2026-03-30", "old receipt"),
    ("Apple",           "Your receipt from the App Store",             "2026-03-11", "old receipt"),
    ("Headspace",       "Your streak is at risk. Open the app.",       "2026-05-08", "promo"),
    ("Netflix",         "New arrivals this month on Netflix",          "2026-05-12", "digest"),
    ("Duolingo",        "You have a streak freeze ready!",             "2026-05-17", "social alert"),
    ("Pinterest",       "Your weekly ideas digest",                    "2026-04-20", "digest"),
    ("Twitch",          "Streams you might like are live now",         "2026-05-09", "social alert"),
    ("Eventbrite",      "Events near you this weekend",                "2026-05-16", "promo"),
    ("Discord",         "You have unread messages in 3 servers",       "2026-05-21", "social alert"),
    ("Yelp",            "People are talking about places near you",    "2026-05-03", "digest"),
    ("Grammarly",       "Your weekly writing stats — May 19",          "2026-05-19", "digest"),
    ("Coursera",        "Complete your course before the deadline",    "2026-04-15", "promo"),
    ("Behance",         "See what's trending in design this week",     "2026-05-14", "digest"),
    ("Dropbox",         "Your storage is 91% full",                    "2026-05-06", "service alert"),
    ("The Browser",     "Five articles worth reading today",           "2026-05-25", "newsletter"),
    ("Replit",          "Your team has new activity",                  "2026-05-11", "social alert"),
    ("Canva",           "Your designs are ready to share",             "2026-04-22", "promo"),
    ("Loom",            "Someone viewed your recording",               "2026-05-07", "social alert"),
    ("OpenAI",          "Your ChatGPT usage summary — April",         "2026-05-01", "digest"),
    ("AngelList",       "10 new startup roles match your profile",     "2026-05-18", "digest"),
    ("Robinhood",       "Your portfolio summary — week of May 19",     "2026-05-19", "digest"),
    ("Delta",           "Flight deal: home to New York",        "2026-04-10", "promo"),
    ("Starbucks",       "Your Starbucks rewards — 2 stars away",       "2026-05-04", "promo"),
    ("VSCO",            "See what your friends are sharing",           "2026-05-13", "social alert"),
    ("Hopin",           "Your event recap from AI Summit 2026",        "2026-04-03", "old receipt"),
    ("Wix",             "Your site had 47 visitors this week",         "2026-05-20", "digest"),
    ("Codecademy",      "You're 3 lessons away from your badge",       "2026-04-17", "promo"),
]

_PADDING_KEEP = [
    ("Dr. Patel",           "Re: follow-up appointment — June 10",        "2026-05-29"),
    ("Me",     "Sent: portfolio site feedback request",       "2026-05-28"),
    ("Financial Aid",   "2026-27 aid package — action required",       "2026-05-20"),
    ("Uncle Ray",           "Re: graduation trip plans",                   "2026-05-22"),
    ("Payroll",    "Direct deposit — pay period ending May 30",   "2026-05-30"),
    ("Tax Office",                 "Your 2025 federal return was accepted",       "2026-04-20"),
    ("GitHub Security",     "Two-factor authentication enabled",           "2026-05-10"),
    ("Anthropic",           "Your API key is approaching rate limits",     "2026-05-27"),
    ("Car Insurance",          "Your auto policy renewal — due Jul 1",        "2026-05-15"),
    ("CS Department",         "Internship credit form — submit by June 1",   "2026-05-18"),
    ("Vercel",              "Billing summary for May 2026",         "2026-05-31"),
    ("Google Workspace",    "Storage alert: Gmail at 14.2 GB",             "2026-05-26"),
]

def _build_demo_decisions():
    decisions = []
    uid = 1000
    for name, subject, date, action, reason in DEMO_EMAILS:
        decisions.append({"uid": uid, "folder": "INBOX", "action": action,
                          "reason": reason, "sender": name, "subject": subject, "date": date})
        uid += 1
    delete_made = sum(1 for d in decisions if d["action"] == "DELETE")
    keep_made   = sum(1 for d in decisions if d["action"] == "KEEP")
    for i in range(DEMO_DELETED - delete_made):
        name, subject, date, reason = _PADDING_DELETE[i % len(_PADDING_DELETE)]
        decisions.append({"uid": uid, "folder": "INBOX", "action": "DELETE",
                          "reason": reason, "sender": name, "subject": subject, "date": date})
        uid += 1
    for i in range(DEMO_KEPT - keep_made):
        name, subject, date = _PADDING_KEEP[i % len(_PADDING_KEEP)]
        decisions.append({"uid": uid, "folder": "INBOX", "action": "KEEP",
                          "reason": "important", "sender": name, "subject": subject, "date": date})
        uid += 1
    return decisions


def _run_demo(event_queue):
    import time
    try:
        _emit(event_queue, "fetch_start", folder="INBOX", total=DEMO_TOTAL)
        for done in range(50, DEMO_TOTAL + 1, 50):
            time.sleep(0.12)
            _emit(event_queue, "fetch_progress", folder="INBOX",
                  done=min(done, DEMO_TOTAL), total=DEMO_TOTAL)
        _emit(event_queue, "fetch_done", folder="INBOX", count=DEMO_TOTAL)
        _emit(event_queue, "fetch_all_done", total=DEMO_TOTAL)

        total_batches = (DEMO_TOTAL + 74) // 75
        _emit(event_queue, "triage_start", total=DEMO_TOTAL, resuming=0,
              total_batches=total_batches)

        decisions = _build_demo_decisions()
        batch_size = 75
        for b in range(total_batches):
            time.sleep(0.35)
            done = min((b + 1) * batch_size, DEMO_TOTAL)
            to_del  = min(int(done * DEMO_DELETED / DEMO_TOTAL), DEMO_DELETED)
            to_keep = done - to_del
            _emit(event_queue, "triage_progress",
                  done=done, total=DEMO_TOTAL,
                  to_delete=to_del, to_keep=to_keep,
                  batch_num=b + 1, total_batches=total_batches)

        _run["decisions"] = decisions
        _run["status"] = "done"
        _emit(event_queue, "complete", total=DEMO_TOTAL,
              to_delete=DEMO_DELETED, to_keep=DEMO_KEPT)
    except Exception as e:
        _run["status"] = "error"
        _run["error"] = str(e)
        _emit(event_queue, "error", message=str(e))
    finally:
        event_queue.put(None)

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
    checkpoint_exists = Path(DEFAULT_CHECKPOINT_PATH).exists()
    checkpoint_count = 0
    if checkpoint_exists:
        try:
            cp = json.loads(Path(DEFAULT_CHECKPOINT_PATH).read_text())
            checkpoint_count = cp.get("triaged_count", 0)
        except Exception:
            pass
    return render_template("index.html",
                           checkpoint_exists=checkpoint_exists,
                           checkpoint_count=checkpoint_count)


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


@app.route("/api/demo", methods=["POST"])
def start_demo():
    with _run["lock"]:
        if _run["status"] == "running":
            return jsonify({"error": "A run is already in progress"}), 400
        q = queue.Queue()
        _run["events"] = q
        _run["status"] = "running"
        _run["decisions"] = []
        _run["error"] = None
        _run["credentials"] = {}
        t = threading.Thread(target=_run_demo, args=(q,), daemon=True)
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
        "decisions": decisions[:1000],
    })


@app.route("/api/delete", methods=["POST"])
def delete_emails():
    decisions = _run.get("decisions", [])
    to_delete = [d for d in decisions if d["action"] == "DELETE"]
    if not to_delete:
        return jsonify({"error": "No emails flagged for deletion"}), 400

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
        # clear checkpoint after successful delete
        cp = Path(DEFAULT_CHECKPOINT_PATH)
        if cp.exists():
            cp.unlink()
        return jsonify({"ok": True, "moved": moved, "trash": trash})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5002, debug=True)
