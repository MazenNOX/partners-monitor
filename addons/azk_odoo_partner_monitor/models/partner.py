from odoo import api, fields, models

from .utils import changed_values, notification, read_website

# From the lowest level to the highest: the order decides what counts as a promotion.
PARTNER_STATUSES = [
    ('ready', 'Ready'),
    ('silver', 'Silver'),
    ('gold', 'Gold'),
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

    _odoo_id_unique = models.Constraint(
        'UNIQUE(odoo_id)', 'A partner with this website ID already exists (it may be archived).')
    _odoo_id_positive = models.Constraint(
        'CHECK(odoo_id > 0)', 'The website ID must be greater than zero.')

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

    def action_sync_references(self):
        self.ensure_one()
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
        self.to_reprocess_references = not complete
        return {'read': len(references), 'added': len(created), 'removed': len(removed)}


def _or_false(value):
    """Odoo stores False as an empty value: used for figures the website does not show."""
    return False if value is None else value
