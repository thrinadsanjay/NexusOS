import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

// Asks for the user's own password for the NexusOS admin helper. The password is handed to
// the authentication prompt once and never stored.
Popup {
    id: dlg
    property var info: ({})
    property bool answered: false
    function ask(i) { info = i; answered = false; field.text = ""; open(); field.forceActiveFocus() }
    function answer(text) { answered = true; var t = text; field.text = ""; Software.submitPassword(t); close() }
    parent: Overlay.overlay
    anchors.centerIn: parent
    width: 420; height: col.implicitHeight + 48
    modal: true
    closePolicy: Popup.CloseOnEscape
    onClosed: if (!answered) answer("")  // Escape: tell the waiting task the user cancelled
    background: Rectangle { color: Theme.c.popup; radius: 16; border.color: Theme.c.border }
    Overlay.modal: Rectangle { color: "#99000000" }
    ColumnLayout {
        id: col
        anchors.fill: parent; anchors.margins: 24; spacing: 12
        RowLayout { spacing: 10; Icon { name: "lock"; size: 20; color: Theme.c.accent } Text { text: "Authentication required"; color: Theme.c.text; font.pixelSize: 17; font.weight: Font.Bold } }
        Text { Layout.fillWidth: true; wrapMode: Text.WordWrap; color: Theme.c.textSecondary; font.pixelSize: 13
            text: (dlg.info.action || "This change") + " needs your password, " + (dlg.info.user || "") + "." }
        TextField {
            id: field
            Layout.fillWidth: true
            echoMode: TextInput.Password
            placeholderText: "Password"
            color: Theme.c.text
            placeholderTextColor: Theme.c.textSecondary
            background: Rectangle { radius: 8; color: Theme.c.field; border.color: field.activeFocus ? Theme.c.accent : Theme.c.border }
            onAccepted: dlg.answer(text)
        }
        Text { visible: !!dlg.info.error; text: dlg.info.error || ""; color: Theme.c.negative; font.pixelSize: 12 }
        RowLayout {
            Layout.fillWidth: true
            Item { Layout.fillWidth: true }
            Button2 { text: "Cancel"; onClicked: dlg.answer("") }
            Button2 { primary: true; text: "Authenticate"; onClicked: dlg.answer(field.text) }
        }
    }
}
