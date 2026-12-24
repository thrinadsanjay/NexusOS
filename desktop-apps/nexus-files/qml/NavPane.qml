import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Left pane: Home, pinned folders, This PC (drives), Network, phones and Trash. Drop files on
// any of them to move them there.
Rectangle {
    id: nav
    property Item pane
    color: Theme.c.chrome
    readonly property var folderIcons: ({ "user-desktop": "desk", "folder-documents": "office", "folder-download": "download",
        "folder-pictures": "camera", "folder-music": "sound", "folder-videos": "film", "folder-templates": "file", "folder-publicshare": "group" })
    function current(p) { return pane && pane.path === p }

    B.ScrollView {
        anchors.fill: parent
        anchors.topMargin: 8
        contentWidth: availableWidth
        clip: true
        ColumnLayout {
            width: nav.width
            spacing: 1
            NavItem { text: "Home"; iconName: "home"; target: "home:" }
            NavItem { text: "Home folder"; iconName: "folder"; target: Files.home; indent: false }
            Repeater {
                model: Files.quickAccess
                NavItem {
                    required property var modelData
                    text: modelData.name; iconName: nav.folderIcons[modelData.icon] || "folder"; target: modelData.path
                    pinned: true; dim: modelData.missing
                }
            }
            Divider {}
            NavItem { text: "This PC"; iconName: "desk"; target: "computer:" }
            Repeater {
                model: Files.drives
                NavItem {
                    required property var modelData
                    visible: !modelData.system
                    text: modelData.name; iconName: modelData.icon; target: modelData.mount; indent: true
                    ejectable: modelData.removable && modelData.mount !== ""
                    onEject: Files.ejectDrive(modelData.device, modelData.disk)
                    onActivated: if (!modelData.mount) Files.mountDrive(modelData.device, "open")
                }
            }
            Repeater {
                model: Files.phones
                NavItem {
                    required property var modelData
                    text: modelData.name; iconName: "phone"; target: modelData.path; indent: true
                    onActivated: if (!modelData.path) Files.mountPhone(modelData.uri)
                }
            }
            NavItem { text: "Network"; iconName: "network"; target: "network:" }
            Repeater {
                model: Files.network
                NavItem {
                    required property var modelData
                    visible: modelData.path !== ""
                    text: modelData.name; iconName: "network"; target: modelData.path; indent: true
                    ejectable: true
                    onEject: Files.disconnect(modelData.uri)
                }
            }
            Divider {}
            NavItem { text: "Trash"; iconName: "trash"; target: "trash:///"; badge: Files.trashCount > 0 ? String(Files.trashCount) : ""; trash: true }
            Item { implicitHeight: 12 }
        }
    }

    component Divider: Rectangle { Layout.fillWidth: true; Layout.leftMargin: 16; Layout.rightMargin: 16; Layout.topMargin: 6; Layout.bottomMargin: 6; implicitHeight: 1; color: Theme.c.border }
    component NavItem: Rectangle {
        id: ni
        property string text
        property string iconName
        property string target
        property bool indent: false
        property bool pinned: false
        property bool dim: false
        property bool ejectable: false
        property bool trash: false
        property string badge: ""
        signal activated()
        signal eject()
        readonly property bool active: target !== "" && nav.current(target)
        Layout.fillWidth: true; Layout.leftMargin: 8; Layout.rightMargin: 8
        implicitHeight: 32
        radius: 6
        color: active ? Theme.c.backgroundSecondary : (drop.containsDrag ? Theme.c.surfaceElevated : (ma.containsMouse ? Theme.c.surface : "transparent"))
        border.color: drop.containsDrag ? Theme.c.accent : "transparent"
        opacity: dim ? 0.5 : 1
        Rectangle { visible: ni.active; width: 3; height: 16; radius: 1.5; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: ni.indent ? 30 : 12; anchors.rightMargin: 6
            spacing: 10
            Icon { name: ni.iconName; size: 17; color: ni.active ? Theme.c.accent : Theme.c.textSecondary }
            Text { Layout.fillWidth: true; text: ni.text; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideRight }
            Text { visible: ni.badge !== ""; text: ni.badge; color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; rightPadding: 6 }
            IconButton { visible: ni.ejectable; implicitWidth: 24; implicitHeight: 24; iconSize: 14; iconName: "eject"; tip: "Eject"; onClicked: ni.eject() }
        }
        DropArea {
            id: drop
            anchors.fill: parent
            enabled: ni.target !== "" && (ni.trash || !ni.target.endsWith(":"))
            onDropped: (d) => {
                if (ni.trash) {
                    var paths = []
                    for (var i = 0; i < d.urls.length; i++) { var u = String(d.urls[i]); if (u.indexOf("file://") === 0) paths.push(decodeURIComponent(u.slice(7))) }
                    d.accept(Qt.MoveAction)
                    Files.moveToTrash(paths)
                } else nav.pane.dropInto(ni.target, d)
            }
        }
        MouseArea {
            id: ma
            anchors.fill: parent
            z: -1
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
            onClicked: (mouse) => {
                if (mouse.button === Qt.RightButton) { if (!ni.target.endsWith(":") && ni.target) window.placeMenu(ni.target); return }
                if (!ni.target) { ni.activated(); return }
                if (mouse.button === Qt.MiddleButton) window.newTab(ni.target)
                else { nav.pane.go(ni.target); ni.activated() }
            }
        }
    }
}
