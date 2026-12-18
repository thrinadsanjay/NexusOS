import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

// Compose editor: a form per service (Visual), the file itself (YAML) and Preview & Apply.
// The form works on a local copy of the controller's model; switching tabs (or "Update YAML")
// writes it into the YAML through the controller, which changes only the fields the form edits.
Item {
    id: ed
    property var controller
    property var confirm
    readonly property var e: controller && controller.data.editor ? controller.data.editor : null

    property var form: ({ services: [], networks: [], volumes: [] })
    property int rev: 0          // bump to rebuild lists after adding/removing rows
    property bool formDirty: false
    property bool yamlDirty: false
    property int sel: 0
    readonly property var svc: form.services.length > 0 ? form.services[Math.min(sel, form.services.length - 1)] : null
    readonly property string modelKey: e ? JSON.stringify(e.model) : ""
    onModelKeyChanged: if (e) { form = JSON.parse(JSON.stringify(e.model)); formDirty = false; rev++ }
    onEChanged: if (e && yamlArea.text !== e.text && !yamlArea.activeFocus) yamlArea.text = e.text

    function touch() { formDirty = true }
    function changed() { formDirty = true; rev++ }
    function pushForm() { if (formDirty) { controller.editorApplyForm(JSON.stringify(form)); formDirty = false } }
    function pushYaml() { if (yamlDirty) { controller.editorSetText(yamlArea.text); yamlDirty = false } }
    function imageName(img) { const i = img.lastIndexOf(":"); return i > img.lastIndexOf("/") ? img.slice(0, i) : img }
    function imageTag(img) { const i = img.lastIndexOf(":"); return i > img.lastIndexOf("/") ? img.slice(i + 1) : "" }
    function esc(t) { return t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
    function diffHtml(text) {
        return "<pre style='margin:0'>" + text.split("\n").map(l => {
            const c = l.startsWith("+++") || l.startsWith("---") ? Theme.c.textSecondary
                    : l.startsWith("+") ? Theme.c.positive : l.startsWith("-") ? Theme.c.negative
                    : l.startsWith("@@") ? Theme.c.accent : Theme.c.text
            return "<span style='color:" + c + "'>" + esc(l) + "</span>"
        }).join("\n") + "</pre>"
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: Theme.s2

        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            NxIcon { name: "docker"; size: 20; color: Theme.c.accent }
            ColumnLayout {
                spacing: 0
                Layout.fillWidth: true
                Text { text: e ? "Edit " + (e.app_name || e.project) : ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
                Text {
                    text: e ? (e.app_id ? "Changes on top of the application's release files (kept on updates): " : "") + e.target + (e.exists ? "" : "  (new file)") : ""
                    color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideMiddle; Layout.fillWidth: true
                }
            }
            NxButton { text: "Revert"; enabled: !!e && e.text !== (e.original || e.text) ; onClicked: { yamlArea.text = e.original; ed.yamlDirty = false; controller.editorRevert() } }
            NxButton { text: "Close"; onClicked: controller.closeEditor() }
        }
        NxBanner { kind: "error"; text: e && e.parse_error ? e.parse_error : "" }
        NxBanner { kind: "warning"; text: e && !e.writable ? "You cannot write this file (owned by another user). The Command Center never edits it with sudo." : "" }
        NxBanner { kind: "error"; text: e && (e.problems || []).length ? "To fix before applying:\n• " + e.problems.join("\n• ") : "" }
        NxBanner { kind: "warning"; text: e && (e.warnings || []).length ? "• " + e.warnings.join("\n• ") : "" }
        NxBanner { kind: "info"; text: e && e.loopback_only ? "Ports of Nexus Applications stay on 127.0.0.1; reach them from other machines through the Gateway (Access on the application's card)." : "" }

        NxTabBar {
            id: edTabs
            objectName: "composeEditorTabs"
            Layout.fillWidth: true
            tabs: ["Visual", "YAML", "Preview & Apply"]
            property int last: 0
            onCurrentIndexChanged: {
                if (last === 0) ed.pushForm()
                if (last === 1) ed.pushYaml()
                if (currentIndex === 2) controller.editorPreview()
                last = currentIndex
            }
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: edTabs.currentIndex

            // ------------------------------------------------ Visual
            RowLayout {
                spacing: Theme.s3
                // services, networks, volumes
                ColumnLayout {
                    Layout.preferredWidth: 230
                    Layout.maximumWidth: 230
                    Layout.fillHeight: true
                    spacing: Theme.s1
                    NxSectionTitle { text: "Services" }
                    Repeater {
                        model: (ed.rev, ed.form.services.length)
                        ItemDelegate {
                            required property int index
                            Layout.fillWidth: true
                            height: 34
                            highlighted: index === ed.sel
                            onClicked: ed.sel = index
                            contentItem: RowLayout {
                                spacing: Theme.s2
                                NxIcon { name: "box"; size: 15; color: parent.parent.highlighted ? Theme.c.accent : Theme.c.textSecondary }
                                Text { text: (ed.rev, ed.form.services[parent.parent.index] ? ed.form.services[parent.parent.index].name : ""); color: Theme.c.text; font.family: Theme.fontFamily; elide: Text.ElideRight; Layout.fillWidth: true }
                            }
                            background: Rectangle { radius: Theme.radiusSmall; color: parent.highlighted ? Theme.c.backgroundSecondary : parent.hovered ? Theme.c.surfaceElevated : "transparent" }
                        }
                    }
                    NxButton {
                        text: "Add service"; iconName: "plus"; Layout.fillWidth: true
                        onClicked: {
                            ed.form.services.push({ name: "service" + (ed.form.services.length + 1), original: "", image: "", container_name: "", restart: "unless-stopped",
                                command: "", entrypoint: "", environment: [], ports: [], volumes: [], networks: [], depends_on: [],
                                healthcheck: { enabled: false, test: "", interval: "", timeout: "", retries: "", start_period: "" }, cpus: "", memory: "", labels: [] })
                            ed.sel = ed.form.services.length - 1; ed.changed()
                        }
                    }
                    NxSectionTitle { text: "Networks"; Layout.topMargin: Theme.s3 }
                    Repeater {
                        model: (ed.rev, ed.form.networks.length)
                        RowLayout {
                            required property int index
                            Layout.fillWidth: true
                            NxIcon { name: "network"; size: 14 }
                            Text { text: (ed.rev, ed.form.networks[parent.index].name) + (ed.form.networks[parent.index].external ? "  (external)" : ""); color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                            NxIconButton { iconName: "x"; iconSize: 13; implicitWidth: 24; implicitHeight: 24; tip: "Remove the network (and detach its services)"
                                onClicked: { const n = ed.form.networks[parent.index].name; ed.form.networks.splice(parent.index, 1); ed.form.services.forEach(s => s.networks = s.networks.filter(x => x !== n)); ed.changed() } }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        NxTextField { id: newNet; Layout.fillWidth: true; placeholderText: "new network" }
                        NxIconButton { iconName: "plus"; tip: "Create the network"; enabled: newNet.text.length > 0
                            onClicked: { ed.form.networks.push({ name: newNet.text.trim(), external: false }); newNet.text = ""; ed.changed() } }
                    }
                    NxSectionTitle { text: "Named volumes"; Layout.topMargin: Theme.s3 }
                    Repeater {
                        model: (ed.rev, ed.form.volumes.length)
                        RowLayout {
                            required property int index
                            Layout.fillWidth: true
                            NxIcon { name: "disk"; size: 14 }
                            Text { text: (ed.rev, ed.form.volumes[parent.index].name); color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                            NxIconButton { iconName: "x"; iconSize: 13; implicitWidth: 24; implicitHeight: 24; tip: "Remove from the file (the data stays in Docker)"
                                onClicked: { ed.form.volumes.splice(parent.index, 1); ed.changed() } }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        NxTextField { id: newVol; Layout.fillWidth: true; placeholderText: "new volume" }
                        NxIconButton { iconName: "plus"; tip: "Declare the volume"; enabled: newVol.text.length > 0
                            onClicked: { ed.form.volumes.push({ name: newVol.text.trim(), external: false }); newVol.text = ""; ed.changed() } }
                    }
                    Item { Layout.fillHeight: true }
                    NxButton { text: "Update YAML"; variant: "primary"; Layout.fillWidth: true; enabled: ed.formDirty; onClicked: ed.pushForm() }
                }

                // the selected service
                ScrollView {
                    id: formScroll
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    contentWidth: availableWidth
                    clip: true
                    ColumnLayout {
                        width: formScroll.availableWidth - Theme.s3
                        spacing: Theme.s2
                        visible: !!ed.svc
                        Text { visible: !!ed.svc && ed.svc.build; text: "This service is built from source (build:); edit the build section in YAML."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 4
                            columnSpacing: Theme.s3
                            rowSpacing: Theme.s2
                            Text { text: "Service name"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { Layout.fillWidth: true; text: (ed.rev, ed.svc ? ed.svc.name : ""); onTextEdited: { ed.svc.name = text.trim(); ed.touch() } }
                            Text { text: "Container name"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { Layout.fillWidth: true; placeholderText: "chosen by Compose"; text: (ed.rev, ed.svc ? ed.svc.container_name : ""); onTextEdited: { ed.svc.container_name = text.trim(); ed.touch() } }
                            Text { text: "Image"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { id: imgName; Layout.fillWidth: true; font.family: Theme.monoFamily; placeholderText: "e.g. nginx or ghcr.io/org/app"; text: (ed.rev, ed.svc ? ed.imageName(ed.svc.image) : ""); onTextEdited: { ed.svc.image = text.trim() + (imgTag.text ? ":" + imgTag.text.trim() : ""); ed.touch() } }
                            Text { text: "Tag / version"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { id: imgTag; Layout.fillWidth: true; font.family: Theme.monoFamily; placeholderText: "latest"; text: (ed.rev, ed.svc ? ed.imageTag(ed.svc.image) : ""); onTextEdited: { ed.svc.image = imgName.text.trim() + (text ? ":" + text.trim() : ""); ed.touch() } }
                            Text { text: "Restart"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            ComboBox {
                                Layout.fillWidth: true
                                model: ["", "no", "always", "on-failure", "unless-stopped"]
                                displayText: currentText || "(Compose default: no)"
                                currentIndex: (ed.rev, ed.svc ? Math.max(0, model.indexOf(ed.svc.restart)) : 0)
                                onActivated: { ed.svc.restart = currentText; ed.touch() }
                            }
                            Text { text: "CPUs / memory"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            RowLayout {
                                Layout.fillWidth: true
                                NxTextField { Layout.fillWidth: true; placeholderText: "e.g. 1.5"; text: (ed.rev, ed.svc ? ed.svc.cpus : ""); onTextEdited: { ed.svc.cpus = text.trim(); ed.touch() } }
                                NxTextField { Layout.fillWidth: true; placeholderText: "e.g. 512m"; text: (ed.rev, ed.svc ? ed.svc.memory : ""); onTextEdited: { ed.svc.memory = text.trim(); ed.touch() } }
                            }
                            Text { text: "Command"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { Layout.fillWidth: true; font.family: Theme.monoFamily; placeholderText: "image default"; text: (ed.rev, ed.svc ? ed.svc.command : ""); onTextEdited: { ed.svc.command = text; ed.touch() } }
                            Text { text: "Entrypoint"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { Layout.fillWidth: true; font.family: Theme.monoFamily; placeholderText: "image default"; text: (ed.rev, ed.svc ? ed.svc.entrypoint : ""); onTextEdited: { ed.svc.entrypoint = text; ed.touch() } }
                        }

                        // environment
                        RowLayout {
                            Layout.fillWidth: true
                            NxSectionTitle { text: "Environment variables"; Layout.fillWidth: true }
                            NxButton { text: "Add variable"; iconName: "plus"; onClicked: { ed.svc.environment.push({ key: "", value: "", secret: false }); ed.changed() } }
                        }
                        Repeater {
                            model: (ed.rev, ed.svc ? ed.svc.environment.length : 0)
                            RowLayout {
                                id: envRow
                                required property int index
                                readonly property var row: ed.svc ? ed.svc.environment[index] : null
                                Layout.fillWidth: true
                                NxTextField { Layout.preferredWidth: 240; font.family: Theme.monoFamily; placeholderText: "NAME"; text: (ed.rev, envRow.row ? envRow.row.key : ""); onTextEdited: { envRow.row.key = text.trim(); ed.touch() } }
                                NxTextField {
                                    Layout.fillWidth: true
                                    font.family: Theme.monoFamily
                                    echoMode: envRow.row && envRow.row.secret ? TextInput.Password : TextInput.Normal
                                    placeholderText: envRow.row && envRow.row.secret ? "hidden (type to replace)" : "value or ${VARIABLE}"
                                    text: (ed.rev, envRow.row && !envRow.row.secret ? envRow.row.value : "")
                                    onTextEdited: { envRow.row.value = text; ed.touch() }
                                }
                                NxIconButton { iconName: "x"; iconSize: 14; tip: "Remove"; onClicked: { ed.svc.environment.splice(envRow.index, 1); ed.changed() } }
                            }
                        }
                        Text { visible: !!ed.svc && ed.svc.env_file && ed.svc.env_file.length > 0; text: ed.svc && ed.svc.env_file ? "Also reads: " + ed.svc.env_file.join(", ") + " (values not shown)" : ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }

                        // ports and volumes: same row editor
                        Repeater {
                            model: [
                                { field: "ports", title: "Ports", hint: "127.0.0.1:8080:80   (host address:host port:container port)", add: "Add port" },
                                { field: "volumes", title: "Volumes and bind mounts", hint: "data:/var/lib/app   or   ./config:/etc/app:ro", add: "Add volume" }
                            ]
                            ColumnLayout {
                                id: listSec
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: Theme.s1
                                RowLayout {
                                    Layout.fillWidth: true
                                    NxSectionTitle { text: listSec.modelData.title; Layout.fillWidth: true }
                                    NxButton { text: listSec.modelData.add; iconName: "plus"; onClicked: { ed.svc[listSec.modelData.field].push({ text: "", editable: true }); ed.changed() } }
                                }
                                Repeater {
                                    model: (ed.rev, ed.svc ? ed.svc[listSec.modelData.field].length : 0)
                                    RowLayout {
                                        id: itemRow
                                        required property int index
                                        readonly property var item: ed.svc ? ed.svc[listSec.modelData.field][index] : null
                                        Layout.fillWidth: true
                                        NxTextField {
                                            Layout.fillWidth: true
                                            font.family: Theme.monoFamily
                                            readOnly: !!itemRow.item && itemRow.item.editable === false
                                            placeholderText: listSec.modelData.hint
                                            text: (ed.rev, itemRow.item ? itemRow.item.text : "")
                                            onTextEdited: { itemRow.item.text = text; ed.touch() }
                                            ToolTip.visible: readOnly && hovered
                                            ToolTip.text: "Long syntax: edit it in YAML"
                                        }
                                        NxIconButton { iconName: "x"; iconSize: 14; tip: "Remove"; onClicked: { ed.svc[listSec.modelData.field].splice(itemRow.index, 1); ed.changed() } }
                                    }
                                }
                            }
                        }

                        // networks and depends_on as checkboxes
                        NxSectionTitle { text: "Networks of this service" }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Theme.s3
                            Repeater {
                                model: (ed.rev, ed.form.networks.map(n => n.name))
                                CheckBox {
                                    required property string modelData
                                    text: modelData
                                    checked: (ed.rev, !!ed.svc && ed.svc.networks.indexOf(modelData) >= 0)
                                    onToggled: { ed.svc.networks = checked ? ed.svc.networks.concat([modelData]) : ed.svc.networks.filter(n => n !== modelData); ed.touch() }
                                }
                            }
                            Text { visible: ed.form.networks.length === 0; text: "Only the project's default network. Create one on the left to attach services to it."; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                        }
                        NxSectionTitle { text: "Starts after" }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Theme.s3
                            Repeater {
                                model: (ed.rev, ed.form.services.filter(s => ed.svc && s !== ed.svc).map(s => s.name))
                                CheckBox {
                                    required property string modelData
                                    text: modelData
                                    checked: (ed.rev, !!ed.svc && ed.svc.depends_on.indexOf(modelData) >= 0)
                                    onToggled: { ed.svc.depends_on = checked ? ed.svc.depends_on.concat([modelData]) : ed.svc.depends_on.filter(n => n !== modelData); ed.touch() }
                                }
                            }
                        }

                        // health check
                        RowLayout {
                            Layout.fillWidth: true
                            NxSectionTitle { text: "Health check"; Layout.fillWidth: true }
                            Switch { checked: (ed.rev, !!ed.svc && ed.svc.healthcheck.enabled); onToggled: { ed.svc.healthcheck.enabled = checked; ed.changed() } }
                        }
                        GridLayout {
                            visible: (ed.rev, !!ed.svc && ed.svc.healthcheck.enabled)
                            Layout.fillWidth: true
                            columns: 4
                            columnSpacing: Theme.s3
                            Text { text: "Test (shell)"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            NxTextField { Layout.columnSpan: 3; Layout.fillWidth: true; font.family: Theme.monoFamily; placeholderText: "curl -fsS http://localhost:8080/health"; text: (ed.rev, ed.svc ? ed.svc.healthcheck.test : ""); onTextEdited: { ed.svc.healthcheck.test = text; ed.touch() } }
                            Text { text: "Interval / timeout"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            RowLayout {
                                Layout.fillWidth: true
                                NxTextField { Layout.fillWidth: true; placeholderText: "30s"; text: (ed.rev, ed.svc ? ed.svc.healthcheck.interval : ""); onTextEdited: { ed.svc.healthcheck.interval = text.trim(); ed.touch() } }
                                NxTextField { Layout.fillWidth: true; placeholderText: "5s"; text: (ed.rev, ed.svc ? ed.svc.healthcheck.timeout : ""); onTextEdited: { ed.svc.healthcheck.timeout = text.trim(); ed.touch() } }
                            }
                            Text { text: "Retries / start period"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            RowLayout {
                                Layout.fillWidth: true
                                NxTextField { Layout.fillWidth: true; placeholderText: "3"; text: (ed.rev, ed.svc ? ed.svc.healthcheck.retries : ""); onTextEdited: { ed.svc.healthcheck.retries = text.trim(); ed.touch() } }
                                NxTextField { Layout.fillWidth: true; placeholderText: "30s"; text: (ed.rev, ed.svc ? ed.svc.healthcheck.start_period : ""); onTextEdited: { ed.svc.healthcheck.start_period = text.trim(); ed.touch() } }
                            }
                        }

                        // labels
                        RowLayout {
                            Layout.fillWidth: true
                            NxSectionTitle { text: "Labels"; Layout.fillWidth: true }
                            NxButton { text: "Add label"; iconName: "plus"; onClicked: { ed.svc.labels.push({ key: "", value: "" }); ed.changed() } }
                        }
                        Repeater {
                            model: (ed.rev, ed.svc ? ed.svc.labels.length : 0)
                            RowLayout {
                                id: labelRow
                                required property int index
                                readonly property var row: ed.svc ? ed.svc.labels[index] : null
                                Layout.fillWidth: true
                                NxTextField { Layout.preferredWidth: 240; font.family: Theme.monoFamily; placeholderText: "com.example.key"; text: (ed.rev, labelRow.row ? labelRow.row.key : ""); onTextEdited: { labelRow.row.key = text.trim(); ed.touch() } }
                                NxTextField { Layout.fillWidth: true; font.family: Theme.monoFamily; text: (ed.rev, labelRow.row ? labelRow.row.value : ""); onTextEdited: { labelRow.row.value = text; ed.touch() } }
                                NxIconButton { iconName: "x"; iconSize: 14; tip: "Remove"; onClicked: { ed.svc.labels.splice(labelRow.index, 1); ed.changed() } }
                            }
                        }
                        NxButton {
                            Layout.topMargin: Theme.s3
                            text: "Remove this service"
                            variant: "danger"
                            onClicked: {
                                const gone = ed.svc.name
                                ed.form.services.splice(ed.sel, 1)
                                ed.form.services.forEach(s => s.depends_on = s.depends_on.filter(d => d !== gone))
                                ed.sel = Math.max(0, ed.sel - 1); ed.changed()
                            }
                        }
                        Item { height: Theme.s4 }
                    }
                }
            }

            // ------------------------------------------------ YAML
            ColumnLayout {
                spacing: Theme.s2
                Text { text: "The file as it will be written. Checks update when you leave this tab."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: Theme.c.background
                    radius: Theme.radiusSmall
                    border.color: yamlArea.activeFocus ? Theme.c.accent : Theme.c.border
                    ScrollView {
                        anchors.fill: parent
                        anchors.margins: Theme.s2
                        TextArea {
                            id: yamlArea
                            font.family: Theme.monoFamily
                            font.pixelSize: Theme.fontSmall + 1
                            color: Theme.c.text
                            selectByMouse: true
                            wrapMode: TextEdit.NoWrap
                            tabStopDistance: 16
                            background: null
                            onTextChanged: if (activeFocus) ed.yamlDirty = true
                            Keys.onTabPressed: insert(cursorPosition, "  ")
                        }
                    }
                }
                RowLayout {
                    NxButton { text: "Check"; enabled: ed.yamlDirty; onClicked: ed.pushYaml() }
                    Text { text: ed.yamlDirty ? "edited" : ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                }
            }

            // ------------------------------------------------ Preview & Apply
            ColumnLayout {
                spacing: Theme.s2
                readonly property var pv: e ? e.preview : null
                RowLayout {
                    Layout.fillWidth: true
                    NxButton { text: "Check again"; iconName: "refresh"; onClicked: controller.editorPreview() }
                    Rectangle { width: 10; height: 10; radius: 5; color: parent.parent.pv ? (parent.parent.pv.valid ? Theme.c.positive : Theme.c.negative) : Theme.c.border }
                    Text {
                        Layout.fillWidth: true
                        text: !parent.parent.pv ? (controller.busy ? "Checking with docker compose…" : "Not checked yet")
                            : parent.parent.pv.valid ? (parent.parent.pv.changed ? "Valid. Review the changes below." : "Valid; nothing changed.")
                            : "Not valid: " + parent.parent.pv.problems.join("; ")
                        color: parent.parent.pv && !parent.parent.pv.valid ? Theme.c.negative : Theme.c.text
                        font.family: Theme.fontFamily; wrapMode: Text.WordWrap
                    }
                }
                NxBanner { kind: "warning"; text: parent.pv && parent.pv.warnings.length ? "• " + parent.pv.warnings.join("\n• ") : "" }
                Rectangle {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    color: Theme.c.background
                    radius: Theme.radiusSmall
                    border.color: Theme.c.border
                    ScrollView {
                        anchors.fill: parent
                        anchors.margins: Theme.s2
                        TextEdit {
                            readOnly: true
                            selectByMouse: true
                            textFormat: TextEdit.RichText
                            font.family: Theme.monoFamily
                            font.pixelSize: Theme.fontSmall + 1
                            text: e && e.preview ? ed.diffHtml(e.preview.diff || "(no changes)") : ""
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    CheckBox { id: recreate; checked: true; text: e && e.app_id ? "Recreate the containers now (volumes are kept)" : "Run docker compose up -d now (volumes are kept)" }
                    Item { Layout.fillWidth: true }
                    ComboBox {
                        id: backupPick
                        visible: !!e && (e.backups || []).length > 0
                        Layout.preferredWidth: 280
                        model: e ? (e.backups || []).map(b => b.name) : []
                        displayText: "Backups (" + count + ")"
                        onActivated: controller.editorLoadBackup(e.backups[currentIndex].path)
                        ToolTip.visible: hovered
                        ToolTip.text: "Load a backup into the editor; preview and apply it to restore"
                    }
                    NxButton {
                        text: "Apply"
                        variant: "primary"
                        enabled: !!e && !!e.preview && e.preview.valid && e.preview.changed && e.writable && !controller.busy
                        onClicked: confirm.ask("Apply Compose changes to " + (e.app_name || e.project),
                            "The current file is backed up first (" + (e.backups || []).length + " earlier backups). " + (recreate.checked ? "Then docker compose up -d recreates the changed containers; named volumes and their data are kept." : "The containers keep running with the old settings until you restart them."),
                            [e.target], "Apply", false, () => controller.editorApply(recreate.checked))
                    }
                }
                NxLogView { visible: !!e && !!e.applying; text: e && e.applying ? e.applying.log : ""; follow: true; Layout.fillWidth: true; Layout.preferredHeight: 140 }
            }
        }
    }
}
