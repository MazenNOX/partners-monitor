import { Component, useEffect, useRef, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";

/**
 * Prints each segment's count inside it, in the ink chosen for its fill, when it fits.
 * Together with the legend and the tooltip, colour is never the only way to read a value.
 */
const segmentLabels = {
    id: "azkSegmentLabels",
    afterDatasetsDraw(chart, _args, options) {
        const { ctx } = chart;
        ctx.save();
        ctx.font = `600 11px ${options.fontFamily}`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        chart.data.datasets.forEach((dataset, datasetIndex) => {
            const meta = chart.getDatasetMeta(datasetIndex);
            if (meta.hidden) {
                return;
            }
            meta.data.forEach((bar, index) => {
                const value = dataset.data[index];
                if (!value) {
                    return;
                }
                const { x, y, base, height } = bar.getProps(["x", "y", "base", "height"], true);
                const text = String(value);
                if (ctx.measureText(text).width + 8 > Math.abs(x - base) || height < 14) {
                    return;
                }
                ctx.fillStyle = options.inks[datasetIndex];
                ctx.fillText(text, (x + base) / 2, y);
            });
        });
        ctx.restore();
    },
};

/** A horizontal stacked bar chart of countries, with a table view of the same numbers. */
export class PartnerMonitorStackedBar extends Component {
    static template = "azk_odoo_partner_monitor.StackedBar";
    static props = {
        title: String,
        subtitle: { type: String, optional: true },
        rows: Array, // [{id, name, total, counts: {seriesKey: number}}]
        series: Array, // [{key, label, color, ink}], in stacking order
        palette: Object,
        onSegmentClick: Function, // (row, serie or null)
    };

    setup() {
        this.canvasRef = useRef("canvas");
        this.state = useState({ showTable: false });
        this.chart = null;
        useEffect(
            () => {
                if (this.canvasRef.el) {
                    this.renderChart();
                }
                return () => this.destroyChart();
            },
            () => [this.props.rows, this.props.series, this.state.showTable]
        );
    }

    get chartSummary() {
        // What a screen reader says for the chart. The table view has the full figures.
        const countries = this.props.rows.map((row) => `${row.name}: ${row.total}`).join(", ");
        return _t("%(title)s. %(countries)s. Use the Table button for the details.", {
            title: this.props.title,
            countries,
        });
    }

    toggleTable() {
        this.state.showTable = !this.state.showTable;
    }

    renderChart() {
        this.destroyChart();
        const { rows, series, palette } = this.props;
        const fontFamily = getComputedStyle(document.body).fontFamily;
        const font = { family: fontFamily, size: 12 };
        this.chart = new Chart(this.canvasRef.el, {
            type: "bar",
            data: {
                labels: rows.map((row) => row.name),
                datasets: series.map((serie) => ({
                    label: serie.label,
                    data: rows.map((row) => row.counts[serie.key]),
                    backgroundColor: serie.color,
                    hoverBackgroundColor: serie.color,
                    // A border in the surface colour leaves a 2px gap between segments.
                    borderColor: palette.surface,
                    borderWidth: 2,
                    borderSkipped: "start",
                    // In a stacked chart, Chart.js only rounds the outer end of the stack.
                    borderRadius: 4,
                    maxBarThickness: 28,
                })),
            },
            options: {
                indexAxis: "y",
                responsive: true,
                maintainAspectRatio: false,
                animation: { duration: 250 },
                interaction: { mode: "index", axis: "y", intersect: false },
                scales: {
                    x: {
                        stacked: true,
                        beginAtZero: true,
                        ticks: { precision: 0, color: palette.inkSecondary, font },
                        grid: { color: palette.grid },
                        border: { color: palette.axis },
                    },
                    y: {
                        stacked: true,
                        ticks: { color: palette.ink, font, autoSkip: false },
                        grid: { display: false },
                        border: { color: palette.axis },
                    },
                },
                plugins: {
                    legend: {
                        position: "top",
                        align: "start",
                        labels: {
                            color: palette.ink,
                            font,
                            boxWidth: 12,
                            boxHeight: 12,
                            useBorderRadius: true,
                            borderRadius: 2,
                        },
                    },
                    tooltip: {
                        titleFont: font,
                        bodyFont: font,
                        footerFont: { ...font, weight: "bold" },
                        callbacks: {
                            footer: (items) => _t("Total: %s", rows[items[0].dataIndex].total),
                        },
                    },
                    azkSegmentLabels: { inks: series.map((serie) => serie.ink), fontFamily },
                },
                onClick: (event) => this.onChartClick(event),
                onHover: (event, elements) => {
                    event.native.target.style.cursor = elements.length ? "pointer" : "default";
                },
            },
            plugins: [segmentLabels],
        });
    }

    onChartClick(event) {
        // A click on a segment opens that country and status; elsewhere on the row, the whole country.
        const [segment] = this.chart.getElementsAtEventForMode(event.native, "nearest", { intersect: true }, false);
        const [row] = segment
            ? [segment]
            : this.chart.getElementsAtEventForMode(event.native, "index", { axis: "y", intersect: false }, false);
        if (row) {
            this.props.onSegmentClick(
                this.props.rows[row.index],
                segment ? this.props.series[segment.datasetIndex] : null
            );
        }
    }

    destroyChart() {
        this.chart?.destroy();
        this.chart = null;
    }
}
