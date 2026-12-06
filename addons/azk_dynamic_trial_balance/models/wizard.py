from odoo import api, fields, models
from odoo.exceptions import ValidationError

REPORT = 'azk_dynamic_trial_balance.dynamic_trial_balance_report'
CURRENCY_REPORT = 'azk_dynamic_trial_balance.dynamic_trial_balance_currency_report'
PREVIEW_ACTION = 'azk_dynamic_trial_balance.dynamic_trial_balance_action'


class DynamicTrialBalanceWizard(models.TransientModel):
    """The options of the Dynamic Trial Balance.

    A transient model: its records are temporary and cleaned up automatically,
    like a form that is filled in, used, and thrown away.
    """
    _name = 'azk_dynamic_trial_balance.wizard'
    _description = 'Dynamic Trial Balance'
    _check_company_auto = True

    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    date_from = fields.Date(string='Start Date', required=True, default=lambda self: self._default_date_from())
    date_to = fields.Date(string='End Date', required=True, default=fields.Date.context_today)

    # Options
    posted_entries = fields.Boolean(
        default=True, readonly=True, help="Posted entries are always included.")
    include_unposted = fields.Boolean(
        string='Include Unposted Entries',
        help="Also include draft entries. Cancelled entries are never included.")
    hierarchy_subtotals = fields.Boolean(
        string='Hierarchy and Subtotals',
        help="Show the accounts under their account groups, with a subtotal for each group.")
    hierarchy_only_parents = fields.Boolean(
        string='Hierarchy Only Parents',
        help="Show only the account groups, without the accounts, down to the chosen level.")
    account_level = fields.Selection(
        [(str(level), str(level)) for level in range(1, 6)],
        string='Account Level Up To', default='1',
        help="Deepest level of account groups to show. Level 1 is the top of the hierarchy.")

    # Filters (empty means everything)
    account_prefix_ids = fields.Many2many(
        'azk_dynamic_trial_balance.prefix', 'azk_dtb_wizard_prefix_rel', 'wizard_id', 'prefix_id',
        string='Accounts',
        help="Specify the account prefix to view only matching accounts. "
             "If no prefix is entered, all accounts will be displayed.")
    journal_ids = fields.Many2many(
        'account.journal', 'azk_dtb_wizard_journal_rel', 'wizard_id', 'journal_id',
        string='Journals', check_company=True,
        help="Select specific journals to include in the report, "
             "or leave the field empty to include all journals.")
    analytic_account_ids = fields.Many2many(
        'account.analytic.account', 'azk_dtb_wizard_analytic_rel', 'wizard_id', 'analytic_account_id',
        string='Analytic Accounts', check_company=True,
        help="Select specific analytic accounts to include in the report, "
             "or leave the field empty to include all.")

    # Display
    skip_zero_balance = fields.Boolean(
        string='Skip Zero Balance',
        help="Select this option to hide accounts that have neither an initial balance "
             "nor any transactions in this report.")
    show_amount_currency = fields.Boolean(
        string='Show Amount Currency',
        help="Enable this option to group the report by Account, followed by Amount Currency. "
             "This will show the sum of the Amount Currency for each account in its respective "
             "currency. Essentially, this option provides a breakdown of account balances by "
             "the transaction currency used.")

    def _default_date_from(self):
        today = fields.Date.context_today(self)
        return self.env.company.compute_fiscalyear_dates(today)['date_from']

    @api.onchange('hierarchy_subtotals')
    def _onchange_hierarchy_subtotals(self):
        if self.hierarchy_subtotals:
            self.hierarchy_only_parents = False

    @api.onchange('hierarchy_only_parents')
    def _onchange_hierarchy_only_parents(self):
        if self.hierarchy_only_parents:
            self.hierarchy_subtotals = False

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for wizard in self:
            if wizard.date_from > wizard.date_to:
                raise ValidationError(self.env._("The start date must be on or before the end date."))

    @api.constrains('hierarchy_subtotals', 'hierarchy_only_parents')
    def _check_one_hierarchy_mode(self):
        if any(wizard.hierarchy_subtotals and wizard.hierarchy_only_parents for wizard in self):
            raise ValidationError(self.env._(
                "Choose either Hierarchy and Subtotals or Hierarchy Only Parents, not both."))

    def _get_report(self):
        """The report to show: split by currency when "Show Amount Currency" is ticked."""
        return self.env.ref(CURRENCY_REPORT if self.show_amount_currency else REPORT)

    def action_preview(self):
        """Open the report on screen, in Odoo's report view, with the chosen options."""
        report = self._get_report()
        options = self._get_report_options()
        # The report screen selects the first journal group (multi-ledger) when it opens,
        # unless told not to: keep the journals chosen here, as Odoo's own links do.
        options['not_reset_journals_filter'] = True
        action = self.env['ir.actions.actions']._for_xml_id(PREVIEW_ACTION)
        action.update({
            'name': report.name,
            'context': {'report_id': report.id},
            'params': {'options': options, 'ignore_session': True},
        })
        return action

    def action_export_pdf(self):
        """Download the report as a PDF, with the chosen options."""
        return self._export('export_to_pdf')

    def action_export_xlsx(self):
        """Download the report as an Excel file, with the chosen options."""
        return self._export('export_to_xlsx')

    def _export(self, file_generator):
        # Odoo's own download action: the browser receives the file, like from the report view.
        report = self._get_report().with_company(self.company_id)
        return report.export_file(self._get_report_options(), file_generator)

    def _get_report_options(self):
        """The options of Odoo's report engine, built from the chosen filters."""
        self.ensure_one()
        filters = self._get_report_filters()
        previous_options = {
            'date': {
                'date_from': fields.Date.to_string(filters['date_from']),
                'date_to': fields.Date.to_string(filters['date_to']),
                'mode': 'range',
                'filter': 'custom',
            },
            'all_entries': 'draft' in filters['states'],
            'journals': [{'id': journal_id, 'model': 'account.journal', 'selected': True}
                         for journal_id in filters['journal_ids']],
            'not_reset_journals_filter': True,  # keep the chosen journals when the report opens
            'analytic_accounts': filters['analytic_account_ids'],
            'hide_0_lines': filters['skip_zero_balance'],
            # Read by our report handler; also kept when the options change in the preview.
            'azk_dtb': {
                'prefixes': filters['account_prefixes'],
                'hierarchy': filters['hierarchy'],
                'account_level': filters['account_level'] or 1,
            },
            # Show groups and currency lines open, rather than folded.
            'unfold_all': filters['hierarchy'] != 'none' or filters['show_amount_currency'],
        }
        report = self._get_report().with_company(self.company_id)
        return report.get_options(previous_options)

    def _get_report_filters(self):
        """The chosen options as plain values, ready for the report (Sprint 7)."""
        self.ensure_one()
        if self.hierarchy_only_parents:
            hierarchy = 'parents'
        elif self.hierarchy_subtotals:
            hierarchy = 'subtotals'
        else:
            hierarchy = 'none'
        return {
            'company_id': self.company_id.id,
            'date_from': self.date_from,
            'date_to': self.date_to,
            'states': ['posted', 'draft'] if self.include_unposted else ['posted'],
            'hierarchy': hierarchy,
            'account_level': int(self.account_level) if hierarchy == 'parents' else False,
            'account_prefixes': list(dict.fromkeys(self.account_prefix_ids.mapped('name'))),
            'journal_ids': self.journal_ids.ids,
            'analytic_account_ids': self.analytic_account_ids.ids,
            'skip_zero_balance': self.skip_zero_balance,
            'show_amount_currency': self.show_amount_currency,
        }
