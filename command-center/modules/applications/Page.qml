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
            NxPageHeader { title: "Nexus Applications"; subtitle: "Optional, independently deployed apps. Nothing is installed automatically." }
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
                    implicitHeight: 92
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
                        Text { text: modelData.app.summary; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true; maximumLineCount: 2; elide: Text.ElideRight }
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
                    Text { text: page.app ? page.app.description || page.app.summary : ""; wrapMode: Text.WordWrap; color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true }
                    NxBanner { kind: page.app && page.app.status === "unavailable" ? "error" : "warning"; text: page.app && page.app.status !== "available" ? page.app.status_reason : "" }
                    NxBanner { kind: "warning"; text: (d.deps || []).length ? "Cannot install yet:\n• " + d.deps.join("\n• ") : "" }
                    NxBanner { kind: "info"; text: !(page.st && page.st.installed) && (d.setup || []).length ? "Install will also set up this computer:\n• " + d.setup.join("\n• ") : "" }
                    RowLayout {
                        visible: !!(page.app && page.app.status !== "unavailable")
                        NxButton { text: "Install"; variant: "primary"; visible: !!(!(page.st && page.st.installed)); enabled: !!((d.deps || []).length === 0 && !controller.busy)
                            onClicked: confirm.ask("Install " + page.app.name, "NexusOS will fetch the pinned version, generate secrets into a private .env file (mode 600), publish ports on 127.0.0.1 only and start the Compose project.",
                                (d.setup || []).map(step => "first: " + step).concat(["project: " + page.app.deployment.project, page.app.deployment.source_repo ? "source: " + page.app.deployment.source_repo + " @ " + page.app.deployment.source_ref.slice(0, 12) : "images only", "ports: " + page.app.ports.map(p => "127.0.0.1:" + p.host_port).join(", "), "memory: " + (page.app.resources.memory || "unknown")]).concat(page.toAdd.map(n => "download model: " + n)), "Install", false, () => controller.installWith(page.app.id, page.toAdd)) }
                        NxButton { text: "Open in window"; variant: "primary"; iconName: "popout"; visible: !!(page.st && page.st.installed && page.app.gateway && page.st.urls.length); onClicked: App.openWindow("app", page.app.id) }
                        NxButton { text: "Start"; visible: !!(page.st && page.st.installed); onClicked: controller.action(page.app.id, "start") }
                        NxButton { text: "Stop"; visible: !!(page.st && page.st.installed); onClicked: controller.action(page.app.id, "stop") }
                        NxButton { text: "Restart"; visible: !!(page.st && page.st.installed); onClicked: controller.action(page.app.id, "restart") }
                        NxButton { text: "Update"; visible: !!(page.st && page.st.installed); onClicked: confirm.ask("Update " + page.app.name, "Re-deploy at the version pinned in the registry (" + page.app.version + ").", [], "Update", false, () => controller.update(page.app.id)) }
                        NxButton { text: "Logs"; visible: !!(page.st && page.st.installed); onClicked: controller.logs(page.app.id) }
                        NxButton { text: "Back up"; visible: !!(page.st && page.st.installed); onClicked: controller.backup(page.app.id) }
                        NxButton { text: "Uninstall"; variant: "danger"; visible: !!(page.st && page.st.installed); onClicked: confirm.ask("Uninstall " + page.app.name, "Stop and remove the containers. Data volumes and configuration are kept (delete them with: nexus apps uninstall " + page.app.id + " --delete-data).", [], "Uninstall", true, token => controller.uninstall(page.app.id, false)) }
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
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            color: Theme.c.textSecondary
                            font.family: Theme.fontFamily
                            font.pixelSize: Theme.fontSmall
                            text: "Stored in ~/.local/share/nexusos/apps/" + (page.app ? page.app.id : "") + "/.env (mode 600). Saving recreates the containers with the new values. Secret values are never shown: type a new one to replace it."
                        }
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
                    // progress of an install or a model change: step, percentage, live output (kept after it ends)
                    ColumnLayout {
                        Layout.fillWidth: true
                        visible: !!(d.op && page.app && d.op.app === page.app.id)
                        Text { text: d.op ? (d.op.running ? (d.op.title || "Installing") + " — " : (d.op.title === "Updating models" ? "Models: " : "Install: ")) + d.op.step + (d.op.detail && d.op.running && d.op.percent >= 0 ? " — " + d.op.detail : "") : ""; color: d.op && String(d.op.step).startsWith("failed") ? Theme.c.negative : Theme.c.text; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        NxProgress { Layout.fillWidth: true; levels: false; value: d.op && d.op.percent >= 0 ? d.op.percent / 100 : 0; indeterminate: !!(d.op && d.op.running && d.op.percent < 0) }
                        NxLogView { text: d.op ? d.op.log : ""; Layout.fillWidth: true; Layout.preferredHeight: 220 }
                    }
                    RowLayout {
                        visible: !!(page.st && page.st.installed)
                        Text { text: page.st ? "Health: " + (page.st.health || "n/a") : ""; color: Theme.c.text; font.family: Theme.fontFamily }
                        Repeater { model: page.st ? page.st.urls : []; Text { required property string modelData; text: "<a href='" + modelData + "'>" + modelData + "</a>"; onLinkActivated: link => Qt.openUrlExternally(link); color: Theme.c.accent; linkColor: Theme.c.accent; font.family: Theme.fontFamily } }
                        NxButton { text: "Propose gateway route"; visible: !!(page.app && !!page.app.gateway); onClicked: controller.proposeRoute(page.app.id) }
                    }
                    NxTable {
                        visible: !!(page.st && page.st.installed)
                        Layout.fillWidth: true
                        Layout.preferredHeight: 140
                        rows: page.st ? page.st.services : []
                        columns: [{ title: "Service", role: "name", width: 0.4 }, { title: "State", role: "state", width: 0.3 }, { title: "Health", role: "health", width: 0.3 }]
                    }
                    NxSectionTitle { text: "Integration contract" }
                    NxFormRow { label: "Authentication"; Text { text: page.app ? page.app.contract.authentication : ""; color: Theme.c.text; font.family: Theme.fontFamily } }
                    NxFormRow { label: "UI integration"; Text { text: page.app ? (page.app.contract.embed === "window" ? "separate window (browser fallback)" : page.app.contract.embed) : ""; color: Theme.c.text; font.family: Theme.fontFamily } }
                    NxFormRow { label: "Capabilities"; Text { text: page.app ? page.app.contract.capabilities.join(", ") : ""; wrapMode: Text.WordWrap; color: Theme.c.text; font.family: Theme.fontFamily; width: 400 } }
                    NxFormRow { label: "Gateway"; Text { text: page.app && page.app.gateway ? page.app.gateway.suggested_hostname + " → 127.0.0.1:" + page.app.gateway.backend_port : "—"; color: Theme.c.text; font.family: Theme.fontFamily } }
                    NxFormRow { label: "Source"; Text { text: page.app && page.app.homepage ? "<a href='" + page.app.homepage + "'>" + page.app.homepage + "</a>" : "—"; onLinkActivated: link => Qt.openUrlExternally(link); color: Theme.c.accent; linkColor: Theme.c.accent; font.family: Theme.fontFamily } }
                    Repeater { model: page.app ? page.app.dependencies.notes : []; Text { required property string modelData; text: "• " + modelData; color: Theme.c.textSecondary; wrapMode: Text.WordWrap; Layout.fillWidth: true; font.family: Theme.fontFamily } }
                    NxLogView { visible: !!((d.logs || "").length > 0); text: d.logs || ""; Layout.fillWidth: true; Layout.preferredHeight: 220 }
                }
            }
        }
    }
}
