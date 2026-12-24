import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Network: saved and connected places (Windows shares, SFTP, WebDAV, FTP).
B.ScrollView {
    id: np
    property Item pane
    contentWidth: availableWidth
    clip: true
    ColumnLayout {
        width: np.availableWidth
        spacing: 14
        Item { implicitHeight: 6 }
        RowLayout {
            Layout.fillWidth: true; Layout.leftMargin: 24; Layout.rightMargin: 24
            Text { Layout.fillWidth: true; text: "Network locations"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
            Button2 { text: "Add network location"; iconName: "plus"; primary: true; onClicked: window.connectDialog.openFor("") }
        }
        Text {
            visible: Files.network.length === 0
            Layout.leftMargin: 24; Layout.fillWidth: true
            text: "Connect to a shared folder on another computer or a server, for example smb://nas/photos or sftp://me@server/home."
            color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; wrapMode: Text.Wrap
        }
        Repeater {
            model: Files.network
            delegate: Rectangle {
                id: nr
                required property var modelData
                Layout.fillWidth: true; Layout.leftMargin: 20; Layout.rightMargin: 20
                implicitHeight: 60; radius: 10
                color: nma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
                border.color: Theme.c.border
                MouseArea { id: nma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: nr.modelData.path ? np.pane.go(nr.modelData.path) : window.connectDialog.openFor(nr.modelData.uri) }
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 10
                    spacing: 14
                    Icon { name: "network"; size: 22; color: nr.modelData.path ? Theme.c.accent : Theme.c.textSecondary }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Text { text: nr.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.Medium }
                        Text { text: nr.modelData.uri + (nr.modelData.path ? " · connected" : ""); color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                    }
                    Button2 { visible: nr.modelData.path !== ""; text: "Disconnect"; flat: true; onClicked: Files.disconnect(nr.modelData.uri) }
                    IconButton { visible: nr.modelData.saved; iconName: "close"; tip: "Forget"; onClicked: Files.forgetNetwork(nr.modelData.uri) }
                }
            }
        }
        Item { implicitHeight: 20 }
    }
}
