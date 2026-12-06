import io
import json

from openpyxl import load_workbook

from odoo.tests import tagged

from .test_report import EXPECTED_POSTED, TrialBalanceCommon


@tagged('post_install', '-at_install')
class TestExports(TrialBalanceCommon):

    def export_options(self, action):
        self.assertEqual(action['type'], 'ir_actions_account_report_download')
        return json.loads(action['data']['options'])

    def xlsx_rows(self, **values):
        """[(label, indent, numbers, cells)] for each row of the exported workbook.

        Odoo's export puts the account code and the name in two columns: the label joins
        the text cells ("101401 Bank"), the numbers are the numeric cells, and the indent
        is the deepest indent of the text cells.
        """
        wizard = self.wizard(**values)
        options = self.export_options(wizard.action_export_xlsx())
        content = wizard._get_report().export_to_xlsx(options)['file_content']
        sheet = load_workbook(io.BytesIO(content)).active
        rows = []
        for row in sheet.iter_rows():
            texts = [cell for cell in row if isinstance(cell.value, str) and cell.value.strip()]
            numbers = [cell.value for cell in row
                       if isinstance(cell.value, (int, float)) and not isinstance(cell.value, bool)]
            if not texts:
                continue
            label = ' '.join(cell.value.strip() for cell in texts)
            indent = max(cell.alignment.indent or 0 for cell in texts)
            rows.append((label, indent, numbers, row))
        return rows

    def test_buttons_download_the_report_with_the_chosen_options(self):
        wizard = self.wizard(include_unposted=True, hierarchy_subtotals=True)
        for action, generator in ((wizard.action_export_pdf(), 'export_to_pdf'),
                                  (wizard.action_export_xlsx(), 'export_to_xlsx')):
            with self.subTest(generator=generator):
                self.assertEqual(action['data']['file_generator'], generator)
                options = self.export_options(action)
                self.assertEqual(options['report_id'], self.report.id)
                self.assertEqual(options['date']['date_from'], f'{self.year}-01-01')
                self.assertTrue(options['all_entries'])
                self.assertEqual(options['azk_dtb']['hierarchy'], 'subtotals')

    def test_pdf_header_shows_the_company_and_the_period(self):
        options = self.report.get_options({**self.wizard()._get_report_options(), 'export_mode': 'print'})
        lines = self.report._filter_out_folded_children(self.report._get_lines(options))
        html = str(self.report._get_pdf_export_html(options, lines))
        self.assertIn(self.env.company.name, html)
        self.assertIn('Period:', html)
        self.assertIn(f'{self.year}', options['azk_dtb_period'])
        self.assertIn(options['azk_dtb_period'], html)
        for heading in ('Initial Balance', 'End Balance', 'Debit', 'Credit', 'Balance'):
            self.assertIn(heading, html)
        self.assertIn('52,000.00', html)  # Bank, end balance

    def test_pdf_header_lists_the_report_options(self):
        options = self.report.get_options({**self.wizard(
            hierarchy_only_parents=True, account_level='2')._get_report_options(), 'export_mode': 'print'})
        html = str(self.report._get_pdf_export_html(options, self.report._get_lines(options)))
        self.assertIn('Hierarchy Only Parents', html)

    def test_xlsx_has_real_numbers_in_a_number_format(self):
        rows = {name: (indent, numbers, cells) for name, indent, numbers, cells in self.xlsx_rows()}
        self.assertIn('101401 Bank', rows)
        _indent, numbers, cells = rows['101401 Bank']
        self.assertEqual(tuple(numbers), EXPECTED_POSTED['101401'])
        self.assertTrue(all(cell.number_format == '#,##0.00' for cell in cells[1:] if isinstance(cell.value, float)))
        self.assertEqual(rows['Total'][1][6:9], [84000, 84000, 0])

    def test_xlsx_has_the_nine_column_headings(self):
        wizard = self.wizard()
        options = self.export_options(wizard.action_export_xlsx())
        sheet = load_workbook(io.BytesIO(wizard._get_report().export_to_xlsx(options)['file_content'])).active
        values = [str(cell.value) for row in sheet.iter_rows(max_row=6) for cell in row if cell.value]
        self.assertGreaterEqual(values.count('Debit'), 3)
        self.assertGreaterEqual(values.count('Credit'), 3)
        self.assertIn('Initial Balance', values)
        self.assertIn('End Balance', values)

    def test_xlsx_keeps_the_hierarchy_as_indentation(self):
        rows = {name: indent for name, indent, _numbers, _cells in self.xlsx_rows(hierarchy_subtotals=True)}
        chain = ['1 Assets', '10 Current Assets', '101 Cash and Bank', '1014 Bank and Payments',
                 '10140 Bank Accounts', '101401 Bank']
        indents = [rows[name] for name in chain]
        self.assertEqual(indents, sorted(indents))
        self.assertLess(indents[0], indents[-1])

    def test_xlsx_with_only_parents(self):
        names = [name for name, _indent, _numbers, _cells in self.xlsx_rows(hierarchy_only_parents=True, account_level='1')]
        self.assertEqual([name for name in names if name[0].isdigit()],
                         ['1 Assets', '2 Liabilities', '3 Equity', '4 Income', '6 Expenses', '9 Other'])

    def test_xlsx_with_amount_currency(self):
        rows = self.xlsx_rows(show_amount_currency=True)
        eur = self.dataset['moves']['sale_foreign'].line_ids.currency_id.name
        eur_rows = [numbers for name, _indent, numbers, _cells in rows if name == eur]
        # The receivable's euro line: 5,000 EUR in the period and at the end.
        self.assertIn([5500, 0, 5500, 5000, 5500, 0, 5500, 5000], [numbers[-8:] for numbers in eur_rows])
