import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

ListPage {
    title: "Installed"
    subtitle: Software.installedApps.length + (Software.installedApps.length === 1 ? " app" : " apps") + " from " + (Software.sources.flathub.enabled || Software.sources.snap.enabled ? "every source" : "APT")
    Repeater {
        model: Software.installedApps
        Card {
            required property var modelData
            Layout.fillWidth: true
            implicitHeight: 64
            color: rowMa.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
            MouseArea { id: rowMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.openApp(modelData.key) }
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 14; spacing: 14
                AppIcon { size: 38; source: modelData.icon; iconName: modelData.iconName; name: modelData.name }
                ColumnLayout {
                    Layout.fillWidth: true; spacing: 1
                    Text { text: modelData.name; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                    Text { Layout.fillWidth: true; text: modelData.summary; color: Theme.c.textSecondary; font.pixelSize: 12; elide: Text.ElideRight }
                }
                Chip { text: Theme.sourceName(modelData.installed, ""); tint: Theme.sourceColor(modelData.installed) }
                Button2 { implicitHeight: 30; text: "Open"; onClicked: Software.launch(modelData.key) }
            }
        }
    }
    Text { visible: Software.installedApps.length === 0; text: Software.loading ? "Loading…" : "No apps installed from the catalogue yet"; color: Theme.c.textSecondary }
}
