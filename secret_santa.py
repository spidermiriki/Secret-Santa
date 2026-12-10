"""Secret Santa : tirage au sort et envoi des résultats par email."""

import argparse
import base64
import html
import json
import os
import random
import smtplib
import ssl
import sys
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DRAWS_DIR = ROOT / "tirages"


def load_env(path):
    """Charge un fichier .env simple (CLE=valeur) dans os.environ."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def is_valid_email(email):
    local, _, domain = email.partition("@")
    return bool(local) and "." in domain and " " not in email


def validate_participants(participants):
    if len(participants) < 2:
        raise ValueError("Il faut au moins 2 participants.")

    names = [p["name"].strip() for p in participants]
    emails = [p["email"].strip().lower() for p in participants]
    if len(set(n.lower() for n in names)) != len(names):
        raise ValueError("Deux participants ont le même nom.")
    if len(set(emails)) != len(emails):
        raise ValueError("Deux participants ont le même email.")
    for p in participants:
        if not isinstance(p.get("wishlist", ""), str):
            raise ValueError(f"La wishlist de {p['name']} doit être un texte.")
    for email in emails:
        if not is_valid_email(email):
            raise ValueError(f"Email invalide : {email}")


def load_config(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    validate_participants(data.get("participants", []))
    return data


def draw(participants, rng=random):
    """Associe chaque participant à la personne à qui il offre un cadeau.

    Les participants sont mélangés puis placés en cercle : chacun offre à son
    voisin. Ainsi tout le monde donne exactement un cadeau, tout le monde en
    reçoit exactement un, et personne ne peut se tirer lui-même.
    """
    shuffled = list(participants)
    rng.shuffle(shuffled)
    return [
        (giver, shuffled[(i + 1) % len(shuffled)])
        for i, giver in enumerate(shuffled)
    ]


def _encode(person):
    return base64.b64encode(json.dumps(person, ensure_ascii=False).encode("utf-8")).decode("ascii")


def _decode(value):
    return json.loads(base64.b64decode(value).decode("utf-8"))


def save_draw(pairs, event, directory=DRAWS_DIR):
    """Enregistre le tirage dans un fichier JSON.

    La personne tirée est encodée pour que l'organisateur ne découvre pas les
    résultats par accident en ouvrant le fichier. Ce n'est pas un chiffrement :
    quelqu'un qui veut vraiment tricher peut le décoder.
    """
    directory.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    path = directory / f"tirage-{now:%Y-%m-%d_%H%M%S}.json"
    record = {
        "created_at": now.isoformat(timespec="seconds"),
        "event": event,
        "pairs": [
            {"giver": {"name": g["name"], "email": g["email"]}, "receiver": _encode(r)}
            for g, r in pairs
        ],
    }
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def latest_draw(directory=DRAWS_DIR):
    draws = sorted(directory.glob("tirage-*.json")) if directory.exists() else []
    if not draws:
        raise FileNotFoundError("Aucun tirage enregistré dans le dossier tirages/.")
    return draws[-1]


def load_draw(path):
    """Renvoie (paires, event) d'un tirage enregistré."""
    record = json.loads(path.read_text(encoding="utf-8"))
    pairs = [(p["giver"], _decode(p["receiver"])) for p in record["pairs"]]
    return pairs, record.get("event", {})


NO_WISHLIST_PENDING = (
    "La personne que tu as piochée n'a pas mis de wishlist. Elle va recevoir un lien "
    "pour en faire une, et tu recevras un mail avec sa wishlist."
)
NO_WISHLIST = "La personne que tu as piochée n'a pas mis de wishlist."


def _multiline(text):
    """Échappe un texte libre et garde ses retours à la ligne en HTML."""
    return html.escape(text).replace("\n", "<br>")


def _wishlist_box(name, wishlist):
    return (
        '<div style="margin:24px 0 0;padding:18px 20px;border-radius:12px;background:#fdf6e3;'
        'border-left:5px solid #b3202a;text-align:left;">'
        '<div style="font-size:13px;color:#b3202a;text-transform:uppercase;letter-spacing:2px;'
        f'font-weight:bold;">La wishlist de {html.escape(name)}</div>'
        f'<div style="margin-top:10px;font-size:16px;color:#222;line-height:1.6;">{_multiline(wishlist)}</div>'
        "</div>"
    )


def _button(url, label):
    return (
        '<p style="margin:24px 0 0;">'
        f'<a href="{html.escape(url)}" style="display:inline-block;padding:12px 22px;border-radius:999px;'
        'background:#1f6b3a;color:#ffffff;font-size:15px;font-weight:bold;text-decoration:none;">'
        f"{html.escape(label)}</a></p>"
    )


def _email_html(title, inner):
    """Habillage commun des emails : en-tête rouge, contenu, pied vert."""
    return f"""\
<!DOCTYPE html>
<html lang="fr">
<body style="margin:0;padding:0;background:#f4efe6;font-family:Georgia,'Times New Roman',serif;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f4efe6;padding:32px 12px;">
    <tr><td align="center">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#ffffff;border-radius:16px;overflow:hidden;box-shadow:0 4px 18px rgba(0,0,0,0.08);">
        <tr><td style="background:#b3202a;padding:28px 24px;text-align:center;">
          <h1 style="margin:0;color:#ffffff;font-size:26px;font-weight:normal;letter-spacing:1px;">{html.escape(title)}</h1>
        </td></tr>
        <tr><td style="padding:32px 28px;text-align:center;">
          {inner}
          <p style="margin:28px 0 0;font-size:14px;color:#888;font-style:italic;">Chut... c'est un secret, ne le dis à personne !</p>
        </td></tr>
        <tr><td style="background:#1f6b3a;padding:14px;text-align:center;color:#ffffff;font-size:13px;">Joyeuses fêtes !</td></tr>
      </table>
    </td></tr>
  </table>
</body>
</html>
"""


def _receiver_box(name):
    return (
        '<div style="margin:24px auto 0;padding:24px 16px;border:3px dashed #1f6b3a;border-radius:14px;background:#eef7f0;">'
        '<div style="font-size:14px;color:#1f6b3a;text-transform:uppercase;letter-spacing:3px;">Ta personne</div>'
        f'<div style="margin-top:10px;font-size:40px;font-weight:bold;color:#b3202a;line-height:1.2;">{html.escape(name)}</div>'
        "</div>"
    )


def build_email(giver, receiver, event, note=None, wishlist_url=None):
    """Construit l'email du tirage envoyé à `giver`.

    `note` s'affiche en haut (ex. nouveau tirage). `wishlist_url` est le lien
    personnel du site pour que `giver` écrive sa propre wishlist ; sans lui
    (script en terminal), on ne promet pas de wishlist à venir.
    """
    title = event.get("title") or "Secret Santa"
    budget = event.get("budget")
    date = event.get("date")
    message = event.get("message")
    their_wishlist = (receiver.get("wishlist") or "").strip()
    own_wishlist = (giver.get("wishlist") or "").strip()
    no_wishlist = NO_WISHLIST_PENDING if wishlist_url else NO_WISHLIST

    details_text = []
    details_html = []
    if budget:
        details_text.append(f"Budget : {budget}")
        details_html.append(f"<strong>Budget :</strong> {html.escape(budget)}")
    if date:
        details_text.append(f"Date de l'échange : {date}")
        details_html.append(f"<strong>Date de l'échange :</strong> {html.escape(date)}")

    if their_wishlist:
        wishlist_text = [f"La wishlist de {receiver['name']} :", their_wishlist]
    else:
        wishlist_text = [no_wishlist]

    own_text = []
    if wishlist_url:
        if own_wishlist:
            own_text = ["", f"Modifier ma wishlist : {wishlist_url}"]
        else:
            own_text = ["", "Tu n'as pas encore de wishlist. Fais-la ici pour aider ton Père Noël secret :", wishlist_url]

    text = "\n".join(
        [
            *([note, ""] if note else []),
            f"Bonjour {giver['name']} !",
            "",
            f"Le tirage du {title} a été fait.",
            "",
            f"Tu dois offrir un cadeau à : {receiver['name'].upper()}",
            "",
            *wishlist_text,
            "",
            *details_text,
            *([message] if message else []),
            *own_text,
            "",
            "Chut... c'est un secret, ne le dis à personne !",
        ]
    )

    note_block = ""
    if note:
        note_block = (
            '<p style="margin:0 0 20px;padding:12px 14px;border-radius:10px;'
            'background:#fff4d6;color:#7a5200;font-size:15px;">'
            f"{html.escape(note)}</p>"
        )
    if their_wishlist:
        wishlist_block = _wishlist_box(receiver["name"], their_wishlist)
    else:
        wishlist_block = (
            '<p style="margin:24px 0 0;padding:14px 16px;border-radius:12px;background:#f3f3f3;'
            f'color:#555;font-size:15px;font-style:italic;">{html.escape(no_wishlist)}</p>'
        )
    details_block = ""
    if details_html:
        details_block = (
            '<p style="margin:24px 0 0;font-size:15px;color:#444;line-height:1.8;">'
            + "<br>".join(details_html)
            + "</p>"
        )
    message_block = ""
    if message:
        message_block = (
            '<p style="margin:16px 0 0;font-size:15px;color:#444;">'
            f"{html.escape(message)}</p>"
        )
    own_block = ""
    if wishlist_url:
        if own_wishlist:
            own_block = (
                '<p style="margin:24px 0 0;font-size:14px;">'
                f'<a href="{html.escape(wishlist_url)}" style="color:#1f6b3a;">Modifier ma wishlist</a></p>'
            )
        else:
            own_block = (
                '<p style="margin:28px 0 0;font-size:15px;color:#444;">Tu n\'as pas encore de wishlist. '
                "Fais-la pour aider ton Père Noël secret :</p>"
                + _button(wishlist_url, "Faire ma wishlist")
            )

    inner = f"""
          {note_block}
          <p style="margin:0;font-size:18px;color:#222;">Bonjour <strong>{html.escape(giver['name'])}</strong> !</p>
          <p style="margin:16px 0 0;font-size:16px;color:#555;">Le tirage a été fait. Cette année, tu offres un cadeau à&nbsp;:</p>
          {_receiver_box(receiver['name'])}
          {wishlist_block}
          {details_block}
          {message_block}
          {own_block}"""

    msg = EmailMessage()
    msg["Subject"] = f"{title} : découvre ta personne !"
    msg["To"] = giver["email"]
    msg.set_content(text)
    msg.add_alternative(_email_html(title, inner), subtype="html")
    return msg


def build_wishlist_link_email(person, event, wishlist_url):
    """Email envoyé à une personne déjà inscrite qui repasse par le lien d'invitation."""
    title = event.get("title") or "Secret Santa"
    has_wishlist = bool((person.get("wishlist") or "").strip())
    action = "modifier ta wishlist" if has_wishlist else "faire ta wishlist"
    label = "Modifier ma wishlist" if has_wishlist else "Faire ma wishlist"

    text = "\n".join(
        [
            f"Bonjour {person['name']} !",
            "",
            f"Tu es déjà inscrit·e au {title}.",
            f"Tu peux {action} ici : {wishlist_url}",
        ]
    )
    inner = f"""
          <p style="margin:0;font-size:18px;color:#222;">Bonjour <strong>{html.escape(person['name'])}</strong> !</p>
          <p style="margin:16px 0 0;font-size:16px;color:#555;">Tu es déjà inscrit·e à ce Secret Santa. Tu peux {action}&nbsp;:</p>
          {_button(wishlist_url, label)}"""

    msg = EmailMessage()
    msg["Subject"] = f"{title} : tu es déjà inscrit·e"
    msg["To"] = person["email"]
    msg.set_content(text)
    msg.add_alternative(_email_html(title, inner), subtype="html")
    return msg


def build_wishlist_email(giver, receiver, event):
    """Email envoyé à `giver` quand `receiver` (sa personne) écrit ou modifie sa wishlist."""
    title = event.get("title") or "Secret Santa"
    wishlist = (receiver.get("wishlist") or "").strip()

    text = "\n".join(
        [
            f"Bonjour {giver['name']} !",
            "",
            f"{receiver['name']}, la personne que tu as piochée, a écrit sa wishlist :",
            "",
            wishlist,
            "",
            "Chut... c'est un secret, ne le dis à personne !",
        ]
    )
    inner = f"""
          <p style="margin:0;font-size:18px;color:#222;">Bonjour <strong>{html.escape(giver['name'])}</strong> !</p>
          <p style="margin:16px 0 0;font-size:16px;color:#555;">La personne que tu as piochée a écrit sa wishlist&nbsp;:</p>
          {_receiver_box(receiver['name'])}
          {_wishlist_box(receiver['name'], wishlist)}"""

    msg = EmailMessage()
    msg["Subject"] = f"{title} : la wishlist de {receiver['name']}"
    msg["To"] = giver["email"]
    msg.set_content(text)
    msg.add_alternative(_email_html(title, inner), subtype="html")
    return msg


def smtp_settings():
    missing = [k for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD") if not os.environ.get(k)]
    if missing:
        raise ValueError(f"Variables manquantes dans .env : {', '.join(missing)}")
    return {
        "host": os.environ["SMTP_HOST"],
        "port": int(os.environ.get("SMTP_PORT", "587")),
        "user": os.environ["SMTP_USER"],
        "password": os.environ["SMTP_PASSWORD"],
        "sender_name": os.environ.get("SENDER_NAME", "Secret Santa"),
    }


def open_smtp(settings):
    context = ssl.create_default_context()
    if settings["port"] == 465:
        server = smtplib.SMTP_SSL(settings["host"], settings["port"], context=context, timeout=30)
    else:
        server = smtplib.SMTP(settings["host"], settings["port"], timeout=30)
        server.starttls(context=context)
    server.login(settings["user"], settings["password"])
    return server


def send_all(messages, settings):
    with open_smtp(settings) as server:
        for msg in messages:
            msg["From"] = f"{settings['sender_name']} <{settings['user']}>"
            server.send_message(msg)
            print(f"  Email envoyé à {msg['To']}")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Tirage au sort Secret Santa et envoi par email.")
    parser.add_argument(
        "-c", "--config", default=ROOT / "participants.json", type=Path,
        help="Fichier JSON des participants (défaut : participants.json)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="Fait le tirage sans envoyer d'email et sans révéler les résultats",
    )
    parser.add_argument(
        "--preview", action="store_true",
        help="Génère preview.html avec un email d'exemple (noms fictifs)",
    )
    parser.add_argument(
        "--resend", metavar="NOM",
        help="Renvoie son email à un participant à partir du tirage enregistré, sans refaire le tirage",
    )
    parser.add_argument(
        "--draw", type=Path,
        help="Fichier de tirage à utiliser avec --resend (défaut : le plus récent dans tirages/)",
    )
    args = parser.parse_args()

    if args.preview:
        example = build_email(
            {"name": "Alice", "email": "alice@example.com"},
            {
                "name": "Bob",
                "email": "bob@example.com",
                "wishlist": "Un livre de cuisine italienne\nDes chaussettes de Noël bien moches\nDu chocolat noir",
            },
            {"title": "Secret Santa 2026", "budget": "20 €", "date": "24 décembre"},
        )
        html_part = example.get_body(preferencelist=("html",)).get_content()
        (ROOT / "preview.html").write_text(html_part, encoding="utf-8")
        print("Aperçu généré : preview.html")
        return

    load_env(ROOT / ".env")

    if args.resend:
        try:
            draw_path = args.draw or latest_draw()
            pairs, event = load_draw(draw_path)
        except (FileNotFoundError, ValueError, KeyError) as e:
            sys.exit(f"Impossible de lire le tirage : {e}")
        matches = [(g, r) for g, r in pairs if g["name"].lower() == args.resend.strip().lower()]
        if not matches:
            names = ", ".join(g["name"] for g, _ in pairs)
            sys.exit(f"« {args.resend} » ne fait pas partie de ce tirage. Participants : {names}")
        giver, receiver = matches[0]
        print(f"Tirage utilisé : {draw_path.name}")
        try:
            send_all([build_email(giver, receiver, event)], smtp_settings())
        except ValueError as e:
            sys.exit(str(e))
        except smtplib.SMTPException as e:
            sys.exit(f"Erreur d'envoi : {e}")
        return

    try:
        config = load_config(args.config)
    except FileNotFoundError:
        sys.exit(f"Fichier introuvable : {args.config} (copie participants.example.json)")
    except (ValueError, KeyError) as e:
        sys.exit(f"Erreur dans la configuration : {e}")

    participants = config["participants"]
    event = config.get("event", {})
    pairs = draw(participants)
    messages = [build_email(giver, receiver, event) for giver, receiver in pairs]

    print(f"Tirage effectué pour {len(participants)} participants.")
    if args.dry_run:
        print("Mode test : aucun email envoyé ni tirage enregistré. Destinataires prévus :")
        for msg in messages:
            print(f"  - {msg['To']}")
        return

    # Enregistré avant l'envoi : si un envoi échoue, on peut renvoyer avec --resend.
    draw_path = save_draw(pairs, event)
    print(f"Tirage enregistré : tirages/{draw_path.name}")

    try:
        send_all(messages, smtp_settings())
    except ValueError as e:
        sys.exit(str(e))
    except smtplib.SMTPException as e:
        sys.exit(f"Erreur d'envoi : {e}")
    print("Tous les emails ont été envoyés. Joyeux Noël !")


if __name__ == "__main__":
    main()
