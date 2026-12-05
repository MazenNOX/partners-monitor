"""Try the scraper from the command line, without Odoo.

Run it from the module's folder, with the Python that has the requirements installed:

    python -m scraper countries
    python -m scraper country 64
    python -m scraper partner https://www.odoo.com/partners/roayatec-17207720
"""
import argparse
import sys

from .client import FetchError, OdooWebsiteClient
from .parsers import ParseError


def main(argv=None):
    sys.stdout.reconfigure(errors='replace')  # never crash on a name the console cannot show
    parser = argparse.ArgumentParser(prog='python -m scraper', description="Read the odoo.com partner directory.")
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('countries', help="list the countries and their partner counts")
    country = commands.add_parser('country', help="list the partners of one country")
    country.add_argument('odoo_id', type=int, help="the country's website ID, for example 64 for Egypt")
    partner = commands.add_parser('partner', help="list the references of one partner")
    partner.add_argument('url', help="the partner's page on odoo.com")
    args = parser.parse_args(argv)
    try:
        run(args)
    except (FetchError, ParseError, ValueError) as error:
        sys.exit(f"Error: {error}")


def run(args):
    client = OdooWebsiteClient()
    if args.command == 'countries':
        countries = sorted(client.country_list(), key=lambda listing: listing.name)
        for listing in countries:
            print(f"{listing.odoo_id:>5}  {listing.partner_count:>4}  {listing.name}")
        print(f"\n{len(countries)} countries, {sum(c.partner_count for c in countries)} partners")
    elif args.command == 'country':
        result = client.country_partners(args.odoo_id)
        print(f"{'ID':>9}  {'Status':<6}  {'Ret. %':>6}  {'Avg':>5}  {'Max':>5}  {'Refs':>4}  Name")
        for card in result.partners:
            retention = '-' if card.retention_rate is None else f"{card.retention_rate:g}"
            print(f"{card.odoo_id:>9}  {card.status or '?':<6}  {retention:>6}  {card.average_project_size:>5g}  "
                  f"{card.largest_project_size:>5}  {card.references_count:>4}  {card.name}")
        print(f"\n{len(result.partners)} partners on {result.pages_read} page(s). "
              f"{len(result.ignored)} ignored because they do not belong to this country.")
    else:
        references = client.partner_references(args.url)
        for reference in references:
            print(f"{reference.odoo_id:>9}  {reference.name}")
        print(f"\n{len(references)} references")


if __name__ == '__main__':
    main()
