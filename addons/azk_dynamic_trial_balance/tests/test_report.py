from odoo import fields
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

# The nine figures of a line, in column order.
COLUMNS = ('initial_debit', 'initial_credit', 'initial_balance',
           'debit', 'credit', 'balance',
           'end_debit', 'end_credit', 'end_balance')

# Expected trial balance of the demo dataset for its activity year, posted entries only.
# Computed by hand from the entries in models/demo.py; Odoo's own Trial Balance agrees.
EXPECTED_POSTED = {
    '101401': (50000, 2000, 48000, 8000, 4000, 4000, 58000, 6000, 52000),
    '121000': (12000, 0, 12000, 5500, 8000, -2500, 17500, 8000, 9500),
    '211000': (0, 0, 0, 0, 2500, -2500, 0, 2500, -2500),
    '301000': (0, 50000, -50000, 0, 0, 0, 0, 50000, -50000),
    '400000': (0, 0, 0, 0, 5500, -5500, 0, 5500, -5500),
    '611000': (0, 0, 0, 2500, 0, 2500, 2500, 0, 2500),
    '612000': (0, 0, 0, 1000, 0, 1000, 1000, 0, 1000),
    '630000': (0, 0, 0, 3000, 0, 3000, 3000, 0, 3000),
    # Income and expenses of earlier years move to the undistributed profits at the start of a year.
    '999999': (2000, 12000, -10000, 0, 0, 0, 2000, 12000, -10000),
}
EXPECTED_POSTED_TOTAL = (64000, 64000, 0, 20000, 20000, 0, 84000, 84000, 0)


class TrialBalanceCommon(AccountTestInvoicingCommon):
    """The demo dataset, created in the test framework's own company."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.dataset = cls.env['azk_dynamic_trial_balance.demo']._create_dataset(cls.env.company)
        cls.year = fields.Date.today().year - 1
        cls.report = cls.env.ref('azk_dynamic_trial_balance.dynamic_trial_balance_report')
        cls.Wizard = cls.env['azk_dynamic_trial_balance.wizard']

    def wizard(self, **values):
        return self.Wizard.create({'date_from': f'{self.year}-01-01', 'date_to': f'{self.year}-12-31', **values})

    def figures(self, lines):
        """{account code or 'Total': nine figures} for the account and total lines."""
        result = {}
        for line in lines:
            values = tuple(round(column['no_format'] or 0.0, 2) for column in line['columns'])
            if line['name'] == 'Total':
                result['Total'] = values
            elif self.report._get_model_info_from_id(line['id'])[0] == 'account.account':
                result[line['name'].split(' ')[0]] = values
        return result

    def report_figures(self, **values):
        options = self.wizard(**values)._get_report_options()
        return self.figures(self.report._get_lines(options))


@tagged('post_install', '-at_install')
class TestTrialBalanceFigures(TrialBalanceCommon):

    def test_nine_columns(self):
        options = self.wizard()._get_report_options()
        self.assertEqual(
            [(column['column_group_key'] in options['column_groups'], column['expression_label'])
             for column in options['columns']],
            [(True, label) for label in ('debit', 'credit', 'balance') * 3])
        self.assertEqual(len(options['column_headers'][0]), 3)  # Initial Balance, the period, End Balance

    def test_posted_entries_match_the_known_answers(self):
        figures = self.report_figures()
        self.assertEqual(figures.pop('Total'), EXPECTED_POSTED_TOTAL)
        self.assertEqual(figures, EXPECTED_POSTED)

    def test_every_line_adds_up(self):
        for code, values in self.report_figures(include_unposted=True).items():
            initial = values[0:3]
            movement = values[3:6]
            end = values[6:9]
            with self.subTest(account=code):
                for debit, credit, balance in (initial, movement, end):
                    self.assertAlmostEqual(balance, debit - credit, places=2)
                for position in range(3):
                    self.assertAlmostEqual(end[position], initial[position] + movement[position], places=2)

    def test_unposted_entries_are_added_and_cancelled_ones_never(self):
        figures = self.report_figures(include_unposted=True)
        self.assertEqual(figures['121000'][3:6], (6600, 8000, -1400))
        self.assertEqual(figures['400000'][3:6], (0, 6600, -6600))
        self.assertEqual(figures['600000'][3:6], (500, 0, 500))
        self.assertEqual(figures['211000'][3:6], (0, 3000, -3000))
        self.assertEqual(figures['Total'][3:6], (21600, 21600, 0))

    def test_journal_filter(self):
        bank_journal = self.dataset['moves']['collection'].journal_id
        figures = self.report_figures(journal_ids=[(6, 0, bank_journal.ids)])
        # Only bank journal entries: the collection, the salary and the rent, plus last year's rent.
        self.assertEqual(figures['101401'], (0, 2000, -2000, 8000, 4000, 4000, 8000, 6000, 2000))
        self.assertNotIn('400000', figures)
        self.assertNotIn('301000', figures)

    def test_analytic_filter_keeps_the_lines_of_that_department(self):
        sales = self.dataset['departments']['sales']
        figures = self.report_figures(analytic_account_ids=[(6, 0, sales.ids)])
        # Odoo's analytic filter keeps whole journal items that carry the analytic account.
        self.assertEqual(set(figures) - {'Total'}, {'612000', '630000'})
        self.assertEqual(figures['630000'][3], 3000)
        self.assertEqual(figures['612000'][3], 1000)

    def test_period_shorter_than_a_year(self):
        figures = self.report_figures(date_from=f'{self.year}-04-01', date_to=f'{self.year}-06-30')
        # Before April: opening, collection and the foreign sale are already in the initial balance.
        self.assertEqual(figures['101401'][0:3], (58000, 2000, 56000))
        self.assertEqual(figures['101401'][3:6], (0, 4000, -4000))


@tagged('post_install', '-at_install')
class TestPreview(TrialBalanceCommon):

    def test_preview_opens_the_report_with_the_chosen_options(self):
        bank_journal = self.dataset['moves']['collection'].journal_id
        action = self.wizard(include_unposted=True, journal_ids=[(6, 0, bank_journal.ids)]).action_preview()
        self.assertEqual(action['tag'], 'account_report')
        self.assertEqual(action['context']['report_id'], self.report.id)
        # A stored action, so reloading the browser page can open the report again.
        self.assertEqual(action['id'], self.env.ref('azk_dynamic_trial_balance.dynamic_trial_balance_action').id)
        options = action['params']['options']
        self.assertTrue(action['params']['ignore_session'])
        self.assertEqual((options['date']['date_from'], options['date']['date_to']),
                         (f'{self.year}-01-01', f'{self.year}-12-31'))
        self.assertTrue(options['all_entries'])
        self.assertEqual([journal['id'] for journal in options['journals']
                          if journal.get('model') == 'account.journal' and journal['selected']], bank_journal.ids)

    def test_preview_keeps_the_chosen_journals_with_journal_groups(self):
        # With journal groups (multi-ledger), the report screen selects the first group when
        # it opens, unless told not to; the PDF and Excel buttons would then disagree with it.
        bank_journal = self.dataset['moves']['collection'].journal_id
        self.env['account.journal.group'].create({'name': 'Ledger without bank', 'company_id': self.env.company.id,
                                                  'excluded_journal_ids': [(6, 0, bank_journal.ids)]})
        action = self.wizard(journal_ids=[(6, 0, bank_journal.ids)]).action_preview()
        # What the report screen asks for when it opens.
        options = self.report.get_options({**action['params']['options'], 'is_opening_report': True})
        self.assertEqual([journal['id'] for journal in options['journals']
                          if journal.get('model') == 'account.journal' and journal['selected']], bank_journal.ids)
        self.assertFalse(options.get('selected_journal_groups'))

    def test_skip_zero_balance_uses_the_report_option(self):
        self.assertTrue(self.wizard(skip_zero_balance=True)._get_report_options()['hide_0_lines'])
        self.assertFalse(self.wizard()._get_report_options()['hide_0_lines'])
