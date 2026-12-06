from unittest.mock import patch

from odoo import fields
from odoo.service.model import call_kw
from odoo.exceptions import UserError

from ..scraper.client import CountryPartners, FetchError
from ..scraper.parsers import CountryListing, PartnerCard, Reference
from .common import PartnerMonitorCommon

CLIENT = 'odoo.addons.azk_odoo_partner_monitor.models.utils.OdooWebsiteClient'


def card(odoo_id, name='Partner', status='silver', references=0, country=900000001, **figures):
    return PartnerCard(
        odoo_id=odoo_id,
        name=name,
        url=f'https://www.odoo.com/partners/partner-{odoo_id}',
        status=status,
        retention_rate=figures.get('retention_rate', 90.0),
        average_project_size=figures.get('average_project_size', 10.0),
        largest_project_size=figures.get('largest_project_size', 50),
        references_count=references,
        country_param=country,
    )


def listing(*cards):
    return CountryPartners(partners=tuple(cards), ignored=(), pages_read=1)


class SyncCommon(PartnerMonitorCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Only the test country is active, whatever else the database contains.
        cls.Country.search([('id', '!=', cls.country.id)]).active = False
        cls.today = fields.Date.context_today(cls.partner)
        # The common partner, as the website shows it.
        cls.partner.write({
            'partner_url': 'https://www.odoo.com/partners/partner-900000001',
            'retention_rate': 90.0, 'average_project_size': 10.0, 'largest_project_size': 50,
            'total_references_count': 0,
        })
        cls.country.total_partner_count = 1
        cls.same_partner = card(900000001, 'Test Partner')

    def history(self, partner):
        return [(change.previous_status, change.new_status, change.change_type)
                for change in partner.status_history_ids.sorted('id')]


class TestCountryListSync(SyncCommon):

    def test_creates_new_countries_and_updates_known_ones(self):
        self.Country._apply_country_list([
            CountryListing(900000001, 'Testland Renamed', 3),
            CountryListing(900000002, 'Newland', 5),
        ])
        self.assertEqual(self.country.name, 'Testland Renamed')
        self.assertEqual(self.country.total_partner_count, 3)
        newland = self.Country.search([('odoo_id', '=', 900000002)])
        self.assertEqual((newland.name, newland.total_partner_count), ('Newland', 5))

    def test_flags_countries_whose_announced_count_differs_from_saved_partners(self):
        self.Country._apply_country_list([
            CountryListing(900000001, 'Testland', 1),
            CountryListing(900000002, 'Newland', 5),
        ])
        newland = self.Country.search([('odoo_id', '=', 900000002)])
        self.assertFalse(self.country.to_reprocess_partners)  # 1 announced, 1 saved
        self.assertTrue(newland.to_reprocess_partners)  # 5 announced, 0 saved

    def test_country_missing_from_the_list_is_archived_with_its_partners(self):
        kept = self.Country.create({'name': 'Keptland', 'odoo_id': 900000003})
        self.Country._apply_country_list([CountryListing(900000003, 'Keptland', 0)])
        self.assertFalse(self.country.active)
        self.assertFalse(self.partner.active)
        self.assertTrue(kept.active)

    def test_references_of_partners_in_a_removed_country_are_no_longer_listed(self):
        reference = self.Reference.create({'partner_id': self.partner.id, 'name': 'Client', 'odoo_id': 1})
        self.Country.create({'name': 'Keptland', 'odoo_id': 900000003})
        self.Country._apply_country_list([CountryListing(900000003, 'Keptland', 0)])
        self.assertEqual((reference.is_active, reference.removed_on), (False, self.today))

    def test_country_that_comes_back_is_reactivated(self):
        self.country.active = False
        self.Country._apply_country_list([CountryListing(900000001, 'Testland', 1)])
        self.assertTrue(self.country.active)

    def test_suspiciously_short_list_changes_nothing(self):
        # A list with far fewer countries than we know is more likely a broken page than a real change.
        self.Country.create([{'name': f'Land {n}', 'odoo_id': 900000010 + n} for n in range(3)])
        with self.assertRaises(UserError):
            self.Country._apply_country_list([CountryListing(900000010, 'Land 0', 1)])
        self.assertTrue(self.country.active)


class TestPartnerListSync(SyncCommon):

    def test_new_partner_gets_first_seen_date_and_initial_history(self):
        self.country.total_partner_count = 2
        self.country._apply_partner_list(listing(self.same_partner, card(900000002, 'Newcomer', 'gold')))
        newcomer = self.Partner.search([('odoo_id', '=', 900000002)])
        self.assertEqual(newcomer.country_id, self.country)
        self.assertEqual(newcomer.first_seen_on, self.today)
        self.assertEqual(self.history(newcomer), [(False, 'gold', 'initial')])

    def test_status_changes_are_recorded_as_promotion_then_demotion(self):
        self.country._apply_partner_list(listing(card(900000001, 'Test Partner', 'gold')))
        self.country._apply_partner_list(listing(card(900000001, 'Test Partner', 'ready')))
        self.assertEqual(self.partner.current_status, 'ready')
        self.assertEqual(self.history(self.partner), [
            (False, 'silver', 'initial'),
            ('silver', 'gold', 'promoted'),
            ('gold', 'ready', 'demoted'),
        ])

    def test_unchanged_partner_is_left_alone(self):
        summary = self.country._apply_partner_list(listing(self.same_partner))
        self.assertEqual(self.history(self.partner), [(False, 'silver', 'initial')])
        self.assertFalse(self.partner.to_reprocess_references)
        self.assertEqual((summary['created'], summary['updated']), (0, 0))

    def test_changed_figures_flag_the_partner_for_a_reference_check(self):
        self.country._apply_partner_list(listing(card(900000001, 'Test Partner', largest_project_size=80)))
        self.assertEqual(self.partner.largest_project_size, 80)
        self.assertTrue(self.partner.to_reprocess_references)

    def test_partner_with_references_to_read_is_flagged(self):
        self.country.total_partner_count = 2
        self.country._apply_partner_list(listing(self.same_partner, card(900000002, references=3)))
        self.assertTrue(self.Partner.search([('odoo_id', '=', 900000002)]).to_reprocess_references)

    def test_partner_missing_from_a_complete_list_is_archived(self):
        self.country.total_partner_count = 1
        self.country._apply_partner_list(listing(card(900000002, 'Replacement')))
        self.assertFalse(self.partner.active)
        self.assertFalse(self.country.to_reprocess_partners)

    def test_references_of_an_archived_partner_are_no_longer_listed(self):
        # Its page left the website with it: reports must not count its references as listed.
        reference = self.Reference.create({'partner_id': self.partner.id, 'name': 'Client', 'odoo_id': 1})
        self.country._apply_partner_list(listing(card(900000002, 'Replacement')))
        self.assertFalse(self.partner.active)
        self.assertEqual((reference.is_active, reference.removed_on), (False, self.today))

    def test_nothing_is_archived_when_the_list_looks_incomplete(self):
        self.country.total_partner_count = 3  # the website announced 3, we read 1
        self.country._apply_partner_list(listing(card(900000002, 'Replacement')))
        self.assertTrue(self.partner.active)
        self.assertTrue(self.country.to_reprocess_partners)

    def test_partner_found_in_another_country_moves_there_and_is_reactivated(self):
        other = self.Country.create({'name': 'Otherland', 'odoo_id': 900000002, 'total_partner_count': 1})
        self.partner.active = False
        other._apply_partner_list(listing(card(900000001, 'Test Partner', country=900000002)))
        self.assertTrue(self.partner.active)
        self.assertEqual(self.partner.country_id, other)

    def test_partner_with_an_unknown_status_is_skipped(self):
        self.country.total_partner_count = 2
        with self.assertLogs('odoo.addons.azk_odoo_partner_monitor.models.country', 'WARNING'):
            summary = self.country._apply_partner_list(listing(self.same_partner, card(900000002, status=None)))
        self.assertFalse(self.Partner.with_context(active_test=False).search([('odoo_id', '=', 900000002)]))
        self.assertEqual(summary['skipped'], 1)
        self.assertTrue(self.partner.active)


class TestStatusHistory(SyncCommon):

    def test_editing_the_status_by_hand_is_recorded_too(self):
        self.partner.current_status = 'gold'
        self.assertEqual(self.history(self.partner), [
            (False, 'silver', 'initial'),
            ('silver', 'gold', 'promoted'),
        ])

    def test_writing_the_same_status_records_nothing(self):
        self.partner.current_status = 'silver'
        self.assertEqual(self.history(self.partner), [(False, 'silver', 'initial')])


class TestReferenceSync(SyncCommon):

    def setUp(self):
        super().setUp()
        self.partner.total_references_count = 2

    def test_new_references_are_added(self):
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        listed = self.partner.reference_ids.filtered('is_active')
        self.assertEqual(sorted(listed.mapped('name')), ['Alpha', 'Beta'])
        self.assertEqual(set(listed.mapped('added_on')), {self.today})
        self.assertFalse(self.partner.to_reprocess_references)

    def test_missing_reference_is_marked_removed_with_the_date(self):
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(3, 'Gamma')])
        beta = self.partner.reference_ids.filtered(lambda reference: reference.odoo_id == 2)
        self.assertFalse(beta.is_active)
        self.assertEqual(beta.removed_on, self.today)

    def test_reference_that_comes_back_gets_a_new_record(self):
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(3, 'Gamma')])
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        beta = self.partner.reference_ids.filtered(lambda reference: reference.odoo_id == 2)
        self.assertEqual(sorted(beta.mapped('is_active')), [False, True])

    def test_reference_typed_by_hand_is_matched_by_name(self):
        typed = self.Reference.create({'partner_id': self.partner.id, 'name': 'Alpha'})
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        self.assertTrue(typed.is_active)
        self.assertEqual(typed.odoo_id, 1)
        self.assertEqual(len(self.partner.reference_ids), 2)

    def test_renamed_reference_keeps_its_record(self):
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        alpha = self.partner.reference_ids.filtered(lambda reference: reference.odoo_id == 1)
        self.partner._apply_references([Reference(1, 'Alpha Group'), Reference(2, 'Beta')])
        self.assertEqual(alpha.name, 'Alpha Group')
        self.assertEqual(len(self.partner.reference_ids), 2)

    def test_nothing_is_removed_when_the_page_shows_fewer_than_announced(self):
        self.partner._apply_references([Reference(1, 'Alpha'), Reference(2, 'Beta')])
        self.partner._apply_references([])  # announced 2, read 0: probably a broken page
        self.assertEqual(len(self.partner.reference_ids.filtered('is_active')), 2)
        self.assertTrue(self.partner.to_reprocess_references)


class TestSyncButtons(SyncCommon):

    def test_country_button_reads_the_website_and_reports(self):
        with patch(CLIENT) as client:
            client.return_value.country_partners.return_value = listing(
                card(900000001, 'Test Partner', 'gold'))
            action = self.country.action_sync_partners()
        client.return_value.country_partners.assert_called_once_with(900000001)
        self.assertEqual(self.partner.current_status, 'gold')
        self.assertEqual(action['tag'], 'display_notification')
        self.assertIn('1 status change', action['params']['message'])

    def test_website_errors_are_shown_to_the_user(self):
        with patch(CLIENT) as client, self.assertRaises(UserError):
            client.return_value.country_partners.side_effect = FetchError('HTTP 503')
            self.country.action_sync_partners()

    def test_country_list_button(self):
        with patch(CLIENT) as client:
            client.return_value.country_list.return_value = [CountryListing(900000001, 'Testland', 4)]
            # Called the way the web client calls a list button: with the (empty) selection.
            call_kw(self.Country, 'action_sync_country_list', [[]], {})
        self.assertEqual(self.country.total_partner_count, 4)

    def test_partner_button_reads_its_references(self):
        self.partner.total_references_count = 1
        with patch(CLIENT) as client:
            client.return_value.partner_references.return_value = [Reference(1, 'Alpha')]
            self.partner.action_sync_references()
        client.return_value.partner_references.assert_called_once_with(
            'https://www.odoo.com/partners/partner-900000001')
        self.assertEqual(self.partner.reference_ids.mapped('name'), ['Alpha'])
