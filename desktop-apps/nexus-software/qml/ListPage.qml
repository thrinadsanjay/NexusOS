import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware

// Title + subtitle + a scrolling column for the list pages.
Item {
    id: lp
    property string title: ""
    property string subtitle: ""
    default property alias content: column.data
    property alias actions: actionRow.data
    Flickable {
        anchors.fill: parent
        contentHeight: column.implicitHeight + head.height + 72
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        RowLayout {
            id: head
            x: 28; y: 24; width: parent.width - 56
            ColumnLayout {
                Layout.fillWidth: true; spacing: 4
                Text { text: lp.title; color: Theme.c.text; font.pixelSize: Theme.fontDisplay; font.weight: Font.Bold }
                Text { text: lp.subtitle; visible: text !== ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
            }
            RowLayout { id: actionRow; spacing: 10 }
        }
        ColumnLayout {
            id: column
            x: 28; y: head.y + head.height + 20; width: parent.width - 56
            spacing: 8
        }
    }
}
