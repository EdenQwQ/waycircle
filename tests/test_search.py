import base64
import http.client
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from queue import Queue
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from waycircle import search


class SearchTests(unittest.TestCase):
    @patch("waycircle.search._open")
    def test_one_use_browser_form(self, launch):
        # Load the page like xdg-open would, without contacting Google.
        urls = Queue()

        def open_page(url):
            urls.put(url)
            return Mock(**{"poll.return_value": 0})

        launch.side_effect = open_page
        crop = b"selected pixels only"
        with ThreadPoolExecutor() as pool:
            job = pool.submit(search.open_lens, crop, timeout=3)
            link = urlsplit(urls.get(timeout=2))
            self.assertEqual(link.hostname, "127.0.0.1")
            self.assertFalse(link.query)
            self.assertNotIn(base64.b64encode(crop).decode(), link.path)
            with closing(http.client.HTTPConnection(link.netloc, timeout=2)) as client:
                for path, host in (("/", link.netloc), (link.path, "example.com")):
                    client.request("GET", path, headers={"Host": host})
                    response = client.getresponse()
                    self.assertEqual(response.status, 404)
                    self.assertNotIn(base64.b64encode(crop), response.read())
                client.request("GET", link.path)
                response = client.getresponse()
                self.assertEqual(response.status, 200)
                self.assertEqual(response.getheader("Cache-Control"), "no-store")
                self.assertEqual(response.getheader("Referrer-Policy"), "no-referrer")
                policy = response.getheader("Content-Security-Policy")
                self.assertIn("frame-ancestors 'none'", policy)
                page = response.read()
            job.result(timeout=2)
        launch.assert_called_once()
        self.assertIn(b'action="https://lens.google.com/v3/upload"', page)
        self.assertIn(b'method="post" enctype="multipart/form-data"', page)
        self.assertIn(b'name="encoded_image"', page)
        self.assertIn(base64.b64encode(crop), page)
        self.assertIn(b"form.submit()", page)
        with (
            closing(http.client.HTTPConnection(link.netloc, timeout=1)) as client,
            self.assertRaises(ConnectionRefusedError),
        ):
            client.connect()

    @patch("waycircle.search._open")
    def test_browser_failure_and_timeout(self, launch):
        launch.return_value.poll.return_value = 1
        with self.assertRaisesRegex(RuntimeError, "default browser"):
            search.open_lens(b"crop")
        launch.return_value.poll.return_value = 0
        with self.assertRaisesRegex(RuntimeError, "Copy & open"):
            search.open_lens(b"crop", timeout=0)

    @patch("waycircle.search.subprocess.Popen")
    @patch("waycircle.search.desktop.copy")
    def test_paste_opens_only_selected_site(self, copy, popen):
        popen.return_value.wait.return_value = 0
        for provider, url in (
            ("google", "https://www.google.com/imghp"),
            ("yandex", "https://yandex.com/images/"),
        ):
            with self.subTest(provider=provider):
                search.copy_and_open(b"crop", provider)
                copy.assert_called_once_with(b"crop", "image/png")
                popen.assert_called_once_with(["xdg-open", url], start_new_session=True)
                copy.reset_mock()
                popen.reset_mock()

    @patch("waycircle.search._open")
    @patch("waycircle.search.desktop.copy", side_effect=RuntimeError("clipboard unavailable"))
    def test_no_browser_if_copy_failed(self, copy, launch):
        with self.assertRaisesRegex(RuntimeError, "clipboard unavailable"):
            search.copy_and_open(b"crop", "google")
        launch.assert_not_called()
