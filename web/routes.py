import csv
import hashlib
import hmac
import io
import os
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (
    Blueprint, Response, abort, current_app, flash, jsonify, redirect, render_template, request, send_from_directory, session, url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database.database import (
    EXPLORE_SORTS,
    SPOTTED_EXPIRY_DAYS,
    add_prospect,
    add_watchlist_item,
    bump_share_link,
    confirm_prospect,
    create_share_link,
    deactivate_share_link,
    create_password_reset_token,
    create_user,
    delete_user_account,
    generate_invite_code_for_email,
    generate_invite_codes,
    get_account,
    get_all_users,
    get_invite_codes,
    get_distinct_models_for_make,
    get_distinct_yards,
    get_distinct_years,
    get_explore_vehicle_count,
    get_explore_vehicles,
    get_feedback,
    get_inventory_counts_by_yard,
    get_make_counts,
    get_matches_grouped,
    get_model_year_counts,
    get_prospect_by_id,
    get_prospect_status,
    get_prospects,
    get_recent_outreach,
    get_share_link,
    get_share_links,
    get_recent_vehicles,
    get_recent_vehicles_for_yard,
    get_sample_vehicles,
    get_user_by_email,
    get_user_by_id,
    get_top_searches,
    get_top_watchlist_demand,
    get_unmet_searches,
    get_unmet_watchlist_demand,
    get_valid_reset_token_user,
    get_waitlist_recipients,
    get_watchlist,
    get_yard_sync_times,
    count_models,
    log_login,
    log_outreach,
    mark_prospect_converted,
    mark_confirmation_sent,
    mark_prospect_emailed,
    log_search,
    redeem_invite_code,
    remove_watchlist_item,
    save_feedback,
    search_vehicles,
    set_admin_status,
    set_spotted,
    unsubscribe_by_token,
    update_first_name,
    update_notification_preferences,
    update_password_hash,
    update_preferred_yards,
    update_watchlist_item,
    use_reset_token,
)
from car_shapes import car_shape, shapes_text
from local_time import local_day, today
from notifications.emails import (
    render_feedback_html,
    render_invite_email_html,
    render_outreach_html,
    render_password_reset_html,
    render_waitlist_confirm_html,
)
from notifications.notifier import ALERT_EMAIL_TO, WEBSITE_URL, send_email, try_email, unsubscribe_link
from web import presenters
from web.outreach import (
    AREAS,
    MAX_RECIPIENTS_PER_SEND,
    RECONTACT_DAYS,
    describe_search,
    make_join_token,
    parse_emails,
    read_join_token,
    watch_label,
)
from scraper.jalopy import ALL_MAKES as JALOPY_MAKES
from scraper.trusty_pap import ALL_MAKES as TRUSTY_MAKES
from scrape_job import get_yard_names, send_daily_summary
from web.resync import get_resync_status, start_resync
from web.summary import get_summary_status, start_summary
from web.turnstile import TURNSTILE_SITE_KEY, verify_turnstile

routes = Blueprint("routes", __name__)

# The beta is public: anyone can sign up, and invite codes are optional
# (they still get tracked, so you can see who came from an invite). Set
# REQUIRE_INVITE_CODE=1 in the environment to go back to invite-only.
REQUIRE_INVITE_CODE = os.getenv("REQUIRE_INVITE_CODE", "").lower() in ("1", "true", "yes")


@routes.app_context_processor
def inject_invite_setting():
    return {"invite_required": REQUIRE_INVITE_CODE}


CAR_FIELDS = ("make", "model", "year_from", "year_to")


@routes.app_context_processor
def inject_signup_context():
    """When someone picked a car before signing up (on the home page, a
    shared link, or an outreach email), the sign-up and log-in pages show
    that car and fill in the email if we know it."""
    context = {"prefill_email": session.get("prefill_email", "")}
    watch = session.get("pending_watch")
    if watch and request.endpoint in ("routes.register", "routes.login"):
        car = {key: watch[key] for key in CAR_FIELDS}
        found = count_models(**car)
        count = sum(row[2] for row in found)
        context["pending_watch"] = {
            "count": count, "shapes": shapes_text(found), "cars": presenters.cars_found(count, **car),
            "text": presenters.watch_text(**car), "key": presenters.picture_key(**car),
        }
    return context


def read_car(values):
    """The car picked in a form or link, tidied up. Years the wrong way
    around get swapped, since "2007 to 2003" can only mean one thing."""
    car = {
        "make": values.get("make", "").strip().upper()[:60],
        "model": values.get("model", "").strip().upper()[:60],
        "year_from": values.get("year_from", "").strip(),
        "year_to": values.get("year_to", "").strip(),
    }
    for key in ("year_from", "year_to"):
        if not re.fullmatch(r"\d{4}", car[key]):
            car[key] = ""
    if car["year_from"] and car["year_to"] and car["year_from"] > car["year_to"]:
        car["year_from"], car["year_to"] = car["year_to"], car["year_from"]
    return car


def apply_pending_watch(user_id):
    """Add the car someone picked before signing up or logging in to their
    watchlist. Returns it as text, or None if there was nothing pending."""
    watch = session.pop("pending_watch", None)
    session.pop("prefill_email", None)
    if not watch:
        return None
    car = [watch[key] for key in CAR_FIELDS]
    add_watchlist_item(user_id, car[0], car[1], datetime.now(timezone.utc).isoformat(), car[2], car[3])
    return presenters.watch_text(*car)


def start_session(user):
    """Log this user in on this browser."""
    session.permanent = True
    session["user_id"] = user[0]
    session["user_email"] = user[1]
    session["is_admin"] = bool(user[4])
    session["first_name"] = user[8]
    session["is_super_admin"] = bool(user[9])
    session["password_mark"] = password_mark(user[2])
    session.pop("last_visit", None)
    note_visit()


def password_mark(password_hash):
    """Changes whenever the password does, and says nothing about it."""
    return hmac.new(current_app.secret_key.encode(), password_hash.encode(), hashlib.sha256).hexdigest()[:20]


def note_visit():
    """Log the first visit of each day, since a log-in lasts a month. The
    weekly email uses it to tell who's been around."""
    if session.get("last_visit") != str(today()):
        session["last_visit"] = str(today())
        log_login(session["user_id"], datetime.now(timezone.utc).isoformat())


# These are the same for everyone and get cached along the way, so they must
# never touch the session: its cookie would be cached with them.
PUBLIC_ENDPOINTS = {"static", "routes.api_counts", "routes.api_cars"}


@routes.before_app_request
def check_session():
    """A log-in lasts a month, and a lot can change in a month. Before each
    page, make sure the account still exists, its password is still the one
    this browser logged in with, and its admin access is what it is now."""
    if request.endpoint in PUBLIC_ENDPOINTS or "user_id" not in session:
        return
    account = get_account(session["user_id"])
    mark = password_mark(account["password_hash"]) if account else None
    # Log-ins from before the mark existed get theirs now.
    if not account or session.setdefault("password_mark", mark) != mark:
        session.clear()
        return
    for key in ("is_admin", "is_super_admin"):
        if session.get(key) != account[key]:
            session[key] = account[key]
    note_visit()

# Every make either yard's website lets you search for, combined.
ALL_MAKES = sorted(set(JALOPY_MAKES) | set(TRUSTY_MAKES))


def spotted_cutoff():
    return (datetime.now(timezone.utc) - timedelta(days=SPOTTED_EXPIRY_DAYS)).isoformat()


def ask_to_log_in():
    """Send someone to log in, and remember the page they wanted so they
    land there afterwards."""
    if "GET" in request.url_rule.methods and not request.path.startswith("/api/"):
        # A download would leave them sitting on the log-in page.
        session["after_login"] = request.full_path.rstrip("?").replace("/explore/export", "/explore", 1)
    return redirect(url_for("routes.login"))


def login_required(view):
    """Redirect to the login page if no one is logged in."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return ask_to_log_in()
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    """Redirect non-admins back to the dashboard."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return ask_to_log_in()
        if not session.get("is_admin"):
            flash("You don't have access to that page.", "error")
            return redirect(url_for("routes.dashboard"))
        return view(*args, **kwargs)
    return wrapped


def super_admin_required(view):
    """Redirect non-super-admins back to the dashboard. Super-admins get
    the analytics view and the ability to grant/revoke admin access."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return ask_to_log_in()
        if not session.get("is_super_admin"):
            flash("You don't have access to that page.", "error")
            return redirect(url_for("routes.dashboard"))
        return view(*args, **kwargs)
    return wrapped


# The home page and the car counts are public, so their queries are kept in
# memory for a little while instead of running for every visitor.
_cache = {}


def cached(key, seconds, load):
    now = time.monotonic()
    if key not in _cache or now - _cache[key][0] > seconds:
        _cache[key] = (now, load())
    return _cache[key][1]


# The public home page shows each yard by city only (no yard brand names).
# "key" ties a yard to its pin on the map; Caldwell has two yards.
LANDING_YARD_PREFIX = "Jalopy Jungle "
LANDING_EXTRA_YARDS = {"Trusty Pick-A-Part": ("Caldwell (Trusty)", "caldwell-2")}


def get_landing_yards():
    """[{key, city, count, checked, recent: [{name, make, model, shape, row, found}, ...]}, ...]
    for the home page's map."""
    sync_times = get_yard_sync_times()
    yards = []
    for yard, count in sorted(get_inventory_counts_by_yard()):
        if yard.startswith(LANDING_YARD_PREFIX):
            city = yard[len(LANDING_YARD_PREFIX):]
            key = city.lower().replace(" ", "-")
        elif yard in LANDING_EXTRA_YARDS:
            city, key = LANDING_EXTRA_YARDS[yard]
        else:
            continue
        recent = [
            {
                "name": f"{year} {presenters.car_name(make, model)}", "make": make.upper(), "model": model.upper(),
                "shape": car_shape(make, model), "row": row, "found": presenters.day_found(date_found),
            }
            for year, make, model, row, date_found in get_recent_vehicles_for_yard(yard, 3)
        ]
        yards.append({"key": key, "city": city, "count": count, "checked": sync_times.get(yard), "recent": recent})
    return yards


@routes.app_template_global()
def yard_cars():
    """The cars to draw in the yard picture, one for every vehicle in
    inventory, counted by shape."""
    return cached("shapes", 60, lambda: shapes_text(count_models()))


@routes.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("routes.dashboard"))

    yards = cached("yards", 60, get_landing_yards)
    return render_template(
        "landing.html",
        total_vehicles=sum(yard["count"] for yard in yards),
        yard_count=len(yards),
        yards=yards,
        last_checked=max((yard["checked"] for yard in yards if yard["checked"]), default=None),
        make_counts=cached("makes", 300, get_make_counts),
        makes=ALL_MAKES,
        years=cached("years", 300, get_distinct_years),
    )


@routes.route("/api/counts/<make>")
def api_counts(make):
    """{model: {shape, years: {year: how many}}} for one make: the "49 in the
    yards right now" next to each car picker. It's public, so it's counts
    only. Which yard and row they're in stays behind sign-up."""
    make = make.upper()
    if make not in ALL_MAKES:
        return jsonify({}), 404

    def load():
        models = {}
        for model, year, count in get_model_year_counts(make):
            models.setdefault(model, {"shape": car_shape(make, model), "years": {}})["years"][year] = count
        return models

    response = jsonify(cached(f"counts {make}", 300, load))
    response.headers["Cache-Control"] = "public, max-age=300"
    return response


@routes.route("/api/cars")
def api_cars():
    """[[year, make, model, how many like it, shape], ...] for a random thousand of
    the cars, so each one in the home page's picture can say what it is. Like
    api_counts, it's public and never says which yard or row."""
    response = jsonify(cached("cars", 300, lambda: [
        [*car, car_shape(car[1], car[2])] for car in get_sample_vehicles(1000) if car[1] in ALL_MAKES
    ]))
    response.headers["Cache-Control"] = "public, max-age=300"
    return response


@routes.route("/start")
def start():
    """Where the home page's car picker goes: remember the car, then sign up
    (or add it right away for someone who's already logged in)."""
    car = read_car(request.args)
    if car["make"] in ALL_MAKES:
        session["pending_watch"] = car
        if "user_id" in session:
            flash(f"Watching for {apply_pending_watch(session['user_id'])}.", "success")

    return redirect(url_for("routes.dashboard" if "user_id" in session else "routes.register"))


# The password boxes say this too: see password_field in _macros.html.
MIN_PASSWORD_LENGTH = 8
PASSWORD_TOO_SHORT = f"Your password needs at least {MIN_PASSWORD_LENGTH} characters."


@routes.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        if not verify_turnstile(request.form.get("cf-turnstile-response"), request.remote_addr):
            flash("Please complete the security check and try again.", "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        email = request.form["email"].strip().lower()
        password = request.form["password"]
        first_name = request.form.get("first_name", "").strip()
        invite_code = request.form.get("invite_code", "").strip().upper()

        if not email or not password:
            flash("Email and password are required.", "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        if len(password) < MIN_PASSWORD_LENGTH:
            flash(PASSWORD_TOO_SHORT, "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        if "agree_to_terms" not in request.form:
            flash("You need to agree to the Terms of Service and Privacy Policy to sign up.", "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        if REQUIRE_INVITE_CODE and not invite_code:
            flash("An invite code is required to sign up during the beta.", "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        password_hash = generate_password_hash(password)
        user_id = create_user(email, password_hash, datetime.now(timezone.utc).isoformat(), first_name)

        if not user_id:
            flash("An account with that email already exists. Log in instead?", "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        if invite_code and not redeem_invite_code(invite_code, email, datetime.now(timezone.utc).isoformat()):
            delete_user_account(user_id, forget_email=False)  # still on the waitlist, if they were
            message = "That invite code isn't valid or has already been used."
            if not REQUIRE_INVITE_CODE:
                message += " Clear the box to sign up without one."
            flash(message, "error")
            return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        mark_prospect_converted(email, user_id)
        share_code = (session.get("pending_watch") or {}).get("share_code")
        if share_code:
            bump_share_link(share_code, "signups")
        watch_added = apply_pending_watch(user_id)
        start_session(get_user_by_email(email))
        if ALERT_EMAIL_TO:
            try_email(
                ALERT_EMAIL_TO, "New YardWatch signup",
                f"{email} just signed up" + (f" ({first_name})" if first_name else "")
                + (f", using invite code {invite_code}." if invite_code else " from the public beta, no invite code."),
                include_link_footer=False,
            )

        if watch_added:
            flash(f"You're in. We're watching for {watch_added}.", "success")
        else:
            flash("You're in. Tell us the first car to watch for.", "success")
        return redirect(url_for("routes.dashboard"))

    if "user_id" in session:
        return redirect(url_for("routes.dashboard"))
    return render_template("register.html", turnstile_site_key=TURNSTILE_SITE_KEY)


@routes.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        if not verify_turnstile(request.form.get("cf-turnstile-response"), request.remote_addr):
            flash("Please complete the security check and try again.", "error")
            return render_template("login.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        email = request.form["email"].strip().lower()
        password = request.form["password"]

        user = get_user_by_email(email)

        if user is None or not check_password_hash(user[2], password):
            flash("Incorrect email or password.", "error")
            return render_template("login.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        start_session(user)
        wanted_page = session.pop("after_login", None)
        watch_added = apply_pending_watch(user[0])
        if watch_added:
            flash(f"Watching for {watch_added}.", "success")
            return redirect(url_for("routes.dashboard"))
        return redirect(wanted_page or url_for("routes.dashboard"))

    if "user_id" in session:
        return redirect(url_for("routes.dashboard"))
    return render_template("login.html", turnstile_site_key=TURNSTILE_SITE_KEY)


RESET_TOKEN_LIFETIME = timedelta(hours=1)


@routes.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if request.method == "POST":
        if not verify_turnstile(request.form.get("cf-turnstile-response"), request.remote_addr):
            flash("Please complete the security check and try again.", "error")
            return render_template("forgot_password.html", turnstile_site_key=TURNSTILE_SITE_KEY)

        email = request.form.get("email", "").strip().lower()
        user = get_user_by_email(email)

        if user:
            token = create_password_reset_token(user[0], datetime.now(timezone.utc).isoformat())
            reset_url = f"{WEBSITE_URL}/reset-password/{token}"
            body = (
                "Someone (hopefully you) asked to reset the password on your YardWatch account.\n\n"
                f"Reset it here: {reset_url}\n\n"
                "This link works once and expires in an hour. If you didn't request this, you can "
                "safely ignore this email - your password won't change unless you use the link above."
            )
            try_email(
                email, "Reset your YardWatch password", body,
                include_link_footer=False, html_body=render_password_reset_html(reset_url),
            )

        # Same message whether or not the email matched an account, so this
        # can't be used to check which emails are registered.
        flash("If that email is registered, we've sent a link to reset your password.", "success")
        return redirect(url_for("routes.login"))

    return render_template("forgot_password.html", turnstile_site_key=TURNSTILE_SITE_KEY)


@routes.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    cutoff = (datetime.now(timezone.utc) - RESET_TOKEN_LIFETIME).isoformat()
    user_id = get_valid_reset_token_user(token, cutoff)

    if request.method == "POST":
        if not user_id:
            flash("That reset link is invalid or has expired.", "error")
            return render_template("reset_password.html", valid=False)

        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if len(password) < MIN_PASSWORD_LENGTH or password != confirm_password:
            flash(PASSWORD_TOO_SHORT if password == confirm_password else "Those passwords don't match.", "error")
            return render_template("reset_password.html", valid=True)

        if not use_reset_token(token, datetime.now(timezone.utc).isoformat()):
            flash("That reset link was already used.", "error")
            return render_template("reset_password.html", valid=False)

        update_password_hash(user_id, generate_password_hash(password))
        flash("Password updated. Log in with the new one.", "success")
        return redirect(url_for("routes.login"))

    return render_template("reset_password.html", valid=bool(user_id))


@routes.route("/logout")
def logout():
    session.clear()
    flash("You're logged out. We'll keep checking the yards.", "success")
    return redirect(url_for("routes.login"))


@routes.route("/terms")
def terms():
    return render_template("terms.html")


@routes.route("/eula")
def eula():
    return render_template("eula.html")


@routes.route("/feedback", methods=["GET", "POST"])
@login_required
def feedback():
    email = get_user_by_id(session["user_id"])[1]
    if request.method == "POST":
        answers = presenters.read_feedback(request.form)
        lines = presenters.feedback_lines(answers)
        if lines:
            now = datetime.now(timezone.utc)
            sent_today = save_feedback(session["user_id"], now.isoformat(), (now - timedelta(days=1)).isoformat(), **answers)
            # They're all on the admin page. This keeps one person from filling the owner's inbox.
            if ALERT_EMAIL_TO and sent_today <= 5:
                try_email(
                    ALERT_EMAIL_TO, f"YardWatch feedback from {email}",
                    "\n\n".join(f"{label}:\n{answer}" for label, answer in lines) + "\n\nReply to this email to write back to them.",
                    include_link_footer=False, html_body=render_feedback_html(email, lines), reply_to=email,
                )
            return redirect(url_for("routes.feedback", sent=1))
        flash("Answer at least one question, then send it.", "error")
    return render_template("feedback.html", questions=presenters.FEEDBACK_QUESTIONS, email=email, sent="sent" in request.args)


@routes.route("/privacy")
def privacy():
    return render_template("privacy.html")


@routes.route("/unsubscribe/<token>", methods=["GET", "POST"])
def unsubscribe(token):
    """One click from an email, no login required - turns off every
    email type for whoever owns this token. Gmail's own Unsubscribe button
    sends a POST."""
    email = unsubscribe_by_token(token)
    return render_template("unsubscribe.html", email=email)


@routes.route("/dashboard")
@login_required
def dashboard():
    user_id = session["user_id"]
    user = get_user_by_id(user_id)

    watches = presenters.build_watches(get_watchlist(user_id), get_matches_grouped(user_id))
    matches = presenters.unique_matches(watches)
    counts_by_yard = get_inventory_counts_by_yard()

    search_query = request.args.get("q", "").strip()[:100]
    search_results = None
    if search_query:
        search_results = presenters.flag_mine(
            [presenters.find(*row) for row in search_vehicles(search_query)], watches,
        )
        log_search(search_query, datetime.now(timezone.utc).isoformat())

    return render_template(
        "dashboard.html",
        first_name=session.get("first_name"),
        watches=watches,
        matches=matches,
        match_shapes=shapes_text((match["make"], match["model"], 1) for match in matches),
        new_matches=[match for match in matches if match["is_new"]],
        yards=presenters.build_yards(counts_by_yard, get_yard_sync_times(), matches),
        total_vehicles=sum(count for _, count in counts_by_yard),
        recent=presenters.flag_mine([presenters.find(*row) for row in get_recent_vehicles(12)], watches),
        makes=ALL_MAKES,
        years=get_distinct_years(),
        search_query=search_query,
        search_results=search_results,
        removed_watch=session.pop("removed_watch", None),
        match_emails_on=bool(user[4]),
        alert_yards=user[6].split(",") if user[6] else [],
    )


@routes.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    user_id = session["user_id"]

    if request.method == "POST":
        first_name = request.form.get("first_name", "").strip()
        update_first_name(user_id, first_name)
        session["first_name"] = first_name

        update_notification_preferences(
            user_id,
            daily_summary="notify_daily_summary" in request.form,
            recently_found="notify_recently_found" in request.form,
            watchlist_matches="notify_watchlist_matches" in request.form,
            summary_car_list="summary_car_list" in request.form,
        )
        update_preferred_yards(user_id, request.form.getlist("preferred_yards"))
        if request.headers.get("Accept") == "application/json":  # saved as they go, without leaving the page
            return jsonify({"saved": True})
        flash("Settings saved.", "success")
        return redirect(url_for("routes.settings"))

    user = get_user_by_id(user_id)
    preferred_yards = user[6].split(",") if user[6] else []
    return render_template(
        "settings.html",
        email=session.get("user_email"),
        first_name=user[5],
        notify_daily_summary=bool(user[2]),
        notify_recently_found=bool(user[3]),
        notify_watchlist_matches=bool(user[4]),
        summary_car_list=bool(user[7]),
        all_yards=get_distinct_yards(),
        preferred_yards=preferred_yards,
    )


@routes.route("/settings/change-password", methods=["POST"])
@login_required
def change_password():
    user = get_user_by_email(session["user_email"])
    current_password = request.form.get("current_password", "")
    new_password = request.form.get("new_password", "")
    confirm_new_password = request.form.get("confirm_new_password", "")

    if not check_password_hash(user[2], current_password):
        flash("Current password is incorrect.", "error")
    elif new_password != confirm_new_password:
        flash("The new passwords don't match.", "error")
    elif len(new_password) < MIN_PASSWORD_LENGTH:
        flash(PASSWORD_TOO_SHORT, "error")
    else:
        password_hash = generate_password_hash(new_password)
        update_password_hash(user[0], password_hash)
        session["password_mark"] = password_mark(password_hash)
        flash("Password updated. Any other device you were logged in on will ask for the new one.", "success")

    return redirect(url_for("routes.settings"))


@routes.route("/account/delete", methods=["POST"])
@login_required
def account_delete():
    if session.get("is_super_admin"):
        flash("Admin accounts can't be deleted this way. Email yardwatchadmin@gmail.com.", "error")
        return redirect(url_for("routes.settings"))

    delete_user_account(session["user_id"])
    session.clear()
    flash("Your account and all its data have been deleted.", "success")
    return redirect(url_for("routes.login"))


EXPLORE_PAGE_SIZE = 50


def load_explore_page(user_id):
    """Read the Explore filters, sort, and page number from the URL and
    fetch that page of vehicles. Shared by the Explore page and its CSV
    export, so the export is always exactly the page on screen."""
    filters = {"yard": request.args.get("yard", ""), **read_car(request.args)}
    watched = request.args.get("watched") == "1"
    sort = request.args.get("sort", "")
    sort = sort if sort in EXPLORE_SORTS else "newest"

    total_count = get_explore_vehicle_count(**filters, watched_by=user_id if watched else None)
    total_pages = max((total_count + EXPLORE_PAGE_SIZE - 1) // EXPLORE_PAGE_SIZE, 1)
    page = min(max(request.args.get("page", 1, type=int), 1), total_pages)
    offset = (page - 1) * EXPLORE_PAGE_SIZE

    vehicles = get_explore_vehicles(
        user_id, spotted_cutoff(), **filters, limit=EXPLORE_PAGE_SIZE, offset=offset, sort=sort, watched=watched,
    )
    return {
        "filters": filters, "watched": watched, "sort": sort, "page": page, "total_pages": total_pages,
        "total_count": total_count, "range_start": offset + 1 if total_count else 0,
        "range_end": min(offset + EXPLORE_PAGE_SIZE, total_count), "vehicles": vehicles,
    }


@routes.route("/explore")
@login_required
def explore():
    made = time.time()
    results = load_explore_page(session["user_id"])
    filters = results["filters"]
    finds = []
    for vehicle_id, year, make, model, row, yard, date_found, spotted_at, is_watched in results.pop("vehicles"):
        finds.append({
            **presenters.find(year, make, model, row, yard, date_found),
            "id": vehicle_id, "spotted": bool(spotted_at), "mine": bool(is_watched),
        })

    watchlist = get_watchlist(session["user_id"])
    # Everything that has to stay in the URL when one thing changes.
    active = {
        "watched": "1" if results["watched"] else "", **filters,
        "sort": results["sort"] if results["sort"] != "newest" else "",
    }
    return render_template(
        "explore.html",
        **results,
        made=made,
        finds=finds,
        active=active,
        chips=presenters.filter_chips(active),
        pages=presenters.page_numbers(results["page"], results["total_pages"]),
        yards=get_distinct_yards(),
        makes=ALL_MAKES,
        models=get_distinct_models_for_make(filters["make"]) if filters["make"] else [],
        years=get_distinct_years(),
        has_watches=bool(watchlist),
        can_watch=bool(filters["make"]) and (filters["make"], filters["model"]) not in {watch[1:3] for watch in watchlist},
    )


def csv_safe(value):
    """Stop a scraped value like "=SUM(...)" from being run as a formula when
    the CSV is opened in Excel or Sheets."""
    text = str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


@routes.route("/explore/export")
@login_required
def explore_export():
    """Download the vehicles on the current Explore page as a CSV, with blank
    To Pull and Notes columns ready for a pull list."""
    results = load_explore_page(session["user_id"])

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["To Pull", "Year", "Make", "Model", "Row", "Yard", "Date Found", "Spotted", "Notes"])
    for vehicle_id, year, make, model, row_location, yard, date_found, spotted_at, is_watched in results["vehicles"]:
        writer.writerow([
            "", csv_safe(year), csv_safe(make), csv_safe(model), csv_safe(row_location), csv_safe(yard),
            date_found, "Yes" if spotted_at else "", "",
        ])

    filename = f"yardwatch-explore-page-{results['page']}-{datetime.now(timezone.utc).strftime('%Y-%m-%d')}.csv"
    return Response(
        "\ufeff" + out.getvalue(),  # BOM so Excel reads it as UTF-8
        mimetype="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def get_walk_cars():
    """Every car in the yards that's on the reader's watchlist, and when they
    checked it off."""
    return [
        {
            **presenters.find(year, make, model, row, yard, date_found), "id": vehicle_id,
            "spotted_at": spotted_at, "spotted_on": local_day(spotted_at) if spotted_at else "",
        }
        for vehicle_id, year, make, model, row, yard, date_found, spotted_at, _ in get_explore_vehicles(
            session["user_id"], spotted_cutoff(), limit=10_000, watched=True,
        )
    ]


@routes.route("/walk")
@login_required
def walk_yards():
    """Pick the yard you're headed to."""
    cars = get_walk_cars()
    yards = presenters.build_yards(get_inventory_counts_by_yard(), get_yard_sync_times(), cars)
    for yard in yards:
        yard["seen"] = sum(car["yard"] == yard["name"] and bool(car["spotted_at"]) for car in cars)
    return render_template("walk_yards.html", yards=yards, has_watches=bool(get_watchlist(session["user_id"])))


@routes.route("/walk/<slug>")
@login_required
def walk(slug):
    """One yard's walk list: the reader's cars in row order, each with a box
    to check off."""
    made = time.time()
    yard = next((yard for yard in get_distinct_yards() if presenters.yard_slug(yard) == slug), None)
    if not yard:
        abort(404)
    cars = get_walk_cars()
    here = [car for car in cars if car["yard"] == yard]
    stops, watches = presenters.build_walk(here, get_watchlist(session["user_id"]))
    left = Counter(car["yard"] for car in cars if not car["spotted_at"])
    return render_template(
        "walk.html", yard=yard, stops=stops, watches=watches, total=len(here), seen=len(here) - left.pop(yard, 0),
        next_row=next((stop["row"] or "?" for stop in stops for car in stop["cars"] if not car["spotted_at"]), None),
        others=left.most_common(), synced_at=get_yard_sync_times().get(yard), made=made,
    )


@routes.route("/walk/sw.js")
def walk_worker():
    """The script that keeps walk lists on the phone, so they open with no
    signal. It has to live at this address to look after these pages."""
    response = send_from_directory(os.path.join(current_app.static_folder, "site"), "walk-sw.js", mimetype="text/javascript")
    response.headers.update({"Cache-Control": "no-cache", "Service-Worker-Allowed": "/walk"})
    return response


@routes.route("/spotted/<int(max=2147483647):vehicle_id>", methods=["POST"])
@login_required
def spotted(vehicle_id):
    """Check a car off (on=1), or take the check back. The phone keeps asking
    until this gets through, so asking twice has to be fine."""
    on = bool(request.form.get("on"))
    now = datetime.now(timezone.utc)
    if not set_spotted(session["user_id"], vehicle_id, now.isoformat() if on else None):
        return jsonify({"gone": True}), 404
    return jsonify({"spotted": on, "at": now.timestamp()})


@routes.route("/admin")
@admin_required
def admin():
    users = get_all_users()
    counts_by_yard = get_inventory_counts_by_yard()
    viewer_is_super_admin = session.get("is_super_admin", False)

    context = {
        "users": users,
        "joined_this_week": sum(presenters.within_days(user[2], 7) for user in users),
        "watch_total": sum(user[5] for user in users),
        "yards": presenters.build_yards(counts_by_yard, get_yard_sync_times()),
        "most_in_a_yard": max((count for _, count in counts_by_yard), default=0),
        "total_vehicles": sum(count for _, count in counts_by_yard),
        "viewer_is_super_admin": viewer_is_super_admin,
    }

    if viewer_is_super_admin:
        resync_running, resync_started_at, resync_started_by, resync_scope = get_resync_status()
        context.update(
            resync_running=resync_running,
            resync_started_at=resync_started_at,
            resync_started_by=resync_started_by,
            resync_scope=resync_scope,
            resync_yard_names=get_yard_names(),
            summary=get_summary_status(),
            summary_to_me=session.pop("summary_to_me", None),
            top_searches=presenters.search_rows(get_top_searches()),
            top_watchlist_demand=presenters.demand_rows(get_top_watchlist_demand()),
            unmet_searches=presenters.search_rows(get_unmet_searches()),
            unmet_watchlist_demand=presenters.demand_rows(get_unmet_watchlist_demand()),
            invite_codes=get_invite_codes(),
        )
        context["feedback"], context["feedback_averages"] = presenters.build_feedback(get_feedback())

    return render_template("admin.html", **context)


@routes.route("/admin/set-admin/<int:user_id>", methods=["POST"])
@super_admin_required
def admin_set_admin(user_id):
    make_admin = request.form.get("make_admin") == "1"
    set_admin_status(user_id, make_admin)
    user = get_user_by_id(user_id)
    if user:
        flash(f"{user[1]} {'is an admin now' if make_admin else 'is no longer an admin'}.", "success")
    return redirect(url_for("routes.admin"))


@routes.route("/admin/resync", methods=["POST"])
@super_admin_required
def admin_resync():
    admin_email = session["user_email"]
    yard_name = request.form.get("yard", "").strip()

    if yard_name and yard_name not in get_yard_names():
        flash("That isn't a yard we check.", "error")
        return redirect(url_for("routes.admin"))

    if start_resync(admin_email, yard_name or None):
        scope = yard_name or "every yard"
        how_long = "a few minutes" if yard_name else "10 minutes or more"
        flash(f"Resync of {scope} started. It takes {how_long}. We'll email a report to {admin_email} when it's done.", "success")
    else:
        flash("A resync is already running. You'll get the report by email when it finishes.", "info")
    return redirect(url_for("routes.admin"))


@routes.route("/admin/summary", methods=["POST"])
@super_admin_required
def admin_summary():
    """Send today's daily summary right now, to whoever asked or to everyone
    who has it on. The box on the admin page says how it went."""
    if request.form.get("to") == "everyone":
        start_summary(last_seen=request.form.get("last", ""))
    else:
        sent, _ = send_daily_summary(only=session["user_id"])
        session["summary_to_me"] = "sent" if sent else "failed"
    return redirect(url_for("routes.admin", _anchor="summary"))


@routes.route("/admin/generate-codes", methods=["POST"])
@super_admin_required
def admin_generate_codes():
    count = request.form.get("count", type=int) or 0
    count = max(min(count, 100), 1)
    generate_invite_codes(count, datetime.now(timezone.utc).isoformat())
    flash(f"Made {presenters.count_of(count, 'invite code')}.", "success")
    return redirect(url_for("routes.admin") + "#codes")


@routes.route("/admin/invite", methods=["POST"])
@super_admin_required
def admin_invite():
    email = request.form.get("email", "").strip().lower()
    if not email:
        flash("Enter an email to send an invite.", "error")
        return redirect(url_for("routes.admin"))

    code = generate_invite_code_for_email(email, datetime.now(timezone.utc).isoformat())
    body = (
        "You've been invited to an exclusive beta test of YardWatch - it checks Idaho "
        "junkyard inventory several times a day and emails you the moment a car you're "
        "after shows up, so you don't have to keep checking yourself.\n\n"
        f"Your invite code: {code}\n\n"
        f"Sign up here: {WEBSITE_URL}/register\n"
        "Paste that code in when you register.\n\n"
        "Thanks for being part of the beta - your feedback matters more than almost "
        "anything else right now. Good, bad, or just confusing, I want to hear it.\n\n"
        "- Carson, Founder"
    )
    if try_email(
        email, "You're invited to the YardWatch beta", body,
        include_link_footer=False, html_body=render_invite_email_html(code),
    ):
        flash(f"Invite sent to {email}.", "success")
    else:
        flash(f"The email to {email} didn't go out. Their code is {code}, so you can send it yourself.", "error")
    return redirect(url_for("routes.admin"))


@routes.route("/api/models/<make>")
@login_required
def api_models(make):
    """Models we've seen in inventory for this make, used to fill in the
    model dropdown after a make is picked."""
    return jsonify(get_distinct_models_for_make(make))


@routes.route("/watchlist/add", methods=["POST"])
@login_required
def watchlist_add():
    car = read_car(request.form)
    if not car["make"]:
        flash("Pick a make first.", "error")
        return redirect(url_for("routes.dashboard"))

    added = add_watchlist_item(
        session["user_id"], car["make"], car["model"], datetime.now(timezone.utc).isoformat(),
        car["year_from"], car["year_to"],
    )
    name = presenters.watch_text(**car)
    if added:
        count = get_explore_vehicle_count(**car)
        in_yards = f"{count:,} in the yards right now." if count else "None in the yards yet, so we'll keep looking."
        flash(f"Watching for {name}. {in_yards}", "success")
    else:
        flash(f"You're already watching for {presenters.watch_text(car['make'], car['model'])}. Edit that watch to change its years.", "error")

    return redirect(url_for("routes.dashboard"))


@routes.route("/watchlist/edit/<int:item_id>", methods=["POST"])
@login_required
def watchlist_edit(item_id):
    """Change the years (and model) on a car already on the watchlist."""
    car = read_car(request.form)
    result = update_watchlist_item(item_id, session["user_id"], car["model"], car["year_from"], car["year_to"])
    if result == "duplicate":
        flash("You're already watching that model. Edit or remove the other one instead.", "error")
    elif result == "updated":
        flash("Watch updated.", "success")

    return redirect(url_for("routes.dashboard"))


@routes.route("/watchlist/remove/<int:item_id>", methods=["POST"])
@login_required
def watchlist_remove(item_id):
    """Stop watching for a car, and remember it once so the next page can
    offer Undo."""
    for watch in get_watchlist(session["user_id"]):
        if watch[0] == item_id:
            session["removed_watch"] = dict(zip(CAR_FIELDS, watch[1:]))
    remove_watchlist_item(item_id, session["user_id"])
    return redirect(url_for("routes.dashboard"))


@routes.route("/join/<token>")
def join(token):
    """Where the sign-up button in an outreach email lands: remembers the
    car (and the person's email) for the sign-up page, then sends them
    there."""
    watch = read_join_token(current_app.secret_key, token)
    if not watch:
        flash("That sign-up link has expired, but you can still join below.", "error")
        return redirect(url_for("routes.register"))

    session["pending_watch"] = {key: watch[key] for key in ("make", "model", "year_from", "year_to")}
    prospect = get_prospect_by_id(watch["prospect_id"]) if watch["prospect_id"] else None
    if prospect:
        session["prefill_email"] = prospect["email"]

    if "user_id" in session:
        flash(f"Watching for {apply_pending_watch(session['user_id'])}.", "success")
        return redirect(url_for("routes.dashboard"))

    if prospect and get_user_by_email(prospect["email"]):
        flash("You already have an account. Log in and we'll add that car to your watchlist.", "info")
        return redirect(url_for("routes.login"))

    return redirect(url_for("routes.register"))


@routes.route("/waitlist", methods=["GET", "POST"])
def waitlist():
    """Landing-page waitlist for people who aren't ready to make an account.
    Double opt-in: nothing else is sent until they click the link in the
    confirmation email."""
    if request.method == "POST":
        if not verify_turnstile(request.form.get("cf-turnstile-response"), request.remote_addr):
            flash("Please complete the security check and try again.", "error")
            return render_template("waitlist.html", state="form", turnstile_site_key=TURNSTILE_SITE_KEY)

        emails, _ = parse_emails(request.form.get("email", ""))
        if len(emails) != 1:
            flash("Enter one valid email address.", "error")
            return render_template("waitlist.html", state="form", turnstile_site_key=TURNSTILE_SITE_KEY)

        now = datetime.now(timezone.utc)
        interest = request.form.get("interest", "").strip()[:200]
        prospect, created = add_prospect(emails[0], "landing", now.isoformat(), confirmed=False, interest=interest)

        # Don't let the form be used to spam one address with confirmations.
        status = get_prospect_status(emails[0])
        recently_sent = False
        if status and status["confirm_sent_at"]:
            recently_sent = datetime.fromisoformat(status["confirm_sent_at"]) > now - timedelta(hours=1)

        if (not prospect["confirmed"] or prospect["unsubscribed"]) and not recently_sent:
            confirm_url = f"{WEBSITE_URL}/waitlist/confirm/{prospect['token']}"
            if not try_email(
                prospect["email"], "Confirm your email for YardWatch",
                f"Confirm your email to join the YardWatch list: {confirm_url}\n\nIf this wasn't you, ignore this email.",
                include_link_footer=False, html_body=render_waitlist_confirm_html(confirm_url),
            ):
                flash("We couldn't send the confirmation email just now. Try again in a few minutes.", "error")
                return render_template("waitlist.html", state="form", turnstile_site_key=TURNSTILE_SITE_KEY)
            mark_confirmation_sent(prospect["id"], now.isoformat())

        # Same answer whether or not the address was new, so this can't be
        # used to find out who's on the list.
        return render_template("waitlist.html", state="sent")

    return render_template("waitlist.html", state="form", turnstile_site_key=TURNSTILE_SITE_KEY)


@routes.route("/waitlist/confirm/<token>")
def waitlist_confirm(token):
    email = confirm_prospect(token)
    return render_template("waitlist.html", state="confirmed" if email else "invalid")


MAILING_ADDRESS = os.getenv("MAILING_ADDRESS", "").strip()


def _plan_signature(plan):
    """Ties a Send click to exactly what was previewed (same car, area, and
    recipients), signed so it can't be forged from another site."""
    data = "|".join([
        plan["make"], plan["model"], plan["year_from"], plan["year_to"], plan["area"],
        ",".join(sorted(r["email"] for r in plan["recipients"])),
    ])
    return hmac.new(current_app.secret_key.encode(), data.encode(), hashlib.sha256).hexdigest()


def read_car_search(form):
    """The car and area picked on the outreach form, plus any problems."""
    search = {**read_car(form), "area": form.get("area", "treasure_valley")}
    errors = []
    if not search["make"]:
        errors.append("Pick a make.")
    if search["area"] not in AREAS:
        errors.append("Pick an area.")
    return search, errors


def share_message(search):
    """Today's wording for a share link, based on what's in the yards right
    now (so an old link never claims cars that have since left)."""
    area_label, yards = AREAS[search["area"]]
    car = (search["make"], search["model"], search["year_from"], search["year_to"])
    found = count_models(*car, yards=yards)
    count = sum(row[2] for row in found)

    if count == 0:
        name = watch_label(*car)
        headline = f"Watching {area_label} yards for your {name}"
        summary = f"There's no {name} in {area_label} yards right now. Sign up and we'll email you when one shows up."
        return {"count": 0, "shapes": "", "headline": headline, "summary": summary, "button": "Sign up and get the email"}

    described = describe_search(*car, count)
    verb = "is" if count == 1 else "are"
    where = "where it is" if count == 1 else "where they are"
    return {
        "count": count,
        "shapes": shapes_text(found),
        "headline": f"{described} in {area_label} yards",
        # For the page, which gives the years a line of their own.
        "title": f"{describe_search(search['make'], search['model'], '', '', count)} in {area_label} yards",
        "summary": f"There {verb} {described} in {area_label} yards right now.",
        "button": f"Sign up and see {where}",
    }


def build_outreach_plan(form):
    """Work out what an outreach send would do, without sending anything:
    how many matching cars there are, who would get the email, and who gets
    skipped and why."""
    search, errors = read_car_search(form)
    plan = {
        **search,
        "emails_raw": form.get("emails", ""),
        "include_waitlist": bool(form.get("include_waitlist")),
        "errors": errors, "recipients": [], "skipped": [], "invalid": [], "overflow": 0,
        "count": 0, "ready": False,
    }
    if plan["errors"]:
        return plan

    area_label, yards = AREAS[plan["area"]]
    plan["area_label"] = area_label
    plan["cars"] = count_models(plan["make"], plan["model"], plan["year_from"], plan["year_to"], yards=yards)
    plan["count"] = sum(row[2] for row in plan["cars"])
    described = describe_search(plan["make"], plan["model"], plan["year_from"], plan["year_to"], plan["count"])
    verb = "is" if plan["count"] == 1 else "are"
    plan["subject"] = f"{described} {verb} in {area_label} yards"
    # Without the years, which the summary right below it gives.
    plan["headline"] = f"{describe_search(plan['make'], plan['model'], '', '', plan['count'])} in {area_label} yards"
    plan["summary"] = f"There {verb} {described} in {area_label} yards right now."

    if plan["count"] == 0:
        plan["errors"].append("There are no matching cars in those yards right now, so there's nothing to tell anyone.")

    plan["car_ok"] = not plan["errors"]

    typed, plan["invalid"] = parse_emails(plan["emails_raw"])
    candidates = list(typed)
    if plan["include_waitlist"]:
        candidates += [email for _, email, _ in get_waitlist_recipients() if email not in set(typed)]

    cutoff = datetime.now(timezone.utc) - timedelta(days=RECONTACT_DAYS)
    for email in candidates:
        status = get_prospect_status(email)
        if get_user_by_email(email):
            plan["skipped"].append((email, "already has an account"))
        elif status and status["unsubscribed"]:
            plan["skipped"].append((email, "unsubscribed"))
        elif status and status["last_emailed_at"] and datetime.fromisoformat(status["last_emailed_at"]) > cutoff:
            plan["skipped"].append((email, f"emailed in the last {RECONTACT_DAYS} days"))
        else:
            plan["recipients"].append({"email": email, "from_waitlist": email not in typed})

    if len(plan["recipients"]) > MAX_RECIPIENTS_PER_SEND:
        plan["overflow"] = len(plan["recipients"]) - MAX_RECIPIENTS_PER_SEND
        plan["recipients"] = plan["recipients"][:MAX_RECIPIENTS_PER_SEND]

    if not plan["recipients"] and not plan["errors"]:
        plan["errors"].append("There's no one to send this to. Add email addresses or include the waitlist.")

    plan["ready"] = not plan["errors"]
    plan["signature"] = _plan_signature(plan)
    return plan


def _outreach_email_parts(plan, join_url, unsubscribe_url, test=False):
    address = MAILING_ADDRESS or "[mailing address not set]"
    text = (
        f"{plan['summary']}\n\n"
        "Sign up free and we'll put it on your watchlist, show you the yard and row for each one, "
        "and email you the moment another one shows up.\n\n"
        f"Sign up and see where they are: {join_url}\n\n"
        f"You are getting this because you showed interest in cars at Idaho junkyards. Sent by YardWatch, {address}"
    )
    html = render_outreach_html(plan["headline"], plan["summary"], join_url, address, lit=plan["cars"], test=test)
    return text, html


@routes.route("/admin/outreach", methods=["GET", "POST"])
@super_admin_required
def admin_outreach():
    plan = None
    preview_html = None
    action = request.form.get("action", "") if request.method == "POST" else ""
    new_link = None

    if action == "link":
        # A link needs only a car and an area, no email addresses. It works
        # even with no matches today: the page then offers to watch for one.
        search, errors = read_car_search(request.form)
        if errors:
            plan = {**search, "errors": errors, "emails_raw": request.form.get("emails", ""),
                    "include_waitlist": False, "recipients": [], "skipped": [], "invalid": [],
                    "overflow": 0, "ready": False}
        else:
            code = create_share_link(
                search["make"], search["model"], search["year_from"], search["year_to"], search["area"],
                session["user_id"], datetime.now(timezone.utc).isoformat(),
            )
            url = f"{WEBSITE_URL}/s/{code}"
            message = share_message(search)
            new_link = {"url": url, "count": message["count"], "text": f"{message['summary']} {url}"}
            plan = {**search, "errors": [], "emails_raw": request.form.get("emails", ""),
                    "include_waitlist": False, "recipients": [], "skipped": [], "invalid": [],
                    "overflow": 0, "ready": False, "link_only": True}
    elif action:
        plan = build_outreach_plan(request.form)
        needs_address = action == "send"
        if needs_address and not MAILING_ADDRESS:
            plan["errors"].append(
                "Set the MAILING_ADDRESS environment variable first. Marketing emails are legally required to include a real postal address."
            )
            plan["ready"] = False

        if action == "test" and plan.get("car_ok"):
            # A test goes only to the admin, uses a join link with no prospect, and isn't logged.
            token = make_join_token(current_app.secret_key, 0, plan["make"], plan["model"], plan["year_from"], plan["year_to"])
            join_url = f"{WEBSITE_URL}/join/{token}"
            text, html = _outreach_email_parts(plan, join_url, None, test=True)
            try:
                send_email(session["user_email"], "[TEST] " + plan["subject"], text, include_link_footer=False, html_body=html)
                flash(f"Test email sent to {session['user_email']}.", "success")
            except Exception as e:
                flash(f"The test email failed to send: {e}", "error")
            if not plan["recipients"]:
                plan["errors"] = []  # a test doesn't need anyone to send to

        if action == "send":
            if not hmac.compare_digest(request.form.get("signature", ""), plan.get("signature", "x")):
                plan["errors"].append("Something changed after you previewed. Preview again, then send.")
                plan["ready"] = False
            if plan["ready"]:
                sent, failed = 0, []
                now = datetime.now(timezone.utc).isoformat()
                for recipient in plan["recipients"]:
                    prospect, _ = add_prospect(recipient["email"], "admin", now, confirmed=True)
                    token = make_join_token(
                        current_app.secret_key, prospect["id"], plan["make"], plan["model"], plan["year_from"], plan["year_to"],
                    )
                    join_url = f"{WEBSITE_URL}/join/{token}"
                    unsubscribe_url = unsubscribe_link(prospect["token"])
                    text, html = _outreach_email_parts(plan, join_url, unsubscribe_url)
                    try:
                        send_email(
                            recipient["email"], plan["subject"], text, unsubscribe_url,
                            include_link_footer=False, html_body=html,
                        )
                    except Exception as e:
                        failed.append(recipient["email"])
                        print(f"Outreach email to {recipient['email']} failed: {e}")
                        continue
                    mark_prospect_emailed(prospect["id"], now)
                    log_outreach(
                        prospect["id"], session["user_id"], plan["make"], plan["model"], plan["year_from"],
                        plan["year_to"], plan["area"], plan["count"], now,
                    )
                    sent += 1

                message = f"Sent {sent} email{'s' if sent != 1 else ''}."
                if plan["skipped"]:
                    message += f" Skipped {len(plan['skipped'])}."
                if failed:
                    message += f" {len(failed)} failed to send: {', '.join(failed)}."
                if plan["overflow"]:
                    message += f" {plan['overflow']} more were over the limit of {MAX_RECIPIENTS_PER_SEND} per send."
                flash(message, "error" if failed else "success")
                return redirect(url_for("routes.admin_outreach"))

        if plan.get("car_ok"):
            address = MAILING_ADDRESS or "[mailing address not set]"
            preview_html = render_outreach_html(plan["headline"], plan["summary"], "#", address, lit=plan["cars"])

    prospects = get_prospects(100)
    return render_template(
        "admin_outreach.html",
        plan=plan,
        preview_html=preview_html,
        areas=AREAS,
        makes=ALL_MAKES,
        years=get_distinct_years(),
        mailing_address_set=bool(MAILING_ADDRESS),
        max_recipients=MAX_RECIPIENTS_PER_SEND,
        recontact_days=RECONTACT_DAYS,
        prospects=prospects,
        waitlist_ready=len(get_waitlist_recipients()),
        recent_sends=get_recent_outreach(),
        new_link=new_link,
        share_links=get_share_links(),
        website_url=WEBSITE_URL,
    )


# Apps fetch a link to build its preview card; don't count those as people.
_PREVIEW_BOTS = ("bot", "facebookexternalhit", "crawler", "spider", "preview", "whatsapp", "slurp")


@routes.route("/s/<code>")
def share_page(code):
    """The page a shared link opens: how many of the car are in the yards
    right now and a button to sign up. Yard and row stay behind sign-up."""
    link = get_share_link(code.lower())
    if not link:
        return render_template("share.html", link=None), 404

    agent = request.headers.get("User-Agent", "").lower()
    if not session.get("is_super_admin") and not any(bot in agent for bot in _PREVIEW_BOTS):
        bump_share_link(link["code"], "views")

    return render_template(
        "share.html", link=link, message=share_message(link),
        share_url=f"{WEBSITE_URL}/s/{link['code']}", website_url=WEBSITE_URL,
    )


@routes.route("/s/<code>/join")
def share_join(code):
    """The sign-up button on a shared link's page: remember the car, then
    send them to sign up (or add it right away if they're logged in)."""
    link = get_share_link(code.lower())
    if not link:
        flash("That link has ended, but you can still watch for any car you like.", "info")
        return redirect(url_for("routes.register"))

    bump_share_link(link["code"], "taps")
    session["pending_watch"] = {
        "make": link["make"], "model": link["model"], "year_from": link["year_from"],
        "year_to": link["year_to"], "share_code": link["code"],
    }
    session.pop("prefill_email", None)

    if "user_id" in session:
        flash(f"Watching for {apply_pending_watch(session['user_id'])}.", "success")
        return redirect(url_for("routes.dashboard"))

    return redirect(url_for("routes.login" if "account" in request.args else "routes.register"))


@routes.route("/admin/outreach/link/<code>/off", methods=["POST"])
@super_admin_required
def admin_share_link_off(code):
    deactivate_share_link(code)
    flash("That link is turned off.", "success")
    return redirect(url_for("routes.admin_outreach"))
