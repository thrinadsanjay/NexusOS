import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
import Nexus.Design

// Add an application from a Docker Compose file (upload, paste or Git), or edit the
// definition of an existing one. The form is a local copy of the controller's draft:
// edits are checked in the background (updateDraft) and the copy is replaced only when the
// draft itself changes (analysis, a one-click fix, an edit opened: add.rev).
Dialog {
    id: dlg
    objectName: "addAppDialog"
    property var controller
    parent: Overlay.overlay
    modal: true
    anchors.centerIn: parent
    width: Math.min((parent ? parent.width : 1000) - 48, 920)
    height: Math.min((parent ? parent.height : 800) - 48, 740)
    padding: Theme.s5
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { color: Theme.c.surface; radius: Theme.radius + 4; border.color: Theme.c.border }

    readonly property var a: controller && controller.data.add ? controller.data.add : ({})
    readonly property var chk: a.check || ({ issues: [], errors: {}, blockers: 0, warnings: 0 })
    readonly property var errs: chk.errors || ({})
    readonly property bool busy: !!a.busy
    property var form: null
    readonly property bool existing: !!form && form.kind === "existing"
    readonly property bool editing: !!form && !!form.edits

    // ------------------------------------------------------------ opening
    function startNew() {
        controller.addReset()
        form = null; mode = "upload"; picked = []; composePick = 0; pasteCompose.text = ""; pasteEnv.text = ""
        gitUrl.text = ""; gitRef.text = ""; gitCompose = ""; gitEnvs = []; allUsers = false
        tabBar.currentIndex = 0
        open()
    }
    property int openSeen: 0
    Connections {
        target: dlg.controller
        function onDataChanged() {
            const a = dlg.a
            if ((a.open || 0) !== dlg.openSeen) { dlg.openSeen = a.open || 0; tabBar.currentIndex = 0; dlg.open() }
            if (a.draft && (a.rev || 0) !== dlg.revSeen) {
                const first = !dlg.form
                dlg.revSeen = a.rev || 0
                dlg.form = JSON.parse(JSON.stringify(a.draft))
                if (first && !dlg.form.edits && dlg.allUsers) dlg.change(f => f.scope = "system")
            }
            if (a.saved && dlg.opened && a.saved !== dlg.savedSeen) { dlg.savedSeen = a.saved; dlg.close() }
        }
    }
    property int revSeen: 0
    property string savedSeen: ""
    onClosed: { form = null; if (controller) controller.addReset() }

    // ------------------------------------------------------------ form edits
    Timer { id: push; interval: 300; onTriggered: if (dlg.form) dlg.controller.updateDraft(dlg.form) }
    function change(fn) {
        const f = JSON.parse(JSON.stringify(form))
        fn(f)
        form = f
        push.restart()
    }
    function fix(issueId, action) { push.stop(); controller.fixIssue(issueId, action, form) }
    // the server's normalised copy (automatic port variables follow the id)
    readonly property var srv: a.draft || null

    // ------------------------------------------------------------ source step
    property string mode: "upload"   // upload | paste | git
    property var picked: []          // [{name, text, kind, services, error}]
    property int composePick: 0      // index among picked compose files
    property bool allUsers: false
    property string gitCompose: ""
    property var gitEnvs: []
    readonly property var pickedCompose: picked.filter(f => f.kind === "compose")
    readonly property bool canAnalyze: !busy && (mode === "upload" ? pickedCompose.length > 0
        : mode === "paste" ? pasteCompose.text.trim().length > 0 : gitCompose.length > 0)
    function addFiles(urls) {
        const got = controller.readFiles(urls)
        const names = got.map(f => f.name)
        picked = picked.filter(f => names.indexOf(f.name) < 0).concat(got)
    }
    function analyze() {
        if (mode === "upload") {
            const c = pickedCompose[Math.min(composePick, pickedCompose.length - 1)]
            const envs = {}
            picked.filter(f => f.kind === "env").forEach(f => envs[f.name] = f.text)
            controller.analyze(c.text, envs, c.name, { kind: "upload", files: picked.map(f => f.name) })
        } else if (mode === "paste") {
            controller.analyze(pasteCompose.text, pasteEnv.text.trim() ? { ".env": pasteEnv.text } : {}, "", { kind: "paste" })
        } else {
            controller.analyzeGit(gitCompose, gitEnvs)
        }
    }
    FileDialog {
        id: fileDialog
        title: "Choose a Compose file and its variables"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Compose and variable files (*.yml *.yaml *.env *.example *.sample)", "All files (*)"]
        onAccepted: dlg.addFiles(selectedFiles)
    }

    // ------------------------------------------------------------ tabs and problems
    readonly property var allTabs: [
        { id: "basics", title: "Basics", show: true },
        { id: "services", title: "Services", show: !existing },
        { id: "ports", title: "Ports", show: !!form && form.ports.length > 0 },
        { id: "settings", title: "Settings", show: true },
        { id: "storage", title: existing ? "Backups" : "Storage", show: !existing || (!!form && (form.backups || []).length > 0) },
        { id: "safety", title: "Safety", show: !existing },
        { id: "review", title: "Review", show: true }
    ]
    readonly property var shownTabs: allTabs.filter(t => t.show)
    readonly property string current: (shownTabs[tabBar.currentIndex] || {}).id || ""
    function go(id) { const i = shownTabs.findIndex(t => t.id === id); if (i >= 0) tabBar.currentIndex = i }
    function errTab(key) {
        const k = key.split(":")[0]
        return ["id", "name", "version"].indexOf(k) >= 0 ? "basics" : ["port", "portvar", "health"].indexOf(k) >= 0 ? "ports"
             : k === "setting" ? "settings" : k === "volume" ? "storage" : "review"
    }
    function count(tab, level) {
        let n = (chk.issues || []).filter(i => (i.level === level) && (tab === "safety" || i.tab === tab)).length
        if (level === "block") n += Object.keys(errs).filter(k => errTab(k) === tab).length
        return n
    }
    readonly property var firstBlock: {
        const i = (chk.issues || []).find(x => x.level === "block")
        if (i) return { text: i.title, tab: i.tab === "safety" || existing ? (existing ? i.tab : "safety") : i.tab }
        const k = Object.keys(errs)[0]
        return k ? { text: (k === "compose" || k === "render" ? "" : k.split(":")[0] + ": ") + errs[k], tab: errTab(k) } : null
    }
    function issuesOf(tab) { return (chk.issues || []).filter(i => i.tab === tab && i.level !== "ok") }
    function err(key) { return errs[key] || "" }

    // ------------------------------------------------------------ small pieces
    component Label2: Text { color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
    component Note: Text { color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.Wrap }
    component Mono: Text { color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall }
    component ErrText: Text { visible: text.length > 0; color: Theme.c.negative; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.Wrap }
    component Pill: Rectangle {
        id: pill
        property string text: ""
        property color tone: Theme.c.textSecondary
        implicitWidth: pillText.implicitWidth + 16; implicitHeight: 22; radius: 11
        color: Qt.rgba(tone.r, tone.g, tone.b, 0.14)
        Text { id: pillText; anchors.centerIn: parent; text: pill.text; color: pill.tone; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold }
    }
    component Chip: Rectangle {
        id: chip
        property int n: 0
        property string label: ""
        property color tone: Theme.c.text
        property color edge: Theme.c.border
        implicitWidth: chipRow.implicitWidth + 22; implicitHeight: 28; radius: 14
        color: Theme.c.background; border.color: edge
        Row { id: chipRow; anchors.centerIn: parent; spacing: 6
            Text { text: chip.n; color: chip.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
            Text { text: chip.label; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
        }
    }
    component Box: Rectangle {
        default property alias content: boxCol.data
        property color edge: Theme.c.border
        property alias spacing: boxCol.spacing
        Layout.fillWidth: true
        implicitHeight: boxCol.implicitHeight + 2 * Theme.s3
        radius: Theme.radiusSmall + 2
        color: Theme.c.background
        border.color: edge
        ColumnLayout { id: boxCol; x: Theme.s3; y: Theme.s3; width: parent.width - 2 * Theme.s3; spacing: Theme.s2 }
    }
    component Seg: Rectangle {
        id: seg
        property string label: ""
        property string icon: ""
        property bool on: false
        signal clicked()
        implicitWidth: segRow.implicitWidth + 28; implicitHeight: 32; radius: Theme.radiusSmall
        color: on ? Theme.c.backgroundSecondary : "transparent"
        Row { id: segRow; anchors.centerIn: parent; spacing: 7
            NxIcon { name: seg.icon; size: 15; color: seg.on ? Theme.c.text : Theme.c.textSecondary; anchors.verticalCenter: parent.verticalCenter }
            Text { text: seg.label; color: seg.on ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
        }
        TapHandler { onTapped: seg.clicked() }
    }
    component Combo: ComboBox {
        id: combo
        implicitHeight: Theme.controlHeight
        font.family: Theme.fontFamily
        font.pixelSize: Theme.fontBody
        background: Rectangle { radius: Theme.radiusSmall; color: Theme.c.background; border.color: combo.activeFocus || combo.popup.visible ? Theme.c.accent : Theme.c.border }
        contentItem: Text { leftPadding: Theme.s2; text: combo.displayText; color: Theme.c.text; font: combo.font; verticalAlignment: Text.AlignVCenter; elide: Text.ElideRight }
        indicator: NxIcon { x: combo.width - width - Theme.s2; anchors.verticalCenter: parent.verticalCenter; name: "chevdown"; size: 14; color: Theme.c.textSecondary }
        popup.background: Rectangle { color: Theme.c.surface; border.color: Theme.c.border; radius: Theme.radiusSmall }
        delegate: ItemDelegate {
            id: comboItem
            required property int index
            required property var modelData
            width: combo.width
            highlighted: combo.highlightedIndex === index
            contentItem: Text { text: comboItem.modelData; color: Theme.c.text; font: combo.font; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
            background: Rectangle { color: comboItem.highlighted ? Theme.c.backgroundSecondary : "transparent" }
        }
    }
    component IssueCard: Rectangle {
        id: ic
        property var issue: ({ level: "ok", title: "", detail: "", actions: [] })
        property var host: null   // the dialog (fix, busy)
        Layout.fillWidth: true
        implicitHeight: icRow.implicitHeight + 2 * Theme.s3
        radius: Theme.radiusSmall + 2
        color: Theme.c.background
        readonly property color tone: issue.level === "block" ? Theme.c.negative : issue.level === "warn" ? Theme.c.warning : Theme.c.positive
        border.color: Qt.rgba(tone.r, tone.g, tone.b, 0.55)
        RowLayout {
            id: icRow
            x: Theme.s3; y: Theme.s3; width: parent.width - 2 * Theme.s3
            spacing: Theme.s3
            Rectangle {
                Layout.alignment: Qt.AlignTop
                width: 24; height: 24; radius: 12
                color: Qt.rgba(ic.tone.r, ic.tone.g, ic.tone.b, 0.18)
                Text { anchors.centerIn: parent; text: ic.issue.level === "ok" ? "✓" : "!"; color: ic.tone; font.weight: Font.Bold; font.pixelSize: 13 }
            }
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Label2 { text: ic.issue.title; Layout.fillWidth: true; wrapMode: Text.Wrap }
                Note { text: ic.issue.detail; visible: text.length > 0; Layout.fillWidth: true }
                Note { text: "Accepted"; visible: ic.issue.level === "ok" && ic.issue.id !== "fixed"; color: Theme.c.positive }
            }
            Repeater {
                model: ic.issue.level === "ok" ? [] : ic.issue.actions
                NxButton {
                    required property var modelData
                    objectName: "fix-" + modelData.id
                    text: modelData.label
                    variant: modelData.primary && ic.issue.level === "block" ? "primary" : "secondary"
                    enabled: !!ic.host && !ic.host.busy
                    onClicked: ic.host.fix(ic.issue.id, modelData.id)
                }
            }
        }
    }

    // ------------------------------------------------------------ layout
    contentItem: ColumnLayout {
        spacing: Theme.s3
        RowLayout {
            spacing: Theme.s3
            Rectangle {
                width: 44; height: 44; radius: Theme.radius
                color: Theme.c.backgroundSecondary; border.color: Theme.c.border
                NxIcon { anchors.centerIn: parent; size: 22; color: Theme.c.accent; name: dlg.form ? App.appGlyph(dlg.form.category) : "box" }
            }
            ColumnLayout {
                spacing: 2
                Layout.fillWidth: true
                Text {
                    text: !dlg.form ? "Add an application" : dlg.editing ? "Edit " + dlg.form.name : "New application: " + dlg.form.name
                    color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle + 2; font.weight: Font.DemiBold
                    elide: Text.ElideRight; Layout.fillWidth: true
                }
                Note {
                    Layout.fillWidth: true
                    text: !dlg.form ? "From a Docker Compose file. Nothing is downloaded or started until you install it."
                        : dlg.existing ? "Your changes are kept separately; Restore original undoes them."
                        : dlg.form.source.kind === "git" ? "From " + dlg.form.source.repo + " · " + dlg.form.source.path + " · edit anything before creating it"
                        : "Detected from your Compose file · edit anything before creating it"
                }
            }
            NxIconButton { iconName: "x"; iconSize: 16; tip: "Close"; onClicked: dlg.close() }
        }

        // ======================================================== step 1: source
        ColumnLayout {
            visible: !dlg.form
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: Theme.s3
            Rectangle {
                implicitWidth: segs.implicitWidth + 6; implicitHeight: segs.implicitHeight + 6
                radius: Theme.radiusSmall + 2; color: Theme.c.background; border.color: Theme.c.border
                Row {
                    id: segs
                    anchors.centerIn: parent
                    spacing: 3
                    Seg { objectName: "addModeUpload"; label: "Upload files"; icon: "update"; on: dlg.mode === "upload"; onClicked: dlg.mode = "upload" }
                    Seg { objectName: "addModePaste"; label: "Paste"; icon: "paste"; on: dlg.mode === "paste"; onClicked: dlg.mode = "paste" }
                    Seg { objectName: "addModeGit"; label: "Git repository"; icon: "code"; on: dlg.mode === "git"; onClicked: dlg.mode = "git" }
                }
            }
            // upload
            ColumnLayout {
                visible: dlg.mode === "upload"
                Layout.fillWidth: true
                spacing: Theme.s2
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 130
                    radius: Theme.radius
                    color: drop.containsDrag ? Theme.c.backgroundSecondary : Theme.c.background
                    border.color: drop.containsDrag ? Theme.c.accent : Theme.c.border
                    border.width: 1.5
                    DropArea {
                        id: drop
                        anchors.fill: parent
                        onDropped: e => { if (e.hasUrls) dlg.addFiles(e.urls) }
                    }
                    ColumnLayout {
                        anchors.centerIn: parent
                        spacing: 6
                        NxIcon { name: "update"; size: 28; color: Theme.c.accent; rotation: 180; Layout.alignment: Qt.AlignHCenter }
                        Label2 { text: "Drop compose.yml and .env.example here"; Layout.alignment: Qt.AlignHCenter }
                        Row {
                            Layout.alignment: Qt.AlignHCenter
                            spacing: 4
                            Note { text: "or" }
                            Text {
                                objectName: "browseFiles"
                                text: "browse for files"; color: Theme.c.accent; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.underline: true
                                TapHandler { onTapped: fileDialog.open() }
                                HoverHandler { cursorShape: Qt.PointingHandCursor }
                            }
                            Note { text: "· .yml, .yaml, .env, .env.example" }
                        }
                    }
                }
                Repeater {
                    model: dlg.picked
                    Rectangle {
                        id: fileRow
                        required property var modelData
                        required property int index
                        readonly property int cIndex: dlg.pickedCompose.indexOf(modelData)
                        Layout.fillWidth: true
                        implicitHeight: 48; radius: Theme.radiusSmall + 2
                        color: Theme.c.background
                        border.color: cIndex >= 0 && cIndex === dlg.composePick && dlg.pickedCompose.length > 1 ? Theme.c.accent : Theme.c.border
                        TapHandler { onTapped: if (fileRow.cIndex >= 0) dlg.composePick = fileRow.cIndex }
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s2
                            spacing: Theme.s3
                            NxIcon { name: "file"; size: 18; color: Theme.c.accent }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 1
                                Label2 { text: fileRow.modelData.name; font.weight: Font.Normal; Layout.fillWidth: true }
                                Note {
                                    Layout.fillWidth: true
                                    text: fileRow.modelData.error ? fileRow.modelData.error
                                        : fileRow.modelData.kind === "compose" ? fileRow.modelData.services + " service" + (fileRow.modelData.services === 1 ? "" : "s")
                                        : fileRow.modelData.kind === "invalid" ? "not a Compose file" : "variables"
                                    color: fileRow.modelData.kind === "invalid" ? Theme.c.negative : Theme.c.textSecondary
                                }
                            }
                            Pill {
                                text: fileRow.modelData.kind === "compose" ? (dlg.pickedCompose.length > 1 && fileRow.cIndex === dlg.composePick ? "Used" : "Compose file") : fileRow.modelData.kind === "env" ? "Variables" : "Ignored"
                                tone: fileRow.modelData.kind === "compose" ? Theme.c.positive : Theme.c.textSecondary
                            }
                            NxIconButton { iconName: "x"; iconSize: 14; implicitWidth: 28; implicitHeight: 28; tip: "Remove"; onClicked: dlg.picked = dlg.picked.filter((_, i) => i !== fileRow.index) }
                        }
                    }
                }
            }
            // paste
            RowLayout {
                visible: dlg.mode === "paste"
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: Theme.s3
                ColumnLayout {
                    Layout.fillWidth: true; Layout.preferredWidth: 3; Layout.fillHeight: true
                    Label2 { text: "compose.yml" }
                    ScrollView {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        background: Rectangle { color: Theme.c.background; radius: Theme.radiusSmall; border.color: pasteCompose.activeFocus ? Theme.c.accent : Theme.c.border }
                        TextArea { id: pasteCompose; objectName: "pasteCompose"; font.family: "monospace"; font.pixelSize: Theme.fontSmall; color: Theme.c.text; placeholderText: "services:\n  app:\n    image: …"; placeholderTextColor: Theme.c.textSecondary; wrapMode: TextEdit.NoWrap }
                    }
                }
                ColumnLayout {
                    Layout.fillWidth: true; Layout.preferredWidth: 2; Layout.fillHeight: true
                    Row { spacing: 6; Label2 { text: ".env.example" } Note { text: "(optional)"; anchors.verticalCenter: parent.verticalCenter } }
                    ScrollView {
                        Layout.fillWidth: true; Layout.fillHeight: true
                        background: Rectangle { color: Theme.c.background; radius: Theme.radiusSmall; border.color: pasteEnv.activeFocus ? Theme.c.accent : Theme.c.border }
                        TextArea { id: pasteEnv; font.family: "monospace"; font.pixelSize: Theme.fontSmall; color: Theme.c.text; placeholderText: "KEY=value"; placeholderTextColor: Theme.c.textSecondary }
                    }
                }
            }
            // git
            ColumnLayout {
                visible: dlg.mode === "git"
                Layout.fillWidth: true
                spacing: Theme.s2
                RowLayout {
                    Layout.fillWidth: true
                    spacing: Theme.s3
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        Label2 { text: "Repository URL" }
                        NxTextField { id: gitUrl; objectName: "gitUrl"; Layout.fillWidth: true; font.family: "monospace"; placeholderText: "https://github.com/owner/project"; onAccepted: dlg.controller.gitScan(gitUrl.text, gitRef.text) }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: 200; spacing: 4
                        Label2 { text: "Branch, tag or commit" }
                        NxTextField { id: gitRef; Layout.fillWidth: true; font.family: "monospace"; placeholderText: "default branch"; onAccepted: dlg.controller.gitScan(gitUrl.text, gitRef.text) }
                    }
                    NxButton {
                        Layout.alignment: Qt.AlignBottom
                        objectName: "gitScan"
                        text: dlg.a.busy === "git" ? "Looking…" : "Find files"
                        enabled: !dlg.busy && gitUrl.text.trim().startsWith("https://")
                        onClicked: { dlg.gitCompose = ""; dlg.gitEnvs = []; dlg.controller.gitScan(gitUrl.text, gitRef.text) }
                    }
                }
                Note { Layout.fillWidth: true; text: "Only the Compose and variable files are downloaded. NexusOS keeps the files of this commit, so the app does not change unless you edit it." }
                Label2 { visible: !!dlg.a.git; text: "Files found"; Layout.topMargin: Theme.s2 }
                ScrollView {
                    visible: !!dlg.a.git
                    Layout.fillWidth: true
                    Layout.preferredHeight: Math.min(gitList.implicitHeight, 230)
                    contentWidth: availableWidth
                    ColumnLayout {
                        id: gitList
                        width: parent.width
                        spacing: 6
                        Repeater {
                            model: dlg.a.git ? dlg.a.git.files : []
                            Rectangle {
                                id: gf
                                required property var modelData
                                readonly property bool on: modelData.kind === "compose" ? dlg.gitCompose === modelData.path : dlg.gitEnvs.indexOf(modelData.path) >= 0
                                Layout.fillWidth: true
                                implicitHeight: 40; radius: Theme.radiusSmall + 2
                                color: Theme.c.background
                                border.color: on ? Theme.c.accent : Theme.c.border
                                TapHandler {
                                    onTapped: {
                                        const p = gf.modelData.path
                                        if (gf.modelData.kind === "compose") dlg.gitCompose = p
                                        else dlg.gitEnvs = gf.on ? dlg.gitEnvs.filter(x => x !== p) : dlg.gitEnvs.concat([p])
                                    }
                                }
                                RowLayout {
                                    anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                                    spacing: Theme.s3
                                    Rectangle {
                                        width: 16; height: 16; radius: gf.modelData.kind === "compose" ? 8 : 4
                                        color: gf.on ? Theme.c.accent : "transparent"; border.color: gf.on ? Theme.c.accent : Theme.c.textSecondary; border.width: 1.5
                                        Text { anchors.centerIn: parent; visible: gf.on; text: "✓"; color: Theme.c.textOnAccent; font.pixelSize: 11; font.weight: Font.Bold }
                                    }
                                    NxIcon { name: "file"; size: 16; color: Theme.c.accent }
                                    Text { text: gf.modelData.path; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontSmall; Layout.fillWidth: true; elide: Text.ElideMiddle }
                                    Note { text: gf.modelData.kind === "compose" ? gf.modelData.services + " service" + (gf.modelData.services === 1 ? "" : "s") : "variables" }
                                }
                            }
                        }
                    }
                }
            }
            Item { Layout.fillHeight: true; visible: dlg.mode !== "paste" }
            ScopeRow { host: dlg }
        }

        // ======================================================== step 2: the form
        NxTabBar {
            id: tabBar
            objectName: "addTabs"
            visible: !!dlg.form
            Layout.fillWidth: true
            tabs: dlg.shownTabs.map(t => t.title)
            badges: dlg.shownTabs.map(t => { const b = dlg.count(t.id, "block"); return b > 0 ? b : dlg.count(t.id, "warn") })
            badgeTones: dlg.shownTabs.map(t => dlg.count(t.id, "block") > 0 ? "" : "warning")
        }
        StackLayout {
            visible: !!dlg.form
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: ["basics", "services", "ports", "settings", "storage", "safety", "review"].indexOf(dlg.current)

            // ---------------------------------------------------- Basics
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Flow {
                        visible: !dlg.existing
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        Chip { n: dlg.form ? dlg.form.services.length : 0; label: n === 1 ? "service" : "services" }
                        Chip { n: dlg.form ? dlg.form.ports.filter(p => p.publish).length : 0; label: n === 1 ? "port" : "ports" }
                        Chip { n: dlg.form ? dlg.form.settings.length : 0; label: "variables · " + (dlg.form ? dlg.form.settings.filter(s => s.kind !== "text").length : 0) + " secrets" }
                        Chip { n: dlg.form ? dlg.form.storage.length : 0; label: "storage locations" }
                        Chip { visible: dlg.chk.blockers > 0; n: dlg.chk.blockers; label: dlg.chk.blockers === 1 ? "problem" : "problems"; tone: Theme.c.negative; edge: Qt.rgba(Theme.c.negative.r, Theme.c.negative.g, Theme.c.negative.b, 0.6) }
                        Chip { visible: dlg.chk.warnings > 0; n: dlg.chk.warnings; label: dlg.chk.warnings === 1 ? "warning" : "warnings"; tone: Theme.c.warning; edge: Qt.rgba(Theme.c.warning.r, Theme.c.warning.g, Theme.c.warning.b, 0.6) }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2; columnSpacing: Theme.s4; rowSpacing: Theme.s3
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 4
                            Layout.alignment: Qt.AlignTop
                            Label2 { text: "Name" }
                            NxTextField { objectName: "addName"; Layout.fillWidth: true; text: dlg.form ? dlg.form.name : ""; invalid: !!dlg.err("name"); onTextEdited: dlg.change(f => f.name = text) }
                            ErrText { text: dlg.err("name") }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 4
                            Layout.alignment: Qt.AlignTop
                            Label2 { text: "Id" }
                            NxTextField {
                                objectName: "addId"; Layout.fillWidth: true; font.family: "monospace"
                                text: dlg.form ? dlg.form.id : ""; invalid: !!dlg.err("id")
                                enabled: !dlg.existing
                                opacity: enabled ? 1 : 0.6
                                onTextEdited: dlg.change(f => f.id = text.toLowerCase())
                            }
                            ErrText { text: dlg.err("id") }
                            Note { visible: !dlg.err("id"); text: "Used for the folder and the Compose project (nexus-" + (dlg.form ? dlg.form.id : "") + ")"; Layout.fillWidth: true }
                        }
                        ColumnLayout {
                            Layout.columnSpan: 2; Layout.fillWidth: true; spacing: 4
                            Label2 { text: "Summary" }
                            NxTextField { Layout.fillWidth: true; text: dlg.form ? dlg.form.summary : ""; placeholderText: "One line about what it does"; onTextEdited: dlg.change(f => f.summary = text) }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 4
                            Layout.alignment: Qt.AlignTop
                            Label2 { text: "Category" }
                            Combo {
                                id: catBox
                                Layout.fillWidth: true
                                model: ["Applications", "AI", "Automation", "Documents", "Infrastructure", "Media", "Remote access", "Security"]
                                currentIndex: dlg.form ? Math.max(0, model.indexOf(dlg.form.category)) : 0
                                onActivated: i => dlg.change(f => f.category = catBox.model[i])
                            }
                            Note { text: "Sets the icon" }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.preferredWidth: 1; spacing: 4
                            Layout.alignment: Qt.AlignTop
                            Label2 { text: "Version" }
                            NxTextField { Layout.fillWidth: true; font.family: "monospace"; text: dlg.form ? dlg.form.version : ""; invalid: !!dlg.err("version"); onTextEdited: dlg.change(f => f.version = text) }
                            Note { text: dlg.existing ? "Shown in the application list" : "From the image tag" }
                        }
                    }
                    ScopeRow { host: dlg }
                }
            }

            // ---------------------------------------------------- Services
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    Note { Layout.fillWidth: true; text: "Untick a service to leave it out (it is never started). The image can be changed, for example to pin a version." }
                    Repeater {
                        model: dlg.form && !dlg.existing ? dlg.form.services.length : 0
                        Box {
                            id: svcBox
                            required property int index
                            readonly property var s: dlg.form.services[index] || ({})
                            readonly property int nPorts: dlg.form.ports.filter(p => p.service === s.name && p.publish).length
                            readonly property int nVols: dlg.form.storage.filter(r => r.service === s.name && r.action !== "remove").length
                            readonly property string img: s.imageNew || s.image || ""
                            edge: s.enabled ? Theme.c.border : Qt.rgba(Theme.c.border.r, Theme.c.border.g, Theme.c.border.b, 0.5)
                            opacity: s.enabled ? 1 : 0.6
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.s3
                                CheckBox {
                                    objectName: "svc-" + svcBox.s.name
                                    checked: !!svcBox.s.enabled
                                    onToggled: dlg.change(f => f.services[svcBox.index].enabled = checked)
                                }
                                ColumnLayout {
                                    Layout.preferredWidth: 150; spacing: 1
                                    Text { text: svcBox.s.name || ""; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
                                    Note { text: [svcBox.nPorts ? svcBox.nPorts + " port" + (svcBox.nPorts > 1 ? "s" : "") : "", svcBox.nVols ? svcBox.nVols + " storage" : "",
                                                  (svcBox.s.depends || []).length ? "needs " + svcBox.s.depends.join(", ") : ""].filter(x => x).join(" · ") || "no ports or storage" }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 2
                                    NxTextField {
                                        Layout.fillWidth: true; font.family: "monospace"; font.pixelSize: Theme.fontSmall
                                        text: svcBox.img; placeholderText: svcBox.s.build ? "built from source: enter a published image" : "image"
                                        invalid: svcBox.s.enabled && svcBox.s.build && !svcBox.img
                                        onTextEdited: dlg.change(f => f.services[svcBox.index].imageNew = text === svcBox.s.image ? "" : text)
                                    }
                                    Note {
                                        Layout.fillWidth: true
                                        text: svcBox.img.indexOf("@sha256:") > 0 ? "Pinned to " + svcBox.img.split("@")[1].slice(0, 19) + "…"
                                            : svcBox.s.imageNew ? "Changed from " + (svcBox.s.image || "a build")
                                            : svcBox.s.build ? "Built from source in the original file" : ""
                                        visible: text.length > 0
                                        color: svcBox.s.build && !svcBox.s.imageNew ? Theme.c.warning : Theme.c.textSecondary
                                    }
                                }
                            }
                        }
                    }
                    Repeater { model: dlg.issuesOf("services"); IssueCard { required property var modelData; issue: modelData; host: dlg } }
                }
            }

            // ---------------------------------------------------- Ports
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Note { Layout.fillWidth: true; text: dlg.existing ? "Default ports before install. The web interface is what the Gateway publishes and the health check uses."
                                                    : "Every port is published on 127.0.0.1 only. Pick the one that serves the web interface: the Gateway uses it for network access." }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: width > 640 ? 2 : 1
                        columnSpacing: Theme.s3; rowSpacing: Theme.s3
                        Repeater {
                            model: dlg.form ? dlg.form.ports.length : 0
                            Box {
                                id: pc
                                required property int index
                                readonly property var p: dlg.form.ports[index] || ({})
                                readonly property bool isWeb: dlg.form.web.port === index
                                readonly property bool svcOn: dlg.existing || (dlg.form.services.find(s => s.name === p.service) || { enabled: true }).enabled
                                readonly property string envName: dlg.srv && dlg.srv.ports[index] ? dlg.srv.ports[index].env || "" : (p.env || "")
                                Layout.fillWidth: true
                                visible: svcOn
                                edge: isWeb ? Theme.c.accent : dlg.err("port:" + index) ? Theme.c.negative : Theme.c.border
                                RowLayout {
                                    Layout.fillWidth: true
                                    Label2 { text: dlg.existing ? (pc.p.label || pc.p.name) : pc.p.service + " · " + pc.p.container + (pc.p.proto === "udp" ? "/udp" : ""); Layout.fillWidth: true; elide: Text.ElideRight }
                                    Pill { visible: pc.p.publish; text: pc.isWeb ? "Web interface" : "127.0.0.1"; tone: pc.isWeb ? Theme.c.accent : Theme.c.positive }
                                }
                                Note {
                                    visible: !dlg.existing && pc.p.publish
                                    Layout.fillWidth: true
                                    text: "Was " + (typeof pc.p.original === "object" ? "a long entry" : "\"" + pc.p.original + "\"") + " → now 127.0.0.1:${" + pc.envName + ":-" + pc.p.host + "}:" + pc.p.container
                                    font.family: "monospace"
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    visible: pc.p.publish
                                    spacing: Theme.s2
                                    ColumnLayout {
                                        Layout.preferredWidth: 110; spacing: 2
                                        Note { text: "Host port" }
                                        NxTextField {
                                            objectName: "portHost" + pc.index
                                            Layout.fillWidth: true; font.family: "monospace"
                                            text: pc.p.host; invalid: !!dlg.err("port:" + pc.index)
                                            validator: IntValidator { bottom: 0; top: 65535 }
                                            onTextEdited: dlg.change(f => f.ports[pc.index].host = parseInt(text) || 0)
                                        }
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true; spacing: 2
                                        Note { text: "Label" }
                                        NxTextField { Layout.fillWidth: true; text: pc.p.label || ""; placeholderText: pc.p.service; onTextEdited: dlg.change(f => f.ports[pc.index].label = text) }
                                    }
                                }
                                ErrText { text: dlg.err("port:" + pc.index) ? "Port: " + dlg.err("port:" + pc.index) : "" }
                                Mono { visible: pc.p.publish && pc.envName.length > 0; text: pc.envName }
                                RowLayout {
                                    spacing: Theme.s4
                                    CheckBox { visible: !dlg.existing; text: "Publish"; checked: !!pc.p.publish; onToggled: dlg.change(f => { f.ports[pc.index].publish = checked; if (!checked && f.web.port === pc.index) f.web.port = -1 }) }
                                    RadioButton {
                                        objectName: "webPort" + pc.index
                                        text: "Web interface"; enabled: !!pc.p.publish && pc.p.proto !== "udp"
                                        checked: pc.isWeb
                                        onToggled: if (checked) dlg.change(f => { f.web.port = pc.index; if (!f.ports[pc.index].label) f.ports[pc.index].label = "Web interface" })
                                    }
                                }
                            }
                        }
                    }
                    Box {
                        visible: !!dlg.form && dlg.form.web.port >= 0
                        Label2 { text: "Web interface" }
                        GridLayout {
                            Layout.fillWidth: true
                            columns: 2; columnSpacing: Theme.s3; rowSpacing: Theme.s2
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 2
                                Note { text: "Health check path" }
                                RowLayout {
                                    spacing: 4
                                    Mono { text: dlg.form && dlg.form.web.port >= 0 && dlg.form.ports[dlg.form.web.port] ? "http://127.0.0.1:" + dlg.form.ports[dlg.form.web.port].host : "" }
                                    NxTextField { objectName: "healthPath"; Layout.fillWidth: true; font.family: "monospace"; text: dlg.form ? dlg.form.web.path : "/"; invalid: !!dlg.err("health"); onTextEdited: dlg.change(f => f.web.path = text) }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 2
                                Note { text: "Healthy when it answers" }
                                NxTextField { Layout.fillWidth: true; font.family: "monospace"; text: dlg.form ? dlg.form.web.status : 200; onTextEdited: dlg.change(f => f.web.status = parseInt(text) || 200)
                                    validator: IntValidator { bottom: 100; top: 599 }
                                }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 2
                                Note { text: "Gateway name" }
                                NxTextField { Layout.fillWidth: true; font.family: "monospace"; text: dlg.form ? dlg.form.web.hostname : ""; placeholderText: (dlg.form ? dlg.form.id : "") + ".nexus.lan"; onTextEdited: dlg.change(f => f.web.hostname = text) }
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 0
                                CheckBox { text: "Uses WebSockets"; checked: !!dlg.form && dlg.form.web.websocket; onToggled: dlg.change(f => f.web.websocket = checked) }
                                CheckBox { text: "Has its own sign-in (needed for Internet access)"; checked: !!dlg.form && dlg.form.web.auth; onToggled: dlg.change(f => f.web.auth = checked) }
                            }
                        }
                        ErrText { text: dlg.err("health") ? "Health check: " + dlg.err("health") : "" }
                    }
                    Repeater { model: dlg.issuesOf("ports"); IssueCard { required property var modelData; issue: modelData; host: dlg } }
                }
            }

            // ---------------------------------------------------- Settings
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: 0
                    Note { visible: !!dlg.form && dlg.form.settings.length === 0; text: "The Compose file uses no variables." }
                    RowLayout {
                        visible: !!dlg.form && dlg.form.settings.length > 0
                        Layout.fillWidth: true; Layout.bottomMargin: Theme.s1
                        spacing: Theme.s3
                        Note { text: "VARIABLE"; Layout.preferredWidth: 280; Layout.maximumWidth: 280; font.weight: Font.DemiBold }
                        Note { text: "DEFAULT VALUE"; Layout.fillWidth: true; font.weight: Font.DemiBold }
                        Note { text: "KIND"; Layout.preferredWidth: 150; font.weight: Font.DemiBold }
                    }
                    Repeater {
                        model: dlg.form ? dlg.form.settings.length : 0
                        ColumnLayout {
                            id: sr
                            required property int index
                            readonly property var s: dlg.form.settings[index] || ({})
                            Layout.fillWidth: true
                            spacing: 2
                            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
                            RowLayout {
                                Layout.fillWidth: true; Layout.topMargin: Theme.s2; Layout.bottomMargin: Theme.s2
                                spacing: Theme.s3
                                ColumnLayout {
                                    Layout.preferredWidth: 280; Layout.maximumWidth: 280; Layout.minimumWidth: 280; spacing: 2
                                    Layout.alignment: Qt.AlignTop
                                    NxTextField { Layout.fillWidth: true; text: sr.s.label || ""; placeholderText: "Label"; onTextEdited: dlg.change(f => f.settings[sr.index].label = text) }
                                    Mono { text: sr.s.key || "" }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true; Layout.preferredWidth: 100; spacing: 2
                                    Layout.alignment: Qt.AlignTop
                                    NxTextField {
                                        Layout.fillWidth: true
                                        enabled: sr.s.kind === "text"
                                        text: sr.s.kind === "text" ? (sr.s.default || "") : ""
                                        placeholderText: sr.s.kind === "generate" ? "generated at install" : sr.s.kind === "ask" ? "asked at install" : "empty"
                                        invalid: !!dlg.err("setting:" + sr.s.key)
                                        onTextEdited: dlg.change(f => f.settings[sr.index].default = text)
                                    }
                                    Note { visible: !!sr.s.dropped && sr.s.kind !== "text"; text: "Example value dropped"; color: Theme.c.warning }
                                    ErrText { text: dlg.err("setting:" + sr.s.key) }
                                }
                                Combo {
                                    Layout.preferredWidth: 150
                                    model: ["Text", "Generate", "Ask at install"]
                                    currentIndex: ["text", "generate", "ask"].indexOf(sr.s.kind)
                                    onActivated: i => dlg.change(f => f.settings[sr.index].kind = ["text", "generate", "ask"][i])
                                }
                            }
                        }
                    }
                    Note {
                        visible: !!dlg.form && dlg.form.settings.length > 0 && !dlg.existing
                        Layout.fillWidth: true; Layout.topMargin: Theme.s3
                        text: "Names with PASSWORD, SECRET, KEY or TOKEN are treated as secrets: their example values are never kept, NexusOS generates them into the app's private settings file."
                    }
                    Repeater { model: dlg.issuesOf("settings"); IssueCard { required property var modelData; issue: modelData; host: dlg; Layout.topMargin: Theme.s2 } }
                }
            }

            // ---------------------------------------------------- Storage / Backups
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    Note { Layout.fillWidth: true; visible: !dlg.existing; text: "Folders from your Compose file become Docker volumes: they move with the app, are included in backups and are removed only if you choose so when uninstalling." }
                    Note { Layout.fillWidth: true; visible: dlg.existing; text: "Volumes included when you back up the application." }
                    Repeater {
                        model: dlg.existing && dlg.form ? (dlg.form.backups || []).length : 0
                        CheckBox {
                            required property int index
                            text: dlg.form.backups[index].name
                            checked: dlg.form.backups[index].on
                            onToggled: dlg.change(f => f.backups[index].on = checked)
                        }
                    }
                    Repeater {
                        model: dlg.form && !dlg.existing ? dlg.form.storage.length : 0
                        Box {
                            id: vb
                            required property int index
                            readonly property var r: dlg.form.storage[index] || ({})
                            readonly property bool svcOn: (dlg.form.services.find(s => s.name === r.service) || { enabled: true }).enabled
                            readonly property var choices: r.kind === "bind" ? [["volume", "Docker volume"], ["folder", "Folder in my home"], ["remove", "Leave out"]].concat(r.socket || r.file ? [["keep", "As written"]] : [])
                                                         : [["keep", "Keep"], ["remove", "Leave out"]]
                            visible: svcOn
                            edge: dlg.err("volume:" + r.service + ":" + r.index) ? Theme.c.negative : Theme.c.border
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: Theme.s3
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 1
                                    Text { text: (vb.r.source || "(anonymous volume)") + (vb.r.kind === "volume" ? "  (volume)" : ""); color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontSmall; elide: Text.ElideMiddle; Layout.fillWidth: true }
                                    Note { text: "→ " + vb.r.target + " · " + vb.r.service + (vb.r.ro ? " · read-only" : ""); font.family: "monospace"; Layout.fillWidth: true; elide: Text.ElideMiddle }
                                }
                                Combo {
                                    Layout.preferredWidth: 190
                                    model: vb.choices.map(c => c[1])
                                    currentIndex: Math.max(0, vb.choices.findIndex(c => c[0] === vb.r.action))
                                    onActivated: i => dlg.change(f => {
                                        const row = f.storage[vb.index]
                                        row.action = vb.choices[i][0]
                                        if (row.action === "volume" && !row.volume) row.volume = (vb.r.source.split("/").filter(x => x).pop() || vb.r.service).toLowerCase().replace(/[^a-z0-9]+/g, "_")
                                    })
                                }
                                NxTextField {
                                    Layout.preferredWidth: 220
                                    visible: vb.r.action === "volume" || vb.r.action === "folder"
                                    font.family: "monospace"; font.pixelSize: Theme.fontSmall
                                    text: vb.r.action === "volume" ? vb.r.volume : vb.r.folder
                                    placeholderText: vb.r.action === "volume" ? "volume name" : "~/folder"
                                    invalid: !!dlg.err("volume:" + vb.r.service + ":" + vb.r.index)
                                    onTextEdited: dlg.change(f => { if (vb.r.action === "volume") f.storage[vb.index].volume = text; else f.storage[vb.index].folder = text })
                                }
                                CheckBox {
                                    text: "Back up"
                                    visible: vb.r.action !== "remove" && vb.r.kind !== "anon" && vb.r.kind !== "tmpfs" && !vb.r.socket
                                    checked: !!vb.r.backup
                                    onToggled: dlg.change(f => f.storage[vb.index].backup = checked)
                                }
                            }
                        }
                    }
                    Repeater { model: dlg.issuesOf("storage"); IssueCard { required property var modelData; issue: modelData; host: dlg } }
                }
            }

            // ---------------------------------------------------- Safety
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    Note { visible: (dlg.chk.issues || []).length === 0; text: "Nothing that NexusOS would refuse to run." }
                    Repeater { model: (dlg.chk.issues || []).filter(i => i.level === "block").concat((dlg.chk.issues || []).filter(i => i.level !== "block")); IssueCard { required property var modelData; issue: modelData; host: dlg } }
                    IssueCard {
                        visible: !!dlg.form && dlg.form.fixed.length > 0
                        issue: ({ id: "fixed", level: "ok", title: "Fixed automatically", detail: dlg.form ? dlg.form.fixed.join(" · ") : "", actions: [] })
                    }
                }
            }

            // ---------------------------------------------------- Review
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: Theme.s3
                        Box {
                            Layout.alignment: Qt.AlignTop
                            Label2 { text: "Files that will be written" }
                            Text {
                                Layout.fillWidth: true
                                color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontSmall; lineHeight: 1.4
                                text: {
                                    if (!dlg.form) return ""
                                    const base = dlg.form.scope === "system" ? "/etc/nexusos/apps/" : "~/.local/share/nexusos/custom-apps/"
                                    const names = Object.keys(dlg.a.files || {}).filter(n => n !== "registry.yaml")
                                    return base + "\n├─ registry/" + dlg.form.id + ".yaml\n└─ " + dlg.form.id + "/\n" + names.map((n, i) => "   " + (i === names.length - 1 ? "└─ " : "├─ ") + n).join("\n")
                                }
                            }
                            Note {
                                visible: !!dlg.form && dlg.form.source.kind === "git"
                                Layout.fillWidth: true
                                text: dlg.form && dlg.form.source.commit ? "source: " + dlg.form.source.repo + " @ " + dlg.form.source.commit.slice(0, 7) : ""
                            }
                        }
                        Box {
                            Layout.alignment: Qt.AlignTop
                            Label2 { text: "Summary" }
                            Repeater {
                                model: {
                                    const f = dlg.form
                                    if (!f) return []
                                    const on = f.services.filter(s => s.enabled)
                                    const web = f.web.port >= 0 && f.ports[f.web.port] ? f.ports[f.web.port] : null
                                    const secrets = f.settings.filter(s => s.kind !== "text").length
                                    const vols = f.storage.filter(r => r.action === "volume" || (r.kind === "volume" && r.action === "keep")).length
                                    const folders = f.storage.filter(r => r.action === "folder").length
                                    return [
                                        dlg.existing ? "" : on.length + " service" + (on.length === 1 ? "" : "s") + (f.services.length > on.length ? " (" + (f.services.length - on.length) + " left out)" : ""),
                                        web ? "web interface on 127.0.0.1:" + web.host : "no web interface",
                                        secrets + " secret" + (secrets === 1 ? "" : "s") + " generated or asked at install, " + (f.settings.length - secrets) + " settings with defaults",
                                        dlg.existing ? "" : vols + " volume" + (vols === 1 ? "" : "s") + (folders ? ", " + folders + " folder" + (folders > 1 ? "s" : "") : ""),
                                        f.scope === "system" ? "for every user on this computer" : "only for you"
                                    ].filter(x => x)
                                }
                                RowLayout {
                                    required property string modelData
                                    spacing: Theme.s2
                                    NxIcon { name: "check"; size: 14; color: Theme.c.positive }
                                    Text { text: parent.modelData; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; Layout.fillWidth: true; wrapMode: Text.Wrap }
                                }
                            }
                        }
                    }
                    Box {
                        id: previewBox
                        readonly property string fname: dlg.existing ? "registry.yaml" : "compose.nexusos.yaml"
                        visible: !!(dlg.a.files || {})[fname]
                        Label2 { text: previewBox.fname === "registry.yaml" ? "Definition" : "compose.nexusos.yaml" }
                        Text {
                            Layout.fillWidth: true
                            text: (dlg.a.files || {})[previewBox.fname] || ""
                            color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall
                            wrapMode: Text.WrapAnywhere
                        }
                    }
                    Note {
                        visible: dlg.editing
                        Layout.fillWidth: true
                        text: "If the application is installed, saving recreates its containers with the new definition. Data volumes are kept."
                    }
                }
            }
        }

        // ======================================================== footer
        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
        RowLayout {
            Layout.fillWidth: true
            spacing: Theme.s2
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                NxIcon { visible: warnText.text.length > 0; name: "warn"; size: 15; color: dlg.a.error ? Theme.c.negative : Theme.c.warning }
                Text {
                    id: warnText
                    objectName: "addProblem"
                    Layout.fillWidth: true
                    text: dlg.a.error ? dlg.a.error
                        : dlg.a.busy === "analyze" ? "" : dlg.form && dlg.firstBlock ? dlg.firstBlock.text : ""
                    color: dlg.a.error ? Theme.c.negative : Theme.c.warning
                    font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                    elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.Wrap
                    TapHandler { onTapped: if (dlg.firstBlock) dlg.go(dlg.firstBlock.tab) }
                }
                BusyIndicator { visible: dlg.busy; running: visible; implicitWidth: 22; implicitHeight: 22 }
            }
            NxButton { text: "Back"; visible: !!dlg.form && tabBar.currentIndex > 0; onClicked: tabBar.currentIndex-- }
            NxButton { text: "Cancel"; onClicked: dlg.close() }
            NxButton {
                objectName: "addAnalyze"
                visible: !dlg.form
                variant: "primary"
                text: dlg.a.busy === "analyze" ? "Analyzing…" : "Analyze"
                enabled: dlg.canAnalyze
                onClicked: dlg.analyze()
            }
            NxButton {
                visible: !!dlg.form && dlg.current !== "review"
                variant: "primary"; text: "Next"
                onClicked: tabBar.currentIndex++
            }
            NxButton {
                objectName: "addCreate"
                visible: !!dlg.form && dlg.current === "review"
                variant: "primary"
                iconName: "check"
                text: dlg.a.busy === "save" ? "Saving…" : dlg.editing ? "Save changes" : "Create application"
                enabled: !dlg.busy && dlg.chk.blockers === 0
                onClicked: { push.stop(); dlg.controller.saveDraft(dlg.form) }
            }
        }
    }

    // "only me" / "every user": a toggle on the source step and on Basics
    component ScopeRow: Rectangle {
        id: scope
        property var host: null
        readonly property bool on: !!host && (host.form ? host.form.scope === "system" : host.allUsers)
        Layout.fillWidth: true
        implicitHeight: 58
        radius: Theme.radiusSmall + 2
        color: Theme.c.background
        border.color: Theme.c.border
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
            spacing: Theme.s3
            NxIcon { name: "user"; size: 18; color: Theme.c.textSecondary }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 1
                Text { text: "Make available to all users on this computer"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
                Text {
                    Layout.fillWidth: true
                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.Wrap
                    text: scope.on ? "Stored in /etc/nexusos/apps · needs your administrator password when you save"
                                   : "Off: only you see this app (stored in your home folder)"
                }
            }
            Switch {
                objectName: "addAllUsers"
                checked: scope.on
                enabled: typeof App === "undefined" || App.canAdmin || checked
                onToggled: { if (scope.host.form) scope.host.change(f => f.scope = checked ? "system" : "user"); else scope.host.allUsers = checked }
            }
        }
    }
}
