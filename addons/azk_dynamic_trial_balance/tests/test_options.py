from odoo import Command
from odoo.tests import tagged

from .test_report import EXPECTED_POSTED, TrialBalanceCommon


@tagged('post_install', '-at_install')
class TestOptions(TrialBalanceCommon):

    def lines(self, **values):
        wizard = self.wizard(**values)
        report = wizard._get_report()
        return report, report._get_lines(wizard._get_report_options())

    def rows(self, **values):
        """[(model, name, nine figures)] in report order, for a quick look at the structure."""
        report, lines = self.lines(**values)
        return [
            (report._get_model_info_from_id(line['id'])[0] or 'total', line['name'],
             tuple(round(column['no_format'], 2) if isinstance(column['no_format'], (int, float)) else None
                   for column in line['columns']))
            for line in lines
        ]

    # Account prefixes

    def test_prefixes_keep_only_matching_accounts_and_total_them(self):
        figures = self.report_figures(account_prefix_ids=[Command.create({'name': '4'}), Command.create({'name': '6'})])
        total = figures.pop('Total')
        self.assertEqual(set(figures), {'400000', '611000', '612000', '630000'})
        self.assertEqual(figures['612000'], EXPECTED_POSTED['612000'])
        # The total is the total of the accounts shown.
        self.assertEqual(total[3:6], (6500, 5500, 1000))

    def test_prefix_matches_the_start_of_the_code_only(self):
        figures = self.report_figures(account_prefix_ids=[Command.create({'name': '1014'})])
        self.assertEqual(set(figures), {'101401', 'Total'})
        self.assertEqual(figures['Total'], figures['101401'])

    # Skip zero balance

    def test_skip_zero_balance_hides_accounts_with_nothing_in_them(self):
        zero_account = self.dataset['moves']['draft_expense'].line_ids.account_id.filtered(
            lambda account: account.account_type == 'expense')
        bank = self.dataset['moves']['opening'].line_ids.filtered('debit').account_id
        sales = self.dataset['moves']['sale_foreign'].line_ids.filtered('credit').account_id
        move = self.env['account.move'].create({
            'move_type': 'entry', 'date': f'{self.year}-10-01',
            'journal_id': self.dataset['moves']['opening'].journal_id.id,
            'line_ids': [
                Command.create({'account_id': bank.id, 'debit': 100}),
                Command.create({'account_id': sales.id, 'credit': 100}),
                Command.create({'account_id': zero_account.id, 'debit': 0, 'credit': 0}),
            ],
        })
        move.action_post()
        self.assertIn(zero_account.code, self.report_figures())
        self.assertNotIn(zero_account.code, self.report_figures(skip_zero_balance=True))

    # Hierarchy

    def test_hierarchy_with_subtotals_shows_groups_and_accounts(self):
        rows = self.rows(hierarchy_subtotals=True)
        names = [name for _model, name, _values in rows]
        self.assertIn('101401 Bank', names)
        for group in ('1 Assets', '10 Current Assets', '101 Cash and Bank', '1014 Bank and Payments', '10140 Bank Accounts'):
            self.assertIn(group, names)
        # The groups come before their accounts, outermost first.
        self.assertLess(names.index('1 Assets'), names.index('10140 Bank Accounts'))
        self.assertLess(names.index('10140 Bank Accounts'), names.index('101401 Bank'))
        values = {name: figures for _model, name, figures in rows}
        self.assertEqual(values['1 Assets'][6:9], (75500, 14000, 61500))  # Bank + Receivable
        self.assertEqual(values['6 Expenses'][6:9], (6500, 0, 6500))
        self.assertEqual(rows[-1][1], 'Total')

    def test_only_parents_level_1_shows_only_the_top_groups(self):
        rows = self.rows(hierarchy_only_parents=True, account_level='1')
        self.assertEqual([name for _model, name, _values in rows],
                         ['1 Assets', '2 Liabilities', '3 Equity', '4 Income', '6 Expenses', '9 Other', 'Total'])
        values = {name: figures for _model, name, figures in rows}
        self.assertEqual(values['2 Liabilities'][6:9], (0, 2500, -2500))
        self.assertEqual(values['Total'][6:9], (84000, 84000, 0))

    def test_only_parents_level_2_adds_the_second_level(self):
        names = [name for model, name, _values in self.rows(hierarchy_only_parents=True, account_level='2')]
        self.assertIn('10 Current Assets', names)
        self.assertIn('63 Salaries', names)
        self.assertNotIn('101 Cash and Bank', names)
        self.assertFalse([name for name in names if name[:6].isdigit()], "no account lines")

    def test_prefix_and_hierarchy_together(self):
        self.env.company.totals_below_sections = False
        names = [name for model, name, _values in self.rows(
            hierarchy_subtotals=True, account_prefix_ids=[Command.create({'name': '63'})])]
        self.assertEqual(names, ['6 Expenses', '63 Salaries', '630000 Salary Expenses', 'Total'])

    def test_subtotals_below_groups_when_the_company_wants_them(self):
        # With "totals below sections" (an Accounting setting), Odoo shows an opened group's
        # figures on a total line under it, and leaves the group line itself empty.
        self.env.company.totals_below_sections = True
        rows = self.rows(hierarchy_subtotals=True, account_prefix_ids=[Command.create({'name': '63'})])
        self.assertEqual([name for _model, name, _values in rows], [
            '6 Expenses', '63 Salaries', '630000 Salary Expenses', 'Total 63 Salaries', 'Total 6 Expenses', 'Total'])
        values = {name: figures for _model, name, figures in rows}
        self.assertEqual(values['Total 6 Expenses'], values['6 Expenses'])
        self.assertEqual(values['Total 6 Expenses'][6:9], (3000, 0, 3000))
        self.assertEqual(values['Total'][6:9], (3000, 0, 3000))

    def test_only_parents_shows_the_figures_of_the_deepest_groups(self):
        # The deepest groups have nothing under them: they must not be shown as opened,
        # or Odoo leaves their figures out, waiting for a total line below.
        self.env.company.totals_below_sections = True
        report, lines = self.lines(hierarchy_only_parents=True, account_level='2')
        by_name = {line['name']: line for line in lines}
        self.assertFalse(by_name['10 Current Assets']['unfolded'])
        self.assertTrue(by_name['1 Assets']['unfolded'])
        # The group's total closes it: after its subgroups, before the next group.
        names = [line['name'] for line in lines]
        inside = lines[names.index('1 Assets') + 1:names.index('Total 1 Assets')]
        self.assertIn('10 Current Assets', [line['name'] for line in inside])
        self.assertEqual({line['parent_id'] for line in inside}, {by_name['1 Assets']['id']})
        self.assertEqual(names[names.index('Total 1 Assets') + 1], '2 Liabilities')
        self.assertEqual(names[-1], 'Total')

    # Amount currency

    def test_amount_currency_splits_accounts_by_currency(self):
        report, lines = self.lines(show_amount_currency=True)
        self.assertEqual(report, self.env.ref('azk_dynamic_trial_balance.dynamic_trial_balance_currency_report'))
        by_name = {}
        account = None
        for line in lines:
            model = report._get_model_info_from_id(line['id'])[0]
            if model == 'account.account':
                account = line['name'].split(' ')[0]
            elif model == 'res.currency':
                by_name[account, line['name']] = line
        eur = self.dataset['moves']['sale_foreign'].line_ids.currency_id.name
        gbp = self.dataset['moves']['equipment_foreign'].line_ids.currency_id.name
        company_currency = self.env.company.currency_id.name

        def figures(line):
            return [column['no_format'] for column in line['columns']]

        # Columns: debit, credit, balance, amount currency, for initial, period and end.
        receivable_eur = figures(by_name['121000', eur])
        self.assertEqual(receivable_eur[4:8], [5500, 0, 5500, 5000])
        self.assertEqual(receivable_eur[8:12], [5500, 0, 5500, 5000])
        receivable_company = figures(by_name['121000', company_currency])
        self.assertEqual(receivable_company[0:4], [12000, 0, 12000, 12000])
        self.assertEqual(receivable_company[8:12], [12000, 8000, 4000, 4000])
        self.assertEqual(figures(by_name['211000', gbp])[4:8], [0, 2500, -2500, -2000])

    def test_amount_currency_is_shown_with_its_currency_symbol(self):
        report, lines = self.lines(show_amount_currency=True)
        eur = self.dataset['moves']['sale_foreign'].line_ids.currency_id
        line = next(line for line in lines if report._get_model_info_from_id(line['id']) == ('res.currency', eur.id))
        amounts = [column for column in line['columns'] if column['expression_label'] == 'amount_currency']
        self.assertTrue(all(eur.symbol in column['name'] for column in amounts if column['no_format']))

    def test_amount_currency_is_blank_on_account_lines(self):
        report, lines = self.lines(show_amount_currency=True)
        account_line = next(line for line in lines if report._get_model_info_from_id(line['id'])[0] == 'account.account')
        self.assertFalse([column for column in account_line['columns']
                          if column['expression_label'] == 'amount_currency' and column['no_format']])

    def test_account_subtotals_are_not_taken_for_the_report_total(self):
        # The currency variant adds a "Total <account>" line under each account. Only the
        # report's own total must be recomputed when accounts are filtered out.
        report, lines = self.lines(show_amount_currency=True, account_prefix_ids=[Command.create({'name': '12'})])
        account = next(line for line in lines if report._get_model_info_from_id(line['id'])[0] == 'account.account')
        total = lines[-1]
        self.assertEqual(total['name'], 'Total')

        def money(line):
            return [column['no_format'] for column in line['columns'] if column['expression_label'] != 'amount_currency']

        self.assertEqual(money(total), money(account))

    def test_hierarchy_works_with_the_currency_variant(self):
        rows = self.rows(show_amount_currency=True, hierarchy_only_parents=True, account_level='1')
        self.assertEqual([name for _model, name, _values in rows],
                         ['1 Assets', '2 Liabilities', '3 Equity', '4 Income', '6 Expenses', '9 Other', 'Total'])

    def test_switching_to_the_currency_variant_opens_the_currency_lines(self):
        main_options = self.wizard()._get_report_options()
        variant = self.env.ref('azk_dynamic_trial_balance.dynamic_trial_balance_currency_report')
        self.assertFalse(main_options['unfold_all'])
        self.assertTrue(variant.get_options(main_options)['unfold_all'])

    # The options travel with the report

    def test_options_are_kept_in_the_report_options(self):
        options = self.wizard(hierarchy_only_parents=True, account_level='3',
                              account_prefix_ids=[Command.create({'name': '1'})])._get_report_options()
        self.assertEqual(options['azk_dtb'], {'hierarchy': 'parents', 'account_level': 3, 'prefixes': ['1']})
        self.assertTrue(options['unfold_all'])
