"""Checks for what's easy to break and hard to notice: who gets which email,
what a search finds, and who stays logged in. Run them all with

    python -m unittest

They use a throwaway database and never go online."""
import os
import re
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

# Set before the site is imported, so a real database or email key in .env
# can't be picked up.
os.environ.update(
    DATABASE_URL="", OWNER_EMAIL="", FLASK_SECRET_KEY="test", SENTRY_DSN="", REQUIRE_INVITE_CODE="",
    SENDGRID_API_KEY="test", ALERT_EMAIL_FROM="alerts@example.com", ALERT_EMAIL_TO="owner@example.com",
)

import car_shapes
import database.database as db
import weekly_digest
from notifications.emails import render_outreach_html
from scrape_job import run_scrape, send_daily_summary
from web import create_app, routes, summary

BOISE, NAMPA = "Jalopy Jungle Boise", "Jalopy Jungle Nampa"


def car(name, row="12"):
    """"2004 SUBARU OUTBACK" the way a yard's website lists it."""
    year, make, model = name.split(" ", 2)
    return {"year": year, "make": make, "model": model, "row": row}


class FakeYard:
    """Stands in for a yard's website."""

    def __init__(self, *names, cars=(), down=False):
        self.cars = [*map(car, names), *cars]
        self.down = down

    def search(self, make, model=""):
        if self.down:
            raise Exception("the site is down")
        return [listed for listed in self.cars if listed["make"] == make]


class SiteTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.emails = []       # everything SendGrid was asked to send
        self.failing = set()   # addresses SendGrid can't send to ("*" means none of them)
        for patch in (
            mock.patch.object(db, "DB_NAME", os.path.join(folder.name, "test.db")),
            mock.patch("requests.post", self.sendgrid),
            mock.patch("web.routes.verify_turnstile", lambda *args: True),
            mock.patch("time.sleep"),
            mock.patch("builtins.print"),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        routes._cache.clear()
        self.app = create_app()

    def sendgrid(self, url, json, **kwargs):
        self.assertIn("sendgrid", url)
        email = {
            "to": json["personalizations"][0]["to"][0]["email"], "reply_to": json.get("reply_to", {}).get("email"), "subject": json["subject"],
            "headers": json.get("headers", {}), "text": json["content"][0]["value"], "html": json["content"][-1]["value"],
        }
        if email["to"] in self.failing or "*" in self.failing:
            return mock.Mock(status_code=500, text="down")
        self.emails.append(email)
        return mock.Mock(status_code=202)

    def sent_to(self, address):
        """The subjects this address got since the last time we looked."""
        subjects = [email["subject"] for email in self.emails if email["to"] == address]
        self.emails = [email for email in self.emails if email["to"] != address]
        return subjects

    def sign_up(self, email="dana@example.com", password="long-enough", **more):
        browser = self.app.test_client()
        browser.post("/register", data={"email": email, "password": password, "agree_to_terms": "on", **more})
        self.sent_to("owner@example.com")
        return browser

    def log_in(self, email="dana@example.com", password="long-enough"):
        browser = self.app.test_client()
        browser.post("/login", data={"email": email, "password": password})
        return browser

    def turn_on(self, browser, *emails, **more):
        """Save the Settings page with just these emails on."""
        browser.post("/settings", data={**{f"notify_{email}": "on" for email in emails}, **more})

    def user_id(self, email="dana@example.com"):
        return db.get_user_by_email(email)[0]

    def check(self, send_summary=False, **yards):
        """Run a yard check: check(boise=FakeYard("2004 SUBARU OUTBACK"))."""
        names = {"boise": BOISE, "nampa": NAMPA}
        return run_scrape(send_summary, [
            {"name": names[key], "scraper": yard, "makes": ["FORD", "HONDA", "SUBARU"]} for key, yard in yards.items()
        ])


class AlertTests(SiteTest):
    MATCH, FIND = "A 2004 Subaru Outback just came in", "1 new car just came in"

    def test_a_new_member_only_gets_their_matches(self):
        self.sign_up().post("/watchlist/add", data={"make": "SUBARU"})
        self.sign_up("riley@example.com")
        self.check(send_summary=True, boise=FakeYard("2004 SUBARU OUTBACK", "1999 HONDA CIVIC"))
        self.assertEqual(self.sent_to("dana@example.com"), [self.MATCH])
        self.assertEqual(self.sent_to("riley@example.com"), [])

    def test_a_new_car_is_emailed_once(self):
        browser = self.sign_up()
        browser.post("/watchlist/add", data={"make": "SUBARU", "year_from": "2003", "year_to": "2007"})
        self.turn_on(browser, "watchlist_matches", "recently_found")
        self.turn_on(self.sign_up("riley@example.com"), "recently_found")
        outback = FakeYard("2004 SUBARU OUTBACK")
        self.check(boise=outback)
        self.assertEqual(self.sent_to("dana@example.com"), [self.MATCH, self.FIND])
        self.assertEqual(self.sent_to("riley@example.com"), [self.FIND])
        self.check(boise=outback)
        self.assertEqual(self.emails, [])

    def test_a_failed_email_only_holds_up_that_person(self):
        self.turn_on(self.sign_up(), "recently_found")
        self.turn_on(self.sign_up("riley@example.com"), "recently_found")
        self.failing = {"dana@example.com"}
        stats = self.check(boise=FakeYard("2004 SUBARU OUTBACK"))
        self.assertEqual(self.sent_to("riley@example.com"), [self.FIND])
        self.assertIn("1 alert email couldn't be sent", stats["problems"][0])

        # Once it works again, they get the car they missed along with the new one.
        self.failing = set()
        self.check(boise=FakeYard("2004 SUBARU OUTBACK", "1999 HONDA CIVIC"))
        self.assertEqual(self.sent_to("dana@example.com"), ["2 new cars just came in"])
        self.assertEqual(self.sent_to("riley@example.com"), [self.FIND])

    def test_alerts_follow_each_persons_settings(self):
        browser = self.sign_up()
        self.turn_on(browser, "recently_found", preferred_yards=NAMPA)
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"), nampa=FakeYard("1999 HONDA CIVIC"))
        self.assertIn("Row 12, Jalopy Jungle Nampa: 1999 Honda Civic", self.emails[0]["text"])
        self.assertEqual(self.sent_to("dana@example.com"), [self.FIND])

        # Alerts that were off don't pile up and arrive when they're turned on.
        self.turn_on(browser)
        self.check(nampa=FakeYard("1999 HONDA CIVIC", "2001 FORD F-150"))
        self.turn_on(browser, "recently_found")
        self.check(nampa=FakeYard("1999 HONDA CIVIC", "2001 FORD F-150"))
        self.assertEqual(self.sent_to("dana@example.com"), [])

    def test_a_new_member_isnt_sent_the_cars_already_there(self):
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"))
        self.turn_on(self.sign_up(), "recently_found")
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"))
        self.assertEqual(self.sent_to("dana@example.com"), [])

    def test_a_yard_that_is_down(self):
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"), nampa=FakeYard("1999 HONDA CIVIC"))
        checked = db.get_yard_sync_times()
        for _ in range(3):
            stats = self.check(send_summary=True, boise=FakeYard(down=True), nampa=FakeYard("1999 HONDA CIVIC"))
        self.assertEqual(db.get_yard_sync_times()[BOISE], checked[BOISE])  # doesn't claim it was checked
        self.assertGreater(db.get_yard_sync_times()[NAMPA], checked[NAMPA])
        self.assertEqual(dict(db.get_inventory_counts_by_yard()), {BOISE: 1, NAMPA: 1})  # and keeps its cars
        self.assertIn("3 of 3 makes couldn't be checked", stats["problems"][0])
        self.assertEqual(self.sent_to("owner@example.com"), ["YardWatch: this morning's check had trouble"] * 3)

    def test_a_car_that_left_is_cleared_after_two_clean_checks(self):
        both, one = FakeYard("2004 SUBARU OUTBACK", "1999 HONDA CIVIC"), FakeYard("1999 HONDA CIVIC")
        for yard, left in ((both, 2), (one, 2), (one, 1)):
            self.check(boise=yard)
            self.assertEqual(db.get_inventory_counts_by_yard(), [(BOISE, left)])

    def test_a_yard_that_suddenly_lists_far_fewer_cars(self):
        full = FakeYard(cars=[car("2004 SUBARU OUTBACK", row=str(row)) for row in range(100)])
        almost_empty = FakeYard(cars=full.cars[:20])
        self.check(boise=full)
        for _ in range(4):  # a day of it could be a broken website
            stats = self.check(boise=almost_empty)
        self.assertIn("far fewer cars", stats["problems"][0])
        self.assertEqual(db.get_inventory_counts_by_yard(), [(BOISE, 100)])
        for _ in range(20):  # after a few more, it's what the yard looks like now
            stats = self.check(boise=almost_empty)
        self.assertEqual(stats["problems"], [])
        self.assertEqual(db.get_inventory_counts_by_yard(), [(BOISE, 20)])

    def test_every_car_is_listed(self):
        browser = self.sign_up()
        browser.post("/watchlist/add", data={"make": "SUBARU"})
        self.turn_on(browser, "watchlist_matches", "recently_found", "daily_summary", summary_car_list="on")
        self.check(
            send_summary=True, boise=FakeYard(cars=[car(f"2004 SUBARU MODEL{number}") for number in range(60)]),
            nampa=FakeYard(cars=[car(f"1999 HONDA MODEL{number}", row=str(number)) for number in range(60)]),
        )
        matches, finds, summary = (email for email in self.emails if email["to"] == "dana@example.com")
        self.assertEqual(
            [email["subject"] for email in (matches, finds, summary)],
            ["60 cars on your watchlist just came in", "120 new cars just came in", "120 new cars since yesterday"],
        )
        for email, listed in ((matches, 60), (finds, 120), (summary, 120)):
            for half in ("text", "html"):
                with self.subTest(email["subject"], half=half):
                    self.assertEqual(len(set(re.findall(r"(?:2004 Subaru|1999 Honda) MODEL\d+", email[half]))), listed)
                    self.assertFalse("more on YardWatch" in email[half])

    def test_a_long_list_stays_short_enough_for_gmail(self):
        browser = self.sign_up()
        browser.post("/watchlist/add", data={"make": "SUBARU"})
        self.turn_on(browser, "recently_found")
        self.check(boise=FakeYard(cars=[car("2004 SUBARU <b>OUTBACK</b> 3.0 R", row=str(1000 + row)) for row in range(600)]))
        email = next(email for email in self.emails if email["to"] == "dana@example.com")
        self.assertEqual(email["subject"], "600 new cars just came in")
        self.assertTrue("And 100 more on YardWatch." in email["html"])
        self.assertTrue("/unsubscribe/" in email["html"])
        self.assertLess(len(email["html"]), 100_000)
        self.assertFalse("<b>outback" in email["html"].lower())  # what a yard's site says is text, never HTML

    def test_your_matches_stand_out_in_the_list_of_new_cars(self):
        browser = self.sign_up()
        browser.post("/watchlist/add", data={"make": "SUBARU", "model": "OUTBACK"})
        self.turn_on(browser, "watchlist_matches", "recently_found")
        self.check(boise=FakeYard("2004 SUBARU OUTBACK", "1999 HONDA CIVIC"), nampa=FakeYard("2006 SUBARU OUTBACK"))
        matches, finds = (email for email in self.emails if email["to"] == "dana@example.com")
        self.assertEqual(matches["subject"], "2 Subaru Outbacks just came in")
        self.assertNotIn("Civic", matches["html"])
        self.assertEqual(finds["subject"], "3 new cars just came in")
        self.assertEqual(matches["html"].count('class="cut" align="center" width="60"'), 2)
        self.assertEqual((finds["html"].count('class="cut row"'), finds["html"].count('class="gray row"')), (2, 1))
        for email in (matches, finds):  # both have those two lit up in the picture
            self.assertIn("/static/email/wagon-2.jpg", email["html"])
            self.assertIn("Unsubscribe from everything", email["html"])

    def test_every_picture_an_email_can_show_exists(self):
        # A model for every shape, and then two shapes at once.
        models = {shape: ("", name) for name, shape in car_shapes._ANY_MAKE.items()} | {"sedan": ("", "")}
        cars = [[(*model, count)] for model in models.values() for count in range(6)]
        cars += [[(*models["pickup"], count), (*models["van"], 1)] for count in range(1, 6)]
        for lit in cars:
            picture = re.search(r"/static/email/[\w.-]+", render_outreach_html("", "", "", "", lit=lit))[0]
            with self.subTest(picture), self.app.test_client().get(picture) as response:
                self.assertEqual(response.status_code, 200)

    def test_the_daily_summary_counts_the_whole_day(self):
        self.turn_on(self.sign_up(), "daily_summary")
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"))
        self.check(send_summary=True, boise=FakeYard("2004 SUBARU OUTBACK"))
        self.assertIn("We checked 1 car this morning.", self.emails[0]["text"])
        self.assertEqual(self.sent_to("dana@example.com"), ["1 new car since yesterday"])

    def test_the_daily_summary_never_repeats_yesterdays_cars(self):
        self.turn_on(self.sign_up(), "daily_summary", summary_car_list="on")
        names, sent = [], []
        monday = db.today()

        def check(day, *new, by_hand=False, **settings):
            names.extend(new)
            date = monday + timedelta(days=day)
            with mock.patch("scrape_job.today", lambda: date):
                if by_hand:
                    send_daily_summary(**settings)
                else:
                    self.check(boise=FakeYard(*names), **settings)
            sent[:] = [set(re.findall(r"MODEL\d", email["text"])) for email in self.emails if email["to"] == "dana@example.com"]
            self.emails.clear()

        check(0, "2004 SUBARU MODEL1", send_summary=True)
        self.assertEqual(sent, [{"MODEL1"}])
        check(0, "2004 SUBARU MODEL2")                       # Monday afternoon, after the summary
        check(1, "2004 SUBARU MODEL3", send_summary=True)
        self.assertEqual(sent, [{"MODEL2", "MODEL3"}])
        check(1, by_hand=True)                               # sent again on Tuesday, it's the same list
        self.assertEqual(sent, [{"MODEL2", "MODEL3"}])
        check(1, "2004 SUBARU MODEL4")
        check(1, by_hand=True, only=self.user_id())          # a copy for one person doesn't count
        self.assertEqual(sent, [{"MODEL2", "MODEL3", "MODEL4"}])
        self.failing = {"*"}
        check(2, "2004 SUBARU MODEL5", send_summary=True)    # Wednesday's reaches nobody
        self.failing = set()
        check(3, send_summary=True)
        self.assertEqual(sent, [{"MODEL4", "MODEL5"}])
        check(4, send_summary=True)
        self.assertEqual(sent, [set()])

    def test_the_daily_summary_lists_the_cars_unless_they_turn_it_off(self):
        browser = self.sign_up()
        cars = {"boise": FakeYard("2004 SUBARU OUTBACK"), "nampa": FakeYard("1999 HONDA CIVIC", "2001 FORD F-150")}
        for setting, listed in ((None, True), ({}, False), ({"summary_car_list": "on"}, True)):
            if setting is None:  # someone from before there was a list, who's never touched it
                conn = db.get_connection()
                conn.cursor().execute("ALTER TABLE users DROP COLUMN summary_car_list")
                conn.cursor().execute("UPDATE users SET notify_daily_summary = 1")
                conn.commit()
                conn.close()
                db.initialize_database()
            else:  # the summary covers every yard, whichever ones they picked
                self.turn_on(browser, "daily_summary", preferred_yards=NAMPA, **setting)
            self.assertEqual("checked" in browser.get("/settings").text.split('name="summary_car_list"')[1][:10], listed)
            self.check(send_summary=True, **cars)
            email, = (email for email in self.emails if email["to"] == "dana@example.com")
            self.assertEqual(self.sent_to("dana@example.com"), ["3 new cars since yesterday"])
            for name in ("2004 Subaru Outback", "1999 Honda Civic", "2001 Ford F-150"):
                self.assertEqual((name in email["html"], name in email["text"]), (listed, listed))

    def test_the_weekly_email_knows_who_visited(self):
        browser = self.sign_up()
        self.sign_up("riley@example.com")
        # Both signed up two weeks ago and never logged out. Dana came back today.
        conn = db.get_connection()
        long_ago = datetime.now(timezone.utc) - timedelta(days=14)
        conn.cursor().execute(db._q("UPDATE login_log SET logged_in_at = ?"), (long_ago.isoformat(),))
        conn.commit()
        conn.close()
        with browser.session_transaction() as session:
            session["last_visit"] = str(long_ago.date())
        browser.get("/dashboard")

        weekly_digest.send_weekly_digest()
        self.assertEqual(self.sent_to("dana@example.com"), ["How's YardWatch working for you?"])
        self.assertEqual(self.sent_to("riley@example.com"), ["We're still watching for your cars"])


class SendSummaryTests(SiteTest):
    """The box on the admin page that sends the daily summary by hand."""

    def setUp(self):
        super().setUp()
        self.owner = self.sign_up("owner@example.com")
        with mock.patch.dict(os.environ, OWNER_EMAIL="owner@example.com"):
            db.initialize_database()
        self.turn_on(self.sign_up(), "daily_summary", summary_car_list="on")
        self.sign_up("riley@example.com")  # never turned it on
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"), nampa=FakeYard("1999 HONDA CIVIC"))
        self.emails.clear()
        for patch in (mock.patch.object(summary, "_lock", threading.Lock()), mock.patch.object(summary, "_last", {})):
            patch.start()
            self.addCleanup(patch.stop)
        # The background send waits here until a test runs it.
        patch = mock.patch("web.summary.threading.Thread")
        self.thread = patch.start()
        self.addCleanup(patch.stop)

    def press(self, to, last="", browser=None):
        return (browser or self.owner).post("/admin/summary", data={"to": to, "last": last}, follow_redirects=True).text

    def finish(self):
        self.thread.call_args.kwargs["target"]()

    def test_to_the_owner_alone(self):
        self.assertIn("On its way to owner@example.com.", self.press("me"))  # even with their own summary off
        [email] = self.emails
        self.assertEqual((email["to"], email["subject"]), ("owner@example.com", "2 new cars since yesterday"))
        self.assertIn("We checked 2 cars today.", email["text"])
        self.assertIn("1999 Honda Civic", email["html"])
        self.assertNotIn("On its way", self.owner.get("/admin").text)
        self.failing = {"*"}
        self.assertIn("That didn’t send.", self.press("me"))

    def test_to_everyone_who_has_it_on(self):
        self.assertIn("Sending it to 1 person now.", self.press("everyone"))
        self.press("everyone")  # while it's going out
        self.finish()
        self.press("everyone")  # from a page that hasn't heard that it went
        self.assertEqual(self.thread.call_count, 1)
        [email] = self.emails
        self.assertEqual(email["to"], "dana@example.com")
        self.assertIn("2004 Subaru Outback", email["html"])

        page = self.owner.get("/admin").text
        self.assertIn("Sent to 1 person just now.", page)
        self.failing = {"*"}
        self.press("everyone", last=re.search(r'name="last" value="(.+?)"', page)[1])  # on purpose
        self.finish()
        self.assertEqual(self.thread.call_count, 2)
        self.assertIn("It didn’t go out just now.", self.owner.get("/admin").text)

    def test_nobody_else_can_send_it(self):
        admin = self.log_in("riley@example.com")
        db.set_admin_status(self.user_id("riley@example.com"), True)
        for browser in (admin, self.log_in(), self.app.test_client()):
            for to in ("me", "everyone"):
                self.press(to, browser=browser)
        self.assertEqual((self.emails, self.thread.call_count), ([], 0))
        self.assertNotIn('id="summary"', admin.get("/admin").text)


class SearchTests(SiteTest):
    CARS = [
        "2004 SUBARU OUTBACK", "2005 SUBARU OUTBACK", "2008 SUBARU LEGACY", "2004 FORD F-150", "1998 HONDA CIVIC",
        "2003 HONDA CR-V", "2006 CHEVROLET SILVERADO 1500", "2003 CHRYSLER TOWN & COUNTRY", "2002 VOLKSWAGEN JETTA",
    ]

    def test_what_people_type(self):
        db.save_vehicles(NAMPA, [car(name, row=str(20 + number)) for number, name in enumerate(self.CARS)], "2026-12-28")
        for query, expected in {
            "2004 subaru outback": ["2004 OUTBACK", "2005 OUTBACK"],  # and a year either side
            "Outbacks": ["2004 OUTBACK", "2005 OUTBACK"],
            "f150": ["2004 F-150"],
            "Ford F 150": ["2004 F-150"],
            "crv": ["2003 CR-V"],
            "cr-v": ["2003 CR-V"],
            "chevy silverado 1500": ["2006 SILVERADO 1500"],
            "1500": ["2006 SILVERADO 1500"],
            "town and country": ["2003 TOWN & COUNTRY"],
            "town & country": ["2003 TOWN & COUNTRY"],
            "vw jetta": ["2002 JETTA"],
            "'98 civic": ["1998 CIVIC"],
            "’98 civic": ["1998 CIVIC"],
            "03 cr-v": ["2003 CR-V"],
            "2005-2008 subaru": ["2005 OUTBACK", "2008 LEGACY"],
            "row 24": ["1998 CIVIC"],
            "jetta in nampa": ["2002 JETTA"],
            "jetta in boise": [],
            "&": [],
            "100%": [],
        }.items():
            with self.subTest(query):
                found = [f"{year} {model}" for year, _, model, _, _, _ in db.search_vehicles(query)]
                self.assertCountEqual(found, expected)
        # The year they asked for is on top, even though the 2005 is newer here.
        self.assertEqual(db.search_vehicles("2004 outback")[0][0], "2004")


class YardPictureTests(SiteTest):
    def test_each_car_gets_its_own_shape(self):
        for shape, cars in {
            "pickup": ["FORD F-150", "FORD F150", "FORD EXPLORER SPORT TRAC", "CHEVROLET C/K 1500", "RAM 1500", "MAZDA B2300", "NISSAN TRUCK"],
            "van": ["FORD E-150", "FORD TRANSIT CONNECT", "DODGE RAM 1500 VAN", "GMC SAFARI", "NISSAN NV200"],
            "minivan": ["CHRYSLER TOWN & COUNTRY", "DODGE GRAND CARAVAN", "MAZDA MAZDA5", "CHEVROLET LUMINA APV"],
            "suv": ["CHEVROLET S10 BLAZER", "JEEP GRAND CHEROKEE", "TOYOTA 4RUNNER", "MERCEDES-BENZ ML320"],
            "crossover": ["HONDA CR-V", "BMW X5", "LEXUS RX300", "INFINITI QX60"],
            "wagon": ["SUBARU LEGACY OUTBACK", "FORD TAURUS WAGON", "VOLVO 240"],
            "coupe": ["HONDA CIVIC DEL SOL", "NISSAN 350Z", "PONTIAC TRANS AM", "FORD ESCORT ZX2"],
            "hatch": ["MINI COOPER S", "SCION XB", "TOYOTA PRIUS V"],
            "fullsize": ["FORD CROWN VICTORIA", "CHRYSLER 300C", "OLDSMOBILE 88"],
            "jeep": ["JEEP WRANGLER", "JEEP CJ-7"],
            "beetle": ["VOLKSWAGEN NEW BEETLE"],
            "sedan": ["HONDA CIVIC", "MAZDA MAZDA3", "MERCEDES-BENZ E350", "BMW 325I", "FORD TAURUS", "FORD SOMETHING NEW", "FORD &"],
        }.items():
            for name in cars:
                with self.subTest(name):
                    self.assertEqual(car_shapes.car_shape(*name.split(" ", 1)), shape)

    def test_every_shape_has_a_drawing(self):
        with open(os.path.join(self.app.static_folder, "site", "cars.js"), encoding="utf-8") as script:
            drawn = set(re.findall(r"^    (\w+): \{$", script.read(), re.MULTILINE))
        shapes = {"sedan", *car_shapes._ANY_MAKE.values()}.union(*(names.values() for names in car_shapes._ONE_MAKE.values()))
        self.assertEqual(shapes, drawn)

    def test_the_picture_has_one_car_for_every_vehicle(self):
        db.save_vehicles(BOISE, [car("2004 SUBARU OUTBACK"), car("2004 FORD F-150", row="13"), car("2005 FORD F-150", row="14")], "2026-12-28")
        browser = self.app.test_client()
        self.assertIn('data-cars="pickup 2, wagon 1"', browser.get("/").text)
        self.assertEqual(browser.get("/api/counts/FORD").json, {"F-150": {"shape": "pickup", "years": {"2004": 1, "2005": 1}}})
        self.assertIn(["2004", "SUBARU", "OUTBACK", 1, "wagon"], browser.get("/api/cars").json)
        # The picture on the sign-up page lights up the cars they asked about.
        signup = browser.get("/start?make=FORD&model=F-150&year_from=2005", follow_redirects=True).text
        self.assertTrue('data-lit="pickup 1"' in signup)


class WalkListTests(SiteTest):
    def walk(self, browser, yard="boise"):
        """[(row, car, checked off?), ...] as the page lists them."""
        html = browser.get(f"/walk/{yard}").text
        stops = re.findall(r'<li class="stop">.*?</small>(.*?)</span>(.*?)</ul>', html, re.DOTALL)
        return [
            (row, re.sub(r"<.*?>", "", name), " checked" in box)
            for row, cars in stops for box, name in re.findall(r"(<input .*?>)\s*<b>(.*?)</b>", cars)
        ]

    def setUp(self):
        super().setUp()
        db.save_vehicles(BOISE, [
            car("2004 SUBARU OUTBACK", row="112"), car("2006 SUBARU OUTBACK", row="9"), car("2014 FORD F-150", row="9"),
            car("2005 SUBARU OUTBACK", row=""), car("1998 HONDA CIVIC", row="3"), car("1999 SUBARU OUTBACK", row="20"),
        ], "2026-12-28")
        db.save_vehicles(NAMPA, [car("2005 SUBARU OUTBACK", row="7")], "2026-12-28")
        self.browser = self.sign_up()
        self.browser.post("/watchlist/add", data={"make": "SUBARU", "model": "OUTBACK", "year_from": "2003", "year_to": "2007"})
        self.browser.post("/watchlist/add", data={"make": "FORD", "model": ""})

    def test_your_cars_in_the_order_you_walk(self):
        self.assertEqual(self.walk(self.browser), [
            ("9", "2014 Ford F-150", False), ("9", "2006 Subaru Outback", False),
            ("112", "2004 Subaru Outback", False), ("?", "2005 Subaru Outback", False),
        ])
        self.assertEqual(self.walk(self.browser, "nampa"), [("7", "2005 Subaru Outback", False)])
        self.assertEqual(self.browser.get("/walk/atlantis").status_code, 404)
        yards = re.findall(r'href="/walk/([\w-]+)".*?class="walk-count"><b>(\d+)', self.browser.get("/walk").text, re.DOTALL)
        self.assertEqual(yards, [("boise", "4"), ("nampa", "1")])

    def test_checking_one_off_can_be_sent_twice(self):
        truck = next(vehicle[0] for vehicle in db.get_explore_vehicles(self.user_id(), "", make="FORD"))
        for on, checked in (("1", True), ("1", True), ("", False), ("", False), ("1", True)):
            self.assertEqual(self.browser.post(f"/spotted/{truck}", data={"on": on}).json["spotted"], checked)
            self.assertEqual(self.walk(self.browser)[0], ("9", "2014 Ford F-150", checked))
        # Nobody else sees your checks.
        riley = self.sign_up("riley@example.com")
        riley.post("/watchlist/add", data={"make": "FORD", "model": ""})
        self.assertEqual(self.walk(riley), [("9", "2014 Ford F-150", False)])


class FeedbackTests(SiteTest):
    def test_feedback_reaches_the_owner(self):
        browser = self.sign_up()
        self.emails.clear()
        page = browser.post("/feedback", data={"broke": "  ", "useful": "9"}, follow_redirects=True).text
        self.assertIn("Answer at least one question", page)
        self.assertEqual((db.get_feedback(), self.emails), ([], []))

        page = browser.post("/feedback", data={"useful": "4", "missing": "Text <b>alerts</b>\r\nplease"}, follow_redirects=True).text
        self.assertIn("Got it. Thank you.", page)
        self.assertEqual(db.get_feedback()[0][4:], (4, None, None, "Text <b>alerts</b>\nplease", None, None))
        [mail] = self.emails
        self.assertEqual((mail["to"], mail["reply_to"]), ("owner@example.com", "dana@example.com"))
        self.assertIn("4 of 5", mail["text"])
        self.assertIn("Text &lt;b&gt;alerts&lt;/b&gt;<br>please", mail["html"])

        # One person can't fill the inbox, but nothing they send is lost.
        for _ in range(9):
            browser.post("/feedback", data={"other": "Again"})
        self.assertEqual((len(self.emails), len(db.get_feedback())), (5, 10))
        # And it goes when their account does.
        browser.post("/account/delete")
        self.assertEqual(db.get_feedback(), [])


class AccountTests(SiteTest):
    def test_signing_up_works_while_email_is_down(self):
        self.failing = {"*"}
        browser = self.sign_up()
        self.assertEqual(browser.get("/dashboard").status_code, 200)

    def test_forgot_password_says_the_same_to_everyone(self):
        self.sign_up()
        for self.failing in (set(), {"*"}):
            answers = [
                re.sub(r"\s+", " ", self.app.test_client().post("/forgot-password", data={"email": email}, follow_redirects=True).text)
                for email in ("dana@example.com", "stranger@example.com")
            ]
            self.assertEqual(*answers)
        self.assertEqual(self.sent_to("dana@example.com"), ["Reset your YardWatch password"])

    def test_admin_access_changes_right_away(self):
        browser = self.sign_up()
        for allowed, status in ((True, 200), (False, 302)):
            db.set_admin_status(self.user_id(), allowed)
            self.assertEqual(browser.get("/admin").status_code, status)

    def test_a_new_password_logs_out_every_other_device(self):
        this_one, other = self.sign_up(), self.log_in()
        self.assertEqual(other.get("/dashboard").status_code, 200)
        this_one.post("/settings/change-password", data={
            "current_password": "long-enough", "new_password": "even-longer-now", "confirm_new_password": "even-longer-now",
        })
        self.assertEqual(this_one.get("/dashboard").status_code, 200)
        self.assertEqual(other.get("/dashboard").status_code, 302)
        self.assertEqual(self.log_in(password="even-longer-now").get("/dashboard").status_code, 200)

    def test_short_passwords_are_refused(self):
        self.sign_up(password="short")
        self.assertIsNone(db.get_user_by_email("dana@example.com"))

    def test_deleting_an_account_forgets_the_person(self):
        db.add_prospect("dana@example.com", "landing", "2026-12-28")
        code = db.generate_invite_code_for_email("dana@example.com", "2026-12-28")
        this_one = self.sign_up(invite_code=code)
        other = self.log_in()
        this_one.post("/account/delete")
        self.assertEqual(other.get("/settings").status_code, 302)
        self.assertIsNone(db.get_user_by_email("dana@example.com"))
        self.assertIsNone(db.get_prospect_status("dana@example.com"))
        self.assertNotIn("dana", str(db.get_invite_codes()))
        self.assertFalse(db.redeem_invite_code(code, "riley@example.com", "2026-12-29"))  # still used up

    def test_deleting_an_account_keeps_an_unsubscribe(self):
        prospect, _ = db.add_prospect("dana@example.com", "landing", "2026-12-28")
        db.unsubscribe_by_token(prospect["token"])
        self.sign_up().post("/account/delete")
        self.assertTrue(db.get_prospect_status("dana@example.com")["unsubscribed"])

    def test_gmails_unsubscribe_button(self):
        self.turn_on(self.sign_up(), "recently_found")
        self.check(boise=FakeYard("2004 SUBARU OUTBACK"))
        headers = next(email["headers"] for email in self.emails if email["to"] == "dana@example.com")
        self.assertEqual(headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        link = headers["List-Unsubscribe"].strip("<>").removeprefix("https://yard-watch.com")
        self.assertEqual(self.app.test_client().post(link, data={"List-Unsubscribe": "One-Click"}).status_code, 200)
        self.sent_to("dana@example.com")
        self.check(boise=FakeYard("2004 SUBARU OUTBACK", "1999 HONDA CIVIC"))
        self.assertEqual(self.sent_to("dana@example.com"), [])

    def test_the_owner_setting(self):
        browser = self.sign_up("owner@example.com")
        self.assertEqual(browser.get("/admin").status_code, 302)
        for setting in (" Owner@Example.com ", ""):  # and it's remembered once it's blank again
            with mock.patch.dict(os.environ, OWNER_EMAIL=setting):
                db.initialize_database()
            self.assertEqual(browser.get("/admin").status_code, 200)
            self.assertEqual(browser.get("/admin/outreach").status_code, 200)

    def test_the_log_in_cookie_stays_off_cached_files(self):
        browser = self.sign_up()
        for path in ("/static/site/base.css?v=1", "/api/counts/SUBARU", "/api/cars"):
            with self.subTest(path), browser.get(path) as response:
                self.assertIn("public", response.headers["Cache-Control"])
                self.assertNotIn("Set-Cookie", response.headers)
                self.assertNotIn("Cookie", response.headers.get("Vary", ""))

    def test_checking_off_a_car_that_has_left(self):
        browser = self.sign_up()
        self.assertEqual(browser.post("/spotted/12345", data={"on": "1"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
