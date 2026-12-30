import io
import socket
import unittest
from contextlib import redirect_stdout
from http.client import IncompleteRead
from unittest.mock import patch
from urllib.error import HTTPError, URLError
import station as s


class FeedRecovery(unittest.TestCase):
    url = "https://example.org/news?key=private-marker"

    def setUp(self):
        self.pause = self.enterContext(patch.object(s.time, "sleep"))
        self.log = self.enterContext(redirect_stdout(io.StringIO()))

    def test_sitemap_refresh_cannot_revive_older_report(self):
        report = "https://www.iomtoday.co.im/sport/motor-sport/jack-keenan-wins-west-kimmeragh-boxing-day-enduro-for-second-year-1667775"
        other = "https://www.iomtoday.co.im/news/council-update-1234567"
        def row(link, title):
            return (f"<url><loc>{link}</loc><news:news><news:title>{title}</news:title>"
                    "<news:publication_date>2026-12-28T13:24:11Z</news:publication_date></news:news></url>")
        raw = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
               'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
               + row(report, "Results from the annual motor sport event")
               + row(other, "Local authority discusses changes to park opening hours")
               + "</urlset>").encode()
        feeds = {"Isle of Man Today": s.FEEDS["Isle of Man Today"]}
        with patch.object(s, "FEEDS", feeds), patch.object(s, "read_feed", return_value=raw):
            items, _ = s.news(s.sitemap_timestamp("2026-12-28T14:00:00Z"))
            self.assertEqual([(a["url"], a["date"]) for a in items],
                             [(other, "2026-12-28"), (report, "2026-12-27")])
            items, _ = s.news(s.sitemap_timestamp("2026-12-29T02:00:00Z"))
            self.assertEqual([a["url"] for a in items], [other])

    def test_december_sitemap_refresh_uses_article_time_for_order_and_expiry(self):
        # Original publication times confirmed by the bylines and datePublished.
        cases = [
            ("https://www.iomtoday.co.im/news/douglas-eatery-closes-due-to-rising-costs-1739685",
             "2026-12-28T10:10:00Z"),
            ("https://www.iomtoday.co.im/sport/football/new-fa-womens-manager-names-first-squad-1743724",
             "2026-12-28T11:20:41Z"),
            ("https://www.iomtoday.co.im/news/business/public-health-isle-of-man-wins-national-research-award-1754109",
             "2026-12-28T14:47:02Z"),
            ("https://www.iomtoday.co.im/news/freedom-of-information-victory-over-isle-of-man-school-report-1083928",
             "2026-12-29T05:00:30Z"),
        ]
        control = "https://www.iomtoday.co.im/news/new-park-1234567"
        refreshed = "2026-12-29T11:00:00Z"
        titles = ["Restaurant closes its doors in Douglas", "Football team names first squad",
                  "Research award for public health staff", "School report released after review",
                  "Community park opens this week"]
        rows = "".join(
            f"<url><loc>{url}</loc><news:news><news:title>{titles[i]}</news:title>"
            f"<news:publication_date>{refreshed}</news:publication_date></news:news></url>"
            for i, url in enumerate([url for url, _ in cases] + [control]))
        raw = ('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
               'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">'
               + rows + "</urlset>").encode()
        feeds = {"Isle of Man Today": s.FEEDS["Isle of Man Today"]}
        with patch.object(s, "FEEDS", feeds), patch.object(s, "read_feed", return_value=raw):
            items, _ = s.news(s.sitemap_timestamp("2026-12-29T12:00:00Z"))
            expected = [(control, refreshed), *reversed(cases)]
            self.assertEqual([(a["url"], a["date"], a["stamp"]) for a in items],
                             [(u, d[:10], s.sitemap_timestamp(d)) for u, d in expected])
            items, _ = s.news(s.sitemap_timestamp("2026-12-30T04:00:00Z"))
            self.assertEqual([a["url"] for a in items], [control, cases[-1][0]])

    def test_once(self):
        for exc in (TimeoutError(), URLError(ConnectionResetError()), IncompleteRead(b""),
                    HTTPError(self.url, 503, "busy", {}, None),
                    URLError(socket.gaierror(socket.EAI_AGAIN, "temporary"))):
            with self.subTest(exc=type(exc)), patch.object(s, "read_public", side_effect=[exc, b"ok"]) as fetch:
                self.pause.reset_mock()
                self.assertEqual(s.read_feed(self.url, 30), b"ok")
                self.assertEqual([c.args for c in fetch.call_args_list], [(self.url, 30)] * 2)
                self.pause.assert_called_once_with(2)
        self.assertNotIn("private-marker", self.log.getvalue())

    def test_permanent_or_policy_failure(self):
        for exc in (ValueError("Oversize response"), ValueError("Unexpected source redirect"),
                    URLError("denied"), HTTPError(self.url, 403, "denied", {}, None),
                    HTTPError(self.url, 429, "throttled", {}, None),
                    HTTPError(self.url, 503, "busy", {"retry-after": "60"}, None)):
            with self.subTest(exc=type(exc)), patch.object(s, "read_public", side_effect=exc) as fetch:
                with self.assertRaises(type(exc)):
                    s.read_feed(self.url, 30)
                fetch.assert_called_once_with(self.url, 30)
        self.pause.assert_not_called()
        self.assertNotIn("private-marker", self.log.getvalue())

    def test_persistent_failure_not_counted(self):
        with patch.object(s, "DOCUMENTS", {"test": self.url}), patch.object(s, "read_public", side_effect=TimeoutError) as fetch:
            feeds = []
            self.assertEqual(s.records_for_day("2026-12-21", feeds), [])
            self.assertEqual(feeds, [])
            self.assertEqual(fetch.call_count, 2)

    def test_documents_and_island_index(self):
        with patch.object(s, "DOCUMENTS", {"test": self.url}), patch.object(s, "read_public", side_effect=[TimeoutError(), b"<rss><channel/></rss>"]):
            feeds = []
            s.records_for_day("2026-12-21", feeds)
            self.assertEqual(feeds, ["test"])
        with patch.object(s, "WORLD", {}), patch.object(s, "ISLAND_DESK", {"town": self.url}), patch.object(s, "island_rows", return_value=[{"url": self.url}]), patch.object(s, "read_public", side_effect=[TimeoutError(), b"ok"]):
            feeds = []
            self.assertEqual(s.wider_desk(0, feeds), ([], [{"url": self.url}]))
            self.assertEqual(feeds, ["town"])

    def test_classification(self):
        import ssl
        from email.message import Message
        message = Message()
        message["retry-after"] = "45"
        for error in (URLError(socket.gaierror(socket.EAI_NONAME, "unknown")),
                      URLError(ssl.SSLCertVerificationError()), HTTPError(self.url, 503, "", message, None)):
            with self.subTest(error=type(error)), patch.object(s, "read_public", side_effect=error) as fetch:
                with self.assertRaises(type(error)):
                    s.read_feed(self.url, 30)
                fetch.assert_called_once_with(self.url, 30)
                self.assertFalse(s._feed_error(error)[0])
        self.pause.assert_not_called()

    def test_retry_budget(self):
        with patch.object(s, "DOCUMENTS", {str(i): self.url for i in range(3)}), patch.object(s.time, "monotonic", return_value=89), patch.object(s, "read_public", side_effect=TimeoutError) as fetch:
            feeds = []
            self.assertEqual(s.records_for_day("2026-12-21", feeds, retry_before=90), [])
            self.assertEqual(feeds, [])
            self.assertEqual(fetch.call_count, 3)
            self.pause.assert_not_called()

    def test_two_failures(self):
        with patch.object(s, "read_public", side_effect=TimeoutError) as fetch:
            with self.assertRaises(TimeoutError):
                s.read_feed(self.url, 30)
            self.assertEqual(fetch.call_count, 2)
            self.pause.assert_called_once_with(2)

    def test_concurrent_main_feed(self):
        with patch.object(s, "FEEDS", {"one": self.url, "two": self.url}), patch.object(s, "read_public", side_effect=TimeoutError) as fetch:
            with self.assertRaises(ValueError):
                s.news(0, retry_before=0)
            self.assertEqual(fetch.call_count, 2)
            self.pause.assert_not_called()

    def test_wider_budget(self):
        with patch.object(s, "WORLD", {}), patch.object(s, "ISLAND_DESK", {"town": self.url}), patch.object(s.time, "monotonic", return_value=89), patch.object(s, "read_public", side_effect=TimeoutError) as fetch:
            feeds = []
            self.assertEqual(s.wider_desk(0, feeds, retry_before=90), ([], []))
            self.assertEqual(feeds, [])
            fetch.assert_called_once_with(self.url, 2000000)
            self.pause.assert_not_called()

    def test_shared_deadline(self):
        import ast
        import inspect
        main = ast.parse(inspect.getsource(s.main))
        assignments = [node for node in ast.walk(main) if isinstance(node, ast.Name)
                       and node.id == "retry_before" and isinstance(node.ctx, ast.Store)]
        self.assertEqual(len(assignments), 1)
        for name in ("news", "records_for_day", "wider_desk"):
            calls = [node for node in ast.walk(main) if isinstance(node, ast.Call)
                     and isinstance(node.func, ast.Name) and node.func.id == name]
            self.assertEqual(len(calls), 1)
            self.assertEqual([ast.unparse(k.value) for k in calls[0].keywords
                              if k.arg == "retry_before"], ["retry_before"])

    def test_text_reason_is_private(self):
        self.assertEqual(s._feed_error(URLError(self.url)), (False, "URLError"))
