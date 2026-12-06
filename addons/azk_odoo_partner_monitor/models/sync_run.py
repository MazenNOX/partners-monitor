import logging
import traceback
from datetime import timedelta

from markupsafe import Markup

from odoo import SUPERUSER_ID, api, fields, models
from odoo.tools import format_datetime

from .utils import CONCURRENCY_ERRORS, REFERENCE_CHECK_DAYS, check_can_sync, new_client, notification

_logger = logging.getLogger(__name__)

NOTIFY_USER_PARAMETER = 'azk_odoo_partner_monitor.notify_user_id'
ERRORS_IN_MESSAGE = 20
KEEP_RUNS_DAYS = 90


class PartnerMonitorSyncRun(models.Model):
    """One daily synchronisation, from the country list to the last partner page."""
    _name = 'azk_odoo_partner_monitor.sync.run'
    _description = 'Partner Monitor Sync Run'
    _order = 'started_on desc, id desc'
    _rec_name = 'started_on'

    started_on = fields.Datetime(required=True, readonly=True, default=fields.Datetime.now)
    finished_on = fields.Datetime(readonly=True)
    state = fields.Selection(
        [('running', 'Running'), ('done', 'Done'), ('partial', 'Done with Errors'), ('failed', 'Failed')],
        required=True, readonly=True, default='running')
    countries_read = fields.Integer(readonly=True)
    partner_pages_read = fields.Integer(readonly=True)
    error_ids = fields.One2many('azk_odoo_partner_monitor.sync.error', 'run_id', string='Errors')
    error_count = fields.Integer(compute='_compute_error_count')
    countries_left = fields.Integer(
        compute='_compute_left', help="Countries still waiting to be read in this run.")
    partner_pages_left = fields.Integer(
        compute='_compute_left',
        help="Partner pages still waiting to be read. They start once every country is read.")

    @api.depends('state')  # the queues themselves are counted again each time the run is shown
    def _compute_left(self):
        Country = self.env['azk_odoo_partner_monitor.country']
        Partner = self.env['azk_odoo_partner_monitor.partner']
        running = self.filtered(lambda run: run.state == 'running')
        if running:
            countries = Country.search_count(Country._sync_queue_domain())
            pages = Partner.search_count(Partner._sync_queue_domain())
        for run in self:
            is_running = run in running
            run.countries_left = countries if is_running else 0
            run.partner_pages_left = pages if is_running else 0

    @api.depends('error_ids')
    def _compute_error_count(self):
        counts = dict(self.env['azk_odoo_partner_monitor.sync.error']._read_group(
            [('run_id', 'in', self.ids)], groupby=['run_id'], aggregates=['__count']))
        for run in self:
            run.error_count = counts.get(run._origin, 0)

    @api.model
    def _current(self):
        return self.search([('state', '=', 'running')], limit=1)

    @api.model
    def _current_or_new(self):
        return self._current() or self.create({})

    def action_start_sync(self):
        # Not an @api.model method: the list button passes the (empty) selection.
        check_can_sync(self.env)
        if self._current():
            # Starting again would queue every country a second time.
            return notification(
                self.env._("A sync is already running"),
                self.env._("Wait for it to finish. Open it to see how many countries and pages are left."),
                kind='warning')
        cron = self.env.ref('azk_odoo_partner_monitor.cron_daily_sync')
        if not cron.sudo().active:
            # Odoo switches a job off after repeated failures; a trigger would do nothing.
            return notification(
                self.env._("The daily sync is switched off"),
                self.env._("An administrator can switch on the scheduled action \"%s\" in "
                           "Settings > Technical > Scheduled Actions.", cron.sudo().name),
                kind='warning')
        cron._trigger()
        return notification(
            self.env._("Sync started"),
            self.env._("The sync runs in the background. Follow it here; it can take several hours."))

    # ------------------------------------------------------------------
    # Scheduled job: start the daily run
    # ------------------------------------------------------------------

    @api.model
    def _cron_start_daily_sync(self):
        """Update the country list, then queue the work for the two other jobs."""
        self._current()._finish()
        run = self.create({})
        # Saved at once, so "Start Sync Now" sees it while the country list is read.
        self.env['ir.cron']._commit_progress()
        Country = self.env['azk_odoo_partner_monitor.country']
        Partner = self.env['azk_odoo_partner_monitor.partner']
        try:
            with self.env.cr.savepoint():
                Country._apply_country_list(new_client().country_list())
        except CONCURRENCY_ERRORS:
            raise  # Odoo runs the job again
        except Exception as error:  # noqa: BLE001 - continue with the countries already known
            self.env['azk_odoo_partner_monitor.sync.error']._log(run, 'country_list', error)

        # Every active country is read daily, to catch status changes.
        Country.search([]).write({'to_reprocess_partners': True, 'failed_attempts': 0})
        Partner.search([('failed_attempts', '>', 0)]).failed_attempts = 0
        # Partner pages are only read when something changed, or after a while.
        due = fields.Date.context_today(self) - timedelta(days=REFERENCE_CHECK_DAYS)
        Partner.search([('references_checked_on', '<', due)]).to_reprocess_references = True

        self.env.ref('azk_odoo_partner_monitor.cron_sync_countries')._trigger()

    def _finish(self):
        """Close the run, and tell the chosen user if anything went wrong."""
        for run in self:
            if not run.error_ids:
                state = 'done'
            elif run.countries_read or run.partner_pages_read:
                state = 'partial'
            else:
                state = 'failed'
            run.write({'state': state, 'finished_on': fields.Datetime.now()})
            _logger.info("Partner Monitor sync %s finished: %s, %s errors.", run.id, state, len(run.error_ids))
            if run.error_ids:
                run._notify_problems()

    @api.model
    def _init_notify_user(self):
        """Choose who is notified about problems, unless someone is already chosen.

        Runs on install and on every upgrade (see data/notify_user.xml), so databases
        that installed the module before this setting existed also get a default.
        By default it is the administrator who installed the module. Installing writes
        the module record as the user who clicked Install; during a command-line
        install that is the system user, so the main administrator is used.
        """
        parameters = self.env['ir.config_parameter'].sudo()
        if parameters.get_param(NOTIFY_USER_PARAMETER):
            return
        installer = self.env['ir.module.module'].search([('name', '=', 'azk_odoo_partner_monitor')]).write_uid
        if not installer or installer.id == SUPERUSER_ID or not installer.active:
            installer = self.env.ref('base.user_admin', raise_if_not_found=False)
        if installer:
            parameters.set_param(NOTIFY_USER_PARAMETER, installer.id)

    @api.model
    def _notify_user(self):
        user_id = int(self.env['ir.config_parameter'].sudo().get_param(NOTIFY_USER_PARAMETER) or 0)
        user = self.env['res.users'].sudo().browse(user_id).exists()
        return user if user.active else self.env.ref('base.user_admin')

    def _notify_problems(self):
        """Post an internal note on the chosen user's chatter, which also notifies them."""
        self.ensure_one()
        user = self._notify_user()
        errors = self.error_ids
        lines = Markup().join(
            Markup("<li>%s</li>") % error.display_name for error in errors[:ERRORS_IN_MESSAGE])
        if len(errors) > ERRORS_IN_MESSAGE:
            lines += Markup("<li>%s</li>") % self.env._("and %s more.", len(errors) - ERRORS_IN_MESSAGE)
        summary = self.env._(
            "The Partner Monitor sync started on %(started)s finished with %(errors)s problem(s). "
            "Countries read: %(countries)s. Partner pages read: %(pages)s. "
            "Details are under Partner Monitor > Synchronization.",
            started=format_datetime(self.env, self.started_on, tz=user.tz),
            errors=len(errors), countries=self.countries_read, pages=self.partner_pages_read)
        user.partner_id.sudo().message_post(
            subject=self.env._("Partner Monitor: sync problems"),
            body=Markup("<p>%s</p><ul>%s</ul>") % (summary, lines),
            message_type='comment',
            subtype_xmlid='mail.mt_note',
            partner_ids=user.partner_id.ids,
        )

    @api.autovacuum
    def _gc_old_runs(self):
        """Old runs are deleted with their errors, so the log does not grow forever."""
        limit = fields.Datetime.now() - timedelta(days=KEEP_RUNS_DAYS)
        self.search([('started_on', '<', limit), ('state', '!=', 'running')]).unlink()


class PartnerMonitorSyncError(models.Model):
    _name = 'azk_odoo_partner_monitor.sync.error'
    _description = 'Partner Monitor Sync Error'
    _order = 'id desc'

    run_id = fields.Many2one('azk_odoo_partner_monitor.sync.run', index=True, ondelete='cascade', readonly=True)
    step = fields.Selection(
        [('country_list', 'Country List'), ('country', 'Country Partners'), ('partner', 'Partner References')],
        required=True, readonly=True)
    country_id = fields.Many2one('azk_odoo_partner_monitor.country', ondelete='set null', readonly=True)
    partner_id = fields.Many2one('azk_odoo_partner_monitor.partner', ondelete='set null', readonly=True)
    message = fields.Char(required=True, readonly=True)
    details = fields.Text(readonly=True, help="Technical details, for developers.")

    @api.depends('message', 'country_id', 'partner_id')
    def _compute_display_name(self):
        for error in self:
            subject = error.partner_id.name or error.country_id.name
            error.display_name = f"{subject}: {error.message}" if subject else error.message

    @api.model
    def _log(self, run, step, error, country=None, partner=None):
        """Record a problem in the error list and in the server log.

        ``error`` is an exception, or a message for problems that are not exceptions.
        """
        if isinstance(error, Exception):
            message = str(error) or type(error).__name__
            details = ''.join(traceback.format_exception(error))
            _logger.warning("Partner Monitor sync problem (%s): %s", step, message, exc_info=error)
        else:
            message, details = error, False
            _logger.warning("Partner Monitor sync problem (%s): %s", step, message)
        return self.sudo().create({
            'run_id': run.id,
            'step': step,
            'country_id': country.id if country else False,
            'partner_id': partner.id if partner else False,
            'message': message.splitlines()[0][:500] if message else '',
            'details': details,
        })
