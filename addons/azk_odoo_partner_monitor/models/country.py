from odoo import api, fields, models


class PartnerMonitorCountry(models.Model):
    _name = 'azk_odoo_partner_monitor.country'
    _description = 'Partner Monitor Country'
    _order = 'name, id'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    odoo_id = fields.Integer(
        string='Website ID', required=True, copy=False, aggregator=None,
        help="The number that identifies this country in odoo.com links. "
             "Countries are matched by this number because names can change.")
    total_partner_count = fields.Integer(
        string='Partners on Website',
        help="Number of partners the website announced for this country during the last scrape.")
    to_reprocess_partners = fields.Boolean(
        string='To Reprocess', copy=False,
        help="The partner list of this country must be scraped again.")
    partner_ids = fields.One2many(
        'azk_odoo_partner_monitor.partner', 'country_id', string='Partners')
    partner_count = fields.Integer(
        string='Partners Saved', compute='_compute_partner_count',
        help="Number of active partners saved in this database.")

    _odoo_id_unique = models.Constraint(
        'UNIQUE(odoo_id)', 'A country with this website ID already exists.')
    _odoo_id_positive = models.Constraint(
        'CHECK(odoo_id > 0)', 'The website ID must be greater than zero.')

    @api.depends('partner_ids', 'partner_ids.active')
    def _compute_partner_count(self):
        # One grouped query for all countries, instead of one query per country.
        counts = dict(self.env['azk_odoo_partner_monitor.partner']._read_group(
            [('country_id', 'in', self.ids), ('active', '=', True)],
            groupby=['country_id'], aggregates=['__count'],
        ))
        for country in self:
            country.partner_count = counts.get(country._origin, 0)

    def action_view_partners(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'azk_odoo_partner_monitor.partner_action')
        action['domain'] = [('country_id', '=', self.id)]
        action['context'] = {'default_country_id': self.id}
        return action
