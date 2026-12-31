import os
import re
import secrets
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

from local_time import today

DB_NAME = "inventory.db"

# A standing master admin account, for testing and for handing out admin
# access without using a personal login. The site owner's own account is
# named by the OWNER_EMAIL setting instead (see initialize_database).
MASTER_ADMIN_EMAIL = "master@yard-watch.com"

# Alerts used to go out for whatever one check found, so an email that failed
# (or a check that stopped halfway) was lost for good. Now each person has a
# marker per kind of alert: the newest vehicle it has covered. An alert is
# everything after the marker, and the marker only stays moved if the email
# went out.
ALERT_MARKERS = {"matches": "matches_sent_through", "finds": "finds_sent_through"}
NEWEST_VEHICLE = "SELECT COALESCE(MAX(id), 0) FROM vehicles"

# "Spotted" checkmarks on the Explore tab stop counting as checked after
# this many days, so old sightings don't stick around forever.
SPOTTED_EXPIRY_DAYS = 60

# On your own PC there's no DATABASE_URL, so this always uses the local
# SQLite file, exactly like before. Once deployed to a host with a Postgres
# database attached, DATABASE_URL gets set automatically and this switches
# over to that instead - same functions, same behavior, different storage.
DATABASE_URL = os.getenv("DATABASE_URL")
USING_POSTGRES = bool(DATABASE_URL)

if USING_POSTGRES:
    import psycopg2
    IntegrityError = psycopg2.IntegrityError
else:
    IntegrityError = sqlite3.IntegrityError


def get_connection():
    if not USING_POSTGRES:
        return sqlite3.connect(DB_NAME)

    # Render's Postgres has occasional transient connection blips - one
    # retry after a short pause is enough to ride those out without
    # surfacing an error page for something that fixes itself a moment
    # later. A database that's actually down (suspended, deleted, etc.)
    # will still fail here after the retry, same as before.
    try:
        return psycopg2.connect(DATABASE_URL)
    except psycopg2.OperationalError:
        time.sleep(0.5)
        return psycopg2.connect(DATABASE_URL)


def _q(query):
    """SQLite uses '?' for placeholders, Postgres uses '%s'. Queries below
    are all written with '?' and translated here when needed."""
    return query.replace("?", "%s") if USING_POSTGRES else query


def _add_column(cursor, table, column, definition):
    """Add a column to a table that was made before the column existed. Looks
    first, because changing a table on Postgres makes everyone using the site
    wait, and this runs before every check of the yards."""
    if USING_POSTGRES:
        cursor.execute("""
            SELECT 1 FROM information_schema.columns
            WHERE table_schema = current_schema() AND table_name = %s AND column_name = %s
        """, (table, column))
    else:
        cursor.execute("SELECT 1 FROM pragma_table_info(?) WHERE name = ?", (table, column))
    if not cursor.fetchone():
        cursor.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def initialize_database():
    conn = get_connection()
    cursor = conn.cursor()

    id_column = "id SERIAL PRIMARY KEY" if USING_POSTGRES else "id INTEGER PRIMARY KEY AUTOINCREMENT"

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS vehicles (
            {id_column},
            year TEXT,
            make TEXT,
            model TEXT,
            row_location TEXT,
            yard TEXT,
            date_found TEXT,
            UNIQUE(year, make, model, row_location, yard)
        )
    """)

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS users (
            {id_column},
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT,
            is_admin INTEGER NOT NULL DEFAULT 0,
            is_super_admin INTEGER NOT NULL DEFAULT 0,
            notify_daily_summary INTEGER NOT NULL DEFAULT 1,
            notify_recently_found INTEGER NOT NULL DEFAULT 1,
            notify_watchlist_matches INTEGER NOT NULL DEFAULT 1,
            first_name TEXT NOT NULL DEFAULT '',
            unsubscribe_token TEXT NOT NULL DEFAULT '',
            preferred_yards TEXT NOT NULL DEFAULT ''
        )
    """)

    user_columns = [
        ("is_admin", "INTEGER NOT NULL DEFAULT 0"),
        ("is_super_admin", "INTEGER NOT NULL DEFAULT 0"),
        ("notify_daily_summary", "INTEGER NOT NULL DEFAULT 1"),
        ("notify_recently_found", "INTEGER NOT NULL DEFAULT 1"),
        ("notify_watchlist_matches", "INTEGER NOT NULL DEFAULT 1"),
        ("first_name", "TEXT NOT NULL DEFAULT ''"),
        ("unsubscribe_token", "TEXT NOT NULL DEFAULT ''"),
        ("preferred_yards", "TEXT NOT NULL DEFAULT ''"),
        ("matches_sent_through", "INTEGER"),  # see ALERT_MARKERS
        ("finds_sent_through", "INTEGER"),
        ("summary_car_list", "INTEGER NOT NULL DEFAULT 1"),  # every new car in the daily summary, not just how many
    ]
    for column, definition in user_columns:
        _add_column(cursor, "users", column, definition)

    # How many complete yard checks in a row have NOT seen this vehicle.
    # Reset to 0 whenever it shows up; see reconcile_yard().
    _add_column(cursor, "vehicles", "missed_runs", "INTEGER NOT NULL DEFAULT 0")

    # Backfill an unsubscribe token for any user who doesn't have one yet
    # (existing accounts from before this feature). Generated one at a
    # time - 256 bits of randomness each, so a DB-level UNIQUE constraint
    # isn't needed to avoid collisions.
    cursor.execute("SELECT id FROM users WHERE unsubscribe_token = ''")
    for (user_id,) in cursor.fetchall():
        cursor.execute(_q("UPDATE users SET unsubscribe_token = ? WHERE id = ?"), (secrets.token_urlsafe(32), user_id))

    # Accounts from before the alert markers start from the vehicles already
    # here, so nobody gets an email about thousands of old ones.
    for column in ALERT_MARKERS.values():
        cursor.execute(f"UPDATE users SET {column} = ({NEWEST_VEHICLE}) WHERE {column} IS NULL")

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS watchlist (
            {id_column},
            user_id INTEGER NOT NULL,
            make TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            year_from TEXT NOT NULL DEFAULT '',
            year_to TEXT NOT NULL DEFAULT '',
            created_at TEXT,
            UNIQUE(user_id, make, model),
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    for column in ("year_from", "year_to"):
        _add_column(cursor, "watchlist", column, "TEXT NOT NULL DEFAULT ''")

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS spotted (
            {id_column},
            user_id INTEGER NOT NULL,
            vehicle_id INTEGER NOT NULL,
            spotted_at TEXT NOT NULL,
            UNIQUE(user_id, vehicle_id),
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (vehicle_id) REFERENCES vehicles(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS yard_sync (
            yard TEXT PRIMARY KEY,
            last_synced_at TEXT NOT NULL
        )
    """)

    # People who aren't users yet: the waitlist on the landing page, and
    # addresses a super-admin typed in for outreach. "confirmed" means we
    # know they want to hear from us (they clicked the confirm link, or a
    # super-admin vouched for them); "token" powers their unsubscribe and
    # confirm links.
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS prospects (
            {id_column},
            email TEXT UNIQUE NOT NULL,
            source TEXT NOT NULL DEFAULT 'admin',
            interest TEXT NOT NULL DEFAULT '',
            confirmed INTEGER NOT NULL DEFAULT 0,
            unsubscribed INTEGER NOT NULL DEFAULT 0,
            token TEXT NOT NULL,
            created_at TEXT NOT NULL,
            last_emailed_at TEXT,
            confirm_sent_at TEXT,
            converted_user_id INTEGER
        )
    """)

    # Short links a super-admin can text or post. The counters show how far
    # people get: opened the page, tapped sign up, finished signing up.
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS share_links (
            {id_column},
            code TEXT UNIQUE NOT NULL,
            make TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            year_from TEXT NOT NULL DEFAULT '',
            year_to TEXT NOT NULL DEFAULT '',
            area TEXT NOT NULL,
            created_by INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            views INTEGER NOT NULL DEFAULT 0,
            taps INTEGER NOT NULL DEFAULT 0,
            signups INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1
        )
    """)

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS outreach_log (
            {id_column},
            prospect_id INTEGER NOT NULL,
            sent_by INTEGER NOT NULL,
            make TEXT NOT NULL,
            model TEXT NOT NULL DEFAULT '',
            year_from TEXT NOT NULL DEFAULT '',
            year_to TEXT NOT NULL DEFAULT '',
            area TEXT NOT NULL,
            vehicle_count INTEGER NOT NULL,
            sent_at TEXT NOT NULL
        )
    """)

    # How many vehicles the yard's website listed at its last clean check.
    # reconcile_yard() uses it to notice when a check looks suspiciously small.
    _add_column(cursor, "yard_sync", "live_count", "INTEGER")

    # The newest vehicle each day's summary covered, so the next day's can
    # start right after it. It starts from the vehicles already here.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS summary_log (
            day TEXT PRIMARY KEY,
            sent_through INTEGER NOT NULL
        )
    """)
    cursor.execute(_q(f"""
        INSERT INTO summary_log (day, sent_through)
        SELECT ?, ({NEWEST_VEHICLE}) WHERE NOT EXISTS (SELECT 1 FROM summary_log)
        ON CONFLICT DO NOTHING
    """), (str(today() - timedelta(days=1)),))

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS search_log (
            {id_column},
            query TEXT NOT NULL,
            searched_at TEXT NOT NULL
        )
    """)

    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS login_log (
            {id_column},
            user_id INTEGER NOT NULL,
            logged_in_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS invite_codes (
            code TEXT PRIMARY KEY,
            created_at TEXT NOT NULL,
            sent_to_email TEXT,
            used_by_email TEXT,
            used_at TEXT
        )
    """)

    _add_column(cursor, "invite_codes", "sent_to_email", "TEXT")

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS password_reset_tokens (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            used_at TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # What people send from the Feedback page. A question they skipped is NULL.
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS feedback (
            {id_column},
            user_id INTEGER NOT NULL,
            sent_at TEXT NOT NULL,
            useful INTEGER,
            broke TEXT,
            confusing TEXT,
            missing TEXT,
            recommend INTEGER,
            other TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        )
    """)

    # The owner always gets super-admin access (analytics, and granting admin
    # to others). Their address is a setting on the server, never in the code.
    # The database remembers it, so an owner who already has access keeps it
    # even while the setting is blank.
    owner_email = os.getenv("OWNER_EMAIL", "").strip().lower()
    if owner_email:
        cursor.execute(_q("UPDATE users SET is_super_admin = 1 WHERE email = ? AND is_super_admin = 0"), (owner_email,))

    # Only made the first time. It starts with every email off, since there may
    # be no mailbox behind the address.
    cursor.execute(_q("SELECT id FROM users WHERE email = ?"), (MASTER_ADMIN_EMAIL,))
    if cursor.fetchone() is None:
        master_password = secrets.token_urlsafe(18)
        cursor.execute(_q("""
            INSERT INTO users (
                email, password_hash, created_at, first_name, unsubscribe_token, is_admin, is_super_admin,
                notify_daily_summary, notify_recently_found, notify_watchlist_matches
            )
            VALUES (?, ?, ?, ?, ?, 1, 1, 0, 0, 0)
        """), (
            MASTER_ADMIN_EMAIL,
            generate_password_hash(master_password),
            datetime.now(timezone.utc).isoformat(),
            "Master Admin",
            secrets.token_urlsafe(32),
        ))
        print(f"Created master admin account: {MASTER_ADMIN_EMAIL} / {master_password}")
        print("Save this password now - it won't be shown again.")

    conn.commit()
    conn.close()


def save_vehicles(yard, vehicles, date_found):
    """Save what a yard's website listed ([{"year", "make", "model", "row"},
    ...]). Returns only the ones that are new: a vehicle we already have is
    skipped, per the UNIQUE constraint."""
    conn = get_connection()
    cursor = conn.cursor()

    new = []
    for vehicle in vehicles:
        cursor.execute(_q("""
            INSERT INTO vehicles (year, make, model, row_location, yard, date_found)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
        """), (vehicle["year"], vehicle["make"], vehicle["model"], vehicle["row"], yard, date_found))
        if cursor.rowcount > 0:
            new.append(vehicle)

    conn.commit()
    conn.close()

    return new


def move_alert_marker(user_id, kind, from_id, to_id):
    """Move one person's marker. Returns False if it wasn't at from_id any
    more: a resync and a scheduled check can overlap, and only one of them
    should send the alert."""
    column = ALERT_MARKERS[kind]
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q(f"UPDATE users SET {column} = ? WHERE id = ? AND {column} = ?"), (to_id, user_id, from_id))
    moved = cursor.rowcount > 0

    conn.commit()
    conn.close()

    return moved


def get_vehicles_since(vehicle_id):
    """Everything still in the yards that was found after this vehicle:
    [{"id", "year", "make", "model", "row", "yard", "date_found"}, ...]."""
    return _get_vehicles("id > ?", vehicle_id)


def get_summary_start(day):
    """Where this day's summary (YYYY-MM-DD) picks up: the newest vehicle the
    last summary from an earlier day covered. One sent again later the same
    day starts from the same place, so it still has the morning's cars."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT sent_through FROM summary_log WHERE day < ? ORDER BY day DESC LIMIT 1"), (day,))
    row = cursor.fetchone()

    conn.close()

    return row[0] if row else 0


def log_summary(day, sent_through):
    """Remember the newest vehicle this day's summary covered."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        INSERT INTO summary_log (day, sent_through) VALUES (?, ?)
        ON CONFLICT (day) DO UPDATE SET sent_through = excluded.sent_through
        WHERE excluded.sent_through > summary_log.sent_through
    """), (day, sent_through))

    conn.commit()
    conn.close()


def _get_vehicles(where, value):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q(f"""
        SELECT id, year, make, model, row_location, yard, date_found
        FROM vehicles WHERE {where} ORDER BY make, model, year, id
    """), (value,))
    vehicles = [
        dict(zip(("id", "year", "make", "model", "row", "yard", "date_found"), row))
        for row in cursor.fetchall()
    ]

    conn.close()

    return vehicles


def reconcile_yard(yard, seen_keys, max_missed=2, min_live_fraction=0.5):
    """Compare what we have stored for a yard against what its website just
    showed, so cars that left the yard stop showing up here.

    `seen_keys` is a set of (year, make, model, row) for everything the yard's
    site listed in a complete, error-free check. A stored vehicle that was
    seen gets its miss count reset; one that wasn't gets +1. Only after it's
    missed `max_missed` complete checks in a row is it deleted, so one flaky
    page load can't wipe real inventory.

    Safety net: if this check listed fewer than `min_live_fraction` of what
    the previous clean check listed, the site probably broke or changed, so
    nothing is touched. It then expects a little less every time, so a yard
    that really did clear out is believed in a few days.

    Returns {"removed": int, "missing": int, "blocked": bool}."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT live_count FROM yard_sync WHERE yard = ?"), (yard,))
    row = cursor.fetchone()
    previous_live = row[0] if row and row[0] else None

    cursor.execute(_q(
        "SELECT id, year, make, model, row_location, missed_runs FROM vehicles WHERE yard = ?"
    ), (yard,))
    stored = cursor.fetchall()

    seen_reset, still_missing, to_remove = [], [], []
    for vehicle_id, year, make, model, row_location, missed in stored:
        if (year, make, model, row_location) in seen_keys:
            if missed:
                seen_reset.append((vehicle_id,))
        elif missed + 1 >= max_missed:
            to_remove.append(vehicle_id)
        else:
            still_missing.append((vehicle_id,))

    missing = len(to_remove) + len(still_missing)

    if previous_live and len(seen_keys) < min_live_fraction * previous_live:
        cursor.execute(_q("UPDATE yard_sync SET live_count = ? WHERE yard = ?"), (int(previous_live * 0.95), yard))
        conn.commit()
        conn.close()
        return {"removed": 0, "missing": missing, "blocked": True}

    cursor.executemany(_q("UPDATE vehicles SET missed_runs = 0 WHERE id = ?"), seen_reset)
    cursor.executemany(_q("UPDATE vehicles SET missed_runs = missed_runs + 1 WHERE id = ?"), still_missing)

    # Spotted marks point at vehicle ids, so clear those first.
    gone = [(vehicle_id,) for vehicle_id in to_remove]
    cursor.executemany(_q("DELETE FROM spotted WHERE vehicle_id = ?"), gone)
    cursor.executemany(_q("DELETE FROM vehicles WHERE id = ?"), gone)

    cursor.execute(_q("""
        INSERT INTO yard_sync (yard, last_synced_at, live_count) VALUES (?, ?, ?)
        ON CONFLICT (yard) DO UPDATE SET live_count = excluded.live_count
    """), (yard, datetime.now(timezone.utc).isoformat(), len(seen_keys)))

    conn.commit()
    conn.close()

    return {"removed": len(to_remove), "missing": missing, "blocked": False}


def create_user(email, password_hash, created_at, first_name=""):
    """Add a new user. They start with only the emails about their own
    watchlist; the rest are in Settings. Returns the new user's id, or None
    if that email is already taken (email must be unique)."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(_q(f"""
            INSERT INTO users (
                email, password_hash, created_at, first_name, unsubscribe_token,
                notify_watchlist_matches, notify_recently_found, notify_daily_summary,
                matches_sent_through, finds_sent_through
            )
            VALUES (?, ?, ?, ?, ?, 1, 0, 0, ({NEWEST_VEHICLE}), ({NEWEST_VEHICLE})) RETURNING id
        """), (email, password_hash, created_at, first_name, secrets.token_urlsafe(32)))
        user_id = cursor.fetchone()[0]
        conn.commit()
    except IntegrityError:
        conn.rollback()
        user_id = None

    conn.close()

    return user_id


# Excludes visually ambiguous characters (0/O, 1/I/L) so codes are easy
# to read and type when shared by text or out loud.
INVITE_CODE_CHARS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def generate_invite_codes(count, created_at):
    """Create `count` new unused invite codes and return the list of
    codes generated."""
    conn = get_connection()
    cursor = conn.cursor()

    codes = []
    while len(codes) < count:
        code = "".join(secrets.choice(INVITE_CODE_CHARS) for _ in range(8))
        try:
            cursor.execute(_q("INSERT INTO invite_codes (code, created_at) VALUES (?, ?)"), (code, created_at))
            codes.append(code)
        except IntegrityError:  # already taken - vanishingly unlikely
            conn.rollback()
            codes.clear()  # the rollback took the earlier ones back too

    conn.commit()
    conn.close()

    return codes


def generate_invite_code_for_email(email, created_at):
    """Create one invite code earmarked for a specific email address (so
    the admin panel can show who it was actually sent to), and return the
    code so it can be emailed to them."""
    conn = get_connection()
    cursor = conn.cursor()

    while True:
        code = "".join(secrets.choice(INVITE_CODE_CHARS) for _ in range(8))
        try:
            cursor.execute(
                _q("INSERT INTO invite_codes (code, created_at, sent_to_email) VALUES (?, ?, ?)"),
                (code, created_at, email),
            )
            break
        except IntegrityError:
            conn.rollback()
            continue  # collision - vanishingly unlikely, just try another

    conn.commit()
    conn.close()

    return code


def redeem_invite_code(code, email, used_at):
    """Mark an invite code as used by this email. Returns True if the
    code existed and hadn't been used yet, False otherwise. The
    used_by_email IS NULL check makes this safe even if two people
    somehow submit the same code at the same moment."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        UPDATE invite_codes SET used_by_email = ?, used_at = ?
        WHERE code = ? AND used_by_email IS NULL
    """), (email, used_at, code))

    redeemed = cursor.rowcount > 0

    conn.commit()
    conn.close()

    return redeemed


def get_invite_codes():
    """Return every invite code for the admin panel:
    [(code, created_at, sent_to_email, used_by_email, used_at), ...],
    newest first."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT code, created_at, sent_to_email, used_by_email, used_at
        FROM invite_codes ORDER BY created_at DESC
    """)
    codes = cursor.fetchall()

    conn.close()

    return codes


def delete_user_account(user_id, forget_email=True):
    """Permanently delete a user and everything tied to their account -
    watchlist, spotted marks, feedback, log-in history, and the account itself.
    Postgres won't delete a user while any of these rows still point at
    them, so they go first. Doesn't touch search_log, since that's never
    linked to a user in the first place.

    forget_email also takes their address out of the waitlist and off the
    invite code they used. An address that unsubscribed stays, because that's
    what keeps anyone from emailing it again."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT email FROM users WHERE id = ? AND is_super_admin = 0"), (user_id,))
    user = cursor.fetchone()
    if user:
        for table in ("watchlist", "spotted", "feedback", "login_log", "password_reset_tokens"):
            cursor.execute(_q(f"DELETE FROM {table} WHERE user_id = ?"), (user_id,))
        cursor.execute(_q("DELETE FROM users WHERE id = ?"), (user_id,))
        if forget_email:
            cursor.execute(_q("DELETE FROM prospects WHERE email = ? AND unsubscribed = 0"), user)
            cursor.execute(_q("UPDATE invite_codes SET sent_to_email = NULL WHERE sent_to_email = ?"), user)
            # Not blank: a blank here means the code hasn't been used.
            cursor.execute(_q("UPDATE invite_codes SET used_by_email = 'deleted account' WHERE used_by_email = ?"), user)

    conn.commit()
    conn.close()


def get_user_by_email(email):
    """Return (id, email, password_hash, created_at, is_admin,
    notify_daily_summary, notify_recently_found, notify_watchlist_matches,
    first_name, is_super_admin) for this email, or None if no user has
    that email."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT id, email, password_hash, created_at, is_admin,
               notify_daily_summary, notify_recently_found, notify_watchlist_matches,
               first_name, is_super_admin
        FROM users WHERE email = ?
    """), (email,))
    user = cursor.fetchone()

    conn.close()

    return user


def get_user_by_id(user_id):
    """Return (id, email, notify_daily_summary, notify_recently_found,
    notify_watchlist_matches, first_name, preferred_yards,
    summary_car_list) for this user id, or None. preferred_yards is a
    comma-separated string of yard names, or '' meaning "every yard"."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT id, email, notify_daily_summary, notify_recently_found,
               notify_watchlist_matches, first_name, preferred_yards, summary_car_list
        FROM users WHERE id = ?
    """), (user_id,))
    user = cursor.fetchone()

    conn.close()

    return user


def get_account(user_id):
    """{"is_admin", "is_super_admin", "password_hash"} as they stand right
    now, or None if the account is gone. A super-admin is always an admin."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT is_admin, is_super_admin, password_hash FROM users WHERE id = ?"), (user_id,))
    row = cursor.fetchone()

    conn.close()

    if not row:
        return None
    return {"is_admin": bool(row[0] or row[1]), "is_super_admin": bool(row[1]), "password_hash": row[2]}


def update_preferred_yards(user_id, yards):
    """Set which yards a user wants alerts about. `yards` is a list of
    yard names - an empty list means "every yard", not "no yards", so
    accidentally unchecking everything can't silently turn off alerts."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("UPDATE users SET preferred_yards = ? WHERE id = ?"), (",".join(yards), user_id))

    conn.commit()
    conn.close()


def update_notification_preferences(user_id, daily_summary, recently_found, watchlist_matches, summary_car_list):
    """Update a user's email notification preferences."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        UPDATE users
        SET notify_daily_summary = ?, notify_recently_found = ?, notify_watchlist_matches = ?, summary_car_list = ?
        WHERE id = ?
    """), (int(daily_summary), int(recently_found), int(watchlist_matches), int(summary_car_list), user_id))

    conn.commit()
    conn.close()


def update_first_name(user_id, first_name):
    """Update a user's first name."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("UPDATE users SET first_name = ? WHERE id = ?"), (first_name, user_id))

    conn.commit()
    conn.close()


def update_password_hash(user_id, password_hash):
    """Set a new password hash for a user."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("UPDATE users SET password_hash = ? WHERE id = ?"), (password_hash, user_id))

    conn.commit()
    conn.close()


def create_password_reset_token(user_id, created_at):
    """Create a new one-time password reset token for a user and return
    it, so it can be emailed to them."""
    conn = get_connection()
    cursor = conn.cursor()

    token = secrets.token_urlsafe(32)
    cursor.execute(
        _q("INSERT INTO password_reset_tokens (token, user_id, created_at) VALUES (?, ?, ?)"),
        (token, user_id, created_at),
    )

    conn.commit()
    conn.close()

    return token


def get_valid_reset_token_user(token, cutoff):
    """Return the user_id for this token if it exists, hasn't been used,
    and was created at or after `cutoff` (an ISO timestamp string) - or
    None if the token is invalid, used, or expired."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT user_id FROM password_reset_tokens
        WHERE token = ? AND used_at IS NULL AND created_at >= ?
    """), (token, cutoff))
    row = cursor.fetchone()

    conn.close()

    return row[0] if row else None


def use_reset_token(token, used_at):
    """Mark a reset token as used. Returns True if it was successfully
    claimed (existed and wasn't already used), False otherwise - safe
    even if two requests try to use the same token at once."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        UPDATE password_reset_tokens SET used_at = ?
        WHERE token = ? AND used_at IS NULL
    """), (used_at, token))

    claimed = cursor.rowcount > 0

    conn.commit()
    conn.close()

    return claimed


def get_users_for_notifications():
    """Every user's email settings, one dict each. preferred_yards is the set
    of yards they want to hear about, and an empty set means every yard.
    matches_sent_through and finds_sent_through are their alert markers."""
    conn = get_connection()
    cursor = conn.cursor()

    columns = (
        "id", "email", "notify_daily_summary", "notify_recently_found", "notify_watchlist_matches",
        "unsubscribe_token", "preferred_yards", "matches_sent_through", "finds_sent_through", "summary_car_list",
    )
    cursor.execute(f"SELECT {', '.join(columns)} FROM users ORDER BY id")
    users = [dict(zip(columns, row)) for row in cursor.fetchall()]
    for user in users:
        user["preferred_yards"] = {yard for yard in user["preferred_yards"].split(",") if yard}

    conn.close()

    return users


def log_login(user_id, logged_in_at):
    """Record a login, or the first visit of the day by someone who's still
    logged in, so the weekly digest can tell who's been using the site."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("INSERT INTO login_log (user_id, logged_in_at) VALUES (?, ?)"), (user_id, logged_in_at))

    conn.commit()
    conn.close()


def get_active_user_ids_since(cutoff):
    """Return the set of user ids who logged in or visited at or after
    `cutoff` (an ISO timestamp string)."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT DISTINCT user_id FROM login_log WHERE logged_in_at >= ?"), (cutoff,))
    user_ids = {row[0] for row in cursor.fetchall()}

    conn.close()

    return user_ids


def unsubscribe_by_token(token):
    """Turn off all email notifications for whoever owns this token.
    Returns the user's email if found, or None if the token is invalid."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT id, email FROM users WHERE unsubscribe_token = ?"), (token,))
    user = cursor.fetchone()

    if not user:
        # Not a user: maybe a waitlist / outreach contact.
        cursor.execute(_q("SELECT id, email FROM prospects WHERE token = ?"), (token,))
        prospect = cursor.fetchone()
        if prospect:
            cursor.execute(_q("UPDATE prospects SET unsubscribed = 1 WHERE id = ?"), (prospect[0],))
            conn.commit()
            conn.close()
            return prospect[1]
        conn.close()
        return None

    cursor.execute(_q("""
        UPDATE users
        SET notify_daily_summary = 0, notify_recently_found = 0, notify_watchlist_matches = 0
        WHERE id = ?
    """), (user[0],))

    conn.commit()
    conn.close()

    return user[1]


def get_all_users():
    """Return every registered user for the admin panel:
    (id, email, created_at, is_admin, is_super_admin, watchlist_item_count)."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT u.id, u.email, u.created_at, u.is_admin, u.is_super_admin, COUNT(w.id)
        FROM users u
        LEFT JOIN watchlist w ON w.user_id = u.id
        GROUP BY u.id, u.email, u.created_at, u.is_admin, u.is_super_admin
        ORDER BY u.created_at
    """)
    users = cursor.fetchall()

    conn.close()

    return users


def set_admin_status(user_id, is_admin):
    """Grant or revoke regular admin access for a user. Super-admins are
    excluded from the WHERE clause on purpose - their admin access can't
    be changed through this, even by a direct request to the route."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        _q("UPDATE users SET is_admin = ? WHERE id = ? AND is_super_admin = 0"), (int(is_admin), user_id)
    )

    conn.commit()
    conn.close()


def log_search(query, searched_at):
    """Record a search someone ran, for the admin analytics view. Doesn't
    track who searched - just what, for aggregate demand data."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("INSERT INTO search_log (query, searched_at) VALUES (?, ?)"), (query, searched_at))

    conn.commit()
    conn.close()


def get_top_searches(limit=15):
    """Return [(query, times_searched), ...], most searched first."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT UPPER(TRIM(query)) AS normalized_query, COUNT(*) AS times_searched
        FROM search_log
        GROUP BY normalized_query
        ORDER BY times_searched DESC, normalized_query
        LIMIT ?
    """), (limit,))
    results = cursor.fetchall()

    conn.close()

    return results


def _watchlist_demand_groups():
    """Group every watchlist entry by (make, model). Returns
    {(make, model): {"count": int, "year_from": str, "year_to": str}} -
    year_from/year_to summarize the range being asked for across everyone
    watching that make/model, blank meaning at least one watcher left
    that end open (wants "any" on that side)."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT make, model, year_from, year_to FROM watchlist")
    rows = cursor.fetchall()

    conn.close()

    groups = {}
    for make, model, year_from, year_to in rows:
        group = groups.setdefault((make, model), {"count": 0, "froms": [], "tos": []})
        group["count"] += 1
        group["froms"].append(year_from)
        group["tos"].append(year_to)

    def combined_bound(values, pick):
        return "" if "" in values else pick(values)

    return {
        key: {
            "count": g["count"],
            "year_from": combined_bound(g["froms"], min),
            "year_to": combined_bound(g["tos"], max),
        }
        for key, g in groups.items()
    }


def get_top_watchlist_demand(limit=15):
    """Return [(make, model, watcher_count, year_from, year_to), ...],
    most-watchlisted make/model combos first. Blank model means "any
    model of this make"."""
    groups = _watchlist_demand_groups()

    results = [
        (make, model, g["count"], g["year_from"], g["year_to"])
        for (make, model), g in groups.items()
    ]
    results.sort(key=lambda r: r[2], reverse=True)

    return results[:limit]


def get_unmet_watchlist_demand(limit=15):
    """Like get_top_watchlist_demand, but only make/model combos with zero
    matching vehicles currently in inventory - what to go buy at auction."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT DISTINCT UPPER(make), UPPER(model) FROM vehicles")
    in_stock = set(cursor.fetchall())
    cursor.execute("SELECT DISTINCT UPPER(make) FROM vehicles")
    makes_in_stock = {row[0] for row in cursor.fetchall()}

    conn.close()

    groups = _watchlist_demand_groups()

    unmet = []
    for (make, model), g in groups.items():
        has_match = (
            (make.upper(), model.upper()) in in_stock if model
            else make.upper() in makes_in_stock
        )
        if not has_match:
            unmet.append((make, model, g["count"], g["year_from"], g["year_to"]))
    unmet.sort(key=lambda r: r[2], reverse=True)

    return unmet[:limit]


def get_unmet_searches(limit=15, candidates=50):
    """Top searches that currently return zero inventory matches - people
    keep looking for it and nobody has it, that's unmet demand. Checks the
    top `candidates` searches and returns the first `limit` with no
    matches, most-searched first."""
    unmet = []
    for query, times_searched in get_top_searches(candidates):
        if not search_vehicles(query, limit=1):
            unmet.append((query, times_searched))
        if len(unmet) >= limit:
            break
    return unmet


def add_watchlist_item(user_id, make, model, created_at, year_from="", year_to=""):
    """Add a make (and optionally a model and year range) to a user's
    watchlist. Leaving model blank watches every model of that make;
    leaving year_from/year_to blank means no limit on that end of the
    range. Returns True if added, False if that make/model was already
    on their watchlist."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(_q("""
            INSERT INTO watchlist (user_id, make, model, year_from, year_to, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """), (user_id, make, model, year_from, year_to, created_at))
        conn.commit()
        added = True
    except IntegrityError:
        conn.rollback()
        added = False

    conn.close()

    return added


def remove_watchlist_item(watchlist_id, user_id):
    """Delete a watchlist item, only if it belongs to this user."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("DELETE FROM watchlist WHERE id = ? AND user_id = ?"), (watchlist_id, user_id))

    conn.commit()
    conn.close()


def update_watchlist_item(watchlist_id, user_id, model, year_from, year_to):
    """Change the model and year range of one of a user's watchlist items
    (the make stays the same). Returns "updated", "duplicate" if they
    already watch that make/model in another item, or "missing"."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(_q("""
            UPDATE watchlist SET model = ?, year_from = ?, year_to = ?
            WHERE id = ? AND user_id = ?
        """), (model, year_from, year_to, watchlist_id, user_id))
        result = "updated" if cursor.rowcount else "missing"
        conn.commit()
    except IntegrityError:
        conn.rollback()
        result = "duplicate"

    conn.close()

    return result


def get_watchlist(user_id):
    """Return [(id, make, model, year_from, year_to), ...] for everything
    this user is watching."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT id, make, model, year_from, year_to FROM watchlist
        WHERE user_id = ? ORDER BY make, model
    """), (user_id,))
    items = cursor.fetchall()

    conn.close()

    return items


def get_matches_grouped(user_id):
    """Return [(make, model, year_from, year_to, [matching_vehicle_rows]), ...]
    - one group per watchlist item, so matches for different makes/models
    don't get mixed together in one list."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT make, model, year_from, year_to FROM watchlist
        WHERE user_id = ? ORDER BY make, model
    """), (user_id,))
    items = cursor.fetchall()

    groups = []
    for make, model, year_from, year_to in items:
        cursor.execute(_q("""
            SELECT DISTINCT year, make, model, row_location, yard, date_found
            FROM vehicles
            WHERE UPPER(make) = UPPER(?)
            AND (? = '' OR UPPER(model) = UPPER(?))
            AND (? = '' OR year >= ?)
            AND (? = '' OR year <= ?)
            ORDER BY date_found DESC, year DESC, model, yard, row_location
        """), (make, model, model, year_from, year_from, year_to, year_to))
        matches = cursor.fetchall()
        groups.append((make, model, year_from, year_to, matches))

    conn.close()

    return groups


def get_distinct_models_for_make(make):
    """Return every model we've actually seen in inventory for this make, sorted."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT DISTINCT model FROM vehicles WHERE UPPER(make) = UPPER(?) ORDER BY model
    """), (make,))
    models = [row[0] for row in cursor.fetchall()]

    conn.close()

    return models


def get_distinct_years():
    """Return every year we've seen across all inventory, sorted."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT DISTINCT year FROM vehicles WHERE year <> '' ORDER BY year")
    years = [row[0] for row in cursor.fetchall()]

    conn.close()

    return years


def get_recent_vehicles(limit=20):
    """Return the most recently found vehicles across every yard, newest first."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT year, make, model, row_location, yard, date_found
        FROM vehicles
        ORDER BY id DESC
        LIMIT ?
    """), (limit,))
    vehicles = cursor.fetchall()

    conn.close()

    return vehicles


# What people call some makes, and how the yards list them. Both squashed.
MAKE_NICKNAMES = {
    "CHEVY": "CHEVROLET",
    "VW": "VOLKSWAGEN",
    "VOLKS": "VOLKSWAGEN",
    "MERCEDES": "MERCEDESBENZ",
    "BENZ": "MERCEDESBENZ",
    "MB": "MERCEDESBENZ",
    "BEEMER": "BMW",
    "BIMMER": "BMW",
    "CADDY": "CADILLAC",
    "INFINITY": "INFINITI",
    "OLDS": "OLDSMOBILE",
}
# Words in a search that say nothing about the car: "2004 Outback in Nampa".
FILLER_WORDS = {"AND", "AT", "FOR", "IN", "THE"}


def squash(text):
    """Uppercase and drop everything but letters and digits, so "CR-V",
    "crv" and "Cr-v" all become "CRV"."""
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def _squashed(column):
    """squash() in SQL, for the punctuation that shows up in car names."""
    column = f"UPPER({column})"
    for character in "- &./":
        column = f"REPLACE({column}, '{character}', '')"
    return column


def read_search(query):
    """What a search is asking for: (first year, last year, row, words).
    One year reaches a year either side, since yard parts commonly fit
    nearby model years. "2003-2007" is taken as written, and "04 Outback"
    means 2004."""
    text = f" {query.upper().replace('–', '-')} "
    first = last = row = ""

    def take(pattern):
        nonlocal text
        match = re.search(pattern, text)
        if match:
            text = text.replace(match[0], " ", 1)
        return match

    if match := take(r"\bROW[ #]*(\w*\d\w*)"):
        row = match[1]
    if match := take(r"\b((?:19|20)\d\d) *(?:-|TO) *((?:19|20)\d\d)\b"):
        first, last = sorted(match.groups())
    # A year, not just any four digits: a Silverado 1500 isn't from 1500.
    elif match := take(r"\b(?:19|20)\d\d\b"):
        first = last = match[0]
    elif match := take(r"['‘’](\d\d)\b|^ *(\d\d)(?= +[^ ])"):
        short = int(match[1] or match[2])
        first = last = str(short + (2000 if short <= datetime.now().year % 100 + 1 else 1900))

    text = re.sub(r"\b([A-Z])[ -]+(\d{1,4})\b", r"\1\2", text)  # "F 150" is one name
    words = [word for word in map(squash, text.split()) if word and word not in FILLER_WORDS]
    return first, last, row, [MAKE_NICKNAMES.get(word, word) for word in words]


def search_vehicles(query, limit=100):
    """Search by free text: "2002 Subaru Forester", "chevy silverado 1500",
    "f150 nampa", "row 12". Every word has to appear in the make, model, or
    yard, or be the row. Punctuation doesn't count, so "crv" finds a CR-V.
    The year that was asked for comes first, then its neighbors, newest
    first within each."""
    first, last, row, words = read_search(query)
    if not (first or row or words):
        return []

    conditions, params = [], []
    if first:
        near = 1 if first == last else 0
        conditions.append("year BETWEEN ? AND ?")
        params += [str(int(first) - near), str(int(last) + near)]
    if row:
        conditions.append("UPPER(row_location) = ?")
        params.append(row)
    for word in words:
        conditions.append(f"""(
            {_squashed("make")} LIKE ? OR {_squashed("model")} LIKE ? OR {_squashed("yard")} LIKE ?
            OR UPPER(row_location) = ?
        )""")
        # Without its S, "Outbacks" still finds an Outback.
        like_term = f"%{word[:-1] if len(word) > 3 and word.endswith('S') else word}%"
        params += [like_term, like_term, like_term, word]

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q(f"""
        SELECT year, make, model, row_location, yard, date_found
        FROM vehicles
        WHERE {' AND '.join(conditions)}
        ORDER BY CASE WHEN year BETWEEN ? AND ? THEN 0 ELSE 1 END, date_found DESC, id DESC
        LIMIT ?
    """), (*params, first, last, limit))
    vehicles = cursor.fetchall()

    conn.close()

    return vehicles


def get_inventory_counts_by_yard():
    """Return [(yard, vehicle_count), ...] for everything currently saved."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT yard, COUNT(*) FROM vehicles GROUP BY yard")
    counts = cursor.fetchall()

    conn.close()

    return counts


def get_recent_vehicles_for_yard(yard, limit=3):
    """Return the newest [(year, make, model, row_location, date_found), ...]
    for one yard."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT year, make, model, row_location, date_found
        FROM vehicles
        WHERE yard = ?
        ORDER BY date_found DESC, id DESC
        LIMIT ?
    """), (yard, limit))
    vehicles = cursor.fetchall()

    conn.close()

    return vehicles


def get_distinct_yards():
    """Return every yard name we've seen, sorted, for the Explore yard picker."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT DISTINCT yard FROM vehicles ORDER BY yard")
    yards = [row[0] for row in cursor.fetchall()]

    conn.close()

    return yards


def update_yard_sync(yard, synced_at):
    """Record that a yard was just checked, regardless of whether any
    new vehicles were found there."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        INSERT INTO yard_sync (yard, last_synced_at) VALUES (?, ?)
        ON CONFLICT (yard) DO UPDATE SET last_synced_at = excluded.last_synced_at
    """), (yard, synced_at))

    conn.commit()
    conn.close()


def get_yard_sync_times():
    """Return {yard: last_synced_at} for every yard we've ever checked."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT yard, last_synced_at FROM yard_sync")
    times = dict(cursor.fetchall())

    conn.close()

    return times


def add_prospect(email, source, now, confirmed=False, interest=""):
    """Add someone to the prospects list. Returns (prospect, created):
    `prospect` is {"id", "email", "token", "confirmed", "unsubscribed"},
    `created` is True if this address is new. An address that already
    exists is never un-unsubscribed. A super-admin vouching for an address
    (confirmed=True) upgrades it to confirmed."""
    email = email.strip().lower()
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT id, token, confirmed, unsubscribed FROM prospects WHERE email = ?"), (email,))
    row = cursor.fetchone()
    created = row is None

    if created:
        token = secrets.token_urlsafe(32)
        cursor.execute(_q("""
            INSERT INTO prospects (email, source, interest, confirmed, token, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """), (email, source, interest, 1 if confirmed else 0, token, now))
        conn.commit()
        cursor.execute(_q("SELECT id, token, confirmed, unsubscribed FROM prospects WHERE email = ?"), (email,))
        row = cursor.fetchone()
    elif confirmed and not row[2]:
        cursor.execute(_q("UPDATE prospects SET confirmed = 1 WHERE id = ?"), (row[0],))
        conn.commit()
        row = (row[0], row[1], 1, row[3])

    conn.close()

    return {"id": row[0], "email": email, "token": row[1], "confirmed": bool(row[2]), "unsubscribed": bool(row[3])}, created


def get_prospect_by_id(prospect_id):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("SELECT id, email, token, confirmed, unsubscribed FROM prospects WHERE id = ?"), (prospect_id,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return {"id": row[0], "email": row[1], "token": row[2], "confirmed": bool(row[3]), "unsubscribed": bool(row[4])}


def confirm_prospect(token):
    """Mark a waitlist signup as confirmed (they clicked the link in the
    confirmation email). Returns their email, or None for a bad token."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("SELECT id, email FROM prospects WHERE token = ?"), (token,))
    row = cursor.fetchone()
    if row:
        cursor.execute(_q("UPDATE prospects SET confirmed = 1, unsubscribed = 0 WHERE id = ?"), (row[0],))
        conn.commit()
    conn.close()
    return row[1] if row else None


def mark_prospect_emailed(prospect_id, now):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("UPDATE prospects SET last_emailed_at = ? WHERE id = ?"), (now, prospect_id))
    conn.commit()
    conn.close()


def mark_prospect_converted(email, user_id):
    """Record that a prospect went on to create an account."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("UPDATE prospects SET converted_user_id = ? WHERE email = ?"), (user_id, email.strip().lower()))
    conn.commit()
    conn.close()


def get_prospects(limit=200):
    """[(id, email, source, interest, confirmed, unsubscribed, created_at,
    last_emailed_at, converted_user_id), ...], newest first."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("""
        SELECT id, email, source, interest, confirmed, unsubscribed, created_at, last_emailed_at, converted_user_id
        FROM prospects ORDER BY id DESC LIMIT ?
    """), (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_waitlist_recipients():
    """Confirmed, still-subscribed waitlist signups who haven't made an
    account: [(id, email, token), ...]."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, email, token FROM prospects
        WHERE confirmed = 1 AND unsubscribed = 0 AND converted_user_id IS NULL
        ORDER BY id
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_prospect_status(email):
    """{"unsubscribed", "last_emailed_at", "confirm_sent_at"} for this
    address, or None if it isn't a prospect yet."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("SELECT unsubscribed, last_emailed_at, confirm_sent_at FROM prospects WHERE email = ?"), (email.strip().lower(),))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return {"unsubscribed": bool(row[0]), "last_emailed_at": row[1], "confirm_sent_at": row[2]}


def mark_confirmation_sent(prospect_id, now):
    """Record that a waitlist confirmation email went out (tracked apart
    from outreach emails so it doesn't count as having contacted them)."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("UPDATE prospects SET confirm_sent_at = ? WHERE id = ?"), (now, prospect_id))
    conn.commit()
    conn.close()


def log_outreach(prospect_id, sent_by, make, model, year_from, year_to, area, vehicle_count, sent_at):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("""
        INSERT INTO outreach_log (prospect_id, sent_by, make, model, year_from, year_to, area, vehicle_count, sent_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """), (prospect_id, sent_by, make, model, year_from, year_to, area, vehicle_count, sent_at))
    conn.commit()
    conn.close()


def get_recent_outreach(limit=15):
    """One row per send batch: [(sent_at, make, model, year_from, year_to,
    area, vehicle_count, recipients), ...], newest first."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("""
        SELECT MAX(sent_at), make, model, year_from, year_to, area, MAX(vehicle_count), COUNT(*)
        FROM outreach_log
        GROUP BY substr(sent_at, 1, 16), sent_by, make, model, year_from, year_to, area
        ORDER BY MAX(sent_at) DESC
        LIMIT ?
    """), (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


# Leaves out look-alike characters (0/O, 1/l/I) so a link can be typed by hand.
_SHARE_CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


def create_share_link(make, model, year_from, year_to, area, created_by, now):
    """Return the code for a share link to this car and area, reusing the
    one already switched on if there is one."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT code FROM share_links
        WHERE make = ? AND model = ? AND year_from = ? AND year_to = ? AND area = ? AND active = 1
    """), (make, model, year_from, year_to, area))
    row = cursor.fetchone()

    if row:
        code = row[0]
    else:
        code = "".join(secrets.choice(_SHARE_CODE_ALPHABET) for _ in range(7))
        cursor.execute(_q("""
            INSERT INTO share_links (code, make, model, year_from, year_to, area, created_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """), (code, make, model, year_from, year_to, area, created_by, now))
        conn.commit()

    conn.close()
    return code


def get_share_link(code):
    """The active share link with this code, or None."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("""
        SELECT code, make, model, year_from, year_to, area FROM share_links
        WHERE code = ? AND active = 1
    """), (code,))
    row = cursor.fetchone()
    conn.close()
    if not row:
        return None
    return dict(zip(("code", "make", "model", "year_from", "year_to", "area"), row))


def bump_share_link(code, counter):
    """Add one to a link's "views", "taps", or "signups"."""
    if counter not in ("views", "taps", "signups"):
        raise ValueError(counter)
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q(f"UPDATE share_links SET {counter} = {counter} + 1 WHERE code = ?"), (code,))
    conn.commit()
    conn.close()


def get_share_links(limit=50):
    """Active links, newest first: [(code, make, model, year_from, year_to,
    area, views, taps, signups), ...]."""
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("""
        SELECT code, make, model, year_from, year_to, area, views, taps, signups
        FROM share_links WHERE active = 1 ORDER BY id DESC LIMIT ?
    """), (limit,))
    rows = cursor.fetchall()
    conn.close()
    return rows


def deactivate_share_link(code):
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute(_q("UPDATE share_links SET active = 0 WHERE code = ?"), (code,))
    conn.commit()
    conn.close()


_EXPLORE_FILTER_SQL = """
    (? = '' OR v.yard = ?)
    AND (? = '' OR UPPER(v.make) = UPPER(?))
    AND (? = '' OR UPPER(v.model) = UPPER(?))
    AND (? = '' OR v.year >= ?)
    AND (? = '' OR v.year <= ?)
"""

# True when the vehicle matches something on this user's watchlist.
_WATCHED_SQL = """EXISTS (
    SELECT 1 FROM watchlist w
    WHERE w.user_id = ?
    AND UPPER(w.make) = UPPER(v.make)
    AND (w.model = '' OR UPPER(w.model) = UPPER(v.model))
    AND (w.year_from = '' OR v.year >= w.year_from)
    AND (w.year_to = '' OR v.year <= w.year_to)
)"""

# Rows are saved as text, so sort by length first: 9 comes before 10.
_ROW_ORDER = "LENGTH(v.row_location), v.row_location"
EXPLORE_SORTS = {
    "newest": "v.date_found DESC, v.id DESC",
    "row": f"v.yard, {_ROW_ORDER}, v.make, v.model, v.year, v.id",
    "year": "v.year DESC, v.make, v.model, v.id",
    "oldest": "v.year, v.make, v.model, v.id",
    "make": "v.make, v.model, v.year DESC, v.id",
}


def _explore_filter_params(yard, make, model, year_from, year_to):
    return (yard, yard, make, make, model, model, year_from, year_from, year_to, year_to)


def get_explore_vehicles(user_id, spotted_cutoff, yard="", make="", model="", year_from="", year_to="",
                          limit=200, offset=0, sort="newest", watched=False):
    """Return one page of vehicles matching the Explore filters, along
    with whether this user has marked each one as spotted (within the
    last 60 days) and whether it matches their watchlist:
    [(vehicle_id, year, make, model, row_location, yard, date_found, spotted_at, is_watched), ...].
    sort is one of EXPLORE_SORTS; watched=True keeps only watchlist matches."""
    order = EXPLORE_SORTS.get(sort, EXPLORE_SORTS["newest"])
    watched_filter = f"AND {_WATCHED_SQL}" if watched else ""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q(f"""
        SELECT v.id, v.year, v.make, v.model, v.row_location, v.yard, v.date_found,
               s.spotted_at,
               CASE WHEN {_WATCHED_SQL} THEN 1 ELSE 0 END
        FROM vehicles v
        LEFT JOIN spotted s
            ON s.vehicle_id = v.id AND s.user_id = ? AND s.spotted_at >= ?
        WHERE {_EXPLORE_FILTER_SQL} {watched_filter}
        ORDER BY {order}
        LIMIT ? OFFSET ?
    """), (
        user_id, user_id, spotted_cutoff,
        *_explore_filter_params(yard, make, model, year_from, year_to),
        *((user_id,) if watched else ()),
        limit, offset,
    ))
    vehicles = cursor.fetchall()

    conn.close()

    return vehicles


def get_explore_vehicle_count(yard="", make="", model="", year_from="", year_to="", watched_by=None):
    """Return how many vehicles match the Explore filters in total,
    for the "Showing X-Y of Z" count and pagination. watched_by is a
    user id: only count vehicles on that user's watchlist."""
    watched_filter = f"AND {_WATCHED_SQL}" if watched_by else ""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q(f"""
        SELECT COUNT(*)
        FROM vehicles v
        WHERE {_EXPLORE_FILTER_SQL} {watched_filter}
    """), (
        *_explore_filter_params(yard, make, model, year_from, year_to),
        *((watched_by,) if watched_by else ()),
    ))
    count = cursor.fetchone()[0]

    conn.close()

    return count


def count_models(make="", model="", year_from="", year_to="", yards=()):
    """[(make, model, how many), ...] for the vehicles that fit, in just
    these yards or, with none given, in all of them."""
    in_yards = f"AND v.yard IN ({', '.join('?' for _ in yards)})" if yards else ""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q(f"""
        SELECT UPPER(v.make), UPPER(v.model), COUNT(*)
        FROM vehicles v
        WHERE {_EXPLORE_FILTER_SQL} {in_yards}
        GROUP BY UPPER(v.make), UPPER(v.model)
    """), (*_explore_filter_params("", make, model, year_from, year_to), *yards))
    counts = cursor.fetchall()

    conn.close()

    return counts


def get_make_counts():
    """Return [(make, vehicle_count), ...], biggest first."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT UPPER(make), COUNT(*) FROM vehicles GROUP BY UPPER(make) ORDER BY COUNT(*) DESC, UPPER(make)")
    counts = cursor.fetchall()

    conn.close()

    return counts


def get_model_year_counts(make):
    """Return [(model, year, vehicle_count), ...] for one make."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT UPPER(model), year, COUNT(*) FROM vehicles
        WHERE UPPER(make) = UPPER(?)
        GROUP BY UPPER(model), year ORDER BY UPPER(model), year
    """), (make,))
    counts = cursor.fetchall()

    conn.close()

    return counts


def get_sample_vehicles(limit):
    """Return a random handful of what's in the yards:
    [(year, make, model, how many of that make and model there are), ...]."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT year, UPPER(make), UPPER(model),
               COUNT(*) OVER (PARTITION BY UPPER(make), UPPER(model))
        FROM vehicles WHERE year <> '' AND model <> ''
        ORDER BY RANDOM() LIMIT ?
    """), (limit,))
    vehicles = cursor.fetchall()

    conn.close()

    return vehicles


def set_spotted(user_id, vehicle_id, spotted_at):
    """Mark a vehicle as spotted, or un-mark it when spotted_at is None.
    Doing it twice changes nothing, so a phone with a bad signal can keep
    trying. Returns False if the vehicle has left the yard."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("SELECT 1 FROM vehicles WHERE id = ?"), (vehicle_id,))
    in_yard = cursor.fetchone() is not None

    if in_yard and spotted_at:
        cursor.execute(_q("""
            INSERT INTO spotted (user_id, vehicle_id, spotted_at) VALUES (?, ?, ?)
            ON CONFLICT (user_id, vehicle_id) DO UPDATE SET spotted_at = excluded.spotted_at
        """), (user_id, vehicle_id, spotted_at))
    elif in_yard:
        cursor.execute(_q("DELETE FROM spotted WHERE user_id = ? AND vehicle_id = ?"), (user_id, vehicle_id))

    conn.commit()
    conn.close()

    return in_yard


def save_feedback(user_id, sent_at, day_ago, useful, broke, confusing, missing, recommend, other):
    """Save what someone sent from the Feedback page. Returns how many they've
    sent since day_ago, counting this one."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        INSERT INTO feedback (user_id, sent_at, useful, broke, confusing, missing, recommend, other)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """), (user_id, sent_at, useful, broke, confusing, missing, recommend, other))
    cursor.execute(_q("SELECT COUNT(*) FROM feedback WHERE user_id = ? AND sent_at > ?"), (user_id, day_ago))
    sent_today = cursor.fetchone()[0]

    conn.commit()
    conn.close()

    return sent_today


def get_feedback(limit=200):
    """Return the latest feedback, newest first, with who sent it, when they
    joined, and how many cars they're watching for:
    [(email, joined, watch_count, sent_at, useful, broke, confusing, missing, recommend, other), ...]."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("""
        SELECT u.email, u.created_at, (SELECT COUNT(*) FROM watchlist w WHERE w.user_id = u.id), f.sent_at,
               f.useful, f.broke, f.confusing, f.missing, f.recommend, f.other
        FROM feedback f
        JOIN users u ON u.id = f.user_id
        ORDER BY f.id DESC
        LIMIT ?
    """), (limit,))
    rows = cursor.fetchall()

    conn.close()
    return rows


def delete_expired_spotted(cutoff):
    """Clear out spotted marks older than the cutoff (60 days), so the
    table doesn't grow forever and old marks stop showing as checked."""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(_q("DELETE FROM spotted WHERE spotted_at < ?"), (cutoff,))

    conn.commit()
    conn.close()
