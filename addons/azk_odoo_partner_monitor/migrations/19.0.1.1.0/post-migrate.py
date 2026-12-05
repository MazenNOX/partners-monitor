"""Check the sync queues every 10 minutes instead of every hour.

Scheduled jobs are created once and never overwritten by an upgrade (noupdate),
so existing databases need this one-time change. A schedule someone changed by
hand is left alone.
"""
from datetime import timedelta

from odoo import SUPERUSER_ID, api, fields

QUEUE_JOBS = ('cron_sync_countries', 'cron_sync_references')


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    soon = fields.Datetime.now() + timedelta(minutes=10)
    for name in QUEUE_JOBS:
        job = env.ref(f'azk_odoo_partner_monitor.{name}', raise_if_not_found=False)
        if not job or (job.interval_number, job.interval_type) != (1, 'hours'):
            continue
        values = {'interval_number': 10, 'interval_type': 'minutes'}
        if job.nextcall > soon:
            values['nextcall'] = soon
        job.write(values)
