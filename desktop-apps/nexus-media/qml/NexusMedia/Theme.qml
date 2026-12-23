pragma Singleton
import QtQuick

// NexusOS design tokens (same values as the Command Center's Nexus.Design.Theme).
QtObject {
    property bool dark: typeof App !== "undefined" ? App.dark : true
    readonly property QtObject darkPalette: QtObject {
        readonly property color background: "#0B171B"
        readonly property color backgroundSecondary: "#123B40"
        readonly property color sidebar: "#0D1B1F"
        readonly property color accent: "#31C6BD"
        readonly property color accentSecondary: "#C47750"
        readonly property color text: "#E8F1F2"
        readonly property color textSecondary: "#9EB3B7"
        readonly property color surface: "#142328"
        readonly property color surfaceElevated: "#1B3036"
        readonly property color popup: "#18292E"
        readonly property color border: "#29434A"
        readonly property color textOnAccent: "#0B171B"
        readonly property color positive: "#3DBE7A"
        readonly property color warning: "#D9A441"
        readonly property color negative: "#D9574F"
    }
    readonly property QtObject lightPalette: QtObject {
        readonly property color background: "#F4F8F9"
        readonly property color backgroundSecondary: "#DDEDEE"
        readonly property color sidebar: "#EAF2F3"
        readonly property color accent: "#1E8F88"
        readonly property color accentSecondary: "#A85F3C"
        readonly property color text: "#0B171B"
        readonly property color textSecondary: "#4A6066"
        readonly property color surface: "#FFFFFF"
        readonly property color surfaceElevated: "#F0F6F7"
        readonly property color popup: "#FFFFFF"
        readonly property color border: "#C9D8DB"
        readonly property color textOnAccent: "#FFFFFF"
        readonly property color positive: "#25864F"
        readonly property color warning: "#9A6B0F"
        readonly property color negative: "#B43C35"
    }
    readonly property QtObject c: dark ? darkPalette : lightPalette
    readonly property string fontFamily: "Inter"
    readonly property string monoFamily: "JetBrains Mono"
    readonly property int fontSmall: 12
    readonly property int fontBody: 13
    readonly property int fontTitle: 16
    readonly property int fontDisplay: 22
    readonly property int s1: 4
    readonly property int s2: 8
    readonly property int s3: 12
    readonly property int s4: 16
    readonly property int s5: 24
    readonly property int radius: 10
    readonly property int controlHeight: 34
    readonly property int animationMs: 140
    // On-video controls stay light on dark whatever the theme.
    readonly property color osd: "#E8F1F2"
    readonly property color osdDim: "#B8C7CA"
}
