{
    'name': 'Dynamic Trial Balance',
    'version': '19.0.1.1.0',
    'author': 'Mazen Fahim',
    'category': 'Accounting/Accounting',
    'summary': 'Trial balance with flexible filters, grouping levels, and PDF and Excel export',
    # 'accountant' is the Enterprise Accounting app. It brings account_reports (Odoo's report
    # engine) and gives accounting users the Reporting > Ledgers menu where this report lives.
    'depends': ['accountant'],
    'data': [
        'security/ir.model.access.csv',
        'data/dynamic_trial_balance_report.xml',
        'views/wizard_views.xml',
        'views/pdf_export_templates.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'azk_dynamic_trial_balance/static/src/**/*',
        ],
    },
    'demo': [
        'demo/demo_data.xml',
    ],
    'license': 'LGPL-3',
}
