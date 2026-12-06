from odoo import api, fields, models

from .utils import (
    CONCURRENCY_ERRORS, ITEM_TIME_LIMIT, MAX_FAILED_ATTEMPTS, changed_values, check_can_sync, new_client,
    notification, read_website,
)

# From the lowest level to the highest: the order decides what counts as a promotion.
PARTNER_STATUSES = [
    ('ready', 'Ready'),
    ('silver', 'Silver'),
    ('gold', 'Gold'),
]

# Groups of the average project size, as suggested by the assessment (in users).
PROJECT_SIZE_BUCKETS = [
    ('lt5', '< 5 users'),
    ('5_10', '5-10 users'),
    ('11_25', '11-25 users'),
    ('gt25', '25+ users'),
]


class PartnerMonitorPartner(models.Model):
    _name = 'azk_odoo_partner_monitor.partner'
    _description = 'Odoo Partner'
    _order = 'name, id'

    # When one of these changes on the website, the partner's own page is read again.
    FIGURES = {'retention_rate', 'average_project_size', 'largest_project_size', 'total_references_count'}

    name = fields.Char(required=True)
    active = fields.Boolean(
        default=True, help="Partners that leave the website are archived, so their history is kept.")
    odoo_id = fields.Integer(
        string='Website ID', required=True, copy=False, aggregator=None,
        help="The number at the end of the partner's link on odoo.com. "
             "Partners are matched by this number because names can change.")
    partner_url = fields.Char(string='Partner Page')
    current_status = fields.Selection(PARTNER_STATUSES, string='Status', required=True)
    country_id = fields.Many2one(
        'azk_odoo_partner_monitor.country', required=True, index=True, ondelete='restrict')
    first_seen_on = fields.Date(string='First Seen', default=fields.Date.context_today, copy=False)
    retention_rate = fields.Float(
        string='Retention (%)', aggregator='avg', help="From 0 to 100, as shown on the website.")
    total_references_count = fields.Integer(
        string='References on Website',
        help="Number of references the website announced during the last scrape.")
    largest_project_size = fields.Integer(
        string='Largest Project (Users)', aggregator='max')
    average_project_size = fields.Float(
        string='Average Project (Users)', aggregator='avg')
    project_size_bucket = fields.Selection(
        PROJECT_SIZE_BUCKETS, string='Project Size', compute='_compute_project_size_bucket', store=True,
        help="Group of the average project size. Stored, so it can be filtered and grouped in reports.")
    to_reprocess_references = fields.Boolean(
        string='To Reprocess', copy=False,
        help="The page of this partner must be scraped again.")
    status_history_ids = fields.One2many(
        'azk_odoo_partner_monitor.status.history', 'partner_id', string='Status History')
    reference_ids = fields.One2many(
        'azk_odoo_partner_monitor.reference', 'partner_id', string='References')
    active_reference_count = fields.Integer(
        string='References Saved', compute='_compute_active_reference_count',
        help="Number of listed references saved in this database.")
    references_checked_on = fields.Date(
        string='References Read On', copy=False, readonly=True,
        help="Partner pages are read again when the figures change, or after 30 days.")
    failed_attempts = fields.Integer(
        copy=False, readonly=True,
        help="Unsuccessful reads since the last success. The scheduled job stops trying after "
             f"{MAX_FAILED_ATTEMPTS} and tries again with the next daily run.")

    _odoo_id_unique = models.Constraint(
        'UNIQUE(odoo_id)', 'A partner with this website ID already exists (it may be archived).')
    _odoo_id_positive = models.Constraint(
        'CHECK(odoo_id > 0)', 'The website ID must be greater than zero.')

    @api.depends('average_project_size')
    def _compute_project_size_bucket(self):
        for partner in self:
            size = partner.average_project_size or 0  # no figure on the website counts as 0
            if size < 5:
                partner.project_size_bucket = 'lt5'
            elif size <= 10:
                partner.project_size_bucket = '5_10'
            elif size <= 25:
                partner.project_size_bucket = '11_25'
            else:
                partner.project_size_bucket = 'gt25'

    @api.depends('reference_ids.is_active')
    def _compute_active_reference_count(self):
        counts = dict(self.env['azk_odoo_partner_monitor.reference']._read_group(
            [('partner_id', 'in', self.ids), ('is_active', '=', True)],
            groupby=['partner_id'], aggregates=['__count'],
        ))
        for partner in self:
            partner.active_reference_count = counts.get(partner._origin, 0)

    # ------------------------------------------------------------------
    # Status history: recorded here, so no code path can forget it
    # ------------------------------------------------------------------

    @api.model_create_multi
    def create(self, vals_list):
        partners = super().create(vals_list)
        self.env['azk_odoo_partner_monitor.status.history'].create([
            {'partner_id': partner.id, 'new_status': partner.current_status} for partner in partners
        ])
        return partners

    def write(self, vals):
        if 'current_status' not in vals:
            return super().write(vals)
        changed = self.filtered(lambda partner: partner.current_status != vals['current_status'])
        previous = {partner.id: partner.current_status for partner in changed}
        result = super().write(vals)
        self.env['azk_odoo_partner_monitor.status.history'].create([
            {'partner_id': partner.id, 'previous_status': previous[partner.id], 'new_status': vals['current_status']}
            for partner in changed
        ])
        return result

    # ------------------------------------------------------------------
    # Synchronisation with odoo.com
    # ------------------------------------------------------------------

    @api.model
    def _values_from_card(self, card, country):
        """Field values for a partner, from its card in a country's partner list."""
        return {
            'name': card.name,
            'partner_url': card.url,
            'current_status': card.status,
            'country_id': country.id,
            'active': True,
            'retention_rate': _or_false(card.retention_rate),
            'average_project_size': _or_false(card.average_project_size),
            'largest_project_size': _or_false(card.largest_project_size),
            'total_references_count': _or_false(card.references_count),
        }

    def _archive_unlisted(self):
        """Archive partners that the website no longer lists.

        Their page left the website with them, so their listed references are marked
        removed: reports then count only the references listed on the website today.
        """
        self.reference_ids.filtered('is_active').write(
            {'is_active': False, 'removed_on': fields.Date.context_today(self)})
        self.active = False

    def action_sync_references(self):
        self.ensure_one()
        check_can_sync(self.env)
        references = read_website(self.env, lambda client: client.partner_references(self.partner_url or ''))
        summary = self._apply_references(references)
        return notification(
            self.env._("%s updated", self.name),
            self.env._("%(read)s references read: %(added)s new, %(removed)s removed.", **summary))

    def _apply_references(self, references):
        """Save the references read from the partner's own page.

        References are matched by their website ID, or by name for references
        typed by hand. Missing ones are marked as removed only when the number
        read matches the number announced in the partner list.
        """
        self.ensure_one()
        Reference = self.env['azk_odoo_partner_monitor.reference']
        listed = self.reference_ids.filtered('is_active')
        by_odoo_id = {reference.odoo_id: reference for reference in listed if reference.odoo_id}
        by_name = {reference.name: reference for reference in listed if not reference.odoo_id}

        kept, to_create = Reference, []
        for found in references:
            record = by_odoo_id.get(found.odoo_id) or by_name.pop(found.name, None)
            if record is None:
                to_create.append({'partner_id': self.id, 'odoo_id': found.odoo_id, 'name': found.name})
                continue
            if changes := changed_values(record, {'odoo_id': found.odoo_id, 'name': found.name}):
                record.write(changes)
            kept |= record

        complete = len(references) == self.total_references_count
        removed = (listed - kept) if complete else Reference
        removed.write({'is_active': False, 'removed_on': fields.Date.context_today(self)})
        # Odoo keeps changes in memory and writes them later, but inserts new rows at once.
        # Send the removals first, so a reference listed again does not collide with its
        # old record in the "only one listed copy" index.
        Reference.flush_model(['is_active'])
        created = Reference.create(to_create)
        self.write({'to_reprocess_references': not complete, 'references_checked_on': fields.Date.context_today(self)})
        return {'read': len(references), 'added': len(created), 'removed': len(removed)}


    # ------------------------------------------------------------------
    # Scheduled job: read the page of every queued partner
    # ------------------------------------------------------------------

    @api.model
    def _sync_queue_domain(self):
        return [('to_reprocess_references', '=', True), ('failed_attempts', '<', MAX_FAILED_ATTEMPTS),
                ('partner_url', '!=', False)]

    @api.model
    def _sync_queue(self):
        """Partners whose page must be read, least recently read first."""
        return self.search(self._sync_queue_domain(), order='references_checked_on asc nulls first, id')

    @api.model
    def _cron_sync_references(self):
        """Read the queued partner pages one at a time, saving after each one."""
        if self.env['azk_odoo_partner_monitor.country']._sync_queue():
            return  # countries first, so only one page is ever requested at a time
        Run = self.env['azk_odoo_partner_monitor.sync.run']
        partners = self._sync_queue()
        if not partners:
            Run._current()._finish()
            return
        Cron = self.env['ir.cron']
        if not Cron._commit_progress(remaining=len(partners)):
            return  # this run's time is used: Odoo runs the job again straight away
        run = Run._current_or_new()
        client = new_client()
        for partner in partners:
            client.set_time_limit(ITEM_TIME_LIMIT)
            partner._sync_references_in_job(client, run)
            if not Cron._commit_progress(1):
                return  # out of time: Odoo starts this job again and the queue continues
        if not self._sync_queue():
            run._finish()

    def _sync_references_in_job(self, client, run):
        """Read one partner page. A failure is logged and counted, and never stops the job."""
        self.ensure_one()
        Error = self.env['azk_odoo_partner_monitor.sync.error']
        try:
            with self.env.cr.savepoint():
                summary = self._apply_references(client.partner_references(self.partner_url))
        except CONCURRENCY_ERRORS:
            raise  # Odoo runs the job again; the partners already finished stay saved
        except Exception as error:  # noqa: BLE001 - one partner must not stop the others
            self.failed_attempts += 1
            Error._log(run, 'partner', error, partner=self)
            return
        run.partner_pages_read += 1
        if not self.to_reprocess_references:
            self.failed_attempts = 0
            return
        self.failed_attempts += 1
        if self.failed_attempts >= MAX_FAILED_ATTEMPTS:
            Error._log(run, 'partner', self.env._(
                "The website announces %(announced)s references, but %(read)s were read, "
                "after %(attempts)s attempts.",
                announced=self.total_references_count, read=summary['read'], attempts=self.failed_attempts,
            ), partner=self)

def _or_false(value):
    """Odoo stores False as an empty value: used for figures the website does not show."""
    return False if value is None else value
