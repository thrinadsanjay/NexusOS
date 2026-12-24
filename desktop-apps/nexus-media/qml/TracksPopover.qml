import QtQuick
import NexusMedia

// Subtitle and audio tracks, subtitle delay, size and background.
Popover {
    id: pop
    property string tab: "sub"
    signal loadSubtitle()
    width: 380
    readonly property var subs: Player.tracks.filter(t => t.type === "sub")
    readonly property var audios: Player.tracks.filter(t => t.type === "audio")
    contentItem: Column {
        spacing: 6
        Row {
            spacing: 8; bottomPadding: 4
            Repeater {
                model: [{ id: "sub", label: "Subtitles", icon: "cc" }, { id: "audio", label: "Audio", icon: "audio" }]
                delegate: Rectangle {
                    required property var modelData
                    readonly property bool on: pop.tab === modelData.id
                    width: lbl.implicitWidth + 40; height: 30; radius: 15
                    color: on ? Theme.c.backgroundSecondary : "transparent"
                    border.color: on ? Theme.c.accent : Theme.c.border
                    Row {
                        anchors.centerIn: parent; spacing: 6
                        Icon { name: modelData.icon; size: 14; color: on ? Theme.c.text : Theme.c.textSecondary; anchors.verticalCenter: parent.verticalCenter }
                        Text { id: lbl; text: modelData.label; color: on ? Theme.c.text : Theme.c.textSecondary; font.pixelSize: 13; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
                    }
                    MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: pop.tab = modelData.id }
                }
            }
        }
        // subtitles
        Column {
            visible: pop.tab === "sub"
            width: parent.width; spacing: 2
            MenuRow { width: parent.width; label: "Off"; selected: !pop.subs.some(t => t.selected); onClicked: Player.setTrack("sub", 0) }
            Repeater {
                model: pop.subs
                delegate: MenuRow {
                    required property var modelData
                    width: parent.width
                    label: modelData.label + (modelData.forced ? " (forced)" : "")
                    detail: modelData.detail
                    selected: modelData.selected
                    onClicked: Player.setTrack("sub", modelData.id)
                }
            }
            MenuRow { width: parent.width; label: "Load from file…"; iconName: "folder"; onClicked: pop.loadSubtitle() }
            Rectangle { width: parent.width; height: 1; color: Theme.c.border }
            Item {
                width: parent.width; height: 40
                Text { text: "Delay"; color: Theme.c.text; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter; x: 10 }
                Row {
                    anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter; spacing: 6
                    Button2 { text: "−"; implicitWidth: 34; implicitHeight: 28; onClicked: Player.changeSubDelay(-0.1) }
                    Text { width: 70; horizontalAlignment: Text.AlignHCenter; text: (Player.subDelay > 0 ? "+" : "") + Player.subDelay.toFixed(1) + " s"; color: Theme.c.text; font.family: Theme.monoFamily; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
                    Button2 { text: "+"; implicitWidth: 34; implicitHeight: 28; onClicked: Player.changeSubDelay(0.1) }
                }
            }
            Item {
                width: parent.width; height: 40
                Text { text: "Size"; color: Theme.c.text; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter; x: 10 }
                Segmented {
                    anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                    model: [{ label: "S", value: 0.8 }, { label: "M", value: 1.0 }, { label: "L", value: 1.25 }, { label: "XL", value: 1.6 }]
                    value: Player.subScale
                    onPicked: v => Player.setSubScale(v)
                }
            }
            Item {
                width: parent.width; height: 40
                Text { text: "Background"; color: Theme.c.text; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter; x: 10 }
                Segmented {
                    anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
                    model: [{ label: "None", value: "none" }, { label: "Box", value: "box" }, { label: "Outline", value: "outline" }]
                    value: Player.subStyle
                    onPicked: v => Player.setSubStyle(v)
                }
            }
        }
        // audio
        Column {
            visible: pop.tab === "audio"
            width: parent.width; spacing: 2
            Text { visible: pop.audios.length === 0; text: "No audio"; color: Theme.c.textSecondary; font.pixelSize: 13; padding: 10 }
            Repeater {
                model: pop.audios
                delegate: MenuRow {
                    required property var modelData
                    width: parent.width
                    label: modelData.label
                    detail: modelData.detail
                    selected: modelData.selected
                    onClicked: Player.setTrack("audio", modelData.id)
                }
            }
        }
    }
}
