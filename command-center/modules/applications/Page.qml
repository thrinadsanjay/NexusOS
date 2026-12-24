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
    readonly property var smokeStates: ["ollama", "cloud-desktop"]   // model checkboxes; sign-in details when installed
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
    onSettingsKeyChanged: { discardSettings(); showSecrets = false }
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
        recheck.restart()
    }
    function portOk(text) { return /^[0-9]+$/.test(text) && +text >= 1024 && +text <= 65535 }
    // the port an install would publish: the edited value, else the default
    function portOf(p) { return p.env && portOk(edits[p.env] || "") ? +edits[p.env] : p.host_port }
    readonly property bool editsValid: (d.settings || []).every(r => !r.port || edits[r.key] === undefined || portOk(edits[r.key]))
    Timer { id: recheck; interval: 400; onTriggered: if (page.app) controller.checkInstall(page.app.id, page.chosen, page.edits) }
    // settings split for display: ports (cards), plain values, passwords and keys (folded)
    function portOff(name) { return (d.components || []).some(c => chosen.indexOf(c.id) < 0 && c.ports.indexOf(name) >= 0) }
    readonly property var portRows: (d.settings || []).filter(r => r.port && !portOff(r.port))
    readonly property var configRows: (d.settings || []).filter(r => !r.port && !r.secret)
    readonly property var secretRows: (d.settings || []).filter(r => !r.port && r.secret)
    property bool showSecrets: false
    readonly property var readme: (d.readme && page.app && d.readme.for === page.app.id) ? d.readme : ({ loading: true })
    readonly property var links: readme.links || ({})
    // the README's HTML with this theme's colours and code font
    readonly property string readmeHtml: !readme.html ? "" : readme.html
        .replace(/@TEXT@/g, Theme.c.text).replace(/@MUTED@/g, Theme.c.textSecondary)
        .replace(/@ACCENT@/g, Theme.c.accent).replace(/@BORDER@/g, Theme.c.border)
        .replace(/@CODEBG@/g, Theme.c.surfaceElevated).replace(/@MONO@/g, Theme.monoFamily)
    readonly property var detailRows: {
        const a = app
        if (!a) return []
        const esc = t => String(t).replace(/&/g, "&amp;").replace(/</g, "&lt;")
        const rows = []
        if (links.repository) rows.push({ label: "Source", value: esc(links.repository.replace("https://", "")), link: links.repository })
        if (a.deployment && a.deployment.source_repo)
            rows.push({ label: "Release", value: a.deployment.source_ref.slice(0, 12), link: links.commit, mono: true })
        else if (a.deployment)
            rows.push({ label: "Release", value: "Container images only (" + a.version + ")" })
        rows.push({ label: "Category", value: a.category })
        if (a.status_reason) rows.push({ label: a.status === "experimental" ? "Why experimental" : "Status", value: a.status_reason })
        if (a.resources && a.resources.memory) rows.push({ label: "Memory", value: a.resources.memory })
        if ((a.ports || []).length) rows.push({ label: "Ports (127.0.0.1)", value: a.ports.map(p => (p.label || p.name) + " " + p.host_port).join(" · ") })
        if (a.contract && (a.contract.capabilities || []).length) rows.push({ label: "Provides", value: a.contract.capabilities.join(", ") })
        if (a.dependencies && (a.dependencies.host_packages || []).length) rows.push({ label: "Needs on this computer", value: a.dependencies.host_packages.join(", "), mono: true })
        for (const n of (a.dependencies ? a.dependencies.notes || [] : [])) rows.push({ label: "Note", value: n })
        return rows
    }
    // Install dialog: AppArmor/SELinux confinement off for this app (explicit choice, off by default)
    property bool relaxConfinement: false
    readonly property var conf: d.confinement || ({})
    // usable when Docker here applies AppArmor or SELinux (or is not running yet), or to undo it
    readonly property bool confUsable: !!conf.relaxed || !conf.known || (conf.modules || []).length > 0
    function portLevel(r) {
        if (edits[r.key] !== undefined && !portOk(edits[r.key])) return "invalid"
        const s = (d.ports || {})[r.key]
        return s ? s.state : "free"
    }
    readonly property var portProblems: installed ? [] : portRows.filter(r => portLevel(r) !== "free")
    readonly property var otherDeps: (d.deps || []).filter(x => !/^port \d+ \(/.test(x) && x.indexOf("cannot both use port") < 0)
    readonly property string blocker: {
        if (portProblems.length) {
            const r = portProblems[0], lvl = portLevel(r)
            return lvl === "busy" ? "Port " + ((d.ports || {})[r.key] || {}).port + " (" + r.label + ") is in use"
                 : lvl === "duplicate" ? "Two ports use the same number" : r.label + ": a port from 1024 to 65535"
        }
        return otherDeps.length ? otherDeps[0] : ""
    }
    readonly property bool canInstall: !!((d.deps || []).length === 0 && portProblems.length === 0 && editsValid && !recheck.running && !controller.busy)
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
    function installLines() {
        if (!app || !app.deployment) return []
        return (d.setup || []).map(step => "First: " + step)
            .concat([webOff ? "Access: this computer only" : cap(accessSummary.replace("access: ", "")),
                "Ports: " + app.ports.filter(p => !portOff(p.name)).map(p => "127.0.0.1:" + portOf(p)).join(", "),
                app.deployment.source_repo ? "Release " + app.deployment.source_ref.slice(0, 12) + " from " + app.deployment.source_repo.replace("https://github.com/", "") : "Images only",
                "Memory: " + (app.resources.memory || "unknown")])
            .concat((d.components || []).map(c => c.label + ": " + (chosen.indexOf(c.id) >= 0 ? "yes" : "no")))
            .concat((d.replaces || []).map(n => "Replaces " + n + " (" + (webOff ? "its data is kept" : "its data is moved here") + ")"))
            .concat(Object.keys(edits).filter(k => !(d.settings || []).some(r => r.key === k && r.port)).map(k => "Your value for " + k))
            .concat(toAdd.map(n => "Download model: " + n))
            .concat(relaxConfinement && confUsable ? ["AppArmor/SELinux confinement: off for this application"] : [])
    }
    function doInstall() {
        controller.installWithAccess(app.id, toAdd, webOff ? "local" : accessMode, accessHost, chosen, accessMode === "external" || accessHttps, edits, relaxConfinement && confUsable)
    }


    // AppArmor/SELinux confinement for one application: on unless the user turns it off
    component ConfinementCard: Rectangle {
        id: cc
        property var host
        property bool relaxed: false
        property bool usable: true
        property string detail: ""
        signal toggledTo(bool relax)
        Layout.fillWidth: true
        implicitHeight: ccRow.implicitHeight + Theme.s3 * 2
        radius: Theme.radius
        color: Theme.c.background
        border.color: cc.relaxed ? Theme.c.warning : Theme.c.border
        RowLayout {
            id: ccRow
            anchors.fill: parent; anchors.margins: Theme.s3
            spacing: Theme.s3
            NxIcon { name: cc.relaxed ? "alert" : "shield"; size: 16; color: cc.relaxed ? Theme.c.warning : Theme.c.textSecondary; Layout.alignment: Qt.AlignTop }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 1
                Text { text: "Turn off AppArmor/SELinux for this application"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                Text {
                    text: cc.relaxed
                        ? "Off: a compromised container is held back only by Docker's other limits. Use it only for images that fail under confinement."
                        : cc.detail
                    color: cc.relaxed ? Theme.c.warning : Theme.c.textSecondary
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true
                }
            }
            Switch {
                objectName: "confinementSwitch"
                checked: cc.relaxed
                enabled: cc.usable
                onToggled: { const want = checked; checked = Qt.binding(() => cc.relaxed); cc.toggledTo(want) }
            }
        }
    }

    // a host port: its number, whether it is free, and the next free one when it is not
    component PortCard: Rectangle {
        id: pc
        property var host
        property var row
        readonly property string level: host.portLevel(row)
        readonly property var status: (host.d.ports || {})[row.key] || null
        readonly property bool showStatus: !host.installed || host.edits[row.key] !== undefined
        readonly property bool bad: showStatus && level !== "free"
        readonly property color tone: level === "free" ? Theme.c.positive : Theme.c.negative
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: pcCol.implicitHeight + Theme.s3 * 2
        radius: Theme.radius
        color: Theme.c.background
        border.color: bad ? Theme.c.negative : Theme.c.border
        ColumnLayout {
            id: pcCol
            anchors.fill: parent; anchors.margins: Theme.s3
            spacing: Theme.s2
            RowLayout {
                Layout.fillWidth: true
                Text { text: pc.row.label; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                Rectangle {
                    visible: pc.showStatus
                    implicitWidth: pillText.implicitWidth + 16; implicitHeight: 20; radius: 10
                    color: Qt.rgba(pc.tone.r, pc.tone.g, pc.tone.b, 0.14)
                    Text {
                        id: pillText
                        anchors.centerIn: parent
                        text: ({ free: "Free", busy: "In use", invalid: "1024–65535", duplicate: "Used twice" })[pc.level] || pc.level
                        color: pc.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s2
                NxTextField {
                    id: portField
                    Layout.fillWidth: true
                    text: pc.host.settingsRevision >= 0 ? (pc.row.value || "") : ""
                    font.family: Theme.monoFamily
                    inputMethodHints: Qt.ImhDigitsOnly
                    validator: RegularExpressionValidator { regularExpression: /[0-9]{0,5}/ }
                    invalid: pc.bad
                    onTextEdited: pc.host.setEdit(pc.row.key, text, pc.row.value || "")
                }
                NxButton {
                    objectName: "useFreePort"
                    visible: !!(pc.showStatus && pc.level === "busy" && pc.status && pc.status.suggest)
                    text: "Use " + (pc.status ? pc.status.suggest : "")
                    variant: "primary"
                    onClicked: { portField.text = String(pc.status.suggest); pc.host.setEdit(pc.row.key, portField.text, pc.row.value || "") }
                }
            }
            Text { text: pc.row.key; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall - 1 }
        }
    }
    // a value from the app's .env: a readable label, its variable name and the field
    component SettingField: ColumnLayout {
        id: sf
        property var host
        property var row
        readonly property bool resetting: host.resets.indexOf(row.key) >= 0
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        spacing: 3
        RowLayout {
            spacing: Theme.s2
            Text { text: sf.row.label || sf.row.key; color: Theme.c.text; font.family: sf.row.label ? Theme.fontFamily : Theme.monoFamily; font.weight: Font.DemiBold }
            Text { visible: !!sf.row.label; text: sf.row.key; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall - 1 }
        }
        Text { visible: !!sf.row.description; text: sf.row.description; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            NxTextField {
                Layout.fillWidth: true
                enabled: !sf.resetting
                echoMode: sf.row.secret ? TextInput.Password : TextInput.Normal
                text: sf.host.settingsRevision >= 0 && !sf.row.secret ? (sf.row.value || "") : ""
                placeholderText: sf.resetting ? (sf.row.generated ? "a new value is generated on save" : "back to " + (sf.row["default"] || "empty"))
                    : sf.row.secret ? (!sf.host.installed && sf.row.generated ? "Generated automatically" : sf.row.is_set ? "Hidden (type to replace)" : "Not set")
                    : (sf.row["default"] ? sf.row["default"] : "")
                invalid: !!(sf.row.length && text.length > 0 && text.length !== sf.row.length)
                onTextEdited: sf.host.setEdit(sf.row.key, text, sf.row.secret ? "" : (sf.row.value || ""))
                ToolTip.visible: invalid && hovered
                ToolTip.text: "Exactly " + sf.row.length + " characters (" + text.length + " now)"
            }
            NxButton {
                visible: !!(sf.host.installed && (sf.row.generated || sf.row["default"] !== null))
                text: sf.resetting ? "Undo" : (sf.row.generated ? "Generate" : "Default")
                onClicked: sf.host.toggleReset(sf.row.key)
            }
        }
    }
    // icon tile with a status dot at its corner (cards and the header)
    // "Added by you" / "Added for everyone" / "Edited" next to an application's name
    component OriginTag: Rectangle {
        id: otag
        property var app: null
        readonly property string label: !app ? "" : app.edited ? "Edited" : app.origin === "user" ? "Added by you" : app.origin === "system" ? "Added for everyone" : ""
        visible: label.length > 0
        implicitWidth: otText.implicitWidth + 14; implicitHeight: 18; radius: 5
        color: "transparent"
        border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.45)
        Text { id: otText; anchors.centerIn: parent; text: otag.label; color: Theme.c.accent; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold }
    }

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
        MenuItem { objectName: "editDefinition"; text: "Edit definition…"; enabled: !!appMenu.a && !appMenu.busy; onTriggered: controller.editApp(appMenu.a.id) }
        MenuItem { text: "Show files"; enabled: !!appMenu.a && appMenu.a.origin !== "builtin"; onTriggered: Qt.openUrlExternally("file://" + controller.filesDir(appMenu.a.id)) }
        MenuItem {
            text: appMenu.a && appMenu.a.origin === "system" ? "Only for me" : "Make available to all users"
            visible: !!appMenu.a && appMenu.a.origin !== "builtin"; height: visible ? implicitHeight : 0
            enabled: !appMenu.busy && (typeof App === "undefined" || App.canAdmin)
            onTriggered: controller.setScope(appMenu.a.id, appMenu.a.origin === "system" ? "user" : "system")
        }
        MenuItem {
            id: removeItem
            text: appMenu.a && appMenu.a.edited ? "Restore original" : "Remove from list"
            visible: !!appMenu.a && appMenu.a.origin !== "builtin"; height: visible ? implicitHeight : 0
            enabled: !appMenu.busy && (!appMenu.inst || (appMenu.a && appMenu.a.edited))
            contentItem: Text { text: removeItem.text; color: Theme.c.negative; opacity: removeItem.enabled ? 1 : 0.4; font.family: Theme.fontFamily; verticalAlignment: Text.AlignVCenter }
            onTriggered: appMenu.a.edited
                ? confirm.ask("Restore " + appMenu.a.name, "Remove your changes to the definition and use the one that comes with NexusOS." + (appMenu.inst ? " The application keeps running with its current containers until it is updated." : ""), [], "Restore original", true, () => controller.removeAdded(appMenu.a.id))
                : confirm.ask("Remove " + appMenu.a.name, "Remove the application from the list. Its files in " + (appMenu.a.origin === "system" ? "/etc/nexusos/apps" : "your home folder") + " are deleted; nothing is installed, so nothing else changes.", [], "Remove", true, () => controller.removeAdded(appMenu.a.id))
        }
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
            NxPageHeader {
                title: "Nexus Applications"
                NxButton {
                    objectName: "addAppButton"
                    variant: "primary"; iconName: "plus"; text: "Add"
                    implicitHeight: 30
                    onClicked: addDialog.startNew()
                }
            }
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
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.s2
                                Text { text: card.modelData.app.name; color: Theme.c.text; font.pixelSize: Theme.fontBody + 1; font.weight: Font.DemiBold; font.family: Theme.fontFamily; Layout.fillWidth: implicitWidth > width; Layout.maximumWidth: implicitWidth; elide: Text.ElideRight }
                                OriginTag { app: card.modelData.app }
                                Item { Layout.fillWidth: true }
                            }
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
                                OriginTag { app: page.app }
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
                        RowLayout {
                            visible: !!(page.app && !page.installed && page.blocker)
                            spacing: 6
                            NxIcon { name: "warn"; size: 15; color: Theme.c.warning }
                            Text { text: page.blocker; color: Theme.c.warning; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.maximumWidth: 300 }
                        }
                        NxButton {
                            objectName: "installButton"
                            text: "Install"; variant: "primary"; iconName: "download"
                            visible: !!(page.app && !page.installed && page.app.installable !== false && page.app.status !== "unavailable" && page.app.status !== "planned")
                            enabled: !controller.busy && !page.opRunning
                            onClicked: installDialog.start()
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
                    NxBanner {
                        kind: "error"
                        text: page.st && page.st.last_op && page.st.last_op.result === "failed" && !page.opRunning && page.st.status !== "running"
                            ? page.st.last_op.verb + " failed: " + page.st.last_op.message : ""
                    }
                    ColumnLayout {
                        id: compSlot
                        visible: page.installed
                        Layout.fillWidth: true
                        spacing: 0
                        ColumnLayout {
                            id: componentsSection
                            parent: page.installed ? compSlot : compTab
                            Layout.fillWidth: true
                            visible: (d.components || []).length > 0
                            spacing: Theme.s1
                            NxSectionTitle { visible: page.installed; text: "Components" }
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
                    }
                    // Access: local / private network / internet. Never by publishing container ports:
                    // other machines go through the Nexus Gateway (NGINX, HTTPS, access rules).
                    ColumnLayout {
                        id: accessSlot
                        visible: page.installed
                        Layout.fillWidth: true
                        spacing: 0
                        ColumnLayout {
                            id: accessSection
                            parent: page.installed ? accessSlot : accessTab
                            Layout.fillWidth: true
                            visible: !!(page.app && page.app.status !== "unavailable" && page.app.deployment && !page.webOff)
                            spacing: Theme.s2
                            NxSectionTitle { visible: page.installed; text: "Access" }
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
                        id: modelsSlot
                        visible: page.installed
                        Layout.fillWidth: true
                        spacing: 0
                        ColumnLayout {
                            id: modelsSection
                            parent: page.installed ? modelsSlot : modelsTab
                            Layout.fillWidth: true
                            visible: page.modelRows.length > 0
                            NxSectionTitle { visible: page.installed; text: "Models" }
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
                    }
                    // ports and settings: the variables the app's Compose files read, stored in its
                    // private .env. Before install they are tabs of the install dialog.
                    // sign-in details (contract.signin): read from the app's .env only when shown or copied
                    Rectangle {
                        id: signinCard
                        objectName: "appSignIn"
                        readonly property var spec: page.app && page.app.contract ? page.app.contract.signin : null
                        property var details: null  // set by Show; cleared by Hide and when another app is selected
                        readonly property var rows: {
                            if (!spec) return []
                            const shown = !!details && !details.error
                            const out = [
                                { label: "Username", field: "username", secret: false,
                                  value: shown ? details.username : (spec.username || "") },
                                { label: "Password", field: "password", secret: true, value: shown ? details.password : "" }
                            ]
                            const extra = spec.extra || []
                            for (let i = 0; i < extra.length; i++)
                                out.push({ label: extra[i].label, field: "extra:" + i, secret: true,
                                           value: shown ? details.extra[i].value : "" })
                            return out
                        }
                        visible: page.installed && !!spec
                        Layout.fillWidth: true
                        implicitHeight: signinCol.implicitHeight + Theme.s4 * 2
                        radius: Theme.radius
                        color: Theme.c.surface
                        border.color: Theme.c.border
                        Connections { target: page; function onAppChanged() { signinCard.details = null } }
                        ColumnLayout {
                            id: signinCol
                            anchors.fill: parent; anchors.margins: Theme.s4
                            spacing: Theme.s2
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.s3
                                NxIcon { name: "key"; size: 16; color: Theme.c.textSecondary }
                                Text { text: "Sign-in details"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; Layout.fillWidth: true }
                                NxButton {
                                    objectName: "signinShow"
                                    text: signinCard.details ? "Hide" : "Show"
                                    iconName: "eye"
                                    onClicked: signinCard.details = signinCard.details ? null : controller.signIn(page.app.id)
                                }
                            }
                            Repeater {
                                model: signinCard.rows
                                RowLayout {
                                    id: signinRow
                                    required property var modelData
                                    Layout.fillWidth: true
                                    spacing: Theme.s3
                                    Text { text: signinRow.modelData.label; color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 260; elide: Text.ElideRight }
                                    Text {
                                        Layout.fillWidth: true
                                        text: signinRow.modelData.value !== "" ? signinRow.modelData.value : (signinRow.modelData.secret || !signinCard.spec.username ? "••••••••••" : "")
                                        color: Theme.c.text; font.family: Theme.monoFamily; elide: Text.ElideRight
                                    }
                                    NxIconButton {
                                        iconName: "copy"; iconSize: 15; implicitWidth: 30; implicitHeight: 30
                                        tip: "Copy " + signinRow.modelData.label.toLowerCase()
                                        onClicked: controller.copySignIn(page.app.id, signinRow.modelData.field)
                                    }
                                }
                            }
                            Text {
                                visible: !!signinCard.details && !!signinCard.details.error
                                text: signinCard.details && signinCard.details.error ? signinCard.details.error : ""
                                color: Theme.c.negative; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                wrapMode: Text.WordWrap; Layout.fillWidth: true
                            }
                            Text {
                                visible: !!signinCard.spec && !!signinCard.spec.first_run_only
                                text: "Set when the app first started. Changing this password under Settings does not change the account: change it in the app."
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                wrapMode: Text.WordWrap; Layout.fillWidth: true
                            }
                        }
                    }
                    ColumnLayout {
                        id: portsSlot
                        visible: page.installed
                        Layout.fillWidth: true
                        spacing: 0
                        ColumnLayout {
                            id: portsSection
                            objectName: "appPorts"
                            parent: page.installed ? portsSlot : portsTab
                            Layout.fillWidth: true
                            visible: page.portRows.length > 0
                            spacing: Theme.s2
                            NxSectionTitle { visible: page.installed; text: "Ports" }
                            GridLayout {
                                Layout.fillWidth: true
                                columns: width > 700 ? 3 : width > 440 ? 2 : 1
                                columnSpacing: Theme.s3; rowSpacing: Theme.s3
                                Repeater {
                                    model: page.portRows
                                    PortCard { required property var modelData; host: page; row: modelData }
                                }
                            }
                            Text { text: "All ports listen on 127.0.0.1 only."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        }
                    }
                    ColumnLayout {
                        id: configSlot
                        visible: page.installed
                        Layout.fillWidth: true
                        spacing: 0
                        ColumnLayout {
                            id: configSection
                            objectName: "appSettings"
                            parent: page.installed ? configSlot : settingsTab
                            Layout.fillWidth: true
                            visible: page.configRows.length + page.secretRows.length > 0 || (page.installed && page.portRows.length > 0)
                            spacing: Theme.s3
                            NxSectionTitle { visible: page.installed; text: "Settings" }
                            GridLayout {
                                Layout.fillWidth: true
                                visible: page.configRows.length > 0
                                columns: width > 560 ? 2 : 1
                                columnSpacing: Theme.s5; rowSpacing: Theme.s3
                                Repeater {
                                    model: page.configRows
                                    SettingField { required property var modelData; host: page; row: modelData }
                                }
                            }
                            // passwords and keys: generated, so folded away until asked for
                            Rectangle {
                                objectName: "secretsToggle"
                                visible: page.secretRows.length > 0
                                Layout.fillWidth: true
                                implicitHeight: secretsRow.implicitHeight + Theme.s3 * 2
                                radius: Theme.radius
                                color: secretsHover.hovered ? Theme.c.surfaceElevated : Theme.c.background
                                border.color: Theme.c.border
                                RowLayout {
                                    id: secretsRow
                                    anchors.fill: parent; anchors.margins: Theme.s3
                                    spacing: Theme.s3
                                    NxIcon { name: "lock"; size: 16; color: Theme.c.textSecondary }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 1
                                        Text { text: "Passwords and keys"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                        Text {
                                            text: page.secretRows.length + (page.installed ? " values stored in the app's private settings file" : " values generated automatically")
                                            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                            elide: Text.ElideRight; Layout.fillWidth: true
                                        }
                                    }
                                    Text { text: page.showSecrets ? "Hide" : (page.installed ? "Change" : "Set your own"); color: Theme.c.accent; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                    NxIcon { name: page.showSecrets ? "chevdown" : "chevron"; size: 15; color: Theme.c.textSecondary }
                                }
                                HoverHandler { id: secretsHover; cursorShape: Qt.PointingHandCursor }
                                TapHandler { onTapped: page.showSecrets = !page.showSecrets }
                            }
                            GridLayout {
                                Layout.fillWidth: true
                                visible: page.showSecrets && page.secretRows.length > 0
                                columns: width > 560 ? 2 : 1
                                columnSpacing: Theme.s5; rowSpacing: Theme.s3
                                Repeater {
                                    model: page.secretRows
                                    SettingField { required property var modelData; host: page; row: modelData }
                                }
                            }
                            RowLayout {
                                visible: page.installed
                                NxButton {
                                    text: "Save and recreate"
                                    variant: "primary"
                                    enabled: !!(page.settingsChanges.length && page.editsValid && !controller.busy && !(d.op && d.op.running))
                                    onClicked: confirm.ask("Change settings of " + page.app.name,
                                        "The new values are written to the app's .env and its containers are recreated (data volumes are kept). Sessions signed in to the app may end.",
                                        page.settingsChanges, "Save", false, () => controller.configure(page.app.id, page.edits, page.resets))
                                }
                                NxButton { text: "Discard"; enabled: page.settingsChanges.length > 0; onClicked: page.discardSettings() }
                            }
                        }
                    }
                    ConfinementCard {
                        objectName: "appConfinement"
                        visible: page.installed && !!page.app && !!page.app.deployment
                        host: page
                        relaxed: !!page.conf.relaxed
                        usable: page.confUsable && !page.opRunning
                        detail: page.conf.text || ""
                        onToggledTo: relax => {
                            confirm.ask(relax ? "Turn off AppArmor/SELinux for " + page.app.name : "Turn AppArmor/SELinux back on for " + page.app.name,
                                relax ? "Its containers are recreated without AppArmor/SELinux confinement. Data volumes are kept."
                                      : "Its containers are recreated with confinement. Data volumes are kept.",
                                [], relax ? "Turn off" : "Turn on", relax, () => controller.setConfinement(page.app.id, relax))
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
                    // About: the README (release copy, or GitHub at the pinned commit) and the details
                    GridLayout {
                        id: aboutGrid
                        objectName: "appAbout"
                        visible: !!page.app
                        Layout.fillWidth: true
                        Layout.topMargin: page.installed ? Theme.s3 : Theme.s1
                        columns: width > 900 ? 2 : 1
                        columnSpacing: Theme.s4; rowSpacing: Theme.s4
                        Rectangle {
                            id: readmeCard
                            objectName: "readmeCard"
                            property bool expanded: false
                            readonly property real collapsedHeight: 560
                            readonly property bool isLong: readmeText.implicitHeight > collapsedHeight
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            Layout.row: aboutGrid.columns === 2 ? 0 : 1
                            Layout.column: 0
                            implicitHeight: readmeCol.implicitHeight + Theme.s4 * 2
                            radius: Theme.radius
                            color: Theme.c.background
                            border.color: Theme.c.border
                            Connections { target: page; function onAppChanged() { readmeCard.expanded = false } }
                            ColumnLayout {
                                id: readmeCol
                                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                                anchors.margins: Theme.s4
                                spacing: Theme.s3
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: Theme.s2
                                    NxIcon { name: "file"; size: 16; color: Theme.c.textSecondary }
                                    Text { text: "README"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                    Text {
                                        text: page.readme.source === "release" ? "from the installed release"
                                            : page.readme.source === "github" ? (page.links.commit ? "from GitHub at " + page.app.deployment.source_ref.slice(0, 7) : "from GitHub") : ""
                                        color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                        Layout.fillWidth: true; elide: Text.ElideRight
                                    }
                                    NxButton {
                                        visible: !!page.readme.url
                                        text: "Open on GitHub"; iconName: "external"
                                        onClicked: Qt.openUrlExternally(page.readme.url)
                                    }
                                }
                                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Theme.c.border }
                                Text {
                                    visible: !!page.readme.loading
                                    text: "Loading the README…"
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily
                                }
                                Text {
                                    visible: !page.readme.loading && !page.readme.text
                                    text: page.readme.url ? "The README could not be loaded (offline?)." : "This application has no README."
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily
                                    wrapMode: Text.WordWrap; Layout.fillWidth: true
                                }
                                Item {
                                    visible: !!page.readme.text
                                    Layout.fillWidth: true
                                    implicitHeight: readmeCard.isLong && !readmeCard.expanded ? readmeCard.collapsedHeight : readmeText.implicitHeight
                                    clip: true
                                    TextEdit {
                                        id: readmeText
                                        objectName: "readmeText"
                                        width: parent.width
                                        text: page.readme.html ? page.readmeHtml : (page.readme.text || "")
                                        textFormat: page.readme.html ? TextEdit.RichText : TextEdit.MarkdownText
                                        wrapMode: TextEdit.Wrap
                                        readOnly: true; selectByMouse: true
                                        color: Theme.c.text
                                        selectionColor: Theme.c.accent; selectedTextColor: Theme.c.textOnAccent
                                        font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                                        onLinkActivated: link => { if (/^https?:\/\//.test(link)) Qt.openUrlExternally(link) }
                                        HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor }
                                    }
                                    Rectangle {  // fades the cut-off end
                                        visible: readmeCard.isLong && !readmeCard.expanded
                                        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                                        height: 72
                                        gradient: Gradient {
                                            GradientStop { position: 0; color: Qt.rgba(Theme.c.background.r, Theme.c.background.g, Theme.c.background.b, 0) }
                                            GradientStop { position: 1; color: Theme.c.background }
                                        }
                                    }
                                }
                                NxButton {
                                    visible: readmeCard.isLong
                                    objectName: "readmeMore"
                                    text: readmeCard.expanded ? "Show less" : "Show all"
                                    iconName: readmeCard.expanded ? "up" : "chevdown"
                                    onClicked: readmeCard.expanded = !readmeCard.expanded
                                }
                            }
                        }
                        Rectangle {
                            objectName: "detailsCard"
                            Layout.preferredWidth: aboutGrid.columns === 2 ? 320 : -1
                            Layout.fillWidth: aboutGrid.columns === 1
                            Layout.alignment: Qt.AlignTop
                            Layout.row: 0
                            Layout.column: aboutGrid.columns === 2 ? 1 : 0
                            implicitHeight: detailsCol.implicitHeight + Theme.s4 * 2
                            radius: Theme.radius
                            color: Theme.c.background
                            border.color: Theme.c.border
                            ColumnLayout {
                                id: detailsCol
                                anchors.left: parent.left; anchors.right: parent.right; anchors.top: parent.top
                                anchors.margins: Theme.s4
                                spacing: Theme.s3
                                Text { text: "Details"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                Text {
                                    visible: !!(page.app && page.app.description)
                                    text: page.app ? page.app.description : ""
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                    wrapMode: Text.WordWrap; Layout.fillWidth: true
                                }
                                Repeater {
                                    model: page.detailRows
                                    ColumnLayout {
                                        required property var modelData
                                        Layout.fillWidth: true
                                        spacing: 2
                                        Text { text: parent.modelData.label; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                        Text {
                                            text: parent.modelData.link ? "<a href='" + parent.modelData.link + "'>" + parent.modelData.value + "</a>" : parent.modelData.value
                                            textFormat: parent.modelData.link ? Text.StyledText : Text.PlainText
                                            color: Theme.c.text; linkColor: Theme.c.accent
                                            font.family: parent.modelData.mono ? Theme.monoFamily : Theme.fontFamily
                                            wrapMode: Text.WordWrap; Layout.fillWidth: true
                                            onLinkActivated: link => Qt.openUrlExternally(link)
                                            HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    // Install: one dialog with a tab per decision (access, components, ports, settings, models)
    // and a review. Tabs can be visited in any order; Next walks them in order.
    AddAppDialog { id: addDialog; controller: page.controller }

    Dialog {
        id: installDialog
        objectName: "installDialog"
        parent: Overlay.overlay
        modal: true
        anchors.centerIn: parent
        width: Math.min((parent ? parent.width : 960) - 48, 880)
        height: Math.min((parent ? parent.height : 760) - 48, 680)
        padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius + 4; border.color: Theme.c.border }
        readonly property var allTabs: [
            { id: "access", title: "Access", show: !page.webOff },
            { id: "components", title: "Components", show: (d.components || []).length > 0 },
            { id: "ports", title: "Ports", show: page.portRows.length > 0 },
            { id: "settings", title: "Settings", show: page.configRows.length + page.secretRows.length > 0 },
            { id: "models", title: "Models", show: page.modelRows.length > 0 },
            { id: "review", title: "Review", show: true }
        ]
        readonly property var tabs: allTabs.filter(t => t.show)
        readonly property string current: (tabs[itabs.currentIndex] || {}).id || ""
        function start() { itabs.currentIndex = 0; page.relaxConfinement = false; recheck.restart(); open() }
        function go(id) { const i = tabs.findIndex(t => t.id === id); if (i >= 0) itabs.currentIndex = i }
        // the dialog closes by itself if the app gets installed meanwhile
        Connections { target: page; function onInstalledChanged() { if (page.installed) installDialog.close() } }
        contentItem: ColumnLayout {
            spacing: Theme.s3
            RowLayout {
                spacing: Theme.s3
                AppTile { glyph: page.app ? App.appGlyph(page.app.category) : "apps"; size: 44 }
                ColumnLayout {
                    spacing: 2
                    Layout.fillWidth: true
                    Text { text: page.app ? "Install " + page.app.name : ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle + 2; font.weight: Font.DemiBold }
                    Text {
                        text: page.app ? [page.app.version, page.app.resources.memory || ""].filter(x => x).join("  ·  ") : ""
                        color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true
                    }
                }
                NxIconButton { iconName: "x"; iconSize: 16; tip: "Close"; onClicked: installDialog.close() }
            }
            NxTabBar {
                id: itabs
                objectName: "installTabs"
                Layout.fillWidth: true
                tabs: installDialog.tabs.map(t => t.title)
                badges: installDialog.tabs.map(t => t.id === "ports" ? page.portProblems.length : t.id === "review" ? page.otherDeps.length : 0)
            }
            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: installDialog.allTabs.findIndex(t => t.id === installDialog.current)
                ScrollView { id: accessScroll; contentWidth: availableWidth; ColumnLayout { id: accessTab; width: accessScroll.availableWidth; spacing: Theme.s2 } }
                ScrollView { id: compScroll; contentWidth: availableWidth; ColumnLayout { id: compTab; width: compScroll.availableWidth; spacing: Theme.s2 } }
                ScrollView { id: portsScroll; contentWidth: availableWidth; ColumnLayout { id: portsTab; width: portsScroll.availableWidth; spacing: Theme.s2 } }
                ScrollView { id: settingsScroll; contentWidth: availableWidth; ColumnLayout { id: settingsTab; width: settingsScroll.availableWidth; spacing: Theme.s2 } }
                ScrollView { id: modelsScroll; contentWidth: availableWidth; ColumnLayout { id: modelsTab; width: modelsScroll.availableWidth; spacing: Theme.s2 } }
                ScrollView {
                    id: reviewScroll
                    contentWidth: availableWidth
                    ColumnLayout {
                        width: reviewScroll.availableWidth
                        spacing: Theme.s3
                        NxBanner { kind: "warning"; text: page.otherDeps.length ? "Cannot install yet:\n• " + page.otherDeps.join("\n• ") : "" }
                        Rectangle {
                            Layout.fillWidth: true
                            implicitHeight: reviewCol.implicitHeight + Theme.s4 * 2
                            radius: Theme.radius
                            color: Theme.c.background
                            border.color: Theme.c.border
                            ColumnLayout {
                                id: reviewCol
                                anchors.fill: parent; anchors.margins: Theme.s4
                                spacing: Theme.s2
                                Repeater {
                                    model: installDialog.visible ? page.installLines() : []
                                    RowLayout {
                                        required property string modelData
                                        Layout.fillWidth: true
                                        spacing: Theme.s2
                                        NxIcon { name: "check"; size: 15; color: Theme.c.accent; Layout.alignment: Qt.AlignTop }
                                        Text { text: parent.modelData; color: Theme.c.text; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                    }
                                }
                            }
                        }
                        ConfinementCard {
                            objectName: "installConfinement"
                            host: page
                            relaxed: page.relaxConfinement && page.confUsable
                            usable: page.confUsable
                            detail: page.conf.text || ""
                            onToggledTo: relax => page.relaxConfinement = relax
                        }
                        Text {
                            text: "Secrets are written to a private settings file (mode 600). Nothing is published beyond 127.0.0.1 without a Gateway route you approve."
                            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s2
                NxIcon { visible: !!page.blocker; name: "warn"; size: 15; color: Theme.c.warning }
                Text {
                    text: page.blocker
                    color: Theme.c.warning; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                    elide: Text.ElideRight; Layout.fillWidth: true
                    TapHandler { onTapped: installDialog.go(page.portProblems.length ? "ports" : "review") }
                }
                NxButton { text: "Cancel"; onClicked: installDialog.close() }
                NxButton { visible: itabs.currentIndex > 0; text: "Back"; onClicked: itabs.currentIndex-- }
                NxButton {
                    visible: itabs.currentIndex < installDialog.tabs.length - 1
                    text: "Next"; variant: "primary"
                    enabled: !(installDialog.current === "ports" && page.portProblems.length)
                    onClicked: itabs.currentIndex++
                }
                NxButton {
                    objectName: "confirmInstall"
                    visible: itabs.currentIndex === installDialog.tabs.length - 1
                    text: "Install"; iconName: "download"; variant: "primary"
                    enabled: page.canInstall
                    onClicked: { page.doInstall(); installDialog.close() }
                }
            }
        }
    }
}
