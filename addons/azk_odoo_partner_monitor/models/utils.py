"""Helpers shared by the Partner Monitor models."""
from odoo.exceptions import UserError
from odoo.service.model import PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

from ..scraper.client import FetchError, OdooWebsiteClient, Pacer
from ..scraper.parsers import ParseError

# Another transaction changed the same rows. Not a real failure: the scheduled job must
# stop and let Odoo run it again, with a fresh view of the data.
CONCURRENCY_ERRORS = PG_CONCURRENCY_EXCEPTIONS_TO_RETRY

# After this many unsuccessful attempts, a country or partner is left for the next daily run.
MAX_FAILED_ATTEMPTS = 3
# Partner pages are read again after this many days, even if nothing seemed to change.
REFERENCE_CHECK_DAYS = 30


# Time for one country (all its pages) or one partner page. With Odoo's 10 seconds per
# job run, a run stays under Odoo's default 120 second limit for scheduled jobs.
ITEM_TIME_LIMIT = 60  # seconds

# One per server process: the pause between requests holds across job runs.
_PACER = Pacer()


def new_client():
    """The website client used by the module, in one place so tests can replace it."""
    return OdooWebsiteClient(pacer=_PACER)


def check_can_sync(env):
    """Only users who may change the data may sync it.

    The sync buttons are hidden from the other users; this check also refuses calls
    made directly to the server (RPC), before anything is read from the website.
    """
    env['azk_odoo_partner_monitor.country'].check_access('write')


def changed_values(record, values):
    """Return only the values that differ from what the record already holds.

    Writing only real changes keeps unchanged records untouched, so a daily sync
    does not rewrite thousands of rows or create noise in the history.
    """
    changes = {}
    for name, value in values.items():
        current = record[name]
        if record._fields[name].type == 'many2one':
            current = current.id
        if current != value:
            changes[name] = value
    return changes


def read_website(env, read):
    """Run ``read(client)`` and turn website problems into a message for the user."""
    try:
        return read(new_client())
    except (FetchError, ParseError, ValueError) as error:
        raise UserError(env._("Could not read the Odoo website: %s", error)) from error


def notification(title, message, kind='success'):
    """A pop-up message that also reloads the screen, so the new data is shown."""
    return {
        'type': 'ir.actions.client',
        'tag': 'display_notification',
        'params': {
            'title': title,
            'message': message,
            'type': kind,
            'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
        },
    }
