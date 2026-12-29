import os
import time

import requests
import sentry_sdk
from dotenv import load_dotenv

load_dotenv()

SENDGRID_API_KEY = os.getenv("SENDGRID_API_KEY")
ALERT_EMAIL_FROM = os.getenv("ALERT_EMAIL_FROM")
ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL_TO")

SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"
WEBSITE_URL = "https://yard-watch.com"


def unsubscribe_link(token):
    return f"{WEBSITE_URL}/unsubscribe/{token}"


def try_email(*args, **kwargs):
    """send_email, for when whatever comes next has to happen even if the
    email doesn't go out. Reports a failure to Sentry and returns False."""
    try:
        send_email(*args, **kwargs)
        return True
    except Exception as error:
        print(f"Email not sent: {error}")
        sentry_sdk.capture_exception(error)
        return False


def send_email(to_email, subject, body, unsubscribe_url=None, include_link_footer=True, html_body=None, reply_to=None):
    """Send an email through SendGrid - plain text only, or plain text
    plus a styled HTML version (html_body) for emails worth dressing up.
    reply_to is who a reply goes to, if not the address it came from.
    Raises an exception if it couldn't be sent."""
    if not SENDGRID_API_KEY or not ALERT_EMAIL_FROM or not to_email:
        raise Exception("SENDGRID_API_KEY, ALERT_EMAIL_FROM, or a recipient is missing")

    full_body = body
    if include_link_footer:
        full_body += f"\n\n---\nCheck it out: {WEBSITE_URL}"
    if unsubscribe_url:
        full_body += f"\nUnsubscribe from all YardWatch emails: {unsubscribe_url}"

    content = [{"type": "text/plain", "value": full_body}]
    if html_body:
        final_html = html_body
        if unsubscribe_url:
            final_html = final_html.replace(
                "<!--unsubscribe-->", f'<a href="{unsubscribe_url}" style="color:inherit;">Unsubscribe from everything</a>',
            )
        content.append({"type": "text/html", "value": final_html})

    payload = {
        "personalizations": [{"to": [{"email": to_email}]}],
        "from": {"email": ALERT_EMAIL_FROM, "name": "YardWatch"},
        "subject": subject,
        "content": content,
        # Otherwise SendGrid rewrites every link into a long tracking
        # redirect URL instead of leaving it as a plain, readable link.
        "tracking_settings": {"click_tracking": {"enable": False}}
    }

    if reply_to:
        payload["reply_to"] = {"email": reply_to}

    # Lets Gmail/Outlook show their own "Unsubscribe" button, which works in
    # one click and keeps these emails out of the spam folder.
    if unsubscribe_url:
        payload["headers"] = {
            "List-Unsubscribe": f"<{unsubscribe_url}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }

    response = _post_to_sendgrid(payload)
    if response is None or response.status_code == 429 or response.status_code >= 500:
        time.sleep(2)  # usually a blip, so try once more
        response = _post_to_sendgrid(payload, last_try=True)

    if response.status_code >= 300:
        raise Exception(f"SendGrid returned {response.status_code}: {response.text}")


def _post_to_sendgrid(payload, last_try=False):
    """SendGrid's answer, or None if it couldn't be reached."""
    try:
        return requests.post(
            SENDGRID_URL, json=payload, headers={"Authorization": f"Bearer {SENDGRID_API_KEY}"}, timeout=10,
        )
    except requests.ConnectionError:
        if last_try:
            raise
        return None
