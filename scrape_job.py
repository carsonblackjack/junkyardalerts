import time
from datetime import datetime, timedelta, timezone

import sentry_sdk

from car_names import count_of
from database.database import (
    ALERT_MARKERS,
    SPOTTED_EXPIRY_DAYS,
    delete_expired_spotted,
    get_inventory_counts_by_yard,
    get_summary_start,
    get_users_for_notifications,
    get_vehicles_since,
    get_watchlist,
    initialize_database,
    log_summary,
    move_alert_marker,
    reconcile_yard,
    save_vehicles,
    update_yard_sync,
)
from local_time import today
from notifications.emails import (
    cars_text,
    finds_title,
    matches_title,
    render_daily_summary_html,
    render_recently_found_html,
    render_watchlist_matches_html,
)
from notifications.notifier import ALERT_EMAIL_TO, try_email, unsubscribe_link
from scraper.jalopy import ALL_MAKES as JALOPY_MAKES, YARD_LOCATIONS as JALOPY_LOCATIONS, JalopyScraper
from scraper.trusty_pap import ALL_MAKES as TRUSTY_MAKES, TrustyPapScraper

# After this many makes in a row fail, a yard's website is down, so the rest
# of its makes wait for the next check.
GIVE_UP_AFTER = 4


def build_yards():
    """Each yard we check: its name, its scraper, and the list of makes to
    search. Jalopy Jungle has 5 physical locations, so that's one entry
    per location."""
    return [
        {"name": f"Jalopy Jungle {location}", "scraper": JalopyScraper(yard_id), "makes": JALOPY_MAKES}
        for location, yard_id in JALOPY_LOCATIONS.items()
    ] + [
        {"name": "Trusty Pick-A-Part", "scraper": TrustyPapScraper(), "makes": TRUSTY_MAKES},
    ]


def get_yard_names():
    """Every yard the scraper checks, in order - used for the admin
    panel's resync yard picker."""
    return [yard["name"] for yard in build_yards()]


def vehicle_matches_watchlist_item(vehicle, make, model, year_from, year_to):
    """Check a newly found vehicle against one watchlist entry (make
    always, model/year range only if specified)."""
    if vehicle["make"].upper() != make.upper():
        return False
    if model and vehicle["model"].upper() != model.upper():
        return False
    if year_from and vehicle["year"] < year_from:
        return False
    if year_to and vehicle["year"] > year_to:
        return False
    return True


def mark_mine(vehicles, user_id):
    """The same vehicles, each saying whether it's "mine": one this person
    is watching for."""
    watchlist = get_watchlist(user_id)
    return [{**vehicle, "mine": any(vehicle_matches_watchlist_item(vehicle, *watch[1:]) for watch in watchlist)} for vehicle in vehicles]


def search_make(scraper, make):
    """Everything a yard lists for one make. A failed search gets one more
    try, since most of them are a blip."""
    try:
        return scraper.search(make)
    except Exception:
        time.sleep(5)
        return scraper.search(make)


def check_yard(yard):
    """Search every make at one yard, save what's new, and clear out what's
    gone. Returns {"listed", "new", "removed", "problem"}, where problem is
    a sentence for the owner, or None."""
    name = yard["name"]
    print(f"\n=== {name} ===")
    listed, new, searched, failed_in_a_row = 0, [], 0, 0
    seen = set()

    for make in yard["makes"]:
        if failed_in_a_row == GIVE_UP_AFTER:
            print("  The site isn't answering, so the other makes will wait for the next check.")
            break
        print(f"Checking {make}...")
        try:
            vehicles = search_make(yard["scraper"], make)
        except Exception as error:
            print(f"  Skipped {make}, something went wrong: {error}")
            failed_in_a_row += 1
            continue
        failed_in_a_row = 0
        searched += 1

        listed += len(vehicles)
        seen.update((v["year"], v["make"], v["model"], v["row"]) for v in vehicles)
        for vehicle in save_vehicles(name, vehicles, str(today())):
            new.append(vehicle)
            print(f"  [NEW] {vehicle['year']} {vehicle['make']} {vehicle['model']} - Row {vehicle['row']}")

        time.sleep(1)  # wait a bit between checks so we don't hammer their site

    if seen:
        update_yard_sync(name, datetime.now(timezone.utc).isoformat())

    # Drop cars that have left the yard. Only trusted after a clean check:
    # if any make failed or nothing came back, we can't tell "gone" from
    # "the site hiccuped", so we leave the stored inventory alone.
    removed, problem = 0, None
    missed = len(yard["makes"]) - searched
    if missed:
        problem = f"{name}: {missed} of {len(yard['makes'])} makes couldn't be checked, so cars that left may still be listed."
    elif not seen:
        problem = f"{name}: its website didn't list any cars, so cars that left may still be listed."
    else:
        result = reconcile_yard(name, seen)
        removed = result["removed"]
        if result["blocked"]:
            problem = (
                f"{name}: its website suddenly lists far fewer cars, so nothing was cleared out yet. "
                "After a few days of that we'll believe it, so take a look before then."
            )
    print(f"  {problem}" if problem else f"  Removed {removed} vehicles no longer in the yard.")

    return {"listed": listed, "new": new, "removed": removed, "problem": problem}


def send_alerts():
    """Email everyone the watchlist matches and new finds they've asked for
    since their last alert. An alert that can't be sent is tried again with
    the next check. Returns (sent, failed)."""
    users = get_users_for_notifications()
    markers = [user[column] for user in users for column in ALERT_MARKERS.values() if user[column] is not None]
    vehicles = get_vehicles_since(min(markers, default=0))
    if not vehicles:
        return 0, 0
    newest = max(vehicle["id"] for vehicle in vehicles)

    kinds = [
        ("matches", "notify_watchlist_matches", matches_title, render_watchlist_matches_html),
        ("finds", "notify_recently_found", finds_title, render_recently_found_html),
    ]
    sent = failed = 0
    for user in users:
        for kind, setting, title, render_html in kinds:
            marker = user[ALERT_MARKERS[kind]]
            if marker is None or marker >= newest:
                continue

            found = []
            if user[setting]:
                yards = user["preferred_yards"]
                found = [v for v in vehicles if v["id"] > marker and (not yards or v["yard"] in yards)]
            if found:
                found = mark_mine(found, user["id"])
            if kind == "matches":
                found = [v for v in found if v["mine"]]

            # The marker moves first, so two checks at once can't both send it.
            if not move_alert_marker(user["id"], kind, marker, newest) or not found:
                continue
            if try_email(
                user["email"], title(found), cars_text(found), unsubscribe_link(user["unsubscribe_token"]),
                html_body=render_html(found),
            ):
                sent += 1
            else:
                move_alert_marker(user["id"], kind, newest, marker)
                failed += 1
    return sent, failed


def send_daily_summary(listed=None, only=None):
    """The once-a-day email about the yards as a whole, with every car that's
    new since the day before's summary, unless they've turned the list off.
    listed is how many cars this morning's check saw, or None when the owner
    sends it later in the day. only is one user's id, to send it to just them.
    Returns (sent, failed)."""
    counts_by_yard = get_inventory_counts_by_yard()
    if listed is None:
        checked = f"We checked {count_of(sum(count for _, count in counts_by_yard), 'car')} today."
    else:
        checked = f"We checked {count_of(listed, 'car')} this morning."
    day = str(today())
    start = get_summary_start(day)
    found = get_vehicles_since(start)
    title = f"{count_of(len(found), 'new car')} since yesterday" if found else "No new cars since yesterday"
    body = f"{title}. {checked}\n\n" + "\n".join(f"{yard}: {count:,}" for yard, count in sorted(counts_by_yard))

    results = []
    for user in get_users_for_notifications():
        gets_it = user["id"] == only if only else user["notify_daily_summary"]
        if not gets_it:
            continue
        new = mark_mine(found, user["id"]) if user["summary_car_list"] else []
        results.append(try_email(
            user["email"], title, f"{body}\n\n{cars_text(new)}" if new else body, unsubscribe_link(user["unsubscribe_token"]),
            html_body=render_daily_summary_html(counts_by_yard, title, checked, new),
        ))
    sent, failed = results.count(True), results.count(False)

    # If it reached nobody, tomorrow's covers these cars too.
    if not only and (sent or not failed):
        log_summary(day, max((vehicle["id"] for vehicle in found), default=start))
    return sent, failed


def run_scrape(send_summary=False, yards=None):
    """Check every yard, save what's new, and email each user whatever
    they've opted into. Used by both the scheduled cron job and the admin
    panel's Resync button, so they behave identically.

    Only the scheduled 8am run passes send_summary: the others still alert
    on new finds, they just skip the once-a-day emails.

    Returns a dict of stats about the run, for the admin report email."""
    started = time.time()
    yards = yards if yards is not None else build_yards()

    initialize_database()

    spotted_cutoff = (datetime.now(timezone.utc) - timedelta(days=SPOTTED_EXPIRY_DAYS)).isoformat()
    delete_expired_spotted(spotted_cutoff)

    checks = {}
    for yard in yards:
        try:
            checks[yard["name"]] = check_yard(yard)
        except Exception as error:  # the other yards still get their check
            print(f"  Stopped: {error}")
            sentry_sdk.capture_exception(error)
            checks[yard["name"]] = {
                "listed": 0, "new": [], "removed": 0, "problem": f"{yard['name']}: the check stopped with an error ({error}).",
            }

    listed = sum(check["listed"] for check in checks.values())
    new_count = sum(len(check["new"]) for check in checks.values())
    problems = [check["problem"] for check in checks.values() if check["problem"]]
    print(f"\nDone. Checked {listed} vehicles, found {new_count} new.")

    sent, failed = send_alerts()
    if failed:
        problems.append(f"{failed} alert email{'' if failed == 1 else 's'} couldn't be sent. We'll try again with the next check.")

    if send_summary:
        summaries_sent, summaries_failed = send_daily_summary(listed)
        sent += summaries_sent
        failed += summaries_failed
        if problems and ALERT_EMAIL_TO:
            try_email(
                ALERT_EMAIL_TO, "YardWatch: this morning's check had trouble",
                "\n\n".join(problems), include_link_footer=False,
            )
    print(f"Sent {sent} emails. {failed} failed.")

    return {
        "total_count": listed,
        "new_count": new_count,
        "new_by_yard": {name: len(check["new"]) for name, check in checks.items() if check["new"]},
        "removed_by_yard": {name: check["removed"] for name, check in checks.items() if check["removed"]},
        "problems": problems,
        "emails_sent": sent,
        "yards_checked": len(yards),
        "yard_names": list(checks),
        "seconds": time.time() - started,
    }
