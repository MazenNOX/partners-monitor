import { Component, onWillStart, useState } from "@odoo/owl";
import { loadBundle } from "@web/core/assets";
import { cookie } from "@web/core/browser/cookie";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { SelectMenu } from "@web/core/select_menu/select_menu";
import { useService } from "@web/core/utils/hooks";
import { useSetupAction } from "@web/search/action_hook";
import { Layout } from "@web/search/layout";
import { formatInteger } from "@web/views/fields/formatters";
import { standardActionServiceProps } from "@web/webclient/actions/action_service";
import { PALETTE } from "./palette";
import { PartnerMonitorStackedBar } from "./stacked_bar";

const PARTNER_MODEL = "azk_odoo_partner_monitor.partner";

/**
 * The Partner Monitor dashboard: the module's first page.
 * All numbers come from one Python method, get_dashboard_data, which applies the filters.
 */
export class PartnerMonitorDashboard extends Component {
    static template = "azk_odoo_partner_monitor.Dashboard";
    static components = { Layout, SelectMenu, PartnerMonitorStackedBar };
    static props = { ...standardActionServiceProps };

    setup() {
        this.orm = useService("orm");
        this.actionService = useService("action");
        this.display = { controlPanel: {} };
        this.palette = PALETTE[cookie.get("color_scheme") === "dark" ? "dark" : "light"];
        // Filters survive opening a list and coming back through the breadcrumb.
        const saved = this.props.state?.filters;
        this.filters = useState({
            statuses: saved?.statuses || [],
            countryIds: saved?.countryIds || [],
            year: saved?.year || false,
        });
        useSetupAction({
            getLocalState: () => ({
                filters: {
                    statuses: [...this.filters.statuses],
                    countryIds: [...this.filters.countryIds],
                    year: this.filters.year,
                },
            }),
        });
        this.state = useState({ data: null, loading: false });
        this.requestCount = 0;
        this.formatInteger = formatInteger;
        onWillStart(async () => {
            await Promise.all([loadBundle("web.chartjs_lib"), this.load()]);
        });
    }

    async load() {
        // Only the answer to the latest request is shown, if filters change quickly.
        const request = ++this.requestCount;
        this.state.loading = true;
        const data = await this.orm.call(PARTNER_MODEL, "get_dashboard_data", [
            {
                statuses: this.filters.statuses,
                country_ids: this.filters.countryIds,
                year: this.filters.year,
            },
        ]);
        if (request === this.requestCount) {
            this.state.data = data;
            this.state.loading = false;
        }
    }

    // ------------------------------------------------------------------
    // Filters
    // ------------------------------------------------------------------

    get choices() {
        return this.state.data.choices;
    }

    get countryChoices() {
        return this.choices.countries.map((country) => ({ value: country.id, label: country.name }));
    }

    get hasFilters() {
        return Boolean(this.filters.statuses.length || this.filters.countryIds.length || this.filters.year);
    }

    isStatusSelected(status) {
        return this.filters.statuses.includes(status);
    }

    toggleStatus(status) {
        this.filters.statuses = this.isStatusSelected(status)
            ? this.filters.statuses.filter((selected) => selected !== status)
            : [...this.filters.statuses, status];
        this.load();
    }

    onCountriesSelect(countryIds) {
        this.filters.countryIds = countryIds || [];
        this.load();
    }

    onYearChange(ev) {
        this.filters.year = ev.target.value ? parseInt(ev.target.value) : false;
        this.load();
    }

    clearFilters() {
        Object.assign(this.filters, { statuses: [], countryIds: [], year: false });
        this.load();
    }

    // ------------------------------------------------------------------
    // Chart series: label, colour and ink of each stacked segment
    // ------------------------------------------------------------------

    get statusSeries() {
        return this.choices.statuses.map(({ value, label }) => ({
            key: value,
            label,
            ...this.palette.status[value],
        }));
    }

    get sizeSeries() {
        return this.choices.buckets.map(({ value, label }) => ({
            key: value,
            label,
            ...this.palette.size[value],
        }));
    }

    // ------------------------------------------------------------------
    // Opening the records behind a number
    // ------------------------------------------------------------------

    openRecords(model, name, domain) {
        this.actionService.doAction({
            type: "ir.actions.act_window",
            name,
            res_model: model,
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain,
        });
    }

    openPartners(extraDomain = [], name = _t("Partners")) {
        this.openRecords(PARTNER_MODEL, name, [...this.state.data.domain, ...extraDomain]);
    }

    openPartnersOfStatus(serie) {
        this.openPartners([["current_status", "=", serie.key]], serie.label);
    }

    openCountries() {
        this.openRecords("azk_odoo_partner_monitor.country", _t("Countries"), [
            ["partner_ids", "any", this.state.data.domain],
        ]);
    }

    openReferences() {
        this.openRecords("azk_odoo_partner_monitor.reference", _t("References"), [
            ["is_active", "=", true],
            ["partner_id", "any", this.state.data.domain],
        ]);
    }

    openChanges(changeType) {
        const name = changeType === "promoted" ? _t("Promotions") : _t("Demotions");
        const since = luxon.DateTime.now().minus({ days: this.state.data.kpis.changes_days }).toISODate();
        this.openRecords("azk_odoo_partner_monitor.status.history", name, [
            ["change_type", "=", changeType],
            ["change_date", ">=", since],
            ["partner_id", "any", this.state.data.domain],
        ]);
    }

    onStatusSegment(row, serie) {
        const domain = [["country_id", "=", row.id]];
        if (serie) {
            domain.push(["current_status", "=", serie.key]);
        }
        this.openPartners(domain, serie ? `${row.name}: ${serie.label}` : row.name);
    }

    onSizeSegment(row, serie) {
        const domain = [["country_id", "=", row.id]];
        if (serie) {
            domain.push(["project_size_bucket", "=", serie.key]);
        }
        this.openPartners(domain, serie ? `${row.name}: ${serie.label}` : row.name);
    }
}

registry.category("actions").add("azk_odoo_partner_monitor.dashboard", PartnerMonitorDashboard);
