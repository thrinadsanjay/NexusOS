import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

Item {
    id: page
    property var controller
    property var confirm
    property string intent: ""
    readonly property var d: controller ? controller.data : ({})
    readonly property var tabIds: ["activity", "system", "apps", "services", "gateway"]
    readonly property var smokeStates: ["system", "apps", "services"]
    function applySmokeState(name) { tabs.currentIndex = Math.max(0, tabIds.indexOf(name)) }
    Component.onCompleted: {
        const i = tabIds.indexOf(intent.split(":")[0])
        if (i > 0) tabs.currentIndex = i
        if (intent.startsWith("apps:")) appId = intent.slice(5)
        if (intent.startsWith("services:")) unit = intent.slice(9)
    }

    // the current choice of every tab (sources come from the controller and change with installs)
    property int lines: 500
    property string level: "warning"
    property bool thisBoot: true
    property string appId: ""
    property string appService: ""
    property string unit: ""
    property string gatewayKind: "error"
    property bool live: false
    readonly property var apps: d.apps || []
    readonly property var units: d.services || []
    onAppsChanged: if (!apps.some(a => a.id === appId)) { appId = apps.length ? apps[0].id : ""; appService = "" }
    onUnitsChanged: if (!units.some(u => u.unit === unit)) unit = units.length ? units[0].unit : ""
    onAppIdChanged: { appService = ""; if (tabs.currentIndex === 2) reload() }
    onAppServiceChanged: if (tabs.currentIndex === 2) reload()
    onUnitChanged: if (tabs.currentIndex === 3) reload()
    onLevelChanged: if (tabs.currentIndex === 1) reload()
    onThisBootChanged: if (tabs.currentIndex === 1) reload()
    onGatewayKindChanged: if (tabs.currentIndex === 4) reload()
    onLinesChanged: reload()

    function keyFor(index) { return ["", "system", "app:" + appId, "unit:" + unit, "gateway:" + gatewayKind][index] }
    function reload() {
        if (!controller) return
        switch (tabs.currentIndex) {
        case 1: controller.loadSystem(level, lines, thisBoot); break
        case 2: if (appId) controller.loadApp(appId, appService, lines); break
        case 3: if (unit) controller.loadService(unit, lines); break
        case 4: controller.loadGateway(gatewayKind, lines); break
        }
    }
    Timer { interval: 5000; repeat: true; running: page.live && tabs.currentIndex > 0 && tabs.currentIndex < 4; onTriggered: page.reload() }

    function filtered(text, q) {
        if (!q) return text
        const lq = q.toLowerCase()
        return text.split("\n").filter(l => l.toLowerCase().indexOf(lq) >= 0).join("\n")
    }
    function ago(ts) {
        if (!ts) return ""
        const s = Math.max(0, Math.round(Date.now() / 1000 - ts))
        return s < 5 ? "just now" : s < 60 ? s + " s ago" : Math.round(s / 60) + " min ago"
    }
    property int tick: 0
    Timer { interval: 10000; repeat: true; running: true; onTriggered: page.tick++ }

    // segmented choice (level, access/error)
    component Segments: Row {
        property var options: []   // [[id, label]]
        property string value: ""
        signal picked(string id)
        spacing: 0
        Repeater {
            model: parent.options
            Rectangle {
                required property var modelData
                required property int index
                readonly property bool on: parent.value === modelData[0]
                width: segText.implicitWidth + 24; height: Theme.controlHeight
                radius: Theme.radiusSmall
                color: on ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.16) : segHover.hovered ? Theme.c.surfaceElevated : Theme.c.background
                border.color: on ? Theme.c.accent : Theme.c.border
                Text { id: segText; anchors.centerIn: parent; text: parent.modelData[1]; color: parent.on ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; font.weight: parent.on ? Font.DemiBold : Font.Normal }
                HoverHandler { id: segHover; cursorShape: Qt.PointingHandCursor }
                TapHandler { onTapped: parent.parent.picked(parent.modelData[0]) }
            }
        }
    }

    // toolbar + log text + footer; tab-specific controls go in front of the search field
    component LogPane: ColumnLayout {
        id: pane
        default property alias extras: extraRow.data
        property string key: ""
        property string emptyText: ""
        readonly property var entry: (page.d.texts || {})[key] || null
        readonly property string shown: entry ? page.filtered(entry.text, search.text) : ""
        spacing: Theme.s2
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            RowLayout { id: extraRow; spacing: Theme.s2 }
            NxTextField { id: search; Layout.fillWidth: true; placeholderText: "Search these lines" }
            ComboBox {
                model: ["200 lines", "500 lines", "1000 lines", "5000 lines"]
                currentIndex: [200, 500, 1000, 5000].indexOf(page.lines)
                onActivated: i => page.lines = [200, 500, 1000, 5000][i]
                Layout.preferredWidth: 130
            }
            NxButton {
                visible: tabs.currentIndex < 4
                text: page.live ? "Live" : "Live off"
                iconName: page.live ? "activity" : "stop"
                variant: page.live ? "primary" : "ghost"
                onClicked: page.live = !page.live
                ToolTip.visible: hovered; ToolTip.text: "Refresh every 5 seconds"
            }
            NxButton { text: "Refresh"; iconName: "refresh"; enabled: !!pane.key; onClicked: page.reload() }
        }
        NxLogView {
            Layout.fillWidth: true
            Layout.fillHeight: true
            follow: true
            text: pane.shown
            NxEmptyState { anchors.centerIn: parent; visible: !pane.key && pane.emptyText !== ""; title: pane.emptyText }
            NxLoading { anchors.centerIn: parent; visible: !pane.entry && !!pane.key && page.d.loading === pane.key }
        }
        Text {
            text: !pane.entry ? "" : (pane.entry.error ? "Could not read the log" : (pane.shown ? pane.shown.split("\n").length : 0) + " lines" + (search.text ? " match" : ""))
                + "  ·  updated " + (page.tick, page.ago(pane.entry ? pane.entry.at : 0))
            visible: !!pane.entry
            color: pane.entry && pane.entry.error ? Theme.c.negative : Theme.c.textSecondary
            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
        }
    }

    // list of log sources (applications, services)
    component SourceList: ListView {
        property string current: ""
        signal chosen(string id)
        Layout.preferredWidth: 270
        Layout.fillHeight: true
        clip: true
        spacing: 2
        delegate: ItemDelegate {
            id: src
            required property var modelData
            readonly property bool on: ListView.view.current === modelData.id
            width: ListView.view.width
            height: 50
            padding: 0
            onClicked: ListView.view.chosen(modelData.id)
            contentItem: RowLayout {
                spacing: Theme.s3
                Rectangle {
                    Layout.leftMargin: Theme.s3
                    width: 8; height: 8; radius: 4
                    color: src.modelData.state === "running" || src.modelData.state === "active" ? Theme.c.positive
                         : src.modelData.state === "failed" ? Theme.c.negative : Theme.c.border
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    Text { text: src.modelData.title; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: src.on ? Font.DemiBold : Font.Normal; elide: Text.ElideRight; Layout.fillWidth: true }
                    Text { text: src.modelData.subtitle; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                }
            }
            background: Rectangle {
                radius: Theme.radiusSmall
                color: src.on ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.14) : src.hovered ? Theme.c.surfaceElevated : "transparent"
            }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s3
        NxPageHeader { title: "Logs" }
        NxErrorState { message: controller ? controller.error : ""; onRetry: controller.refresh() }
        NxTabBar {
            id: tabs
            objectName: "logTabs"
            Layout.fillWidth: true
            tabs: ["Activity", "System", "Applications", "Services", "Gateway"]
            onCurrentIndexChanged: if (currentIndex > 0 && !(page.d.texts || {})[page.keyFor(currentIndex)]) page.reload()
        }
        StackLayout {
            currentIndex: tabs.currentIndex
            Layout.fillWidth: true
            Layout.fillHeight: true

            // NexusOS operations (Command Center and the nexus CLI)
            ColumnLayout {
                spacing: Theme.s2
                NxTextField { Layout.fillWidth: true; placeholderText: "Filter by action, target or outcome"; onTextChanged: controller.filter(text) }
                NxTable {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    rows: d.items || []
                    emptyText: "No activity recorded yet"
                    columns: [{ title: "Time", width: 0.18, format: r => new Date(r.ts * 1000).toLocaleString(Qt.locale(), Locale.ShortFormat) }, { title: "User", role: "actor", width: 0.1 }, { title: "Action", role: "action", width: 0.2, mono: true }, { title: "Target", role: "target", width: 0.27 }, { title: "Outcome", role: "outcome", width: 0.1 }, { title: "Detail", role: "detail", width: 0.15 }]
                }
            }

            // the system journal
            LogPane {
                key: "system"
                Segments {
                    options: [["error", "Errors"], ["warning", "Warnings"], ["info", "Info"], ["all", "All"]]
                    value: page.level
                    onPicked: id => page.level = id
                }
                Segments {
                    options: [["boot", "This boot"], ["any", "Earlier too"]]
                    value: page.thisBoot ? "boot" : "any"
                    onPicked: id => page.thisBoot = id === "boot"
                }
            }

            // installed Nexus Applications (found anew on every refresh)
            RowLayout {
                spacing: Theme.s3
                SourceList {
                    objectName: "appSources"
                    current: page.appId
                    onChosen: id => page.appId = id
                    model: page.apps.map(a => ({ id: a.id, title: a.name, subtitle: page.cap(a.status === "exited" ? "stopped" : a.status) + (a.services.length ? " · " + a.services.length + (a.services.length === 1 ? " container" : " containers") : ""), state: a.status }))
                }
                LogPane {
                    key: page.appId ? "app:" + page.appId : ""
                    emptyText: "No Nexus Applications installed"
                    ComboBox {
                        readonly property var svc: (page.apps.find(a => a.id === page.appId) || { services: [] }).services
                        visible: svc.length > 1
                        model: ["All containers"].concat(svc)
                        currentIndex: Math.max(0, svc.indexOf(page.appService) + 1)
                        onActivated: i => page.appService = i === 0 ? "" : svc[i - 1]
                        Layout.preferredWidth: 180
                    }
                }
            }

            // system services present on this computer
            RowLayout {
                spacing: Theme.s3
                ColumnLayout {
                    Layout.preferredWidth: 270
                    Layout.maximumWidth: 270
                    Layout.fillHeight: true
                    spacing: Theme.s2
                    SourceList {
                        objectName: "serviceSources"
                        Layout.fillWidth: true
                        current: page.unit
                        onChosen: id => page.unit = id
                        model: page.units.map(u => ({ id: u.unit, title: u.unit.replace(/\.service$/, ""), subtitle: u.description, state: u.active }))
                    }
                    CheckBox { text: "Show all services"; checked: !!d.show_all; onToggled: controller.setShowAll(checked) }
                }
                LogPane { key: page.unit ? "unit:" + page.unit : ""; emptyText: "No services found" }
            }

            // NGINX through the admin helper
            LogPane {
                key: "gateway:" + page.gatewayKind
                Segments {
                    options: [["error", "Errors"], ["access", "Requests"]]
                    value: page.gatewayKind
                    onPicked: id => page.gatewayKind = id
                }
            }
        }
    }
    function cap(t) { return t ? t.charAt(0).toUpperCase() + t.slice(1) : "" }
}
