import QtQuick
import NexusMedia

// Sidebar card for what is playing while browsing the library: title, mini controls.
Rectangle {
    id: chip
    signal clicked()
    visible: Player.path !== "" && !Player.idle
    height: visible ? 64 : 0
    radius: 12
    color: Theme.c.surface
    border.color: Theme.c.border
    Rectangle {
        anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: 1
        height: 3; radius: 2
        width: (parent.width - 2) * (Player.duration > 0 ? Player.position / Player.duration : 0)
        color: Theme.c.accent
    }
    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: chip.clicked() }
    Column {
        anchors.left: parent.left; anchors.leftMargin: 12
        anchors.right: btn.left; anchors.rightMargin: 6
        anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Text { width: parent.width; text: Player.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 13; font.weight: Font.DemiBold }
        Text { width: parent.width; text: Player.artist || (Player.positionText + " / " + Player.durationText); elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 11 }
    }
    IconButton { id: btn; anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter; iconName: Player.paused ? "play" : "pause"; tip: Player.paused ? "Play" : "Pause"; onClicked: Player.togglePause() }
}
