import QtQuick
import NexusMedia

Column {
    id: tl
    property var tracks: []
    property bool showAlbum: false
    signal playAt(int index)
    Repeater {
        model: tl.tracks
        delegate: Rectangle {
            id: r
            required property var modelData
            required property int index
            width: tl.width; height: 44; radius: 8
            readonly property bool current: Player.path === modelData.path
            color: current ? Theme.c.backgroundSecondary : (ma.containsMouse ? Theme.c.surfaceElevated : "transparent")
            Text { x: 12; width: 28; text: r.current ? "▶" : (r.modelData.track || r.index + 1); color: r.current ? Theme.c.accent : Theme.c.textSecondary; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
            Column {
                x: 48; width: parent.width - 140; anchors.verticalCenter: parent.verticalCenter
                Text { width: parent.width; text: r.modelData.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14; font.weight: r.current ? Font.DemiBold : Font.Normal }
                Text { visible: tl.showAlbum; width: parent.width; text: [r.modelData.artist, r.modelData.album].filter(x => x).join(" · "); elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 12 }
            }
            Text { anchors.right: parent.right; anchors.rightMargin: 14; text: r.modelData.length; color: Theme.c.textSecondary; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
            MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: tl.playAt(r.index) }
        }
    }
}
