import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware

// A centred dialog: title, content and a row of buttons (the content sets the size).
B.Popup {
    id: d
    property string title: ""
    property alias buttons: buttonRow.data
    default property alias content: body.data
    modal: true
    focus: true
    anchors.centerIn: B.Overlay.overlay
    padding: 22
    width: 460
    closePolicy: B.Popup.CloseOnEscape | B.Popup.CloseOnPressOutside
    B.Overlay.modal: Rectangle { color: Qt.rgba(0, 0, 0, 0.45) }
    background: Rectangle { radius: 14; color: Theme.c.popup; border.color: Theme.c.border }
    contentItem: ColumnLayout {
        spacing: 16
        Text {
            visible: d.title !== ""
            Layout.fillWidth: true
            text: d.title
            color: Theme.c.text
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold
            elide: Text.ElideMiddle
        }
        ColumnLayout { id: body; Layout.fillWidth: true; spacing: 12 }
        RowLayout {
            id: buttonRow
            Layout.fillWidth: true
            spacing: 8
            Item { Layout.fillWidth: true }
        }
    }
}
