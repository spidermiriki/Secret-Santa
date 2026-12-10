"""Site web Secret Santa : création de groupes, inscriptions et tirage."""

import difflib
import os
import secrets
import smtplib
import unicodedata
from email.message import EmailMessage

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

import database as db
from secret_santa import (
    ROOT,
    build_email,
    build_wishlist_email,
    draw,
    is_valid_email,
    load_env,
    open_smtp,
    smtp_settings,
)

MAX_PARTICIPANTS = 50
MAX_NAME_LENGTH = 60
MAX_EMAIL_LENGTH = 254
NAME_SIMILARITY = 0.75  # au-delà, deux prénoms sont considérés comme une faute de frappe
MAX_EMAIL_TYPOS = 2     # lettres d'écart tolérées entre deux emails
MAX_WISH_ITEMS = 20
MAX_WISH_ITEM_LENGTH = 200
REDRAW_NOTE = (
    "Le tirage a été refait : oublie la personne de ton email précédent, "
    "voici ta nouvelle personne."
)

load_env(ROOT / ".env")

ON_VERCEL = bool(os.environ.get("VERCEL"))

if ON_VERCEL:
    # Sur Vercel, le disque est effacé et chaque requête peut tomber sur une
    # instance différente : sans ces variables, des données seraient perdues.
    missing = [k for k in ("DATABASE_URL", "SECRET_KEY") if not os.environ.get(k)]
    if missing:
        raise RuntimeError(f"Variables à définir dans Vercel : {', '.join(missing)}")

app = Flask(__name__)
# Vercel est un proxy HTTPS : on lui fait confiance pour l'adresse et le protocole,
# afin que les liens envoyés par email soient en https.
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config["DATABASE"] = (
    os.environ.get("DATABASE_URL")
    or os.environ.get("DATABASE_PATH")
    or str(ROOT / "secret_santa.db")
)


@app.context_processor
def wishlist_limits():
    return {"max_items": MAX_WISH_ITEMS, "max_item_length": MAX_WISH_ITEM_LENGTH}


@app.context_processor
def donation_link():
    """Lien Ko-fi du pied de page, affiché seulement si DONATION_URL est défini."""
    url = os.environ.get("DONATION_URL", "").strip()
    return {"donation_url": url if url.startswith("https://") else None}


def get_db():
    if "db" not in g:
        g.db = db.connect(app.config["DATABASE"])
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


with app.app_context():
    db.init_db(get_db())


# --- Outils -----------------------------------------------------------------


def event_of(group):
    return {
        "title": group["title"],
        "budget": group["budget"],
        "date": group["date"],
        "message": group["message"],
    }


def check_participant(name, email, existing, exclude_id=None):
    """Renvoie un message d'erreur, ou None si le participant peut être ajouté."""
    others = [p for p in existing if p["id"] != exclude_id]
    if not name:
        return "Le nom est obligatoire."
    if len(name) > MAX_NAME_LENGTH:
        return f"Le nom ne doit pas dépasser {MAX_NAME_LENGTH} caractères."
    if len(email) > MAX_EMAIL_LENGTH or not is_valid_email(email):
        return f"L'email « {email} » n'est pas valide."
    if any(p["name"].lower() == name.lower() for p in others):
        return f"Il y a déjà un participant qui s'appelle {name}."
    if any(p["email"] == email.lower() for p in others):
        return f"L'email {email} est déjà inscrit."
    if exclude_id is None and len(existing) >= MAX_PARTICIPANTS:
        return f"Le groupe est complet ({MAX_PARTICIPANTS} participants maximum)."
    return None


def read_wishlist(form):
    """Renvoie (wishlist, erreur) : les idées du formulaire, une par ligne."""
    items = [" ".join(item.split()) for item in form.getlist("item")]
    items = [item for item in items if item]
    if len(items) > MAX_WISH_ITEMS:
        return "", f"La wishlist ne peut pas contenir plus de {MAX_WISH_ITEMS} idées."
    if any(len(item) > MAX_WISH_ITEM_LENGTH for item in items):
        return "", f"Chaque idée doit faire au plus {MAX_WISH_ITEM_LENGTH} caractères."
    return "\n".join(items), None


def wishlist_items(text):
    return text.split("\n") if text else []


def normalize_name(name):
    """Prénom comparable : sans accents, en minuscules, espaces simplifiés."""
    decomposed = unicodedata.normalize("NFKD", name)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return " ".join(without_accents.lower().split())


def names_close(a, b):
    """Vrai si deux prénoms sont identiques ou ne diffèrent que d'une faute de frappe."""
    a, b = normalize_name(a), normalize_name(b)
    return a == b or difflib.SequenceMatcher(None, a, b).ratio() >= NAME_SIMILARITY


def edit_distance(a, b):
    """Nombre minimal de lettres à ajouter, retirer ou changer pour passer de a à b."""
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        current = [i]
        for j, cb in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def mask_email(email):
    local, _, domain = email.partition("@")
    return f"{local[:2]}***@{domain}"


def find_registration(people, name, email):
    """Cherche si la personne qui s'inscrit l'est déjà, fautes de frappe comprises.

    Renvoie (cas, participant) avec cas parmi :
    - "same" : même email et même prénom ;
    - "confirm_name" : même email, prénom proche → on demande « Es-tu bien X ? » ;
    - "email_taken" : même email, prénom différent → refus ;
    - "confirm_email" : email et prénom proches d'un seul inscrit → on demande si c'est son adresse ;
    - "choose" : plusieurs inscrits proches (ex. Bob et Bobby) → on demande lequel ;
    - None : personne de connu.
    Pour "choose", le second élément est la liste des candidats.
    """
    email = email.lower()
    for p in people:
        if p["email"] == email:
            if normalize_name(p["name"]) == normalize_name(name):
                return "same", p
            if names_close(p["name"], name):
                return "confirm_name", p
            return "email_taken", p
    candidates = [
        p for p in people
        if edit_distance(p["email"], email) <= MAX_EMAIL_TYPOS and names_close(p["name"], name)
    ]
    if len(candidates) > 1:
        return "choose", candidates
    if candidates:
        return "confirm_email", candidates[0]
    return None, None


def draw_is_stale(people):
    """Vrai si la liste a changé depuis le tirage (ajout ou retrait d'un participant)."""
    receivers = [p["receiver_id"] for p in people]
    return None in receivers or set(receivers) != {p["id"] for p in people}


def deliver(messages):
    """Envoie les emails et renvoie la liste des adresses qui ont échoué."""
    settings = smtp_settings()
    failed = []
    with open_smtp(settings) as server:
        for msg in messages:
            msg["From"] = f"{settings['sender_name']} <{settings['user']}>"
            try:
                server.send_message(msg)
            except smtplib.SMTPException:
                failed.append(msg["To"])
    return failed


def wishlist_url(person):
    return url_for("wishlist", token=person["wishlist_token"], _external=True)


def draw_email(person, receiver, group, note=None):
    return build_email(dict(person), dict(receiver), event_of(group), note, wishlist_url(person))


def send_draw_emails(group, people, note=None):
    by_id = {p["id"]: p for p in people}
    messages = [draw_email(p, by_id[p["receiver_id"]], group, note) for p in people]
    try:
        failed = deliver(messages)
    except (ValueError, OSError, smtplib.SMTPException):
        app.logger.exception("Échec de l'envoi des emails")
        flash(
            "Le tirage est enregistré, mais les emails n'ont pas pu partir. "
            "Réessaie avec les boutons « Renvoyer ».",
            "error",
        )
        return
    if failed:
        flash(f"Tirage enregistré, mais ces emails ont échoué : {', '.join(failed)}.", "error")
    else:
        flash(f"Tirage effectué ! {len(messages)} emails envoyés.", "success")


def send_admin_links(group, email):
    manage_url = url_for("manage", token=group["admin_token"], _external=True)
    invite_url = url_for("join", token=group["invite_token"], _external=True)
    msg = EmailMessage()
    msg["Subject"] = f"{group['title']} : tes liens d'organisateur"
    msg["To"] = email
    msg.set_content(
        f"Ton groupe « {group['title']} » est créé !\n\n"
        f"Lien de gestion (garde-le pour toi) :\n{manage_url}\n\n"
        f"Lien d'invitation (à partager aux participants) :\n{invite_url}\n"
    )
    try:
        deliver([msg])
        return True
    except (ValueError, OSError, smtplib.SMTPException):
        app.logger.exception("Échec de l'envoi des liens d'organisateur")
        return False


def group_or_404(column, token):
    group = db.group_by_token(get_db(), column, token)
    if group is None:
        abort(404)
    return group


# --- Pages ------------------------------------------------------------------


@app.get("/")
def index():
    return render_template("index.html", form={}, rows=[{}, {}, {}])


@app.post("/creer")
def create():
    form = request.form
    title = form.get("title", "").strip()[:80] or "Secret Santa"
    budget = form.get("budget", "").strip()[:40]
    date = form.get("date", "").strip()[:40]
    message = form.get("message", "").strip()[:500]
    organizer_email = form.get("organizer_email", "").strip()

    rows = [
        {"name": n.strip(), "email": e.strip()}
        for n, e in zip(form.getlist("name"), form.getlist("email"))
        if n.strip() or e.strip()
    ]

    error = None
    if organizer_email and not is_valid_email(organizer_email):
        error = f"Ton email « {organizer_email} » n'est pas valide."
    accepted = []
    for row in rows:
        if error:
            break
        error = check_participant(row["name"], row["email"], accepted)
        accepted.append({"id": len(accepted), "name": row["name"], "email": row["email"].lower()})

    if error:
        flash(error, "error")
        return render_template("index.html", form=form, rows=rows or [{}, {}, {}]), 400

    conn = get_db()
    group = db.create_group(conn, title, budget, date, message)
    for row in rows:
        db.add_participant(conn, group["id"], row["name"], row["email"])

    flash("Ton groupe est créé ! Garde bien ce lien : c'est le seul moyen de gérer ton groupe.", "success")
    if organizer_email:
        if send_admin_links(group, organizer_email):
            flash(f"Les liens t'ont aussi été envoyés à {organizer_email}.", "info")
        else:
            flash("Impossible de t'envoyer les liens par email : pense à copier cette page.", "error")
    return redirect(url_for("manage", token=group["admin_token"]))


@app.get("/gerer/<token>")
def manage(token):
    group = group_or_404("admin_token", token)
    people = db.participants(get_db(), group["id"])
    return render_template(
        "manage.html",
        group=group,
        people=people,
        stale=bool(group["drawn_at"]) and draw_is_stale(people),
        invite_url=url_for("join", token=group["invite_token"], _external=True),
        max_participants=MAX_PARTICIPANTS,
    )


@app.post("/gerer/<token>/ajouter")
def add(token):
    group = group_or_404("admin_token", token)
    conn = get_db()
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    error = check_participant(name, email, db.participants(conn, group["id"]))
    if error:
        flash(error, "error")
    else:
        db.add_participant(conn, group["id"], name, email)
        flash(f"{name} a été ajouté·e.", "success")
    return redirect(url_for("manage", token=token))


@app.post("/gerer/<token>/participants/<int:pid>/email")
def change_email(token, pid):
    group = group_or_404("admin_token", token)
    conn = get_db()
    person = db.get_participant(conn, group["id"], pid) or abort(404)
    email = request.form.get("email", "").strip()
    error = check_participant(person["name"], email, db.participants(conn, group["id"]), pid)
    if error:
        flash(error, "error")
    else:
        db.update_email(conn, group["id"], pid, email)
        hint = " Pense à lui renvoyer son email." if group["drawn_at"] else ""
        flash(f"Email de {person['name']} modifié.{hint}", "success")
    return redirect(url_for("manage", token=token))


@app.post("/gerer/<token>/participants/<int:pid>/retirer")
def remove(token, pid):
    group = group_or_404("admin_token", token)
    conn = get_db()
    person = db.get_participant(conn, group["id"], pid) or abort(404)
    db.remove_participant(conn, group["id"], pid)
    flash(f"{person['name']} a été retiré·e du groupe.", "success")
    return redirect(url_for("manage", token=token))


@app.post("/gerer/<token>/inscriptions")
def toggle_registrations(token):
    group = group_or_404("admin_token", token)
    is_open = not group["registrations_open"]
    db.set_registrations(get_db(), group["id"], is_open)
    flash("Inscriptions ouvertes." if is_open else "Inscriptions fermées.", "success")
    return redirect(url_for("manage", token=token))


@app.post("/gerer/<token>/tirage")
def run_draw(token):
    group = group_or_404("admin_token", token)
    conn = get_db()
    people = db.participants(conn, group["id"])
    if len(people) < 2:
        flash("Il faut au moins 2 participants pour faire le tirage.", "error")
        return redirect(url_for("manage", token=token))

    is_redraw = bool(group["drawn_at"])
    pairs = draw(people)
    db.save_draw(conn, group["id"], [(giver["id"], receiver["id"]) for giver, receiver in pairs])
    db.ensure_wishlist_tokens(conn, group["id"])
    send_draw_emails(group, db.participants(conn, group["id"]), REDRAW_NOTE if is_redraw else None)
    return redirect(url_for("manage", token=token))


@app.post("/gerer/<token>/participants/<int:pid>/renvoyer")
def resend(token, pid):
    group = group_or_404("admin_token", token)
    conn = get_db()
    people = db.participants(conn, group["id"])
    person = db.get_participant(conn, group["id"], pid) or abort(404)
    if not group["drawn_at"] or draw_is_stale(people):
        flash("Il faut d'abord faire le tirage avec la liste actuelle.", "error")
        return redirect(url_for("manage", token=token))

    db.ensure_wishlist_tokens(conn, group["id"])
    person = db.get_participant(conn, group["id"], pid)
    receiver = db.get_participant(conn, group["id"], person["receiver_id"])
    try:
        failed = deliver([draw_email(person, receiver, group)])
    except (ValueError, OSError, smtplib.SMTPException):
        app.logger.exception("Échec du renvoi")
        failed = [person["email"]]
    if failed:
        flash(f"L'email de {person['name']} n'a pas pu être envoyé.", "error")
    else:
        flash(f"Email renvoyé à {person['name']}.", "success")
    return redirect(url_for("manage", token=token))


@app.route("/rejoindre/<token>", methods=["GET", "POST"])
def join(token):
    group = group_or_404("invite_token", token)
    conn = get_db()
    people = db.participants(conn, group["id"])
    is_open = bool(group["registrations_open"]) and len(people) < MAX_PARTICIPANTS

    if request.method == "POST" and is_open:
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        wishlist, wishlist_error = read_wishlist(request.form)

        # Déjà inscrit·e ? Le prénom et l'email doivent correspondre, avec une
        # question de confirmation en cas de faute de frappe.
        answer = request.form.get("answer")
        case, existing = find_registration(people, name, email)

        if case == "choose":
            # Plusieurs inscrits proches : la personne choisit qui elle est.
            # On ne garde le choix que s'il fait bien partie des candidats.
            picked = next((p for p in existing if str(p["id"]) == request.form.get("pick")), None)
            if picked:
                case, existing = "same", picked
            elif answer == "no":
                case, existing = None, None
            else:
                choices = [(p["id"], p["name"], mask_email(p["email"])) for p in existing]
                return render_template("join.html", group=group, question="Qui es-tu ?",
                                       choices=choices, form=request.form)

        if case in ("confirm_name", "confirm_email") and answer is None:
            question = (
                f"Es-tu bien {existing['name']} ?"
                if case == "confirm_name"
                else f"Es-tu déjà inscrit·e avec l'adresse {mask_email(existing['email'])} ?"
            )
            return render_template("join.html", group=group, question=question, form=request.form)

        if case == "same" or (case in ("confirm_name", "confirm_email") and answer == "yes"):
            db.ensure_wishlist_tokens(conn, group["id"])
            existing = db.get_participant(conn, group["id"], existing["id"])
            return render_template(
                "join.html",
                group=group,
                already=True,
                has_wishlist=bool(existing["wishlist"]),
                wishlist_link=url_for("wishlist", token=existing["wishlist_token"]),
            )

        if case in ("email_taken", "confirm_name"):
            flash(f"L'email {email} est déjà inscrit avec un autre prénom. Vérifie ton prénom et ton email.", "error")
            return render_template("join.html", group=group, is_open=True, form=request.form), 400

        # Sinon (personne de connu, ou « non » à « Es-tu déjà inscrit·e avec … ? ») :
        # c'est une nouvelle inscription.
        error = check_participant(name, email, people)
        error = error or wishlist_error
        if error:
            flash(error, "error")
            return render_template("join.html", group=group, is_open=True, form=request.form), 400
        try:
            db.add_participant(conn, group["id"], name, email, wishlist)
        except db.IntegrityError:
            conn.rollback()
            flash(f"L'email {email} est déjà inscrit.", "error")
            return render_template("join.html", group=group, is_open=True, form=request.form), 400
        return render_template("join.html", group=group, joined_name=name)

    return render_template("join.html", group=group, is_open=is_open, form={})


@app.route("/wishlist/<token>", methods=["GET", "POST"])
def wishlist(token):
    conn = get_db()
    person = db.participant_by_wishlist_token(conn, token) or abort(404)
    group = db.get_group(conn, person["group_id"])

    if request.method == "POST":
        text, error = read_wishlist(request.form)
        if error:
            flash(error, "error")
            items = request.form.getlist("item")
            return render_template("wishlist.html", group=group, person=person, items=items), 400

        changed = text != person["wishlist"]
        db.update_wishlist(conn, person["id"], text)
        person = db.participant_by_wishlist_token(conn, token)

        # Après le tirage, la personne qui l'a piochée reçoit la nouvelle wishlist.
        giver = db.giver_of(conn, group["id"], person["id"]) if group["drawn_at"] else None
        if giver and changed and text:
            try:
                failed = deliver([build_wishlist_email(dict(giver), dict(person), event_of(group))])
            except (ValueError, OSError, smtplib.SMTPException):
                app.logger.exception("Échec de l'envoi de la wishlist")
                failed = [giver["email"]]
            if failed:
                flash("Ta wishlist est enregistrée, mais l'email n'a pas pu partir. Réessaie plus tard.", "error")
            else:
                flash("Ta wishlist est enregistrée et ton Père Noël secret l'a reçue par email.", "success")
        elif changed:
            flash("Ta wishlist est enregistrée. Elle sera envoyée avec le tirage.", "success")
        else:
            flash("Ta wishlist est enregistrée.", "success")
        return redirect(url_for("wishlist", token=token))

    return render_template("wishlist.html", group=group, person=person, items=wishlist_items(person["wishlist"]))


@app.errorhandler(404)
def not_found(_error):
    return render_template("message.html", title="Page introuvable",
                           text="Ce lien n'existe pas ou n'est plus valide."), 404


if __name__ == "__main__":
    app.run(debug=True)
