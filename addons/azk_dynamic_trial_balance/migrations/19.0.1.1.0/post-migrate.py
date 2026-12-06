"""Create the demo data on databases that installed this module before the data existed.

Odoo loads demo files only when a module is first installed: on an upgrade they are
skipped. This one-time step covers databases that already had the module.
"""
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    module = env['ir.module.module'].search([('name', '=', 'azk_dynamic_trial_balance')])
    if module.demo:
        env['azk_dynamic_trial_balance.demo']._create_demo_data()
