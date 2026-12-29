import threading
from datetime import datetime, timezone

import sentry_sdk

from database.database import get_users_for_notifications
from scrape_job import send_daily_summary

# Emailing everyone can take longer than a web request is allowed to, so it
# happens in the background. The lock keeps it to one send at a time.
_lock = threading.Lock()
_last = {}


def get_summary_status():
    """For the admin page: how many people get the daily summary, whether
    it's going out right now, and how the last one sent from there went."""
    people = sum(bool(user["notify_daily_summary"]) for user in get_users_for_notifications())
    return {"people": people, "sending": _lock.locked(), "last": dict(_last)}


def start_summary(last_seen):
    """Start sending today's daily summary to everyone who has it on, unless
    it's already going out. last_seen is when the page they pressed it on
    said the last one went. If one has gone out since then, that page was
    old, or it's a second press, so nobody gets it twice by accident."""
    if not _lock.acquire(blocking=False):
        return
    if last_seen == _last.get("at", ""):
        threading.Thread(target=_run, daemon=True).start()
    else:
        _lock.release()


def _run():
    sent, failed = 0, 0
    try:
        sent, failed = send_daily_summary()
    except Exception as error:
        sentry_sdk.capture_exception(error)
    finally:
        _last.update(at=datetime.now(timezone.utc).isoformat(), sent=sent, failed=failed)
        _lock.release()
