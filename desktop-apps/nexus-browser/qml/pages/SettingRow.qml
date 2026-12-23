import QtQuick
import NexusBrowser

// Label + optional hint on the left, a control on the right.
Item {
    id: row
    property string label: ""
    property string hint: ""
    default property alias control: slot.data
    width: parent ? parent.width : 400
    height: Math.max(56, texts.implicitHeight + 24)
    Column {
        id: texts
        anchors.left: parent.left; anchors.right: slot.left; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter
        spacing: 3
        Text { width: parent.width; text: row.label; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold; wrapMode: Text.Wrap }
        Text { visible: row.hint !== ""; width: parent.width; text: row.hint; color: Theme.c.textSecondary; font.pixelSize: 13; wrapMode: Text.Wrap }
    }
    Item { id: slot; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; width: childrenRect.width; height: childrenRect.height }
    Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border; opacity: 0.6 }
}
