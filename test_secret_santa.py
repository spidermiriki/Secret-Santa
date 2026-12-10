import random
import unittest

from secret_santa import build_email, draw


class DrawTest(unittest.TestCase):
    def test_everyone_gives_and_receives_once_never_to_themselves(self):
        for size in range(2, 15):
            people = [{"name": f"P{i}", "email": f"p{i}@example.com"} for i in range(size)]
            for seed in range(50):
                pairs = draw(people, random.Random(seed))
                givers = [g["name"] for g, _ in pairs]
                receivers = [r["name"] for _, r in pairs]

                self.assertEqual(sorted(givers), sorted(p["name"] for p in people))
                self.assertEqual(sorted(receivers), sorted(p["name"] for p in people))
                for giver, receiver in pairs:
                    self.assertNotEqual(giver["name"], receiver["name"])


class EmailTest(unittest.TestCase):
    def test_email_contains_receiver_and_escapes_html(self):
        msg = build_email(
            {"name": "Alice", "email": "alice@example.com"},
            {"name": "<Bob>", "email": "bob@example.com"},
            {"title": "Secret Santa"},
        )
        self.assertEqual(msg["To"], "alice@example.com")
        html_part = msg.get_body(preferencelist=("html",)).get_content()
        self.assertIn("&lt;Bob&gt;", html_part)
        self.assertNotIn("<Bob>", html_part)


if __name__ == "__main__":
    unittest.main()
