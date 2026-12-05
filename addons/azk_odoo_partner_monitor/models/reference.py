from odoo import fields, models


class PartnerMonitorReference(models.Model):
    _name = 'azk_odoo_partner_monitor.reference'
    _description = 'Partner Reference'
    _order = 'is_active desc, name, id'

    partner_id = fields.Many2one(
        'azk_odoo_partner_monitor.partner', required=True, index=True, ondelete='cascade')
    name = fields.Char(string='Client', required=True)
    # Not called "active" on purpose: Odoo hides records whose "active" is False,
    # but removed references must stay visible as part of the history.
    is_active = fields.Boolean(string='Listed', default=True)
    added_on = fields.Date(default=fields.Date.context_today)
    removed_on = fields.Date()

    _removed_after_added = models.Constraint(
        'CHECK(removed_on >= added_on)', 'A reference cannot be removed before it was added.')
