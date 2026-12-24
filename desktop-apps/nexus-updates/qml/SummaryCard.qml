import QtQuick
import QtQuick.Layouts
import NexusSoftware

Rectangle {
    id: card
    property string icon: "shield"
    property color tint: Theme.c.accent
    property string title: ""
    property string detail: ""
    property bool alert: false
    implicitHeight: 78
    radius: Theme.radius
    color: alert ? Qt.rgba(tint.r, tint.g, tint.b, 0.10) : Theme.c.surface
    border.color: alert ? Qt.rgba(tint.r, tint.g, tint.b, 0.55) : Theme.c.border
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 20; anchors.rightMargin: 16; spacing: 14
        Icon { name: card.icon; size: 26; color: card.tint }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 2
            Text { Layout.fillWidth: true; text: card.title; color: Theme.c.text; font.pixelSize: 17; font.weight: Font.Bold; elide: Text.ElideRight }
            Text { Layout.fillWidth: true; text: card.detail; color: Theme.c.textSecondary; font.pixelSize: 13; elide: Text.ElideRight }
        }
    }
}
