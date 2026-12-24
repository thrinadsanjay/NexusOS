import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

Rectangle {
    id: side
    color: Theme.c.chrome
    component NavItem: Rectangle {
        id: nav
        property string icon: "home"
        property string label: ""
        property string badge: ""
        property bool active: false
        property bool accentBadge: false
        signal clicked()
        Layout.fillWidth: true
        height: 36; radius: 9
        color: active ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.15) : (ma.containsMouse ? Theme.c.surface : "transparent")
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 12; spacing: 11
            Icon { name: nav.icon; size: 17; color: nav.active ? Theme.c.accent : Theme.c.textSecondary }
            Text { Layout.fillWidth: true; text: nav.label; color: nav.active ? Theme.c.accent : Theme.c.text; font.pixelSize: 14; font.weight: nav.active ? Font.DemiBold : Font.Normal; elide: Text.ElideRight }
            Text { text: nav.badge; visible: text !== ""; color: nav.accentBadge ? Theme.c.accent : Theme.c.textSecondary; font.pixelSize: 12; font.weight: nav.accentBadge ? Font.Bold : Font.Normal }
        }
        MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: nav.clicked() }
        Accessible.role: Accessible.Button
        Accessible.name: label
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 12; anchors.topMargin: 16
        spacing: 2
        RowLayout {
            Layout.leftMargin: 8; Layout.bottomMargin: 12; spacing: 10
            HexLogo { size: 30 }
            Text { text: "Nexus Software"; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.Bold }
        }
        NavItem { icon: "home"; label: "Discover"; active: win.view === "discover"; onClicked: win.go("discover") }
        NavItem { icon: "apps"; label: "Nexus Applications"; visible: Software.prefs.nexus_apps; active: win.view === "nexus"; onClicked: win.go("nexus") }
        NavItem { icon: "check"; label: "Installed"; badge: Software.installedApps.length > 0 ? String(Software.installedApps.length) : ""; active: win.view === "installed"; onClicked: win.go("installed") }
        NavItem { icon: "refresh"; label: "Updates"; badge: Software.updates.length > 0 ? String(Software.updates.length) : ""; accentBadge: true; active: win.view === "updates"; onClicked: win.go("updates") }
        Text { text: "CATEGORIES"; color: Theme.c.textTertiary; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1; Layout.topMargin: 16; Layout.leftMargin: 10; Layout.bottomMargin: 6 }
        Repeater {
            model: Software.categories
            NavItem {
                required property var modelData
                icon: ({ development: "code", office: "office", graphics: "pen", media: "film", internet: "globe2", games: "game", education: "edu", system: "server" })[modelData.key]
                label: modelData.name
                active: win.view === "results" && Software.category === modelData.key
                onClicked: { Software.showCategory(modelData.key); win.go("results") }
            }
        }
        Item { Layout.fillHeight: true }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: srcCol.implicitHeight + 24
            radius: Theme.radius; color: srcMa.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface; border.color: Theme.c.border
            ColumnLayout {
                id: srcCol
                anchors.fill: parent; anchors.margins: 12; spacing: 6
                RowLayout { spacing: 8; Icon { name: "gear"; size: 15; color: Theme.c.text } Text { text: "Sources"; color: Theme.c.text; font.weight: Font.DemiBold; font.pixelSize: 13 } }
                Repeater {
                    model: [["APT (Ubuntu)", true], ["NexusOS repository", true], ["Flathub", Software.sources.flathub.enabled], ["Snap Store", Software.sources.snap.enabled]]
                    RowLayout {
                        required property var modelData
                        Layout.fillWidth: true
                        Text { Layout.fillWidth: true; text: modelData[0]; color: Theme.c.text; font.pixelSize: 13 }
                        Chip { text: modelData[1] ? "On" : "Off"; tint: modelData[1] ? Theme.c.positive : Theme.c.textSecondary }
                    }
                }
            }
            MouseArea { id: srcMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.go("sources") }
        }
    }
}
