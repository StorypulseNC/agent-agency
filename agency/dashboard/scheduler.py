"""Scheduled jobs for `agency serve`: a weekly Campaign Review for every product
and a weekly Performance Coach pass. Turn on with schedule.enabled in
config/settings.yaml. Scheduled runs are real (they use your AI key)."""

from __future__ import annotations

import logging

from .. import config

log = logging.getLogger("agency.scheduler")
DAYS = {"mon", "tue", "wed", "thu", "fri", "sat", "sun"}


def parse_when(text: str) -> dict:
    """'mon 08:00' -> {'day_of_week': 'mon', 'hour': 8, 'minute': 0}"""
    day, _, clock = text.strip().lower().partition(" ")
    if day not in DAYS:
        raise ValueError(f"Schedule day must be one of {sorted(DAYS)}, got {day!r}")
    hour, _, minute = clock.partition(":")
    return {"day_of_week": day, "hour": int(hour), "minute": int(minute or 0)}


def start_scheduler(jobs):
    settings = config.load_settings().get("schedule", {})
    if not settings.get("enabled"):
        return None
    from apscheduler.schedulers.background import BackgroundScheduler

    from ..coach import run_coach
    from ..profile import load_profile
    from .app import _products, _review_job

    def review_all():
        for path, profile in _products():
            jobs.start(f"scheduled review · {profile.name}", lambda ev, p=profile: _review_job(p, False, ev))

    def coach_all():
        products = _products()
        if products:
            jobs.start("scheduled coach", lambda ev: run_coach(load_profile(products[0][0]), None, False, on_event=ev))

    scheduler = BackgroundScheduler()
    if settings.get("weekly_review"):
        scheduler.add_job(review_all, "cron", **parse_when(settings["weekly_review"]), id="weekly_review")
    if settings.get("weekly_coach"):
        scheduler.add_job(coach_all, "cron", **parse_when(settings["weekly_coach"]), id="weekly_coach")
    scheduler.start()
    log.info("Scheduler started")
    return scheduler
