"""Turn odoo.com partner pages into plain data.

Every function takes HTML text and returns frozen dataclasses. There is no
network and no database here, so the parsing is tested against saved pages
(see ``tests/fixtures``).

When a page does not look the way we expect, these functions raise
``ParseError`` instead of returning an empty result. An empty result would make
the rest of the module believe that every country or partner had disappeared.
"""
import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup

BASE_URL = 'https://www.odoo.com'

# The status is read from the badge's CSS class, which does not change with the page language.
STATUS_BY_CSS_CLASS = {'bg_gold': 'gold', 'bg_silver': 'silver', 'bg_ready': 'ready'}

COUNTRY_PATH = re.compile(r'^/partners/country/(\d+)$')
PARTNER_PATH = re.compile(r'^/partners/[^/?#]*-(\d+)$')
CUSTOMER_PATH = re.compile(r'^/customers/[^/?#]*-(\d+)$')
NUMBER = r'(\d[\d,]*(?:\.\d+)?)'


class ParseError(Exception):
    """The page does not have the expected structure: the website has probably changed."""


@dataclass(frozen=True)
class CountryListing:
    odoo_id: int
    name: str
    partner_count: int


@dataclass(frozen=True)
class PartnerCard:
    """One partner as shown in a country's partner list."""
    odoo_id: int
    name: str
    url: str
    status: str | None
    retention_rate: float | None
    average_project_size: float | None
    largest_project_size: int | None
    references_count: int | None
    # The "?country_id=" value of the card's link, used to detect unrelated partners.
    country_param: int | None


@dataclass(frozen=True)
class CountryPage:
    cards: tuple
    page_count: int


@dataclass(frozen=True)
class Reference:
    odoo_id: int
    name: str


def parse_countries(html):
    """Return the countries of the country filter, with their partner counts."""
    countries = {}
    for link in _soup(html).select('a.dropdown-item[href^="/partners/country/"]'):
        match = COUNTRY_PATH.match(link['href'])
        badge = link.select_one('.badge')
        if not match or not badge or not badge.get_text(strip=True).isdigit():
            continue  # industry filters and other menu items
        name = ' '.join(text.strip() for text in link.find_all(string=True, recursive=False)).strip()
        odoo_id = int(match.group(1))
        countries[odoo_id] = CountryListing(odoo_id, name, int(badge.get_text(strip=True)))
    if not countries:
        raise ParseError("No countries found on the partners page.")
    return list(countries.values())


def parse_country_page(html):
    """Return the partner cards of one page of a country, and how many pages it has."""
    soup = _soup(html)
    cards = tuple(_parse_card(link) for link in soup.select('a[aria-label="Go to reseller"]'))
    if not cards:
        raise ParseError("No partner cards found on the country page.")
    pages = [
        int(link.get_text(strip=True))
        for link in soup.select('ul.pagination a')
        if link.get_text(strip=True).isdigit()
    ]
    return CountryPage(cards=cards, page_count=max(pages, default=1))


def split_country_cards(cards, country_odoo_id):
    """Separate the partners that belong to the country from the ones that don't.

    A country without partners makes the website show partners from everywhere
    instead. Their links have no "?country_id=" value, which is how they are recognised.
    """
    kept, ignored = [], []
    for card in cards:
        (kept if card.country_param == country_odoo_id else ignored).append(card)
    return kept, ignored


def parse_partner_references(html):
    """Return the client references listed on a partner's own page."""
    column = _soup(html).select_one('#right_column')
    if column is None:
        raise ParseError("The partner page has no main column.")
    heading = column.find(
        lambda tag: tag.name in ('h2', 'h3', 'h4', 'h5') and tag.get_text(strip=True) == 'References')
    if heading is None:
        return []  # partners without references have no References section
    references = {}
    for link in heading.find_all_next('a', href=CUSTOMER_PATH):
        if column not in link.parents:
            break
        odoo_id = int(CUSTOMER_PATH.match(link['href']).group(1))
        references.setdefault(odoo_id, Reference(odoo_id, link.get_text(' ', strip=True)))
    return list(references.values())


def _soup(html):
    return BeautifulSoup(html, 'lxml')


def _parse_card(link):
    parts = urlsplit(link['href'])
    match = PARTNER_PATH.match(parts.path)
    title = link.select_one('h5')
    name = title.select_one('span:not(.badge)') if title else None
    if not match or not name:
        raise ParseError(f"Unexpected partner card: {link.get('href')}")

    badge = title.select_one('.badge')
    status = next(
        (STATUS_BY_CSS_CLASS[css] for css in (badge.get('class', []) if badge else []) if css in STATUS_BY_CSS_CLASS),
        None)
    # The percentage next to the star rating. Partners without a rating show neither.
    rating = link.select_one('i[data-icon="star"] ~ small > span')
    references = link.select_one('.stat_ref')
    text = ' '.join(link.get_text(' ', strip=True).split())
    country = parse_qs(parts.query).get('country_id', [''])[0]

    return PartnerCard(
        odoo_id=int(match.group(1)),
        name=name.get_text(strip=True),
        url=BASE_URL + parts.path,
        status=status,
        retention_rate=_number(NUMBER, rating.get_text(strip=True), float) if rating else None,
        average_project_size=_number(r'Average Project:\s*~?' + NUMBER, text, float),
        largest_project_size=_number(r'Large Project:\s*~?' + NUMBER, text, lambda value: int(float(value))),
        references_count=(
            _number(NUMBER + r'\s+References?\b', references.get_text(' ', strip=True), int)
            if references else None),
        country_param=int(country) if country.isdigit() else None,
    )


def _number(pattern, text, convert):
    match = re.search(pattern, text)
    return convert(match.group(1).replace(',', '')) if match else None
