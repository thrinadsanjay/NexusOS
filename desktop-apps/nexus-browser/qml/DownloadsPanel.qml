import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

Popover {
    id: panel
    property var window
    width: 440
    padding: 0
    contentItem: Column {
        padding: 16; spacing: 10
        Item {
            width: panel.width - 32; height: 26
            Text { text: "Downloads"; color: Theme.c.text; font.pixelSize: 16; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                text: "Show all"; color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { panel.close(); panel.window.openInternal("downloads") } }
            }
        }
        Text { visible: Browser.downloads.length === 0; text: "Nothing downloaded yet"; color: Theme.c.textSecondary; font.pixelSize: 13 }
        Repeater {
            model: Browser.downloads.slice(0, 6)
            delegate: DownloadRow { required property var modelData; d: modelData; width: panel.width - 32 }
        }
    }
}
