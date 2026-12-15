"""Thin wrapper around the GitHub REST API for the App State Manager workflow.

Responsibilities:
  * dispatch the workflow (stop / start / status)
  * find the workflow run that a dispatch just created (dispatch does not
    return the run id, so we poll runs created after our dispatch timestamp)
  * wait for a run to complete
  * read the snapshot artifact name produced by a stop run
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone

import requests

import config

logger = logging.getLogger("github_client")


def _headers() -> dict:
    return {
        "Authorization": f"Bearer {config.GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _base() -> str:
    return f"{config.GITHUB_API}/repos/{config.GITHUB_OWNER}/{config.GITHUB_REPO}"


def dispatch_workflow(inputs: dict) -> None:
    """Trigger the workflow_dispatch event with the given inputs."""
    url = f"{_base()}/actions/workflows/{config.WORKFLOW_FILE}/dispatches"
    payload = {"ref": config.WORKFLOW_REF, "inputs": inputs}
    resp = requests.post(url, headers=_headers(), json=payload, timeout=30)
    if resp.status_code not in (201, 204):
        raise RuntimeError(
            f"Workflow dispatch failed: {resp.status_code} - {resp.text}"
        )
    logger.info("Dispatched workflow with inputs: %s", inputs)


def find_run_created_after(since: datetime, poll_seconds: int | None = None) -> dict | None:
    """Return the newest workflow_dispatch run created at/after `since`.

    `since` must be timezone-aware (UTC). Polls for up to `poll_seconds`.
    """
    poll_seconds = poll_seconds or config.DISPATCH_POLL_SECONDS
    url = f"{_base()}/actions/workflows/{config.WORKFLOW_FILE}/runs"
    deadline = time.time() + poll_seconds
    # small buffer so we don't miss a run created a second before dispatch returned
    since = since - timedelta(seconds=5)
    while time.time() < deadline:
        params = {"event": "workflow_dispatch", "branch": config.WORKFLOW_REF, "per_page": 20}
        resp = requests.get(url, headers=_headers(), params=params, timeout=30)
        resp.raise_for_status()
        runs = resp.json().get("workflow_runs", [])
        candidates = [
            r for r in runs
            if datetime.fromisoformat(r["created_at"].replace("Z", "+00:00")) >= since
        ]
        if candidates:
            newest = max(candidates, key=lambda r: r["created_at"])
            logger.info("Found dispatched run %s (%s)", newest["id"], newest["html_url"])
            return newest
        time.sleep(5)
    logger.warning("No workflow run found within %ss of dispatch", poll_seconds)
    return None


def wait_for_completion(run_id: int, wait_seconds: int | None = None) -> dict:
    """Block until the run completes (or timeout). Returns the run object."""
    wait_seconds = wait_seconds or config.STOP_COMPLETION_WAIT_SECONDS
    url = f"{_base()}/actions/runs/{run_id}"
    deadline = time.time() + wait_seconds
    run = {}
    while time.time() < deadline:
        resp = requests.get(url, headers=_headers(), timeout=30)
        resp.raise_for_status()
        run = resp.json()
        if run.get("status") == "completed":
            logger.info("Run %s completed with conclusion=%s", run_id, run.get("conclusion"))
            return run
        time.sleep(15)
    logger.warning("Run %s did not complete within %ss", run_id, wait_seconds)
    return run


def get_snapshot_artifact_name(run_id: int) -> str | None:
    """Return the snapshot artifact name (…-run-<run_id>.json) for a stop run."""
    url = f"{_base()}/actions/runs/{run_id}/artifacts"
    resp = requests.get(url, headers=_headers(), params={"per_page": 100}, timeout=30)
    resp.raise_for_status()
    artifacts = resp.json().get("artifacts", [])
    # The workflow names the snapshot artifact ending with -run-<run_id>.json
    for art in artifacts:
        name = art.get("name", "")
        if name.endswith(".json") and f"-run-{run_id}" in name:
            return name
    # Fallback: any .json artifact from this run
    for art in artifacts:
        if art.get("name", "").endswith(".json"):
            return art["name"]
    logger.warning("No snapshot artifact found for run %s", run_id)
    return None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
