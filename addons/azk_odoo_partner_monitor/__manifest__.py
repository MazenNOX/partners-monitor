{
    'name': 'Odoo Partner Monitor',
    'version': '19.0.1.0.0',
    'author': 'Mazen Fahim',
    'category': 'Productivity',
    'summary': 'Track official Odoo partners, their status and their references over time',
    'depends': ['mail'],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'views/country_views.xml',
        'views/partner_views.xml',
        'views/reference_views.xml',
        'views/status_history_views.xml',
        'views/menus.xml',
    ],
    'application': True,
    'license': 'LGPL-3',
}
