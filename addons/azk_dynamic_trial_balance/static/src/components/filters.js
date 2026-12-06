import { _t } from "@web/core/l10n/translation";

import { AccountReport } from "@account_reports/components/account_report/account_report";
import { AccountReportFilters } from "@account_reports/components/account_report/filters/filters";

/**
 * Odoo's report filter bar, plus the Dynamic Trial Balance options:
 * account prefixes, and the hierarchy (with subtotals, or only the groups up to a level).
 * They live in options.azk_dtb and are applied by the report handler in Python.
 */
export class DynamicTrialBalanceFilters extends AccountReportFilters {
    static template = "azk_dynamic_trial_balance.DynamicTrialBalanceFilters";

    get dtbOptions() {
        return this.controller.cachedFilterOptions.azk_dtb;
    }

    get prefixesLabel() {
        return this.dtbOptions.prefixes.length ? this.dtbOptions.prefixes.join(", ") : _t("All");
    }

    get hierarchyModes() {
        return [
            { value: "none", label: _t("No Hierarchy") },
            { value: "subtotals", label: _t("Hierarchy and Subtotals") },
            { value: "parents", label: _t("Hierarchy Only Parents") },
        ];
    }

    get hierarchyLabel() {
        const mode = this.hierarchyModes.find((mode) => mode.value === this.dtbOptions.hierarchy);
        return this.dtbOptions.hierarchy === "parents"
            ? _t("%(mode)s, level %(level)s", { mode: mode.label, level: this.dtbOptions.account_level })
            : mode.label;
    }

    async setHierarchy(mode) {
        // Groups are easier to read open: unfold everything when the hierarchy changes.
        await this.controller.updateOption("unfold_all", mode !== "none");
        await this.filterClicked({ optionKey: "azk_dtb.hierarchy", optionValue: mode, reload: true });
    }

    async setLevel(level) {
        await this.filterClicked({ optionKey: "azk_dtb.account_level", optionValue: level, reload: true });
    }

    async applyPrefixes(text) {
        // Prefixes can be separated by commas, semicolons or spaces.
        const prefixes = [...new Set(text.split(/[\s,;]+/).filter(Boolean))];
        await this.filterClicked({ optionKey: "azk_dtb.prefixes", optionValue: prefixes, reload: true });
    }

    onPrefixesKeydown(ev) {
        if (ev.key === "Enter") {
            ev.preventDefault();
            this.applyPrefixes(ev.target.value);
        }
    }

    onApplyPrefixes(ev) {
        const input = ev.target.closest(".o_dtb_prefixes").querySelector("input");
        this.applyPrefixes(input.value);
    }
}

AccountReport.registerCustomComponent(DynamicTrialBalanceFilters);
