import hashlib
import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from flask import Flask, render_template, request, url_for
from markupsafe import Markup

from car_names import unsplit
from database.database import initialize_database
from error_reports import start_error_reports
from web import presenters

load_dotenv()
start_error_reports()


def format_us_date(value):
    """Show dates the American way (MM-DD-YYYY) instead of YYYY-MM-DD.
    Works whether the stored value is a plain date or a full timestamp."""
    if not value:
        return value

    date_part = value.split("T")[0]

    try:
        return datetime.strptime(date_part, "%Y-%m-%d").strftime("%m-%d-%Y")
    except ValueError:
        return value


def format_relative_time(value):
    """Show a timestamp as "5 minutes ago" / "3 hours ago" / "2 days ago"
    instead of a raw ISO string, for the yard freshness indicator."""
    if not value:
        return "never"

    try:
        then = datetime.fromisoformat(value)
    except ValueError:
        return value

    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)

    seconds = (datetime.now(timezone.utc) - then).total_seconds()

    if seconds < 60:
        return "just now"
    if seconds < 3600:
        minutes = int(seconds // 60)
        return f"{minutes} minute{'s' if minutes != 1 else ''} ago"
    if seconds < 86400:
        hours = int(seconds // 3600)
        return f"{hours} hour{'s' if hours != 1 else ''} ago"
    days = int(seconds // 86400)
    return f"{days} day{'s' if days != 1 else ''} ago"


_asset_versions = {}


def asset(filename):
    """The URL of a stylesheet or script in /static, with a short fingerprint
    of its contents on the end. Browsers can then keep the file for good
    and still pick up a change the moment it's deployed."""
    path = os.path.join(os.path.dirname(__file__), "static", filename)
    changed_at = os.path.getmtime(path)
    if _asset_versions.get(filename, (None,))[0] != changed_at:
        with open(path, "rb") as file:
            _asset_versions[filename] = (changed_at, hashlib.sha256(file.read()).hexdigest()[:10])
    return url_for("static", filename=filename, v=_asset_versions[filename][1])


def fallback_secret_key():
    """What signs the log-in cookies if FLASK_SECRET_KEY isn't set. This code
    is public, so on the live site the key comes from the database's address,
    which is just as secret."""
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        return "only-for-running-on-your-own-computer"
    return hashlib.sha256(f"yardwatch sessions {database_url}".encode()).hexdigest()


def create_app():
    app = Flask(__name__)
    app.secret_key = os.getenv("FLASK_SECRET_KEY") or fallback_secret_key()
    app.permanent_session_lifetime = timedelta(days=30)
    # Send the log-in cookie only when something in it changed. That's at
    # least once a day (see note_visit), so the 30 days keep renewing, and it
    # never rides along on a stylesheet that gets cached for everyone.
    app.config["SESSION_REFRESH_EACH_REQUEST"] = False
    app.jinja_env.filters["us_date"] = format_us_date
    app.jinja_env.filters["relative_time"] = format_relative_time
    app.jinja_env.filters["unsplit"] = lambda text: Markup(unsplit(text))
    app.jinja_env.filters.update(presenters.FILTERS)
    app.jinja_env.globals.update(presenters.HELPERS, asset=asset)
    app.jinja_env.trim_blocks = True
    app.jinja_env.lstrip_blocks = True

    # There's no DATABASE_URL locally (SQLite instead), so this doubles as
    # the same "are we actually in production" check used in database.py.
    # SESSION_COOKIE_SECURE would otherwise stop the login cookie from
    # working at all over plain http://localhost.
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = bool(os.getenv("DATABASE_URL"))

    initialize_database()

    from web.routes import routes
    app.register_blueprint(routes)

    @app.errorhandler(404)
    @app.errorhandler(405)  # a form's address, opened like a page
    def not_found(error):
        return render_template("error_404.html"), error.code

    @app.errorhandler(500)
    def server_error(error):
        return render_template("error_500.html"), 500

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # Fingerprinted files (see asset() above) and fonts never change.
        if response.status_code == 200 and request.endpoint == "static":
            if "v" in request.args or request.path.startswith("/static/fonts/"):
                response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            # Mail apps ask before using a font from another site.
            if request.path.startswith("/static/fonts/"):
                response.headers["Access-Control-Allow-Origin"] = "*"
        return response

    return app
