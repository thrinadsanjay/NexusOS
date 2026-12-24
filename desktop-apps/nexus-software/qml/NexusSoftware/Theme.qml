pragma Singleton
import QtQuick

// NexusOS design tokens; dark or light follows the NexusOS setting (App.dark).
QtObject {
    id: theme
    readonly property bool dark: typeof App === "undefined" || App.dark
    readonly property QtObject c: QtObject {
        readonly property color background: theme.dark ? "#0B171B" : "#F4F8F9"
        readonly property color chrome: theme.dark ? "#0D1B1F" : "#E6EFF0"
        readonly property color surface: theme.dark ? "#142328" : "#FFFFFF"
        readonly property color surfaceElevated: theme.dark ? "#1B3036" : "#F0F6F7"
        readonly property color backgroundSecondary: theme.dark ? "#12302F" : "#DDEDEE"
        readonly property color popup: theme.dark ? "#16272C" : "#FFFFFF"
        readonly property color field: theme.dark ? "#0B1619" : "#FFFFFF"
        readonly property color border: theme.dark ? "#29434A" : "#C9D8DB"
        readonly property color text: theme.dark ? "#E8F1F2" : "#0B171B"
        readonly property color textSecondary: theme.dark ? "#9EB3B7" : "#4A6066"
        readonly property color textTertiary: theme.dark ? "#6F8589" : "#6C8288"
        readonly property color accent: theme.dark ? "#31C6BD" : "#1E8F88"
        readonly property color textOnAccent: theme.dark ? "#06201E" : "#FFFFFF"
        readonly property color positive: theme.dark ? "#3DBE7A" : "#25864F"
        readonly property color warning: theme.dark ? "#E0A84A" : "#9A6B0F"
        readonly property color negative: theme.dark ? "#E0645B" : "#B43C35"
        readonly property color blue: theme.dark ? "#7DBBF2" : "#2F72B8"
        readonly property color violet: theme.dark ? "#B7A3EE" : "#6A4FB5"
    }
    readonly property string fontFamily: "Inter"
    readonly property int fontSmall: 12
    readonly property int fontBody: 13
    readonly property int fontTitle: 16
    readonly property int fontDisplay: 24
    readonly property int radius: 12
    readonly property int controlHeight: 34
    readonly property int animationMs: 140
    readonly property color osd: "#E8F1F2"
    function sourceColor(kind) {
        return kind === "flatpak" ? c.violet : kind === "snap" ? c.warning : kind === "nexus" ? c.positive : c.accent
    }
    function sourceName(kind, origin) {
        return kind === "flatpak" ? "Flathub" : kind === "snap" ? "Snap" : kind === "nexus" ? "Nexus App"
             : (origin === "NexusOS" ? "NexusOS" : "APT")
    }
}
