from odoo import fields, models


class PartnerMonitorReference(models.Model):
    _name = 'azk_odoo_partner_monitor.reference'
    _description = 'Partner Reference'
    _order = 'is_active desc, name, id'

    partner_id = fields.Many2one(
        'azk_odoo_partner_monitor.partner', required=True, index=True, ondelete='cascade')
    # Stored copy of the partner's country, so reports can group by country.
    country_id = fields.Many2one(related='partner_id.country_id', store=True, string='Country')
    name = fields.Char(string='Client', required=True)
    odoo_id = fields.Integer(
        string='Website ID', copy=False, aggregator=None,
        help="The number at the end of the client's link on odoo.com. Empty for references typed by hand.")
    # Not called "active" on purpose: Odoo hides records whose "active" is False,
    # but removed references must stay visible as part of the history.
    is_active = fields.Boolean(string='Listed', default=True)
    added_on = fields.Date(default=fields.Date.context_today)
    removed_on = fields.Date()

    # A reference that is removed and later listed again gets a new record, so the
    # same client may appear several times, but only once as listed.
    _odoo_id_listed_unique = models.UniqueIndex(
        '(partner_id, odoo_id) WHERE is_active AND odoo_id IS NOT NULL',
        'This partner already lists this reference.')
    _removed_after_added = models.Constraint(
        'CHECK(removed_on >= added_on)', 'A reference cannot be removed before it was added.')
