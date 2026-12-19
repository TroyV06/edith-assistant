"""Offline tests: the LLM and the jobs API are faked, so these run without keys.  python3 test_job_scout.py"""
import json
import tempfile
import threading
import unittest
import urllib.request

import job_scout as js

FAKE = [{"title": "Graduate AI Engineer", "company": "A", "location": "Sydney", "pay": "", "link": "l1", "desc": ""},
        {"title": "Forklift driver", "company": "B", "location": "Sydney", "pay": "", "link": "l2", "desc": ""}]


class JobScoutTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        js.JOBS_FILE, js.TRACKER_FILE = d + "/jobs.json", d + "/tracker.json"
        js.config = lambda: {"gemini_api_key": "x"}
        js.profile = lambda: "PROFILE: test"
        js.adzuna_search = lambda cfg, days=3: [dict(f) for f in FAKE]
        self.prompts = []

        def fake_llm(prompt, key):
            self.prompts.append(prompt)
            return {"jobs": [{"i": 0, "fit": 9, "why": "target role"}, {"i": 1, "fit": 2, "why": "unrelated"}]}
        js.gemini_json = fake_llm

    def test_scan_hides_low_fit_and_skips_seen_jobs(self):
        kept = js.scan()
        self.assertEqual([j["title"] for j in kept], ["Graduate AI Engineer"])
        self.assertEqual(js.scan(), [])            # same listings again: nothing new
        self.assertEqual(len(self.prompts), 1)     # ...and no second LLM call

    def test_feedback_is_fed_into_the_next_prompt(self):
        jid = js.scan()[0]["id"]
        self.assertTrue(js.rate(jid, "up", "exactly my kind of job"))
        self.assertFalse(js.rate("unknown", "up"))
        text = js.feedback_text(js.load_json(js.JOBS_FILE, {}))
        self.assertIn("WANTS roles like: Graduate AI Engineer", text)
        self.assertIn("exactly my kind of job", text)

    def test_tracker_add_update_validate(self):
        r = js.tracker_save({"company": "A", "role": "Grad", "status": "Weird"})
        self.assertEqual(r["item"]["status"], "Applied")          # unknown status falls back
        self.assertFalse(js.tracker_save({"notes": "x"})["ok"])   # needs company or role
        js.tracker_save({"id": r["item"]["id"], "status": "Interview"})
        apps = js.load_json(js.TRACKER_FILE, {})["apps"]
        self.assertEqual((len(apps), apps[0]["status"]), (1, "Interview"))

    def test_http_api(self):
        item = js.tracker_save({"company": "A", "role": "Grad"})["item"]
        srv = js.ThreadingHTTPServer(("127.0.0.1", 0), js.Handler)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            self.assertEqual(json.load(urllib.request.urlopen(base + "/tracker/list"))["apps"][0]["company"], "A")
            req = urllib.request.Request(base + "/tracker/save", method="POST",
                                         data=json.dumps({"id": item["id"], "delete": True}).encode())
            self.assertTrue(json.load(urllib.request.urlopen(req))["ok"])
            self.assertEqual(js.load_json(js.TRACKER_FILE, {})["apps"], [])
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
