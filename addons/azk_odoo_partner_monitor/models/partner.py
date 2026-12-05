from odoo import fields, models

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

    _odoo_id_unique = models.Constraint(
        'UNIQUE(odoo_id)', 'A partner with this website ID already exists (it may be archived).')
    _odoo_id_positive = models.Constraint(
        'CHECK(odoo_id > 0)', 'The website ID must be greater than zero.')
