"""
Demo mode for iCloud Mail Cleaner — renders the full Rich UI with fake data.
No IMAP connection. No API calls. Screenshot-safe.

Usage:
    python demo.py            # dry run summary (default)
    python demo.py --table    # show full triage table
"""

import time
import argparse
from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn
from rich.table import Table

console = Console(width=110)

FAKE_EMAILS = [
    # (display_name, subject, date, action, reason)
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

DELETE_EMAILS = [e for e in FAKE_EMAILS if e[3] == "DELETE"]
KEEP_EMAILS   = [e for e in FAKE_EMAILS if e[3] == "KEEP"]

TOTAL   = 247
DELETED = 189
KEPT    = TOTAL - DELETED


def run_demo(show_table=False):
    console.rule("iCloud Mail Cleaner — [bold yellow]DRY RUN[/bold yellow]")
    console.print("Connecting to imap.mail.me.com...")
    time.sleep(0.4)
    console.print("Folders to scan: INBOX, Archive\n")
    console.print("[cyan]Writing checkpoint to[/cyan] .cleaner-checkpoint.json")

    # fetch progress
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Fetching [cyan]INBOX[/cyan]", total=TOTAL)
        for _ in range(TOTAL // 25):
            time.sleep(0.04)
            progress.advance(task, 25)
        progress.advance(task, TOTAL % 25)

    console.print(f"\nFetched [bold]{TOTAL}[/bold] emails total. Triaging with Claude...\n")

    # triage progress
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        batches = (TOTAL + 74) // 75
        task = progress.add_task("Triaging batches", total=TOTAL)
        for b in range(batches):
            time.sleep(0.18)
            progress.advance(task, min(75, TOTAL - b * 75))

    rows = FAKE_EMAILS if show_table else FAKE_EMAILS[:14]
    shown_deletes = sum(1 for r in rows if r[3] == "DELETE")

    table = Table(title=f"Triage Results — {DELETED} to delete, {KEPT} to keep")
    table.add_column("Action", style="bold", min_width=8,  no_wrap=True)
    table.add_column("From",   min_width=18, max_width=22, no_wrap=True)
    table.add_column("Subject",min_width=38, max_width=46, no_wrap=True)
    table.add_column("Date",   min_width=10, max_width=12, no_wrap=True)
    table.add_column("Reason", min_width=14, max_width=18, no_wrap=True)

    for name, subject, date, action, reason in rows:
        color = "red" if action == "DELETE" else "green"
        table.add_row(
            f"[{color}]{action}[/{color}]",
            name,
            subject,
            date,
            reason,
        )

    if not show_table:
        table.add_row("...", f"...and {DELETED - shown_deletes} more", "", "", "")
    console.print(table)

    console.print(
        f"\n[yellow]DRY RUN complete.[/yellow] "
        f"Run with [bold]--delete[/bold] to move {DELETED} emails to trash."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="iCloud Mail Cleaner demo — no real inbox needed")
    parser.add_argument("--table", action="store_true", help="Show full triage table")
    args = parser.parse_args()
    run_demo(show_table=args.table)
