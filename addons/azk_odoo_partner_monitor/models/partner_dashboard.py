from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models

from .partner import PARTNER_STATUSES, PROJECT_SIZE_BUCKETS

COUNTRIES_PER_CHART = 5
RECENT_CHANGES_DAYS = 30


class PartnerMonitorPartner(models.Model):
    """The dashboard's data, kept in its own file. ``_inherit`` adds these methods to the
    partner model, the same way another module would extend it."""
    _inherit = 'azk_odoo_partner_monitor.partner'

    @api.model
    def get_dashboard_data(self, filters=None):
        """Everything the dashboard shows, for the given filters, in a few grouped queries.

        ``filters`` may contain ``statuses`` (list), ``country_ids`` (list) and ``year`` (int).
        Access rights apply: the caller needs to be able to read partners.
        """
        filters = filters or {}
        domain = self._dashboard_domain(filters)
        statuses = [status for status, _label in PARTNER_STATUSES]
        buckets = [bucket for bucket, _label in PROJECT_SIZE_BUCKETS]

        by_status = self._count_per_country(domain, 'current_status', statuses)
        by_bucket = self._count_per_country(domain, 'project_size_bucket', buckets)
        totals = {country: sum(counts.values()) for country, counts in by_status.items()}

        # Most partners first, or fewest first; equal counts are sorted by name.
        top = sorted(totals, key=lambda country: (-totals[country], country.name, country.id))[:COUNTRIES_PER_CHART]
        bottom = sorted(totals, key=lambda country: (totals[country], country.name, country.id))[:COUNTRIES_PER_CHART]

        def rows(countries, counts_per_country):
            return [
                {'id': country.id, 'name': country.name, 'total': totals[country],
                 'counts': counts_per_country[country]}
                for country in countries
            ]

        return {
            'domain': domain,
            'kpis': self._dashboard_figures(domain, by_status, statuses),
            'top_countries': rows(top, by_status),
            'bottom_countries': rows(bottom, by_status),
            'size_top': rows(top, by_bucket),
            'size_bottom': rows(bottom, by_bucket),
            'choices': self._dashboard_choices(),
        }

    @api.model
    def _dashboard_domain(self, filters):
        domain = [('active', '=', True)]
        if filters.get('statuses'):
            domain.append(('current_status', 'in', filters['statuses']))
        if filters.get('country_ids'):
            domain.append(('country_id', 'in', filters['country_ids']))
        if filters.get('year'):
            year = int(filters['year'])
            domain += [('first_seen_on', '>=', f'{year}-01-01'), ('first_seen_on', '<=', f'{year}-12-31')]
        return domain

    @api.model
    def _count_per_country(self, domain, field, keys):
        """{country: {key: count}} for every country with at least one matching partner."""
        counts = defaultdict(lambda: dict.fromkeys(keys, 0))
        for country, key, count in self._read_group(domain, ['country_id', field], ['__count']):
            counts[country][key] = count
        return counts

    @api.model
    def _dashboard_figures(self, domain, by_status, statuses):
        since = fields.Date.context_today(self) - timedelta(days=RECENT_CHANGES_DAYS)
        changes = dict(self.env['azk_odoo_partner_monitor.status.history']._read_group(
            [('partner_id', 'any', domain), ('change_date', '>=', since),
             ('change_type', 'in', ('promoted', 'demoted'))],
            ['change_type'], ['__count']))
        per_status = {status: sum(counts[status] for counts in by_status.values()) for status in statuses}
        return {
            'partners': sum(per_status.values()),
            'countries': len(by_status),
            'by_status': per_status,
            'references': self.env['azk_odoo_partner_monitor.reference'].search_count(
                [('is_active', '=', True), ('partner_id', 'any', domain)]),
            'promotions': changes.get('promoted', 0),
            'demotions': changes.get('demoted', 0),
            'changes_days': RECENT_CHANGES_DAYS,
        }

    @api.model
    def _dashboard_choices(self):
        """The values offered in the filters: only what exists among active partners."""
        active = [('active', '=', True)]
        countries = self.env['azk_odoo_partner_monitor.country'].browse(
            {country.id for [country] in self._read_group(active, ['country_id'])})
        years = sorted(
            {day.year for [day] in self._read_group(active + [('first_seen_on', '!=', False)], ['first_seen_on:year'])},
            reverse=True)
        labels = dict(self._fields['current_status']._description_selection(self.env))
        bucket_labels = dict(self._fields['project_size_bucket']._description_selection(self.env))
        return {
            'countries': [{'id': country.id, 'name': country.name} for country in countries.sorted('name')],
            'years': years,
            # Highest level first, as people read them.
            'statuses': [{'value': status, 'label': labels[status]} for status, _label in reversed(PARTNER_STATUSES)],
            'buckets': [{'value': bucket, 'label': bucket_labels[bucket]} for bucket, _label in PROJECT_SIZE_BUCKETS],
        }
