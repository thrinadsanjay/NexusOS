import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

// "Up next": the play queue with resume progress, shuffle and repeat.
Rectangle {
    id: panel
    signal closeRequested()
    signal openRequested()
    color: Qt.rgba(0.043, 0.09, 0.106, 0.96)
    Rectangle { width: 1; height: parent.height; color: Theme.c.border }
    Item {
        id: head
        x: 18; y: 16; width: parent.width - 30; height: 38
        Row {
            anchors.verticalCenter: parent.verticalCenter; spacing: 8
            Text { text: "Up next"; color: Theme.osd; font.pixelSize: 16; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
            Text { text: Player.queue.length + (Player.queue.length === 1 ? " item" : " items") + (Player.queueLength ? " · " + Player.queueLength : ""); color: Theme.osdDim; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
        }
        Row {
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            IconButton { osd: true; iconName: "shuffle"; active: Player.shuffle; tip: "Shuffle"; onClicked: Player.setShuffle(!Player.shuffle) }
            IconButton { osd: true; iconName: Player.repeat === "one" ? "repeatOne" : "repeat"; active: Player.repeat !== "off"; tip: "Repeat: " + ({ off: "off", all: "queue", one: "this item" })[Player.repeat]; onClicked: Player.cycleRepeat() }
            IconButton { osd: true; iconName: "close"; tip: "Close"; onClicked: panel.closeRequested() }
        }
    }
    ListView {
        id: list
        anchors.top: head.bottom; anchors.topMargin: 10
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: foot.top
        anchors.leftMargin: 12; anchors.rightMargin: 12
        clip: true
        spacing: 4
        model: Player.queue
        B.ScrollBar.vertical: B.ScrollBar { policy: B.ScrollBar.AsNeeded }
        delegate: Rectangle {
            id: row
            required property var modelData
            width: list.width; height: 58; radius: 10
            color: modelData.playing ? Theme.c.backgroundSecondary : (ma.containsMouse ? Qt.rgba(1, 1, 1, 0.05) : "transparent")
            Rectangle {
                id: th
                x: 8; anchors.verticalCenter: parent.verticalCenter
                width: 72; height: 42; radius: 6; clip: true
                color: "#1B3036"
                Icon { anchors.centerIn: parent; name: row.modelData.kind === "audio" ? "music" : "film"; size: 18; color: Theme.osdDim; visible: thImg.status !== Image.Ready }
                Image { id: thImg; anchors.fill: parent; source: row.modelData.thumb || ""; fillMode: Image.PreserveAspectCrop; asynchronous: true; sourceSize.width: 160 }
                Rectangle { anchors.left: parent.left; anchors.bottom: parent.bottom; height: 3; width: parent.width * (row.modelData.fraction || 0); color: Theme.c.accent }
                Rectangle { visible: row.modelData.playing; anchors.fill: parent; color: Qt.rgba(0, 0, 0, 0.45) }
                Icon { visible: row.modelData.playing; anchors.centerIn: parent; name: Player.paused ? "pause" : "play"; size: 16; color: Theme.c.accent }
            }
            Column {
                anchors.left: th.right; anchors.leftMargin: 10
                anchors.right: tools.left; anchors.rightMargin: 4
                anchors.verticalCenter: parent.verticalCenter
                Text { width: parent.width; text: row.modelData.title; elide: Text.ElideRight; color: Theme.osd; font.pixelSize: 13; font.weight: Font.DemiBold }
                Text { width: parent.width; text: [row.modelData.artist, row.modelData.length, row.modelData.playing ? "playing" : ""].filter(x => x).join(" · "); elide: Text.ElideRight; color: Theme.osdDim; font.pixelSize: 12 }
            }
            MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onDoubleClicked: Player.playIndex(row.modelData.index); onClicked: if (!row.modelData.playing) Player.playIndex(row.modelData.index) }
            Row {
                id: tools
                anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                visible: ma.containsMouse || upB.hovered || downB.hovered || rmB.hovered
                IconButton { id: upB; osd: true; implicitWidth: 26; iconSize: 15; iconName: "up"; tip: "Move up"; enabled: row.modelData.index > 0; onClicked: Player.moveInQueue(row.modelData.index, row.modelData.index - 1) }
                IconButton { id: downB; osd: true; implicitWidth: 26; iconSize: 15; iconName: "down"; tip: "Move down"; enabled: row.modelData.index < Player.queue.length - 1; onClicked: Player.moveInQueue(row.modelData.index, row.modelData.index + 1) }
                IconButton { id: rmB; osd: true; implicitWidth: 26; iconSize: 15; iconName: "close"; tip: "Remove"; onClicked: Player.removeFromQueue(row.modelData.index) }
            }
        }
    }
    Rectangle {
        id: foot
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 14
        height: 52; radius: 12
        color: "transparent"
        border.color: Theme.c.border
        border.width: 1
        Row {
            anchors.centerIn: parent; spacing: 8
            Icon { name: "plus"; size: 16; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
            Text { text: "Drop files here or add more"; color: Theme.osdDim; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
        }
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: panel.openRequested() }
    }
}
