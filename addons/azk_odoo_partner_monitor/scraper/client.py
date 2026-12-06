"""Download pages from odoo.com politely.

- It introduces itself with an honest User-Agent instead of pretending to be a browser.
- It waits between requests, so the website is never flooded. The wait also
  holds between clients that share a pacer, as the scheduled jobs do.
- It retries temporary failures with growing pauses, and follows the
  website's own "Retry-After" instructions.
- It never requests links with a query string: robots.txt disallows the
  "?country_id=" links, and the same pages load without it.
"""
import threading
import time
from dataclasses import dataclass

import requests

from . import parsers

BASE_URL = parsers.BASE_URL
USER_AGENT = 'azk-odoo-partner-monitor/1.0 (Odoo developer assessment)'
HEADERS = {'User-Agent': USER_AGENT, 'Accept-Language': 'en-US,en;q=0.8'}
TEMPORARY_ERRORS = {429, 500, 502, 503, 504}
LONGEST_RETRY_AFTER = 120  # seconds


class FetchError(Exception):
    """A page could not be downloaded, even after retrying."""


class Pacer:
    """Remembers when the last request left, for every client that shares it.

    The scheduled jobs make a new client each time Odoo calls them, so the pause
    must outlive a client. The lock also keeps two jobs running at the same time
    from sending their requests together.
    """

    def __init__(self):
        self._last_request_at = None
        self._lock = threading.Lock()

    def wait(self, delay, sleep, clock):
        with self._lock:
            if self._last_request_at is not None:
                remaining = delay - (clock() - self._last_request_at)
                if remaining > 0:
                    sleep(remaining)
            self._last_request_at = clock()


@dataclass(frozen=True)
class CountryPartners:
    partners: tuple
    ignored: tuple
    pages_read: int


class OdooWebsiteClient:

    def __init__(self, session=None, delay=1.0, timeout=30, retries=3, backoff=5.0,
                 sleep=time.sleep, clock=time.monotonic, pacer=None):
        """``sleep`` and ``clock`` can be replaced, so tests run without real waiting."""
        self.session = session or requests.Session()
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self.backoff = backoff
        self.sleep = sleep
        self.clock = clock
        self.pacer = pacer or Pacer()
        self._deadline = None

    def set_time_limit(self, seconds):
        """Give the next requests a time budget, in seconds (None: no limit).

        Past it, a page fails like an unreachable website. The scheduled jobs set one
        for each country or partner, so a slow website makes that item fail and be
        retried later, instead of making the whole job overrun Odoo's time limit.
        """
        self._deadline = None if seconds is None else self.clock() + seconds

    def get(self, path):
        """Return the HTML of a page of odoo.com, given its path (for example "/partners")."""
        if '?' in path or '#' in path:
            raise ValueError(f"Links with a query string are never requested: {path}")
        url = BASE_URL + path
        for attempt in range(self.retries + 1):
            self.pacer.wait(self.delay, self.sleep, self.clock)
            if self._out_of_time():
                raise FetchError(f"{url} was not requested: the time limit was reached.")
            try:
                response = self.session.get(url, headers=HEADERS, timeout=self.timeout)
            except requests.RequestException as error:
                problem, retry_after = str(error), None
            else:
                if 200 <= response.status_code < 300:
                    return response.text
                if response.status_code not in TEMPORARY_ERRORS:
                    raise FetchError(f"{url} answered HTTP {response.status_code}.")
                problem, retry_after = f"HTTP {response.status_code}", _retry_after(response)
            if attempt == self.retries:
                raise FetchError(f"{url} failed {attempt + 1} times. Last problem: {problem}")
            pause = retry_after or self.backoff * (attempt + 1)
            if self._out_of_time(after=pause):
                raise FetchError(f"{url} failed {attempt + 1} times before the time limit. Last problem: {problem}")
            self.sleep(pause)
        raise AssertionError("unreachable")

    def country_list(self):
        return parsers.parse_countries(self.get('/partners'))

    def country_page(self, country_odoo_id, page=1):
        path = f'/partners/country/{int(country_odoo_id)}'
        if page > 1:
            path += f'/page/{int(page)}'
        return parsers.parse_country_page(self.get(path))

    def country_partners(self, country_odoo_id):
        """Return every partner of a country, reading all of its pages."""
        first_page = self.country_page(country_odoo_id)
        kept, ignored = parsers.split_country_cards(first_page.cards, country_odoo_id)
        if not kept:
            # The website's fallback for a country without partners. Its pager covers
            # every partner in the world, so it must not be followed.
            return CountryPartners(partners=(), ignored=tuple(ignored), pages_read=1)

        # Keyed by ID: partners can move between pages while we read, and appear twice.
        partners = {card.odoo_id: card for card in kept}
        for page in range(2, first_page.page_count + 1):
            page_kept, page_ignored = parsers.split_country_cards(
                self.country_page(country_odoo_id, page).cards, country_odoo_id)
            partners.update((card.odoo_id, card) for card in page_kept)
            ignored.extend(page_ignored)
        return CountryPartners(
            partners=tuple(partners.values()), ignored=tuple(ignored), pages_read=first_page.page_count)

    def partner_references(self, partner_url):
        """Return the references of a partner, given the URL of its page on odoo.com."""
        prefix = BASE_URL + '/partners/'
        if not partner_url.startswith(prefix):
            raise ValueError(f"Not a partner page of odoo.com: {partner_url}")
        return parsers.parse_partner_references(self.get(partner_url[len(BASE_URL):]))

    def _out_of_time(self, after=0):
        return self._deadline is not None and self.clock() + after >= self._deadline


def _retry_after(response):
    value = response.headers.get('Retry-After', '')
    return min(float(value), LONGEST_RETRY_AFTER) if value.isdigit() else None
