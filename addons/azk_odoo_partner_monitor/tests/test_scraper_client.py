from pathlib import Path
from unittest.mock import Mock

import requests

from odoo.tests.common import BaseCase

from ..models.utils import new_client
from ..scraper.client import BASE_URL, USER_AGENT, FetchError, OdooWebsiteClient, Pacer

FIXTURES = Path(__file__).parent / 'fixtures'


def fake_response(status=200, text='<html></html>', headers=None):
    response = Mock(spec=requests.Response)
    response.status_code = status
    response.text = text
    response.headers = headers or {}
    return response


class FakeClock:
    """Replaces time: sleeping only moves the clock forward, so tests run instantly."""

    def __init__(self):
        self.now = 0.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class TestClient(BaseCase):

    def make_client(self, responses):
        self.clock = FakeClock()
        self.session = Mock(spec=requests.Session)
        self.session.get.side_effect = responses
        return OdooWebsiteClient(
            session=self.session, delay=1.0, retries=3, backoff=5.0,
            sleep=self.clock.sleep, clock=self.clock.monotonic)

    def requested_urls(self):
        return [call.args[0] for call in self.session.get.call_args_list]

    def test_sends_an_honest_user_agent_and_asks_for_english(self):
        client = self.make_client([fake_response(text='ok')])
        self.assertEqual(client.get('/partners'), 'ok')
        call = self.session.get.call_args
        self.assertEqual(call.args[0], BASE_URL + '/partners')
        self.assertEqual(call.kwargs['headers']['User-Agent'], USER_AGENT)
        self.assertTrue(call.kwargs['headers']['Accept-Language'].startswith('en'))
        self.assertTrue(call.kwargs['timeout'])

    def test_waits_between_requests(self):
        client = self.make_client([fake_response(), fake_response()])
        client.get('/partners')
        client.get('/partners')
        self.assertEqual(self.clock.sleeps, [1.0])

    def test_clients_sharing_a_pacer_keep_the_pause_between_them(self):
        # Each job run makes a new client: the pause must also hold from one run to the next.
        clock, pacer = FakeClock(), Pacer()
        session = Mock(spec=requests.Session)
        session.get.return_value = fake_response()
        for _run in range(2):
            OdooWebsiteClient(session=session, pacer=pacer, sleep=clock.sleep, clock=clock.monotonic).get('/partners')
        self.assertEqual(clock.sleeps, [1.0])

    def test_the_module_shares_one_pacer_per_server_process(self):
        self.assertIs(new_client().pacer, new_client().pacer)

    def test_a_slow_page_fails_at_the_time_limit(self):
        # Jobs give each country or partner a time limit, so Odoo never has to kill the job.
        client = self.make_client([fake_response(status=503)] * 4)
        client.set_time_limit(12)
        with self.assertRaisesRegex(FetchError, 'time limit'):
            client.get('/partners')
        self.assertEqual(self.session.get.call_count, 2)
        self.assertEqual(self.clock.sleeps, [5.0])  # the second pause (10 s) would pass the limit

    def test_no_request_starts_after_the_time_limit(self):
        client = self.make_client([fake_response(), fake_response()])
        client.set_time_limit(0.5)
        client.get('/partners')
        with self.assertRaisesRegex(FetchError, 'time limit'):
            client.get('/partners')  # the 1 second pause ends after the limit
        self.assertEqual(self.session.get.call_count, 1)

    def test_retries_temporary_errors_with_growing_pauses(self):
        client = self.make_client([
            fake_response(status=503),
            requests.ConnectionError('connection reset'),
            fake_response(text='ok'),
        ])
        self.assertEqual(client.get('/partners'), 'ok')
        self.assertEqual(self.session.get.call_count, 3)
        self.assertEqual(self.clock.sleeps, [5.0, 10.0])

    def test_follows_the_retry_after_header(self):
        client = self.make_client([fake_response(status=429, headers={'Retry-After': '7'}), fake_response()])
        client.get('/partners')
        self.assertEqual(self.clock.sleeps, [7.0])

    def test_gives_up_after_the_last_retry(self):
        client = self.make_client([fake_response(status=503)] * 4)
        with self.assertRaises(FetchError):
            client.get('/partners')
        self.assertEqual(self.session.get.call_count, 4)

    def test_does_not_retry_a_missing_page(self):
        client = self.make_client([fake_response(status=404)])
        with self.assertRaises(FetchError):
            client.get('/partners/gone-1')
        self.assertEqual(self.session.get.call_count, 1)

    def test_never_requests_links_with_a_query_string(self):
        # robots.txt disallows "?country_id=" links, so query strings are refused outright.
        client = self.make_client([])
        with self.assertRaises(ValueError):
            client.get('/partners/acme-1?country_id=64')
        self.session.get.assert_not_called()

    def test_only_fetches_partner_pages_from_odoo_com(self):
        client = self.make_client([])
        with self.assertRaises(ValueError):
            client.partner_references('https://example.com/partners/acme-1')
        self.session.get.assert_not_called()

    def test_reads_every_page_of_a_country_without_duplicates(self):
        page_1 = (FIXTURES / 'country_egypt_page_1.html').read_text(encoding='utf-8')
        page_2 = (FIXTURES / 'country_egypt_page_2.html').read_text(encoding='utf-8')
        # Page 1 says there are 11 pages. Pages 2 to 11 all return the same content here,
        # as if partners had moved between pages while we were reading.
        client = self.make_client([fake_response(text=page_1)] + [fake_response(text=page_2)] * 10)
        result = client.country_partners(64)
        self.assertEqual(self.requested_urls(), [BASE_URL + '/partners/country/64'] + [
            f'{BASE_URL}/partners/country/64/page/{page}' for page in range(2, 12)])
        self.assertEqual(result.pages_read, 11)
        self.assertEqual(len(result.partners), 40)
        self.assertEqual(result.ignored, ())

    def test_stops_after_the_first_page_of_an_empty_country(self):
        page = (FIXTURES / 'country_empty.html').read_text(encoding='utf-8')
        client = self.make_client([fake_response(text=page)])
        result = client.country_partners(8)
        self.assertEqual(self.session.get.call_count, 1)
        self.assertEqual(result.partners, ())
        self.assertEqual(len(result.ignored), 20)
