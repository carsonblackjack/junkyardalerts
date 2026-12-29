from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv

from error_reports import start_error_reports

load_dotenv()
start_error_reports()

from database.database import get_active_user_ids_since, get_users_for_notifications, initialize_database
from notifications.notifier import (
    WEBSITE_URL,
    render_feedback_request_html,
    render_win_back_html,
    try_email,
    unsubscribe_link,
)

FEEDBACK_BODY = (
    "You've been using YardWatch this past week - got a minute to tell us how it's going? "
    "Good, bad, confusing, missing - all of it helps.\n\n"
    f"{WEBSITE_URL}/feedback"
)

WIN_BACK_BODY = (
    "Haven't seen you on YardWatch this past week. Your watchlist is still running in the "
    "background, checking every yard for you - log back in to see what's turned up."
)


def send_weekly_digest():
    """Ask everyone who used the site this past week for feedback, and nudge
    everyone who didn't to come back."""
    initialize_database()

    cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    active_user_ids = get_active_user_ids_since(cutoff)
    feedback_requests = win_backs = 0

    for user in get_users_for_notifications():
        if not (user["notify_daily_summary"] or user["notify_recently_found"] or user["notify_watchlist_matches"]):
            continue  # unsubscribed from everything

        unsubscribe_url = unsubscribe_link(user["unsubscribe_token"])
        if user["id"] in active_user_ids:
            feedback_requests += try_email(
                user["email"], "How's YardWatch working for you?", FEEDBACK_BODY, unsubscribe_url,
                html_body=render_feedback_request_html(),
            )
        else:
            win_backs += try_email(
                user["email"], "We miss you at YardWatch", WIN_BACK_BODY, unsubscribe_url,
                html_body=render_win_back_html(),
            )

    print(f"Weekly digest sent: {feedback_requests} feedback requests, {win_backs} win-back emails.")


if __name__ == "__main__":
    send_weekly_digest()
