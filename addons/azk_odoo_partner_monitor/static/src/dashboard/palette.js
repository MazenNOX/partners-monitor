/**
 * Chart colours for the Partner Monitor dashboard.
 *
 * Status (Ready < Silver < Gold) and project size (<5 ... 25+) are ordered scales,
 * so each uses one hue in lightness steps: the colour itself shows the order.
 * Two hues keep the two kinds of chart apart. Each step was checked for
 * monotone lightness, distinct adjacent steps and contrast against the card
 * surface it is drawn on (white in light mode, #262A36 in dark mode).
 *
 * Every fill comes with the ink used to print counts on it, chosen by contrast.
 * In dark mode the scales run the other way: the higher level is the lighter one.
 */
const BLACK_INK = "#0b0b0b";
const WHITE_INK = "#ffffff";

export const PALETTE = {
    light: {
        surface: "#ffffff",
        ink: "#111827",
        inkSecondary: "#4b5563",
        grid: "#e7e7e7",
        axis: "#c2c2c2",
        status: {
            ready: { color: "#84b9f3", ink: BLACK_INK },
            silver: { color: "#257de0", ink: WHITE_INK },
            gold: { color: "#0f4a96", ink: WHITE_INK },
        },
        size: {
            lt5: { color: "#ff9464", ink: BLACK_INK },
            "5_10": { color: "#e36f37", ink: WHITE_INK },
            "11_25": { color: "#c0500c", ink: WHITE_INK },
            gt25: { color: "#953b03", ink: WHITE_INK },
        },
    },
    dark: {
        surface: "#262a36",
        ink: "#e4e4e4",
        inkSecondary: "#b1b3bc",
        grid: "#3c3e4b",
        axis: "#5a5e6b",
        status: {
            ready: { color: "#1b64be", ink: WHITE_INK },
            silver: { color: "#519ced", ink: WHITE_INK },
            gold: { color: "#b6d5f8", ink: BLACK_INK },
        },
        size: {
            lt5: { color: "#ac4401", ink: WHITE_INK },
            "5_10": { color: "#d9662c", ink: WHITE_INK },
            "11_25": { color: "#fe8f5c", ink: BLACK_INK },
            gt25: { color: "#fecab4", ink: BLACK_INK },
        },
    },
};
