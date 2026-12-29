"""Helpers for the super-admin outreach feature: which yards count as which
area, how to describe a car search in plain English, and the signed
sign-up links that put the car on a new user's watchlist."""
import re

from itsdangerous import BadSignature, URLSafeTimedSerializer

from car_names import car_name, vehicle_noun

# Areas the super-admin can pick. Names must match the yard names the
# scraper saves (see scrape_job.build_yards).
TREASURE_VALLEY_YARDS = [
    "Jalopy Jungle Boise",
    "Jalopy Jungle Garden City",
    "Jalopy Jungle Nampa",
    "Jalopy Jungle Caldwell",
    "Trusty Pick-A-Part",
]
AREAS = {
    "treasure_valley": ("the Treasure Valley", TREASURE_VALLEY_YARDS),
    "idaho": ("Idaho", TREASURE_VALLEY_YARDS + ["Jalopy Jungle Twin Falls"]),
}

JOIN_LINK_MAX_AGE_DAYS = 60
MAX_RECIPIENTS_PER_SEND = 25
RECONTACT_DAYS = 7

_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def year_label(year_from, year_to):
    if year_from and year_to:
        return year_from if year_from == year_to else f"{year_from}–{year_to}"
    if year_from:
        return f"{year_from} and newer"
    if year_to:
        return f"{year_to} and older"
    return ""


def describe_search(make, model, year_from, year_to, count):
    """"7 Honda Civics (2005–2006)", used in the subject and body."""
    years = year_label(year_from, year_to)
    text = f"{count:,} {vehicle_noun(make, model, count)}"
    return f"{text} ({years})" if years else text


def watch_label(make, model, year_from, year_to):
    """"2005–2006 Honda Civic", for the banner on the sign-up page."""
    years = year_label(year_from, year_to)
    return f"{years} {car_name(make, model)}".strip()


def parse_emails(raw):
    """Pull addresses out of whatever was pasted (one per line, or separated
    by commas, semicolons, or spaces). Returns (valid_unique, invalid)."""
    valid, invalid, seen = [], [], set()
    for piece in re.split(r"[\s,;]+", raw or ""):
        piece = piece.strip().strip("<>").lower()
        if not piece:
            continue
        if not _EMAIL_RE.match(piece):
            invalid.append(piece)
        elif piece not in seen:
            seen.add(piece)
            valid.append(piece)
    return valid, invalid


def _serializer(secret_key):
    return URLSafeTimedSerializer(secret_key, salt="yardwatch-join")


def make_join_token(secret_key, prospect_id, make, model, year_from, year_to):
    return _serializer(secret_key).dumps({"p": prospect_id, "mk": make, "md": model, "yf": year_from, "yt": year_to})


def read_join_token(secret_key, token):
    """Returns the watch details from a join link, or None if it's been
    tampered with or is older than JOIN_LINK_MAX_AGE_DAYS."""
    try:
        data = _serializer(secret_key).loads(token, max_age=JOIN_LINK_MAX_AGE_DAYS * 86400)
    except BadSignature:
        return None
    return {"prospect_id": data["p"], "make": data["mk"], "model": data["md"],
            "year_from": data["yf"], "year_to": data["yt"]}
