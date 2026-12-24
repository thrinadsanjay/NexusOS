import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Choose an app; optionally make it the default for this kind of file.
Dialog2 {
    id: ow
    property var paths: []
    property var suggested: []
    property var everything: []
    property bool showAll: false
    property string chosen: ""
    width: 460
    title: "Open " + (paths.length === 1 ? paths[0].split("/").pop() : paths.length + " files") + " with"
    function show(p) {
        paths = p
        suggested = Files.appsFor(p[0])
        everything = []
        showAll = suggested.length === 0
        if (showAll) everything = Files.allApps()
        chosen = suggested.length ? suggested[0].id : ""
        always.checked = false
        open()
    }
    B.ScrollView {
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(340, list.contentHeight)
        clip: true
        ListView {
            id: list
            model: ow.showAll ? ow.everything : ow.suggested
            delegate: Rectangle {
                required property var modelData
                width: list.width; height: 42; radius: 8
                color: ow.chosen === modelData.id ? Theme.c.backgroundSecondary : (am.containsMouse ? Theme.c.surface : "transparent")
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10
                    spacing: 12
                    FileIcon { size: 26; icon: parent.parent.modelData.icon; generic: "application-x-executable"; name: "" }
                    Text { Layout.fillWidth: true; text: parent.parent.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideRight }
                }
                MouseArea { id: am; anchors.fill: parent; hoverEnabled: true; onClicked: ow.chosen = parent.modelData.id; onDoubleClicked: ow.go() }
            }
        }
    }
    Button2 { visible: !ow.showAll; text: "More apps"; flat: true; onClicked: { ow.everything = Files.allApps(); ow.showAll = true } }
    Check { id: always; text: "Always use this app for this kind of file"; visible: ow.paths.length === 1 }
    function go() {
        if (!chosen) return
        if (always.checked) Files.setDefaultApp(paths[0], chosen)
        Files.openWith(paths, chosen)
        close()
    }
    buttons: [
        Button2 { text: "Cancel"; flat: true; onClicked: ow.close() },
        Button2 { text: "Open"; primary: true; enabled: ow.chosen !== ""; onClicked: ow.go() }
    ]
}
