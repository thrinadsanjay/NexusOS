import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// CPU time and disk traffic per app since the date shown (counted while Nexus Tasks runs).
Item {
    id: page
    property Component actions: Component {
        Button2 { text: "Delete usage history"; iconName: "trash"; flat: true; onClicked: confirm.ask("Delete usage history?", "", "Delete", () => Tasks.clearHistory()) }
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        Label2 {
            Layout.fillWidth: true
            Layout.margins: 22; Layout.bottomMargin: 6
            text: "Since " + Tasks.historySince + ", counted while Nexus Tasks is open."
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 12; Layout.rightMargin: 12
            spacing: 0
            HeaderCell { Layout.fillWidth: true; text: "Name" }
            HeaderCell { Layout.preferredWidth: 260; text: "CPU time" }
            HeaderCell { Layout.preferredWidth: 120; alignRight: true; text: "Disk" }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }
        ListView {
            id: list
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            model: Tasks.appHistory
            B.ScrollBar.vertical: B.ScrollBar {}
            delegate: TableRow {
                id: r
                required property string name
                required property string icon
                required property string cpuText
                required property string diskText
                required property real share
                width: list.width
                Image { Layout.preferredWidth: 20; Layout.preferredHeight: 20; sourceSize: Qt.size(40, 40); source: "image://appicon/" + encodeURIComponent(r.icon + "|" + r.name); asynchronous: true }
                CellText { Layout.fillWidth: true; text: r.name }
                Item {
                    Layout.preferredWidth: 248; Layout.fillHeight: true
                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 150; height: 6; radius: 3; color: Theme.c.surfaceElevated
                        Rectangle { width: parent.width * r.share; height: parent.height; radius: 3; color: Theme.c.accent } }
                    CellText { anchors.verticalCenter: parent.verticalCenter; x: 162; text: r.cpuText }
                }
                CellText { Layout.preferredWidth: 108; horizontalAlignment: Text.AlignRight; text: r.diskText }
            }
            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                text: "No app usage yet"
                color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
            }
        }
    }
}
