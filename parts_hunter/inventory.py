"""Read-only inventory lookups for the Parts Hunter connector.

Everything here only reads. The connection is opened read-only on purpose
(see read_only_connection), so even a bug here can't change the database.
"""

import difflib
import os
import re
import sqlite3
import time
from datetime import date, datetime, timezone

from database import database as db

# Each yard the scraper checks. "name" is how the yard is stored in the
# database; "id" is the short handle Claude passes back to us.
YARDS = [
    {"id": "jj-boise", "name": "Jalopy Jungle Boise", "city": "Boise", "chain": "Jalopy Jungle"},
    {"id": "jj-caldwell", "name": "Jalopy Jungle Caldwell", "city": "Caldwell", "chain": "Jalopy Jungle"},
    {"id": "jj-garden-city", "name": "Jalopy Jungle Garden City", "city": "Garden City", "chain": "Jalopy Jungle"},
    {"id": "jj-nampa", "name": "Jalopy Jungle Nampa", "city": "Nampa", "chain": "Jalopy Jungle"},
    {"id": "jj-twin-falls", "name": "Jalopy Jungle Twin Falls", "city": "Twin Falls", "chain": "Jalopy Jungle"},
    {"id": "trusty-caldwell", "name": "Trusty Pick-A-Part", "city": "Caldwell", "chain": "Trusty Pick-A-Part"},
]
YARDS_BY_ID = {yard["id"]: yard for yard in YARDS}
YARDS_BY_NAME = {yard["name"]: yard for yard in YARDS}

MAX_VEHICLES_PER_SEARCH = 25

# Common nicknames for makes, keyed by the squashed form (see squash()).
MAKE_ALIASES = {
    "CHEVY": "CHEVROLET",
    "VW": "VOLKSWAGEN",
    "VOLKS": "VOLKSWAGEN",
    "MERCEDES": "MERCEDESBENZ",
    "BENZ": "MERCEDESBENZ",
    "MB": "MERCEDESBENZ",
    "LANDROVER": "LANDROVER",
    "RANGEROVER": "LANDROVER",
    "INFINITY": "INFINITI",
    "ALFA": "ALFAROMEO",
    "OLDS": "OLDSMOBILE",
    "CHRYSLERDODGE": "DODGE",
    "DODGERAM": "RAM",
}


class InventoryError(ValueError):
    """A problem with what was asked for (bad yard id, bad year, ...).
    The message is shown to Claude so it can fix its request."""


def squash(text):
    """Uppercase and drop everything but letters and digits, so "CR-V",
    "crv" and "Cr-v" all become "CRV"."""
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def words(text):
    return re.findall(r"[A-Z0-9]+", str(text or "").upper())


def read_only_connection():
    """Open a database connection that refuses writes.

    On Render this uses MCP_DATABASE_URL when it's set (meant for a
    Postgres user that only has SELECT), and falls back to the normal
    DATABASE_URL. Either way the session is put in read-only mode, so an
    INSERT/UPDATE/DELETE fails with "cannot execute ... in a read-only
    transaction"."""
    if db.USING_POSTGRES:
        url = os.getenv("MCP_DATABASE_URL") or db.DATABASE_URL
        conn = db.psycopg2.connect(url, options="-c default_transaction_read_only=on")
        conn.set_session(readonly=True, autocommit=True)
        return conn

    path = os.path.abspath(db.DB_NAME).replace("\\", "/")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True)


def _query(sql, params=()):
    conn = read_only_connection()
    try:
        cursor = conn.cursor()
        cursor.execute(db._q(sql), params)
        return cursor.fetchall()
    finally:
        conn.close()


def _parse_time(value):
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _age_hours(value):
    parsed = _parse_time(value)
    if not parsed:
        return None
    return round((datetime.now(timezone.utc) - parsed).total_seconds() / 3600, 1)


def _days_out(first_seen):
    try:
        return (date.today() - date.fromisoformat(str(first_seen)[:10])).days
    except ValueError:
        return None


def _row_sort_key(row):
    text = str(row or "").strip()
    digits = re.match(r"\d+", text)
    return (0, int(digits.group()), text) if digits else (1, 0, text)


def _sync_times():
    return {yard: synced_at for yard, synced_at in _query("SELECT yard, last_synced_at FROM yard_sync")}


def resolve_yard(yard_id):
    """Accept the yard id, or a name/city that only fits one yard."""
    key = squash(yard_id)
    if not key:
        raise InventoryError("yard_id is required. Call list_yards to see the ids.")

    for yard in YARDS:
        if key in (squash(yard["id"]), squash(yard["name"])):
            return yard

    loose = [yard for yard in YARDS if key in squash(yard["name"]) or key == squash(yard["city"])]
    if len(loose) == 1:
        return loose[0]

    options = ", ".join(f"{yard['id']} ({yard['name']})" for yard in YARDS)
    if loose:
        raise InventoryError(f"'{yard_id}' fits more than one yard. Pick one: {options}")
    raise InventoryError(f"Unknown yard '{yard_id}'. Valid ids: {options}")


def list_yards():
    sync_times = _sync_times()
    counts = dict(_query("SELECT yard, COUNT(*) FROM vehicles GROUP BY yard"))

    yards = []
    for yard in YARDS:
        last_scrape_at = sync_times.get(yard["name"])
        yards.append({
            "yard_id": yard["id"],
            "name": yard["name"],
            "city": yard["city"],
            "chain": yard["chain"],
            "last_scrape_at": last_scrape_at,
            "scrape_age_hours": _age_hours(last_scrape_at),
            "cars_on_lot": counts.get(yard["name"], 0),
        })
    return {"yards": yards}


# Every make/model name we've stored, across all yards. Used for "did you
# mean" hints. Cached briefly since it only changes when the scraper runs.
_known_cache = {"at": 0.0, "models": {}}
KNOWN_CACHE_SECONDS = 300


def _known_models():
    if time.monotonic() - _known_cache["at"] > KNOWN_CACHE_SECONDS:
        models = {}
        for make, model in _query("SELECT DISTINCT make, model FROM vehicles"):
            models.setdefault(make, set()).add(model)
        _known_cache.update(at=time.monotonic(), models=models)
    return _known_cache["models"]


def _resolve_make(requested, known_makes):
    """Map what was asked for onto stored make names (by squashed form)."""
    key = squash(requested)
    key = MAKE_ALIASES.get(key, key)
    return [make for make in known_makes if squash(make) == key]


def _parse_year(value, label, index):
    if value in (None, ""):
        return None
    try:
        year = int(value)
    except (TypeError, ValueError):
        raise InventoryError(f"vehicles[{index}].{label} must be a year like 2005, got {value!r}.")
    if not 1900 <= year <= 2100:
        raise InventoryError(f"vehicles[{index}].{label} looks wrong: {year}.")
    return year


def _year_of(vehicle_year):
    try:
        return int(str(vehicle_year).strip()[:4])
    except ValueError:
        return None


def _model_names(make_names, known):
    """{squashed model: stored model} for every model of these makes."""
    names = {}
    for make in make_names:
        for model in known.get(make, ()):
            names.setdefault(squash(model), model)
    return names


def _close_names(requested_model, names):
    """Stored model names spelled close to what was asked for (typos)."""
    close = difflib.get_close_matches(squash(requested_model), list(names), n=4, cutoff=0.6)
    return [names[key] for key in close]


def _longer_names(requested_model, names):
    """Stored names that start with what was asked for, e.g. "SILVERADO"
    -> "SILVERADO 1500". Same car, listed under a longer name."""
    key = squash(requested_model)
    return sorted(names[other] for other in names if other != key and key and other.startswith(key))[:6]


def search_inventory(yard_id, vehicles, set_after=None):
    yard = resolve_yard(yard_id)

    if not isinstance(vehicles, list) or not vehicles:
        raise InventoryError("vehicles must be a list with at least one {make, model, year_min, year_max}.")
    if len(vehicles) > MAX_VEHICLES_PER_SEARCH:
        raise InventoryError(f"At most {MAX_VEHICLES_PER_SEARCH} vehicles per search (got {len(vehicles)}). Split it into two calls.")

    since = None
    if set_after:
        try:
            since = date.fromisoformat(str(set_after)[:10]).isoformat()
        except ValueError:
            raise InventoryError(f"set_after must be a date like 2026-11-01, got {set_after!r}.")

    known = _known_models()
    entries = []
    for index, raw in enumerate(vehicles, start=1):
        if not isinstance(raw, dict):
            raise InventoryError(f"vehicles[{index}] must be an object with make, model, year_min, year_max.")
        make = str(raw.get("make") or "").strip()
        model = str(raw.get("model") or "").strip()
        if not make:
            raise InventoryError(f"vehicles[{index}] needs a make.")
        year_min = _parse_year(raw.get("year_min"), "year_min", index)
        year_max = _parse_year(raw.get("year_max"), "year_max", index)
        if year_min and year_max and year_min > year_max:
            year_min, year_max = year_max, year_min

        entries.append({
            "entry": index,
            "make": make,
            "model": model,
            "year_min": year_min,
            "year_max": year_max,
            "make_names": _resolve_make(make, known),
            "model_key": squash(model),
        })

    rows = _query(
        "SELECT id, year, make, model, row_location, date_found FROM vehicles WHERE yard = ?",
        (yard["name"],),
    )

    results = {}
    match_counts = {entry["entry"]: 0 for entry in entries}
    for vehicle_id, year, make, model, row, first_seen in rows:
        if since and str(first_seen or "")[:10] < since:
            continue
        car_year = _year_of(year)
        model_key = squash(model)
        for entry in entries:
            if make not in entry["make_names"]:
                continue
            if entry["model_key"] and model_key != entry["model_key"]:
                continue
            if entry["year_min"] and (car_year is None or car_year < entry["year_min"]):
                continue
            if entry["year_max"] and (car_year is None or car_year > entry["year_max"]):
                continue
            match_counts[entry["entry"]] += 1
            if vehicle_id not in results:
                results[vehicle_id] = {
                    "vehicle_id": vehicle_id,
                    "year": year,
                    "make": make,
                    "model": model,
                    "row": row,
                    "first_seen": first_seen,
                    "days_out": _days_out(first_seen),
                    "entries": [],
                }
            results[vehicle_id]["entries"].append(entry["entry"])

    ordered = sorted(results.values(), key=lambda car: (_row_sort_key(car["row"]), car["make"], car["model"], car["year"]))

    summary = []
    for entry in entries:
        line = {
            "entry": entry["entry"],
            "asked_for": " ".join(str(part) for part in (
                _year_label(entry["year_min"], entry["year_max"]), entry["make"], entry["model"] or "(any model)",
            ) if part),
            "matches": match_counts[entry["entry"]],
        }
        if not entry["make_names"]:
            close = difflib.get_close_matches(
                MAKE_ALIASES.get(squash(entry["make"]), squash(entry["make"])),
                [squash(make) for make in known], n=3, cutoff=0.6,
            )
            by_key = {squash(make): make for make in known}
            line["note"] = "No cars of this make in any yard."
            if close:
                line["did_you_mean"] = [by_key[key] for key in close]
        elif entry["model_key"]:
            names = _model_names(entry["make_names"], known)
            longer = _longer_names(entry["model"], names)
            if entry["model_key"] not in names:
                line["note"] = "No model by this name in any yard."
                hints = longer + [name for name in _close_names(entry["model"], names) if name not in longer]
                if hints:
                    line["did_you_mean"] = hints[:6]
            elif longer:
                line["also_stored_as"] = longer
        summary.append(line)

    last_scrape_at = _sync_times().get(yard["name"])
    return {
        "yard_id": yard["id"],
        "yard": yard["name"],
        "last_scrape_at": last_scrape_at,
        "scrape_age_hours": _age_hours(last_scrape_at),
        "set_after": since,
        "count": len(ordered),
        "results": ordered,
        "entries": summary,
    }


def _year_label(year_min, year_max):
    if year_min and year_max:
        return str(year_min) if year_min == year_max else f"{year_min}-{year_max}"
    if year_min:
        return f"{year_min}+"
    if year_max:
        return f"up to {year_max}"
    return ""


def get_vehicle(vehicle_id):
    try:
        vehicle_id = int(vehicle_id)
    except (TypeError, ValueError):
        raise InventoryError(f"vehicle_id must be a number, got {vehicle_id!r}.")

    columns = ("id", "year", "make", "model", "row_location", "yard", "date_found", "missed_runs")
    rows = _query(f"SELECT {', '.join(columns)} FROM vehicles WHERE id = ?", (vehicle_id,))
    if not rows:
        return {"vehicle_id": vehicle_id, "found": False,
                "note": "Not in inventory. It has likely left the yard."}

    record = dict(zip(columns, rows[0]))
    yard = YARDS_BY_NAME.get(record["yard"])
    last_scrape_at = _sync_times().get(record["yard"])
    return {
        "vehicle_id": record["id"],
        "found": True,
        "year": record["year"],
        "make": record["make"],
        "model": record["model"],
        "row": record["row_location"],
        "yard_id": yard["id"] if yard else None,
        "yard": record["yard"],
        "first_seen": record["date_found"],
        "days_out": _days_out(record["date_found"]),
        "missed_checks": record.get("missed_runs") or 0,
        "last_scrape_at": last_scrape_at,
        "scrape_age_hours": _age_hours(last_scrape_at),
    }
