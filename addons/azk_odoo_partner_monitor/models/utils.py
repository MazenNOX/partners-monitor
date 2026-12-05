"""Helpers shared by the Partner Monitor models."""
from odoo.exceptions import UserError

from ..scraper.client import FetchError, OdooWebsiteClient
from ..scraper.parsers import ParseError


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
        return read(OdooWebsiteClient())
    except (FetchError, ParseError, ValueError) as error:
        raise UserError(env._("Could not read the Odoo website: %s", error)) from error


def notification(title, message):
    """A pop-up message that also reloads the screen, so the new data is shown."""
    return {
        'type': 'ir.actions.client',
        'tag': 'display_notification',
        'params': {
            'title': title,
            'message': message,
            'type': 'success',
            'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
        },
    }
