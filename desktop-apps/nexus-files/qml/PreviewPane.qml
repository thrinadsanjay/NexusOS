import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Details of the selected item: a large preview (picture, video frame, PDF page or text) and facts.
Rectangle {
    id: pp
    property Item pane
    readonly property var fm: pane ? pane.model : null
    readonly property var paths: fm ? fm.selectedPaths : []
    readonly property string target: paths.length === 1 ? paths[0] : (paths.length === 0 && pane && pane.isFolder ? pane.path : "")
    property var info: ({})
    property string text: ""
    property string folderSize: ""
    color: Theme.c.chrome
    onTargetChanged: refresh.restart()
    Timer { id: refresh; interval: 120; onTriggered: pp.load() }
    function load() {
        info = target ? Files.info(target) : ({})
        text = info.text ? Files.textPreview(target) : ""
        folderSize = ""
    }
    Connections {
        target: Files
        function onFolderSize(path, text) { if (path === pp.target) pp.folderSize = text }
    }
    Rectangle { width: 1; height: parent.height; color: Theme.c.border }

    ColumnLayout {
        anchors.fill: parent; anchors.margins: 18
        spacing: 12
        visible: pp.info.name !== undefined
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: pp.text ? 0 : Math.min(220, width * 0.75)
            visible: !pp.text
            radius: 10
            color: Theme.c.surface
            FileIcon {
                anchors.centerIn: parent
                size: Math.min(parent.width, parent.height) - 24
                icon: pp.info.icon || ""; generic: pp.info.genericIcon || ""; name: pp.info.name || ""; path: pp.info.path || ""; mime: pp.info.mime || ""; thumb: !!pp.info.thumb
            }
        }
        Rectangle {
            visible: pp.text !== ""
            Layout.fillWidth: true; Layout.preferredHeight: 260
            radius: 10
            color: Theme.c.field
            border.color: Theme.c.border
            clip: true
            B.ScrollView {
                anchors.fill: parent; anchors.margins: 10
                Text {
                    text: pp.text
                    color: Theme.c.textSecondary
                    font.family: "monospace"; font.pixelSize: 11
                    textFormat: Text.PlainText
                }
            }
        }
        Text { Layout.fillWidth: true; text: pp.info.name || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold; wrapMode: Text.WrapAnywhere; maximumLineCount: 3; elide: Text.ElideRight }
        Text { Layout.fillWidth: true; text: pp.info.kind || ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
        GridLayout {
            Layout.fillWidth: true
            columns: 2; columnSpacing: 12; rowSpacing: 8
            Fact { label: "Size"; value: pp.info.isDir ? (pp.folderSize || "") : (pp.info.sizeText || "") }
            Fact { label: "Contains"; value: pp.info.isDir && pp.info.children >= 0 ? pp.info.children + " items" : "" }
            Fact { label: "Modified"; value: pp.info.modified || "" }
            Fact { label: "Created"; value: pp.info.created || "" }
            Fact { label: "Link to"; value: pp.info.target || "" }
            Fact { label: "Free"; value: pp.info.isDir ? pp.info.free || "" : "" }
        }
        Button2 {
            visible: !!pp.info.isDir && pp.folderSize === ""
            text: "Calculate size"; flat: true
            onClicked: { pp.folderSize = "Calculating…"; Files.measure(pp.target) }
        }
        Item { Layout.fillHeight: true }
    }
    Text {
        anchors.centerIn: parent
        visible: pp.info.name === undefined
        text: pp.paths.length > 1 ? pp.paths.length + " items selected" + (pp.fm.selectionSize ? "\n" + pp.fm.selectionSize : "") : "Select a file to see its details"
        horizontalAlignment: Text.AlignHCenter
        color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
    }
    component Fact: Item {
        property string label
        property string value
        visible: value !== ""
        Layout.columnSpan: 2
        Layout.fillWidth: true
        implicitHeight: col.implicitHeight
        Column {
            id: col
            width: parent.width
            spacing: 2
            Text { text: parent.parent.label; color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
            Text { width: parent.width; text: parent.parent.value; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; wrapMode: Text.WrapAnywhere }
        }
    }
}
