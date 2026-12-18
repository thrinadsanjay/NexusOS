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
             : s < 86400 ? Math.round(s / 3600) + " h ago" : new Date(ts * 1000).toLocaleString(Qt.locale(), Locale.ShortFormat)
    }
    // access (deployment target): who may reach the app; ports themselves stay on 127.0.0.1
    property string accessMode: "local"
    property string accessHost: ""
    readonly property string accessKey: (app ? app.id : "") + "|" + JSON.stringify(d.access || null)
    onAccessKeyChanged: resetAccess()
    function resetAccess() {
        accessMode = d.access ? d.access.mode : "local"
        accessHost = d.access && d.access.hostname ? d.access.hostname : (app && app.gateway ? app.gateway.suggested_hostname : "")
    }
    readonly property bool accessChanged: !!d.access && (accessMode !== d.access.mode || (accessMode !== "local" && accessHost !== (d.access.hostname || "")))
    readonly property string accessSummary: accessMode === "local" ? "access: this computer only (127.0.0.1)"
        : accessMode === "lan" ? "access: private network via the Gateway at https://" + accessHost + " (route pending your approval)"
        : "access: internet via the Gateway at https://" + accessHost + " (Let's Encrypt; route pending your approval)"
    function cap(t) { return t ? t.charAt(0).toUpperCase() + t.slice(1) : "" }
    property int tick: 0   // re-evaluates "x min ago"
    Timer { interval: 15000; running: true; repeat: true; onTriggered: page.tick++ }
    Component.onCompleted: if (intent.startsWith("app:")) controller.select(intent.slice(4))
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
        if (!installed) { chosen = next; controller.checkComponents(app.id, next); return }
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
    }
    function toggleReset(key) {
        resets = resets.indexOf(key) >= 0 ? resets.filter(k => k !== key) : resets.concat([key])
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
                    required property var modelData
                    width: ListView.view.width
                    readonly property bool showsHealth: !!(modelData.state.installed && App.appHealth[modelData.app.id] && App.appHealth[modelData.app.id].overall !== "off")
                    implicitHeight: showsHealth ? 76 : 58
                    color: page.app && page.app.id === modelData.app.id ? Theme.c.backgroundSecondary : Theme.c.surface
                    TapHandler { onTapped: controller.select(modelData.app.id) }
                    ColumnLayout {
                        anchors.fill: parent
                        RowLayout {
                            Text { text: modelData.app.name; color: Theme.c.text; font.pixelSize: Theme.fontTitle; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                            NxIconButton {
                                readonly property bool pinned: App.favourites.some(f => f.kind === "app" && f.id === modelData.app.id)
                                iconName: "star"; iconSize: 15; implicitWidth: 26; implicitHeight: 26
                                active: pinned
                                tip: pinned ? "Remove from Favourites" : "Pin to Favourites (works before installing)"
                                onClicked: App.setFavourite("app", modelData.app.id, !pinned)
                            }
                            NxStatusBadge { status: modelData.state.installed ? modelData.state.status : modelData.app.status; label: modelData.state.installed ? modelData.state.status : modelData.app.status }
                        }
                        RowLayout {
                            readonly property var h: App.appHealth[modelData.app.id]
                            visible: !!(modelData.state.installed && h && h.overall !== "off")
                            spacing: Theme.s1
                            Rectangle { width: 8; height: 8; radius: 4; color: parent.h ? Theme.statusColor(parent.h.overall) : "transparent" }
                            Text { text: parent.h ? (parent.h.overall === "ok" ? "Healthy" : parent.h.summary) : ""; color: parent.h && parent.h.overall !== "ok" ? Theme.statusColor(parent.h.overall) : Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                        }
                    }
                }
            }
        }
        NxCard {
            Layout.fillWidth: true
            Layout.fillHeight: true
            NxEmptyState { anchors.centerIn: parent; visible: !page.app; title: "Select an application"; message: "Application code lives in its own repository. NexusOS keeps the registry, pinned versions, deployment definitions and health checks." }
            ScrollView {
                anchors.fill: parent
                visible: !!page.app
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    RowLayout {
                        Text { text: page.app ? page.app.name : ""; color: Theme.c.text; font.pixelSize: Theme.fontDisplay; font.family: Theme.fontFamily; font.weight: Font.DemiBold; Layout.fillWidth: true }
                        NxButton {
                            readonly property bool pinned: !!page.app && App.favourites.some(f => f.kind === "app" && f.id === page.app.id)
                            variant: "ghost"; iconName: "star"
                            text: pinned ? "Pinned" : "Pin to Favourites"
                            onClicked: App.setFavourite("app", page.app.id, !pinned)
                        }
                        NxStatusBadge { status: page.app ? page.app.status : ""; label: page.app ? page.app.status + "  ·  " + page.app.version : "" }
                    }
                    Text { text: page.app ? (page.app.status === "unavailable" ? page.app.status_reason : page.app.summary) : ""; wrapMode: Text.WordWrap; color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.fillWidth: true }
                    NxBanner { kind: "warning"; text: (d.deps || []).length ? "Cannot install yet:\n• " + d.deps.join("\n• ") : "" }
                    // Actual Docker state (polled), the running operation, and the last one's outcome.
                    Rectangle {
                        visible: page.installed
                        Layout.fillWidth: true
                        implicitHeight: stateRow.implicitHeight + Theme.s3 * 2
                        radius: Theme.radius
                        color: Theme.c.background
                        border.color: Theme.c.border
                        RowLayout {
                            id: stateRow
                            anchors.fill: parent; anchors.margins: Theme.s3
                            spacing: Theme.s4
                            Rectangle {
                                width: 12; height: 12; radius: 6
                                color: Theme.statusColor(page.liveState)
                                SequentialAnimation on opacity {
                                    running: page.opRunning && page.opHere
                                    loops: Animation.Infinite
                                    NumberAnimation { to: 0.3; duration: 500 }
                                    NumberAnimation { to: 1; duration: 500 }
                                    onRunningChanged: if (!running) parent.opacity = 1
                                }
                            }
                            ColumnLayout {
                                spacing: 0
                                Text { text: page.opHere && d.op.running ? d.op.title + "…" : page.cap(page.liveState); color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
                                Text {
                                    text: (page.opHere && d.op.running ? "Now: " + d.op.step + "  ·  " : "") + (page.st && page.st.health ? "Health check: " + page.st.health + "  ·  " : "")
                                        + (page.st ? (page.st.services || []).filter(c => c.state === "running").length + "/" + (page.st.services || []).length + " containers running" : "")
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                }
                            }
                            Item { Layout.fillWidth: true }
                            ColumnLayout {
                                spacing: 0
                                readonly property var lo: page.st ? page.st.last_op : null
                                Text {
                                    Layout.alignment: Qt.AlignRight
                                    text: parent.lo ? "Last: " + parent.lo.verb + " " + (parent.lo.result === "ok" ? "succeeded" : "failed") + " · " + (page.tick, page.ago(parent.lo.at)) : "No operation yet"
                                    color: parent.lo && parent.lo.result !== "ok" ? Theme.c.negative : Theme.c.textSecondary
                                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                }
                            }
                        }
                    }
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
                                    { id: "lan", title: "Private network", icon: "network", text: "Devices on your network (HTTPS)" },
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
                            Text { text: "https://"; color: Theme.c.textSecondary; font.family: Theme.monoFamily }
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
                                onClicked: confirm.ask("Change access to " + page.app.name, "The container ports stay on 127.0.0.1. The Gateway route is saved as pending: approve and apply it on the Gateway page.", [page.accessSummary], "Apply", page.accessMode === "external", () => controller.setAccess(page.app.id, page.accessMode, page.accessHost))
                            }
                        }
                        NxButton {
                            visible: page.installed && page.accessChanged && page.accessMode === "local"
                            text: "Make it local only (remove the Gateway route)"
                            enabled: !page.opRunning
                            onClicked: confirm.ask("Remove network access to " + page.app.name, "The Gateway route is deleted; apply the Gateway configuration afterwards to stop serving it.", [], "Remove", true, () => controller.setAccess(page.app.id, "local", ""))
                        }
                    }
                    RowLayout {
                        visible: !!(page.app && page.app.status !== "unavailable")
                        NxButton { text: "Install"; variant: "primary"; visible: !!(!(page.st && page.st.installed)); enabled: !!((d.deps || []).length === 0 && !controller.busy)
                            onClicked: confirm.ask("Install " + page.app.name, "NexusOS will fetch the pinned version, generate secrets into a private .env file (mode 600), publish ports on 127.0.0.1 only and start the Compose project.",
                                (d.setup || []).map(step => "first: " + step).concat(["project: " + page.app.deployment.project, page.app.deployment.source_repo ? "source: " + page.app.deployment.source_repo + " @ " + page.app.deployment.source_ref.slice(0, 12) : "images only", "ports: " + page.app.ports.filter(p => !(d.components || []).some(c => page.chosen.indexOf(c.id) < 0 && c.ports.indexOf(p.name) >= 0)).map(p => "127.0.0.1:" + p.host_port).join(", "), "memory: " + (page.app.resources.memory || "unknown"), page.webOff ? "access: this computer only" : page.accessSummary])
                                    .concat((d.components || []).map(c => c.label + ": " + (page.chosen.indexOf(c.id) >= 0 ? "yes" : "no")))
                                    .concat((d.replaces || []).map(n => "replaces " + n + " (removed; " + (page.webOff ? "its data is kept" : "its data is moved here") + ")"))
                                    .concat(page.toAdd.map(n => "download model: " + n)), "Install", false, () => controller.installWithAccess(page.app.id, page.toAdd, page.webOff ? "local" : page.accessMode, page.accessHost, page.chosen)) }
                        NxButton { text: "Open in window"; variant: "primary"; iconName: "popout"; visible: !!(page.st && page.st.installed && page.app.gateway && page.st.urls.length); enabled: page.st && page.st.status === "running"; onClicked: App.openWindow("app", page.app.id) }
                        NxButton { text: "Start"; visible: page.installed; enabled: !page.opRunning && !page.upish; onClicked: controller.action(page.app.id, "start") }
                        NxButton { text: "Stop"; visible: page.installed; enabled: !page.opRunning && page.upish; onClicked: controller.action(page.app.id, "stop") }
                        NxButton { text: "Restart"; visible: page.installed; enabled: !page.opRunning; onClicked: controller.action(page.app.id, "restart") }
                        NxButton { text: "Update"; visible: page.installed; enabled: !page.opRunning; onClicked: confirm.ask("Update " + page.app.name, "Pull the images pinned in the registry (" + page.app.version + ") and recreate the containers. Data volumes are kept.", [], "Update", false, () => controller.update(page.app.id)) }
                        NxButton { text: d.following === (page.app ? page.app.id : "-") ? "Stop logs" : "Live logs"; iconName: "terminal"; visible: page.installed; onClicked: d.following === page.app.id ? controller.stopLogs() : controller.followLogs(page.app.id) }
                        NxButton { text: "Edit Compose"; iconName: "code"; visible: page.installed; enabled: !page.opRunning
                            onClicked: App.navigate("containers", "compose:" + page.app.deployment.project) }
                        NxButton { text: "Back up"; visible: page.installed; enabled: !page.opRunning; onClicked: controller.backup(page.app.id) }
                        NxButton { text: "Uninstall"; variant: "danger"; visible: page.installed; enabled: !page.opRunning; onClicked: confirm.ask("Uninstall " + page.app.name, "Stop and remove the containers. Data volumes and configuration are kept (delete them with: nexus apps uninstall " + page.app.id + " --delete-data).", [], "Uninstall", true, token => controller.uninstall(page.app.id, false)) }
                    }
                    // the running (or last) operation: phase, percentage, live output (kept after it ends)
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: !!(d.op && page.app && d.op.app === page.app.id)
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
                        visible: page.installed && (d.settings || []).length > 0
                        NxSectionTitle { text: "Settings" }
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
                                    // reload the stored value whenever the settings are read again
                                    text: page.settingsRevision >= 0 && !settingRow.modelData.secret ? (settingRow.modelData.value || "") : ""
                                    placeholderText: settingRow.resetting ? (settingRow.modelData.generated ? "a new value is generated on save" : "back to " + (settingRow.modelData.default || "empty"))
                                        : settingRow.modelData.secret ? (settingRow.modelData.is_set ? "hidden (type to replace)" : "not set") : (settingRow.modelData.default ? "default: " + settingRow.modelData.default : "")
                                    invalid: !!(settingRow.modelData.length && text.length > 0 && text.length !== settingRow.modelData.length)
                                    onTextEdited: page.setEdit(settingRow.modelData.key, text, settingRow.modelData.secret ? "" : (settingRow.modelData.value || ""))
                                    ToolTip.visible: invalid && hovered
                                    ToolTip.text: "Exactly " + settingRow.modelData.length + " characters (" + text.length + " now)"
                                }
                                NxButton {
                                    visible: !!(settingRow.modelData.generated || settingRow.modelData.default !== null)
                                    text: settingRow.resetting ? "Undo" : (settingRow.modelData.generated ? "Generate" : "Default")
                                    enabled: !controller.busy
                                    onClicked: page.toggleReset(settingRow.modelData.key)
                                }
                            }
                        }
                        RowLayout {
                            NxButton {
                                text: "Save and recreate"
                                variant: "primary"
                                enabled: !!(page.settingsChanges.length && !controller.busy && !(d.op && d.op.running))
                                onClicked: confirm.ask("Change settings of " + page.app.name,
                                    "The new values are written to the app's .env and its containers are recreated (data volumes are kept). Sessions signed in to the app may end.",
                                    page.settingsChanges, "Save", false, () => controller.configure(page.app.id, page.edits, page.resets))
                            }
                            NxButton { text: "Discard"; enabled: page.settingsChanges.length > 0; onClicked: page.discardSettings() }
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
