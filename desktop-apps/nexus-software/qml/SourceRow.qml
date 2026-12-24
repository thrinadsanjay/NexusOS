import QtQuick
import QtQuick.Layouts
import NexusSoftware

Rectangle {
    id: row
    property var source: ({})
    property bool selected: false
    readonly property bool off: source.enabled === false
    signal picked()
    implicitHeight: col.implicitHeight + 24
    radius: Theme.radius
    color: selected ? Theme.c.backgroundSecondary : Theme.c.surface
    border.color: selected ? Theme.c.accent : Theme.c.border
    opacity: off ? 0.55 : 1
    RowLayout {
        anchors.fill: parent; anchors.margins: 12; anchors.leftMargin: 14; spacing: 12
        Rectangle {
            implicitWidth: 18; implicitHeight: 18; radius: 9; color: "transparent"
            border.width: 2; border.color: row.selected ? Theme.c.accent : Theme.c.border
            Layout.alignment: Qt.AlignTop; Layout.topMargin: 2
            Rectangle { anchors.centerIn: parent; width: 9; height: 9; radius: 5; color: Theme.c.accent; visible: row.selected }
        }
        ColumnLayout {
            id: col
            Layout.fillWidth: true; spacing: 6
            RowLayout {
                spacing: 8
                Text { text: row.source.title || ""; color: Theme.c.text; font.weight: Font.DemiBold; font.pixelSize: 14 }
                Chip { text: Theme.sourceName(row.source.kind, row.source.origin) + (row.source.kind === "apt" ? " · " + (row.source.origin || "Ubuntu") : ""); tint: Theme.sourceColor(row.source.kind) }
                Chip { visible: !!row.source.installedVersion; text: "Installed"; tint: Theme.c.positive }
            }
            Flow {
                Layout.fillWidth: true; spacing: 12
                Text { visible: !!row.source.version; text: "Version <b>" + (row.source.version || "") + "</b>"; textFormat: Text.StyledText; color: Theme.c.textSecondary; font.pixelSize: 13 }
                Text { visible: !!row.source.size; text: row.source.size || ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
                Chip { visible: !!row.source.sandbox; text: row.source.sandbox || ""; tint: row.source.sandboxRisk === "warn" ? Theme.c.warning : Theme.c.positive }
                Text { visible: !!row.source.updates; text: row.source.updates || ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
                Text { visible: !row.source.details; text: "Checking…"; color: Theme.c.textTertiary; font.pixelSize: 13 }
                Text { visible: !!row.source.error; text: row.source.error || ""; color: Theme.c.warning; font.pixelSize: 12; width: parent.width; wrapMode: Text.WordWrap }
            }
            Text {
                visible: row.off
                text: "Turned off · Sources → " + (row.source.kind === "snap" ? "Snap Store" : "Flathub")
                color: Theme.c.textSecondary; font.pixelSize: 12
            }
        }
    }
    MouseArea { anchors.fill: parent; cursorShape: row.off ? Qt.ArrowCursor : Qt.PointingHandCursor; onClicked: if (!row.off) row.picked() }
    Accessible.role: Accessible.RadioButton
    Accessible.checked: selected
    Accessible.name: (source.title || "") + " " + (source.version || "")
}
