import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import NexusSoftware

ApplicationWindow {
    id: win
    width: 1280; height: 820
    minimumWidth: 900; minimumHeight: 600
    visible: true
    title: "Nexus Software"
    color: Theme.c.background
    font.family: Theme.fontFamily

    // discover | results | app | installed | nexus | updates | sources
    property string view: "discover"
    property string backView: "discover"

    function go(v) { if (v !== "app") Software.closeApp(); view = v }
    function openApp(key) { backView = view === "app" ? backView : view; Software.openApp(key); view = "app" }
    function install(card) {
        openApp(card.key)
        Software.requestInstall(card.key, card.sources[0])
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0
        Sidebar { Layout.fillHeight: true; Layout.preferredWidth: 240 }
        Item {
            Layout.fillWidth: true; Layout.fillHeight: true
            DiscoverPage { anchors.fill: parent; visible: win.view === "discover" }
            ResultsPage { anchors.fill: parent; visible: win.view === "results" }
            AppPage { anchors.fill: parent; visible: win.view === "app" }
            InstalledPage { anchors.fill: parent; visible: win.view === "installed" }
            NexusAppsPage { anchors.fill: parent; visible: win.view === "nexus" }
            UpdatesPage { anchors.fill: parent; visible: win.view === "updates" }
            SourcesPage { anchors.fill: parent; visible: win.view === "sources" }
            JobBar { anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 16 }
        }
    }

    PlanDialog { id: planDialog }
    PasswordDialog { id: passwordDialog }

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
        target: Software
        function onToast(kind, text) { toast.kind = kind; toast.text = text; toast.opacity = 1; toastTimer.restart() }
        function onAuthRequested(info) { passwordDialog.ask(info) }
    }
    Shortcut { sequence: "Ctrl+F"; onActivated: { win.go("discover"); Qt.callLater(function() { win.focusSearch() }) } }
    Shortcut { sequence: "Escape"; enabled: win.view === "app"; onActivated: win.go(win.backView) }
    signal focusSearch()
}
