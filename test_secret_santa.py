import random
import tempfile
import unittest
from pathlib import Path

from secret_santa import build_email, draw, latest_draw, load_draw, save_draw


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


class WishlistEmailTest(unittest.TestCase):
    def test_receiver_wishlist_is_shown(self):
        msg = build_email(
            {"name": "Alice", "email": "a@example.com"},
            {"name": "Bob", "email": "b@example.com", "wishlist": "Un livre\nDu thé"},
            {"title": "Secret Santa"},
        )
        self.assertIn(">Un livre</li>", msg.get_body(preferencelist=("html",)).get_content())
        self.assertIn("- Un livre\n- Du thé", msg.get_body(preferencelist=("plain",)).get_content())

    def test_missing_wishlist_in_terminal_does_not_promise_a_mail(self):
        msg = build_email(
            {"name": "Alice", "email": "a@example.com"},
            {"name": "Bob", "email": "b@example.com"},
            {"title": "Secret Santa"},
        )
        text = msg.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("n'a pas mis de wishlist", text)
        self.assertNotIn("tu recevras un mail", text)


class SaveDrawTest(unittest.TestCase):
    def test_saved_draw_can_be_reloaded_without_showing_receivers(self):
        people = [
            {"name": "Alice", "email": "alice@example.com"},
            {"name": "Bérénice", "email": "berenice@example.com"},
            {"name": "Chloé", "email": "chloe@example.com"},
        ]
        pairs = draw(people, random.Random(1))
        event = {"title": "Secret Santa"}

        with tempfile.TemporaryDirectory() as tmp:
            path = save_draw(pairs, event, Path(tmp))
            self.assertEqual(latest_draw(Path(tmp)), path)

            # Chaque email n'apparaît qu'une fois en clair : côté « giver ».
            content = path.read_text(encoding="utf-8")
            for person in people:
                self.assertEqual(content.count(person["email"]), 1)

            loaded_pairs, loaded_event = load_draw(path)
            self.assertEqual(loaded_pairs, pairs)
            self.assertEqual(loaded_event, event)

    def test_latest_draw_without_any_draw(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileNotFoundError):
                latest_draw(Path(tmp))


if __name__ == "__main__":
    unittest.main()
