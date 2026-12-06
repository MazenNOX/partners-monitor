"""The demo dataset: a known set of accounts, groups and entries to test the report with.

It is created through the ORM instead of XML records, because the accounts it uses
belong to the company's chart of accounts and their IDs depend on the company.
The README lists the expected trial balance figures for this data.
"""
import logging
from datetime import date

from odoo import Command, api, fields, models

_logger = logging.getLogger(__name__)

MODULE = 'azk_dynamic_trial_balance'

# Account groups of the generic chart of accounts. Three branches go five levels deep.
ACCOUNT_GROUPS = [
    ('1', "Assets"), ('10', "Current Assets"), ('101', "Cash and Bank"),
    ('1014', "Bank and Payments"), ('10140', "Bank Accounts"),
    ('11', "Inventory"), ('12', "Receivables"), ('13', "Tax Assets"), ('14', "Prepayments"),
    ('15', "Fixed Assets"), ('19', "Non-current Assets"),
    ('2', "Liabilities"), ('20', "Current Liabilities"), ('21', "Payables"),
    ('23', "Payroll Liabilities"), ('25', "Tax Liabilities"), ('29', "Non-current Liabilities"),
    ('3', "Equity"), ('30', "Capital"),
    ('4', "Income"), ('40', "Sales"), ('400', "Product Sales"), ('4000', "Goods"), ('40000', "Retail Sales"),
    ('44', "Financial Income"), ('45', "Other Income"),
    ('5', "Cost of Revenue"),
    ('6', "Expenses"), ('60', "General Expenses"), ('61', "Equipment and Premises"),
    ('611', "Equipment"), ('6110', "Equipment Purchases"), ('61100', "Small Equipment"),
    ('612', "Rent"), ('62', "Bank Fees"), ('63', "Salaries"), ('64', "Financial Expenses"),
    ('9', "Other"), ('96', "Research and Sales Expenses"), ('99', "Undistributed Profits"),
]

# Units of each currency for one unit of the company currency (Odoo's rate convention).
CURRENCY_RATES = {'EUR': 1 / 1.1, 'GBP': 0.8, 'USD': 1.25}

# key, (years before this year, month, day), journal, final state, label,
# lines: (account, balance in company currency (+ debit, - credit), foreign currency 0/1/None, analytic split)
ENTRIES = [
    ('opening', (2, 1, 1), 'misc', 'posted', "Opening balance",
     [('bank', 50000, None, None), ('capital', -50000, None, None)]),
    ('sale_last_year', (2, 6, 30), 'sale', 'posted', "Sales of the opening year",
     [('receivable', 12000, None, None), ('income', -12000, None, None)]),
    ('rent_last_year', (2, 11, 15), 'bank', 'posted', "Rent of the opening year",
     [('rent', 2000, None, None), ('bank', -2000, None, None)]),
    ('collection', (1, 2, 10), 'bank', 'posted', "Customer payment",
     [('bank', 8000, None, None), ('receivable', -8000, None, None)]),
    ('sale_foreign', (1, 3, 5), 'sale', 'posted', "Sale in a foreign currency",
     [('receivable', 5500, 0, None), ('income', -5500, 0, None)]),
    ('salary', (1, 4, 20), 'bank', 'posted', "Salaries, sales department",
     [('salary', 3000, None, [('sales', 100)]), ('bank', -3000, None, None)]),
    ('rent_split', (1, 5, 15), 'bank', 'posted', "Rent shared by two departments",
     [('rent', 1000, None, [('operations', 60), ('sales', 40)]), ('bank', -1000, None, None)]),
    ('equipment_foreign', (1, 6, 30), 'misc', 'posted', "Equipment bought in a second foreign currency",
     [('equipment', 2500, 1, None), ('payable', -2500, 1, None)]),
    ('draft_expense', (1, 7, 1), 'misc', 'draft', "Unposted expense",
     [('expense', 500, None, None), ('payable', -500, None, None)]),
    ('draft_sale_foreign', (1, 8, 1), 'sale', 'draft', "Unposted sale in a foreign currency",
     [('receivable', 1100, 0, None), ('income', -1100, 0, None)]),
    ('cancelled', (1, 9, 1), 'sale', 'cancel', "Cancelled sale, never reported",
     [('receivable', 999, None, None), ('income', -999, None, None)]),
]

ACCOUNTS = {
    # key: (chart template ID, account type used when the chart has no such ID)
    'receivable': ('receivable', 'asset_receivable'),
    'payable': ('payable', 'liability_payable'),
    'capital': ('capital', 'equity'),
    'income': ('income', 'income'),
    'expense': ('expense', 'expense'),
    'rent': ('expense_rent', 'expense'),
    'salary': ('expense_salary', 'expense'),
    'equipment': ('expense_invest', 'expense'),
}


class DynamicTrialBalanceDemo(models.AbstractModel):
    _name = 'azk_dynamic_trial_balance.demo'
    _description = 'Dynamic Trial Balance Demo Data'

    @api.model
    def _create_demo_data(self):
        """Create the demo dataset in the main company. Running it again changes nothing."""
        if self.env.ref(f'{MODULE}.demo_move_opening', raise_if_not_found=False):
            return
        company = self.env.ref('base.main_company')
        if not company.chart_template:
            _logger.warning("No chart of accounts in %s: the trial balance demo data was skipped.", company.name)
            return
        dataset = self._create_dataset(company)
        # Stable IDs, so the data can be found (and tested) like any XML record.
        names = {f'demo_group_{prefix}': group for prefix, group in dataset['groups'].items()}
        names['demo_analytic_plan'] = dataset['plan']
        names.update({f'demo_analytic_{key}': account for key, account in dataset['departments'].items()})
        names.update({f'demo_move_{key}': move for key, move in dataset['moves'].items()})
        self.env['ir.model.data']._update_xmlids([
            {'xml_id': f'{MODULE}.{name}', 'record': record, 'noupdate': True} for name, record in names.items()])
        _logger.info("Trial balance demo data created in %s.", company.name)

    @api.model
    def _create_dataset(self, company):
        """Create the known dataset in ``company`` and return what was created.

        Used by the demo data and by the report tests, so both rely on the same figures.
        """
        demo = self.with_company(company)  # the chart template helper works on env.company
        groups = demo._create_account_groups(company)
        currencies = demo._prepare_currencies(company)
        plan, departments = demo._create_departments()
        moves = demo._create_entries(company, currencies, departments)
        return {'groups': groups, 'plan': plan, 'departments': departments, 'moves': moves}

    def _create_account_groups(self, company):
        Group = self.env['account.group']
        if Group.search_count([('company_id', '=', company.root_id.id)], limit=1):
            _logger.info("%s already has account groups: the demo groups were not added.", company.name)
            return {}
        return {
            prefix: Group.create({'name': name, 'code_prefix_start': prefix, 'company_id': company.root_id.id})
            for prefix, name in ACCOUNT_GROUPS
        }

    def _prepare_currencies(self, company):
        """Two active foreign currencies, with a rate on January 1st of both demo years."""
        Currency = self.env['res.currency'].with_context(active_test=False)
        foreign = Currency.search([('name', 'in', list(CURRENCY_RATES)), ('id', '!=', company.currency_id.id)],
                                  order='name')[:2]
        foreign.active = True
        this_year = fields.Date.context_today(self).year
        for currency in foreign:
            for year in (this_year - 2, this_year - 1):
                day = date(year, 1, 1)
                if not self.env['res.currency.rate'].search_count(
                        [('currency_id', '=', currency.id), ('name', '=', day), ('company_id', '=', company.id)]):
                    self.env['res.currency.rate'].create({
                        'currency_id': currency.id, 'name': day, 'company_id': company.id,
                        'rate': CURRENCY_RATES[currency.name],
                    })
        return foreign

    def _create_departments(self):
        # Reused when it exists: each analytic plan adds a column to analytic lines.
        Plan = self.env['account.analytic.plan']
        plan = Plan.search([('name', '=', "Departments (demo)")], limit=1) or Plan.create({'name': "Departments (demo)"})
        departments = {}
        for key, name in (('sales', "Sales Department"), ('operations', "Operations Department")):
            departments[key] = self.env['account.analytic.account'].create({'name': name, 'plan_id': plan.id})
        # Show analytic accounting to every internal user, so the report's analytic filter is visible.
        self.env.ref('base.group_user').implied_ids = [Command.link(self.env.ref('analytic.group_analytic_accounting').id)]
        return plan, departments

    def _create_entries(self, company, currencies, departments):
        journals = self._demo_journals(company)
        accounts = self._demo_accounts(company, journals['bank'])
        this_year = fields.Date.context_today(self).year
        moves = {}
        for key, (years_back, month, day), journal, state, label, lines in ENTRIES:
            move = self.env['account.move'].create({
                'move_type': 'entry',
                'date': date(this_year - years_back, month, day),
                'journal_id': journals[journal].id,
                'ref': label,
                'line_ids': [
                    Command.create(self._line_values(accounts[account], balance, label,
                                                     currencies[currency] if currency is not None else None,
                                                     analytic, departments))
                    for account, balance, currency, analytic in lines
                ],
            })
            if state == 'posted':
                move.action_post()
            elif state == 'cancel':
                move.button_cancel()
            moves[key] = move
        return moves

    def _line_values(self, account, balance, label, currency, analytic, departments):
        values = {
            'account_id': account.id,
            'name': label,
            'debit': max(balance, 0),
            'credit': max(-balance, 0),
        }
        if currency:
            values['currency_id'] = currency.id
            values['amount_currency'] = round(balance * CURRENCY_RATES[currency.name], 2)
        if analytic:
            values['analytic_distribution'] = {str(departments[key].id): share for key, share in analytic}
        return values

    def _demo_journals(self, company):
        Journal = self.env['account.journal']
        misc = (Journal.search([('company_id', '=', company.id), ('type', '=', 'general'), ('code', '=', 'MISC')], limit=1)
                or Journal.search([('company_id', '=', company.id), ('type', '=', 'general')], limit=1))
        sale = Journal.search([('company_id', '=', company.id), ('type', '=', 'sale')], limit=1) or misc
        bank = Journal.search([('company_id', '=', company.id), ('type', '=', 'bank')], limit=1) or misc
        return {'misc': misc, 'sale': sale, 'bank': bank}

    def _demo_accounts(self, company, bank_journal):
        """The accounts used by the entries: by chart template ID, or by type for other charts."""
        chart = self.env['account.chart.template']
        Account = self.env['account.account']
        accounts = {'bank': bank_journal.default_account_id}
        for key, (template_id, account_type) in ACCOUNTS.items():
            account = chart.ref(template_id, raise_if_not_found=False)
            if not account:
                account = Account.search([
                    ('company_ids', 'in', company.id), ('account_type', '=', account_type),
                    ('id', 'not in', [used.id for used in accounts.values()]),
                ], limit=1)
            accounts[key] = account
        return accounts
