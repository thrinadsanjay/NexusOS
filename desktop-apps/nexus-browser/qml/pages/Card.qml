import QtQuick
import NexusBrowser

Rectangle {
    default property alias content: inner.data
    property string title: ""
    width: parent ? parent.width : 600
    height: inner.implicitHeight + (title ? 44 : 8)
    radius: 14
    color: Theme.c.surface
    border.color: Theme.c.border
    Text { visible: parent.title !== ""; x: 20; y: 16; text: parent.title.toUpperCase(); color: Theme.c.textSecondary; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1 }
    Column { id: inner; x: 20; y: parent.title ? 36 : 4; width: parent.width - 40 }
}
