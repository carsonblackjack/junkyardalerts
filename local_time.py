"""The yards are in Idaho, but the servers run on UTC, where it's already
tomorrow by early evening. Anything that says "today" asks here."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    LOCAL_TIME = ZoneInfo("America/Boise")
except ZoneInfoNotFoundError:  # no time zone data on this machine
    LOCAL_TIME = timezone(timedelta(hours=-7))


def today():
    return datetime.now(LOCAL_TIME).date()
