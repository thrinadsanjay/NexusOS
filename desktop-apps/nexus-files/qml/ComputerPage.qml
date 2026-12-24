import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// This PC: drives with free space; removable drives open and eject; phones plugged in.
B.ScrollView {
    id: cp
    property Item pane
    contentWidth: availableWidth
    clip: true
    ColumnLayout {
        width: cp.availableWidth
        spacing: 14
        Item { implicitHeight: 6 }
        Heading { text: "Drives" }
        Flow {
            Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
            spacing: 12
            Repeater {
                model: Files.drives
                delegate: Rectangle {
                    id: card
                    required property var modelData
                    readonly property real used: modelData.size > 0 ? modelData.used / modelData.size : 0
                    width: 300; height: 92
                    radius: 12
                    color: dma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
                    border.color: Theme.c.border
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 14
                        spacing: 14
                        Rectangle {
                            width: 44; height: 44; radius: 10
                            color: Theme.c.backgroundSecondary
                            Icon { anchors.centerIn: parent; name: card.modelData.icon; size: 24; color: Theme.c.accent }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 5
                            Text { Layout.fillWidth: true; text: card.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.Medium; elide: Text.ElideRight }
                            Rectangle {
                                visible: card.modelData.mount !== ""
                                Layout.fillWidth: true; implicitHeight: 6; radius: 3
                                color: Theme.c.backgroundSecondary
                                Rectangle { width: parent.width * card.used; height: parent.height; radius: 3; color: card.used > 0.9 ? Theme.c.negative : Theme.c.accent }
                            }
                            Text { Layout.fillWidth: true; text: card.modelData.mount ? card.modelData.detail : "Not open · " + card.modelData.detail; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        }
                        IconButton {
                            visible: card.modelData.removable && card.modelData.mount !== ""
                            iconName: "eject"; tip: "Eject"
                            onClicked: Files.ejectDrive(card.modelData.device, card.modelData.disk)
                        }
                    }
                    MouseArea {
                        id: dma
                        anchors.fill: parent
                        z: -1
                        hoverEnabled: true
                        cursorShape: Qt.PointingHandCursor
                        onClicked: card.modelData.mount ? cp.pane.go(card.modelData.mount) : Files.mountDrive(card.modelData.device, "open")
                    }
                }
            }
        }
        Heading { text: "Phones and cameras"; visible: Files.phones.length > 0; Layout.topMargin: 8 }
        Flow {
            visible: Files.phones.length > 0
            Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
            spacing: 12
            Repeater {
                model: Files.phones
                delegate: Rectangle {
                    id: ph
                    required property var modelData
                    width: 300; height: 72; radius: 12
                    color: pma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
                    border.color: Theme.c.border
                    RowLayout {
                        anchors.fill: parent; anchors.margins: 14
                        spacing: 14
                        Icon { name: "phone"; size: 26; color: Theme.c.accent }
                        Text { Layout.fillWidth: true; text: ph.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideRight }
                    }
                    MouseArea { id: pma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onClicked: ph.modelData.path ? cp.pane.go(ph.modelData.path) : Files.mountPhone(ph.modelData.uri) }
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
