# You Got Mail

My inbox cleaner. I had 30,000 emails across 6 accounts, so I built something that has Claude read them 75 at a time and say keep or trash, and why. Nothing moves until I say so, and when it does, it goes to Trash, so I can still get it back.

First built by May 2026 as "iCloud Mail Cleaner". Rebuilt that December.

## Try it without an inbox

Live at https://ugotmail.vercel.app

`site/` is a page that runs anywhere, with no server and no key. It plays back a made-up inbox of 99 emails that Claude Haiku 5.5 read once, with the same rules the real tool uses. Every answer on it is Claude's own, mistakes included. Ten close calls are hidden in it on purpose, and you can flip any answer.

```
cd site && python3 -m http.server 5310
```

## Run it on your own inbox

It runs on your computer, on Python 3.10 or newer. Your iCloud password never leaves it.

1. Make an app password at appleid.apple.com, under Sign-In and Security, then App-Specific Passwords.
2. Give it a way to reach Claude: `ant auth login`, or put `ANTHROPIC_API_KEY` in `.env` (copy `.env.example`).
3. Install and start:

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python web_app.py
```

4. Open http://127.0.0.1:5002 and press "use my own inbox".

There is also a command line version: `.venv/bin/python cleaner.py` (a dry run that changes nothing), then `--delete` to move what it flagged to Trash.

## What it reads, and what it does not

- It reads who an email is from, the subject, the date, whether you opened it, its size, and whether it has an unsubscribe link. It never downloads the email itself.
- Claude gets 75 at a time with one short list of rules (`build_triage_prompt` in `cleaner.py`) and answers keep or trash with a reason of five words or less.
- When in doubt, it keeps: a garbled answer keeps that whole group of 75, an email with no answer is kept, and anything that is not clearly "DELETE" is kept.
- It saves its place after every group, so a crash or a closed laptop picks up where it stopped.
- It skips Sent, Drafts, Trash, Junk and Archive.
- Only what you leave in the trash list gets moved, and only mail this run actually read.
- If iCloud renumbers a folder between reading it and moving mail (IMAP allows this, rarely), that folder is skipped instead of guessed at.
- The local page listens on this computer only (127.0.0.1), never the network, and it only answers when called by that address, so a website can't reach it through your browser.

## Files

| File | What it is |
|---|---|
| `cleaner.py` | Reading the inbox, the prompt, the safety rules, moving to Trash. Also the command line version. |
| `web_app.py` | Serves `site/` on your computer and adds the parts that touch a real inbox. |
| `site/index.html` | The one page, used by both the demo and the real thing. |
| `site/sample-inbox.json` | The made-up inbox. Every sender, store and person in it is invented, and every address ends in `.example`, a name no real company can own. |
| `site/sample.json` | That inbox with Claude's answers, as the page plays them back. |
| `site/bg.mp4`, `site/bg.jpg` | The moving background: a few seconds of the movie You've Got Mail (1998), blurred until it is only color and tinted red, plus the still shown before it plays. |
| `records/sample-replies.json` | Claude's raw replies for the sample, word for word. |
| `scripts/make_sample_inbox.py` | Builds the made-up inbox. |
| `scripts/record_sample.py` | Has Claude read it once and saves what it said (`--cli` goes through Claude Code instead of the API). |
| `scripts/make_background.sh` | Makes `bg.mp4` and `bg.jpg` from a clip: blur, red tint, a loop with no jump. Only the blurred version is kept. |
| `scripts/deploy.sh` | Puts the page, the sample and the background online at ugotmail.vercel.app. |

## Tests

```
.venv/bin/python -m unittest
```
