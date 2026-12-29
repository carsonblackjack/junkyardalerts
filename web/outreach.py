"""Helpers for the super-admin outreach feature: which yards count as which
area, how to describe a car search in plain English, and the signed
sign-up links that put the car on a new user's watchlist."""
import re

from itsdangerous import BadSignature, URLSafeTimedSerializer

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

# Makes that are acronyms and should stay uppercase in prose.
_ACRONYM_MAKES = {"BMW", "GMC", "AMC", "MG", "FIAT"}
_EMAIL_RE = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")


def display_make(make):
    make = make.strip()
    return make.upper() if make.upper() in _ACRONYM_MAKES else make.title()


# Models that don't follow the rule in display_model.
_MODEL_NAMES = {
    "4RUNNER": "4Runner", "LESABRE": "LeSabre", "DEVILLE": "DeVille", "TRAILBLAZER": "TrailBlazer",
    "S-TYPE": "S-Type", "X-TYPE": "X-Type", "E-CLASS": "E-Class", "C-CLASS": "C-Class", "S-CLASS": "S-Class",
    "I30": "i30", "I35": "i35", "XA": "xA", "XB": "xB", "XD": "xD", "TC": "tC", "IM": "iM", "IQ": "iQ",
}
# Short words that really are words, not initials.
_SHORT_WORDS = {
    "AM", "AIR", "BIG", "CAB", "CAR", "DEL", "EOS", "EXT", "FE", "FIT", "FOX", "ION", "KA", "MAX", "NEW", "RAM", "RED",
    "RIO", "SKY", "SOL", "VAN", "VUE",
}


def display_model(model):
    """Models like "CR-V" or "F-150" or "SILVERADO 1500" look wrong when
    naively title-cased, so only title-case real words: letters only, and
    longer than three characters unless they're in the list above."""
    words = []
    for word in model.strip().split():
        upper = word.upper()
        if upper in _MODEL_NAMES:
            words.append(_MODEL_NAMES[upper])
        elif re.fullmatch(r"\d{3}[IDX]+", upper):  # BMW's 325i, 335d, 328xi
            words.append(upper.lower())
        elif word.isalpha() and (len(word) > 3 or upper in _SHORT_WORDS):
            words.append(word.title())
        else:
            words.append(upper)
    return " ".join(words)


def pluralize(noun):
    if noun == "person":
        return "people"
    if noun.endswith(("s", "x", "z", "ch", "sh")):
        return noun + "es"
    if noun.endswith("y") and noun[-2:-1] not in "aeiou":
        # Names keep their y ("Legacys", "Galaxys"); ordinary words don't.
        return noun + "s" if noun[:1].isupper() else noun[:-1] + "ies"
    return noun + "s"


def year_label(year_from, year_to):
    if year_from and year_to:
        return year_from if year_from == year_to else f"{year_from}-{year_to}"
    if year_from:
        return f"{year_from} and newer"
    if year_to:
        return f"{year_to} and older"
    return ""


def vehicle_noun(make, model, count):
    """"Honda Civics" / "Honda Civic" / "Honda vehicles"."""
    make_text = display_make(make)
    if model:
        name = f"{make_text} {display_model(model)}"
        return name if count == 1 else pluralize(name)
    return f"{make_text} vehicle" if count == 1 else f"{make_text} vehicles"


def describe_search(make, model, year_from, year_to, count):
    """"7 Honda Civics (2005-2006)", used in the subject and body."""
    years = year_label(year_from, year_to)
    text = f"{count} {vehicle_noun(make, model, count)}"
    return f"{text} ({years})" if years else text


def watch_label(make, model, year_from, year_to):
    """"2005-2006 Honda Civic", for the banner on the sign-up page."""
    years = year_label(year_from, year_to)
    name = f"{display_make(make)} {display_model(model)}".strip()
    return f"{years} {name}".strip()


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
