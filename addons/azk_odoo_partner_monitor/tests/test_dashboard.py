from datetime import date, timedelta

from odoo import fields
from odoo.tests import new_test_user

from .common import PartnerMonitorCommon


class DashboardCommon(PartnerMonitorCommon):
    """Six countries with 6, 5, 4, 3, 2 and 1 partners; everything else is archived."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Partner.search([]).active = False
        cls.Country.search([]).active = False
        cls.today = fields.Date.context_today(cls.partner)
        cls.lands = cls.Country.create([
            {'name': name, 'odoo_id': 900000100 + number}
            for number, name in enumerate(['Sixland', 'Fiveland', 'Fourland', 'Threeland', 'Twoland', 'Oneland'])
        ])
        cls.statuses = ['gold', 'silver', 'ready']
        values, odoo_id = [], 900001000
        for land, size in zip(cls.lands, [6, 5, 4, 3, 2, 1]):
            for position in range(size):
                odoo_id += 1
                values.append({
                    'name': f'{land.name} partner {position}',
                    'odoo_id': odoo_id,
                    'country_id': land.id,
                    'current_status': cls.statuses[position % 3],
                    'average_project_size': [3, 7, 20, 40][position % 4],
                    'first_seen_on': cls.today,
                })
        cls.partners = cls.Partner.create(values)

    def data(self, **filters):
        return self.Partner.get_dashboard_data(filters)


class TestProjectSizeBuckets(DashboardCommon):

    def test_buckets_follow_the_assessment_ranges(self):
        partner = self.partners[0]
        for average, expected in [
            (0, 'lt5'), (4.9, 'lt5'), (5, '5_10'), (10, '5_10'),
            (10.5, '11_25'), (25, '11_25'), (25.5, 'gt25'), (300, 'gt25'),
        ]:
            with self.subTest(average=average):
                partner.average_project_size = average
                self.assertEqual(partner.project_size_bucket, expected)


class TestDashboardData(DashboardCommon):

    def test_top_and_bottom_countries_with_the_status_breakdown(self):
        data = self.data()
        self.assertEqual([row['name'] for row in data['top_countries']],
                         ['Sixland', 'Fiveland', 'Fourland', 'Threeland', 'Twoland'])
        self.assertEqual([row['name'] for row in data['bottom_countries']],
                         ['Oneland', 'Twoland', 'Threeland', 'Fourland', 'Fiveland'])
        sixland = data['top_countries'][0]
        self.assertEqual(sixland['total'], 6)
        self.assertEqual(sixland['counts'], {'gold': 2, 'silver': 2, 'ready': 2})
        self.assertEqual(data['bottom_countries'][0]['counts'], {'gold': 1, 'silver': 0, 'ready': 0})

    def test_ties_are_sorted_by_name(self):
        tied = self.Country.create({'name': 'Aland', 'odoo_id': 900000200})
        self.Partner.create({'name': 'Aland partner', 'odoo_id': 900002000, 'country_id': tied.id,
                             'current_status': 'ready'})
        self.assertEqual([row['name'] for row in self.data()['bottom_countries'][:2]], ['Aland', 'Oneland'])

    def test_size_distribution_uses_the_same_countries(self):
        data = self.data()
        self.assertEqual([row['id'] for row in data['size_top']], [row['id'] for row in data['top_countries']])
        self.assertEqual([row['id'] for row in data['size_bottom']], [row['id'] for row in data['bottom_countries']])
        sixland = data['size_top'][0]
        # averages of positions 0..5 are 3, 7, 20, 40, 3, 7
        self.assertEqual(sixland['counts'], {'lt5': 2, '5_10': 2, '11_25': 1, 'gt25': 1})

    def test_key_figures(self):
        self.Reference.create([
            {'partner_id': self.partners[0].id, 'name': 'Listed'},
            {'partner_id': self.partners[0].id, 'name': 'Removed', 'is_active': False,
             'removed_on': self.today},
        ])
        self.partners[1].current_status = 'gold'   # silver -> gold
        self.partners[0].current_status = 'ready'  # gold -> ready
        figures = self.data()['kpis']
        self.assertEqual(figures['partners'], 21)
        self.assertEqual(figures['countries'], 6)
        # Before the two changes: 9 Gold, 7 Silver, 5 Ready.
        self.assertEqual(figures['by_status'], {'gold': 9, 'silver': 6, 'ready': 6})
        self.assertEqual(figures['references'], 1)
        self.assertEqual((figures['promotions'], figures['demotions']), (1, 1))

    def test_archived_partners_are_left_out(self):
        self.partners.filtered(lambda partner: partner.country_id == self.lands[0]).active = False
        data = self.data()
        self.assertEqual(data['kpis']['partners'], 15)
        self.assertNotIn('Sixland', [row['name'] for row in data['top_countries']])

    def test_status_filter_applies_to_everything(self):
        data = self.data(statuses=['gold'])
        self.assertEqual(data['kpis']['partners'], 9)
        self.assertEqual(data['top_countries'][0]['counts'], {'gold': 2, 'silver': 0, 'ready': 0})
        self.assertEqual(sum(data['size_top'][0]['counts'].values()), 2)

    def test_country_filter(self):
        data = self.data(country_ids=self.lands[:2].ids)
        self.assertEqual(data['kpis']['partners'], 11)
        self.assertEqual([row['name'] for row in data['top_countries']], ['Sixland', 'Fiveland'])

    def test_year_first_seen_filter(self):
        self.partners[:3].first_seen_on = date(2025, 6, 1)
        self.assertEqual(self.data(year=2025)['kpis']['partners'], 3)
        self.assertEqual(self.data(year=self.today.year)['kpis']['partners'], 18)

    def test_filter_choices(self):
        self.partners[:3].first_seen_on = date(2025, 6, 1)
        choices = self.data()['choices']
        self.assertEqual(choices['years'], [self.today.year, 2025])
        self.assertEqual([country['name'] for country in choices['countries']],
                         ['Fiveland', 'Fourland', 'Oneland', 'Sixland', 'Threeland', 'Twoland'])
        self.assertEqual([status['value'] for status in choices['statuses']], ['gold', 'silver', 'ready'])
        self.assertEqual([bucket['value'] for bucket in choices['buckets']], ['lt5', '5_10', '11_25', 'gt25'])

    def test_nothing_matches(self):
        data = self.data(statuses=['gold'], country_ids=self.lands[-1:].ids, year=1999)
        self.assertEqual(data['kpis']['partners'], 0)
        self.assertEqual(data['top_countries'], [])
        self.assertEqual(data['bottom_countries'], [])

    def test_domain_for_opening_the_matching_partners(self):
        domain = self.data(statuses=['gold'], country_ids=self.lands[:1].ids)['domain']
        self.assertEqual(self.Partner.search_count(domain), 2)

    def test_read_only_user_can_load_it(self):
        user = new_test_user(self.env, login='pm_reader', groups='azk_odoo_partner_monitor.group_user')
        self.assertEqual(self.Partner.with_user(user).get_dashboard_data({})['kpis']['partners'], 21)

    def test_changes_older_than_30_days_are_not_counted(self):
        self.partners[1].current_status = 'gold'
        self.StatusHistory.search([('change_type', '=', 'promoted')]).change_date = self.today - timedelta(days=31)
        self.assertEqual(self.data()['kpis']['promotions'], 0)
