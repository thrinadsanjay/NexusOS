import QtQuick
import QtQuick.Layouts
import NexusSoftware

Card {
    property string label: ""
    property string value: ""
    property string note: ""
    Layout.fillWidth: true
    implicitHeight: 84
    ColumnLayout {
        anchors.fill: parent; anchors.margins: 16; spacing: 1
        Text { text: parent.parent.label; color: Theme.c.textSecondary; font.pixelSize: 12 }
        Text { text: parent.parent.value; color: Theme.c.text; font.pixelSize: 18; font.weight: Font.Bold; elide: Text.ElideRight; Layout.fillWidth: true }
        Text { text: parent.parent.note; color: Theme.c.textSecondary; font.pixelSize: 12; elide: Text.ElideRight; Layout.fillWidth: true }
    }
}
