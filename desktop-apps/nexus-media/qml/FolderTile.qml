import QtQuick
import NexusMedia

Rectangle {
    id: tile
    property var folder: ({})
    signal clicked()
    width: 250; height: 72; radius: 12
    color: ma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface
    border.color: Theme.c.border
    Rectangle {
        x: 14; anchors.verticalCenter: parent.verticalCenter
        width: 40; height: 40; radius: 10
        color: tile.folder.kind === "music" ? (Theme.dark ? "#3B2A12" : "#F6E7D2") : Theme.c.backgroundSecondary
        Icon { anchors.centerIn: parent; name: tile.folder.kind === "music" ? "music" : "film"; size: 19; color: tile.folder.kind === "music" ? "#F2A65A" : Theme.c.accent }
    }
    Column {
        x: 66; anchors.verticalCenter: parent.verticalCenter; width: parent.width - 80
        Text { width: parent.width; text: tile.folder.name; elide: Text.ElideMiddle; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
        Text {
            width: parent.width; elide: Text.ElideRight; color: tile.folder.exists ? Theme.c.textSecondary : Theme.c.warning; font.pixelSize: 12
            text: !tile.folder.exists ? "Not found" : [tile.folder.videos ? tile.folder.videos + " videos" : "", tile.folder.tracks ? tile.folder.tracks + " tracks" : "", tile.folder.bytes ? tile.size(tile.folder.bytes) : ""].filter(x => x).join(" · ") || "Empty"
        }
    }
    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tile.clicked() }
    function size(n) {
        const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0
        while (n >= 1000 && i < u.length - 1) { n /= 1000; i++ }
        return (i ? n.toFixed(n < 10 ? 1 : 0) : n) + " " + u[i]
    }
}
