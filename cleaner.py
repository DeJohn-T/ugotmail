"""
You Got Mail (command line)
Connects via IMAP, batches email headers to Claude for triage,
then moves flagged emails to Trash. Dry-run by default.

Usage:
    python cleaner.py              # dry run, shows what would be deleted
    python cleaner.py --delete     # actually move to trash
    python cleaner.py --folder INBOX --delete
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from email.header import decode_header
from email.utils import parsedate_to_datetime
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from imapclient import IMAPClient
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table

load_dotenv()

ICLOUD_HOST = "imap.mail.me.com"
ICLOUD_PORT = 993
BATCH_SIZE = 75  # emails per Claude call
CHECKPOINT_VERSION = 1
DEFAULT_CHECKPOINT_PATH = ".cleaner-checkpoint.json"
SKIP_FOLDER_WORDS = ("sent", "draft", "trash", "deleted", "junk", "spam", "archive")
HEADER_ITEMS = ["ENVELOPE", "FLAGS", "RFC822.SIZE", "BODY.PEEK[HEADER.FIELDS (LIST-UNSUBSCRIBE)]"]

console = Console()


def decode_str(value):
    if value is None:
        return ""
    if isinstance(value, bytes):
        parts = decode_header(value.decode("utf-8", errors="replace"))
    else:
        parts = decode_header(value)
    result = []
    for part, enc in parts:
        if isinstance(part, bytes):
            try:
                result.append(part.decode(enc or "utf-8", errors="replace"))
            except LookupError:
                result.append(part.decode("utf-8", errors="replace"))
        else:
            result.append(str(part))
    return " ".join(result).strip()


def parse_date(raw_date):
    try:
        dt = parsedate_to_datetime(raw_date)
        return dt.astimezone(timezone.utc)
    except Exception:
        return None


def checkpoint_config(folder, limit, target_folders):
    return {
        "folder": folder,
        "limit": limit,
        "target_folders": target_folders,
    }


def new_checkpoint(config):
    return {
        "version": CHECKPOINT_VERSION,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "updated_at": None,
        "config": config,
        "fetch_complete": False,
        "fetched_folders": [],
        "emails": [],
        "triaged_count": 0,
        "decisions": [],
    }


def load_checkpoint(path, expected_config):
    checkpoint_path = Path(path)
    if not checkpoint_path.exists():
        return None

    try:
        with checkpoint_path.open("r", encoding="utf-8") as file:
            checkpoint = json.load(file)
    except (OSError, json.JSONDecodeError):
        return None

    if checkpoint.get("version") != CHECKPOINT_VERSION:
        return None
    if checkpoint.get("config") != expected_config:
        return None
    return checkpoint


def save_checkpoint(path, checkpoint):
    checkpoint_path = Path(path)
    checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
    checkpoint["updated_at"] = datetime.now(timezone.utc).isoformat()
    temp_path = checkpoint_path.with_suffix(checkpoint_path.suffix + ".tmp")
    with temp_path.open("w", encoding="utf-8") as file:
        json.dump(checkpoint, file, indent=2)
    os.replace(temp_path, checkpoint_path)


def triage_emails_with_checkpoint(
    client,
    emails,
    checkpoint,
    checkpoint_path,
    batch_size=BATCH_SIZE,
    triage_fn=None,
    progress=None,
    task=None,
):
    if triage_fn is None:
        triage_fn = triage_batch

    all_decisions = list(checkpoint.get("decisions", []))
    start_index = min(checkpoint.get("triaged_count", 0), len(emails))

    for i in range(start_index, len(emails), batch_size):
        batch = emails[i : i + batch_size]
        decisions = triage_fn(client, batch)
        all_decisions.extend(decisions)
        checkpoint["decisions"] = all_decisions
        checkpoint["triaged_count"] = min(i + len(batch), len(emails))
        save_checkpoint(checkpoint_path, checkpoint)
        if progress and task is not None:
            progress.advance(task, len(batch))

    return all_decisions


def connect(email, password):
    client = IMAPClient(ICLOUD_HOST, port=ICLOUD_PORT, ssl=True)
    client.login(email, password)
    return client


def list_folders(client):
    return [name for _flags, _delimiter, name in client.list_folders()]


def cleanable(folders):
    """Folders worth cleaning: everything but sent, drafts, trash, junk and archive."""
    return [f for f in folders if not any(word in f.lower() for word in SKIP_FOLDER_WORDS)]


def parse_headers(folder, data, uidvalidity=None):
    """Turn one IMAP fetch into email dicts. Only headers: the message itself is never downloaded."""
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

        size = msg_data.get(b"RFC822.SIZE", 0)
        emails.append({
            "uid": uid,
            "folder": folder,
            # A folder's UIDs only mean the same emails while this stamp stays the same.
            "uidvalidity": uidvalidity,
            "subject": subject[:120],
            "sender": sender[:100],
            "date": date_obj.isoformat() if date_obj else None,
            "is_read": b"\\Seen" in msg_data.get(b"FLAGS", ()),
            "size_kb": round(size / 1024, 1),
            "has_unsub_header": bool(msg_data.get(b"BODY[HEADER.FIELDS (LIST-UNSUBSCRIBE)]", b"").strip()),
        })
    return emails


def iter_folder_headers(client, folder, chunk_size=200):
    """Read one folder's headers a chunk at a time. Yields (done, total, emails) after each chunk."""
    info = client.select_folder(folder, readonly=True)
    uidvalidity = info.get(b"UIDVALIDITY")
    msg_ids = client.search(["ALL"])
    total = len(msg_ids)
    for i in range(0, total, chunk_size):
        chunk = msg_ids[i : i + chunk_size]
        try:
            data = client.fetch(chunk, HEADER_ITEMS)
        except Exception as e:
            console.print(f"[yellow]Could not read {len(chunk)} emails in {folder}: {e}[/yellow]")
            data = {}
        yield min(i + chunk_size, total), total, parse_headers(folder, data, uidvalidity)


def fetch_headers_for_folder(client, folder, progress=None, task=None):
    emails = []
    try:
        for done, total, chunk in iter_folder_headers(client, folder):
            emails.extend(chunk)
            if progress and task is not None:
                progress.update(task, total=total, completed=done)
    except Exception as e:
        console.print(f"[yellow]Could not open {folder}: {e}[/yellow]")
    return emails


TRIAGE_MODEL = "claude-haiku-5-5"
TRIAGE_SYSTEM = "You are a helpful email triage assistant. Return only valid JSON."


def build_triage_prompt(emails: list[dict], today: str | None = None) -> str:
    """The exact words Claude gets for one batch. The demo inbox on the website is read with this same prompt."""
    today = today or datetime.now(timezone.utc).date().isoformat()
    email_list = "\n".join(
        f"{i+1}. UID={e['uid']} | From: {e['sender']} | Subject: {e['subject']} | "
        f"Date: {e['date']} | Read: {e['is_read']} | Size: {e['size_kb']}KB | "
        f"HasUnsubscribe: {e['has_unsub_header']}"
        for i, e in enumerate(emails)
    )

    return f"""You are triaging an inbox. For each email below, decide if it should be DELETED or KEPT.

DELETE if it is:
- A newsletter, promotional, or marketing email
- A notification email (social media, app alerts, transactional receipts older than 6 months)
- Unread AND older than 6 months (likely stale/forgotten)
- Spam or bulk mail (check HasUnsubscribe header as a signal)
- Automated alerts or digests

KEEP if it is:
- Personal correspondence (a real person emailing the user directly)
- Something that appears financially or legally important (receipts < 6 months, statements, contracts)
- Account security emails (password resets, 2FA, account alerts)
- Job-related emails
- Anything that seems genuinely important and personal

Today's date is {today}.

Return ONLY a JSON array, no other text. Each element:
{{"uid": <number>, "action": "DELETE" or "KEEP", "reason": "<5 words max>"}}

Emails:
{email_list}
"""


def parse_triage_reply(text: str, emails: list[dict]) -> list[dict]:
    """Turn Claude's reply into one decision per email. Anything unclear is a KEEP, never a DELETE:
    a garbled reply keeps the whole batch, a missing answer keeps that email, an odd action keeps it."""
    text = (text or "").strip()
    if text.startswith("```"):  # strip markdown code fences if present
        text = text.split("```")[1]
        if text.startswith("json"):
            text = text[4:]
    try:
        decisions = json.loads(text)
        if not isinstance(decisions, list):
            raise ValueError("not a list")
    except (json.JSONDecodeError, ValueError):
        decisions = [{"uid": e["uid"], "action": "KEEP", "reason": "parse error"} for e in emails]

    answered = {}  # keyed by text, so a uid sent back as "12" still matches 12
    for d in decisions:
        if isinstance(d, dict) and str(d.get("uid")) not in answered:
            answered[str(d.get("uid"))] = d

    results = []
    for e in emails:
        d = answered.get(str(e["uid"]))
        action = "DELETE" if d and str(d.get("action", "")).upper() == "DELETE" else "KEEP"
        reason = (d.get("reason") or "") if d else "no answer"
        results.append({
            "uid": e["uid"],
            "folder": e["folder"],
            "uidvalidity": e.get("uidvalidity"),
            "action": action,
            "reason": reason,
            "sender": e["sender"],
            "subject": e["subject"],
            "date": e["date"],
        })
    return results


def triage_batch(client: anthropic.Anthropic, emails: list[dict]) -> list[dict]:
    """Ask Claude to triage a batch of emails. Returns one {uid, folder, action, reason, ...} per email."""
    response = client.messages.create(
        model=TRIAGE_MODEL,
        max_tokens=16000,
        system=TRIAGE_SYSTEM,
        output_config={"effort": "low"},  # a sorting job, not a hard problem
        messages=[{"role": "user", "content": build_triage_prompt(emails)}],
    )
    # Haiku 5.5 thinks first, so the answer is the text block, not always the first block.
    text = "".join(b.text for b in response.content if b.type == "text")
    return parse_triage_reply(text, emails)


def find_trash_folder(client):
    for _flags, _delimiter, name in client.list_folders():
        lower = name.lower()
        if "trash" in lower or "deleted" in lower:
            return name
    return "Trash"


def move_to_trash(imap_client, decisions_by_folder, trash_folder, dry_run=True):
    """Move each folder's picks to Trash. Returns how many moved.
    A folder whose UIDs were reset since it was read is skipped: the same numbers could be other emails now."""
    moved = 0
    for folder, items in decisions_by_folder.items():
        if not items:
            continue
        if dry_run:
            moved += len(items)
            continue
        try:
            current = imap_client.select_folder(folder).get(b"UIDVALIDITY")
            if any(d.get("uidvalidity") not in (None, current) for d in items):
                console.print(f"[red]Skipped {folder}: its email numbers changed since it was read. Run it again.[/red]")
                continue
            imap_client.move([d["uid"] for d in items], trash_folder)
            moved += len(items)
        except Exception as e:
            console.print(f"[red]Error moving from {folder}: {e}[/red]")
    return moved


def main():
    parser = argparse.ArgumentParser(description="You Got Mail: an inbox cleaner powered by Claude")
    parser.add_argument("--delete", action="store_true", help="Actually move emails to trash (default is dry run)")
    parser.add_argument("--folder", default=None, help="Only process a specific folder (default: all)")
    parser.add_argument("--limit", type=int, default=None, help="Cap total emails fetched (for testing)")
    parser.add_argument("--checkpoint", default=DEFAULT_CHECKPOINT_PATH, help="Path to resume checkpoint JSON")
    parser.add_argument("--fresh", action="store_true", help="Ignore any existing checkpoint and start over")
    args = parser.parse_args()

    email_addr = os.getenv("ICLOUD_EMAIL")
    app_password = os.getenv("ICLOUD_APP_PASSWORD")
    if not (email_addr and app_password):
        console.print("[red]Missing the iCloud login. Copy .env.example to .env and fill in ICLOUD_EMAIL and ICLOUD_APP_PASSWORD.[/red]")
        sys.exit(1)
    try:
        claude = anthropic.Anthropic()  # ANTHROPIC_API_KEY from .env, or a sign-in from `ant auth login`
    except anthropic.AnthropicError as e:
        console.print(f"[red]No way to reach Claude yet: run `ant auth login`, or put ANTHROPIC_API_KEY in .env. ({e})[/red]")
        sys.exit(1)

    mode_label = "[bold red]LIVE DELETE[/bold red]" if args.delete else "[bold yellow]DRY RUN[/bold yellow]"
    console.rule(f"You Got Mail: {mode_label}")

    console.print(f"Connecting to {ICLOUD_HOST}...")
    imap = connect(email_addr, app_password)

    folders = list_folders(imap)
    if args.folder:
        target_folders = [f for f in folders if f.lower() == args.folder.lower()]
    else:
        target_folders = cleanable(folders)

    console.print(f"Folders to scan: {', '.join(target_folders)}\n")

    checkpoint_path = Path(args.checkpoint)
    run_config = checkpoint_config(args.folder, args.limit, target_folders)
    checkpoint = None if args.fresh else load_checkpoint(checkpoint_path, run_config)
    if checkpoint:
        console.print(
            f"[cyan]Loaded checkpoint[/cyan] {checkpoint_path} "
            f"({checkpoint.get('triaged_count', 0)} already triaged)"
        )
    else:
        checkpoint = new_checkpoint(run_config)
        console.print(f"[cyan]Writing checkpoint to[/cyan] {checkpoint_path}")

    all_emails = list(checkpoint.get("emails", []))
    if args.limit is not None and len(all_emails) >= args.limit and not checkpoint.get("fetch_complete"):
        all_emails = all_emails[: args.limit]
        checkpoint["emails"] = all_emails
        checkpoint["fetch_complete"] = True
        save_checkpoint(checkpoint_path, checkpoint)

    if checkpoint.get("fetch_complete"):
        console.print(f"Loaded [bold]{len(all_emails)}[/bold] fetched emails from checkpoint.\n")
    else:
        fetched_folders = set(checkpoint.get("fetched_folders", []))
        with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                      BarColumn(), TaskProgressColumn(), console=console) as progress:
            for folder in target_folders:
                if folder in fetched_folders:
                    continue
                if args.limit is not None and len(all_emails) >= args.limit:
                    break

                task = progress.add_task(f"Fetching [cyan]{folder}[/cyan]", total=None)
                emails = fetch_headers_for_folder(imap, folder, progress, task)
                all_emails.extend(emails)
                if args.limit is not None and len(all_emails) >= args.limit:
                    all_emails = all_emails[: args.limit]

                checkpoint["emails"] = all_emails
                checkpoint["fetched_folders"].append(folder)
                checkpoint["fetch_complete"] = (
                    (args.limit is not None and len(all_emails) >= args.limit)
                    or len(checkpoint["fetched_folders"]) == len(target_folders)
                )
                save_checkpoint(checkpoint_path, checkpoint)
                progress.update(task, completed=True)

                if checkpoint["fetch_complete"]:
                    break

    console.print(f"\nFetched [bold]{len(all_emails)}[/bold] emails total. Triaging with Claude...\n")

    triaged_count = min(
        checkpoint.get("triaged_count", 0),
        len(all_emails),
        len(checkpoint.get("decisions", [])),
    )
    checkpoint["triaged_count"] = triaged_count
    checkpoint["decisions"] = checkpoint.get("decisions", [])[:triaged_count]
    if triaged_count:
        console.print(f"Resuming triage at email [bold]{triaged_count + 1}[/bold] of [bold]{len(all_emails)}[/bold].\n")

    with Progress(SpinnerColumn(), TextColumn("[progress.description]{task.description}"),
                  BarColumn(), TaskProgressColumn(), console=console) as progress:
        task = progress.add_task("Triaging batches", total=len(all_emails), completed=triaged_count)
        all_decisions = triage_emails_with_checkpoint(
            claude,
            all_emails,
            checkpoint,
            checkpoint_path,
            progress=progress,
            task=task,
        )

    to_delete = [d for d in all_decisions if d["action"] == "DELETE"]
    to_keep = [d for d in all_decisions if d["action"] == "KEEP"]

    # Summary table
    table = Table(title=f"Triage results: {len(to_delete)} to delete, {len(to_keep)} to keep")
    table.add_column("Action", style="bold", width=8)
    table.add_column("From", max_width=35)
    table.add_column("Subject", max_width=50)
    table.add_column("Date", width=12)
    table.add_column("Reason", max_width=25)

    for d in sorted(to_delete, key=lambda x: x.get("date") or "", reverse=True)[:50]:
        date_str = d["date"][:10] if d["date"] else "?"
        table.add_row("[red]DELETE[/red]", d["sender"][:35], d["subject"][:50], date_str, d["reason"])
    if len(to_delete) > 50:
        table.add_row("...", f"...and {len(to_delete)-50} more", "", "", "")

    console.print(table)

    if not to_delete:
        console.print("\n[green]Nothing to delete. Inbox looks clean![/green]")
        imap.logout()
        return

    if not args.delete:
        console.print(f"\n[yellow]DRY RUN complete.[/yellow] Run with [bold]--delete[/bold] to move {len(to_delete)} emails to trash.")
        imap.logout()
        return

    # Group by folder for efficient MOVE
    by_folder: dict[str, list] = {}
    for d in to_delete:
        by_folder.setdefault(d["folder"], []).append(d)

    trash = find_trash_folder(imap)
    console.print(f"\nMoving to [bold]{trash}[/bold]...")
    moved = move_to_trash(imap, by_folder, trash, dry_run=False)
    console.print(f"[green]Done. Moved {moved} emails to trash.[/green]")
    console.print("To permanently delete, empty the Trash folder in your mail client.")

    imap.logout()


if __name__ == "__main__":
    main()
