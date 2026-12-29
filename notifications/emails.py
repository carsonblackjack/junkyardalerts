"""What YardWatch's emails look like. notifier.py sends them.

Every email is the same page: the yard at dusk, a headline, whatever that
email has to say, and one orange button. Mail apps only follow old-fashioned
HTML, so it's all tables, with the styles written out on every tag."""
from collections import Counter
from html import escape
from itertools import groupby

from car_names import car_name, count_of, row_order, unsplit, vehicle_noun
from car_shapes import count_shapes
from notifications.notifier import WEBSITE_URL

# The most cars one email lists. Gmail cuts off anything over about 100 KB,
# and the unsubscribe link is at the bottom.
MAX_CARS_LISTED = 500
# The most matches that each get a big row plate. A longer list gets short lines.
MAX_BIG_PLATES = 20

# The site's colors in bright mode (see web/static/site/base.css). Orange
# always means "yours": a match, or your next step.
INK, PAPER, ORANGE, GRAY = "#0D0E0E", "#F4F1EB", "#FF6B1A", "#DDD7CB"
TEXT, TEXT_2, TEXT_3 = "#121414", "#454540", "#63615A"

# Apple's mail apps load the site's fonts. Gmail and Outlook won't, so they
# get the closest thing the phone or computer already has.
DISPLAY = "'Big Shoulders Display','HelveticaNeue-CondensedBlack','Arial Narrow',sans-serif-condensed,Impact,Arial,sans-serif"
BODY = "Archivo,'Helvetica Neue',Helvetica,Arial,sans-serif"


def _picture(cars):
    """The yard with the reader's cars lit up, a pickup for an F-150. cars is
    [(make, model, how many), ...]. static/email has pickup-1.jpg, -2, -3 and
    -many, the same for every other shape, and "mixed" for a few kinds at once."""
    shapes = count_shapes(cars)
    count = sum(shapes.values())
    if not count:
        return "yard.jpg"
    return f"{'mixed' if len(shapes) > 1 else list(shapes)[0]}-{count if count <= 3 else 'many'}.jpg"


def _cut_corner(color, size):
    """The site's cut corner. Mail apps can't clip a shape, but they can
    paint the corner in the page's color. Outlook leaves it square."""
    return f"background-color:{color}; background-image:linear-gradient(225deg, {PAPER} {size - .5}px, {color} {size}px);"


def _text(html, above=16, size=17, color=TEXT_2, shade="t2"):
    return f'<p class="{shade}" style="margin:{above}px 0 0; font-family:{BODY}; font-size:{size}px; line-height:1.55; color:{color};">{html}</p>'


def _table(rows, above=24):
    return f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:{above}px 0 0;">{rows}</table>'


def _email(heading, body="", button=None, below_button="", lit=(), preview="", why=""):
    """The page itself. button is (words, link). lit is the cars to light up
    in the picture (see _picture). preview is the line inboxes show after the subject.
    why says, at the bottom, how the reader came to get this, next to the
    unsubscribe link that send_email() adds."""
    button_html = ""
    if button:
        button_html = f"""
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:28px 0 0;"><tr>
    <td class="cut" align="center" bgcolor="{ORANGE}" style="{_cut_corner(ORANGE, 8)} mso-padding-alt:17px 24px;">
      <a href="{button[1]}" style="display:block; padding:17px 24px; font-family:{BODY}; font-size:17px; line-height:1.2; font-weight:700; color:{INK}; text-decoration:none;">{button[0]}</a>
    </td>
  </tr></table>"""

    footer = ""
    if why:
        footer = f"""
  <p class="t3 line" style="margin:36px 0 0; padding:18px 0 0; border-top:1px solid {GRAY}; font-family:{BODY}; font-size:14px; line-height:1.6; color:{TEXT_3};">{why}<!--unsubscribe--></p>"""

    return f"""\
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark">
<meta name="supported-color-schemes" content="light dark">
<style>
@font-face {{ font-family: 'Big Shoulders Display'; src: url('{WEBSITE_URL}/static/fonts/big-shoulders-display-var.woff2') format('woff2'); font-weight: 100 900; }}
@font-face {{ font-family: Archivo; src: url('{WEBSITE_URL}/static/fonts/archivo-var.woff2') format('woff2'); font-weight: 100 900; }}
</style>
<style>
.list {{ border-spacing: 0 5px; }}
.row {{ width: 70px; height: 34px; padding: 0; text-align: center; white-space: nowrap; font-family: {DISPLAY}; font-size: 19px; font-weight: 800; background-image: linear-gradient(225deg, {PAPER} 5px, transparent 5.5px); }}
.car {{ padding: 5px 0 5px 14px; }}
</style>
<style>
@media (prefers-color-scheme: dark) {{
  .bg {{ background-color: {INK} !important; }}
  .t1 {{ color: #ECE8E1 !important; }}
  .t2 {{ color: #BBB8B1 !important; }}
  .t3 {{ color: #96938C !important; }}
  .line {{ border-color: #26292C !important; }}
  .cut {{ background-image: linear-gradient(225deg, {INK} 7px, {ORANGE} 7.5px) !important; }}
  .gray {{ background-color: #282C2F !important; background-image: linear-gradient(225deg, {INK} 6px, #282C2F 6.5px) !important; color: #ECE8E1 !important; }}
}}
</style>
</head>
<body class="bg" style="margin:0; padding:0; background-color:{PAPER};">
<div style="display:none; max-height:0; overflow:hidden;">{preview}</div>
<table class="bg" role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="{PAPER}" style="background-color:{PAPER};"><tr><td align="center">
<!--[if mso]><table role="presentation" width="600" cellpadding="0" cellspacing="0"><tr><td><![endif]-->
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px; text-align:left;">
<tr><td bgcolor="{INK}" style="background-color:{INK};">
  <a href="{WEBSITE_URL}" style="text-decoration:none;"><img src="{WEBSITE_URL}/static/email/{_picture(lit)}" width="600" alt="YardWatch" style="display:block; width:100%; height:auto; border:0; font-family:{BODY}; font-size:24px; font-weight:700; color:#ECE8E1;"></a>
</td></tr>
<tr><td style="padding:30px 28px 36px;">
  <h1 class="t1" style="margin:0; font-family:{DISPLAY}; font-size:42px; line-height:1; font-weight:800; text-transform:uppercase; text-wrap:balance; color:{TEXT};">{heading}</h1>
  {body}{button_html}
  {below_button}{footer}
</td></tr>
</table>
<!--[if mso]></td></tr></table><![endif]-->
</td></tr></table>
</body>
</html>
"""


CHANGE_EMAILS = f'<br><a class="t3" href="{WEBSITE_URL}/settings#emails" style="color:{TEXT_3};">Change your emails</a> &nbsp;·&nbsp; '
WEEKLY = f"You get this once a week, while any of your YardWatch emails are on.{CHANGE_EMAILS}"


def _because(setting):
    return f"You get this because “{setting}” is on.{CHANGE_EMAILS}"


# ---- Cars ----

def _walking_order(vehicle):
    """Yard by yard, then row 2 before row 12."""
    return vehicle["yard"], row_order(vehicle["row"]), not vehicle["mine"]


def _models(vehicles):
    """The reader's cars, for the picture."""
    return [(vehicle["make"], vehicle["model"], 1) for vehicle in vehicles if vehicle["mine"]]


def _name(vehicle):
    return f"{vehicle['year']} {car_name(vehicle['make'], vehicle['model'])}"


def _big_plates(vehicles):
    """A few matches, each with its row number on a big yard-sign plate."""
    rows = ""
    for vehicle in vehicles:
        row = str(vehicle["row"] or "?")
        # The text comes from the yards' websites, so it can't be trusted as HTML.
        rows += f"""
<tr><td class="line" width="60" style="padding:12px 16px 12px 0; border-top:1px solid {GRAY};">\
<table role="presentation" cellpadding="0" cellspacing="0"><tr><td class="cut" align="center" width="60" height="56" bgcolor="{ORANGE}" style="width:60px; height:56px; {_cut_corner(ORANGE, 7)} color:{INK};">
<span style="display:block; font-family:{BODY}; font-size:11px; line-height:1; font-weight:600;">Row</span><span style="display:block; padding-top:3px; font-family:{DISPLAY}; font-size:{28 if len(row) <= 4 else 18}px; line-height:1; font-weight:800;">{escape(row)}</span>
</td></tr></table></td>
<td class="t1 line" style="padding:12px 0; border-top:1px solid {GRAY}; font-family:{BODY}; font-size:18px; line-height:1.35; font-weight:700; color:{TEXT};">{escape(_name(vehicle))}<br><span class="t2" style="font-size:16px; font-weight:400; color:{TEXT_2};">{escape(vehicle["yard"])}</span></td></tr>"""
    return _table(rows)


def _long_list(vehicles, above=4):
    """Every car, yard by yard, in the order you'd walk the rows. Cars in the
    same row share a plate, and the reader's own get an orange one. There can
    be hundreds, so each line is as little HTML as will do, and the styling
    is up top. A mail app that skips it still shows plain plates and names."""
    in_yard = Counter(vehicle["yard"] for vehicle in vehicles)
    rows = ""
    for yard, cars in groupby(vehicles[:MAX_CARS_LISTED], key=lambda vehicle: vehicle["yard"]):
        rows += f"""
<tr><td class="t1" style="padding:26px 0 5px; font-family:{BODY}; font-size:18px; line-height:1.35; font-weight:700; color:{TEXT};">{escape(yard)} <span class="t3" style="font-weight:400; color:{TEXT_3};">{in_yard[yard]:,} new</span></td></tr>
<tr><td class="t1" style="font-family:{BODY}; font-size:17px; line-height:24px; color:{TEXT};"><table class="list" role="presentation" width="100%" cellpadding="5" cellspacing="5">"""
        for (row, mine), sharing in groupby(cars, key=lambda vehicle: (vehicle["row"], vehicle["mine"])):
            plate = f'class="cut row" bgcolor="{ORANGE}" style="color:{INK}"' if mine else f'class="gray row" bgcolor="{GRAY}"'
            names = "<br>".join(escape(_name(vehicle)) for vehicle in sharing)
            rows += f"""
<tr><td {plate}>Row {escape(row or "?")}</td><td class="t1 car">{f"<b>{names}</b>" if mine else names}</td></tr>"""
        rows += "</table></td></tr>"
    left = len(vehicles) - MAX_CARS_LISTED
    return _table(rows, above) + (_text(f"And {left:,} more on YardWatch.") if left > 0 else "")


def cars_text(vehicles):
    """The list again, for the plain-text half of an email."""
    ordered = sorted(vehicles, key=_walking_order)
    lines = [f"Row {vehicle['row'] or '?'}, {vehicle['yard']}: {_name(vehicle)}" for vehicle in ordered[:MAX_CARS_LISTED]]
    if len(ordered) > MAX_CARS_LISTED:
        lines.append(f"...and {len(ordered) - MAX_CARS_LISTED:,} more on YardWatch.")
    return "\n".join(lines)


def matches_title(vehicles):
    """"A 2004 Subaru Outback just came in", for the subject and the headline."""
    first = vehicles[0]
    if len(vehicles) == 1:
        return f"A {first['year']} {car_name(first['make'], first['model'])} just came in"
    if len({(vehicle["make"], vehicle["model"]) for vehicle in vehicles}) == 1:
        return f"{len(vehicles):,} {vehicle_noun(first['make'], first['model'], len(vehicles))} just came in"
    return f"{len(vehicles):,} cars on your watchlist just came in"


def finds_title(vehicles):
    return f"{count_of(len(vehicles), 'new car')} just came in"


def _headline(title):
    # "just came in" stays on one line, so "in." never ends up alone.
    return unsplit(title).replace(" just came in", " just&nbsp;came&nbsp;in") + "."


def _new_by_yard(vehicles):
    """"23 at Jalopy Jungle Boise, 13 at Trusty Pick-A-Part.", for the inbox."""
    in_yard = Counter(vehicle["yard"] for vehicle in vehicles)
    return escape(", ".join(f"{count:,} at {yard}" for yard, count in sorted(in_yard.items())) + ".")


def render_watchlist_matches_html(vehicles):
    """The email people sign up for: a car on their watchlist came in."""
    ordered = sorted(vehicles, key=_walking_order)
    if len(vehicles) == 1:
        preview = f"Row {ordered[0]['row']} at {ordered[0]['yard']}."
    else:
        preview = ", ".join(f"{_name(vehicle)} in row {vehicle['row']}" for vehicle in ordered[:3])
    return _email(
        _headline(matches_title(vehicles)), _big_plates(ordered) if len(ordered) <= MAX_BIG_PLATES else _long_list(ordered),
        ("See your watchlist", f"{WEBSITE_URL}/dashboard"),
        lit=_models(vehicles), preview=escape(preview), why=_because("Your matches"),
    )


def render_recently_found_html(vehicles):
    """Everything new, yard by yard. Each car says whether it's "mine", and
    those are the orange ones."""
    return _email(
        _headline(finds_title(vehicles)), _long_list(sorted(vehicles, key=_walking_order)),
        ("See them on YardWatch", f"{WEBSITE_URL}/explore"),
        lit=_models(vehicles), preview=_new_by_yard(vehicles), why=_because("Every new car"),
    )


def _yard_counts(counts):
    """Yards down the left, how many cars down the right."""
    return _table("".join(f"""
<tr><td class="t1 line" style="padding:11px 0; border-top:1px solid {GRAY}; font-family:{BODY}; font-size:17px; line-height:1.4; color:{TEXT};">{escape(yard)}</td>
<td class="t1 line" align="right" style="padding:11px 0; border-top:1px solid {GRAY}; font-family:{DISPLAY}; font-size:26px; line-height:1; font-weight:800; color:{TEXT};">{count:,}</td></tr>""" for yard, count in counts))


def render_daily_summary_html(counts_by_yard, title, listed, new=None):
    """Once a day: how many cars came in, and how many each yard has. new is
    all of them, for people who have "List the new cars" on, or None."""
    checked = f"We checked {count_of(listed, 'car')} this morning. Here’s how many each yard has."
    body, below_button = _text(checked) + _yard_counts(sorted(counts_by_yard)), ""
    if new:
        body += _text("And here’s the new one." if len(new) == 1 else "And here are the new ones.", above=30)
        body += _long_list(sorted(new, key=_walking_order), above=0)
    elif new is None:
        below_button = _text(
            f'Want every new car listed right here? <a class="t3" href="{WEBSITE_URL}/settings#emails" style="color:{TEXT_3};">Turn that on in Settings</a>.',
            size=15, color=TEXT_3, shade="t3",
        )
    return _email(
        f"{title}.", body, ("Browse the yards", f"{WEBSITE_URL}/explore"), below_button=below_button,
        lit=_models(new or []), preview=_new_by_yard(new) if new else checked, why=_because("Daily summary"),
    )


# ---- Joining ----

def render_invite_email_html(code):
    """Beta invite: what YardWatch is, the code, and where to use it."""
    body = _text(
        "YardWatch checks Idaho’s junkyards several times a day and emails you the moment a car you’re after shows up, "
        "so you don’t have to keep checking yourself. We’re opening it to a small group before anyone else gets in."
    ) + _table(f"""
<tr><td class="gray" align="center" bgcolor="{GRAY}" style="padding:16px 20px 18px; {_cut_corner(GRAY, 7)} color:{TEXT};">
<span style="display:block; font-family:{BODY}; font-size:14px; line-height:1.4; font-weight:600;">Your invite code</span>
<span style="display:block; padding-top:4px; font-family:{DISPLAY}; font-size:40px; line-height:1; font-weight:800; letter-spacing:.06em;">{escape(code)}</span>
</td></tr>""")
    thanks = _text(
        "Thanks for being part of the beta. Your feedback matters more than almost anything else right now. "
        "Good, bad, or just confusing, I want to hear it.", above=22,
    ) + _text(f'Carson<br><span class="t3" style="font-size:15px; color:{TEXT_3};">Founder, YardWatch</span>')
    return _email(
        "You’re invited.", body, ("Sign up", f"{WEBSITE_URL}/register"),
        below_button=_text("Enter your code when you sign up.", above=12, size=15, color=TEXT_3, shade="t3") + thanks,
        preview=f"Your invite code is {escape(code)}.",
    )


def render_outreach_html(headline, summary_sentence, join_url, mailing_address, lit=(), test=False):
    """Invite email for someone who isn't a user yet: how many of a car are
    in the yards right now, and a sign-up button that also puts that car
    on their watchlist. Carries the postal address the law requires on
    marketing email; the unsubscribe link is added by send_email()."""
    banner = ""
    if test:
        banner = f'<p style="margin:16px 0 0; padding:10px 14px; background-color:{ORANGE}; font-family:{BODY}; font-size:15px; line-height:1.4; font-weight:700; color:{INK};">This is a test. Nobody else got it.</p>'
    body = banner + _text(escape(summary_sentence)) + _text(
        "Sign up free and we’ll put it on your watchlist, show you the yard and row for each one, and email you the moment another one shows up."
    )
    return _email(
        f"{unsplit(headline)}.", body, ("Sign up and see where they are", join_url), lit=lit, preview=escape(summary_sentence),
        why=f"You’re getting this because you showed interest in cars at Idaho junkyards. Sent by YardWatch, {escape(mailing_address)}<br>",
    )


def render_waitlist_confirm_html(confirm_url):
    """Double opt-in for the waitlist: nothing is sent to that address until
    they click this."""
    return _email(
        "Confirm your email.",
        _text(
            "Someone (hopefully you) asked to hear from YardWatch when cars you want show up in Idaho junkyards. "
            "Confirm your address and you’re on the list."
        ) + _text("If that wasn’t you, ignore this email and nothing will happen."),
        ("Confirm my email", confirm_url), preview="One tap and you’re on the list.",
    )


def render_password_reset_html(reset_url):
    return _email(
        "Reset your password.",
        _text("Someone (hopefully you) asked to reset the password on your YardWatch account. This link works once and expires in an hour.")
        + _text("If you didn’t ask for this, you can safely ignore this email."),
        ("Pick a new password", reset_url), preview="This link works once and expires in an hour.",
    )


# ---- Once a week ----

def render_feedback_request_html():
    """For people who used the site this past week."""
    return _email(
        "How’s YardWatch working for you?",
        _text("You’ve been using YardWatch this past week. Got a minute to tell us how it’s going? Good, bad, confusing, missing: all of it helps."),
        ("Leave feedback", f"{WEBSITE_URL}/feedback"), preview="Got a minute to tell us how it’s going?", why=WEEKLY,
    )


def render_win_back_html():
    """For people who didn't."""
    return _email(
        "We’re still watching.",
        _text(
            "You haven’t been by this past week, but your watchlist is still running. We’re checking every yard for you, "
            "so log in and see what’s turned up."
        ),
        ("See your watchlist", f"{WEBSITE_URL}/dashboard"), preview="Your watchlist is still running.", why=WEEKLY,
    )


# ---- For admins ----

def render_resync_report_html(stats):
    """Sent after a manual resync from the admin panel: how much was
    checked, how long it took, and what turned up new per yard. `stats` is
    the dict returned by scrape_job.run_scrape()."""
    where = f"at {stats['yard_names'][0]}" if stats["yards_checked"] == 1 else f"across {stats['yards_checked']} yards"
    checked = f"Checked {stats['total_count']:,} vehicles {where} in {stats['seconds'] / 60:.1f} minutes."
    body = _text(f"{checked} Sent {count_of(stats['emails_sent'], 'alert email')}.")
    if stats["new_by_yard"]:
        body += _yard_counts(sorted(stats["new_by_yard"].items()))
    removed = sum(stats["removed_by_yard"].values())
    if removed:
        body += _text(f"Removed {count_of(removed, 'vehicle')} no longer in the yards.")
    body += "".join(_text(f'<b class="t1" style="color:{TEXT};">Trouble:</b> {escape(problem).replace("&#x27;", "’")}') for problem in stats["problems"])
    title = f"{count_of(stats['new_count'], 'new car')}." if stats["new_count"] else "Nothing new this time."
    return _email(title, body, ("Open the admin page", f"{WEBSITE_URL}/admin"), preview=checked)


def render_feedback_html(sender, answers):
    """Someone filled in the Feedback page. `answers` is [(label, answer), ...]."""
    rows = "".join(f"""
<tr><td class="t1 line" style="padding:14px 0 16px; border-top:1px solid {GRAY}; font-family:{BODY}; font-size:18px; line-height:1.5; color:{TEXT};"><span class="t3" style="font-size:15px; color:{TEXT_3};">{escape(label)}</span><br>{escape(answer).replace(chr(10), "<br>")}</td></tr>""" for label, answer in answers)
    return _email(
        "Someone sent feedback.", _text(f"From {escape(sender)}.") + _table(rows), ("Open the admin page", f"{WEBSITE_URL}/admin#feedback"),
        preview=escape(f"{answers[0][0]}: {answers[0][1]}"[:120]),
        why="Reply to this email to write back to them. They’ll see the address you send it from.<br>",
    )
