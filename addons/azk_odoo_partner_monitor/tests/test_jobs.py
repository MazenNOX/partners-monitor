from datetime import timedelta
from unittest.mock import call, patch

from psycopg2.errors import SerializationFailure

from odoo.service.model import call_kw
from odoo.tests import new_test_user
from odoo.tools import mute_logger

from ..models.utils import ITEM_TIME_LIMIT
from ..scraper.client import FetchError
from ..scraper.parsers import CountryListing, Reference
from .test_sync import CLIENT, SyncCommon, card, listing

NOTIFY_USER_PARAMETER = 'azk_odoo_partner_monitor.notify_user_id'
SYNC_LOGGER = 'odoo.addons.azk_odoo_partner_monitor.models.sync_run'


class JobsCommon(SyncCommon):
    """Runs the scheduled jobs' code directly, with the website and Odoo's job runner replaced.

    ``budget`` simulates a job that runs out of time: after that many saved items,
    Odoo's progress call answers "no time left", as it does in a real job.
    """

    def setUp(self):
        super().setUp()
        self.Run = self.env['azk_odoo_partner_monitor.sync.run']
        self.Error = self.env['azk_odoo_partner_monitor.sync.error']
        self.client = self.startPatcher(patch(CLIENT)).return_value
        # Many tests fail on purpose; their logged errors are checked in one test only.
        self.enterContext(mute_logger(SYNC_LOGGER))
        # Only the test records are queued, whatever else the database contains.
        self.Country.with_context(active_test=False).search([]).to_reprocess_partners = False
        self.Partner.with_context(active_test=False).search([]).to_reprocess_references = False
        self.Run.search([('state', '=', 'running')]).state = 'done'

        self.budget = None
        self.saved_items = 0
        self.commits = 0
        self.triggered = []

        def commit_progress(cron, processed=0, *, remaining=None, deactivate=False):
            self.saved_items += processed
            self.commits += 1
            out_of_time = self.budget is not None and self.saved_items >= self.budget
            return 0.0 if out_of_time else float('inf')

        Cron = type(self.env['ir.cron'])
        self.patch(Cron, '_commit_progress', commit_progress)
        self.patch(Cron, '_trigger', lambda cron, at=None: self.triggered.extend(cron.ids))

    def cron(self, name):
        return self.env.ref(f'azk_odoo_partner_monitor.{name}')


class TestDailyRun(JobsCommon):

    def test_updates_countries_and_queues_every_active_country(self):
        self.client.country_list.return_value = [
            CountryListing(900000001, 'Testland', 1),
            CountryListing(900000002, 'Newland', 4),
        ]
        self.Run._cron_start_daily_sync()
        run = self.Run.search([], limit=1)
        self.assertEqual(run.state, 'running')
        queued = self.Country.search([('to_reprocess_partners', '=', True)])
        self.assertEqual(set(queued.mapped('odoo_id')), {900000001, 900000002})
        self.assertIn(self.cron('cron_sync_countries').id, self.triggered)

    def test_continues_with_known_countries_when_the_country_list_fails(self):
        self.client.country_list.side_effect = FetchError('HTTP 503')
        self.Run._cron_start_daily_sync()
        run = self.Run.search([], limit=1)
        self.assertEqual(run.error_ids.step, 'country_list')
        self.assertIn('HTTP 503', run.error_ids.message)
        self.assertTrue(self.country.to_reprocess_partners)
        self.assertIn(self.cron('cron_sync_countries').id, self.triggered)

    def test_queues_partners_whose_references_were_not_checked_for_30_days(self):
        self.client.country_list.return_value = [CountryListing(900000001, 'Testland', 2)]
        recent = self.partner.copy({'odoo_id': 900000002, 'references_checked_on': self.today - timedelta(days=5)})
        self.partner.references_checked_on = self.today - timedelta(days=31)
        self.Run._cron_start_daily_sync()
        self.assertTrue(self.partner.to_reprocess_references)
        self.assertFalse(recent.to_reprocess_references)

    def test_a_new_run_closes_the_previous_unfinished_one(self):
        previous = self.Run.create({})
        self.client.country_list.return_value = [CountryListing(900000001, 'Testland', 1)]
        self.Run._cron_start_daily_sync()
        self.assertNotEqual(previous.state, 'running')
        self.assertEqual(self.Run.search_count([('state', '=', 'running')]), 1)

    def test_start_button_does_not_start_a_second_run(self):
        self.Run.create({})  # a run is still going
        action = call_kw(self.Run, 'action_start_sync', [[]], {})
        self.assertEqual(self.triggered, [])
        self.assertEqual(action['params']['type'], 'warning')

    def test_the_new_run_is_saved_before_the_website_is_read(self):
        # Otherwise "Start Sync Now" would not see it while the country list loads.
        commits_before_reading = []

        def country_list():
            commits_before_reading.append(self.commits)
            return [CountryListing(900000001, 'Testland', 1)]

        self.client.country_list.side_effect = country_list
        self.Run._cron_start_daily_sync()
        self.assertGreaterEqual(commits_before_reading[0], 1)

    def test_start_button_warns_when_the_daily_job_is_switched_off(self):
        # Odoo switches a job off after repeated failures; a trigger would then do nothing.
        self.cron('cron_daily_sync').active = False
        action = call_kw(self.Run, 'action_start_sync', [[]], {})
        self.assertEqual(self.triggered, [])
        self.assertEqual(action['params']['type'], 'warning')

    def test_a_running_run_shows_what_is_left(self):
        run = self.Run.create({})
        self.country.to_reprocess_partners = True
        self.partner.write({'to_reprocess_references': True, 'partner_url': 'https://www.odoo.com/partners/p-1'})
        self.assertEqual((run.countries_left, run.partner_pages_left), (1, 1))
        run._finish()
        self.assertEqual((run.countries_left, run.partner_pages_left), (0, 0))

    def test_start_button_runs_the_daily_job_in_the_background(self):
        call_kw(self.Run, 'action_start_sync', [[]], {})
        self.assertEqual(self.triggered, [self.cron('cron_daily_sync').id])
        self.client.country_list.assert_not_called()


class TestCountryJob(JobsCommon):

    def setUp(self):
        super().setUp()
        self.run = self.Run.create({})
        self.other = self.Country.create({'name': 'Otherland', 'odoo_id': 900000002, 'total_partner_count': 1})
        self.queued = self.country | self.other
        self.queued.to_reprocess_partners = True
        self.client.country_partners.side_effect = lambda odoo_id: listing(
            card(900000001 if odoo_id == 900000001 else 900000003, country=odoo_id))

    def test_reads_every_queued_country_then_starts_the_partner_job(self):
        self.Country._cron_sync_countries()
        self.assertFalse(self.queued.filtered('to_reprocess_partners'))
        self.assertTrue(all(self.queued.mapped('last_synced_on')))
        self.assertEqual(self.run.countries_read, 2)
        self.assertIn(self.cron('cron_sync_references').id, self.triggered)

    def test_one_failing_country_does_not_stop_the_others(self):
        def country_partners(odoo_id):
            if odoo_id == 900000001:
                raise FetchError('HTTP 503')
            return listing(card(900000003, country=odoo_id))
        self.client.country_partners.side_effect = country_partners
        with self.assertLogs(SYNC_LOGGER, 'WARNING') as logs:
            self.Country._cron_sync_countries()
        self.assertIn('HTTP 503', logs.output[0], "every error must also reach the server log")
        self.assertFalse(self.other.to_reprocess_partners)
        self.assertTrue(self.country.to_reprocess_partners)
        self.assertEqual(self.country.failed_attempts, 1)
        self.assertEqual(self.run.error_ids.country_id, self.country)

    def test_an_interrupted_job_continues_without_repeating_work(self):
        self.budget = 1  # time runs out after the first country
        self.Country._cron_sync_countries()
        self.assertEqual(self.client.country_partners.call_count, 1)
        self.assertEqual(len(self.queued.filtered('to_reprocess_partners')), 1)

        self.budget = None  # Odoo starts the job again
        self.Country._cron_sync_countries()
        self.assertEqual(self.client.country_partners.call_count, 2)
        self.assertFalse(self.queued.filtered('to_reprocess_partners'))

    def test_a_call_with_no_time_left_starts_no_country(self):
        # Odoo calls a job at least ten times per run. Once the run's time is used, a call
        # must hand back at once: a run that lasts too long is killed by Odoo.
        self.budget = 0
        self.Country._cron_sync_countries()
        self.client.country_partners.assert_not_called()
        self.assertEqual(len(self.queued.filtered('to_reprocess_partners')), 2)

    def test_each_country_has_a_time_limit(self):
        self.Country._cron_sync_countries()
        self.assertEqual(self.client.set_time_limit.call_args_list, [call(ITEM_TIME_LIMIT)] * 2)

    def test_a_country_that_keeps_failing_is_left_for_tomorrow_after_three_attempts(self):
        self.other.to_reprocess_partners = False
        self.client.country_partners.side_effect = FetchError('HTTP 503')
        for _attempt in range(4):
            self.Country._cron_sync_countries()
        self.assertEqual(self.client.country_partners.call_count, 3)
        self.assertEqual(len(self.run.error_ids), 3)

    def test_a_count_that_never_matches_is_reported_after_three_attempts(self):
        self.other.to_reprocess_partners = False
        self.country.total_partner_count = 5  # announced 5, the website lists 1
        for _attempt in range(4):
            self.Country._cron_sync_countries()
        self.assertEqual(self.client.country_partners.call_count, 3)
        self.assertEqual(len(self.run.error_ids), 1)
        self.assertIn('5', self.run.error_ids.message)

    def test_a_concurrent_update_ends_the_job_without_counting_as_a_failure(self):
        # Another transaction changed the same rows (seen live when the daily job and this
        # job overlapped). Odoo must simply run the job again, with fresh data.
        self.client.country_partners.side_effect = SerializationFailure()
        with self.assertRaises(SerializationFailure):
            self.Country._cron_sync_countries()
        self.assertFalse(self.run.error_ids)
        self.assertEqual(self.country.failed_attempts, 0)
        self.assertTrue(self.country.to_reprocess_partners)

    def test_an_unexpected_error_undoes_only_that_country(self):
        apply_partner_list = type(self.Country)._apply_partner_list

        def apply_then_crash(country, result):
            apply_partner_list(country, result)
            if country == self.country:
                raise ValueError("bug in the middle of saving")

        self.patch(type(self.Country), '_apply_partner_list', apply_then_crash)
        self.client.country_partners.side_effect = lambda odoo_id: listing(
            card(900000004 if odoo_id == 900000001 else 900000003, country=odoo_id))
        self.Country._cron_sync_countries()
        self.assertFalse(self.Partner.search([('odoo_id', '=', 900000004)]), "half-saved work must be undone")
        self.assertTrue(self.Partner.search([('odoo_id', '=', 900000003)]))
        self.assertIn('bug in the middle of saving', self.run.error_ids.message)
        self.assertIn('Traceback', self.run.error_ids.details)


class TestPartnerJob(JobsCommon):

    def setUp(self):
        super().setUp()
        self.run = self.Run.create({})
        self.partner.write({'to_reprocess_references': True, 'total_references_count': 1})
        self.client.partner_references.return_value = [Reference(1, 'Alpha')]

    def test_waits_while_countries_are_queued(self):
        # One request at a time: partner pages are read once every country is done.
        self.country.to_reprocess_partners = True
        self.Partner._cron_sync_references()
        self.client.partner_references.assert_not_called()

    def test_reads_queued_partners_and_finishes_the_run(self):
        self.Partner._cron_sync_references()
        self.assertFalse(self.partner.to_reprocess_references)
        self.assertEqual(self.partner.references_checked_on, self.today)
        self.assertEqual(self.run.partner_pages_read, 1)
        self.assertEqual(self.run.state, 'done')
        self.assertTrue(self.run.finished_on)

    def test_partner_without_a_website_page_is_not_queued(self):
        self.partner.partner_url = False
        self.Partner._cron_sync_references()
        self.client.partner_references.assert_not_called()

    def test_a_call_with_no_time_left_reads_no_page(self):
        self.budget = 0
        self.Partner._cron_sync_references()
        self.client.partner_references.assert_not_called()
        self.assertTrue(self.partner.to_reprocess_references)

    def test_each_partner_page_has_a_time_limit(self):
        self.Partner._cron_sync_references()
        self.assertEqual(self.client.set_time_limit.call_args_list, [call(ITEM_TIME_LIMIT)])

    def test_one_failing_partner_is_logged_and_retried(self):
        self.client.partner_references.side_effect = FetchError('HTTP 503')
        self.Partner._cron_sync_references()
        self.assertTrue(self.partner.to_reprocess_references)
        self.assertEqual(self.partner.failed_attempts, 1)
        self.assertEqual(self.run.error_ids.partner_id, self.partner)


class TestNotification(JobsCommon):

    def setUp(self):
        super().setUp()
        self.watcher = new_test_user(self.env, login='pm_watcher', groups='azk_odoo_partner_monitor.group_user')
        self.env['ir.config_parameter'].set_param(NOTIFY_USER_PARAMETER, self.watcher.id)
        self.run = self.Run.create({})

    def messages_to_watcher(self):
        return self.env['mail.message'].search([
            ('model', '=', 'res.partner'), ('res_id', '=', self.watcher.partner_id.id),
            ('message_type', '=', 'comment'),
        ])

    def test_run_with_errors_notifies_the_chosen_user(self):
        self.run.countries_read = 2
        self.Error._log(self.run, 'country', FetchError('HTTP 503'), country=self.country)
        self.run._finish()
        self.assertEqual(self.run.state, 'partial')
        message = self.messages_to_watcher()
        self.assertEqual(len(message), 1)
        self.assertIn('HTTP 503', message.body)
        self.assertIn(self.watcher.partner_id, message.partner_ids)

    def test_run_where_nothing_could_be_read_is_a_failure(self):
        self.Error._log(self.run, 'country_list', FetchError('HTTP 503'))
        self.run._finish()
        self.assertEqual(self.run.state, 'failed')
        self.assertEqual(len(self.messages_to_watcher()), 1)

    def test_run_without_errors_sends_nothing(self):
        self.run.countries_read = 3
        self.run._finish()
        self.assertEqual(self.run.state, 'done')
        self.assertFalse(self.messages_to_watcher())

    def test_settings_store_the_user_to_notify(self):
        other = new_test_user(self.env, login='pm_other', groups='azk_odoo_partner_monitor.group_user')
        self.env['res.config.settings'].create({'partner_monitor_notify_user_id': other.id}).execute()
        self.assertEqual(self.Run._notify_user(), other)

    def test_install_and_upgrade_pick_a_user_when_none_is_chosen(self):
        self.env['ir.config_parameter'].set_param(NOTIFY_USER_PARAMETER, False)
        self.Run._init_notify_user()
        self.assertEqual(self.Run._notify_user(), self.env.ref('base.user_admin'))
        self.assertTrue(self.env['ir.config_parameter'].get_param(NOTIFY_USER_PARAMETER))

    def test_upgrade_keeps_the_chosen_user(self):
        self.Run._init_notify_user()
        self.assertEqual(self.Run._notify_user(), self.watcher)

    def test_falls_back_to_the_administrator(self):
        self.env['ir.config_parameter'].set_param(NOTIFY_USER_PARAMETER, False)
        self.assertEqual(self.Run._notify_user(), self.env.ref('base.user_admin'))
