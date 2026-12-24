import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware
import NexusUpdates.Backend

// The whole Nexus Updates interface. Main.qml shows it in its own window; the Command Center
// embeds it (embedded: true) under its own tabs and password box.
Item {
    id: upd
    objectName: "updatesView"
    property bool embedded: false
    property string view: "available"   // available | history | schedule | settings
    property string filter: ""          // "" or a source kind on the Available page
    property var openRows: ({})         // rows showing their changelog (kept while the list refreshes)
    function setOpen(key, on) { var o = Object.assign({}, openRows); if (on) o[key] = true; else delete o[key]; openRows = o }
    function go(v, f) { if (!v) return; view = v; filter = f || "" }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Sidebar { visible: !upd.embedded; Layout.fillHeight: true; Layout.preferredWidth: 240 }
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 0
            // embedded (Command Center): its tabs choose Updates or History; these pills the rest
            Row {
                visible: upd.embedded && upd.view !== "history"
                Layout.leftMargin: 40; Layout.topMargin: 16
                spacing: 8
                Repeater {
                    model: [["available", "Available"], ["schedule", "Schedule"], ["settings", "Settings"]]
                    Pill { required property var modelData; text: modelData[1]; on: upd.view === modelData[0]; onClicked: upd.go(modelData[0]) }
                }
            }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            AvailablePage { anchors.fill: parent; visible: upd.view === "available" }
            HistoryPage { anchors.fill: parent; visible: upd.view === "history" }
            SchedulePage { anchors.fill: parent; visible: upd.view === "schedule" }
            SettingsPage { anchors.fill: parent; visible: upd.view === "settings" }
            JobBar { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 16 }
        }
        }
    }

    PlanDialog { }
    PasswordDialog { id: passwordDialog }
    RestartDialog { id: restartDialog }
    function askRestart() { restartDialog.open() }

    Rectangle {
        id: toast
        property string kind: "info"
        property alias text: toastText.text
        visible: opacity > 0
        opacity: 0
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top; anchors.topMargin: 18
        width: toastText.implicitWidth + 40; height: 40; radius: 20
        color: Theme.c.popup
        border.color: kind === "error" ? Theme.c.negative : kind === "success" ? Theme.c.positive : Theme.c.border
        z: 50
        Text { id: toastText; anchors.centerIn: parent; color: Theme.c.text; font.pixelSize: Theme.fontBody }
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Timer { id: toastTimer; interval: 3800; onTriggered: toast.opacity = 0 }
    }
    Connections {
        target: Updates
        function onToast(kind, text) { if (upd.embedded) return; toast.kind = kind; toast.text = text; toast.opacity = 1; toastTimer.restart() }
        function onAuthRequested(info) { passwordDialog.ask(info) }
    }
    Shortcut { sequence: "F5"; enabled: upd.visible; onActivated: Updates.check() }
}
