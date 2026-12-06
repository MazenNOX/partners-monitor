from datetime import date

from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import Form, new_test_user, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

# Exact help texts from the assessment.
HELP_TEXTS = {
    'account_prefix_ids': "Specify the account prefix to view only matching accounts. "
                          "If no prefix is entered, all accounts will be displayed.",
    'journal_ids': "Select specific journals to include in the report, "
                   "or leave the field empty to include all journals.",
    'analytic_account_ids': "Select specific analytic accounts to include in the report, "
                            "or leave the field empty to include all.",
    'skip_zero_balance': "Select this option to hide accounts that have neither an initial balance "
                         "nor any transactions in this report.",
    'show_amount_currency': "Enable this option to group the report by Account, followed by Amount Currency. "
                            "This will show the sum of the Amount Currency for each account in its respective "
                            "currency. Essentially, this option provides a breakdown of account balances by "
                            "the transaction currency used.",
}


@tagged('post_install', '-at_install')
class TestWizard(AccountTestInvoicingCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Wizard = cls.env['azk_dynamic_trial_balance.wizard']
        cls.Prefix = cls.env['azk_dynamic_trial_balance.prefix']

    def test_defaults_cover_the_current_fiscal_year_up_to_today(self):
        wizard = self.Wizard.create({})
        today = fields.Date.context_today(wizard)
        fiscal_year = self.env.company.compute_fiscalyear_dates(today)
        self.assertEqual((wizard.date_from, wizard.date_to), (fiscal_year['date_from'], today))
        self.assertEqual(wizard.company_id, self.env.company)
        self.assertTrue(wizard.posted_entries)
        for option in ('include_unposted', 'hierarchy_subtotals', 'hierarchy_only_parents',
                       'skip_zero_balance', 'show_amount_currency'):
            self.assertFalse(wizard[option], option)

    def test_default_filters_mean_everything(self):
        wizard = self.Wizard.create({'date_from': '2025-01-01', 'date_to': '2025-12-31'})
        self.assertEqual(wizard._get_report_filters(), {
            'company_id': self.env.company.id,
            'date_from': date(2025, 1, 1),
            'date_to': date(2025, 12, 31),
            'states': ['posted'],
            'hierarchy': 'none',
            'account_level': False,
            'account_prefixes': [],
            'journal_ids': [],
            'analytic_account_ids': [],
            'skip_zero_balance': False,
            'show_amount_currency': False,
        })

    def test_every_option_becomes_a_report_filter(self):
        journal = self.company_data['default_journal_misc']
        plan = self.env['account.analytic.plan'].create({'name': 'Trial Balance Test Plan'})
        analytic = self.env['account.analytic.account'].create({'name': 'Sales', 'plan_id': plan.id})
        wizard = self.Wizard.create({
            'date_from': '2025-01-01',
            'date_to': '2025-06-30',
            'include_unposted': True,
            'hierarchy_only_parents': True,
            'account_level': '2',
            'account_prefix_ids': [Command.create({'name': ' 10 '}), Command.create({'name': '4'})],
            'journal_ids': [Command.set(journal.ids)],
            'analytic_account_ids': [Command.set(analytic.ids)],
            'skip_zero_balance': True,
            'show_amount_currency': True,
        })
        filters = wizard._get_report_filters()
        self.assertEqual(filters['states'], ['posted', 'draft'])
        self.assertEqual((filters['hierarchy'], filters['account_level']), ('parents', 2))
        self.assertEqual(filters['account_prefixes'], ['10', '4'])
        self.assertEqual(filters['journal_ids'], journal.ids)
        self.assertEqual(filters['analytic_account_ids'], analytic.ids)
        self.assertTrue(filters['skip_zero_balance'] and filters['show_amount_currency'])

    def test_hierarchy_with_subtotals_is_its_own_mode(self):
        wizard = self.Wizard.create({'hierarchy_subtotals': True})
        self.assertEqual(wizard._get_report_filters()['hierarchy'], 'subtotals')

    def test_choosing_one_hierarchy_mode_turns_off_the_other(self):
        with Form(self.Wizard) as form:
            form.hierarchy_subtotals = True
            form.hierarchy_only_parents = True
            self.assertFalse(form.hierarchy_subtotals)
            form.hierarchy_subtotals = True
            self.assertFalse(form.hierarchy_only_parents)

    def test_both_hierarchy_modes_together_are_refused(self):
        with self.assertRaises(ValidationError):
            self.Wizard.create({'hierarchy_subtotals': True, 'hierarchy_only_parents': True})

    def test_account_level_is_only_shown_with_only_parents(self):
        with Form(self.Wizard) as form:
            with self.assertRaises(AssertionError):
                form.account_level = '3'
            form.hierarchy_only_parents = True
            form.account_level = '3'
        self.assertEqual(form.record.account_level, '3')

    def test_dates_must_be_in_order(self):
        with self.assertRaises(ValidationError):
            self.Wizard.create({'date_from': '2025-05-01', 'date_to': '2025-04-30'})

    def test_prefixes_are_trimmed_and_cannot_be_empty(self):
        self.assertEqual(self.Prefix.create({'name': '  12 '}).name, '12')
        with self.assertRaises(ValidationError):
            self.Prefix.create({'name': '   '})

    def test_help_texts_follow_the_specification(self):
        for field_name, text in HELP_TEXTS.items():
            with self.subTest(field=field_name):
                self.assertEqual(self.Wizard._fields[field_name].help, text)

    def test_accounting_users_can_use_it_and_other_employees_cannot(self):
        auditor = new_test_user(self.env, login='tb_auditor', groups='account.group_account_readonly')
        employee = new_test_user(self.env, login='tb_employee', groups='base.group_user')
        self.Wizard.with_user(auditor).create({})._get_report_filters()
        with self.assertRaises(AccessError):
            self.Wizard.with_user(employee).create({})
