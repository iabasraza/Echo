# Echo backend

FastAPI, SQLite and ChromaDB. See the [main README](../README.md) for setup.
Interactive API docs are at <http://127.0.0.1:8001/docs> while the server runs.

## What happens to a message

`POST /chat` makes one model call:

1. `retrieval.py` finds passages from the chosen chat by meaning (local
   `gte-multilingual-base` model) and by shared words, then merges the two rankings.
2. `voice.py` reads the person's messages to describe their style, and picks up to
   15 of their real replies as examples, similar ones first.
3. `prompts/reply.txt` combines the style, examples and dated memories. To change
   how replies sound, edit this file first.
4. `llm.py` sends the prompt and recent turns to the AI model.
5. `sessions.py` saves the turn with the messages it was based on.

There is no second fact check. **Related messages** in the app shows what the model was given.

## Code map

| File | Purpose |
| --- | --- |
| `app/main.py` | App setup, middleware and `/health` |
| `app/api.py` | Profiles, imports, messages, speakers and people |
| `app/parser/` | WhatsApp and speaker-labelled text files |
| `app/preparation.py` | Background indexing after an import |
| `app/lexical.py` | Word matching with Urdu and Roman Urdu spellings |
| `app/database.py`, `app/migrations.py` | Tables and upgrades of older databases |
| `app/security.py`, `app/observability.py` | Optional token, request limits and private logs |
| `app/maintenance.py`, `scripts/manage_data.py` | Backups and deletion |

## Transcript formats

Upload only the file: Echo works out the format and the date order itself ([`app/parser/auto.py`](app/parser/auto.py)).

- **WhatsApp:** `14/10/2026, 09:01 - Ali: hello`. Day-first or month-first dates are told apart from the dates themselves.
- **Plain text:** lines like `Sara: hello`, or a `Sara:` line on its own above her message. Lines before the first name are left out.

## Memory of Echo chats

Every message you send in Echo, and every reply, is saved with its chat. Before each reply, Echo adds the most recent
messages from all chats with that person, plus older ones that share words with your message, under `RECENT CHATS`
in the prompt ([`app/memory.py`](app/memory.py)). Deleting a chat deletes its messages from this memory too.

## Access and limits

Leave `ECHO_API_TOKEN` empty only on `127.0.0.1`. Set a strong token before anyone else
can reach the server, and `ECHO_REQUIRE_HTTPS=1` behind TLS. One token opens every
profile. Requests are limited per minute, and logs never contain chat text.

## Backup, restore and deletion

Run these from `backend/` with `.venv` active:

```sh
python scripts/manage_data.py backup --dest data/backups/echo.db
python scripts/manage_data.py delete-profile --profile-id <id>
```

To restore:

1. Before an upgrade, stop writes and keep the current code revision and
   dependency locks. From `backend/`, run
   `python scripts/manage_data.py backup --dest data/backups/before-upgrade.db`.
   Choose a fresh name each time. The command replaces its destination. Protect
   backups as private data and expire them under the owner's retention policy.
2. Restore into an **empty directory**. Run
   `python scripts/manage_data.py --db data/backups/before-upgrade.db backup --dest data/restore/echo.db`.
   Check that `PRAGMA integrity_check` returns `ok` and `PRAGMA foreign_key_check`
   returns zero rows. Keep the original backup untouched.
3. Stop Echo before swapping directories. Move the entire current
   `data/profiles` directory to a private recovery location, including SQLite
   sidecars and Chroma. Rename `data/restore` to `data/profiles`. Start on
   loopback, allow the embedding model to cache, then resume preparation for
   each profile. Check your saved chats. Reapply deletions since the backup.
4. If validation fails, stop Echo, move the failed directory aside, restore the
   previous code and dependencies, and put the matching pre-upgrade directory
   back. If it was already migrated, restore the pre-upgrade backup into another
   empty directory. Preserve any later writes for reconciliation.

## Tests

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Tests use made-up chats, a fake search model and a fake reply model. They need no key or download.
