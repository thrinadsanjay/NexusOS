import QtQuick

// Library card: thumbnail with duration badge and resume bar, title and a detail line.
Item {
    id: card
    property var item: ({})
    property string detail: ""
    property int cardWidth: 250
    property bool square: false
    signal play()
    signal remove()
    width: cardWidth
    height: thumb.height + 52
    readonly property string fallbackIcon: item.kind === "audio" ? "music" : "film"

    Rectangle {
        id: thumb
        width: parent.width
        height: card.square ? width : Math.round(width * 9 / 16)
        radius: 12
        clip: true
        color: Theme.c.surfaceElevated
        border.color: hover.containsMouse ? Theme.c.accent : Theme.c.border
        Icon { anchors.centerIn: parent; name: card.fallbackIcon; size: 34; color: Theme.c.textSecondary; visible: img.status !== Image.Ready }
        Image {
            id: img
            anchors.fill: parent; anchors.margins: 1
            source: card.item.thumb || ""
            fillMode: Image.PreserveAspectCrop
            asynchronous: true
            sourceSize.width: 500
        }
        Rectangle {
            visible: (card.item.length || "") !== ""
            anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 8; anchors.bottomMargin: 10
            width: dur.implicitWidth + 12; height: 20; radius: 6
            color: Qt.rgba(0, 0, 0, 0.7)
            Text { id: dur; anchors.centerIn: parent; text: card.item.length || ""; color: "#FFFFFF"; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold }
        }
        Rectangle {
            visible: (card.item.fraction || 0) > 0
            anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: 1
            width: (parent.width - 2) * (card.item.fraction || 0); height: 4
            color: Theme.c.accent
        }
        Rectangle { // play hint
            anchors.centerIn: parent
            visible: hover.containsMouse
            width: 46; height: 46; radius: 23
            color: Qt.rgba(0, 0, 0, 0.55)
            Icon { anchors.centerIn: parent; anchors.horizontalCenterOffset: 2; name: "play"; size: 20; color: "#FFFFFF" }
        }
    }
    Text {
        anchors.top: thumb.bottom; anchors.topMargin: 8
        width: parent.width
        text: card.item.title || ""
        elide: Text.ElideRight
        color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 14; font.weight: Font.DemiBold
    }
    Text {
        anchors.top: thumb.bottom; anchors.topMargin: 28
        width: parent.width
        text: card.detail
        elide: Text.ElideRight
        color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
    }
    MouseArea { id: hover; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; acceptedButtons: Qt.LeftButton | Qt.MiddleButton; onClicked: card.play() }
    Accessible.role: Accessible.Button
    Accessible.name: item.title || ""
}
