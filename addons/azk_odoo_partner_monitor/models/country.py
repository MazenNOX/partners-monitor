import logging

from odoo import api, fields, models
from odoo.exceptions import UserError

from .utils import (
    CONCURRENCY_ERRORS, ITEM_TIME_LIMIT, MAX_FAILED_ATTEMPTS, changed_values, check_can_sync, new_client,
    notification, read_website,
)

_logger = logging.getLogger(__name__)

# A country list with fewer than half of the countries we know is more likely a
# broken page than a real change, so it is refused instead of archiving them.
MIN_SHARE_OF_KNOWN_COUNTRIES = 0.5


class PartnerMonitorCountry(models.Model):
    _name = 'azk_odoo_partner_monitor.country'
    _description = 'Partner Monitor Country'
    _order = 'name, id'

    name = fields.Char(required=True)
    active = fields.Boolean(default=True)
    odoo_id = fields.Integer(
        string='Website ID', required=True, copy=False, aggregator=None,
        help="The number that identifies this country in odoo.com links. "
             "Countries are matched by this number because names can change.")
    total_partner_count = fields.Integer(
        string='Partners on Website',
        help="Number of partners the website announced for this country during the last scrape.")
    to_reprocess_partners = fields.Boolean(
        string='To Reprocess', copy=False,
        help="The partner list of this country must be scraped again.")
    partner_ids = fields.One2many(
        'azk_odoo_partner_monitor.partner', 'country_id', string='Partners')
    partner_count = fields.Integer(
        string='Partners Saved', compute='_compute_partner_count',
        help="Number of active partners saved in this database.")
    last_synced_on = fields.Datetime(string='Last Read', copy=False, readonly=True)
    failed_attempts = fields.Integer(
        copy=False, readonly=True,
        help="Unsuccessful reads since the last success. The scheduled job stops trying after "
             f"{MAX_FAILED_ATTEMPTS} and tries again with the next daily run.")

    _odoo_id_unique = models.Constraint(
        'UNIQUE(odoo_id)', 'A country with this website ID already exists.')
    _odoo_id_positive = models.Constraint(
        'CHECK(odoo_id > 0)', 'The website ID must be greater than zero.')

    @api.depends('partner_ids', 'partner_ids.active')
    def _compute_partner_count(self):
        # One grouped query for all countries, instead of one query per country.
        counts = dict(self.env['azk_odoo_partner_monitor.partner']._read_group(
            [('country_id', 'in', self.ids), ('active', '=', True)],
            groupby=['country_id'], aggregates=['__count'],
        ))
        for country in self:
            country.partner_count = counts.get(country._origin, 0)

    def action_view_partners(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id(
            'azk_odoo_partner_monitor.partner_action')
        action['domain'] = [('country_id', '=', self.id)]
        action['context'] = {'default_country_id': self.id}
        return action

    # ------------------------------------------------------------------
    # Synchronisation with odoo.com
    # ------------------------------------------------------------------

    def action_sync_country_list(self):
        # Not an @api.model method: the list button calls it with the selected
        # record IDs, which is an empty list when nothing is selected.
        check_can_sync(self.env)
        listings = read_website(self.env, lambda client: client.country_list())
        summary = self._apply_country_list(listings)
        return notification(
            self.env._("Country list updated"),
            self.env._("%(countries)s countries on the website: %(created)s new, %(archived)s archived.", **summary))

    def action_sync_partners(self):
        self.ensure_one()
        check_can_sync(self.env)
        result = read_website(self.env, lambda client: client.country_partners(self.odoo_id))
        summary = self._apply_partner_list(result)
        return notification(
            self.env._("%s updated", self.name),
            self.env._(
                "%(read)s partners read: %(created)s new, %(updated)s updated, "
                "%(status_changes)s status change(s), %(archived)s archived.", **summary))

    @api.model
    def _apply_country_list(self, listings):
        """Save the country list read from the website.

        New countries are created, known ones updated, and countries that are no
        longer listed are archived together with their partners.
        """
        listed_ids = {listing.odoo_id for listing in listings}
        active_countries = self.search([])
        if len(listings) < len(active_countries) * MIN_SHARE_OF_KNOWN_COUNTRIES:
            raise UserError(self.env._(
                "The website lists only %(listed)s countries, but %(known)s are known. "
                "Nothing was changed, because the page is probably incomplete.",
                listed=len(listings), known=len(active_countries)))

        known = self.with_context(active_test=False).search([('odoo_id', 'in', list(listed_ids))])
        by_odoo_id = {country.odoo_id: country for country in known}
        to_create = []
        for listing in listings:
            values = {'name': listing.name, 'total_partner_count': listing.partner_count, 'active': True}
            country = by_odoo_id.get(listing.odoo_id)
            if country is None:
                to_create.append({**values, 'odoo_id': listing.odoo_id})
            elif changes := changed_values(country, values):
                country.write(changes)
        created = self.create(to_create)

        gone = active_countries.filtered(lambda country: country.odoo_id not in listed_ids)
        gone.partner_ids._archive_unlisted()
        gone.active = False

        # Section 3.1: a country whose announced count differs from what we saved must be read again.
        listed = known | created
        listed.filtered(lambda country: country.total_partner_count != country.partner_count).to_reprocess_partners = True

        _logger.info("Country list: %s listed, %s new, %s archived.", len(listings), len(created), len(gone))
        return {'countries': len(listings), 'created': len(created), 'archived': len(gone)}

    def _apply_partner_list(self, result):
        """Save the partners read from one country's pages.

        Missing partners are archived only when the number read matches the number
        the website announced. Otherwise the list may be incomplete, so the country
        is flagged to be read again and nothing is archived.
        """
        self.ensure_one()
        Partner = self.env['azk_odoo_partner_monitor.partner'].with_context(active_test=False)
        cards = [card for card in result.partners if card.status]
        skipped = len(result.partners) - len(cards)
        if skipped:
            _logger.warning("%s: %s partner(s) skipped because their status is unknown.", self.name, skipped)

        existing = {partner.odoo_id: partner for partner in Partner.search(
            [('odoo_id', 'in', [card.odoo_id for card in cards])])}
        to_create, figures_changed, updated, status_changes = [], Partner, 0, 0
        for card in cards:
            values = Partner._values_from_card(card, self)
            partner = existing.get(card.odoo_id)
            if partner is None:
                to_create.append({**values, 'odoo_id': card.odoo_id})
                continue
            changes = changed_values(partner, values)
            if not changes:
                continue
            updated += 1
            status_changes += 'current_status' in changes
            if changes.keys() & Partner.FIGURES:
                figures_changed |= partner
            partner.write(changes)
        created = Partner.create(to_create)

        # Section 3.1: changed figures, or a reference count that differs from what we
        # saved, mean the partner's own page must be read again.
        seen = created | Partner.browse([existing[card.odoo_id].id for card in cards if card.odoo_id in existing])
        figures_changed.to_reprocess_references = True
        (seen - figures_changed).filtered(
            lambda partner: partner.active_reference_count != partner.total_references_count
        ).to_reprocess_references = True

        complete = len(result.partners) == self.total_partner_count
        archived = Partner
        if complete:
            listed_ids = {card.odoo_id for card in result.partners}
            archived = self.partner_ids.filtered(lambda partner: partner.odoo_id not in listed_ids)
            archived._archive_unlisted()
        self.write({'to_reprocess_partners': not complete, 'last_synced_on': fields.Datetime.now()})

        summary = {
            'read': len(result.partners), 'created': len(created), 'updated': updated,
            'status_changes': status_changes, 'archived': len(archived), 'skipped': skipped,
        }
        _logger.info("%s: %s", self.name, summary)
        return summary

    # ------------------------------------------------------------------
    # Scheduled job: read the partners of every queued country
    # ------------------------------------------------------------------

    @api.model
    def _sync_queue_domain(self):
        return [('to_reprocess_partners', '=', True), ('failed_attempts', '<', MAX_FAILED_ATTEMPTS)]

    @api.model
    def _sync_queue(self):
        """Countries waiting to be read, least recently read first."""
        return self.search(self._sync_queue_domain(), order='last_synced_on asc nulls first, id')

    @api.model
    def _cron_sync_countries(self):
        """Read the queued countries one at a time, saving after each one.

        If the job is stopped (time limit, restart, crash), every finished country is
        already saved and unflagged, so the next run continues where this one stopped.
        """
        countries = self._sync_queue()
        if not countries:
            return
        Cron = self.env['ir.cron']
        # Odoo calls a job at least ten times per run, but gives the run only ten seconds:
        # once they are used, hand back before starting a country. Odoo runs the job again
        # straight away, after giving the other jobs their turn.
        if not Cron._commit_progress(remaining=len(countries)):
            return
        run = self.env['azk_odoo_partner_monitor.sync.run']._current_or_new()
        client = new_client()
        for country in countries:
            client.set_time_limit(ITEM_TIME_LIMIT)
            country._sync_partners_in_job(client, run)
            if not Cron._commit_progress(1):
                return  # out of time: Odoo starts this job again and the queue continues
        if not self._sync_queue():
            self.env.ref('azk_odoo_partner_monitor.cron_sync_references')._trigger()

    def _sync_partners_in_job(self, client, run):
        """Read one country. A failure is logged and counted, and never stops the job."""
        self.ensure_one()
        Error = self.env['azk_odoo_partner_monitor.sync.error']
        try:
            # Undo everything this country changed if anything goes wrong half-way.
            with self.env.cr.savepoint():
                summary = self._apply_partner_list(client.country_partners(self.odoo_id))
        except CONCURRENCY_ERRORS:
            raise  # Odoo runs the job again; the countries already finished stay saved
        except Exception as error:  # noqa: BLE001 - one country must not stop the others
            self.failed_attempts += 1
            Error._log(run, 'country', error, country=self)
            return
        run.countries_read += 1
        if not self.to_reprocess_partners:
            self.failed_attempts = 0
            return
        # Read without error, but fewer partners than announced (section 3.1).
        self.failed_attempts += 1
        if self.failed_attempts >= MAX_FAILED_ATTEMPTS:
            Error._log(run, 'country', self.env._(
                "The website announces %(announced)s partners, but %(read)s were read, "
                "after %(attempts)s attempts.",
                announced=self.total_partner_count, read=summary['read'], attempts=self.failed_attempts,
            ), country=self)
