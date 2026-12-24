import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Connect to a shared folder or server. The password is used once and never saved.
Dialog2 {
    id: cn
    width: 480
    title: "Add network location"
    readonly property bool smb: address.text.trim().indexOf("smb://") === 0 || address.text.trim().indexOf("\\\\") === 0
    function openFor(uri) { address.text = uri; user.text = ""; password.text = ""; guest.checked = false; open(); address.forceActiveFocus() }
    function go() {
        Files.connectTo(address.text.trim(), user.text, domain.text, password.text, guest.checked, remember.checked, "")
        password.text = ""
        close()
    }
    Field { id: address; Layout.fillWidth: true; placeholderText: "smb://server/share  or  sftp://user@host/folder"; onAccepted: cn.go() }
    Check { id: guest; text: "Connect as a guest"; visible: cn.smb }
    RowLayout {
        Layout.fillWidth: true
        visible: !guest.checked
        spacing: 8
        Field { id: user; Layout.fillWidth: true; placeholderText: "User name" }
        Field { id: domain; visible: cn.smb; Layout.preferredWidth: 140; placeholderText: "WORKGROUP" }
    }
    Field { id: password; visible: !guest.checked; Layout.fillWidth: true; placeholderText: "Password"; echoMode: TextInput.Password; onAccepted: cn.go() }
    Check { id: remember; text: "Show it in Network"; checked: true }
    buttons: [
        Button2 { text: "Cancel"; flat: true; onClicked: cn.close() },
        Button2 { text: "Connect"; primary: true; enabled: address.text.trim() !== ""; onClicked: cn.go() }
    ]
}
