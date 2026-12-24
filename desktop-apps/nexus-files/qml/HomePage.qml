import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Home: Quick access folders, then recently used files.
B.ScrollView {
    id: hp
    property Item pane
    contentWidth: availableWidth
    clip: true
    ColumnLayout {
        width: hp.availableWidth
        spacing: 14
        Item { implicitHeight: 6 }
        Heading { text: "Quick access" }
        Flow {
            Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
            spacing: 10
            Repeater {
                model: Files.quickAccess
                delegate: Rectangle {
                    id: tile
                    required property var modelData
                    width: 220; height: 64
                    radius: 10
                    color: tma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
                    border.color: tdrop.containsDrag ? Theme.c.accent : Theme.c.border
                    opacity: modelData.missing ? 0.5 : 1
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 12
                        spacing: 12
                        FileIcon { size: 36; icon: tile.modelData.icon; generic: "folder"; name: tile.modelData.name }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text { Layout.fillWidth: true; text: tile.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.Medium; elide: Text.ElideRight }
                            Text { Layout.fillWidth: true; text: tile.modelData.path.replace(Files.home, "~"); color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideMiddle }
                        }
                        Icon { name: "pin"; size: 14; color: Theme.c.textTertiary }
                    }
                    DropArea { id: tdrop; anchors.fill: parent; onDropped: (d) => hp.pane.dropInto(tile.modelData.path, d) }
                    MouseArea {
                        id: tma
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton
                        onClicked: (mouse) => {
                            if (mouse.button === Qt.RightButton) window.placeMenu(tile.modelData.path)
                            else if (mouse.button === Qt.MiddleButton) window.newTab(tile.modelData.path)
                            else hp.pane.go(tile.modelData.path)
                        }
                    }
                }
            }
        }
        Heading { text: "Recent"; Layout.topMargin: 10 }
        Text {
            visible: Files.recent.length === 0
            Layout.leftMargin: 24
            text: "Files you open will show here."
            color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
        }
        Repeater {
            model: Files.recent
            delegate: Rectangle {
                id: rr
                required property var modelData
                Layout.fillWidth: true; Layout.leftMargin: 12; Layout.rightMargin: 12
                implicitHeight: 40
                radius: 6
                color: rma.containsMouse ? Theme.c.surface : "transparent"
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 12; anchors.rightMargin: 12
                    spacing: 12
                    FileIcon { size: 24; icon: rr.modelData.icon; generic: rr.modelData.genericIcon; name: rr.modelData.name; path: rr.modelData.path; thumb: rr.modelData.thumb }
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 3; text: rr.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideMiddle }
                    Text { Layout.fillWidth: true; Layout.preferredWidth: 3; text: rr.modelData.folder.replace(Files.home, "~"); color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1; elide: Text.ElideMiddle }
                    Text { Layout.preferredWidth: 150; text: rr.modelData.dateText; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1 }
                }
                MouseArea {
                    id: rma
                    anchors.fill: parent
                    hoverEnabled: true
                    acceptedButtons: Qt.LeftButton | Qt.RightButton
                    onDoubleClicked: Files.openFiles([rr.modelData.path])
                    onClicked: (mouse) => { if (mouse.button === Qt.RightButton) window.recentMenu(rr.modelData.path) }
                }
            }
        }
        Item { implicitHeight: 20 }
    }
    component Heading: Text {
        Layout.leftMargin: 24
        color: Theme.c.text
        font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold
    }
}
