import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import QtQuick.Window
import NexusSoftware
import NexusTasks.Backend

// Nexus Tasks: a navigation rail (Processes, Performance, App history, Startup apps, Users,
// Services) and the current page. The search box filters the process and service lists.
B.ApplicationWindow {
    id: window
    width: 1120; height: 740
    minimumWidth: 720; minimumHeight: 480
    visible: true
    title: "Nexus Tasks"
    color: Theme.c.background
    font.family: Theme.fontFamily

    property string page: "processes"
    property bool navWide: width > 900
    readonly property var pages: [
        { id: "processes", title: "Processes", icon: "apps" },
        { id: "performance", title: "Performance", icon: "pulse" },
        { id: "history", title: "App history", icon: "history" },
        { id: "startup", title: "Startup apps", icon: "rocket" },
        { id: "users", title: "Users", icon: "group" },
        { id: "services", title: "Services", icon: "gear" }
    ]
    onPageChanged: Tasks.setPage(page)

    function toast(kind, text) { toastBox.kind = kind; toastText.text = text; toastBox.opacity = 1; toastTimer.restart() }
    Connections { target: Tasks; function onToast(kind, text) { window.toast(kind, text) } }

    // ---------------------------------------------------------------- layout
    RowLayout {
        anchors.fill: parent
        spacing: 0

        Rectangle {
            id: rail
            Layout.fillHeight: true
            Layout.preferredWidth: window.navWide ? 208 : 60
            color: Theme.c.chrome
            Behavior on Layout.preferredWidth { NumberAnimation { duration: Theme.animationMs } }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: 8
                spacing: 2
                IconButton { iconName: "menu"; tip: window.navWide ? "Collapse" : "Expand"; onClicked: window.navWide = !window.navWide }
                Item { implicitHeight: 6 }
                Repeater {
                    model: window.pages
                    NavButton {
                        required property var modelData
                        required property int index
                        text: modelData.title; iconName: modelData.icon
                        current: window.page === modelData.id
                        shortcutHint: "Ctrl+" + (index + 1)
                        onClicked: window.page = modelData.id
                    }
                }
                Item { Layout.fillHeight: true }
                NavButton {
                    text: Tasks.speed === "paused" ? "Updates paused" : "Update speed"; iconName: "gauge"
                    onClicked: speedMenu.popup(this, width, 0)
                }
            }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // title bar: page name, search, page actions
            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 60
                color: Theme.c.background
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: 22; anchors.rightMargin: 14
                    spacing: 8
                    Text {
                        text: (window.pages.find(p => p.id === window.page) || {}).title || ""
                        color: Theme.c.text
                        font.pixelSize: Theme.fontTitle + 2; font.weight: Font.DemiBold
                        Layout.preferredWidth: 170
                    }
                    Item { Layout.fillWidth: true }
                    SearchField {
                        id: search
                        visible: window.page === "processes" || window.page === "services" || window.page === "startup"
                        Layout.preferredWidth: Math.min(380, window.width * 0.3)
                        placeholder: window.page === "processes" ? "Search by name or PID" : window.page === "services" ? "Search services" : "Search startup apps"
                        onEdited: (t) => Tasks.setQuery(t)
                    }
                    Item { Layout.fillWidth: true }
                    Loader { sourceComponent: stack.currentItem ? stack.currentItem.actions : null }
                }
            }
            Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }

            StackLayout {
                id: stack
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: window.pages.findIndex(p => p.id === window.page)
                readonly property Item currentItem: children[currentIndex] || null
                ProcessesPage { id: processesPage; query: search.text }
                PerformancePage { id: performancePage }
                HistoryPage { id: historyPage }
                StartupPage { id: startupPage; query: search.text }
                UsersPage { id: usersPage }
                ServicesPage { id: servicesPage; query: search.text }
            }
        }
    }

    Menu2 {
        id: speedMenu
        implicitWidth: 200
        MenuItem2 { text: "High"; checkable: true; checked: Tasks.speed === "high"; onTriggered: Tasks.setSpeed("high") }
        MenuItem2 { text: "Normal"; checkable: true; checked: Tasks.speed === "normal"; onTriggered: Tasks.setSpeed("normal") }
        MenuItem2 { text: "Low"; checkable: true; checked: Tasks.speed === "low"; onTriggered: Tasks.setSpeed("low") }
        MenuItem2 { text: "Paused"; checkable: true; checked: Tasks.speed === "paused"; onTriggered: Tasks.setSpeed("paused") }
        Sep {}
        MenuItem2 { text: "Refresh now"; iconName: "refresh"; shortcutText: "F5"; onTriggered: Tasks.refreshNow() }
    }

    RunDialog { id: runDialog }
    ConfirmDialog { id: confirm }

    // ---------------------------------------------------------------- keyboard
    component Key: Shortcut { context: Qt.WindowShortcut }
    Key { sequence: "Ctrl+1"; onActivated: window.page = "processes" }
    Key { sequence: "Ctrl+2"; onActivated: window.page = "performance" }
    Key { sequence: "Ctrl+3"; onActivated: window.page = "history" }
    Key { sequence: "Ctrl+4"; onActivated: window.page = "startup" }
    Key { sequence: "Ctrl+5"; onActivated: window.page = "users" }
    Key { sequence: "Ctrl+6"; onActivated: window.page = "services" }
    Key { sequences: [StandardKey.Find]; onActivated: { if (search.visible) search.forceActiveFocus() } }
    Key { sequences: [StandardKey.Refresh]; onActivated: Tasks.refreshNow() }
    Key { sequence: "Ctrl+R"; onActivated: runDialog.open() }
    Key { sequence: "Escape"; enabled: search.text !== ""; onActivated: { search.text = ""; Tasks.setQuery("") } }

    // ---------------------------------------------------------------- toast
    Rectangle {
        id: toastBox
        property string kind: "info"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 24
        width: Math.min(toastText.implicitWidth + 36, window.width - 80); height: 40
        radius: 10
        color: kind === "error" ? Theme.c.negative : Theme.c.popup
        border.color: Theme.c.border
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Text {
            id: toastText
            anchors.centerIn: parent
            width: Math.min(implicitWidth, window.width - 116); elide: Text.ElideRight
            color: toastBox.kind === "error" ? "#FFFFFF" : Theme.c.text
            font.pixelSize: Theme.fontBody
        }
        Timer { id: toastTimer; interval: 4000; onTriggered: toastBox.opacity = 0 }
    }

    // ---------------------------------------------------------------- rail button
    component NavButton: B.AbstractButton {
        id: nb
        property string iconName
        property bool current: false
        property string detail: ""
        property string shortcutHint: ""
        Layout.fillWidth: true
        implicitHeight: 40
        hoverEnabled: true
        B.ToolTip.visible: hovered && !window.navWide
        B.ToolTip.text: text
        B.ToolTip.delay: 400
        background: Rectangle {
            radius: 8
            color: nb.current ? Theme.c.backgroundSecondary : nb.hovered ? Theme.c.surfaceElevated : "transparent"
            Rectangle { visible: nb.current; width: 3; height: 18; radius: 2; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
        }
        contentItem: RowLayout {
            spacing: 12
            Item { implicitWidth: 4 }
            Icon { name: nb.iconName; size: 19; color: nb.current ? Theme.c.accent : Theme.c.textSecondary }
            Text {
                visible: window.navWide
                Layout.fillWidth: true
                text: nb.text
                color: Theme.c.text
                font.pixelSize: Theme.fontBody; font.weight: nb.current ? Font.DemiBold : Font.Normal
                elide: Text.ElideRight
            }
            Text { visible: window.navWide && nb.detail !== ""; text: nb.detail; color: Theme.c.textTertiary; font.pixelSize: Theme.fontSmall }
            Item { implicitWidth: 4 }
        }
    }

    // ---------------------------------------------------------------- smoke test states
    function applySmokeState(state) {
        const map = { processes: "processes", menu: "processes", performance: "performance", memory: "performance",
                      network: "performance", history: "history", startup: "startup", users: "users", services: "services",
                      run: "processes" }
        processesPage.closeMenus()
        page = map[state] || "processes"
        if (state === "menu") processesPage.smokeMenu()
        if (state === "memory") performancePage.select("memory")
        if (state === "network") performancePage.select("network")
        if (state === "performance") performancePage.select("cpu")
        if (state === "run") runDialog.open()
        if (state === "processes") processesPage.smokeExpand()
        if (state !== "run") runDialog.close()
    }
}
