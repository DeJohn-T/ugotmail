import unittest

import web_app


def d(uid, folder="INBOX", action="DELETE"):
    return {"uid": uid, "folder": folder, "action": action, "reason": "", "sender": "", "subject": "", "date": None}


class PickTrashTests(unittest.TestCase):
    def test_only_what_the_person_left_in_trash(self):
        decisions = [d(1), d(2), d(3, action="KEEP")]
        # they flipped 2 to keep and 3 to trash
        picked = web_app.pick_trash(decisions, [{"uid": 1, "folder": "INBOX"}, {"uid": 3, "folder": "INBOX"}])
        self.assertEqual([p["uid"] for p in picked], [1, 3])

    def test_cannot_name_mail_the_run_never_read(self):
        picked = web_app.pick_trash([d(1)], [{"uid": 999, "folder": "INBOX"}, {"uid": 1, "folder": "Work"}])
        self.assertEqual(picked, [])

    def test_same_uid_in_two_folders_stays_separate(self):
        decisions = [d(7, "INBOX"), d(7, "Notes")]
        picked = web_app.pick_trash(decisions, [{"uid": 7, "folder": "Notes"}, {"uid": 7, "folder": "Notes"}])
        self.assertEqual([(p["folder"], p["uid"]) for p in picked], [("Notes", 7)])


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = web_app.app.test_client()
        web_app._run["decisions"] = []

    def test_serves_the_same_page_as_the_website(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"You Got", r.data)
        self.assertEqual(self.client.get("/sample.json").status_code, 200)
        # the background video has to come in pieces, or Safari will not play it
        part = self.client.get("/bg.mp4", headers={"Range": "bytes=0-99"})
        self.assertEqual(part.status_code, 206)
        self.assertEqual(len(part.data), 100)

    def test_says_it_is_local(self):
        self.assertEqual(self.client.get("/api/mode").get_json(), {"mode": "local"})

    def test_delete_with_nothing_to_move_does_not_touch_mail(self):
        r = self.client.post("/api/delete", json={"trash": [{"uid": 1, "folder": "INBOX"}]})
        self.assertEqual(r.status_code, 400)

    def test_no_path_tricks(self):
        self.assertEqual(self.client.get("/../cleaner.py").status_code, 404)


if __name__ == "__main__":
    unittest.main()
