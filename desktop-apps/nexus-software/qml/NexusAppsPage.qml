import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

ListPage {
    title: "Nexus Applications"
    subtitle: "Self-hosted apps that run in containers. The Command Center installs them, with ports, HTTPS and limits."
    GridLayout {
        Layout.fillWidth: true
        columns: Math.max(1, Math.floor(width / 330))
        columnSpacing: 14; rowSpacing: 14
        Repeater {
            model: Software.nexusApps
            Card {
                required property var modelData
                Layout.fillWidth: true
                implicitHeight: 118
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: 16; spacing: 6
                    RowLayout {
                        spacing: 12
                        AppIcon { size: 40; name: modelData.name }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 1
                            Text { text: modelData.name; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                            Text { Layout.fillWidth: true; text: modelData.summary; color: Theme.c.textSecondary; font.pixelSize: 12; elide: Text.ElideRight }
                        }
                    }
                    Item { Layout.fillHeight: true }
                    RowLayout {
                        Chip { text: "Nexus App"; tint: Theme.c.positive }
                        Chip { visible: modelData.experimental; text: "Experimental"; tint: Theme.c.warning }
                        Item { Layout.fillWidth: true }
                        Button2 { implicitHeight: 28; iconName: modelData.installed ? "external" : "download"; text: modelData.installed ? "Manage" : "Install"
                            onClicked: win.openNexus(modelData.id) }
                    }
                }
            }
        }
    }
    Text { visible: Software.nexusApps.length === 0; text: "The Command Center is not installed, so Nexus Applications are not available."; color: Theme.c.textSecondary }
}
