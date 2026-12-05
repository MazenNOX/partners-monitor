from pathlib import Path

from odoo.tests.common import BaseCase

from ..scraper import parsers
from ..scraper.parsers import CountryListing, ParseError, PartnerCard, Reference

FIXTURES = Path(__file__).parent / 'fixtures'


def fixture(name):
    return (FIXTURES / name).read_text(encoding='utf-8')


class TestCountryListParser(BaseCase):

    def test_reads_every_country_with_its_partner_count(self):
        countries = parsers.parse_countries(fixture('countries.html'))
        self.assertEqual(len(countries), 169)
        # The same page shows "All Countries 4594": the counts must add up to it.
        self.assertEqual(sum(country.partner_count for country in countries), 4594)
        by_id = {country.odoo_id: country for country in countries}
        self.assertEqual(by_id[64], CountryListing(odoo_id=64, name='Egypt', partner_count=216))
        self.assertEqual(by_id[1], CountryListing(odoo_id=1, name='Andorra', partner_count=2))

    def test_ignores_industry_and_all_countries_links(self):
        names = {country.name for country in parsers.parse_countries(fixture('countries.html'))}
        self.assertNotIn('All Countries', names)
        self.assertNotIn('Agriculture', names)

    def test_page_without_countries_is_an_error(self):
        # Protects the database: a broken page must never look like "every country disappeared".
        with self.assertRaises(ParseError):
            parsers.parse_countries('<html><body><p>Down for maintenance</p></body></html>')


class TestCountryPageParser(BaseCase):

    def test_reads_a_gold_partner_card(self):
        page = parsers.parse_country_page(fixture('country_egypt_page_1.html'))
        self.assertEqual(len(page.cards), 20)
        self.assertEqual(page.page_count, 11)
        card = next(card for card in page.cards if card.odoo_id == 4990756)
        self.assertEqual(card, PartnerCard(
            odoo_id=4990756,
            name='CDS Solutions',
            url='https://www.odoo.com/partners/cds-solutions-4990756',
            status='gold',
            retention_rate=98.0,
            average_project_size=36.0,
            largest_project_size=500,
            references_count=80,
            country_param=64,
        ))

    def test_reads_a_silver_partner_card(self):
        page = parsers.parse_country_page(fixture('country_egypt_page_2.html'))
        card = next(card for card in page.cards if card.odoo_id == 15240208)
        self.assertEqual(
            (card.name, card.status, card.retention_rate, card.average_project_size,
             card.largest_project_size, card.references_count),
            ('HNG Business Solutions', 'silver', 86.0, 10.0, 100, 69))

    def test_partner_without_rating_has_no_retention_rate(self):
        page = parsers.parse_country_page(fixture('country_egypt_page_11.html'))
        card = next(card for card in page.cards if card.odoo_id == 6899079)
        self.assertEqual(card.status, 'ready')
        self.assertIsNone(card.retention_rate)
        self.assertEqual((card.average_project_size, card.largest_project_size), (0.0, 0))
        self.assertEqual(card.references_count, 1)

    def test_reads_reference_counts_of_zero_and_two(self):
        page = parsers.parse_country_page(fixture('country_egypt_page_11.html'))
        self.assertEqual(len(page.cards), 16)
        self.assertEqual(page.page_count, 11)
        counts = {card.odoo_id: card.references_count for card in page.cards}
        self.assertEqual(counts[10600367], 0)
        self.assertEqual(counts[31268898], 2)

    def test_page_without_partner_cards_is_an_error(self):
        with self.assertRaises(ParseError):
            parsers.parse_country_page('<html><body><p>Down for maintenance</p></body></html>')


class TestCountryValidation(BaseCase):
    """The "no matching partners" problem from section 3.2 of the assessment."""

    def test_keeps_partners_linked_to_the_country(self):
        page = parsers.parse_country_page(fixture('country_egypt_page_1.html'))
        kept, ignored = parsers.split_country_cards(page.cards, country_odoo_id=64)
        self.assertEqual(len(kept), 20)
        self.assertEqual(ignored, [])

    def test_empty_country_returns_unrelated_partners_that_are_ignored(self):
        page = parsers.parse_country_page(fixture('country_empty.html'))
        kept, ignored = parsers.split_country_cards(page.cards, country_odoo_id=8)
        self.assertEqual(kept, [])
        self.assertEqual(len(ignored), 20)
        # Following the pager here would read every partner in the world.
        self.assertEqual(page.page_count, 230)

    def test_partner_linked_to_another_country_is_ignored(self):
        page = parsers.parse_country_page(fixture('country_egypt_page_1.html'))
        kept, ignored = parsers.split_country_cards(page.cards, country_odoo_id=1)
        self.assertEqual(kept, [])
        self.assertEqual(len(ignored), 20)


class TestPartnerPageParser(BaseCase):

    def test_reads_every_reference_once(self):
        references = parsers.parse_partner_references(fixture('partner_gold.html'))
        self.assertEqual(len(references), 135)
        self.assertEqual(len({reference.odoo_id for reference in references}), 135)
        self.assertEqual(references[0], Reference(odoo_id=4189486, name='2H Group'))

    def test_reads_names_in_any_alphabet(self):
        references = parsers.parse_partner_references(fixture('partner_silver.html'))
        self.assertEqual(len(references), 69)
        self.assertIn(
            Reference(odoo_id=22680160, name='10events - مؤسسة الوحدة العاشرة لتنظيم المعارض والمؤتمرات'),
            references)

    def test_partner_without_references(self):
        self.assertEqual(parsers.parse_partner_references(fixture('partner_no_references.html')), [])

    def test_page_without_partner_layout_is_an_error(self):
        with self.assertRaises(ParseError):
            parsers.parse_partner_references('<html><body><p>Down for maintenance</p></body></html>')
