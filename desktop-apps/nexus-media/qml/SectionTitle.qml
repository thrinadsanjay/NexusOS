import QtQuick
import NexusMedia

Item {
    property string text: ""
    property string action: ""
    signal actionClicked()
    width: parent ? parent.width : 400; height: 40
    Text { anchors.bottom: parent.bottom; anchors.bottomMargin: 4; text: parent.text; color: Theme.c.text; font.pixelSize: 17; font.weight: Font.DemiBold }
    Text {
        visible: parent.action !== ""
        anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.bottomMargin: 6
        text: parent.action; color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold
        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: parent.parent.actionClicked() }
    }
}
