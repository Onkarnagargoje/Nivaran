import os, tempfile, unittest

tmp = tempfile.TemporaryDirectory()
os.environ["NIVARAN_DB"] = os.path.join(tmp.name, "test.db")
import app
from trace_export import batch


class Flow(unittest.TestCase):
    def setUp(self):
        self.db = app.connect()
        self.addCleanup(self.db.close)

    def call(self, path, admin=False, **p):
        return app.api(self.db, path, p, app.PIN if admin else "")

    def submit(self, text, k="C001", town="Loha"):
        return self.call("grievances", text=text, category=k, town=town, confirmed=True)

    def test_data(self):
        self.assertEqual(
            [len(app.cats), len(app.deps), len(app.history)], [30, 20, 800]
        )
        for text in ["लोहा येथे खड्डे आहेत", "लोहा में गड्ढे हैं", "Potholes in Loha"]:
            x = self.call("draft", text=text)
            self.assertEqual(
                (x["town"], x["category"], len(app.model.assess(text)["evidence"])),
                ("Loha", "C001", 3),
            )

    def test_access(self):
        with self.assertRaises(ValueError):
            self.call("queue")
        with self.assertRaises(ValueError):
            self.call("grievances", text="potholes")
        x = self.submit("large potholes")
        with self.assertRaises(ValueError):
            self.call("track", id=x["id"], secret="wrong")
        with self.assertRaises(ValueError):
            self.call("action", action="Resolve", **x)

    def test_policy(self):
        for k, c in app.cats.items():
            if "True" in [c["sensitive"], c["identity_hiding"]]:
                x = self.submit("Register a record check for certificate", k)
                self.assertEqual(self.call("track", **x)["status"], "Human review")
        x = self.submit(
            "Threat and harassment, register a record check for certificate", "C013"
        )
        self.assertEqual(self.call("track", **x)["status"], "Human review")
        with self.assertRaises(ValueError):
            self.call("action", action="Confirm", **x)
        self.assertNotIn("harassment", str(batch(self.call("audit", True))))

    def test_feedback(self):
        x = self.submit("Register a record check for certificate", "C013")
        self.call("action", action="Dispute", **x)
        self.assertEqual(self.call("track", **x)["status"], "Reopened")
        self.call("action", True, action="Resolve", note="Record checked", **x)
        self.call("action", action="Confirm", **x)
        self.assertEqual(self.call("track", **x)["status"], "Closed")

    def test_group(self):
        a, b, c = [self.submit("large potholes") for _ in range(3)]
        self.assertNotEqual(a, b)
        self.call("action", True, action="Group", **c)
        rows = self.call("queue", True)
        self.assertTrue(rows[0]["alert"])
        self.assertEqual(len(set(x["group"] for x in rows)), 1)
        self.assertTrue(rows[0]["group"])
        self.assertFalse(
            self.call("draft", text="something happened")["confidence"] >= 80
        )

    def test_extensions(self):
        d = self.call("draft", text="Big potholes near market")
        self.assertIn("taluka", d["missing"])
        self.assertIn("policy_flags", d)
        self.assertIn("evidence", d)
        hits = self.call("history", True, q="pothole", limit=5)
        self.assertTrue(len(hits) > 0 and len(hits) <= 5)
        x = self.submit("Potholes on highway in Loha", "C001", "Loha")
        wos = self.call("work-orders", True)
        self.assertTrue(any(w["grievance_id"] == x["id"] for w in wos))
        wo2 = self.call("work-orders", True, grievance_id=x["id"], notes="Manual dispatch")
        self.assertTrue(wo2["wo_id"].startswith("WO-"))
        st = self.call("stats", True)
        self.assertTrue(st["total"] >= 1 and st["work_orders"] >= 2)
        audit = self.call("audit", True)
        self.assertTrue(all("policy_rule" in e for e in audit[:5]))
