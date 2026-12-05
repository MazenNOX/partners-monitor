from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    partner_monitor_notify_user_id = fields.Many2one(
        'res.users', string='Notify on Sync Problems',
        config_parameter='azk_odoo_partner_monitor.notify_user_id',
        domain=[('share', '=', False)],
        help="Receives a message in their chatter when a sync finishes with errors. "
             "By default, the administrator who installed the module.")
