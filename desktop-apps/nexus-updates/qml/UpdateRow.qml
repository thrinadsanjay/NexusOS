import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

// One update: tick box, source icon, name with chips, source · suite · versions, size, changelog.
Rectangle {
    id: row
    required property var modelData
    readonly property bool open: !!upd.openRows[modelData.key]
    readonly property var it: modelData
    objectName: "row:" + it.key
    readonly property color tint: it.security ? Theme.c.negative
        : it.kind === "flatpak" ? Theme.c.violet : it.kind === "snap" ? Theme.c.warning
        : it.kind === "fwupd" ? Theme.c.warning : it.kind === "nexus" ? Theme.c.blue
        : it.key === "apt:kernel" ? Theme.c.violet : Theme.c.accent
    readonly property string glyph: it.security ? "lock" : it.key === "apt:kernel" ? "server" : it.kind === "fwupd" ? "desk"
        : it.kind === "nexus" ? "apps" : it.kind === "flatpak" || it.kind === "snap" ? "pkg" : it.source === "NexusOS repository" ? "globe2" : "pkg"
    width: ListView.view ? ListView.view.width : implicitWidth
    implicitHeight: col.implicitHeight + 28
    radius: Theme.radius
    color: Theme.c.surface
    border.color: Theme.c.border
    ColumnLayout {
        id: col
        anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
        anchors.margins: 14; anchors.leftMargin: 18; anchors.rightMargin: 18
        spacing: 10
        RowLayout {
            Layout.fillWidth: true; spacing: 16
            Rectangle {
                width: 20; height: 20; radius: 5
                color: row.it.selected ? Theme.c.accent : "transparent"
                border.color: row.it.selected ? Theme.c.accent : Theme.c.textTertiary; border.width: 1.5
                Icon { anchors.centerIn: parent; visible: row.it.selected; name: "check"; size: 14; color: Theme.c.textOnAccent }
                MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: Updates.toggle(row.it.key) }
                Accessible.role: Accessible.CheckBox
                Accessible.name: row.it.title
                Accessible.checked: row.it.selected
            }
            Rectangle {
                width: 42; height: 42; radius: 10
                color: Qt.rgba(row.tint.r, row.tint.g, row.tint.b, 0.18)
                Icon { anchors.centerIn: parent; name: row.glyph; size: 20; color: row.tint }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 3
                RowLayout {
                    spacing: 8
                    Text { text: row.it.title; color: Theme.c.text; font.pixelSize: 15; font.weight: Font.DemiBold }
                    Chip { visible: row.it.security; text: "Security"; iconName: "shield"; tint: Theme.c.negative }
                    Chip { visible: row.it.restart; text: "Restart needed"; iconName: "reload"; tint: Theme.c.warning }
                    Chip { visible: row.it.atRestart; text: "Installs at restart"; tint: Theme.c.textSecondary }
                    Chip { visible: row.it.kind === "flatpak"; text: "Flatpak"; tint: Theme.c.violet }
                    Chip { visible: row.it.kind === "snap"; text: "Snap"; tint: Theme.c.warning }
                    Chip { visible: row.it.kind === "nexus"; text: "Nexus App"; tint: Theme.c.positive }
                }
                Text {
                    Layout.fillWidth: true; elide: Text.ElideRight
                    color: Theme.c.textSecondary; font.pixelSize: 13
                    text: [row.it.source, row.it.origin, row.it.summary ? row.it.summary : (row.it.old ? row.it.old + " → " + row.it.new : row.it.new)]
                          .filter(function(s) { return !!s }).join(" · ")
                }
            }
            Text { text: row.it.kind === "nexus" ? "image pull" : row.it.sizeText; color: Theme.c.textSecondary; font.pixelSize: 13 }
            Text {
                text: row.open ? "Hide" : (["apt:kernel", "apt:security", "apt:other"].indexOf(row.it.key) >= 0 ? "Packages" : "Changelog")
                color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold; leftPadding: 18
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                    onClicked: { var on = !row.open; upd.setOpen(row.it.key, on); if (on) Updates.loadChangelog(row.it.key) } }
            }
        }
        Rectangle {
            visible: row.open
            Layout.fillWidth: true; Layout.leftMargin: 94
            implicitHeight: log.implicitHeight + 24
            radius: 10; color: Theme.c.field; border.color: Theme.c.border
            Text {
                id: log
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 12
                text: row.it.changelog || "Loading…"
                color: Theme.c.text; font.pixelSize: 12; font.family: "monospace"
                wrapMode: Text.WrapAnywhere; maximumLineCount: 40; elide: Text.ElideRight
                textFormat: Text.PlainText
            }
        }
    }
}
