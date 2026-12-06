from datetime import date

from odoo.tests import TransactionCase, tagged

MODULE = 'azk_dynamic_trial_balance'


@tagged('post_install', '-at_install')
class TestDemoData(TransactionCase):
    """The demo data is the known dataset that reviewers and the report tests rely on."""

    def setUp(self):
        super().setUp()
        self.opening = self.env.ref(f'{MODULE}.demo_move_opening', raise_if_not_found=False)
        if not self.opening:
            self.skipTest("The database was created without demo data.")
        self.company = self.opening.company_id
        self.moves = self.env['account.move'].browse(self.env['ir.model.data'].search([
            ('module', '=', MODULE), ('model', '=', 'account.move'),
        ]).mapped('res_id'))
        self.demo_year = self.opening.date.year + 1  # the year with the activity
        self.bank = self.opening.line_ids.filtered(lambda line: line.debit).account_id

    def posted_balance(self, account, until):
        lines = self.env['account.move.line'].search([
            ('account_id', '=', account.id), ('company_id', '=', self.company.id),
            ('parent_state', '=', 'posted'), ('date', '<=', until),
        ])
        return sum(lines.mapped('balance'))

    def test_account_groups_go_five_levels_deep(self):
        group, depth = self.bank.with_company(self.company).group_id, 0
        while group:
            depth += 1
            group = group.parent_id
        self.assertEqual(depth, 5)

    def test_entries_are_posted_draft_and_cancelled(self):
        states = sorted(self.moves.mapped('state'))
        self.assertEqual(states.count('posted'), 8)
        self.assertEqual(states.count('draft'), 2)
        self.assertEqual(states.count('cancel'), 1)

    def test_entries_span_the_opening_year_and_the_demo_year(self):
        self.assertEqual(set(self.moves.mapped('date')) and {d.year for d in self.moves.mapped('date')},
                         {self.demo_year - 1, self.demo_year})

    def test_entries_use_two_foreign_currencies(self):
        currencies = self.moves.line_ids.currency_id - self.company.currency_id
        self.assertEqual(len(currencies), 2)

    def test_entries_use_analytic_accounts_including_a_split(self):
        distributions = [line.analytic_distribution for line in self.moves.line_ids if line.analytic_distribution]
        self.assertTrue(distributions)
        self.assertTrue(any(len(distribution) == 2 for distribution in distributions))

    def test_entries_use_several_journals(self):
        self.assertGreaterEqual(len(self.moves.journal_id), 3)

    def test_known_bank_balances(self):
        self.assertEqual(self.posted_balance(self.bank, date(self.demo_year - 1, 12, 31)), 48000)
        self.assertEqual(self.posted_balance(self.bank, date(self.demo_year, 12, 31)), 52000)

    def test_creating_the_demo_again_changes_nothing(self):
        before = self.env['account.move'].search_count([('company_id', '=', self.company.id)])
        self.env[f'{MODULE}.demo']._create_demo_data()
        self.assertEqual(self.env['account.move'].search_count([('company_id', '=', self.company.id)]), before)
