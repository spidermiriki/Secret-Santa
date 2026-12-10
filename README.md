# 🎅 Secret Santa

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
```

## Tests

```bash
python -m unittest
```
