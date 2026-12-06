import json
from collections import defaultdict

from odoo import api, models


class DynamicTrialBalanceReportHandler(models.AbstractModel):
    """The calculations of the Dynamic Trial Balance.

    It inherits Odoo's Trial Balance handler, so the figures come from the same engine
    (including moving earlier years' income and expenses to the undistributed profits),
    and changes only what this report does differently.
    """
    _name = 'azk_dynamic_trial_balance.report.handler'
    _inherit = 'account.trial.balance.report.handler'
    _description = 'Dynamic Trial Balance Report Handler'

    @api.model
    def _display_single_column_for_initial_and_end_sections(self, options):
        # Odoo shows a single Balance column for the initial and end balances.
        # This report shows debit, credit and balance in all three sections.
        return False

    def _custom_line_postprocessor(self, report, options, lines):
        lines = super()._custom_line_postprocessor(report, options, lines)
        for line in lines:
            self._compute_end_columns(report, options, line)
        return lines

    def _compute_end_columns(self, report, options, line):
        """End balance = initial balance + movement, for each of debit, credit and balance.

        Odoo's own step expects one Balance column in the initial section and adds it to the
        debits. With debit, credit and balance there, the opening amounts would be counted
        twice, so the end columns are computed again here, column by column.
        """
        totals = defaultdict(float)
        end_columns = []
        for column in line['columns']:
            block, kind = self._column_block(options, column)
            if kind in ('initial_balance', 'period') and isinstance(column.get('no_format'), (int, float)):
                totals[block, column['expression_label']] += column['no_format']
            elif kind == 'end_balance':
                end_columns.append((block, column))
        currency = report.env.company.currency_id
        for block, column in end_columns:
            value = totals[block, column['expression_label']]
            column['no_format'] = value
            column['is_zero'] = currency.is_zero(value)

    @api.model
    def _column_block(self, options, column):
        """The block a column belongs to, and whether it is initial, period or end.

        Columns of the same block (and the same horizontal or analytic group, if any) add up.
        """
        group = options['column_groups'][column['column_group_key']]
        forced = group['forced_options']
        block = (
            forced.get('trial_balance_column_block_id'),
            json.dumps(group.get('horizontal_groupby_element', {}), sort_keys=True),
            tuple(forced.get('analytic_accounts_list', [])),
        )
        return block, forced.get('trial_balance_column_type')
