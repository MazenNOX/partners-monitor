from psycopg2 import IntegrityError

from odoo import fields
from odoo.tests import Form
from odoo.tools import mute_logger

from .common import PartnerMonitorCommon


class TestModels(PartnerMonitorCommon):

    # Country

    @mute_logger('odoo.sql_db')
    def test_country_website_id_is_unique_and_positive(self):
        with self.assertRaises(IntegrityError):
            self.Country.create({'name': 'Duplicate', 'odoo_id': self.country.odoo_id})
        with self.assertRaises(IntegrityError):
            self.Country.create({'name': 'No ID', 'odoo_id': 0})

    @mute_logger('odoo.sql_db')
    def test_country_with_partners_cannot_be_deleted(self):
        with self.assertRaises(IntegrityError):
            self.country.unlink()

    def test_country_counts_only_active_partners(self):
        other = self.partner.copy({'name': 'Second Partner', 'odoo_id': 900000002})
        self.assertEqual(self.country.partner_count, 2)
        other.active = False
        self.assertEqual(self.country.partner_count, 1)
        self.assertEqual(self.country.with_context(active_test=False).partner_count, 1)

    def test_country_button_opens_its_own_partners(self):
        action = self.country.action_view_partners()
        self.assertEqual(self.Partner.search(action['domain']), self.partner)

    # Partner

    def test_partner_can_be_created_from_the_form(self):
        with Form(self.Partner) as form:
            form.name = 'Typed By Hand'
            form.odoo_id = 900000003
            form.country_id = self.country
            form.current_status = 'gold'
        partner = form.record
        self.assertTrue(partner.active)
        self.assertEqual(partner.first_seen_on, fields.Date.context_today(partner))

    @mute_logger('odoo.sql_db')
    def test_partner_website_id_is_unique_even_when_archived(self):
        self.partner.active = False
        with self.assertRaises(IntegrityError):
            self.Partner.create({
                'name': 'Duplicate',
                'odoo_id': self.partner.odoo_id,
                'country_id': self.country.id,
                'current_status': 'ready',
            })

    # Status history

    def test_change_type_follows_the_status_order(self):
        for previous, new, expected in [
            (False, 'ready', 'initial'),
            (False, 'gold', 'initial'),
            ('ready', 'silver', 'promoted'),
            ('ready', 'gold', 'promoted'),
            ('silver', 'gold', 'promoted'),
            ('gold', 'silver', 'demoted'),
            ('gold', 'ready', 'demoted'),
            ('silver', 'ready', 'demoted'),
        ]:
            with self.subTest(previous=previous, new=new):
                change = self.StatusHistory.create({
                    'partner_id': self.partner.id,
                    'previous_status': previous,
                    'new_status': new,
                })
                self.assertEqual(change.change_type, expected)

    @mute_logger('odoo.sql_db')
    def test_history_rejects_a_change_to_the_same_status(self):
        with self.assertRaises(IntegrityError):
            self.StatusHistory.create({
                'partner_id': self.partner.id,
                'previous_status': 'gold',
                'new_status': 'gold',
            })

    # Reference

    @mute_logger('odoo.sql_db')
    def test_reference_cannot_be_removed_before_it_was_added(self):
        values = {'partner_id': self.partner.id, 'name': 'Client', 'added_on': '2026-02-01'}
        self.Reference.create({**values, 'is_active': False, 'removed_on': '2026-02-01'})
        with self.assertRaises(IntegrityError):
            self.Reference.create({**values, 'is_active': False, 'removed_on': '2026-01-31'})

    def test_removed_references_stay_visible(self):
        reference = self.Reference.create({'partner_id': self.partner.id, 'name': 'Client'})
        reference.write({'is_active': False, 'removed_on': fields.Date.context_today(reference)})
        self.assertIn(reference, self.partner.reference_ids)
