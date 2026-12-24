pragma Singleton
import QtQuick

// NexusOS design tokens. Theme: Follow NexusOS / Dark / Light / High contrast (Browser.theme);
// the accent colour is the user's choice. Private windows use a violet tint (see `privateTint`).
QtObject {
    id: theme
    readonly property string mode: typeof Browser !== "undefined" ? Browser.theme : "dark"
    readonly property bool dark: mode !== "light"
    readonly property bool contrast: mode === "contrast"
    readonly property color accentChoice: typeof Browser !== "undefined" && Browser.settings.accent ? Browser.settings.accent : "#31C6BD"
    readonly property QtObject darkPalette: QtObject {
        readonly property color background: "#0B171B"
        readonly property color backgroundSecondary: "#123B40"
        readonly property color chrome: "#0D1B1F"
        readonly property color tabActive: "#142328"
        readonly property color text: "#E8F1F2"
        readonly property color textSecondary: "#9EB3B7"
        readonly property color surface: "#142328"
        readonly property color surfaceElevated: "#1B3036"
        readonly property color popup: "#18292E"
        readonly property color border: "#29434A"
        readonly property color field: "#0B171B"
        readonly property color textOnAccent: "#0B171B"
        readonly property color positive: "#3DBE7A"
        readonly property color warning: "#D9A441"
        readonly property color negative: "#D9574F"
    }
    readonly property QtObject lightPalette: QtObject {
        readonly property color background: "#F4F8F9"
        readonly property color backgroundSecondary: "#DDEDEE"
        readonly property color chrome: "#E6EFF0"
        readonly property color tabActive: "#FFFFFF"
        readonly property color text: "#0B171B"
        readonly property color textSecondary: "#4A6066"
        readonly property color surface: "#FFFFFF"
        readonly property color surfaceElevated: "#F0F6F7"
        readonly property color popup: "#FFFFFF"
        readonly property color border: "#C9D8DB"
        readonly property color field: "#FFFFFF"
        readonly property color textOnAccent: "#FFFFFF"
        readonly property color positive: "#25864F"
        readonly property color warning: "#9A6B0F"
        readonly property color negative: "#B43C35"
    }
    readonly property QtObject contrastPalette: QtObject {
        readonly property color background: "#000000"
        readonly property color backgroundSecondary: "#1A1A1A"
        readonly property color chrome: "#000000"
        readonly property color tabActive: "#1A1A1A"
        readonly property color text: "#FFFFFF"
        readonly property color textSecondary: "#E0E0E0"
        readonly property color surface: "#0A0A0A"
        readonly property color surfaceElevated: "#1F1F1F"
        readonly property color popup: "#0A0A0A"
        readonly property color border: "#FFFFFF"
        readonly property color field: "#000000"
        readonly property color textOnAccent: "#000000"
        readonly property color positive: "#5BE39A"
        readonly property color warning: "#FFD35C"
        readonly property color negative: "#FF7A70"
    }
    readonly property QtObject base: contrast ? contrastPalette : (dark ? darkPalette : lightPalette)
    // `c` adds the accent; the light theme darkens it so text on it stays readable.
    readonly property QtObject c: QtObject {
        readonly property color background: theme.base.background
        readonly property color backgroundSecondary: Qt.tint(theme.base.surface, Qt.rgba(theme.accentChoice.r, theme.accentChoice.g, theme.accentChoice.b, theme.dark ? 0.22 : 0.16))
        readonly property color chrome: theme.base.chrome
        readonly property color tabActive: theme.base.tabActive
        readonly property color accent: theme.dark ? theme.accentChoice : Qt.darker(theme.accentChoice, 1.35)
        readonly property color text: theme.base.text
        readonly property color textSecondary: theme.base.textSecondary
        readonly property color surface: theme.base.surface
        readonly property color surfaceElevated: theme.base.surfaceElevated
        readonly property color popup: theme.base.popup
        readonly property color border: theme.base.border
        readonly property color field: theme.base.field
        readonly property color textOnAccent: theme.base.textOnAccent
        readonly property color positive: theme.base.positive
        readonly property color warning: theme.base.warning
        readonly property color negative: theme.base.negative
    }
    readonly property color privateTint: "#8A6FD1"
    readonly property color privateChrome: dark ? "#16122A" : "#ECE7F8"
    readonly property color privateBackground: dark ? "#0E0B1C" : "#F6F3FC"
    readonly property string fontFamily: "Inter"
    readonly property string monoFamily: "JetBrains Mono"
    readonly property int fontSmall: 12
    readonly property int fontBody: 13
    readonly property int fontTitle: 16
    readonly property int fontDisplay: 22
    readonly property int radius: 10
    readonly property int controlHeight: 34
    readonly property int animationMs: 140
    readonly property color osd: "#E8F1F2"
}
