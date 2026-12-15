"""The two scheduled jobs: stop_apis (at window start) and start_apis (at end).

These are module-level functions so APScheduler can persist them by reference
and run them after an app restart.
"""
from __future__ import annotations

import logging

import config
import github_client as gh
import store
from notifier import notify

logger = logging.getLogger("jobs")


def stop_apis(window_id: str) -> None:
    """Dispatch a STOP for the window's APIs and record the run + snapshot."""
    win = store.get_window(window_id)
    if not win:
        logger.error("stop_apis: window %s not found", window_id)
        return

    store.update_window(window_id, stop_status="running")
    apply = bool(win["apply"])
    inputs = {
        "environment": win["environment"],
        "action": "stop",
        "selection_mode": "app_name",
        "selection_value": win["api_names"],
        "apply": "true" if apply else "false",
        "wait": "true",
    }

    try:
        dispatched_at = gh.utcnow()
        gh.dispatch_workflow(inputs)
        run = gh.find_run_created_after(dispatched_at)
        if not run:
            store.update_window(
                window_id,
                stop_status="dispatched_unlinked",
                last_message="STOP dispatched but run could not be linked; check GitHub Actions.",
            )
            notify(
                f"[Mule Scheduler] STOP dispatched for {win['api_names']}",
                "The stop workflow was dispatched but the run id could not be resolved. "
                "Check the Actions tab.",
            )
            return

        run_id = run["id"]
        store.update_window(
            window_id,
            stop_run_id=run_id,
            stop_run_url=run["html_url"],
            stop_status="dispatched",
        )

        # Wait for completion so the snapshot artifact is available for START.
        completed = gh.wait_for_completion(run_id)
        conclusion = completed.get("conclusion") or "unknown"

        snapshot_name = None
        if apply:
            snapshot_name = gh.get_snapshot_artifact_name(run_id)

        store.update_window(
            window_id,
            stop_status=f"completed:{conclusion}",
            snapshot_name=snapshot_name,
            last_message=(
                f"STOP {conclusion}. "
                + (f"Snapshot: {snapshot_name}" if snapshot_name
                   else "No snapshot (dry-run or none produced).")
            ),
        )
        notify(
            f"[Mule Scheduler] STOP {conclusion} for {win['environment']}",
            f"APIs: {win['api_names']}\nRun: {run['html_url']}\nSnapshot: {snapshot_name}",
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("stop_apis failed for %s", window_id)
        store.update_window(window_id, stop_status="error", last_message=str(exc))
        notify(f"[Mule Scheduler] STOP FAILED for {win['api_names']}", str(exc))


def start_apis(window_id: str) -> None:
    """Dispatch a START, preferring from_snapshot; fall back to app_name."""
    win = store.get_window(window_id)
    if not win:
        logger.error("start_apis: window %s not found", window_id)
        return

    store.update_window(window_id, start_status="running")

    # If the stop run is still going, wait a bit so the snapshot is ready.
    snapshot_name = win.get("snapshot_name")
    if not snapshot_name and win.get("stop_run_id"):
        try:
            gh.wait_for_completion(int(win["stop_run_id"]))
            snapshot_name = gh.get_snapshot_artifact_name(int(win["stop_run_id"]))
            if snapshot_name:
                store.update_window(window_id, snapshot_name=snapshot_name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("start_apis: snapshot lookup failed: %s", exc)

    if snapshot_name:
        inputs = {
            "environment": win["environment"],
            "action": "start",
            "selection_mode": "from_snapshot",
            "selection_value": snapshot_name,
            "apply": "true" if bool(win["apply"]) else "false",
            "wait": "true",
        }
        mode_note = f"from_snapshot ({snapshot_name})"
    else:
        # Fallback: start the originally requested app list.
        inputs = {
            "environment": win["environment"],
            "action": "start",
            "selection_mode": "app_name",
            "selection_value": win["api_names"],
            "apply": "true" if bool(win["apply"]) else "false",
            "wait": "true",
        }
        mode_note = "app_name (no snapshot available)"

    try:
        dispatched_at = gh.utcnow()
        gh.dispatch_workflow(inputs)
        run = gh.find_run_created_after(dispatched_at)
        if not run:
            store.update_window(
                window_id,
                start_status="dispatched_unlinked",
                last_message=f"START dispatched ({mode_note}) but run could not be linked.",
            )
            return

        store.update_window(
            window_id,
            start_run_id=run["id"],
            start_run_url=run["html_url"],
            start_status="dispatched",
            last_message=f"START dispatched using {mode_note}.",
        )
        completed = gh.wait_for_completion(run["id"])
        conclusion = completed.get("conclusion") or "unknown"
        store.update_window(
            window_id,
            start_status=f"completed:{conclusion}",
            last_message=f"START {conclusion} using {mode_note}.",
        )
        notify(
            f"[Mule Scheduler] START {conclusion} for {win['environment']}",
            f"APIs: {win['api_names']}\nRun: {run['html_url']}\nMode: {mode_note}",
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("start_apis failed for %s", window_id)
        store.update_window(window_id, start_status="error", last_message=str(exc))
        notify(f"[Mule Scheduler] START FAILED for {win['api_names']}", str(exc))
