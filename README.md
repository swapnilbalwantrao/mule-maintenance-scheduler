# Mule Maintenance Scheduler

An internal web form to schedule a **paired STOP → START maintenance window**
for MuleSoft APIs. It does not talk to Anypoint directly — it triggers your
existing **"App State Manager - Dispatch Workflow"** in
`gmi-platform/mulesoft-automation-tools` over GitHub's REST API.

## What it does

1. You fill in a form: environment, API names, a **stop time** and a **start
   time** (both in IST by default), and whether to actually apply changes.
2. At the **stop time** it dispatches the workflow with `action=stop`,
   `selection_mode=app_name`, waits for it to finish, and records the
   **snapshot artifact** the stop run produced.
3. At the **start time** it dispatches `action=start`,
   `selection_mode=from_snapshot` using that snapshot, so only the apps that
   were running before are started again. If no snapshot exists (e.g. a
   dry-run), it falls back to starting the original app list.
4. Every window and its live status is shown on the home page.

## Who does what

| Task | Who |
|------|-----|
| Fill and submit the form, monitor windows | **You** |
| Create the GitHub token with `actions: write` on the repo | **Platform admin** |
| Host/run the app (server or container) | **Platform admin** |

## Setup (one time)

```bash
cd mule-maintenance-scheduler
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then edit .env and paste GITHUB_TOKEN
```

The token needs **`actions: write`** on `gmi-platform/mulesoft-automation-tools`
(fine-grained PAT → Actions: Read and write, or a GitHub App installation token).

## Run

```bash
source .venv/bin/activate
python app.py                       # serves on http://0.0.0.0:8080
```

Open `http://<host>:8080/` in a browser.

## Using the form

1. Pick the **target environment** (`dev`, `qa`, `prod-primary`, `prod-secondary`).
2. Paste the **API names** (comma or newline separated).
3. Set **Stop APIs at** (e.g. today 13:00) and **Start APIs at** (after the window).
4. Leave **Apply changes** checked to actually stop/start. Uncheck for a dry-run.
5. Click **Schedule window**. It appears in the table with live status and links
   to the GitHub Actions runs.

## Notes

- Times are interpreted in `SCHEDULER_TZ` (default `Asia/Kolkata`).
- Schedules and window records persist in `scheduler.db`, so they survive a
  restart of the app.
- Email notifications are **best-effort** — if SMTP is not configured or fails,
  the run still proceeds and everything is logged.
- The start step depends on the stop run's snapshot, which is only available
  after the stop workflow completes; the app waits for that automatically.

## Files

| File | Purpose |
|------|---------|
| `app.py` | FastAPI app, form routes, APScheduler wiring |
| `jobs.py` | The scheduled `stop_apis` / `start_apis` functions |
| `github_client.py` | Dispatch workflow, find run, wait, read snapshot |
| `store.py` | SQLite storage for window records |
| `notifier.py` | Best-effort email/log notifications |
| `config.py` | Env-driven configuration |
| `templates/index.html` | The form + status table |
