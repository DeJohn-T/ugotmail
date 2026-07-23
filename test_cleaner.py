import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from cleaner import (
    decode_str,
    load_checkpoint,
    new_checkpoint,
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


if __name__ == "__main__":
    unittest.main()
