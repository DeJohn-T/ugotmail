import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from cleaner import (
    build_triage_prompt,
    decode_str,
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

    def test_prompt_has_every_email_and_the_date(self):
        emails = [dict(e, is_read=False, size_kb=1.0, has_unsub_header=True) for e in _emails(7, 8)]
        prompt = build_triage_prompt(emails, today="2026-12-16")
        self.assertIn("UID=7", prompt)
        self.assertIn("UID=8", prompt)
        self.assertIn("Today's date is 2026-12-16.", prompt)


if __name__ == "__main__":
    unittest.main()
