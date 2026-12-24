import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

Card {
    id: card
    property var app: ({})
    implicitHeight: 128
    color: ma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.openApp(card.app.key) }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 16; spacing: 10
        RowLayout {
            spacing: 12; Layout.fillWidth: true
            AppIcon { source: card.app.icon || ""; iconName: card.app.iconName || ""; name: card.app.name || ""; size: 44; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                Text { Layout.fillWidth: true; text: card.app.name || ""; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold; elide: Text.ElideRight }
                Text { Layout.fillWidth: true; text: card.app.summary || ""; color: Theme.c.textSecondary; font.pixelSize: 12; elide: Text.ElideRight }
                Stars { value: card.app.stars || 0; Layout.topMargin: 3 }
            }
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            Layout.fillWidth: true
            Row {
                spacing: 4
                Repeater {
                    model: card.app.sources || []
                    Chip { required property string modelData; text: Theme.sourceName(modelData, ""); tint: Theme.sourceColor(modelData) }
                }
            }
            Item { Layout.fillWidth: true }
            Button2 {
                implicitHeight: 28
                text: card.app.installed ? "Open" : "Install"
                iconName: card.app.installed ? "external" : "download"
                onClicked: card.app.installed ? Software.launch(card.app.key) : win.install(card.app)
            }
        }
    }
}
