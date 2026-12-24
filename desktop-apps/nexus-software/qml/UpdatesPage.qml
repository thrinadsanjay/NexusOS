import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

ListPage {
    title: "Updates"
    subtitle: Software.updates.length === 0 ? "Everything is up to date" : Software.updates.length + " updates available"
    actions: [
        Button2 { iconName: "refresh"; text: "Check again"; onClicked: Software.checkUpdates() },
        Button2 { primary: true; iconName: "download"; text: "Open Nexus Updates"; visible: Software.updates.length > 0; onClicked: Software.openUpdates() }
    ]
    Repeater {
        model: Software.updates
        Card {
            required property var modelData
            Layout.fillWidth: true; implicitHeight: 52
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16; spacing: 12
                Text { text: modelData.name; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                Chip { visible: !!modelData.security; text: "Security"; iconName: "shield"; tint: Theme.c.negative }
                Item { Layout.fillWidth: true }
                Text { text: modelData.version || ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
                Chip { text: Theme.sourceName(modelData.kind, ""); tint: Theme.sourceColor(modelData.kind) }
            }
        }
    }
}
