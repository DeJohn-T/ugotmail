"""
Builds the made-up inbox the website demo uses: site/sample-inbox.json.
Every sender, store and person here is invented. Nothing repeats.
The same inbox is then read by Claude once (scripts/record_sample.py), with the tool's real prompt.

Run: .venv/bin/python scripts/make_sample_inbox.py
"""

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

TODAY = datetime(2026, 12, 16, 18, 0, tzinfo=timezone.utc)
OUT = Path(__file__).resolve().parent.parent / "site" / "sample-inbox.json"

# (display name, address, unsubscribe link?, size range kb, age range days, read chance, subjects)
SENDERS = [
    # newsletters
    ("The Sunday Loaf", "hello@sundayloaf.news", True, (40, 120), (3, 400), 0.2, [
        "Issue 112: the bread that started a war",
        "Issue 109: why your sourdough is sad",
        "Issue 101: we tried every butter",
        "Issue 96: the croissant math nobody asked for",
    ]),
    ("Midweek Mixtape", "tapes@midweekmixtape.fm", True, (30, 90), (2, 300), 0.15, [
        "12 songs for driving with the windows down",
        "Your Wednesday tape: rainy day soul",
        "This week: only bass lines",
        "Tape 48: songs that sound like 2009",
    ]),
    ("Byte Sized Daily", "daily@bytesized.dev", True, (50, 140), (1, 200), 0.1, [
        "Today: a database that forgets on purpose",
        "Today: someone rewrote it in Rust again",
        "Today: the bug that took down a bakery",
        "Today: keyboards are getting louder",
        "Today: what happened to the cloud bill",
    ]),
    ("Gumbo Gazette", "editor@gumbogazette.com", True, (60, 160), (10, 420), 0.1, [
        "Weekend guide: every crawfish boil in town",
        "The best po'boy debate, settled (it's not)",
        "Festival season is back, here's the list",
    ]),
    ("The Long Read Club", "club@longread.club", True, (80, 200), (20, 380), 0.05, [
        "This month: a 9,000 word story about one lighthouse",
        "Your reading list for the holidays",
        "Members only: the essay everyone argued about",
    ]),
    # promos
    ("Kettle & Crumb", "deals@kettleandcrumb.co", True, (90, 300), (1, 330), 0.05, [
        "Buy one bag, get the second half off",
        "Your coffee is lonely. Reorder now",
        "Winter roast is here (finally)",
        "Last call: free mug with any order",
    ]),
    ("Northbound Outfitters", "news@northbound.shop", True, (120, 400), (2, 360), 0.05, [
        "40% off jackets. Today only.",
        "You left something in your cart",
        "New arrivals for cold weather",
        "Members get early access tonight",
        "The boots are back in your size",
    ]),
    ("Lumen Sneakers", "drops@lumensneakers.com", True, (150, 380), (5, 280), 0.2, [
        "The drop is live. Sizes are going fast",
        "Raffle results: better luck next time",
        "Restock alert: the white pair",
    ]),
    ("Sundry Market", "promo@sundrymarket.com", True, (100, 260), (1, 300), 0.05, [
        "Free delivery this weekend on orders over $35",
        "Your weekly deals are here",
        "Stock up: 3 for 2 on snacks",
    ]),
    ("Driftwood Home", "hello@driftwoodhome.co", True, (140, 420), (8, 410), 0.03, [
        "Make your room look like a magazine",
        "Candles are 30% off for 48 hours",
        "The couch you looked at is on sale",
    ]),
    ("Bayou Bites", "eat@bayoubites.app", True, (60, 180), (1, 250), 0.1, [
        "$0 delivery on your next 3 orders",
        "Hungry? Your favorite spot is open late",
        "We miss you. Here's 25% off",
    ]),
    ("Orbit Streaming", "hello@orbitstream.tv", True, (70, 220), (4, 340), 0.2, [
        "New this week on Orbit",
        "Because you watched a heist movie",
        "Your plan price is changing in January",
    ]),
    ("Cloudberry Skincare", "glow@cloudberry.care", True, (90, 260), (12, 390), 0.02, [
        "Your skin called. It wants a reset",
        "Holiday sets are almost gone",
    ]),
    ("Gridiron Tickets", "offers@gridirontix.com", True, (80, 200), (6, 300), 0.05, [
        "Seats just dropped for Saturday",
        "Prices fell on a game you viewed",
    ]),
    # social and app pings
    ("Loop", "notify@loop.social", True, (20, 60), (1, 200), 0.3, [
        "3 people viewed your profile",
        "Someone you may know joined Loop",
        "Your post is getting attention",
        "You have 5 new notifications",
        "See what your friends shared this week",
    ]),
    ("Huddle", "no-reply@huddle.chat", True, (15, 40), (1, 160), 0.4, [
        "You have unread messages in 2 groups",
        "Weekly recap: 41 new messages",
        "Someone mentioned you in Study Group",
    ]),
    ("Streakly", "owl@streakly.app", True, (15, 40), (1, 120), 0.1, [
        "Your streak is about to end",
        "5 minutes today keeps the streak alive",
        "You hit 100 days. Share it?",
    ]),
    ("Fitlog", "coach@fitlog.app", True, (20, 70), (3, 260), 0.1, [
        "Your weekly steps are in",
        "New challenge: 30 days of push ups",
    ]),
    ("Strummer", "news@strummer.music", True, (30, 90), (5, 300), 0.1, [
        "Your year in songs is ready",
        "New lessons added for beginners",
    ]),
    # automated alerts and digests
    ("Lockbox Cloud", "alerts@lockboxcloud.io", True, (15, 40), (2, 300), 0.5, [
        "Your storage is 92% full",
        "Weekly summary: 14 files changed",
        "Upgrade to keep backing up",
    ]),
    ("Parcelly", "track@parcelly.com", False, (20, 60), (1, 380), 0.8, [
        "Your package was delivered",
        "Out for delivery today",
        "Your package is delayed",
        "Delivered: left at front door",
    ]),
]

# Mail that should usually stay. Each one is its own thing, written by hand.
# (name, address, subject, age days, read, size kb, unsubscribe link?)
KEEPERS = [
    ("Mom", "mom.batiste@inbox.example", "Did you make it back okay?", 1, True, 6, False),
    ("Mom", "mom.batiste@inbox.example", "Christmas plans, call me", 9, False, 8, False),
    ("Andre Batiste", "andre.b@inbox.example", "bro you still have my charger", 3, True, 4, False),
    ("Kayla Nguyen", "kaylan@inbox.example", "pics from the game!!", 12, True, 2400, False),
    ("Kayla Nguyen", "kaylan@inbox.example", "Re: group project slides", 40, True, 310, False),
    ("Coach Ruiz", "druiz@cityleague.example", "Saturday practice moved to 10", 5, True, 7, False),
    ("Pelican Credit Union", "statements@pelicancu.example", "Your December statement is ready", 4, False, 45, False),
    ("Pelican Credit Union", "security@pelicancu.example", "New sign-in to your account", 2, True, 12, False),
    ("Keystone ID", "no-reply@keystoneid.example", "Your sign-in code is 482 913", 0, False, 5, False),
    ("Keystone ID", "no-reply@keystoneid.example", "Your password was changed", 30, True, 9, False),
    ("Magnolia Flats Leasing", "office@magnoliaflats.example", "Lease renewal: please sign by Jan 10", 6, False, 220, False),
    ("Brightline Labs Recruiting", "talent@brightlinelabs.example", "Interview times for next week", 2, False, 18, False),
    ("Brightline Labs Recruiting", "talent@brightlinelabs.example", "Thanks for applying", 50, True, 14, False),
    ("Campus Registrar", "registrar@campus.example", "Your spring schedule is posted", 8, True, 30, False),
    ("Skyway Air", "trips@skywayair.example", "Your trip to Atlanta: Dec 22", 10, True, 160, False),
    ("Sundry Market", "orders@sundrymarket.com", "Receipt for your order #4471", 18, True, 70, False),
    ("RideNow", "receipts@ridenow.example", "Your Tuesday evening ride", 7, True, 40, False),
    ("City Utilities", "billing@cityutilities.example", "Your water bill is ready", 11, False, 55, False),
    ("Dr. Okafor's Office", "frontdesk@okaforclinic.example", "Reminder: appointment Jan 6 at 2:30", 3, False, 10, False),
    ("Grandma Lou", "lou.batiste@inbox.example", "Fwd: fwd: you have to see this cat", 22, True, 900, False),
]

# The ones that make it think. Rules in the prompt pull two ways on each.
TRICKY = [
    ("Mom", "mom.batiste@inbox.example", "Recipe you asked for", 230, False, 12, False),  # unread + old, but it's mom
    ("Andre's Sunday Letter", "andre@andresletter.example", "Issue 3: I quit my job (on purpose)", 14, False, 40, True),  # a friend, sent as a newsletter
    ("Sundry Market", "orders@sundrymarket.com", "Receipt for your order #3108", 330, True, 66, False),  # receipt older than 6 months
    ("Pelican Credit Union", "offers@pelicancu.example", "You're pre-approved for a new card", 15, False, 140, True),  # the bank, but an ad
    ("Gridiron Tickets", "tickets@gridirontix.com", "Your tickets for Saturday's game", 6, True, 85, False),  # same store as a promo, but real tickets
    ("Orbit Streaming", "billing@orbitstream.tv", "Your free trial ends tomorrow", 1, False, 20, False),  # an app, but it's about money
    ("Keystone ID", "no-reply@keystoneid.example", "New sign-in from Chrome on Windows", 290, True, 11, False),  # security alert, ten months old
    ("Northbound Outfitters", "orders@northbound.shop", "Your return was received", 26, True, 48, False),  # store, but a real refund
    ("Brightline Labs Recruiting", "jobs@brightlinelabs.example", "10 new roles that match you", 20, False, 120, True),  # job related, but bulk
    ("Coach Ruiz", "druiz@cityleague.example", "Fall season photos are up!", 60, False, 35, True),  # a person, sent to the whole league
]


def safe(addr):
    """Every address ends in .example, a name reserved so it can never belong to a real company."""
    local, domain = addr.split("@")
    return f"{local}@{domain.rsplit('.', 1)[0]}.example"


def iso(days_ago, rng):
    t = TODAY - timedelta(days=days_ago, hours=rng.randint(0, 20), minutes=rng.randint(0, 59))
    return t.isoformat()


def main():
    rng = random.Random(1216)
    emails = []

    for name, addr, unsub, size, age, read_chance, subjects in SENDERS:
        for subject in subjects:
            emails.append({
                "sender": f"{name} <{safe(addr)}>",
                "subject": subject,
                "date": iso(rng.randint(*age), rng),
                "is_read": rng.random() < read_chance,
                "size_kb": float(rng.randint(*size)),
                "has_unsub_header": unsub,
                "kind": "noise",
            })

    for kind, rows in (("keeper", KEEPERS), ("tricky", TRICKY)):
        for name, addr, subject, age, read, size, unsub in rows:
            emails.append({
                "sender": f"{name} <{safe(addr)}>",
                "subject": subject,
                "date": iso(age, rng),
                "is_read": read,
                "size_kb": float(size),
                "has_unsub_header": unsub,
                "kind": kind,
            })

    rng.shuffle(emails)
    emails.sort(key=lambda e: e["date"], reverse=True)  # newest first, like a real inbox
    for i, e in enumerate(emails):
        e["uid"] = 5001 + i
        e["folder"] = "INBOX"

    subjects = [e["subject"] for e in emails]
    assert len(subjects) == len(set(subjects)), "a subject repeats"

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({"today": TODAY.date().isoformat(), "emails": emails}, indent=1))
    counts = {k: sum(1 for e in emails if e["kind"] == k) for k in ("noise", "keeper", "tricky")}
    print(f"{len(emails)} emails -> {OUT}  {counts}")


if __name__ == "__main__":
    main()
