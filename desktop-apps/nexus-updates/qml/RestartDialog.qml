import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

// The only way Nexus Updates restarts the computer: the user asks, then confirms here.
Popup {
    id: dlg
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 440; height: col.implicitHeight + 48
    modal: true
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: Theme.c.popup; radius: 16; border.color: Theme.c.border }
    Overlay.modal: Rectangle { color: "#99000000" }
    ColumnLayout {
        id: col
        anchors.fill: parent; anchors.margins: 24; spacing: 12
        RowLayout { spacing: 10; Icon { name: "reload"; size: 20; color: Theme.c.warning } Text { text: "Restart now?"; color: Theme.c.text; font.pixelSize: 17; font.weight: Font.Bold } }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: Theme.c.textSecondary; font.pixelSize: 13
            text: "Save your work first. Open apps close and the computer restarts." }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            Button2 { text: "Later"; onClicked: dlg.close() }
            Button2 { primary: true; text: "Restart"; onClicked: { dlg.close(); Updates.restart() } }
        }
    }
}
