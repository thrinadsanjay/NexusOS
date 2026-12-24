import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

Rectangle {
    id: side
    color: Theme.c.chrome
    component NavItem: Rectangle {
        id: nav
        property string icon: "home"
        property string label: ""
        property string badge: ""
        property bool active: false
        signal clicked()
        Layout.fillWidth: true
        height: 36; radius: 9
        color: active ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.15) : (ma.containsMouse ? Theme.c.surface : "transparent")
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 12; spacing: 11
            Icon { name: nav.icon; size: 17; color: nav.active ? Theme.c.accent : Theme.c.textSecondary }
            Text { Layout.fillWidth: true; text: nav.label; color: nav.active ? Theme.c.accent : Theme.c.text; font.pixelSize: 14; font.weight: nav.active ? Font.DemiBold : Font.Normal; elide: Text.ElideRight }
            Text { text: nav.badge; visible: text !== "" && text !== "0"; color: Theme.c.textSecondary; font.pixelSize: 12 }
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
            Image { width: 30; height: 30; sourceSize: Qt.size(60, 60); source: Updates.logo; Layout.preferredWidth: 30; Layout.preferredHeight: 30 }
            Text { text: "Nexus Updates"; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.Bold }
        }
        NavItem { icon: "refresh"; label: "Available"; badge: String(Updates.items.length); active: upd.view === "available" && upd.filter === ""; onClicked: upd.go("available") }
        NavItem { icon: "history"; label: "History"; active: upd.view === "history"; onClicked: upd.go("history") }
        NavItem { icon: "bell"; label: "Schedule"; active: upd.view === "schedule"; onClicked: upd.go("schedule") }
        NavItem { icon: "gear"; label: "Settings"; active: upd.view === "settings"; onClicked: upd.go("settings") }
        Text { text: "SOURCES"; color: Theme.c.textTertiary; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1; Layout.topMargin: 16; Layout.leftMargin: 10; Layout.bottomMargin: 6 }
        Repeater {
            model: [["apt", "APT", "pkg", true], ["flatpak", "Flatpak", "pkg", Updates.prefs.flatpak], ["snap", "Snap", "pkg", Updates.prefs.snap],
                    ["fwupd", "Firmware", "desk", Updates.prefs.firmware], ["nexus", "Nexus Applications", "apps", Updates.prefs.nexus_apps]]
            NavItem {
                required property var modelData
                visible: modelData[3]
                icon: modelData[2]; label: modelData[1]
                badge: String(Updates.counts[modelData[0]] || 0)
                active: upd.view === "available" && upd.filter === modelData[0]
                onClicked: upd.go("available", modelData[0])
            }
        }
        Item { Layout.fillHeight: true }
        Rectangle {
            Layout.fillWidth: true
            id: autoCard
            implicitHeight: autoCol.implicitHeight + 24
            radius: Theme.radius; color: autoMa.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface; border.color: Theme.c.border
            readonly property bool on: !!(Updates.system.auto && Updates.system.auto.enabled)
            ColumnLayout {
                id: autoCol
                anchors.fill: parent; anchors.margins: 12; spacing: 4
                RowLayout { spacing: 8
                    Icon { name: "shield"; size: 15; color: autoCard.on ? Theme.c.positive : Theme.c.warning }
                    Text { text: "Security updates"; color: Theme.c.text; font.weight: Font.DemiBold; font.pixelSize: 13 } }
                Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: Theme.c.textSecondary; font.pixelSize: 12
                    text: autoCard.on ? "Installed automatically every day" : "Not installed automatically" }
            }
            MouseArea { id: autoMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: upd.go("schedule") }
        }
    }
}
