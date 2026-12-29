"""Crash reports, which go to Sentry when SENTRY_DSN is set. The privacy page
says they carry no personal info, so they leave out whatever people typed in
and the values the code was working with. What's left is what broke and where."""
import os

import sentry_sdk


def start_error_reports():
    dsn = os.getenv("SENTRY_DSN")
    if dsn:
        sentry_sdk.init(
            dsn=dsn, send_default_pii=False, include_local_variables=False, max_request_body_size="never",
        )
