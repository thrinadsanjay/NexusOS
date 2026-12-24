import QtQuick

// A site's icon, or its first letter on a tinted square while there is none.
Item {
    id: fav
    property url source
    property string title: ""
    property string url: ""
    property int size: 16
    implicitWidth: size; implicitHeight: size
    readonly property string letter: {
        const t = (title || url.replace(/^\w+:\/\/(www\.)?/, "")).trim()
        return t.length ? t[0].toUpperCase() : "•"
    }
    readonly property var tints: ["#31C6BD", "#3A9BEA", "#F2A65A", "#8A6FD1", "#3DBE7A", "#D96BB0"]
    Rectangle {
        anchors.fill: parent
        radius: Math.round(fav.size / 4)
        visible: img.status !== Image.Ready
        color: Qt.rgba(0.5, 0.5, 0.5, 0.18)
        Text {
            anchors.centerIn: parent
            text: fav.letter
            color: fav.tints[(fav.letter.charCodeAt(0) || 0) % fav.tints.length]
            font.family: Theme.fontFamily; font.pixelSize: Math.round(fav.size * 0.62); font.weight: Font.Bold
        }
    }
    Image { id: img; anchors.fill: parent; source: fav.source; sourceSize: Qt.size(fav.size * 2, fav.size * 2); smooth: true; asynchronous: true }
}
