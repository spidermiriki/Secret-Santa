import os
import re
import tempfile
import unittest
from unittest import mock

_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = os.path.join(_tmp.name, "test.db")

import app as web  # noqa: E402  (la base doit être configurée avant l'import)
import database as db  # noqa: E402


class WebTest(unittest.TestCase):
    def setUp(self):
        web.app.config["TESTING"] = True
        self.client = web.app.test_client()
        self.sent = []
        patcher = mock.patch.object(web, "deliver", side_effect=self._deliver)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _deliver(self, messages):
        self.sent.extend(messages)
        return []

    def create_group(self, people=(("Alice", "alice@example.com"), ("Bob", "bob@example.com"))):
        response = self.client.post("/creer", data={
            "title": "Noël en famille",
            "name": [p[0] for p in people],
            "email": [p[1] for p in people],
        })
        self.assertEqual(response.status_code, 302)
        token = response.headers["Location"].rsplit("/", 1)[-1]
        with web.app.app_context():
            group = db.group_by_token(web.get_db(), "admin_token", token)
        return token, group

    def people(self, group):
        with web.app.app_context():
            return db.participants(web.get_db(), group["id"])

    def test_create_group_and_manage_page(self):
        token, group = self.create_group()
        page = self.client.get(f"/gerer/{token}").get_data(as_text=True)
        self.assertIn("Noël en famille", page)
        self.assertIn("alice@example.com", page)
        self.assertIn(f"/rejoindre/{group['invite_token']}", page)

    def test_create_rejects_duplicate_email(self):
        response = self.client.post("/creer", data={
            "name": ["Alice", "Bob"], "email": ["a@example.com", "A@example.com"],
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn("déjà inscrit", response.get_data(as_text=True))

    def test_join_then_closed(self):
        token, group = self.create_group()
        invite = f"/rejoindre/{group['invite_token']}"
        response = self.client.post(invite, data={"name": "Chloé", "email": "chloe@example.com"})
        self.assertIn("C'est noté, Chloé", response.get_data(as_text=True))
        self.assertEqual(len(self.people(group)), 3)

        self.client.post(f"/gerer/{token}/inscriptions")
        self.client.post(invite, data={"name": "David", "email": "david@example.com"})
        self.assertEqual(len(self.people(group)), 3)
        self.assertIn("fermées", self.client.get(invite).get_data(as_text=True))

    def test_draw_sends_one_email_each_and_hides_results(self):
        people = [(f"P{i}", f"p{i}@example.com") for i in range(6)]
        token, group = self.create_group(people)
        self.client.post(f"/gerer/{token}/tirage")

        self.assertEqual(sorted(m["To"] for m in self.sent), sorted(p[1] for p in people))
        rows = self.people(group)
        self.assertEqual({r["receiver_id"] for r in rows}, {r["id"] for r in rows})
        self.assertTrue(all(r["receiver_id"] != r["id"] for r in rows))

        # La page de gestion ne montre jamais qui a tiré qui.
        page = self.client.get(f"/gerer/{token}").get_data(as_text=True)
        self.assertNotIn("Ta personne", page)

    def test_adding_after_draw_requires_redraw(self):
        token, group = self.create_group()
        self.client.post(f"/gerer/{token}/tirage")
        self.client.post(f"/gerer/{token}/ajouter", data={"name": "Chloé", "email": "c@example.com"})
        page = self.client.get(f"/gerer/{token}").get_data(as_text=True)
        self.assertIn("La liste a changé depuis le tirage", page)

        self.sent.clear()
        chloe = [p for p in self.people(group) if p["name"] == "Chloé"][0]
        self.client.post(f"/gerer/{token}/participants/{chloe['id']}/renvoyer")
        self.assertEqual(self.sent, [])

        self.client.post(f"/gerer/{token}/tirage")
        self.assertEqual(len(self.sent), 3)
        html_part = self.sent[0].get_body(preferencelist=("html",)).get_content()
        self.assertIn("Le tirage a été refait", html_part)

    def test_remove_participant_after_draw(self):
        token, group = self.create_group(
            [("Alice", "a@example.com"), ("Bob", "b@example.com"), ("Chloé", "c@example.com")]
        )
        self.client.post(f"/gerer/{token}/tirage")
        bob = [p for p in self.people(group) if p["name"] == "Bob"][0]
        self.client.post(f"/gerer/{token}/participants/{bob['id']}/retirer")
        self.assertEqual(len(self.people(group)), 2)
        self.assertIn("La liste a changé", self.client.get(f"/gerer/{token}").get_data(as_text=True))

    def test_resend_and_change_email(self):
        token, group = self.create_group()
        self.client.post(f"/gerer/{token}/tirage")
        alice = [p for p in self.people(group) if p["name"] == "Alice"][0]
        self.client.post(f"/gerer/{token}/participants/{alice['id']}/email",
                         data={"email": "alice.new@example.com"})

        self.sent.clear()
        self.client.post(f"/gerer/{token}/participants/{alice['id']}/renvoyer")
        self.assertEqual([m["To"] for m in self.sent], ["alice.new@example.com"])
        html_part = self.sent[0].get_body(preferencelist=("html",)).get_content()
        self.assertTrue(re.search(r">\s*Bob\s*<", html_part))

    def test_participant_limit(self):
        people = [(f"P{i}", f"p{i}@example.com") for i in range(web.MAX_PARTICIPANTS)]
        token, group = self.create_group(people)
        self.client.post(f"/rejoindre/{group['invite_token']}",
                         data={"name": "Extra", "email": "extra@example.com"})
        self.assertEqual(len(self.people(group)), web.MAX_PARTICIPANTS)

    # --- Wishlists -----------------------------------------------------------

    def html_of(self, msg):
        return msg.get_body(preferencelist=("html",)).get_content()

    def sent_to(self, email):
        return [m for m in self.sent if m["To"] == email]

    def wishlist_link(self, msg):
        return re.search(r"https?://[^\s\"<]+/wishlist/[\w-]+", self.html_of(msg)).group(0)

    def test_join_with_wishlist_and_draw_emails(self):
        token, group = self.create_group([("Alice", "a@example.com")])
        invite = f"/rejoindre/{group['invite_token']}"
        self.client.post(invite, data={"name": "Bob", "email": "b@example.com",
                                       "item": ["Un livre", "<Des chaussettes>", ""]})
        self.client.post(f"/gerer/{token}/tirage")

        # Alice a pioché Bob (2 participants) : elle reçoit sa wishlist.
        alice_mail = self.html_of(self.sent_to("a@example.com")[0])
        self.assertIn(">Un livre</li>", alice_mail)
        self.assertIn(">&lt;Des chaussettes&gt;</li>", alice_mail)
        # Alice n'a pas de wishlist : elle reçoit le lien pour en faire une.
        self.assertIn("Faire ma wishlist", alice_mail)

        # Bob a pioché Alice, qui n'a pas de wishlist.
        bob_mail = self.html_of(self.sent_to("b@example.com")[0])
        self.assertIn("n&#x27;a pas mis de wishlist", bob_mail)
        self.assertIn("tu recevras un mail avec sa wishlist", bob_mail)
        self.assertIn("Modifier ma wishlist", bob_mail)

        page = self.client.get(f"/gerer/{token}").get_data(as_text=True)
        self.assertIn("Pas de wishlist", page)

    def test_wishlist_after_draw_is_sent_to_giver(self):
        token, group = self.create_group()
        self.client.post(f"/gerer/{token}/tirage")
        link = self.wishlist_link(self.sent_to("alice@example.com")[0])
        path = link[link.index("/wishlist/"):]
        self.assertIn("Ma wishlist", self.client.get(path).get_data(as_text=True))

        self.sent.clear()
        response = self.client.post(path, data={"item": ["Une plante verte"]}, follow_redirects=True)
        self.assertIn("ton Père Noël secret l&#39;a reçue", response.get_data(as_text=True))
        # Avec 2 participants, c'est Bob qui a pioché Alice.
        self.assertEqual([m["To"] for m in self.sent], ["bob@example.com"])
        self.assertEqual(self.sent[0]["Subject"], "Noël en famille : la wishlist de Alice")
        self.assertIn("Une plante verte", self.html_of(self.sent[0]))

        # Enregistrer sans rien changer n'envoie pas de nouvel email.
        self.sent.clear()
        self.client.post(path, data={"item": ["Une plante verte"]})
        self.assertEqual(self.sent, [])

    def test_wishlist_before_draw_sends_nothing(self):
        token, group = self.create_group()
        self.client.post(f"/rejoindre/{group['invite_token']}", data={"name": "Chloé", "email": "c@example.com"})
        chloe = [p for p in self.people(group) if p["name"] == "Chloé"][0]
        self.client.post(f"/wishlist/{chloe['wishlist_token']}", data={"item": ["Du thé", "  "]})
        self.assertEqual(self.sent, [])
        self.assertEqual([p for p in self.people(group) if p["name"] == "Chloé"][0]["wishlist"], "Du thé")

    def test_already_registered_gets_wishlist_button(self):
        token, group = self.create_group()
        invite = f"/rejoindre/{group['invite_token']}"
        page = self.client.post(invite, data={"name": "Quelqu'un", "email": "ALICE@example.com"}).get_data(as_text=True)
        self.assertIn("Tu es déjà inscrit·e", page)
        self.assertIn("Faire ma wishlist", page)
        self.assertEqual(len(self.people(group)), 2)
        self.assertEqual(self.sent, [])

        alice = [p for p in self.people(group) if p["name"] == "Alice"][0]
        self.assertIn(f'href="/wishlist/{alice["wishlist_token"]}"', page)

        self.client.post(f"/wishlist/{alice['wishlist_token']}", data={"item": ["Du thé", "  "]})
        page = self.client.post(invite, data={"name": "Alice", "email": "alice@example.com"}).get_data(as_text=True)
        self.assertIn("Modifier ma wishlist", page)

    def test_unknown_wishlist_token_is_404(self):
        self.assertEqual(self.client.get("/wishlist/inconnu").status_code, 404)

    def test_donation_button_only_with_url(self):
        with mock.patch.dict(os.environ, {"DONATION_URL": ""}):
            self.assertNotIn("ko-fi", self.client.get("/").get_data(as_text=True).lower())
        with mock.patch.dict(os.environ, {"DONATION_URL": "https://ko-fi.com/secretsanta"}):
            page = self.client.get("/").get_data(as_text=True)
            self.assertIn('href="https://ko-fi.com/secretsanta"', page)
            self.assertIn('rel="noopener"', page)
        with mock.patch.dict(os.environ, {"DONATION_URL": "javascript:alert(1)"}):
            self.assertNotIn("javascript:", self.client.get("/").get_data(as_text=True))

    def test_unknown_token_is_404(self):
        self.assertEqual(self.client.get("/gerer/inconnu").status_code, 404)
        self.assertEqual(self.client.get("/rejoindre/inconnu").status_code, 404)


if __name__ == "__main__":
    unittest.main()
