import json
from collections import defaultdict

from odoo import api, fields, models
from odoo.tools import SQL, format_date

from odoo.addons.account_reports.models.account_report import LINE_ID_HIERARCHY_DELIMITER

HIERARCHY_MODES = ('none', 'subtotals', 'parents')
MAX_LEVEL = 5


class DynamicTrialBalanceReportHandler(models.AbstractModel):
    """The calculations of the Dynamic Trial Balance.

    It inherits Odoo's Trial Balance handler, so the figures come from the same engine
    (including moving earlier years' income and expenses to the undistributed profits),
    and changes only what this report does differently.

    This report's own options live in ``options['azk_dtb']``:
    ``prefixes`` (account code prefixes), ``hierarchy`` ('none', 'subtotals' or 'parents')
    and ``account_level`` (1 to 5, for 'parents').
    """
    _name = 'azk_dynamic_trial_balance.report.handler'
    _inherit = 'account.trial.balance.report.handler'
    _description = 'Dynamic Trial Balance Report Handler'

    # ------------------------------------------------------------------
    # Options
    # ------------------------------------------------------------------

    def _custom_options_initializer(self, report, options, previous_options):
        super()._custom_options_initializer(report, options, previous_options=previous_options)
        previous = previous_options.get('azk_dtb') or {}
        hierarchy = previous.get('hierarchy') if previous.get('hierarchy') in HIERARCHY_MODES else 'none'
        try:
            level = min(max(int(previous.get('account_level') or 1), 1), MAX_LEVEL)
        except (TypeError, ValueError):
            level = 1
        prefixes = list(dict.fromkeys(
            str(prefix).strip() for prefix in previous.get('prefixes') or [] if str(prefix).strip()))
        options['azk_dtb'] = {'hierarchy': hierarchy, 'account_level': level, 'prefixes': prefixes}
        if any(column['expression_label'] == 'amount_currency' for column in options['columns']):
            # The "by currency" variant shows amounts in several currencies: show their symbols.
            options['multi_currency'] = True
            # Coming from another report (the variant switcher): open the currency lines.
            if previous_options.get('report_id') != report.id:
                options['unfold_all'] = True
        # Our filter bar: Odoo's, plus account prefixes and the hierarchy choice.
        options['custom_display_config'].setdefault('components', {})['AccountReportFilters'] = 'DynamicTrialBalanceFilters'
        # The PDF header: the period, this report's options, then Odoo's own filters.
        options['custom_display_config'].setdefault('pdf_export', {})['pdf_export_filters'] =             'azk_dynamic_trial_balance.pdf_export_filters'
        options['azk_dtb_period'] = self._period_label(options)

    @api.model
    def _period_label(self, options):
        date_from = options['date'].get('date_from')
        date_to = format_date(self.env, fields.Date.to_date(options['date']['date_to']))
        if not date_from:
            return self.env._("Until %s", date_to)
        return self.env._("From %(start)s to %(end)s",
                          start=format_date(self.env, fields.Date.to_date(date_from)), end=date_to)

    @api.model
    def _display_single_column_for_initial_and_end_sections(self, options):
        # Odoo shows a single Balance column for the initial and end balances.
        # This report shows debit, credit and balance in all three sections.
        return False

    # ------------------------------------------------------------------
    # Lines
    # ------------------------------------------------------------------

    def _custom_line_postprocessor(self, report, options, lines):
        lines = super()._custom_line_postprocessor(report, options, lines)
        for line in lines:
            self._compute_end_columns(report, options, line)

        # The steps below need the whole report. This method also runs when a single line
        # is expanded, with only that line's children; the total line tells them apart.
        if any(self._is_total(report, line) for line in lines):
            settings = options.get('azk_dtb') or {}
            removed = False
            if settings.get('prefixes'):
                codes = self._account_codes(report, lines)
                prefixes = tuple(settings['prefixes'])
                lines, removed = self._remove_account_lines(
                    report, lines, lambda line, account_id: not codes.get(account_id, '').startswith(prefixes))
            if options.get('hide_0_lines'):
                lines, removed_zero = self._remove_account_lines(
                    report, lines, lambda line, account_id: self._is_zero_line(line))
                removed = removed or removed_zero
            if removed:
                self._compute_total(report, lines)
            if settings.get('hierarchy') in ('subtotals', 'parents'):
                # Built after the filters, so the groups only add up the accounts shown.
                lines = report._create_hierarchy(lines, options)
                if settings['hierarchy'] == 'parents':
                    lines = self._keep_groups_up_to(report, lines, settings.get('account_level') or 1)
                lines = self._add_group_totals(report, options, lines)

        self._show_currency_amounts(report, lines)
        return lines

    def _compute_end_columns(self, report, options, line):
        """End balance = initial balance + movement, for each of debit, credit and balance.

        Odoo's own step expects one Balance column in the initial section and adds it to the
        debits. With debit, credit and balance there, the opening amounts would be counted
        twice, so the end columns are computed again here, column by column.
        """
        totals = defaultdict(float)
        seen = set()
        end_columns = []
        for column in line['columns']:
            block, kind = self._column_block(options, column)
            key = (block, column['expression_label'])
            if kind in ('initial_balance', 'period') and isinstance(column.get('no_format'), (int, float)):
                totals[key] += column['no_format']
                seen.add(key)
            elif kind == 'end_balance':
                end_columns.append((key, column))
        currency = report.env.company.currency_id
        for key, column in end_columns:
            if key in seen:
                column['no_format'] = totals[key]
                column['is_zero'] = currency.is_zero(totals[key])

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

    @api.model
    def _is_total(self, report, line):
        """The report's own total line. Accounts (in the currency variant) and groups can
        have a "Total <name>" line of their own: its parent is the account or the group."""
        if report._parse_line_id(line['id'])[-1][0] != 'total':
            return False
        parent = line.get('parent_id')
        return not parent or report._get_model_info_from_id(parent)[0] not in ('account.account', 'account.group')

    @api.model
    def _add_group_totals(self, report, options, lines):
        """Put a "Total <group>" line under each opened group, as Odoo does for its sections.

        With the company setting "totals below sections", Odoo shows an opened section's
        figures on a total line under it, and leaves the section line empty. Odoo adds those
        total lines before this handler builds the groups, so they are added here.
        """
        if not report.env.company.totals_below_sections or options.get('ignore_totals_below_sections'):
            return lines
        parents = {line.get('parent_id') for line in lines}
        result, waiting = [], []
        for line in lines:
            # A group's total goes after the last line inside it.
            while waiting and not line['id'].startswith(waiting[-1]['parent_id'] + LINE_ID_HIERARCHY_DELIMITER):
                result.append(waiting.pop())
            result.append(line)
            if line['id'] in parents and report._get_model_info_from_id(line['id'])[0] == 'account.group':
                waiting.append(report._generate_total_below_section_line(line))
        result.extend(reversed(waiting))
        return result

    @api.model
    def _account_codes(self, report, lines):
        account_ids = [record_id for model, record_id in
                       (report._get_model_info_from_id(line['id']) for line in lines) if model == 'account.account']
        return {account.id: account.code or '' for account in self.env['account.account'].browse(account_ids)}

    @api.model
    def _remove_account_lines(self, report, lines, should_remove):
        """Remove the account lines for which ``should_remove(line, account_id)`` is true,
        with the lines under them (journal items, currencies)."""
        removed_ids = set()
        kept = []
        for line in lines:
            if line.get('parent_id') in removed_ids:
                removed_ids.add(line['id'])
                continue
            model, record_id = report._get_model_info_from_id(line['id'])
            if model == 'account.account' and should_remove(line, record_id):
                removed_ids.add(line['id'])
                continue
            kept.append(line)
        return kept, bool(removed_ids)

    @api.model
    def _is_zero_line(self, line):
        return all(column.get('is_zero', True) for column in line['columns']
                   if isinstance(column.get('no_format'), (int, float)))

    @api.model
    def _compute_total(self, report, lines):
        """Make the total the sum of the account lines that are left."""
        total = next((line for line in lines if self._is_total(report, line)), None)
        if not total:
            return
        accounts = [line for line in lines if report._get_model_info_from_id(line['id'])[0] == 'account.account']
        currency = report.env.company.currency_id
        for index, column in enumerate(total['columns']):
            if column.get('expression_label') == 'amount_currency':
                continue
            value = sum(line['columns'][index]['no_format'] for line in accounts
                        if isinstance(line['columns'][index].get('no_format'), (int, float)))
            column['no_format'] = value
            column['is_zero'] = currency.is_zero(value)

    @api.model
    def _keep_groups_up_to(self, report, lines, level):
        """Keep only the account groups down to ``level``, and the total: no accounts."""
        Group = self.env['account.group']
        depths = {}

        def depth(group):
            if group.id not in depths:
                depths[group.id] = 1 + (depth(group.parent_id) if group.parent_id else 0)
            return depths[group.id]

        kept = []
        for line in lines:
            model, record_id = report._get_model_info_from_id(line['id'])
            if model == 'account.group' and (not record_id or depth(Group.browse(record_id)) <= level):
                kept.append(line)
            elif self._is_total(report, line):
                kept.append(line)
        parents = {line.get('parent_id') for line in kept}
        for line in kept:
            if line['id'] not in parents:
                # Nothing under it any more: shown closed, with its own figures.
                line['unfoldable'] = False
                line['unfolded'] = False
        return kept

    @api.model
    def _show_currency_amounts(self, report, lines):
        """Amounts in a foreign currency only mean something on a currency line: show them
        there with their currency, and leave them empty elsewhere."""
        for line in lines:
            model, record_id = report._get_model_info_from_id(line['id'])
            for column in line['columns']:
                if column.get('expression_label') != 'amount_currency':
                    continue
                if model == 'res.currency' and isinstance(column.get('no_format'), (int, float)):
                    column['format_params'] = {**(column.get('format_params') or {}), 'currency_id': record_id}
                else:
                    column['no_format'] = None
                    column['is_zero'] = True

    # ------------------------------------------------------------------
    # Amount in currency
    # ------------------------------------------------------------------

    def _report_custom_engine_amount_currency(self, expressions, options, date_scope, current_groupby, next_groupby,
                                              offset=0, limit=None, warnings=None):
        """Sum of the amounts in their own currency, for lines grouped by currency.

        Amounts in different currencies cannot be added up, so account and total lines get none.
        """
        report = self.env['account.report'].browse(options['report_id'])
        groupbys = [current_groupby] if current_groupby and not isinstance(current_groupby, list) else current_groupby or []
        report._check_groupby_fields(groupbys)
        if not groupbys:
            return {'amount_currency': None, 'has_sublines': False}
        if groupbys[-1] != 'currency_id':
            return []

        # Like the trial balance itself: income and expenses of earlier years are not part of
        # an account's initial balance (they move to the undistributed profits).
        domain = []
        if fiscalyear_start := options.get('trial_balance_block_fiscalyear_start'):
            domain = ['|', ('account_id.include_initial_balance', '=', True), ('date', '>=', fiscalyear_start)]
        query = report._get_report_query(options, date_scope, domain=domain)
        keys = [SQL.identifier(f'key_{index}') for index in range(len(groupbys))]
        self.env.cr.execute(SQL(
            """
            SELECT %(select_keys)s,
                   COALESCE(SUM(account_move_line.amount_currency), 0.0) AS amount_currency
              FROM %(table_references)s
             WHERE %(search_condition)s
          GROUP BY %(group_keys)s
            """,
            select_keys=SQL(', ').join(
                SQL('%s AS %s', self._get_sql_expression_for_field(options, query, groupby), key)
                for groupby, key in zip(groupbys, keys)),
            table_references=query.from_clause,
            search_condition=query.where_clause,
            group_keys=SQL(', ').join(keys),
        ))
        return [
            (row['key_0'] if len(groupbys) == 1 else tuple(row[f'key_{index}'] for index in range(len(groupbys))),
             {'amount_currency': row['amount_currency'], 'has_sublines': False})
            for row in self.env.cr.dictfetchall()
        ]
