import QtQuick
import QtQuick.Layouts
import NexusSoftware

// A titled setting with a toggle (or any control placed as its child).
Item {
    id: r
    property string title: ""
    property string detail: ""
    property bool checked: false
    property bool showToggle: true
    property bool first: false
    default property alias extra: slot.data
    signal toggled(bool on)
    Layout.fillWidth: true
    implicitHeight: Math.max(62, txt.implicitHeight + 26)
    Rectangle { visible: !r.first; anchors.top: parent.top; width: parent.width; height: 1; color: Theme.c.border }
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 18; spacing: 14
        ColumnLayout {
            id: txt
            Layout.fillWidth: true; spacing: 2
            Text { Layout.fillWidth: true; text: r.title; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold; wrapMode: Text.WordWrap }
            Text { Layout.fillWidth: true; visible: text !== ""; text: r.detail; color: Theme.c.textSecondary; font.pixelSize: 12; wrapMode: Text.WordWrap }
        }
        Row { id: slot; spacing: 8 }
        Toggle { visible: r.showToggle; checked: r.checked; onToggled: function(on) { r.toggled(on) } }
    }
}
