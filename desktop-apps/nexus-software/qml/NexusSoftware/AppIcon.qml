import QtQuick
import NexusSoftware.Backend

// The app's AppStream icon (cached PNG), else its theme icon, else a coloured letter tile.
Item {
    id: root
    property string source: ""
    property string iconName: ""
    property string name: ""
    property int size: 44
    implicitWidth: size
    implicitHeight: size
    readonly property bool hasImage: img.status === Image.Ready
    Image {
        id: img
        anchors.fill: parent
        sourceSize: Qt.size(root.size * 2, root.size * 2)
        fillMode: Image.PreserveAspectFit
        smooth: true
        asynchronous: true
        source: root.source !== "" ? root.source
              : (root.iconName !== "" && Software.hasIcon(root.iconName) ? "image://theme/" + root.iconName : "")
    }
    Rectangle {
        anchors.fill: parent
        visible: !root.hasImage
        radius: root.size * 0.24
        color: Qt.hsla((root.name.length * 47 % 360) / 360, 0.38, Theme.dark ? 0.32 : 0.55, 1)
        Text {
            anchors.centerIn: parent
            text: root.name.length ? root.name[0].toUpperCase() : "?"
            color: "white"
            font.family: Theme.fontFamily; font.pixelSize: root.size * 0.45; font.weight: Font.DemiBold
        }
    }
}
