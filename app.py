"""Mule Maintenance Scheduler — internal form to schedule a paired
STOP + START maintenance window for MuleSoft APIs.

The form collects: environment, API names, apply flag, stop time, start time
(all in the configured local timezone, default IST). On submit it schedules
two persisted jobs that dispatch the existing "App State Manager" GitHub
workflow (stop, then start-from-snapshot).
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime

from apscheduler.jobstores.base import JobLookupError
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.background import BackgroundScheduler
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

import config
import store
from jobs import start_apis, stop_apis

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("app")

templates = Jinja2Templates(directory="templates")

scheduler = BackgroundScheduler(
    jobstores={"default": SQLAlchemyJobStore(url=config.JOBSTORE_URL)},
    timezone=config.LOCAL_TZ,
)

app = FastAPI(title="Mule Maintenance Scheduler")


@app.on_event("startup")
def _startup() -> None:
    store.init_db()
    if not scheduler.running:
        scheduler.start()
    logger.info("Scheduler started (tz=%s)", config.LOCAL_TZ)


@app.on_event("shutdown")
def _shutdown() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)


def _parse_local(dt_str: str) -> datetime:
    """Parse an <input type=datetime-local> value into a tz-aware datetime."""
    naive = datetime.fromisoformat(dt_str)
    return naive.replace(tzinfo=config.LOCAL_TZ)


def _normalise_apis(api_names: str) -> str:
    """Turn a comma/newline separated list into a clean comma-separated string."""
    return ",".join(
        a.strip() for a in api_names.replace("\n", ",").split(",") if a.strip()
    )


def _reschedule_or_add(job_id: str, func, run_date: datetime, window_id: str) -> None:
    """Move an existing job to a new run_date, or re-create it if it's gone."""
    try:
        scheduler.reschedule_job(job_id, trigger="date", run_date=run_date)
    except JobLookupError:
        scheduler.add_job(
            func,
            trigger="date",
            run_date=run_date,
            args=[window_id],
            id=job_id,
            replace_existing=True,
            misfire_grace_time=3600,
        )


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "environments": config.ENVIRONMENTS,
            "windows": store.list_windows(),
            "tz": str(config.LOCAL_TZ),
        },
    )


@app.post("/schedule")
def schedule(
    environment: str = Form(...),
    api_names: str = Form(...),
    stop_at: str = Form(...),
    start_at: str = Form(...),
    apply: str = Form("off"),
    requested_by: str = Form(""),
):
    apis = _normalise_apis(api_names)
    apply_bool = apply in ("on", "true", "1", "yes")

    stop_dt = _parse_local(stop_at)
    start_dt = _parse_local(start_at)

    window_id = uuid.uuid4().hex[:12]
    store.create_window(
        {
            "id": window_id,
            "environment": environment,
            "api_names": apis,
            "apply": 1 if apply_bool else 0,
            "stop_at_local": stop_dt.isoformat(),
            "start_at_local": start_dt.isoformat(),
            "requested_by": requested_by,
            "created_at": datetime.now(config.LOCAL_TZ).isoformat(),
        }
    )

    scheduler.add_job(
        stop_apis,
        trigger="date",
        run_date=stop_dt,
        args=[window_id],
        id=f"stop-{window_id}",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    scheduler.add_job(
        start_apis,
        trigger="date",
        run_date=start_dt,
        args=[window_id],
        id=f"start-{window_id}",
        replace_existing=True,
        misfire_grace_time=3600,
    )
    logger.info(
        "Scheduled window %s: STOP %s / START %s for %s",
        window_id, stop_dt, start_dt, apis,
    )
    return RedirectResponse(url="/", status_code=303)


@app.get("/edit/{window_id}", response_class=HTMLResponse)
def edit_form(request: Request, window_id: str):
    win = store.get_window(window_id)
    if not win:
        return RedirectResponse(url="/", status_code=303)
    stop_editable = (win.get("stop_status") or "scheduled") == "scheduled"
    start_editable = (win.get("start_status") or "scheduled") == "scheduled"
    return templates.TemplateResponse(
        "edit.html",
        {
            "request": request,
            "environments": config.ENVIRONMENTS,
            "w": win,
            "tz": str(config.LOCAL_TZ),
            "stop_editable": stop_editable,
            "start_editable": start_editable,
        },
    )


@app.post("/edit/{window_id}")
def edit_save(
    window_id: str,
    environment: str = Form(None),
    api_names: str = Form(None),
    stop_at: str = Form(None),
    start_at: str = Form(None),
    apply: str = Form("off"),
):
    win = store.get_window(window_id)
    if not win:
        return RedirectResponse(url="/", status_code=303)

    stop_editable = (win.get("stop_status") or "scheduled") == "scheduled"
    start_editable = (win.get("start_status") or "scheduled") == "scheduled"

    fields: dict = {}
    stop_dt = start_dt = None

    # Environment / APIs / apply only matter while the STOP has not yet run.
    if stop_editable:
        if environment:
            fields["environment"] = environment
        if api_names is not None:
            fields["api_names"] = _normalise_apis(api_names)
        fields["apply"] = 1 if apply in ("on", "true", "1", "yes") else 0
        if stop_at:
            stop_dt = _parse_local(stop_at)
            fields["stop_at_local"] = stop_dt.isoformat()

    # Start time can be changed as long as the START has not run yet.
    if start_editable and start_at:
        start_dt = _parse_local(start_at)
        fields["start_at_local"] = start_dt.isoformat()

    if fields:
        fields["last_message"] = "Window edited."
        store.update_window(window_id, **fields)

    if stop_editable and stop_dt is not None:
        _reschedule_or_add(f"stop-{window_id}", stop_apis, stop_dt, window_id)
    if start_editable and start_dt is not None:
        _reschedule_or_add(f"start-{window_id}", start_apis, start_dt, window_id)

    logger.info(
        "Edited window %s: stop=%s start=%s", window_id, stop_dt, start_dt
    )
    return RedirectResponse(url="/", status_code=303)


@app.post("/cancel/{window_id}")
def cancel(window_id: str):
    for jid in (f"stop-{window_id}", f"start-{window_id}"):
        try:
            scheduler.remove_job(jid)
        except Exception:  # noqa: BLE001 - job may have already run
            pass
    store.update_window(window_id, stop_status="cancelled", start_status="cancelled",
                        last_message="Window cancelled by user.")
    return RedirectResponse(url="/", status_code=303)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8080, reload=False)
