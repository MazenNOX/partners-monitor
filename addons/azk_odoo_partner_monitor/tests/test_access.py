from odoo.exceptions import AccessError
from odoo.tests import new_test_user
from odoo.tools import mute_logger

from .common import PartnerMonitorCommon


class TestAccess(PartnerMonitorCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.employee = new_test_user(cls.env, login='pm_employee', groups='base.group_user')
        cls.user = new_test_user(
            cls.env, login='pm_user', groups='azk_odoo_partner_monitor.group_user')
        cls.manager = new_test_user(
            cls.env, login='pm_manager', groups='azk_odoo_partner_monitor.group_manager')
        cls.change = cls.StatusHistory.create({
            'partner_id': cls.partner.id,
            'new_status': 'silver',
        })

    @mute_logger('odoo.addons.base.models.ir_model')
    def test_employee_without_the_role_sees_nothing(self):
        for model in (self.Country, self.Partner, self.StatusHistory, self.Reference):
            with self.subTest(model=model._name), self.assertRaises(AccessError):
                model.with_user(self.employee).search_count([])

    @mute_logger('odoo.addons.base.models.ir_model')
    def test_user_can_read_but_not_change(self):
        partner = self.partner.with_user(self.user)
        self.assertEqual(partner.name, 'Test Partner')
        with self.assertRaises(AccessError):
            partner.name = 'Changed'

    @mute_logger('odoo.addons.base.models.ir_model')
    def test_manager_can_edit_partners_but_not_rewrite_history(self):
        self.partner.with_user(self.manager).name = 'Changed'
        change = self.change.with_user(self.manager)
        with self.assertRaises(AccessError):
            change.new_status = 'gold'
        with self.assertRaises(AccessError):
            change.unlink()
