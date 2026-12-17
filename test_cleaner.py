import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from imapclient.response_types import Address, Envelope

from cleaner import (
    build_triage_prompt,
    cleanable,
    decode_str,
    iter_folder_headers,
    move_to_trash,
    load_checkpoint,
    new_checkpoint,
    parse_triage_reply,
    save_checkpoint,
    triage_emails_with_checkpoint,
)


class DecodeStrTests(unittest.TestCase):
    def test_decode_str_falls_back_when_header_charset_is_unknown(self):
        self.assertEqual(decode_str("=?unknown?Q?Hello?="), "Hello")


class CheckpointTests(unittest.TestCase):
    def test_load_checkpoint_returns_checkpoint_when_config_matches(self):
        with TemporaryDirectory() as temp_dir:
            checkpoint_path = Path(temp_dir) / "checkpoint.json"
            config = {"folder": None, "limit": None, "target_folders": ["INBOX"]}
            checkpoint = new_checkpoint(config)
            checkpoint["emails"] = [{"uid": 1, "folder": "INBOX"}]

            save_checkpoint(checkpoint_path, checkpoint)

            self.assertEqual(load_checkpoint(checkpoint_path, config), checkpoint)

    def test_load_checkpoint_ignores_checkpoint_when_config_differs(self):
        with TemporaryDirectory() as temp_dir:
            checkpoint_path = Path(temp_dir) / "checkpoint.json"
            checkpoint = new_checkpoint({"folder": None, "limit": None, "target_folders": ["INBOX"]})

            save_checkpoint(checkpoint_path, checkpoint)

            loaded = load_checkpoint(
                checkpoint_path,
                {"folder": "Notes", "limit": None, "target_folders": ["Notes"]},
            )
            self.assertIsNone(loaded)

    def test_triage_emails_resumes_after_completed_count(self):
        with TemporaryDirectory() as temp_dir:
            checkpoint_path = Path(temp_dir) / "checkpoint.json"
            config = {"folder": None, "limit": None, "target_folders": ["INBOX"]}
            checkpoint = new_checkpoint(config)
            checkpoint["triaged_count"] = 2
            checkpoint["decisions"] = [
                {"uid": 1, "action": "KEEP", "reason": "existing"},
                {"uid": 2, "action": "DELETE", "reason": "existing"},
            ]
            emails = [
                {"uid": 1, "folder": "INBOX"},
                {"uid": 2, "folder": "INBOX"},
                {"uid": 3, "folder": "INBOX"},
                {"uid": 4, "folder": "INBOX"},
            ]
            triaged_uids = []

            def fake_triage(_client, batch):
                triaged_uids.extend(email["uid"] for email in batch)
                return [
                    {"uid": email["uid"], "action": "KEEP", "reason": "new"}
                    for email in batch
                ]

            decisions = triage_emails_with_checkpoint(
                client=None,
                emails=emails,
                checkpoint=checkpoint,
                checkpoint_path=checkpoint_path,
                batch_size=2,
                triage_fn=fake_triage,
            )

            self.assertEqual(triaged_uids, [3, 4])
            self.assertEqual([decision["uid"] for decision in decisions], [1, 2, 3, 4])
            saved_checkpoint = load_checkpoint(checkpoint_path, config)
            self.assertEqual(saved_checkpoint["triaged_count"], 4)


def _emails(*uids):
    return [{"uid": u, "folder": "INBOX", "sender": f"s{u}", "subject": f"t{u}", "date": None} for u in uids]


class ParseReplyTests(unittest.TestCase):
    def test_reads_plain_json(self):
        out = parse_triage_reply('[{"uid": 1, "action": "DELETE", "reason": "promo"}, {"uid": 2, "action": "KEEP", "reason": "mom"}]', _emails(1, 2))
        self.assertEqual([(d["uid"], d["action"], d["reason"]) for d in out], [(1, "DELETE", "promo"), (2, "KEEP", "mom")])

    def test_strips_code_fences(self):
        out = parse_triage_reply('```json\n[{"uid": 1, "action": "DELETE", "reason": "promo"}]\n```', _emails(1))
        self.assertEqual(out[0]["action"], "DELETE")

    def test_garbled_reply_keeps_the_whole_batch(self):
        out = parse_triage_reply("sorry, here you go: [{uid: 1", _emails(1, 2))
        self.assertEqual({d["action"] for d in out}, {"KEEP"})

    def test_missing_answer_is_kept(self):
        out = parse_triage_reply('[{"uid": 1, "action": "DELETE", "reason": "promo"}]', _emails(1, 2))
        self.assertEqual(out[1]["action"], "KEEP")
        self.assertEqual(out[1]["reason"], "no answer")

    def test_unknown_action_and_unknown_uid_never_delete(self):
        out = parse_triage_reply('[{"uid": 1, "action": "MAYBE"}, {"uid": 99, "action": "DELETE"}]', _emails(1))
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["action"], "KEEP")

    def test_a_uid_sent_back_as_text_still_counts(self):
        out = parse_triage_reply('[{"uid": "1", "action": "DELETE", "reason": "promo"}]', _emails(1))
        self.assertEqual(out[0]["action"], "DELETE")

    def test_the_folder_stamp_rides_along_to_the_decision(self):
        emails = [dict(e, uidvalidity=42) for e in _emails(1)]
        out = parse_triage_reply('[{"uid": 1, "action": "DELETE", "reason": "promo"}]', emails)
        self.assertEqual(out[0]["uidvalidity"], 42)

    def test_prompt_has_every_email_and_the_date(self):
        emails = [dict(e, is_read=False, size_kb=1.0, has_unsub_header=True) for e in _emails(7, 8)]
        prompt = build_triage_prompt(emails, today="2026-12-16")
        self.assertIn("UID=7", prompt)
        self.assertIn("UID=8", prompt)
        self.assertIn("Today's date is 2026-12-16.", prompt)


class FakeImap:
    """Just enough of an IMAP connection to read headers and move mail, with no network."""

    def __init__(self, uidvalidity=7, uids=(), fail_select=False):
        self.uidvalidity, self.uids, self.fail_select = uidvalidity, list(uids), fail_select
        self.moved = []

    def select_folder(self, folder, readonly=False):
        if self.fail_select:
            raise OSError("no such folder")
        return {b"UIDVALIDITY": self.uidvalidity}

    def search(self, criteria):
        return self.uids

    def fetch(self, uids, items):
        env = lambda u: Envelope(b"Tue, 15 Dec 2026 10:00:00 +0000", f"Subject {u}".encode(), (Address(b"Shop", None, b"deals", b"shop.example"),), None, None, None, None, None, None, None)
        return {u: {b"ENVELOPE": env(u), b"FLAGS": (b"\\Seen",), b"RFC822.SIZE": 2048, b"BODY[HEADER.FIELDS (LIST-UNSUBSCRIBE)]": b"List-Unsubscribe: <x>"} for u in uids}

    def move(self, uids, folder):
        self.moved.append((list(uids), folder))


class ReadingTests(unittest.TestCase):
    def test_reads_a_folder_in_chunks_and_stamps_each_email(self):
        chunks = list(iter_folder_headers(FakeImap(uidvalidity=9, uids=range(1, 451)), "INBOX"))
        self.assertEqual([(done, total, len(emails)) for done, total, emails in chunks], [(200, 450, 200), (400, 450, 200), (450, 450, 50)])
        first = chunks[0][2][0]
        self.assertEqual((first["uid"], first["folder"], first["uidvalidity"]), (1, "INBOX", 9))
        self.assertEqual((first["sender"], first["subject"], first["is_read"], first["has_unsub_header"]), ("Shop <deals@shop.example>", "Subject 1", True, True))

    def test_skips_sent_drafts_trash_junk_and_archive(self):
        self.assertEqual(cleanable(["INBOX", "Sent Messages", "Drafts", "Deleted Messages", "Junk", "Archive", "Receipts"]), ["INBOX", "Receipts"])


class MoveToTrashTests(unittest.TestCase):
    def test_moves_what_was_read_under_the_same_stamp(self):
        imap = FakeImap(uidvalidity=7)
        moved = move_to_trash(imap, {"INBOX": [{"uid": 1, "uidvalidity": 7}, {"uid": 2, "uidvalidity": 7}]}, "Trash", dry_run=False)
        self.assertEqual((moved, imap.moved), (2, [([1, 2], "Trash")]))

    def test_never_moves_mail_after_the_folder_was_renumbered(self):
        imap = FakeImap(uidvalidity=8)  # the server reset this folder's numbers since it was read
        moved = move_to_trash(imap, {"INBOX": [{"uid": 1, "uidvalidity": 7}]}, "Trash", dry_run=False)
        self.assertEqual((moved, imap.moved), (0, []))

    def test_dry_run_touches_nothing(self):
        imap = FakeImap()
        self.assertEqual(move_to_trash(imap, {"INBOX": [{"uid": 1, "uidvalidity": 7}]}, "Trash"), 1)
        self.assertEqual(imap.moved, [])


if __name__ == "__main__":
    unittest.main()
