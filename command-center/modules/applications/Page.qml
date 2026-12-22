import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

Item {
    id: page
    objectName: "applicationsPage"
    property var controller
    property var confirm
    property string intent: ""
    readonly property var d: controller ? controller.data : ({})
    readonly property var app: d.selected || null
    readonly property var st: d.state || null
    // an operation on this app is running: lifecycle buttons wait for it
    readonly property bool opRunning: !!(d.op && d.op.running)
    readonly property bool opHere: !!(d.op && page.app && d.op.app === page.app.id)
    readonly property string liveState: opHere && d.op.running ? d.op.step : (st ? st.status : "")
    readonly property bool upish: !!st && ["running", "starting", "partial", "unhealthy", "restarting"].indexOf(st.status) >= 0
    function ago(ts) {
        if (!ts) return ""
        const s = Math.max(0, Math.round(Date.now() / 1000 - ts))
        return s < 10 ? "just now" : s < 60 ? s + " s ago" : s < 3600 ? Math.round(s / 60) + " min ago"
             : s < 86400 ? Math.round(s / 3600) + " h ago" : s < 86400 * 2 ? "yesterday" : s < 86400 * 30 ? Math.floor(s / 86400) + " days ago" : new Date(ts * 1000).toLocaleString(Qt.locale(), Locale.ShortFormat)
    }
    // access (deployment target): who may reach the app; ports themselves stay on 127.0.0.1
    property string accessMode: "local"
    property string accessHost: ""
    readonly property string accessKey: (app ? app.id : "") + "|" + JSON.stringify(d.access || null)
    onAccessKeyChanged: resetAccess()
    function resetAccess() {
        accessMode = d.access ? d.access.mode : "local"
        accessHost = d.access && d.access.hostname ? d.access.hostname : (app && app.gateway ? app.gateway.suggested_hostname : "")
        accessHttps = !(d.access && d.access.https === false)
    }
    property bool accessHttps: true   // private network only: the internet is always HTTPS
    readonly property string accessScheme: accessMode === "external" || accessHttps ? "https://" : "http://"
    readonly property bool accessChanged: !!d.access && (accessMode !== d.access.mode || (accessMode !== "local" && accessHost !== (d.access.hostname || ""))
        || (accessMode === "lan" && accessHttps !== (d.access.https !== false)))
    readonly property string accessSummary: accessMode === "local" ? "access: this computer only (127.0.0.1)"
        : accessMode === "lan" ? "access: private network via the Gateway at " + accessScheme + accessHost + (accessHttps ? "" : " (not encrypted)") + " (route pending your approval)"
        : "access: internet via the Gateway at https://" + accessHost + " (Let's Encrypt; route pending your approval)"
    function cap(t) { return t ? t.charAt(0).toUpperCase() + t.slice(1) : "" }
    property int tick: 0   // re-evaluates "x min ago"
    Timer { interval: 15000; running: true; repeat: true; onTriggered: page.tick++ }
    Component.onCompleted: {
        if (intent.startsWith("app:")) controller.select(intent.slice(4))
        else if (intent === "overview" && page.app) controller.deselect()
    }
    function bytes(n) {
        if (!n) return "0 MB"
        return n >= 1e9 ? (n / 1e9).toFixed(1) + " GB" : Math.round(n / 1e6) + " MB"
    }
    // a value with a thin bar under it (overview: CPU, memory); fraction < 0 hides the bar
    component UsageCell: ColumnLayout {
        property string label: ""
        property real fraction: -1
        spacing: 4
        Text { text: parent.label; color: parent.fraction < 0 ? Theme.c.textSecondary : Theme.c.text; font.family: Theme.fontFamily }
        Rectangle {
            visible: parent.fraction >= 0
            Layout.fillWidth: true; Layout.rightMargin: Theme.s3
            implicitHeight: 4; radius: 2; color: Theme.c.surfaceElevated
            Rectangle { width: parent.width * Math.min(1, Math.max(0.02, parent.parent.fraction)); height: parent.height; radius: 2; color: Theme.c.accent }
        }
    }
    readonly property var smokeStates: ["ollama"]   // screenshot of the model checkboxes
    function applySmokeState(name) { if (name) controller.select(name) }

    // model checkboxes (applications with a model API, e.g. Ollama)
    readonly property bool installed: !!(st && st.installed)
    property var picked: ({})
    readonly property string pickKey: (app ? app.id : "") + "|" + installed + "|" + JSON.stringify(d.models || [])
    onPickKeyChanged: resetPicks()
    function present(name) {
        const have = d.models || []
        return have.indexOf(name) >= 0 || (name.indexOf(":") < 0 && have.indexOf(name + ":latest") >= 0)
    }
    readonly property var modelRows: {
        if (!app || !app.models) return []
        const rows = app.models.choices.slice()
        const names = rows.map(c => c.name)
        // models downloaded some other way (nexus ai pull, the ollama command) can be removed too
        for (const n of (installed ? d.models || [] : []))
            if (names.indexOf(n) < 0 && names.indexOf(n.replace(/:latest$/, "")) < 0)
                rows.push({ name: n, label: n, size: "", note: "downloaded earlier" })
        return rows
    }
    function resetPicks() {
        const m = {}
        for (const r of modelRows) m[r.name] = installed ? present(r.name) : !!r["default"]
        picked = m
    }
    readonly property var toAdd: modelRows.filter(r => picked[r.name] && !(installed && present(r.name))).map(r => r.name)
    readonly property var toRemove: installed ? modelRows.filter(r => !picked[r.name] && present(r.name)).map(r => r.name) : []

    // optional components (e.g. Open WebUI in Nexus AI): chosen before install, switched after
    property var chosen: []
    readonly property string compKey: (app ? app.id : "") + "|" + JSON.stringify(d.components || [])
    onCompKeyChanged: chosen = (d.components || []).filter(c => c.enabled).map(c => c.id)
    // the web interface the Gateway publishes is part of a component that is off
    readonly property bool webOff: (d.components || []).some(c => c.gateway && chosen.indexOf(c.id) < 0)
    function toggleComponent(c, on) {
        const next = on ? chosen.concat([c.id]) : chosen.filter(x => x !== c.id)
        if (!installed) { chosen = next; controller.checkInstall(app.id, next, edits); return }
        chosen = next
        confirm.ask((on ? "Add " : "Remove ") + c.label,
            on ? c.label + " is added to " + app.name + " and started." + ((d.replaces || []).length ? " The separate " + d.replaces.join(", ") + " is removed; its data is moved here." : "")
               : c.label + " is stopped and removed. Its data is kept and comes back when you turn it on again." + (c.gateway && d.access && d.access.mode !== "local" ? " Its Gateway route is removed." : ""),
            [], on ? "Add" : "Remove", !on,
            () => controller.setComponents(app.id, next),
            undefined, () => { chosen = (d.components || []).filter(x => x.enabled).map(x => x.id) })
    }

    // settings (the app's .env): edits are collected here and saved together
    property var edits: ({})
    property var resets: []
    readonly property string settingsKey: (app ? app.id : "") + "|" + JSON.stringify(d.settings || [])
    onSettingsKeyChanged: discardSettings()
    property int settingsRevision: 0   // bumped to reload the fields from the stored values
    function discardSettings() { edits = {}; resets = []; settingsRevision++ }
    readonly property var settingsChanges: Object.keys(edits).map(k => k + (edits[k] === "" ? ": cleared" : ": new value"))
        .concat(resets.map(k => {
            const r = (d.settings || []).find(x => x.key === k)
            return k + (r && r.generated ? ": generate a new value" : ": back to default")
        }))
    function setEdit(key, value, original) {
        const e = Object.assign({}, edits)
        if (value === original) delete e[key]; else e[key] = value
        edits = e
        if (!installed) recheck.restart()
    }
    function portOk(text) { return /^[0-9]+$/.test(text) && +text >= 1024 && +text <= 65535 }
    // the port an install would publish: the edited value, else the default
    function portOf(p) { return p.env && portOk(edits[p.env] || "") ? +edits[p.env] : p.host_port }
    readonly property bool editsValid: (d.settings || []).every(r => !r.port || edits[r.key] === undefined || portOk(edits[r.key]))
    Timer { id: recheck; interval: 400; onTriggered: if (page.app && !page.installed) controller.checkInstall(page.app.id, page.chosen, page.edits) }
    function toggleReset(key) {
        resets = resets.indexOf(key) >= 0 ? resets.filter(k => k !== key) : resets.concat([key])
    }

    // Status shown on the cards and the header pill: {key (colour), text, tone}.
    function statusOf(a, s) {
        if (!a) return { key: "", text: "", tone: Theme.c.textSecondary }
        const op = d.op && d.op.running && d.op.app === a.id ? d.op : null
        let key, text
        if (op) { key = "starting"; text = op.title + "…" }
        else if (!s || !s.installed) {
            key = a.status === "unavailable" || a.status === "planned" ? "unknown" : "available"
            text = ({ available: "Not installed", experimental: "Not installed · experimental", planned: "Planned", unavailable: "Unavailable" })[a.status] || page.cap(a.status)
        } else {
            const h = App.appHealth[a.id]
            const running = s.status === "running"
            key = running && h && h.overall !== "off" ? h.overall : s.status
            text = running ? "Running" + (h && h.overall === "ok" ? " · Healthy" : h && h.overall === "warning" ? " · Needs attention" : h && h.overall === "failed" ? " · Unhealthy" : "")
                 : page.cap(s.status === "exited" ? "stopped" : s.status)
        }
        const tone = key === "available" ? Theme.c.textSecondary : key === "ok" || key === "running" ? Theme.c.positive : Theme.statusColor(key)
        return { key: key, text: text, tone: tone }
    }
    readonly property var stat: (tick, statusOf(app, st))
    readonly property string metaLine: !app ? "" : [
            app.version,
            installed ? (st.services || []).filter(c => c.state === "running").length + "/" + (st.services || []).length + " containers running" : "",
            installed && st.installed_at ? "installed " + (tick, ago(st.installed_at)) : "",
            st && st.last_op ? "last " + st.last_op.verb + " " + (st.last_op.result === "ok" ? "succeeded" : "failed") + " " + (tick, ago(st.last_op.at)) : ""
        ].filter(x => x).join("  ·  ")
    // where "Open" goes: the Gateway address when published, else the web port on this computer
    readonly property string openUrl: !app || !app.gateway ? ""
        : d.access && d.access.mode !== "local" && d.access.hostname ? (d.access.https === false ? "http://" : "https://") + d.access.hostname
        : "http://127.0.0.1:" + app.gateway.backend_port
    function installNow() {
        confirm.ask("Install " + app.name, "NexusOS will fetch the pinned version, generate secrets into a private .env file (mode 600), publish ports on 127.0.0.1 only and start the Compose project.",
            (d.setup || []).map(step => "first: " + step).concat(["project: " + app.deployment.project, app.deployment.source_repo ? "source: " + app.deployment.source_repo + " @ " + app.deployment.source_ref.slice(0, 12) : "images only", "ports: " + app.ports.filter(p => !(d.components || []).some(c => chosen.indexOf(c.id) < 0 && c.ports.indexOf(p.name) >= 0)).map(p => "127.0.0.1:" + portOf(p)).join(", "), "memory: " + (app.resources.memory || "unknown"), webOff ? "access: this computer only" : accessSummary])
                .concat((d.components || []).map(c => c.label + ": " + (chosen.indexOf(c.id) >= 0 ? "yes" : "no")))
                .concat((d.replaces || []).map(n => "replaces " + n + " (removed; " + (webOff ? "its data is kept" : "its data is moved here") + ")"))
                .concat(Object.keys(edits).filter(k => !(d.settings || []).some(r => r.key === k && r.port)).map(k => "setting: " + k))
                .concat(toAdd.map(n => "download model: " + n)), "Install", false,
            () => controller.installWithAccess(app.id, toAdd, webOff ? "local" : accessMode, accessHost, chosen, accessMode === "external" || accessHttps, edits))
    }

    // icon tile with a status dot at its corner (cards and the header)
    component AppTile: Item {
        property string glyph: "apps"
        property string dot: ""
        property int size: 40
        property color dotBorder: Theme.c.surface
        implicitWidth: size
        implicitHeight: size
        Rectangle {
            anchors.fill: parent
            radius: parent.size / 4
            color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.13)
            border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.28)
            NxIcon { anchors.centerIn: parent; name: parent.parent.glyph; size: Math.round(parent.parent.size * 0.48); color: Theme.c.accent }
        }
        Rectangle {
            visible: parent.dot !== "" && parent.dot !== "available" && parent.dot !== "unknown"
            width: Math.round(parent.size * 0.3); height: width; radius: width / 2
            anchors.right: parent.right; anchors.bottom: parent.bottom
            anchors.rightMargin: -3; anchors.bottomMargin: -3
            color: parent.dot === "ok" || parent.dot === "running" ? Theme.c.positive : Theme.statusColor(parent.dot)
            border.width: 2.5
            border.color: parent.dotBorder
        }
    }

    // ⋮ menu of a card or the header: lifecycle actions; ones that do not apply are disabled
    Menu {
        id: appMenu
        property var a: null
        property var s: null
        property bool detail: false
        readonly property bool inst: !!(s && s.installed)
        readonly property bool up: !!s && ["running", "starting", "partial", "unhealthy", "restarting"].indexOf(s.status) >= 0
        readonly property bool busy: page.opRunning
        function show(app, state, detail) { a = app; s = state; appMenu.detail = detail; popup() }
        function act(fn) { if (!page.app || page.app.id !== a.id) controller.select(a.id); fn() }
        MenuItem { text: "Open in window"; visible: appMenu.detail; height: visible ? implicitHeight : 0; enabled: !!(appMenu.inst && appMenu.a && appMenu.a.gateway && appMenu.s.status === "running"); onTriggered: App.openWindow("app", appMenu.a.id) }
        MenuItem { text: "Install…"; visible: !appMenu.inst; height: visible ? implicitHeight : 0; enabled: !!appMenu.a && (appMenu.a.status === "available" || appMenu.a.status === "experimental"); onTriggered: controller.select(appMenu.a.id) }
        MenuItem { text: "Start"; enabled: appMenu.inst && !appMenu.busy && !appMenu.up; onTriggered: appMenu.act(() => controller.action(appMenu.a.id, "start")) }
        MenuItem { text: "Stop"; enabled: appMenu.inst && !appMenu.busy && appMenu.up; onTriggered: appMenu.act(() => controller.action(appMenu.a.id, "stop")) }
        MenuItem { text: "Restart"; enabled: appMenu.inst && !appMenu.busy; onTriggered: appMenu.act(() => controller.action(appMenu.a.id, "restart")) }
        MenuItem {
            text: "Update"; visible: appMenu.detail; height: visible ? implicitHeight : 0; enabled: appMenu.inst && !appMenu.busy
            onTriggered: confirm.ask("Update " + appMenu.a.name, "Pull the images pinned in the registry (" + appMenu.a.version + ") and recreate the containers. Data volumes are kept.", [], "Update", false, () => controller.update(appMenu.a.id))
        }
        MenuSeparator {}
        MenuItem {
            text: d.following && appMenu.a && d.following === appMenu.a.id ? "Stop live logs" : "Live logs"; enabled: appMenu.inst
            onTriggered: appMenu.act(() => d.following === appMenu.a.id ? controller.stopLogs() : controller.followLogs(appMenu.a.id))
        }
        MenuItem { text: "Edit Compose"; enabled: appMenu.inst && !appMenu.busy; onTriggered: App.navigate("containers", "compose:" + appMenu.a.deployment.project) }
        MenuItem { text: "Back up"; visible: appMenu.detail; height: visible ? implicitHeight : 0; enabled: appMenu.inst && !appMenu.busy; onTriggered: controller.backup(appMenu.a.id) }
        MenuSeparator {}
        MenuItem {
            id: uninstallItem
            text: "Uninstall…"; enabled: appMenu.inst && !appMenu.busy
            contentItem: Text { text: uninstallItem.text; color: Theme.c.negative; opacity: uninstallItem.enabled ? 1 : 0.4; font.family: Theme.fontFamily; verticalAlignment: Text.AlignVCenter }
            onTriggered: confirm.ask("Uninstall " + appMenu.a.name, "Stop and remove the containers. Data volumes and configuration are kept (delete them with: nexus apps uninstall " + appMenu.a.id + " --delete-data).", [], "Uninstall", true, () => controller.uninstall(appMenu.a.id, false))
        }
    }

    RowLayout {
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s4
        ColumnLayout {
            Layout.preferredWidth: 380
            Layout.maximumWidth: 380
            Layout.fillHeight: true
            NxPageHeader { title: "Nexus Applications" }
            NxErrorState { message: controller ? controller.error : ""; onRetry: controller.refresh() }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Theme.s2
                clip: true
                model: d.apps || []
                delegate: NxCard {
                    id: card
                    required property var modelData
                    readonly property var stat: page.statusOf(modelData.app, modelData.state)
                    readonly property bool current: !!page.app && page.app.id === modelData.app.id
                    width: ListView.view.width
                    padding: Theme.s3
                    color: current ? Theme.c.backgroundSecondary : Theme.c.surface
                    border.color: current ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.5) : Theme.c.border
                    TapHandler { onTapped: controller.select(card.modelData.app.id) }
                    RowLayout {
                        width: parent.width
                        spacing: Theme.s3
                        AppTile { glyph: App.appGlyph(card.modelData.app.category); dot: card.stat.key; size: 40; dotBorder: card.color }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Text { text: card.modelData.app.name; color: Theme.c.text; font.pixelSize: Theme.fontBody + 1; font.weight: Font.DemiBold; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                            Text { text: card.stat.text; color: card.stat.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; Layout.fillWidth: true; elide: Text.ElideRight }
                        }
                        NxIconButton {
                            readonly property bool pinned: App.favourites.some(f => f.kind === "app" && f.id === card.modelData.app.id)
                            iconName: "star"; iconSize: 15; implicitWidth: 28; implicitHeight: 28
                            active: pinned
                            tip: pinned ? "Remove from Favourites" : "Pin to Favourites"
                            onClicked: App.setFavourite("app", card.modelData.app.id, !pinned)
                        }
                        NxIconButton {
                            iconName: "more"; iconSize: 15; implicitWidth: 28; implicitHeight: 28
                            tip: "Actions"
                            onClicked: appMenu.show(card.modelData.app, card.modelData.state, false)
                        }
                    }
                }
            }
        }
        NxCard {
            Layout.fillWidth: true
            Layout.fillHeight: true
            // ---------------------------------------------------------------- overview (no app selected)
            ScrollView {
                id: overviewView
                objectName: "appsOverview"
                anchors.fill: parent
                visible: !page.app
                contentWidth: availableWidth
                readonly property var ov: d.overview || ({ counts: {}, memory: {}, attention: [], installed: [], available: [] })
                // installed table: the same column widths in the header and every row
                readonly property var cols: [0.27, 0.15, 0.13, 0.14, 0.27, 0.04]
                function colW(i, w) { return (w - Theme.s3 * 5) * cols[i] }
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    Text { text: "Overview"; color: Theme.c.text; font.pixelSize: Theme.fontDisplay; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                    Text {
                        readonly property var c: overviewView.ov.counts
                        text: !d.overview ? "Loading…" : [c.installed + " installed", c.running + " running", c.published ? c.published + " published on the network" : ""].filter(x => x).join("  ·  ")
                        color: Theme.c.textSecondary; font.family: Theme.fontFamily
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: Theme.s2
                        columns: 4
                        columnSpacing: Theme.s2
                        Repeater {
                            model: d.overview ? [
                                { n: String(overviewView.ov.counts.installed), of: " / " + overviewView.ov.counts.total, l: "Installed", tone: Theme.c.text },
                                { n: String(overviewView.ov.counts.running), of: "", l: "Running", tone: overviewView.ov.counts.running ? Theme.c.positive : Theme.c.text },
                                { n: String(overviewView.ov.counts.attention), of: "", l: "Need attention", tone: overviewView.ov.counts.attention ? Theme.c.warning : Theme.c.text },
                                { n: page.bytes(overviewView.ov.memory.used), of: "", l: "Memory used by apps" + (overviewView.ov.memory.total ? " · " + Math.round(100 * overviewView.ov.memory.used / overviewView.ov.memory.total) + "% of " + page.bytes(overviewView.ov.memory.total) : ""), tone: Theme.c.text }
                            ] : []
                            Rectangle {
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                implicitHeight: statCol.implicitHeight + Theme.s3 * 2
                                radius: Theme.radius
                                color: Theme.c.background
                                border.color: Theme.c.border
                                ColumnLayout {
                                    id: statCol
                                    anchors.fill: parent; anchors.margins: Theme.s3
                                    spacing: 2
                                    Text { textFormat: Text.StyledText; text: "<b>" + parent.parent.modelData.n + "</b><font color='" + Theme.c.textSecondary + "' size='2'>" + parent.parent.modelData.of + "</font>"; color: parent.parent.modelData.tone; font.family: Theme.fontFamily; font.pixelSize: 24 }
                                    Text { text: parent.parent.modelData.l; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                }
                            }
                        }
                    }
                    // what needs the user, each with the action that fixes it
                    NxSectionTitle { visible: overviewView.ov.attention.length > 0; text: "Needs attention"; Layout.topMargin: Theme.s2 }
                    Repeater {
                        model: overviewView.ov.attention
                        Rectangle {
                            id: att
                            required property var modelData
                            readonly property color tone: modelData.severity === "failed" ? Theme.c.negative : Theme.c.warning
                            Layout.fillWidth: true
                            implicitHeight: 52
                            radius: Theme.radius
                            color: Qt.rgba(tone.r, tone.g, tone.b, 0.08)
                            border.color: Qt.rgba(tone.r, tone.g, tone.b, 0.45)
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s2
                                spacing: Theme.s3
                                NxIcon { name: "warn"; size: 17; color: att.tone }
                                Text {
                                    Layout.fillWidth: true
                                    textFormat: Text.StyledText
                                    text: "<b>" + att.modelData.name + "</b>  <font color='" + Theme.c.textSecondary + "'>· " + att.modelData.text + "</font>"
                                    color: Theme.c.text; font.family: Theme.fontFamily; elide: Text.ElideRight
                                }
                                NxButton { visible: att.modelData.action === "gateway"; text: "Open Gateway"; onClicked: App.navigate("gateway", "") }
                                NxButton { visible: att.modelData.action === "start"; text: "Start"; enabled: !page.opRunning; onClicked: { controller.select(att.modelData.app); controller.action(att.modelData.app, "start") } }
                                NxButton { visible: att.modelData.action === "start"; text: "Logs"; onClicked: { controller.select(att.modelData.app); controller.followLogs(att.modelData.app) } }
                                NxButton { visible: att.modelData.action === "open"; text: "Details"; onClicked: controller.select(att.modelData.app) }
                            }
                        }
                    }
                    // installed applications: status, resources, address
                    NxSectionTitle { visible: overviewView.ov.installed.length > 0; text: "Installed"; Layout.topMargin: Theme.s2 }
                    Rectangle {
                        visible: overviewView.ov.installed.length > 0
                        Layout.fillWidth: true
                        implicitHeight: instCol.implicitHeight
                        radius: Theme.radius
                        color: "transparent"
                        border.color: Theme.c.border
                        clip: true
                        ColumnLayout {
                            id: instCol
                            width: parent.width
                            spacing: 0
                            Rectangle {
                                Layout.fillWidth: true
                                implicitHeight: 30
                                radius: Theme.radius
                                color: Theme.c.surfaceElevated
                                RowLayout {
                                    anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                                    spacing: Theme.s3
                                    id: headRow
                                    Repeater {
                                        model: ["Application", "Status", "CPU", "Memory", "Address", ""]
                                        Text {
                                            required property string modelData
                                            required property int index
                                            text: modelData; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold
                                            Layout.preferredWidth: overviewView.colW(index, headRow.width)
                                        }
                                    }
                                }
                            }
                            Repeater {
                                model: overviewView.ov.installed
                                Rectangle {
                                    id: inst
                                    required property var modelData
                                    readonly property var pair: (d.apps || []).find(x => x.app.id === modelData.id)
                                    readonly property var st: pair ? page.statusOf(pair.app, pair.state) : { key: "", text: "", tone: Theme.c.textSecondary }
                                    Layout.fillWidth: true
                                    implicitHeight: 56
                                    color: instHover.hovered ? Theme.c.surfaceElevated : "transparent"
                                    Rectangle { width: parent.width; height: 1; color: Theme.c.border }
                                    HoverHandler { id: instHover; cursorShape: Qt.PointingHandCursor }
                                    TapHandler { onTapped: controller.select(inst.modelData.id) }
                                    RowLayout {
                                        id: instRow
                                        anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                                        spacing: Theme.s3
                                        RowLayout {
                                            Layout.preferredWidth: overviewView.colW(0, instRow.width)
                                            spacing: Theme.s2
                                            AppTile { glyph: App.appGlyph(inst.modelData.category); size: 30 }
                                            Text { text: inst.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                            Rectangle {
                                                visible: inst.modelData.update
                                                implicitWidth: updText.implicitWidth + 14; implicitHeight: 20; radius: 10
                                                color: "transparent"; border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.6)
                                                Text { id: updText; anchors.centerIn: parent; text: "update"; color: Theme.c.accent; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                                ToolTip.visible: updHover.hovered; ToolTip.text: "Installed " + inst.modelData.version + ", available " + inst.modelData.latest
                                                HoverHandler { id: updHover }
                                            }
                                        }
                                        Item {
                                            Layout.preferredWidth: overviewView.colW(1, instRow.width); implicitHeight: 24
                                            Rectangle {
                                                anchors.verticalCenter: parent.verticalCenter
                                                implicitWidth: stRow.implicitWidth + 18; implicitHeight: 24; width: implicitWidth; height: implicitHeight; radius: 12
                                                color: Qt.rgba(inst.st.tone.r, inst.st.tone.g, inst.st.tone.b, 0.14)
                                                Row {
                                                    id: stRow; anchors.centerIn: parent; spacing: 6
                                                    Rectangle { anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4; color: inst.st.tone }
                                                    Text { text: ({ ok: "Healthy", warning: "Attention", failed: "Unhealthy" })[inst.modelData.health] && inst.modelData.status === "running" ? ({ ok: "Healthy", warning: "Attention", failed: "Unhealthy" })[inst.modelData.health] : page.cap(inst.modelData.status === "exited" ? "stopped" : inst.modelData.status); color: inst.st.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold }
                                                }
                                            }
                                        }
                                        UsageCell { Layout.preferredWidth: overviewView.colW(2, instRow.width); label: inst.modelData.cpu == null ? "—" : inst.modelData.cpu + "%"; fraction: inst.modelData.cpu == null ? -1 : inst.modelData.cpu / 100 }
                                        UsageCell { Layout.preferredWidth: overviewView.colW(3, instRow.width); label: inst.modelData.memory == null ? "—" : page.bytes(inst.modelData.memory); fraction: inst.modelData.memory == null || !overviewView.ov.memory.total ? -1 : inst.modelData.memory / overviewView.ov.memory.total }
                                        RowLayout {
                                            Layout.preferredWidth: overviewView.colW(4, instRow.width)
                                            spacing: 6
                                            NxIcon { name: inst.modelData.address.scope === "internet" ? "globe" : inst.modelData.address.scope === "network" ? "network" : "lock"; size: 13 }
                                            Text { text: inst.modelData.address.text; color: inst.modelData.address.scope === "local" ? Theme.c.textSecondary : Theme.c.text; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                        }
                                        NxIconButton {
                                            iconName: "more"; iconSize: 15; implicitWidth: 28; implicitHeight: 28
                                            tip: "Actions"
                                            onClicked: if (inst.pair) appMenu.show(inst.pair.app, inst.pair.state, false)
                                        }
                                    }
                                }
                            }
                        }
                    }
                    NxEmptyState { visible: !!d.overview && overviewView.ov.installed.length === 0; Layout.fillWidth: true; title: "No applications installed yet" }
                    // what can be added
                    NxSectionTitle { visible: overviewView.ov.available.length > 0; text: "Available to install"; Layout.topMargin: Theme.s2 }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: Theme.s2; rowSpacing: Theme.s2
                        Repeater {
                            model: overviewView.ov.available
                            Rectangle {
                                id: av
                                required property var modelData
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                implicitHeight: 60
                                radius: Theme.radius
                                color: Theme.c.background
                                border.color: Theme.c.border
                                RowLayout {
                                    anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                                    spacing: Theme.s3
                                    AppTile { glyph: App.appGlyph(av.modelData.category); size: 34 }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 1
                                        Text { text: av.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                        Text { text: [av.modelData.summary, av.modelData.memory ? av.modelData.memory + " memory" : ""].filter(x => x).join("  ·  "); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                    }
                                    NxButton { text: "Install"; iconName: "download"; onClicked: controller.select(av.modelData.id) }
                                }
                            }
                        }
                    }
                }
            }
            ScrollView {
                anchors.fill: parent
                visible: !!page.app
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s4
                        NxIconButton { objectName: "backToOverview"; iconName: "back"; iconSize: 17; tip: "Overview"; onClicked: controller.deselect() }
                        AppTile { glyph: page.app ? App.appGlyph(page.app.category) : "apps"; dot: page.stat.key; size: 56; dotBorder: Theme.c.surface }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 4
                            RowLayout {
                                spacing: Theme.s3
                                Text { text: page.app ? page.app.name : ""; color: Theme.c.text; font.pixelSize: Theme.fontDisplay; font.family: Theme.fontFamily; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.maximumWidth: 420 }
                                Rectangle {
                                    objectName: "appStatusPill"
                                    implicitWidth: pillRow.implicitWidth + 20
                                    implicitHeight: 24
                                    radius: 12
                                    color: Qt.rgba(page.stat.tone.r, page.stat.tone.g, page.stat.tone.b, 0.14)
                                    border.color: Qt.rgba(page.stat.tone.r, page.stat.tone.g, page.stat.tone.b, 0.45)
                                    Row {
                                        id: pillRow
                                        anchors.centerIn: parent
                                        spacing: 6
                                        Rectangle {
                                            anchors.verticalCenter: parent.verticalCenter
                                            width: 8; height: 8; radius: 4; color: page.stat.tone
                                            SequentialAnimation on opacity {
                                                running: page.opRunning && page.opHere
                                                loops: Animation.Infinite
                                                NumberAnimation { to: 0.3; duration: 500 }
                                                NumberAnimation { to: 1; duration: 500 }
                                                onRunningChanged: if (!running) parent.opacity = 1
                                            }
                                        }
                                        Text { text: page.stat.text; color: page.stat.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold }
                                    }
                                }
                                Item { Layout.fillWidth: true }
                            }
                            Text {
                                text: page.metaLine
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                elide: Text.ElideRight; Layout.fillWidth: true
                            }
                        }
                        NxButton {
                            text: "Open"; variant: "primary"; iconName: "external"
                            visible: !!(page.installed && page.app.gateway && page.st.urls.length)
                            enabled: !!(page.st && page.st.status === "running")
                            onClicked: Qt.openUrlExternally(page.openUrl)
                        }
                        NxButton {
                            text: "Install"; variant: "primary"; iconName: "download"
                            visible: !!(page.app && !page.installed && page.app.installable !== false && page.app.status !== "unavailable" && page.app.status !== "planned")
                            enabled: !!((d.deps || []).length === 0 && page.editsValid && !recheck.running && !controller.busy)
                            onClicked: page.installNow()
                        }
                        NxIconButton {
                            readonly property bool pinned: !!page.app && App.favourites.some(f => f.kind === "app" && f.id === page.app.id)
                            iconName: "star"; iconSize: 17
                            active: pinned
                            tip: pinned ? "Remove from Favourites" : "Pin to Favourites"
                            onClicked: App.setFavourite("app", page.app.id, !pinned)
                        }
                        NxIconButton {
                            objectName: "appDetailMenu"
                            iconName: "more"; iconSize: 17
                            tip: "Actions"
                            onClicked: appMenu.show(page.app, page.st, true)
                        }
                    }
                    Text { text: page.app ? (page.app.status === "unavailable" ? page.app.status_reason : page.app.summary) : ""; wrapMode: Text.WordWrap; color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.fillWidth: true; Layout.topMargin: Theme.s1 }
                    NxBanner { kind: "warning"; text: (d.deps || []).length ? "Cannot install yet:\n• " + d.deps.join("\n• ") : "" }
                    NxBanner {
                        kind: "error"
                        text: page.st && page.st.last_op && page.st.last_op.result === "failed" && !page.opRunning && page.st.status !== "running"
                            ? page.st.last_op.verb + " failed: " + page.st.last_op.message : ""
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: (d.components || []).length > 0
                        spacing: Theme.s1
                        NxSectionTitle { text: "Components" }
                        Repeater {
                            model: d.components || []
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: Theme.s3
                                Switch {
                                    checked: page.chosen.indexOf(parent.modelData.id) >= 0
                                    enabled: !page.opRunning
                                    onToggled: page.toggleComponent(parent.modelData, checked)
                                }
                                ColumnLayout {
                                    spacing: 0
                                    Layout.fillWidth: true
                                    Text { text: parent.parent.modelData.label; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                    Text { text: parent.parent.modelData.description; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                }
                            }
                        }
                    }
                    // Access: local / private network / internet. Never by publishing container ports:
                    // other machines go through the Nexus Gateway (NGINX, HTTPS, access rules).
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: !!(page.app && page.app.status !== "unavailable" && page.app.deployment && !page.webOff)
                        spacing: Theme.s2
                        NxSectionTitle { text: page.installed ? "Access" : "Access after install" }
                        Text {
                            visible: !!(page.app && !page.app.gateway)
                            text: "Only on this computer (no web interface)"
                            color: Theme.c.textSecondary; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true
                        }
                        RowLayout {
                            visible: !!(page.app && page.app.gateway)
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            Repeater {
                                model: [
                                    { id: "local", title: "This computer", icon: "lock", text: "Only on this computer" },
                                    { id: "lan", title: "Private network", icon: "network", text: "Devices on your network" },
                                    { id: "external", title: "Internet", icon: "globe", text: "Anywhere, with a public certificate" }
                                ]
                                Rectangle {
                                    id: accessCard
                                    required property var modelData
                                    readonly property bool chosen: page.accessMode === modelData.id
                                    readonly property bool allowed: modelData.id !== "external" || !(page.app && page.app.contract.authentication === "none")
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    Layout.preferredWidth: 1
                                    implicitHeight: accessCol.implicitHeight + Theme.s3 * 2
                                    radius: Theme.radius
                                    opacity: allowed ? 1 : 0.5
                                    color: chosen ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.12) : Theme.c.background
                                    border.color: chosen ? Theme.c.accent : Theme.c.border
                                    border.width: chosen ? 2 : 1
                                    ColumnLayout {
                                        id: accessCol
                                        anchors.fill: parent; anchors.margins: Theme.s3
                                        spacing: 4
                                        RowLayout {
                                            spacing: Theme.s2
                                            NxIcon { name: accessCard.modelData.icon; size: 16; color: accessCard.chosen ? Theme.c.accent : Theme.c.textSecondary }
                                            Text { text: accessCard.modelData.title; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                        }
                                        Text {
                                            text: accessCard.allowed ? accessCard.modelData.text : "Needs an application with its own sign-in"
                                            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                            wrapMode: Text.WordWrap; Layout.fillWidth: true
                                        }
                                    }
                                    HoverHandler { cursorShape: accessCard.allowed ? Qt.PointingHandCursor : Qt.ArrowCursor }
                                    TapHandler {
                                        enabled: accessCard.allowed && !page.opRunning
                                        onTapped: {
                                            page.accessMode = accessCard.modelData.id
                                            if (page.accessMode === "external" && page.accessHost.endsWith(".lan")) page.accessHost = ""
                                        }
                                    }
                                }
                            }
                        }
                        RowLayout {
                            visible: !!(page.app && page.app.gateway) && page.accessMode !== "local"
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            Text { text: "Address"; color: Theme.c.text; font.family: Theme.fontFamily }
                            // protocol picker (H2): HTTPS by default; plain HTTP only on the private network
                            Button {
                                id: schemeButton
                                objectName: "schemePicker"
                                enabled: page.accessMode === "lan" && !page.opRunning
                                implicitHeight: Theme.controlHeight
                                leftPadding: 10; rightPadding: 8
                                contentItem: Row {
                                    spacing: 4
                                    Text { anchors.verticalCenter: parent.verticalCenter; text: page.accessScheme; color: page.accessScheme === "http://" ? Theme.c.warning : Theme.c.text; font.family: Theme.monoFamily }
                                    NxIcon { anchors.verticalCenter: parent.verticalCenter; visible: schemeButton.enabled; name: "chevdown"; size: 13 }
                                }
                                background: Rectangle { radius: Theme.radiusSmall; color: schemeButton.hovered && schemeButton.enabled ? Theme.c.surfaceElevated : Theme.c.background; border.color: Theme.c.border }
                                onClicked: schemeMenu.popup(schemeButton, 0, schemeButton.height)
                                ToolTip.visible: hovered && !enabled && page.accessMode === "external"
                                ToolTip.text: "Internet access is always HTTPS"
                                Menu {
                                    id: schemeMenu
                                    MenuItem { text: "https://  (encrypted)"; checkable: true; checked: page.accessHttps; onTriggered: page.accessHttps = true }
                                    MenuItem { text: "http://  (not encrypted)"; checkable: true; checked: !page.accessHttps; onTriggered: page.accessHttps = false }
                                }
                            }
                            NxTextField {
                                Layout.fillWidth: true
                                text: page.accessHost
                                placeholderText: page.accessMode === "external" ? "e.g. ai.example.com (public DNS name pointing here)" : "e.g. " + (page.app && page.app.gateway ? page.app.gateway.suggested_hostname : "app.nexus.lan")
                                onTextEdited: page.accessHost = text.toLowerCase().trim()
                            }
                            NxButton {
                                visible: page.installed
                                text: "Apply access"
                                variant: "primary"
                                enabled: page.accessChanged && !page.opRunning && page.accessHost.length > 0
                                onClicked: confirm.ask("Change access to " + page.app.name, "The container ports stay on 127.0.0.1. The Gateway route is saved as pending: approve and apply it on the Gateway page.", [page.accessSummary], "Apply", page.accessMode === "external", () => controller.setAccess(page.app.id, page.accessMode, page.accessHost, page.accessMode === "external" || page.accessHttps))
                            }
                        }
                        NxBanner {
                            objectName: "httpWarning"
                            kind: "warning"
                            text: !!(page.app && page.app.gateway) && page.accessMode === "lan" && !page.accessHttps
                                ? "HTTP is not encrypted: passwords and data sent to " + page.app.name + " can be read by others on the network." : ""
                        }
                        NxButton {
                            visible: page.installed && page.accessChanged && page.accessMode === "local"
                            text: "Make it local only (remove the Gateway route)"
                            enabled: !page.opRunning
                            onClicked: confirm.ask("Remove network access to " + page.app.name, "The Gateway route is deleted; apply the Gateway configuration afterwards to stop serving it.", [], "Remove", true, () => controller.setAccess(page.app.id, "local", "", true))
                        }
                    }
                    // the running (or last) operation: phase, percentage, live output (kept after it ends)
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: !!(d.op && page.app && d.op.app === page.app.id && (d.op.running || d.op.ok === false))
                        Text {
                            text: !d.op ? "" : d.op.running ? (d.op.title || "Working") + " — " + d.op.step + (d.op.detail && d.op.percent >= 0 ? " — " + d.op.detail : "")
                                : d.op.ok ? (d.op.title || "Operation") + " finished: " + d.op.step + (d.op.ended ? "  ·  " + (page.tick, page.ago(d.op.ended)) : "")
                                : (d.op.title || "Operation") + " failed: " + (d.op.error || "") + (d.op.hint ? "\n" + d.op.hint : "")
                            color: d.op && d.op.ok === false ? Theme.c.negative : Theme.c.text
                            font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true
                        }
                        NxProgress { Layout.fillWidth: true; levels: false; value: d.op && d.op.percent >= 0 ? d.op.percent / 100 : 0; indeterminate: !!(d.op && d.op.running && d.op.percent < 0) }
                        NxLogView { text: d.op ? d.op.log : ""; Layout.fillWidth: true; Layout.preferredHeight: 220 }
                    }
                    // end-to-end health: Docker, endpoints, Gateway route, through NGINX
                    RowLayout {
                        Layout.fillWidth: true
                        visible: page.installed && !!d.health
                        NxSectionTitle { text: "Health"; Layout.fillWidth: true }
                        NxButton { text: "Check now"; iconName: "refresh"; onClicked: controller.checkHealth() }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        visible: page.installed && !!d.health
                        implicitHeight: healthCol.implicitHeight + Theme.s3 * 2
                        radius: Theme.radiusSmall
                        color: Theme.c.background
                        border.color: d.health && d.health.overall !== "ok" && d.health.overall !== "off" ? Theme.statusColor(d.health.overall) : Theme.c.border
                        ColumnLayout {
                            id: healthCol
                            anchors.fill: parent; anchors.margins: Theme.s3
                            spacing: Theme.s2
                            RowLayout {
                                spacing: Theme.s2
                                Rectangle { width: 12; height: 12; radius: 6; color: d.health ? Theme.statusColor(d.health.overall) : "transparent" }
                                Text {
                                    text: !d.health ? "" : ({ ok: "Healthy", warning: "Needs attention", failed: "Unhealthy", off: "Stopped" })[d.health.overall] + (d.health.since ? "  ·  since " + (page.tick, page.ago(d.health.since)) : "")
                                    color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold
                                }
                                Text { text: d.health && d.health.overall !== "ok" && d.health.overall !== "off" ? "— " + d.health.summary : ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily; elide: Text.ElideRight; Layout.fillWidth: true }
                            }
                            Repeater {
                                model: d.health ? d.health.checks : []
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: Theme.s3
                                    NxIcon { name: modelData.state === "ok" ? "check" : modelData.state === "off" ? "info" : "warn"; size: 15; color: Theme.statusColor(modelData.state) }
                                    Text { text: modelData.label; color: Theme.c.text; font.family: Theme.fontFamily; Layout.preferredWidth: 160 }
                                    Text { text: modelData.detail; color: Theme.c.textSecondary; font.family: Theme.fontFamily; elide: Text.ElideRight; Layout.fillWidth: true }
                                    Text { text: modelData.latency_ms !== null && modelData.latency_ms !== undefined ? Math.round(modelData.latency_ms) + " ms" : ""; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall }
                                }
                            }
                            RowLayout {
                                visible: !!(d.health && d.health.checks.some(c => c.id === "route" || c.id === "proxy" || c.id === "nginx") && d.access && d.access.mode !== "local")
                                NxButton { text: "Open Gateway"; iconName: "globe"; onClicked: App.navigate("gateway", "") }
                            }
                            Text {
                                visible: !!(d.health && d.health.events && d.health.events.length)
                                text: d.health && d.health.events ? "Recent changes: " + d.health.events.slice(0, 4).map(e => ({ ok: "healthy", warning: "needs attention", failed: "unhealthy", off: "stopped" })[e.overall] + " " + (page.tick, page.ago(e.at))).join("  ·  ") : ""
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true
                            }
                        }
                    }
                    // models: ticked ones are downloaded with the install; later, Apply downloads/deletes
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: page.modelRows.length > 0
                        NxSectionTitle { text: page.installed ? "Models" : "Models to download with the install" }
                        Text { visible: page.installed && !!page.st && page.st.status !== "running"; text: "Start " + (page.app ? page.app.name : "") + " to see and change its models."; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                        Repeater {
                            model: page.modelRows
                            CheckBox {
                                required property var modelData
                                Layout.fillWidth: true
                                text: modelData.label + (modelData.size ? "  ·  " + modelData.size : "") + (modelData.note ? "  —  " + modelData.note : "")
                                checked: !!page.picked[modelData.name]
                                enabled: !(d.op && d.op.running) && !(page.installed && page.st && page.st.status !== "running")
                                onToggled: { const m = Object.assign({}, page.picked); m[modelData.name] = checked; page.picked = m }
                                ToolTip.visible: hovered
                                ToolTip.text: modelData.name
                            }
                        }
                        RowLayout {
                            visible: page.installed
                            NxButton {
                                text: "Apply model changes"
                                variant: "primary"
                                enabled: !!((page.toAdd.length || page.toRemove.length) && page.st && page.st.status === "running" && !controller.busy)
                                onClicked: confirm.ask("Change models of " + page.app.name, "Ticked models are downloaded from the Ollama library; unticked ones are deleted from this computer and must be downloaded again to use them.",
                                    page.toAdd.map(n => "download: " + n).concat(page.toRemove.map(n => "delete: " + n)), "Apply", page.toRemove.length > 0, () => controller.setModels(page.app.id, page.toAdd, page.toRemove))
                            }
                            NxButton { text: "Reset"; enabled: !!(page.toAdd.length || page.toRemove.length); onClicked: page.resetPicks() }
                        }
                    }
                    // settings: the variables the app's Compose files read, stored in its private .env
                    ColumnLayout {
                        Layout.fillWidth: true
                        objectName: "appSettings"
                        visible: !!(page.app && page.app.deployment && page.app.status !== "unavailable" && (d.settings || []).length > 0)
                        NxSectionTitle { text: page.installed ? "Settings" : "Settings before install" }
                        Repeater {
                            model: d.settings || []
                            RowLayout {
                                id: settingRow
                                required property var modelData
                                readonly property bool resetting: page.resets.indexOf(modelData.key) >= 0
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                ColumnLayout {
                                    Layout.preferredWidth: 220
                                    Layout.maximumWidth: 220
                                    spacing: 0
                                    Text { text: settingRow.modelData.key; color: Theme.c.text; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                    Text { visible: !!settingRow.modelData.description; text: settingRow.modelData.description; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                }
                                NxTextField {
                                    Layout.fillWidth: true
                                    enabled: !settingRow.resetting && !controller.busy
                                    echoMode: settingRow.modelData.secret ? TextInput.Password : TextInput.Normal
                                    inputMethodHints: settingRow.modelData.port ? Qt.ImhDigitsOnly : Qt.ImhNone
                                    // reload the stored value whenever the settings are read again
                                    text: page.settingsRevision >= 0 && !settingRow.modelData.secret ? (settingRow.modelData.value || "") : ""
                                    placeholderText: settingRow.resetting ? (settingRow.modelData.generated ? "a new value is generated on save" : "back to " + (settingRow.modelData.default || "empty"))
                                        : settingRow.modelData.secret ? (!page.installed && settingRow.modelData.generated ? "generated (type to set your own)" : settingRow.modelData.is_set ? "hidden (type to replace)" : "not set")
                                        : (settingRow.modelData.default ? "default: " + settingRow.modelData.default : "")
                                    invalid: !!(settingRow.modelData.port ? !page.portOk(text)
                                        : settingRow.modelData.length && text.length > 0 && text.length !== settingRow.modelData.length)
                                    onTextEdited: page.setEdit(settingRow.modelData.key, text, settingRow.modelData.secret ? "" : (settingRow.modelData.value || ""))
                                    ToolTip.visible: invalid && hovered
                                    ToolTip.text: settingRow.modelData.port ? "A port from 1024 to 65535" : "Exactly " + settingRow.modelData.length + " characters (" + text.length + " now)"
                                }
                                NxButton {
                                    visible: !!(page.installed && (settingRow.modelData.generated || settingRow.modelData.default !== null))
                                    text: settingRow.resetting ? "Undo" : (settingRow.modelData.generated ? "Generate" : "Default")
                                    enabled: !controller.busy
                                    onClicked: page.toggleReset(settingRow.modelData.key)
                                }
                            }
                        }
                        RowLayout {
                            NxButton {
                                visible: !page.installed
                                text: "Reset"
                                enabled: Object.keys(page.edits).length > 0
                                onClicked: { page.discardSettings(); recheck.restart() }
                            }
                            NxButton {
                                visible: page.installed
                                text: "Save and recreate"
                                variant: "primary"
                                enabled: !!(page.settingsChanges.length && page.editsValid && !controller.busy && !(d.op && d.op.running))
                                onClicked: confirm.ask("Change settings of " + page.app.name,
                                    "The new values are written to the app's .env and its containers are recreated (data volumes are kept). Sessions signed in to the app may end.",
                                    page.settingsChanges, "Save", false, () => controller.configure(page.app.id, page.edits, page.resets))
                            }
                            NxButton { visible: page.installed; text: "Discard"; enabled: page.settingsChanges.length > 0; onClicked: page.discardSettings() }
                        }
                    }
                    // Live logs (docker compose logs --follow; secrets redacted)
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: !!(page.app && d.following === page.app.id) || (!!page.app && d.live_for === page.app.id && (d.live || "").length > 0)
                        RowLayout {
                            NxSectionTitle { text: "Live logs"; Layout.fillWidth: true }
                            Rectangle { width: 8; height: 8; radius: 4; color: Theme.c.positive; visible: !!d.following }
                            Text { text: d.following ? "following" : "stopped"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        }
                        NxLogView { text: d.live || ""; follow: true; Layout.fillWidth: true; Layout.preferredHeight: 260 }
                    }
                    NxSectionTitle { text: "Containers"; visible: page.installed }
                    Repeater {
                        model: page.installed && page.st ? page.st.services : []
                        Rectangle {
                            id: ctr
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: ctrRow.implicitHeight + Theme.s2 * 2
                            radius: Theme.radiusSmall
                            color: Theme.c.background
                            border.color: Theme.c.border
                            RowLayout {
                                id: ctrRow
                                anchors.fill: parent; anchors.margins: Theme.s2
                                spacing: Theme.s3
                                Rectangle { width: 9; height: 9; radius: 4.5; color: Theme.statusColor(ctr.modelData.health === "unhealthy" ? "unhealthy" : ctr.modelData.state === "exited" && ctr.modelData.exit_code ? "failed" : ctr.modelData.health === "starting" ? "starting" : ctr.modelData.state) }
                                ColumnLayout {
                                    spacing: 0
                                    Layout.preferredWidth: 220
                                    Text { text: ctr.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                    Text { text: ctr.modelData.container; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                }
                                ColumnLayout {
                                    spacing: 0
                                    Layout.fillWidth: true
                                    Text { text: ctr.modelData.status || ctr.modelData.state; color: Theme.c.text; font.family: Theme.fontFamily; elide: Text.ElideRight; Layout.fillWidth: true }
                                    Text { text: ctr.modelData.image + (ctr.modelData.ports ? "  ·  " + ctr.modelData.ports : ""); color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideMiddle; Layout.fillWidth: true }
                                }
                                NxStatusBadge { visible: !!ctr.modelData.health; status: ctr.modelData.health; label: ctr.modelData.health }
                            }
                        }
                    }
                    Text { visible: page.installed && page.st && (page.st.services || []).length === 0; text: "No containers"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                    RowLayout {
                        visible: !!(page.st && page.st.installed)
                        Repeater { model: page.st ? page.st.urls : []; Text { required property string modelData; text: "<a href='" + modelData + "'>" + modelData + "</a>"; onLinkActivated: link => Qt.openUrlExternally(link); color: Theme.c.accent; linkColor: Theme.c.accent; font.family: Theme.fontFamily } }
                    }
                    NxLogView { visible: !!((d.logs || "").length > 0); text: d.logs || ""; Layout.fillWidth: true; Layout.preferredHeight: 220 }
                }
            }
        }
    }
}
