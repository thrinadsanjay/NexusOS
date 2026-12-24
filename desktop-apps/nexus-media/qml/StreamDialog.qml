import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

// Open a network stream (http(s), rtsp, rtmp, srt, udp …).
Popover {
    id: dlg
    signal accepted(string url)
    parent: B.Overlay.overlay
    anchors.centerIn: parent
    width: 520
    modal: true
    onOpened: { field.text = ""; field.forceActiveFocus() }
    contentItem: Column {
        spacing: 14
        Row {
            spacing: 10
            Icon { name: "link"; size: 20; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "Network stream"; color: Theme.c.text; font.pixelSize: 17; font.weight: Font.Bold }
        }
        Rectangle {
            width: parent.width; height: 38; radius: 8
            color: Theme.c.background
            border.color: field.activeFocus ? Theme.c.accent : Theme.c.border
            B.TextField {
                id: field
                anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8
                placeholderText: "https://, rtsp://, rtmp:// or srt:// address"
                placeholderTextColor: Theme.c.textSecondary
                color: Theme.c.text; font.family: Theme.monoFamily; font.pixelSize: 13
                background: null
                onAccepted: go.clicked()
            }
        }
        Text {
            width: parent.width; wrapMode: Text.WordWrap
            visible: field.text.length > 0 && !dlg.valid(field.text)
            text: "Enter a full address starting with http://, https://, rtsp://, rtmp://, srt:// or udp://"
            color: Theme.c.warning; font.pixelSize: 12
        }
        Row {
            anchors.right: parent.right; spacing: 8
            Button2 { text: "Cancel"; flat: true; onClicked: dlg.close() }
            Button2 { id: go; text: "Play"; primary: true; iconName: "play"; enabled: dlg.valid(field.text); onClicked: { dlg.accepted(field.text.trim()); dlg.close() } }
        }
    }
    function valid(t) { return /^(https?|rtsps?|rtmps?|srt|udp|mms|ftp):\/\/\S+$/i.test(t.trim()) }
}
