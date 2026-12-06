from odoo import api, fields, models
from odoo.exceptions import ValidationError


class DynamicTrialBalancePrefix(models.TransientModel):
    """One account code prefix typed in the wizard's Accounts field (shown as a tag)."""
    _name = 'azk_dynamic_trial_balance.prefix'
    _description = 'Account Code Prefix'
    _order = 'id'

    name = fields.Char(string='Prefix', required=True)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if isinstance(vals.get('name'), str):
                vals['name'] = vals['name'].strip()
        return super().create(vals_list)

    @api.constrains('name')
    def _check_name(self):
        if any(not prefix.name for prefix in self):
            raise ValidationError(self.env._("An account prefix cannot be empty."))
