import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

Dialog2 {
    id: cmp
    property var paths: []
    property string fmt: "zip"
    width: 440
    title: "Compress"
    function show(p) {
        paths = p
        var first = p[0].split("/").pop()
        name.text = p.length === 1 ? first.replace(/\.[^.]{1,5}$/, "") : "Archive"
        open(); name.forceActiveFocus(); name.selectAll()
    }
    function go() { Files.compress(paths, fmt, name.text.trim()); close() }
    Field { id: name; Layout.fillWidth: true; placeholderText: "Name"; onAccepted: cmp.go() }
    Row {
        spacing: 8
        Repeater {
            model: Files.formats
            Rectangle {
                required property string modelData
                width: ft.implicitWidth + 24; height: 30; radius: 15
                color: cmp.fmt === modelData ? Theme.c.accent : Theme.c.surfaceElevated
                Text { id: ft; anchors.centerIn: parent; text: "." + parent.modelData; color: cmp.fmt === parent.modelData ? Theme.c.textOnAccent : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: cmp.fmt = parent.modelData }
            }
        }
    }
    buttons: [
        Button2 { text: "Cancel"; flat: true; onClicked: cmp.close() },
        Button2 { text: "Compress"; primary: true; enabled: name.text.trim() !== ""; onClicked: cmp.go() }
    ]
}
