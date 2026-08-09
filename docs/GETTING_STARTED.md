# Getting Started (for first-time FastAPI users)

This walks through everything from "empty terminal" to "API running and
tests passing," explaining *why* each step exists, not just what to type.

## 0. What you actually need installed on your machine

- **Python 3.12** (3.11 works too). Check with `python3 --version`.
- **Docker Desktop** (easiest way to get MongoDB running without installing
  it natively). Check with `docker --version`.
- **Git** (to push to GitHub). Check with `git --version`.

If any of those are missing, install them first — everything below assumes
you have all three.

## 1. Create an isolated Python environment (virtual environment)

Never install project dependencies directly onto your system Python — a
**virtual environment** is a private, throwaway folder of packages scoped to
this one project, so it can't conflict with anything else on your machine
(or break if another project needs a different version of the same
library).

```bash
cd fk_crawler
python3 -m venv .venv
```

This creates a `.venv/` folder (already excluded by `.gitignore`, so it
never gets committed). Now **activate** it — this tells your terminal "use
the Python and pip inside `.venv/`, not the system ones":

```bash
# macOS / Linux
source .venv/bin/activate

# Windows (Command Prompt)
.venv\Scripts\activate.bat

# Windows (PowerShell)
.venv\Scripts\Activate.ps1
```

You'll know it worked because your terminal prompt will show `(.venv)` at
the start of the line. **Do this every time you open a new terminal to work
on this project** — activation doesn't persist between terminal sessions.

## 2. Install every dependency in one command

```bash
pip install -r requirements.txt
```

`requirements.txt` lists every package this project needs, pinned to a
specific version (e.g. `fastapi==0.115.6`). This is what makes the project
reproducible — anyone who runs this same command gets the exact same
versions you're testing with, so "it works on my machine" problems mostly
disappear. This one command installs FastAPI, Pydantic, the MongoDB driver,
the HTML parser, the test framework — everything, in one shot. You don't
need to `pip install fastapi` separately; it's already in that file.

This might take a minute or two the first time. If you see red error text
about a package failing to build, copy the exact error and I can help
debug it — it's usually a missing system-level build tool, not a problem
with the project itself.

## 3. Set up your configuration file

The app reads all configuration (database address, API keys, etc.) from a
file called `.env`, which you create from the provided template:

```bash
cp .env.example .env
```

Now open `.env` in any text editor and generate a real API key to replace
the placeholder:

```bash
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

Copy the output and paste it as the value of `API_KEYS` in `.env`, e.g.:

```
API_KEYS=Xk7f9QvB2mN...
```

(You can put more than one, comma-separated, if you want separate keys for
testing vs. real use.) **`.env` should never be committed to git** — it's
already in `.gitignore` for exactly that reason, since it can contain real
credentials.

## 4. Start MongoDB

The project needs a MongoDB database to store crawled books. The easiest
way, using Docker, is a single command:

```bash
docker compose up -d mongo
```

`-d` means "detached" — it runs in the background instead of taking over
your terminal. This starts *just* the `mongo` service defined in
`docker-compose.yml` (not the whole app yet — we'll run the API and crawler
directly with Python for now, so you can see their output directly).

Check it's actually running:

```bash
docker ps
```

You should see a container named something like `fk_crawler-mongo-1` in the
list.

## 5. Run the test suite

This is the best way to confirm your whole setup is correct before doing
anything else — the tests don't even need MongoDB running (they use an
in-memory fake database), so this also works as a pure "is Python +
dependencies OK" check:

```bash
pytest --cov=app --cov-report=term-missing
```

You should see a wall of dots (each `.` is a passing test) followed by a
coverage table. If anything shows `F` (failed) or an `E` (error), copy the
full output — that's exactly what I'd want to see to help fix it.

## 6. Run an actual crawl

This is where FastAPI *isn't* involved yet — the crawler is a plain async
Python script:

```bash
python -m scripts.run_crawler
```

You'll see log lines scroll by as it discovers listing pages, then fetches
book pages. It'll take a little while (there are ~1000 books). When it's
done, you'll see a summary line like:

```
Crawl run 'daily-crawl' complete: scanned=1000 new=1000 updated=0 unchanged=0 removed=0 errors=0
```

**This is a good screenshot to save** for the "logs of successful crawl
runs" the assignment asks for.

If you want to see it in action on a smaller scale first, you can lower
`CRAWLER_CONCURRENCY` in `.env` and just let it run for a few seconds then
`Ctrl+C` it — it'll resume from the checkpoint next time instead of
starting over.

## 7. Run the API (this is where FastAPI comes in)

```bash
uvicorn app.api.main:app --reload
```

Breaking that command down, since it's unfamiliar syntax:
- `uvicorn` is the actual web server that runs your FastAPI app (FastAPI
  itself is just a Python library describing *what* to serve; `uvicorn` is
  the program that listens on a port and actually serves it).
- `app.api.main:app` means "in the file `app/api/main.py`, there's a
  variable called `app` — run that." That variable is the `FastAPI()`
  instance created in that file.
- `--reload` means "automatically restart the server whenever you save a
  code change" — great for development, remove it in production.

You'll see:

```
INFO:     Uvicorn running on http://127.0.0.1:8000
```

Now open **http://localhost:8000/docs** in your browser. This is Swagger
UI — FastAPI generates this automatically from your code (that's one of
its biggest selling points over older frameworks: you don't hand-write API
documentation, it's derived from your type hints and docstrings).

To try an endpoint:
1. Click the green **Authorize** button near the top right.
2. Paste your API key from `.env` into the `X-API-Key` field, click
   Authorize, then Close.
3. Expand `GET /books`, click **Try it out**, then **Execute**. You should
   see real book data come back (assuming you ran the crawler in step 6
   first — the API only serves what's already in the database).

If you get an empty list, that just means the database is empty — go back
and run the crawler.

## 8. Everyday commands, once set up

From then on, each time you sit down to work on this:

```bash
cd fk_crawler
source .venv/bin/activate      # every new terminal session
docker compose up -d mongo     # if it's not already running
uvicorn app.api.main:app --reload
```

## Troubleshooting

**"command not found: python3"** — Python isn't installed, or isn't on your
PATH. Reinstall from python.org and make sure the installer's "Add to PATH"
option is checked.

**"ModuleNotFoundError: No module named 'fastapi'"** — either your virtual
environment isn't activated (check for `(.venv)` in your prompt), or step 2
didn't complete successfully. Re-run `pip install -r requirements.txt` and
watch for errors.

**"pymongo.errors.ServerSelectionTimeoutError"** — the app can't reach
MongoDB. Confirm `docker ps` shows the mongo container running, and that
`MONGO_URI` in `.env` is `mongodb://localhost:27017`.

**Port 8000 already in use** — either something else is using it, or a
previous `uvicorn` process is still running in another terminal. Run
`uvicorn app.api.main:app --reload --port 8001` to use a different port
instead.

**Tests fail with an import error mentioning `app`** — make sure you're
running `pytest` from the project root (`fk_crawler/`), not from inside
`tests/`.
