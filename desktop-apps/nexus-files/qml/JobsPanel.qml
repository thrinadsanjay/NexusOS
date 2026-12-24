import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// Copying, moving, deleting, compressing and extracting in the background, with progress.
Column {
    id: jp
    spacing: 8
    width: 360
    Repeater {
        model: Files.jobs
        delegate: Rectangle {
            id: job
            required property var modelData
            width: jp.width
            height: col.implicitHeight + 24
            radius: 12
            color: Theme.c.popup
            border.color: modelData.state === "failed" ? Theme.c.negative : Theme.c.border
            ColumnLayout {
                id: col
                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 12
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Icon { name: job.modelData.state === "done" ? "check" : job.modelData.state === "failed" ? "warn" : job.modelData.kind === "delete" ? "trash" : job.modelData.kind === "compress" || job.modelData.kind === "extract" ? "archive" : "copy"
                           size: 16; color: job.modelData.state === "failed" ? Theme.c.negative : Theme.c.accent }
                    Text { Layout.fillWidth: true; text: job.modelData.title; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideMiddle }
                    IconButton {
                        implicitWidth: 26; implicitHeight: 26; iconSize: 14
                        iconName: "close"; tip: job.modelData.state === "running" ? "Cancel" : "Close"
                        onClicked: job.modelData.state === "running" ? Files.cancel(job.modelData.id) : Files.dismiss(job.modelData.id)
                    }
                }
                Rectangle {
                    visible: job.modelData.state === "running"
                    Layout.fillWidth: true; implicitHeight: 4; radius: 2
                    color: Theme.c.backgroundSecondary
                    Rectangle { width: parent.width * job.modelData.fraction; height: parent.height; radius: 2; color: Theme.c.accent }
                }
                Text {
                    visible: text !== ""
                    Layout.fillWidth: true
                    text: job.modelData.state === "cancelled" ? "Cancelled" : job.modelData.detail
                    color: job.modelData.state === "failed" ? Theme.c.negative : Theme.c.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                    wrapMode: Text.Wrap
                }
            }
        }
    }
}
