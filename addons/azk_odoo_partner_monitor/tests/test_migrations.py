import importlib.util
from datetime import timedelta
from pathlib import Path

from odoo import fields
from odoo.tests import TransactionCase, tagged

MIGRATION = Path(__file__).parent.parent / 'migrations' / '19.0.1.1.0' / 'post-migrate.py'
QUEUE_JOBS = ('cron_sync_countries', 'cron_sync_references')


def load_migration():
    spec = importlib.util.spec_from_file_location('post_migrate_19_0_1_1_0', MIGRATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@tagged('post_install', '-at_install')
class TestQueueJobInterval(TransactionCase):

    def jobs(self):
        return self.env['ir.cron'].browse(
            [self.env.ref(f'azk_odoo_partner_monitor.{name}').id for name in QUEUE_JOBS])

    def test_new_installs_check_the_queues_every_10_minutes(self):
        for job in self.jobs():
            self.assertEqual((job.interval_number, job.interval_type), (10, 'minutes'))

    def test_upgrade_moves_the_hourly_schedule_to_10_minutes(self):
        later = fields.Datetime.now() + timedelta(minutes=50)
        self.jobs().write({'interval_number': 1, 'interval_type': 'hours', 'nextcall': later})
        load_migration().migrate(self.env.cr, '19.0.1.0.0')
        for job in self.jobs():
            self.assertEqual((job.interval_number, job.interval_type), (10, 'minutes'))
            self.assertLessEqual(job.nextcall, fields.Datetime.now() + timedelta(minutes=10))

    def test_upgrade_keeps_a_schedule_changed_by_hand(self):
        self.jobs().write({'interval_number': 2, 'interval_type': 'hours'})
        load_migration().migrate(self.env.cr, '19.0.1.0.0')
        for job in self.jobs():
            self.assertEqual((job.interval_number, job.interval_type), (2, 'hours'))
