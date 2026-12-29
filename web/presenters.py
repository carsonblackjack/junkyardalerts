"""Turns database rows into the words and small dicts the pages show: car
names, year ranges, "found yesterday", and each watch with its matches. No
HTML in here, and no database calls."""
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlencode

from car_names import car_name, count_of, display_make, display_model, row_order, vehicle_noun
from local_time import local_day, today

YARD_COMPANIES = ("Jalopy Jungle",)
YARD_CITIES = {"Trusty Pick-A-Part": "Caldwell"}

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]


# ---- Cars ----

def watch_name(make, model=""):
    """"Subaru Outback", or "Any Subaru" when a watch covers every model."""
    return car_name(make, model) if model else f"Any {display_make(make)}"


def years_text(year_from="", year_to=""):
    if year_from and year_to:
        return year_from if year_from == year_to else f"{year_from}–{year_to}"
    if year_from:
        return f"{year_from} and newer"
    if year_to:
        return f"{year_to} and older"
    return "Any year"


def watch_text(make, model="", year_from="", year_to=""):
    """A watch as part of a sentence: "2003–2007 Subaru Outback", "Subaru
    Outback, 2003 and newer", "any Subaru"."""
    name = car_name(make, model) if model else f"any {display_make(make)}"
    if not (year_from or year_to):
        return name
    if model and year_from and year_to:
        return f"{years_text(year_from, year_to)} {name}"
    return f"{name}, {years_text(year_from, year_to)}"


def cars_found(count, make, model="", year_from="", year_to=""):
    """"49 Subaru Outbacks (2003–2007)"."""
    text = f"{count:,} {vehicle_noun(make, model, count)}"
    return f"{text} ({years_text(year_from, year_to)})" if year_from or year_to else text


def picture_key(make, model="", year_from="", year_to=""):
    """Decides which cars light up in the yard picture. The home page uses
    the same key, so a search lights the same cars on every page."""
    return f"{make}|{model}|{year_from or '0000'}|{year_to or '9999'}"


def and_list(words):
    """"Boise, Nampa, and Caldwell"."""
    words = list(words)
    if len(words) < 3:
        return " and ".join(words)
    return ", ".join(words[:-1]) + f", and {words[-1]}"


def number_word(number):
    """Small numbers read better as words: "six yards"."""
    return NUMBER_WORDS[number] if 0 <= number < len(NUMBER_WORDS) else f"{number:,}"


def commas(number):
    return f"{number:,}"


def curly(text):
    """Proper apostrophes, for messages written in Python with the keyboard's
    straight one. Some of the same sentences go out in emails and texts, and
    plain characters are safer there."""
    return re.sub(r"(?<=\w)'(?=(?:s|t|re|ve|ll|d|m)\b)", "’", text or "")


# ---- Yards ----

def yard_city(yard):
    """"Jalopy Jungle Garden City" -> "Garden City"."""
    for company in YARD_COMPANIES:
        if yard.startswith(company + " "):
            return yard[len(company) + 1:]
    return YARD_CITIES.get(yard, yard)


def yard_company(yard):
    """"Jalopy Jungle Garden City" -> "Jalopy Jungle"."""
    for company in YARD_COMPANIES:
        if yard.startswith(company + " "):
            return company
    return yard if yard in YARD_CITIES else ""


def yard_short(yard):
    """A name short enough for a button. Caldwell has two yards, so the
    second one keeps its company name."""
    return "Caldwell (Trusty)" if yard == "Trusty Pick-A-Part" else yard_city(yard)


def yard_slug(yard):
    """How a yard is written in a web address: "garden-city"."""
    return re.sub(r"[^a-z0-9]+", "-", yard_short(yard).lower()).strip("-")


# ---- Dates ----

def _parse_day(value):
    try:
        return date.fromisoformat((value or "")[:10])
    except ValueError:
        return None


def day_found(value):
    """"Today", "Yesterday", "3 days ago", then "Dec 12"."""
    day = _parse_day(value)
    if not day:
        return value or ""
    days = (today() - day).days
    if days <= 0:
        return "Today"
    if days == 1:
        return "Yesterday"
    if days < 7:
        return f"{days} days ago"
    text = f"{day:%b} {day.day}"
    return text if day.year == today().year else f"{text}, {day.year}"


def inline_day(value):
    """The same, for the middle of a sentence: "today", "Dec 12"."""
    text = day_found(value)
    return text.lower() if text in ("Today", "Yesterday") else text


def within_days(value, days):
    day = _parse_day(value)
    return bool(day) and (today() - day).days <= days


def is_new(value):
    """Found today or yesterday."""
    return within_days(value, 1)


def is_stale(value, hours=13):
    """True when a yard has missed at least one of its checks (they run
    about every six hours)."""
    if not value:
        return True
    try:
        then = datetime.fromisoformat(value)
    except ValueError:
        return True
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - then > timedelta(hours=hours)


# ---- Rows and watches ----

def explore_query(**filters):
    """The query string for an Explore page, leaving out blank filters."""
    return urlencode({key: value for key, value in filters.items() if value})


def find(year, make, model, row, yard, date_found):
    """One vehicle, ready to show."""
    return {
        "year": year, "make": make, "model": model, "name": car_name(make, model),
        "row": row, "yard": yard, "date": date_found, "is_new": is_new(date_found),
    }


def fits(car, watch):
    """Whether this watch covers this vehicle."""
    return (
        car["make"].upper() == watch["make"].upper()
        and (not watch["model"] or car["model"].upper() == watch["model"].upper())
        and (not watch["year_from"] or car["year"] >= watch["year_from"])
        and (not watch["year_to"] or car["year"] <= watch["year_to"])
    )


def flag_mine(finds, watches):
    """Mark which of these vehicles match something on the watchlist."""
    for car in finds:
        car["mine"] = any(fits(car, watch) for watch in watches)
    return finds


def build_walk(cars, watchlist):
    """The reader's cars in one yard, for the walk list. Returns the stops to
    make, one per row in walking order, and the watches with a car here."""
    watches = [
        {"id": item_id, "make": make, "model": model, "year_from": year_from, "year_to": year_to, "name": watch_name(make, model), "count": 0}
        for item_id, make, model, year_from, year_to in watchlist
    ]
    stops = []
    for car in sorted(cars, key=lambda car: (row_order(car["row"]), car["name"], car["year"])):
        car["watches"] = [watch["id"] for watch in watches if fits(car, watch)]
        for watch in watches:
            watch["count"] += watch["id"] in car["watches"]
        if not stops or stops[-1]["row"] != car["row"]:
            stops.append({"row": car["row"], "cars": []})
        stops[-1]["cars"].append(car)
    return stops, [watch for watch in watches if watch["count"]]


def build_watches(watchlist, match_groups):
    """One dict per car being watched, with its matches, newest first."""
    groups = {(make, model): matches for make, model, _, _, matches in match_groups}
    watches = []
    for item_id, make, model, year_from, year_to in watchlist:
        matches = [find(*row) for row in groups.get((make, model), [])]
        watches.append({
            "id": item_id, "make": make, "model": model, "year_from": year_from, "year_to": year_to,
            "name": watch_name(make, model), "years": years_text(year_from, year_to),
            "matches": matches, "count": len(matches),
            "new_count": sum(match["is_new"] for match in matches),
            "query": explore_query(make=make, model=model, year_from=year_from, year_to=year_to),
        })
    # New matches first, then the watches with the most to look at.
    watches.sort(key=lambda watch: (-watch["new_count"], -watch["count"], watch["name"]))
    return watches


def unique_matches(watches):
    """Every matching vehicle once, newest first, even when two watches
    (say "Any Subaru" and "Subaru Outback") both match it."""
    seen = {}
    for watch in watches:
        for match in watch["matches"]:
            key = (match["year"], match["make"], match["model"], match["row"], match["yard"])
            seen.setdefault(key, match)
    return sorted(seen.values(), key=lambda match: match["date"] or "", reverse=True)


def build_yards(counts_by_yard, sync_times, matches=()):
    """One dict per yard: how much it has, how much of it is yours, and when
    we last checked."""
    mine = {}
    for match in matches:
        mine[match["yard"]] = mine.get(match["yard"], 0) + 1
    return [
        {
            "name": yard, "count": count, "mine": mine.get(yard, 0),
            "synced_at": sync_times.get(yard), "stale": is_stale(sync_times.get(yard)),
        }
        for yard, count in sorted(counts_by_yard)
    ]


# ---- Admin ----

def demand_rows(rows):
    """Watchlist demand as (name, note, count), for a ranked list."""
    return [
        (watch_name(make, model), years_text(year_from, year_to) if year_from or year_to else "", count)
        for make, model, count, year_from, year_to in rows
    ]


def search_rows(rows):
    """Searches as (name, note, count), for a ranked list."""
    return [(f"“{query.lower()}”", "", count) for query, count in rows]


# ---- Feedback ----

# The questions on the Feedback page. One with a scale is answered from 1 to
# "top", the rest in the person's own words. "label" is what the answer goes by
# in the owner's email and on the admin page.
FEEDBACK_QUESTIONS = (
    {
        "name": "useful", "label": "How useful", "ask": "How useful has it been for finding what you’re after?",
        "top": 5, "scale": "1 is not useful, 5 is extremely useful.",
    },
    {"name": "broke", "label": "What broke", "ask": "Did anything break, or not work the way you expected?"},
    {"name": "confusing", "label": "What was confusing", "ask": "Was anything confusing or hard to figure out?"},
    {"name": "missing", "label": "What’s missing", "ask": "What’s missing? What would make you use this more?"},
    {
        "name": "recommend", "label": "Would recommend it", "ask": "How likely are you to recommend YardWatch to another car person?",
        "top": 10, "scale": "1 is not at all likely, 10 is extremely likely.",
    },
    {"name": "other", "label": "Anything else", "ask": "Anything else you want to tell us?"},
)


def read_feedback(form):
    """The answer to each question on the Feedback page, or None if it was skipped."""
    answers = {}
    for question in FEEDBACK_QUESTIONS:
        answer = form.get(question["name"], "").replace("\r\n", "\n").replace("\0", "").strip()[:5000]
        if "top" in question:
            answer = int(answer) if re.fullmatch("[1-9][0-9]?", answer) and int(answer) <= question["top"] else None
        answers[question["name"]] = answer or None
    return answers


def feedback_lines(answers):
    """The questions they did answer: [("How useful", "4 of 5"), ...]."""
    return [
        (question["label"], f"{answers[question['name']]} of {question['top']}" if "top" in question else answers[question["name"]])
        for question in FEEDBACK_QUESTIONS if answers[question["name"]]
    ]


def build_feedback(rows):
    """What people sent, for the admin page, and the average answer to each
    question with a scale."""
    names = [question["name"] for question in FEEDBACK_QUESTIONS]
    notes = []
    for email, joined, watches, sent_at, *answers in rows:
        answers = dict(zip(names, answers))
        notes.append({
            "email": email, "joined": joined, "watches": watches, "sent_on": local_day(sent_at),
            "answers": answers, "lines": feedback_lines(answers),
        })
    averages = []
    for question in FEEDBACK_QUESTIONS:
        scores = [note["answers"][question["name"]] for note in notes if "top" in question and note["answers"][question["name"]]]
        if scores:
            averages.append({**question, "average": sum(scores) / len(scores), "count": len(scores)})
    return notes, averages


# ---- Explore ----

def page_numbers(page, total_pages):
    """The page links to show, with None where some are skipped:
    1 … 4 5 6 … 20."""
    wanted = {1, total_pages, page - 1, page, page + 1}
    if page <= 3:
        wanted |= {2, 3, 4}
    if page >= total_pages - 2:
        wanted |= {total_pages - 3, total_pages - 2, total_pages - 1}
    numbers, last = [], 0
    for number in sorted(n for n in wanted if 1 <= n <= total_pages):
        if number - last == 2:
            numbers.append(number - 1)
        elif number - last > 2:
            numbers.append(None)
        numbers.append(number)
        last = number
    return numbers


def filter_chips(filters):
    """[{label, query}] for each filter that's on: what it is, and the
    query string that turns just that one off."""
    chips = []

    def add(label, *names):
        rest = {key: value for key, value in filters.items() if key not in names}
        chips.append({"label": label, "query": explore_query(**rest)})

    if filters.get("watched"):
        add("My watches", "watched")
    if filters.get("yard"):
        add(yard_short(filters["yard"]), "yard")
    if filters.get("make"):
        add(display_make(filters["make"]), "make", "model")
    if filters.get("model"):
        add(display_model(filters["model"]), "model")
    if filters.get("year_from") or filters.get("year_to"):
        add(years_text(filters.get("year_from"), filters.get("year_to")), "year_from", "year_to")
    return chips


FILTERS = {
    "and_list": and_list,
    "commas": commas,
    "curly": curly,
    "day_found": day_found,
    "inline_day": inline_day,
    "is_new": is_new,
    "make_name": display_make,
    "model_name": display_model,
    "number_word": number_word,
    "yard_city": yard_city,
    "yard_company": yard_company,
    "yard_short": yard_short,
    "yard_slug": yard_slug,
}
HELPERS = {
    "car_name": car_name, "watch_name": watch_name, "watch_text": watch_text, "years_text": years_text,
    "count_of": count_of, "explore_query": explore_query, "picture_key": picture_key,
}
