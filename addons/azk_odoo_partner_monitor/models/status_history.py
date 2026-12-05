from odoo import api, fields, models

from .partner import PARTNER_STATUSES


class PartnerMonitorStatusHistory(models.Model):
    _name = 'azk_odoo_partner_monitor.status.history'
    _description = 'Partner Status Change'
    _order = 'change_date desc, id desc'
    _rec_name = 'partner_id'

    partner_id = fields.Many2one(
        'azk_odoo_partner_monitor.partner', required=True, index=True, ondelete='cascade')
    # Stored copy of the partner's country, so reports can group by country.
    country_id = fields.Many2one(related='partner_id.country_id', store=True, string='Country')
    previous_status = fields.Selection(PARTNER_STATUSES)
    new_status = fields.Selection(PARTNER_STATUSES, required=True)
    change_date = fields.Date(required=True, default=fields.Date.context_today)
    change_type = fields.Selection(
        [('initial', 'Initial'), ('promoted', 'Promoted'), ('demoted', 'Demoted')],
        compute='_compute_change_type', store=True)

    _status_differs = models.Constraint(
        'CHECK(previous_status IS DISTINCT FROM new_status)',
        'A status change needs two different statuses.')

    @api.depends('previous_status', 'new_status')
    def _compute_change_type(self):
        rank = {status: position for position, (status, _label) in enumerate(PARTNER_STATUSES)}
        for change in self:
            if not change.previous_status:
                change.change_type = 'initial'
            elif rank[change.new_status] > rank[change.previous_status]:
                change.change_type = 'promoted'
            else:
                change.change_type = 'demoted'
