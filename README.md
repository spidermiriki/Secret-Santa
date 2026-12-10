# Secret Santa

Petit script qui fait le tirage au sort d'un Secret Santa et envoie à chaque participant, par email, le nom de la personne à qui il doit offrir un cadeau.

- Chaque participant offre un cadeau à exactement une personne.
- Chaque participant reçoit un cadeau d'exactement une personne.
- Personne ne peut se tirer lui-même.
- Les résultats ne sont jamais affichés dans le terminal : même l'organisateur ne sait pas qui a tiré qui.

Aucune dépendance : seule la bibliothèque standard de Python (3.8+) est utilisée.

## Installation

```bash
git clone https://github.com/spidermiriki/Secret-Santa.git
cd Secret-Santa
```

## Configuration

1. **Participants** : copie `participants.example.json` en `participants.json` et remplis-le :

   ```json
   {
     "event": {
       "title": "Secret Santa 2026",
       "budget": "20 €",
       "date": "24 décembre",
       "message": "Pense à bien emballer ton cadeau !"
     },
     "participants": [
       { "name": "Alice", "email": "alice@example.com" },
       { "name": "Bob", "email": "bob@example.com" }
     ]
   }
   ```

   Les champs de `event` sont tous facultatifs.

2. **Envoi des emails** : copie `.env.example` en `.env` et indique ton serveur SMTP.

   Pour Gmail, il faut activer la validation en deux étapes puis créer un [mot de passe d'application](https://myaccount.google.com/apppasswords) et le mettre dans `SMTP_PASSWORD`.

`participants.json` et `.env` sont ignorés par git : ils ne seront jamais publiés.

## Utilisation

```bash
# Voir à quoi ressemble l'email (génère preview.html avec des noms fictifs)
python secret_santa.py --preview

# Tester le tirage sans envoyer d'email
python secret_santa.py --dry-run

# Faire le tirage et envoyer les emails
python secret_santa.py

# Renvoyer son email à un participant (ex. email perdu), sans refaire le tirage
python secret_santa.py --resend Alice
```

## Enregistrement du tirage

Chaque tirage est enregistré dans le dossier `tirages/` avant l'envoi des emails. Si un email se perd ou si un envoi échoue, `--resend NOM` renvoie l'email de cette personne à partir du dernier tirage (ou d'un tirage précis avec `--draw tirages/tirage-....json`).

Dans ce fichier, le nom de la personne tirée est encodé pour que l'organisateur ne découvre pas les résultats par accident en l'ouvrant. Ce n'est pas un chiffrement : quelqu'un qui veut vraiment tricher peut le décoder. Le dossier `tirages/` n'est jamais envoyé sur GitHub.

## Site web

Le site permet d'organiser un Secret Santa sans rien installer côté participants :

- l'organisateur crée un groupe, avec ou sans participants (50 maximum) ;
- il partage un **lien d'invitation** pour que chacun s'inscrive lui-même (nom + email) ;
- il garde un **lien de gestion secret** (aucun compte à créer) pour voir et retirer des inscrits, corriger un email, fermer ou rouvrir les inscriptions, lancer le tirage, renvoyer l'email d'un participant ou refaire le tirage ;
- l'organisateur ne voit jamais les résultats.

### Wishlists

- Chacun peut écrire sa wishlist (texte libre) en s'inscrivant.
- L'email du tirage contient la wishlist de la personne piochée. Si elle n'en a pas, l'email le dit et précise qu'elle va recevoir un lien pour en faire une.
- Chaque participant reçoit dans son email un lien personnel pour faire (ou modifier) sa wishlist. Dès qu'il l'enregistre après le tirage, son Père Noël secret reçoit un nouvel email avec son nom et sa wishlist.
- Une personne déjà inscrite qui repasse par le lien d'invitation voit un bouton pour faire ou modifier sa wishlist, à condition que son prénom et son email correspondent. Les fautes de frappe sont tolérées : en cas de doute, le site demande « Es-tu bien … ? » (l'email proposé est masqué). Si plusieurs inscrits sont proches (ex. Bob et Bobby), il demande « Qui es-tu ? » avec un bouton par personne. Un email connu avec un prénom très différent est refusé.

Dans le script en terminal, la wishlist est un champ `wishlist` facultatif de `participants.json`, recopié dans l'email du tirage.

Les emails partent de l'adresse configurée dans `.env`. Les groupes sont stockés dans une base SQLite (`secret_santa.db`, ignorée par git).

### Lancer le site en local

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # macOS / Linux
pip install -r requirements.txt
flask --app app run
```

Puis ouvrir http://127.0.0.1:5000.

Variables facultatives dans `.env` :

| Variable | Rôle |
|---|---|
| `SECRET_KEY` | Clé de session Flask. À définir en production (sinon une clé aléatoire est générée à chaque démarrage). |
| `DATABASE_PATH` | Chemin de la base SQLite (défaut : `secret_santa.db`). |
| `DONATION_URL` | Lien Ko-fi (`https://ko-fi.com/...`) du bouton « Soutenir le projet » en pied de page. Sans cette variable, le bouton n'apparaît pas. |

### Mise en ligne sur Vercel

Sur Vercel, le disque n'est pas conservé : les groupes sont stockés dans une base PostgreSQL gratuite (Neon), branchée via `DATABASE_URL`. En local, rien ne change : sans `DATABASE_URL`, le site utilise SQLite.

1. Créer le projet : `vercel link`.
2. Dans le tableau de bord Vercel du projet, onglet **Storage** : créer une base **Neon** et la connecter au projet (la variable `DATABASE_URL` est ajoutée automatiquement).
3. Dans **Settings → Environment Variables**, ajouter `SECRET_KEY`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` et `SENDER_NAME`.
4. Déployer : `vercel --prod`.

Le site refuse de démarrer sur Vercel si `DATABASE_URL` ou `SECRET_KEY` manque, pour ne jamais perdre de données sans prévenir.

## Tests

```bash
python -m unittest
```

Les tests du site nécessitent Flask (`pip install -r requirements.txt`) ; aucun email n'est réellement envoyé.
