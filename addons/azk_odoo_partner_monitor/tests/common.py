from odoo.tests import TransactionCase


class PartnerMonitorCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Country = cls.env['azk_odoo_partner_monitor.country']
        cls.Partner = cls.env['azk_odoo_partner_monitor.partner']
        cls.StatusHistory = cls.env['azk_odoo_partner_monitor.status.history']
        cls.Reference = cls.env['azk_odoo_partner_monitor.reference']

        # IDs far above the real ones, so the tests also pass on a database with scraped data.
        cls.country = cls.Country.create({'name': 'Testland', 'odoo_id': 900000001})
        cls.partner = cls.Partner.create({
            'name': 'Test Partner',
            'odoo_id': 900000001,
            'country_id': cls.country.id,
            'current_status': 'silver',
        })
