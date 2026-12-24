import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusSoftware.Backend

// Progress of the running install/remove (and its result until dismissed).
Rectangle {
    id: bar
    readonly property var job: Software.job
    visible: !!job.title
    height: 58; radius: 14
    color: Theme.c.popup
    border.color: job.running ? Theme.c.border : (job.ok ? Theme.c.positive : Theme.c.negative)
    z: 20
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 18; anchors.rightMargin: 12; spacing: 14
        Icon { name: bar.job.running ? "download" : (bar.job.ok ? "check" : "warn"); size: 20; color: bar.job.running ? Theme.c.accent : (bar.job.ok ? Theme.c.positive : Theme.c.negative) }
        ColumnLayout {
            Layout.fillWidth: true; spacing: 5
            RowLayout {
                Layout.fillWidth: true
                Text { text: bar.job.title || ""; color: Theme.c.text; font.weight: Font.DemiBold; font.pixelSize: 14 }
                Text { Layout.fillWidth: true; text: bar.job.message || ""; color: Theme.c.textSecondary; font.pixelSize: 12; elide: Text.ElideRight; leftPadding: 8 }
            }
            Rectangle {
                visible: bar.job.running
                Layout.fillWidth: true; height: 4; radius: 2; color: Theme.c.border
                Rectangle { width: parent.width * Math.max(0.02, (bar.job.percent || 0) / 100); height: parent.height; radius: 2; color: Theme.c.accent
                    Behavior on width { NumberAnimation { duration: 200 } } }
            }
        }
        Button2 { visible: bar.job.running; text: "Cancel"; implicitHeight: 30; onClicked: Software.cancelJob() }
        IconButton { visible: !bar.job.running; iconName: "close"; tip: "Dismiss"; onClicked: Software.dismissJob() }
    }
}
