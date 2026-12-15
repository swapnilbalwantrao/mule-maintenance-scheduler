"""Central configuration, read once from environment variables (.env).

Nothing secret is hard-coded here. A platform admin sets these values in the
.env file (see .env.example) before the app is started.
"""
import os
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

# ---- GitHub / workflow settings --------------------------------------------
# The repo that hosts the "App State Manager - Dispatch Workflow".
GITHUB_OWNER = os.getenv("GITHUB_OWNER", "gmi-platform")
GITHUB_REPO = os.getenv("GITHUB_REPO", "mulesoft-automation-tools")
# The workflow file name (as it lives under .github/workflows/).
WORKFLOW_FILE = os.getenv("WORKFLOW_FILE", "app-state-manager-dispath.yaml")
# Branch the workflow_dispatch runs against.
WORKFLOW_REF = os.getenv("WORKFLOW_REF", "main")
# A token with "actions: write" on the repo (PAT or GitHub App installation token).
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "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")
GITHUB_API = os.getenv("GITHUB_API", "https://api.github.com")

# ---- Scheduling ------------------------------------------------------------
# All times entered in the form are interpreted in this timezone.
LOCAL_TZ = ZoneInfo(os.getenv("SCHEDULER_TZ", "Asia/Kolkata"))

# SQLite file that persists both APScheduler jobs and our window records,
# so scheduled windows survive an app restart.
DB_PATH = os.getenv("DB_PATH", "scheduler.db")
JOBSTORE_URL = f"sqlite:///{DB_PATH}"

# How long (seconds) to poll GitHub for the run created by a dispatch.
DISPATCH_POLL_SECONDS = int(os.getenv("DISPATCH_POLL_SECONDS", "120"))
# How long (seconds) the start job waits for the stop run to complete.
STOP_COMPLETION_WAIT_SECONDS = int(os.getenv("STOP_COMPLETION_WAIT_SECONDS", "1800"))

# ---- Optional email notification (best-effort, never blocks a run) ---------
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "25"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
NOTIFY_FROM = os.getenv("NOTIFY_FROM", "mule-scheduler@genmills.com")
NOTIFY_TO = os.getenv("NOTIFY_TO", "")  # comma-separated list, optional

# Environments the workflow supports (used to populate the form dropdown).
ENVIRONMENTS = ["dev", "qa", "prod-primary", "prod-secondary"]
