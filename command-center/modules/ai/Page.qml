import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
import Nexus.Design

// Nexus AI: chat with local Ollama models. Conversations on the left, the thread in the
// middle and a message box of fixed height (long text scrolls inside it) at the bottom.
Item {
    id: page
    objectName: "aiPage"
    property var controller
    property var confirm
    property string intent: ""
    property bool scrollsItself: true                      // Main.qml: the thread scrolls itself
    readonly property var d: controller ? controller.data : ({})
    readonly property bool online: !!(d.status && d.status.reachable)
    readonly property var models: d.models || []
    readonly property var conv: d.conversation || null
    readonly property string currentModel: conv ? conv.model
        : models.some(m => m.name === d.defaultModel) ? d.defaultModel
        : (d.running || []).length && models.some(m => m.name === d.running[0].name) ? d.running[0].name
        : (models.length ? models[0].name : "")
    readonly property bool localEndpoint: !d.status || /^https?:\/\/(127\.|localhost|\[::1\])/.test(d.status.endpoint || "")
    property int tab: 0                                    // 0 chat, 1 models
    property string search: ""
    property string pendingSave: ""
    readonly property int threadWidth: 820

    // `nexus-center --smoke --screenshots`: also capture the most recent chat.
    property var smokeStates: SmokeMode ? ["chat"] : []
    function applySmokeState(name) {
        if (name === "chat" && (d.conversations || []).length) controller.openConversation(d.conversations[0].id)
        else if (name === "") controller.newChat()
    }

    Component.onCompleted: if (intent === "models") tab = 1

    // ------------------------------------------------------------ helpers
    function ago(ts) {
        const s = Date.now() / 1000 - ts
        if (s < 60) return "now"
        if (s < 3600) return Math.floor(s / 60) + "m"
        if (s < 86400) return Math.floor(s / 3600) + "h"
        return Math.floor(s / 86400) + "d"
    }
    function clock(ts) { return Qt.formatTime(new Date(ts * 1000), "hh:mm") }
    function groupOf(ts) {
        const start = new Date(); start.setHours(0, 0, 0, 0)
        const t = ts * 1000, day = 86400000
        if (t >= start.getTime()) return "Today"
        if (t >= start.getTime() - day) return "Yesterday"
        if (t >= start.getTime() - 7 * day) return "Previous 7 days"
        return "Older"
    }
    // Conversations with a header row before each date group, filtered by the search box.
    function sidebarRows() {
        const q = search.trim().toLowerCase()
        const rows = []
        let last = ""
        for (const c of (d.conversations || [])) {
            if (q && c.title.toLowerCase().indexOf(q) < 0) continue
            const g = groupOf(c.updated)
            if (g !== last) { rows.push({ header: g }); last = g }
            rows.push(c)
        }
        return rows
    }
    function kTokens(n) { return n >= 1024 && n % 1024 === 0 ? (n / 1024) + "k" : n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1) + "k" : String(n) }
    readonly property int contextWindow: (d.options || {}).num_ctx || 4096
    readonly property int usedTokens: {
        let chars = (d.draft || "").length + (conv ? (conv.system_prompt || "").length : 0)
        for (const m of (d.messages || [])) chars += m.content.length
        return Math.round(chars / 4)
    }

    // Split Markdown into prose and fenced code blocks (an unterminated fence while streaming is code).
    function segments(text) {
        const out = []
        const re = /```([\w+#.-]*)[^\n]*\n([\s\S]*?)(```|$)/g
        let at = 0, m
        while ((m = re.exec(text)) !== null) {
            if (m.index > at) out.push({ kind: "md", text: text.slice(at, m.index) })
            out.push({ kind: "code", lang: m[1].toLowerCase(), code: m[2].replace(/\n$/, ""), open: m[3] !== "```" })
            at = re.lastIndex
            if (m[0].length === 0) break
        }
        if (at < text.length) out.push({ kind: "md", text: text.slice(at).replace(/`{1,2}$/, "") })  // half-streamed fence
        // One block per paragraph, so paragraphs get the same spacing as code blocks.
        const blocks = []
        for (const s of out) {
            if (s.kind === "code") blocks.push(s)
            else for (const para of s.text.split(/\n\s*\n/)) if (para.trim()) blocks.push({ kind: "md", text: para })
        }
        return blocks
    }

    readonly property var hashComment: ["", "sh", "bash", "shell", "zsh", "console", "python", "py", "yaml", "yml", "toml", "ini", "conf", "dockerfile", "ruby", "perl", "make", "makefile", "r"]
    readonly property var keywords: ("and as assert async await break case catch class const continue def default del do done elif else esac except export extends fi finally for from function if import in is lambda let local new nonlocal not or pass raise return self static struct then this throw try type var while with yield true false True False None null nil echo sudo fn pub use impl mut match package interface func go defer select map").split(" ")
    function esc(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;") }
    // A small, dependency-free highlighter: comments, strings, numbers, keywords and calls.
    function highlight(code, lang) {
        const c = Theme.dark
            ? { k: "#7AB8F5", s: "#E5B95C", n: "#E08F6A", f: "#4FD8CE", c: "#5F7C82" }
            : { k: "#1F63B0", s: "#9A6B0F", n: "#B3532C", f: "#1E8F88", c: "#6D8187" }
        const comment = hashComment.indexOf(lang) >= 0 ? "#[^\\n]*" : "\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?\\*\\/"
        const re = new RegExp("(" + comment + ")|(\"(?:\\\\.|[^\"\\\\\\n])*\"|'(?:\\\\.|[^'\\\\\\n])*'|`[^`]*`)|\\b(\\d+(?:\\.\\d+)?)\\b|\\b([A-Za-z_][\\w]*)\\b", "g")
        let html = "", at = 0, m
        while ((m = re.exec(code)) !== null) {
            html += esc(code.slice(at, m.index))
            const t = esc(m[0])
            if (m[1]) html += "<span style='color:" + c.c + "'><i>" + t + "</i></span>"
            else if (m[2]) html += "<span style='color:" + c.s + "'>" + t + "</span>"
            else if (m[3]) html += "<span style='color:" + c.n + "'>" + t + "</span>"
            else if (keywords.indexOf(m[4]) >= 0) html += "<span style='color:" + c.k + "'>" + t + "</span>"
            else if (code.charAt(re.lastIndex) === "(") html += "<span style='color:" + c.f + "'>" + t + "</span>"
            else html += t
            at = re.lastIndex
        }
        return html + esc(code.slice(at))
    }
    function fileFor(lang) {
        const ext = { python: "py", py: "py", bash: "sh", sh: "sh", shell: "sh", javascript: "js", js: "js", typescript: "ts", yaml: "yaml", yml: "yaml", json: "json", qml: "qml", rust: "rs", go: "go", c: "c", cpp: "cpp", html: "html", css: "css", toml: "toml", ini: "ini", dockerfile: "Dockerfile", sql: "sql" }[lang]
        return ext === "Dockerfile" ? ext : "snippet." + (ext || "txt")
    }
    function sendNow() {
        const text = composer.text
        if (d.streaming || !online || (!text.trim() && !(d.attachments || []).length)) return
        if (conv) controller.send(text)
        else controller.sendNew(currentModel, text)
        composer.text = ""
    }

    FileDialog {
        id: attachDialog
        title: "Attach a text file"
        fileMode: FileDialog.OpenFile
        nameFilters: ["Text and code (*.txt *.md *.log *.py *.sh *.js *.ts *.qml *.json *.yaml *.yml *.toml *.ini *.conf *.cfg *.c *.h *.cpp *.rs *.go *.html *.css *.sql *.csv)", "All files (*)"]
        onAccepted: controller.attach(selectedFile.toString())
    }
    FileDialog {
        id: saveDialog
        title: "Save as"
        fileMode: FileDialog.SaveFile
        onAccepted: controller.saveText(selectedFile.toString(), page.pendingSave)
    }
    FileDialog {
        id: exportDialog
        title: "Export conversation"
        fileMode: FileDialog.SaveFile
        nameFilters: ["Markdown (*.md)"]
        onAccepted: controller.exportConversation(selectedFile.toString())
    }

    RowLayout {
        anchors.fill: parent
        spacing: 0

        // ============================================================ conversations
        Rectangle {
            Layout.preferredWidth: 272
            Layout.fillHeight: true
            color: Theme.c.surface
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.c.border }
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: Theme.s3
                anchors.rightMargin: Theme.s3 + 1
                spacing: Theme.s2

                RowLayout {
                    spacing: 10
                    Layout.bottomMargin: Theme.s1
                    Rectangle {
                        width: 34; height: 34; radius: 10
                        gradient: Gradient { GradientStop { position: 0; color: "#3DD9CF" } GradientStop { position: 1; color: "#1A8C86" } }
                        NxIcon { anchors.centerIn: parent; name: "spark"; size: 19; color: "#06211F" }
                    }
                    ColumnLayout {
                        spacing: 0
                        Text { text: "Nexus AI"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 15; font.weight: Font.Bold }
                        RowLayout {
                            spacing: 6
                            Rectangle { width: 7; height: 7; radius: 3.5; color: page.online ? Theme.c.positive : Theme.c.textSecondary }
                            Text {
                                text: page.online ? "Ollama " + (d.status.version || "") + " · running" : (d.status ? "Ollama is not running" : "Checking Ollama…")
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
                            }
                        }
                    }
                }

                // New chat
                AbstractButton {
                    id: newChatBtn
                    Layout.fillWidth: true
                    implicitHeight: 40
                    hoverEnabled: true
                    enabled: page.online
                    onClicked: { controller.newChat(); composer.focusInput() }
                    background: Rectangle { radius: 10; color: Theme.c.accent; opacity: newChatBtn.enabled ? (newChatBtn.hovered ? 0.9 : 1) : 0.45 }
                    contentItem: RowLayout {
                        spacing: Theme.s2
                        Item { width: 2 }
                        NxIcon { name: "plus"; size: 17; color: Theme.c.textOnAccent }
                        Text { text: "New chat"; color: Theme.c.textOnAccent; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody + 1; font.weight: Font.DemiBold; Layout.fillWidth: true }
                        Rectangle {
                            implicitWidth: nk.implicitWidth + 10; implicitHeight: 20; radius: 5; color: Qt.rgba(0, 0, 0, 0.14)
                            Text { id: nk; anchors.centerIn: parent; text: "Ctrl N"; color: Theme.c.textOnAccent; font.family: Theme.fontFamily; font.pixelSize: 10; font.weight: Font.DemiBold }
                        }
                        Item { width: 2 }
                    }
                    Shortcut { sequence: "Ctrl+N"; enabled: page.online && page.visible; onActivated: newChatBtn.clicked() }
                }

                // Search
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 36
                    radius: 9
                    color: Theme.c.background
                    border.color: searchField.activeFocus ? Theme.c.accent : Theme.c.border
                    RowLayout {
                        anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 8
                        spacing: Theme.s2
                        NxIcon { name: "search"; size: 15 }
                        TextField {
                            id: searchField
                            Layout.fillWidth: true
                            placeholderText: "Search chats"
                            placeholderTextColor: Theme.c.textSecondary
                            color: Theme.c.text
                            font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                            background: null
                            leftPadding: 0
                            onTextChanged: page.search = text
                            Keys.onEscapePressed: text = ""
                        }
                    }
                }

                ListView {
                    id: convList
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.topMargin: Theme.s1
                    clip: true
                    spacing: 2
                    model: page.sidebarRows()
                    ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                    delegate: Loader {
                        id: rowLoader
                        required property var modelData
                        width: convList.width
                        sourceComponent: modelData.header ? groupHeader : convRow
                        Component {
                            id: groupHeader
                            Text {
                                text: rowLoader.modelData.header.toUpperCase()
                                topPadding: 12; bottomPadding: 4; leftPadding: 8
                                color: Theme.c.textSecondary; opacity: 0.8
                                font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold; font.letterSpacing: 0.9
                            }
                        }
                        Component {
                            id: convRow
                            AbstractButton {
                                id: row
                                readonly property bool current: page.conv && page.conv.id === rowLoader.modelData.id
                                implicitHeight: 36
                                hoverEnabled: true
                                onClicked: controller.openConversation(rowLoader.modelData.id)
                                background: Rectangle {
                                    radius: 8
                                    color: row.current ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.13) : row.hovered ? Theme.c.surfaceElevated : "transparent"
                                    Rectangle { visible: row.current; x: 0; y: 9; width: 3; height: parent.height - 18; radius: 1.5; color: Theme.c.accent }
                                }
                                contentItem: RowLayout {
                                    spacing: 10
                                    Item { width: 2 }
                                    NxIcon { name: "chat"; size: 15; color: row.current ? Theme.c.accent : Theme.c.textSecondary }
                                    Text { text: rowLoader.modelData.title; color: row.current ? Theme.c.text : Theme.c.text; opacity: row.current ? 1 : 0.85; elide: Text.ElideRight; Layout.fillWidth: true; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
                                    Text { visible: !row.hovered; text: page.ago(rowLoader.modelData.updated); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                    NxIconButton {
                                        visible: row.hovered
                                        iconName: "trash"; iconSize: 14; implicitWidth: 24; implicitHeight: 24; tip: "Delete chat"
                                        onClicked: confirm.ask("Delete chat", rowLoader.modelData.title, [], "Delete", true, () => controller.deleteConversation(rowLoader.modelData.id))
                                    }
                                    Item { width: 2 }
                                }
                            }
                        }
                    }
                    Text {
                        anchors.centerIn: parent
                        visible: convList.count === 0
                        text: page.search ? "No chats match" : "Your chats appear here"
                        color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
                    }
                }

                // Loaded model and its memory
                Rectangle {
                    id: modelCard
                    readonly property var r: (d.running || [])[0]
                    Layout.fillWidth: true
                    implicitHeight: cardCol.implicitHeight + 24
                    radius: 10
                    color: Theme.c.background
                    border.color: Theme.c.border
                    visible: page.online
                    ColumnLayout {
                        id: cardCol
                        anchors.fill: parent; anchors.margins: 12
                        spacing: 8
                        RowLayout {
                            spacing: 9
                            NxIcon { name: "cpu"; size: 16; color: modelCard.r ? Theme.c.accent : Theme.c.textSecondary }
                            ColumnLayout {
                                spacing: 0
                                Layout.fillWidth: true
                                Text { text: modelCard.r ? modelCard.r.name : "No model loaded"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideRight; Layout.fillWidth: true }
                                Text {
                                                                        text: modelCard.r ? "Loaded · " + Theme.bytes(modelCard.r.size_bytes) + " · " + modelCard.r.mode : "Loads with the first message"
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true
                                }
                            }
                        }
                        RowLayout {
                            visible: !!modelCard.r
                            Text { text: "On GPU"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; Layout.fillWidth: true }
                            Text { text: modelCard.r ? Math.round(100 * modelCard.r.vram_bytes / Math.max(1, modelCard.r.size_bytes)) + "%" : ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        }
                        Rectangle {
                            visible: !!modelCard.r
                            Layout.fillWidth: true; height: 5; radius: 2.5; color: Theme.c.border
                            Rectangle { height: parent.height; radius: 2.5; color: Theme.c.accent; width: modelCard.r ? parent.width * Math.min(1, modelCard.r.vram_bytes / Math.max(1, modelCard.r.size_bytes)) : 0 }
                        }
                    }
                }
            }
        }

        // ============================================================ main column
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: 0

            // ---------------------------------------------------- top bar
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: 58
                color: "transparent"
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: Theme.s5
                    anchors.rightMargin: Theme.s4
                    spacing: 10

                    TextInput {
                        id: titleEdit
                        Layout.maximumWidth: 420
                        text: page.tab === 1 ? "Models" : page.conv ? page.conv.title : "New chat"
                        readOnly: !page.conv || page.tab === 1
                        color: Theme.c.text
                        font.family: Theme.fontFamily; font.pixelSize: 15; font.weight: Font.DemiBold
                        clip: true
                        autoScroll: activeFocus
                        selectByMouse: true
                        onEditingFinished: if (page.conv && text.trim() && text !== page.conv.title) controller.renameConversation(page.conv.id, text)
                        Keys.onEscapePressed: { text = page.conv ? page.conv.title : ""; focus = false }
                    }
                    NxIconButton { visible: !!page.conv && page.tab === 0; iconName: "rename"; iconSize: 14; implicitWidth: 26; implicitHeight: 26; tip: "Rename"; onClicked: { titleEdit.forceActiveFocus(); titleEdit.selectAll() } }
                    Item { Layout.fillWidth: true }

                    // Context gauge
                    RowLayout {
                        visible: !!page.conv && page.tab === 0
                        spacing: 7
                        Canvas {
                            id: ring
                            width: 20; height: 20
                            readonly property real frac: Math.min(1, page.usedTokens / page.contextWindow)
                            onFracChanged: requestPaint()
                            onPaint: {
                                const ctx = getContext("2d"); ctx.reset()
                                ctx.lineWidth = 3; ctx.lineCap = "round"
                                ctx.strokeStyle = Theme.c.border; ctx.beginPath(); ctx.arc(10, 10, 7.5, 0, 2 * Math.PI); ctx.stroke()
                                ctx.strokeStyle = frac > 0.85 ? Theme.c.warning : Theme.c.accent
                                ctx.beginPath(); ctx.arc(10, 10, 7.5, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * Math.max(0.02, frac)); ctx.stroke()
                            }
                        }
                        Text {
                            text: "≈" + page.kTokens(page.usedTokens) + " / " + page.kTokens(page.contextWindow) + " context"
                            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
                            HoverHandler { id: ctxHover }
                            ToolTip.visible: ctxHover.hovered
                            ToolTip.text: "Estimated tokens in this chat and the model's context window.\nOlder messages fall out of the window; set a larger one in the message box settings."
                        }
                    }

                    // Model picker
                    ComboBox {
                        id: modelPicker
                        visible: page.tab === 0
                        enabled: page.online && page.models.length > 0 && !d.streaming
                        model: page.models.map(m => m.name)
                        currentIndex: Math.max(0, page.models.findIndex(m => m.name === page.currentModel))
                        onActivated: index => controller.setDefaultModel(page.models[index].name)
                        implicitHeight: 34
                        implicitWidth: Math.max(170, pickerText.implicitWidth + 64)
                        background: Rectangle {
                            radius: 17
                            color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, modelPicker.hovered ? 0.14 : 0.08)
                            border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.45)
                        }
                        contentItem: RowLayout {
                            spacing: 7
                            Item { width: 4 }
                            NxIcon { name: "cpu"; size: 14; color: Theme.c.accent }
                            Text { id: pickerText; text: page.currentModel || "No models"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5; elide: Text.ElideRight; Layout.fillWidth: true }
                        }
                        indicator: NxIcon { x: modelPicker.width - width - 12; y: (modelPicker.height - height) / 2; name: "chevdown"; size: 14 }
                        delegate: ItemDelegate {
                            id: md
                            required property int index
                            required property string modelData
                            readonly property var info: page.models[index] || {}
                            readonly property bool loaded: (d.running || []).some(r => r.name === modelData)
                            width: 300
                            highlighted: modelPicker.highlightedIndex === index
                            contentItem: RowLayout {
                                spacing: 10
                                NxIcon { name: "cpu"; size: 15; color: md.modelData === page.currentModel ? Theme.c.accent : Theme.c.textSecondary }
                                ColumnLayout {
                                    spacing: 0; Layout.fillWidth: true
                                    Text { text: md.modelData; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                    Text { text: [md.info.parameter_size, md.info.quantization, md.info.family].filter(x => x).join(" · "); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                }
                                Rectangle {
                                    visible: md.loaded
                                    implicitWidth: lt.implicitWidth + 10; implicitHeight: 18; radius: 5; color: "transparent"; border.color: Theme.c.positive
                                    Text { id: lt; anchors.centerIn: parent; text: "Loaded"; color: Theme.c.positive; font.family: Theme.fontFamily; font.pixelSize: 10 }
                                }
                                Text { visible: !md.loaded; text: Theme.bytes(md.info.size_bytes); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                            }
                            background: Rectangle { radius: 8; color: md.highlighted || md.modelData === page.currentModel ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.12) : "transparent" }
                        }
                        popup: Popup {
                            y: modelPicker.height + 6
                            x: modelPicker.width - width
                            width: 316
                            padding: 8
                            implicitHeight: Math.min(420, pickCol.implicitHeight + 16)
                            background: Rectangle { color: Theme.c.surfaceElevated; radius: 12; border.color: Theme.c.border }
                            contentItem: ColumnLayout {
                                id: pickCol
                                spacing: 4
                                Text { text: "INSTALLED MODELS"; leftPadding: 8; topPadding: 4; bottomPadding: 4; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold; font.letterSpacing: 0.9 }
                                ListView {
                                    Layout.fillWidth: true
                                    implicitHeight: Math.min(300, contentHeight)
                                    clip: true
                                    model: modelPicker.popup.visible ? modelPicker.delegateModel : null
                                    currentIndex: modelPicker.highlightedIndex
                                }
                                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
                                ItemDelegate {
                                    Layout.fillWidth: true
                                    onClicked: { modelPicker.popup.close(); page.tab = 1 }
                                    contentItem: RowLayout { spacing: 10; NxIcon { name: "plus"; size: 15; color: Theme.c.accent } Text { text: "Get more models…"; color: Theme.c.accent; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold } }
                                    background: Rectangle { radius: 8; color: parent.hovered ? Theme.c.surface : "transparent" }
                                }
                            }
                        }
                    }

                    // Chat | Models
                    Rectangle {
                        implicitWidth: segRow.implicitWidth + 6
                        implicitHeight: 34
                        radius: 9
                        color: Theme.c.surface
                        border.color: Theme.c.border
                        Row {
                            id: segRow
                            anchors.centerIn: parent
                            spacing: 2
                            Repeater {
                                model: ["Chat", "Models"]
                                AbstractButton {
                                    id: segBtn
                                    required property int index
                                    required property string modelData
                                    width: segLabel.implicitWidth + 26; height: 28
                                    hoverEnabled: true
                                    onClicked: page.tab = index
                                    background: Rectangle { radius: 7; color: page.tab === segBtn.index ? Theme.c.surfaceElevated : "transparent"; border.color: page.tab === segBtn.index ? Theme.c.border : "transparent" }
                                    contentItem: Text { id: segLabel; text: segBtn.modelData; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; color: page.tab === segBtn.index || segBtn.hovered ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5 }
                                }
                            }
                        }
                    }
                    NxIconButton {
                        iconName: "more"; tip: "More"
                        onClicked: moreMenu.popup()
                        Menu {
                            id: moreMenu
                            MenuItem { text: "Export as Markdown…"; enabled: !!page.conv; onTriggered: { exportDialog.currentFile = "file://" + (page.conv.title.replace(/[^\w.-]+/g, "-").slice(0, 40) || "chat") + ".md"; exportDialog.open() } }
                            MenuItem { text: "Clear messages"; enabled: !!page.conv && !d.streaming; onTriggered: confirm.ask("Clear messages", page.conv.title, [], "Clear", true, () => controller.clearConversation()) }
                            MenuItem { text: "Delete chat"; enabled: !!page.conv && !d.streaming; onTriggered: confirm.ask("Delete chat", page.conv.title, [], "Delete", true, () => controller.deleteConversation(page.conv.id)) }
                            MenuSeparator {}
                            MenuItem { text: "Start Ollama"; visible: !!(d.status && d.status.cli_installed) && !page.online; height: visible ? implicitHeight : 0; onTriggered: controller.service("start") }
                            MenuItem { text: "Stop Ollama"; visible: !!(page.online && d.serviceState === "active"); height: visible ? implicitHeight : 0; onTriggered: controller.service("stop") }
                            MenuItem { text: "Refresh"; onTriggered: controller.refresh() }
                        }
                    }
                }
            }

            StackLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                currentIndex: page.tab

                // ================================================ chat
                Item {
                    id: chatArea
                    clip: true
                    // subtle glow behind the thread
                    Rectangle {
                        anchors.fill: parent
                        gradient: Gradient {
                            GradientStop { position: 0; color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, Theme.dark ? 0.05 : 0.04) }
                            GradientStop { position: 0.35; color: "transparent" }
                        }
                    }

                    ListView {
                        id: thread
                        anchors.fill: parent
                        visible: !!page.conv
                        clip: true
                        spacing: 26
                        topMargin: 28
                        bottomMargin: dock.height + 24
                        boundsBehavior: Flickable.StopAtBounds
                        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
                        readonly property bool nearEnd: originY + contentHeight + bottomMargin - (contentY + height) < 160
                        property bool stick: true          // follow new text until the user scrolls up
                        property int convId: page.conv ? page.conv.id : -1
                        // Delegates grow as their parts load, so settle at the end a few times.
                        function toEnd() { stick = true; settle.count = 0; settle.restart() }
                        // positionViewAtEnd() ignores bottomMargin (the room under the message box)
                        function atEnd() { contentY = Math.max(originY - topMargin, originY + contentHeight - height + bottomMargin) }
                        Timer { id: settle; property int count: 0; interval: 40; repeat: true
                            onTriggered: { thread.atEnd(); if (++count >= 6) stop() } }
                        onConvIdChanged: toEnd()
                        onMovingChanged: if (!moving) stick = nearEnd
                        onContentHeightChanged: if (stick && !moving) atEnd()
                        model: (d.messages || []).concat(d.streaming ? [{ role: "assistant", content: d.draft || "", ts: Date.now() / 1000, live: true }] : [])
                        onCountChanged: if (count && (stick || d.streaming)) toEnd()
                        delegate: Item {
                            id: msg
                            required property var modelData
                            required property int index
                            readonly property bool mine: modelData.role === "user"
                            readonly property bool last: index === thread.count - 1
                            width: thread.width
                            height: msgBody.implicitHeight
                            Item {
                                id: msgBody
                                width: Math.min(page.threadWidth, thread.width - 64)
                                x: (thread.width - width) / 2
                                implicitHeight: msg.mine ? userCol.implicitHeight : aiRow.implicitHeight

                                // ---- user
                                ColumnLayout {
                                    id: userCol
                                    visible: msg.mine
                                    anchors.right: parent.right
                                    width: Math.min(parent.width * 0.78, userText.implicitWidth + 34)
                                    spacing: 5
                                    Rectangle {
                                        Layout.fillWidth: true
                                        implicitHeight: userText.implicitHeight + 22
                                        radius: 16
                                        gradient: Gradient {
                                            GradientStop { position: 0; color: Theme.dark ? "#17474B" : "#D7EEEC" }
                                            GradientStop { position: 1; color: Theme.c.backgroundSecondary }
                                        }
                                        border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.25)
                                        Rectangle { anchors.right: parent.right; anchors.bottom: parent.bottom; width: 16; height: 16; color: Theme.c.backgroundSecondary; border.color: parent.border.color; visible: false }
                                        TextEdit {
                                            id: userText
                                            x: 16; y: 11
                                            width: Math.min(implicitWidth, msgBody.width * 0.78 - 34)
                                            text: msg.mine ? msg.modelData.content : ""
                                            textFormat: TextEdit.PlainText
                                            wrapMode: TextEdit.Wrap
                                            readOnly: true; selectByMouse: true
                                            color: Theme.c.text
                                            selectionColor: Theme.c.accent; selectedTextColor: Theme.c.textOnAccent
                                            font.family: Theme.fontFamily; font.pixelSize: 14
                                        }
                                    }
                                    Text { Layout.alignment: Qt.AlignRight; text: page.clock(msg.modelData.ts); color: Theme.c.textSecondary; opacity: 0.8; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                }

                                // ---- assistant
                                RowLayout {
                                    id: aiRow
                                    visible: !msg.mine
                                    width: parent.width
                                    spacing: 14
                                    Rectangle {
                                        Layout.alignment: Qt.AlignTop
                                        width: 32; height: 32; radius: 10
                                        gradient: Gradient { GradientStop { position: 0; color: "#3DD9CF" } GradientStop { position: 1; color: "#1A8C86" } }
                                        NxIcon { anchors.centerIn: parent; name: "spark"; size: 17; color: "#06211F" }
                                    }
                                    ColumnLayout {
                                        Layout.fillWidth: true
                                        spacing: 8
                                        RowLayout {
                                            spacing: 9
                                            Layout.topMargin: 5
                                            Text { text: "Nexus AI"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody + 0.5; font.weight: Font.DemiBold }
                                            Text { text: (page.conv ? page.conv.model : "") + " · " + (msg.modelData.live ? "generating" : page.clock(msg.modelData.ts)); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                        }
                                        // typing dots before the first token
                                        Row {
                                            visible: !!msg.modelData.live && !msg.modelData.content
                                            spacing: 5
                                            Layout.topMargin: 4
                                            Repeater {
                                                model: 3
                                                Rectangle {
                                                    required property int index
                                                    width: 7; height: 7; radius: 3.5; color: Theme.c.accent
                                                    SequentialAnimation on opacity {
                                                        loops: Animation.Infinite
                                                        PauseAnimation { duration: index * 160 }
                                                        NumberAnimation { from: 0.25; to: 1; duration: 320 }
                                                        NumberAnimation { from: 1; to: 0.25; duration: 320 }
                                                        PauseAnimation { duration: (2 - index) * 160 }
                                                    }
                                                }
                                            }
                                        }
                                        Repeater {
                                            model: msg.mine ? [] : page.segments(msg.modelData.content)
                                            delegate: Loader {
                                                id: segLoader
                                                required property var modelData
                                                readonly property var seg: modelData
                                                Layout.fillWidth: true
                                                sourceComponent: modelData.kind === "code" ? codeBlock : prose
                                                Component {
                                                    id: prose
                                                    TextEdit {
                                                        text: segLoader.seg.text
                                                        textFormat: TextEdit.MarkdownText
                                                        wrapMode: TextEdit.Wrap
                                                        readOnly: true; selectByMouse: true
                                                        color: Theme.dark ? "#DCE8EA" : Theme.c.text
                                                        selectionColor: Theme.c.accent; selectedTextColor: Theme.c.textOnAccent
                                                        font.family: Theme.fontFamily; font.pixelSize: 14
                                                        onLinkActivated: link => Qt.openUrlExternally(link)
                                                        HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.IBeamCursor }
                                                    }
                                                }
                                                Component {
                                                    id: codeBlock
                                                    Rectangle {
                                                        id: cb
                                                        readonly property bool shell: ["sh", "bash", "shell", "zsh", "console", ""].indexOf(segLoader.seg.lang) >= 0
                                                        readonly property var lines: segLoader.seg.code.split("\n")
                                                        implicitHeight: head.height + codeFlick.height + 1
                                                        radius: 12
                                                        color: Theme.dark ? "#071014" : "#F3F7F8"
                                                        border.color: Theme.c.border
                                                        clip: true
                                                        Rectangle {
                                                            id: head
                                                            width: parent.width; height: 40
                                                            color: Theme.dark ? "#0D1B20" : Theme.c.surfaceElevated
                                                            radius: 12
                                                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 12; color: parent.color }
                                                            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Theme.c.border }
                                                            RowLayout {
                                                                anchors.fill: parent; anchors.leftMargin: 14; anchors.rightMargin: 8
                                                                spacing: 9
                                                                NxIcon { name: cb.shell ? "terminal" : "file"; size: 14 }
                                                                Text { text: cb.shell ? "Terminal" : page.fileFor(segLoader.seg.lang); color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5; font.weight: Font.Medium }
                                                                Rectangle {
                                                                    visible: segLoader.seg.lang.length > 0
                                                                    implicitWidth: langText.implicitWidth + 12; implicitHeight: 18; radius: 5
                                                                    color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.12)
                                                                    Text { id: langText; anchors.centerIn: parent; text: segLoader.seg.lang.toUpperCase(); color: Theme.c.accent; font.family: Theme.fontFamily; font.pixelSize: 10; font.weight: Font.Bold; font.letterSpacing: 0.6 }
                                                                }
                                                                Item { Layout.fillWidth: true }
                                                                NxButton { visible: !cb.shell; text: "Save as…"; variant: "ghost"; iconName: "download"; onClicked: { page.pendingSave = segLoader.seg.code; saveDialog.currentFile = "file://" + page.fileFor(segLoader.seg.lang); saveDialog.open() } }
                                                                NxButton { text: "Copy"; iconName: "copy"; onClicked: controller.copyText(segLoader.seg.code) }
                                                            }
                                                        }
                                                        Flickable {
                                                            id: codeFlick
                                                            anchors.top: head.bottom
                                                            width: parent.width
                                                            height: codeRow.height + 20
                                                            contentWidth: codeRow.width
                                                            contentHeight: height
                                                            flickableDirection: Flickable.HorizontalFlick
                                                            boundsBehavior: Flickable.StopAtBounds
                                                            clip: true
                                                            ScrollBar.horizontal: ScrollBar { policy: codeFlick.contentWidth > codeFlick.width ? ScrollBar.AsNeeded : ScrollBar.AlwaysOff }
                                                            Row {
                                                                id: codeRow
                                                                y: 10
                                                                spacing: 14
                                                                leftPadding: 12; rightPadding: 16
                                                                TextEdit {   // line numbers: same element and block format as the code, so lines align
                                                                    readOnly: true; selectByMouse: false; activeFocusOnPress: false
                                                                    textFormat: TextEdit.RichText
                                                                    text: "<pre align='right' style='margin:0; line-height:140%'>" + cb.lines.map((_, i) => i + 1).join("\n") + "</pre>"
                                                                    color: Theme.dark ? "#3F5A60" : "#9AB0B5"
                                                                    font.family: Theme.monoFamily; font.pixelSize: 13
                                                                }
                                                                TextEdit {
                                                                    text: "<pre style='margin:0; line-height:140%'>" + page.highlight(segLoader.seg.code, segLoader.seg.lang) + "</pre>"
                                                                    textFormat: TextEdit.RichText
                                                                    readOnly: true; selectByMouse: true
                                                                    wrapMode: TextEdit.NoWrap
                                                                    color: Theme.dark ? "#CFE3E5" : Theme.c.text
                                                                    selectionColor: Theme.c.accent; selectedTextColor: Theme.c.textOnAccent
                                                                    font.family: Theme.monoFamily; font.pixelSize: 13
                                                                }
                                                            }
                                                        }
                                                    }
                                                }
                                            }
                                        }
                                        // actions and stats
                                        RowLayout {
                                            visible: !msg.modelData.live
                                            spacing: 2
                                            NxIconButton { iconName: "copy"; iconSize: 15; implicitWidth: 30; implicitHeight: 30; tip: "Copy reply"; onClicked: controller.copyText(msg.modelData.content) }
                                            NxIconButton { visible: msg.last; enabled: !d.streaming; iconName: "refresh"; iconSize: 15; implicitWidth: 30; implicitHeight: 30; tip: "Regenerate"; onClicked: controller.regenerate() }
                                            Rectangle { visible: msg.last && !!(d.stats && d.stats.tokens); width: 1; height: 14; color: Theme.c.border; Layout.leftMargin: 8; Layout.rightMargin: 8 }
                                            Text {
                                                visible: msg.last && !!(d.stats && d.stats.tokens)
                                                text: d.stats ? "<b>" + d.stats.tokens + "</b> tokens    <b>" + d.stats.tokens_per_second + "</b> tok/s    <b>" + d.stats.first_token_seconds + " s</b> to first token" : ""
                                                textFormat: Text.StyledText
                                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // Jump to latest
                    AbstractButton {
                        visible: !!page.conv && thread.count > 0 && !thread.nearEnd
                        anchors.horizontalCenter: parent.horizontalCenter
                        anchors.bottom: dock.top
                        anchors.bottomMargin: 10
                        z: 3
                        implicitHeight: 32
                        implicitWidth: jumpRow.implicitWidth + 26
                        hoverEnabled: true
                        onClicked: thread.toEnd()
                        background: Rectangle { radius: 16; color: Theme.c.surfaceElevated; border.color: Theme.c.border }
                        contentItem: Item { RowLayout { id: jumpRow; anchors.centerIn: parent; spacing: 6; NxIcon { name: "down"; size: 14; color: Theme.c.text } Text { text: "Jump to latest"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1 } } }
                    }

                    // ------------------------------------------------ empty state (new chat / offline)
                    ColumnLayout {
                        id: hero
                        visible: !page.conv
                        width: Math.min(780, parent.width - 64)
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: Math.max(32, (parent.height - implicitHeight) / 2 - 30)
                        spacing: 0
                        Rectangle {
                            Layout.alignment: Qt.AlignHCenter
                            width: 64; height: 64; radius: 20
                            gradient: Gradient { GradientStop { position: 0; color: "#3DD9CF" } GradientStop { position: 1; color: "#145E5A" } }
                            border.width: 8; border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.08)
                            NxIcon { anchors.centerIn: parent; name: "spark"; size: 30; color: "#06211F" }
                        }
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.topMargin: 24
                            text: !d.status ? "Connecting to Ollama…"
                                : !page.online ? "Ollama is not running"
                                : page.models.length === 0 ? "Download a model to start"
                                : "What are we building today?"
                            color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 28; font.weight: Font.Bold
                        }
                        Text {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.topMargin: 6
                            Layout.maximumWidth: hero.width
                            horizontalAlignment: Text.AlignHCenter
                            wrapMode: Text.Wrap
                            text: !d.status ? ""
                                : !page.online ? (d.status.cli_installed ? "Start it here or with ollama.service. Nothing runs until you do."
                                                  : "Install the Ollama application in Nexus Applications (or the Local AI profile). Models are never downloaded automatically.")
                                : page.models.length === 0 ? "Open Models and download one, for example llama3.2:3b (about 2 GB)."
                                : "Ask about code, your system or your containers." + (page.localEndpoint ? " Everything runs locally." : "")
                            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 14
                        }
                        RowLayout {
                            Layout.alignment: Qt.AlignHCenter
                            Layout.topMargin: 18
                            visible: !!d.status && (!page.online || page.models.length === 0)
                            spacing: Theme.s2
                            NxButton { text: "Start Ollama"; variant: "primary"; visible: !!(d.status && d.status.cli_installed) && !page.online; onClicked: controller.service("start") }
                            NxButton { text: "Nexus Applications"; visible: !!d.status && !page.online && !d.status.cli_installed; variant: "primary"; onClicked: App.navigate("applications", "app:ollama") }
                            NxButton { text: "Open Models"; visible: page.online; variant: "primary"; onClicked: page.tab = 1 }
                            NxButton { text: "Retry"; onClicked: controller.refresh() }
                        }
                        Item { id: heroSlot; Layout.fillWidth: true; Layout.topMargin: 30; implicitHeight: page.online && page.models.length ? composer.implicitHeight : 0; visible: implicitHeight > 0 }
                        GridLayout {
                            Layout.fillWidth: true
                            Layout.topMargin: 22
                            visible: page.online && page.models.length > 0
                            columns: 2
                            columnSpacing: 12; rowSpacing: 12
                            Repeater {
                                model: [
                                    { icon: "terminal", color: "#31C6BD", title: "Write a shell script", text: "Back up ~/Projects to an external drive every night" },
                                    { icon: "alert", color: "#E08F6A", title: "Explain an error", text: "Paste a journalctl line or a Python traceback and find the cause" },
                                    { icon: "box", color: "#7AB8F5", title: "Compose a container stack", text: "Postgres and pgAdmin with volumes and loopback-only ports" },
                                    { icon: "shield", color: "#3DBE7A", title: "Harden this machine", text: "Review SSH, firewall and automatic update settings" }
                                ]
                                AbstractButton {
                                    id: sug
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: sugRow.implicitHeight + 28
                                    hoverEnabled: true
                                    onClicked: { composer.text = modelData.text; composer.focusInput() }
                                    background: Rectangle {
                                        radius: 14
                                        color: sug.hovered ? Theme.c.surfaceElevated : Theme.c.surface
                                        border.color: sug.hovered ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.5) : Theme.c.border
                                    }
                                    contentItem: Item {
                                        RowLayout {
                                            id: sugRow
                                            anchors.left: parent.left; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                                            anchors.leftMargin: 16; anchors.rightMargin: 16
                                            spacing: 13
                                            Rectangle {
                                                Layout.alignment: Qt.AlignTop
                                                width: 34; height: 34; radius: 10
                                                color: Qt.rgba(Qt.color(sug.modelData.color).r, Qt.color(sug.modelData.color).g, Qt.color(sug.modelData.color).b, 0.13)
                                                NxIcon { anchors.centerIn: parent; name: sug.modelData.icon; size: 17; color: sug.modelData.color }
                                            }
                                            ColumnLayout {
                                                Layout.fillWidth: true
                                                spacing: 2
                                                Text { text: sug.modelData.title; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody + 0.5; font.weight: Font.DemiBold }
                                                Text { text: sug.modelData.text; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5; wrapMode: Text.Wrap; Layout.fillWidth: true }
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // ------------------------------------------------ dock with the message box
                    Item {
                        id: dock
                        visible: !!page.conv
                        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
                        height: dockSlot.implicitHeight + 46
                        z: 2
                        Rectangle {
                            anchors.fill: parent
                            anchors.topMargin: -36
                            gradient: Gradient {
                                GradientStop { position: 0; color: "transparent" }
                                GradientStop { position: 0.35; color: Qt.rgba(Theme.c.background.r, Theme.c.background.g, Theme.c.background.b, 0.94) }
                                GradientStop { position: 1; color: Theme.c.background }
                            }
                        }
                        Item {
                            id: dockSlot
                            width: Math.min(page.threadWidth + 20, parent.width - 48)
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.bottom: footer.top; anchors.bottomMargin: 8
                            implicitHeight: composer.implicitHeight
                            height: implicitHeight
                        }
                        Row {
                            id: footer
                            anchors.horizontalCenter: parent.horizontalCenter
                            anchors.bottom: parent.bottom; anchors.bottomMargin: 12
                            spacing: 6
                            NxIcon { name: page.localEndpoint ? "lock" : "globe"; size: 12; anchors.verticalCenter: parent.verticalCenter }
                            Text {
                                text: page.localEndpoint ? "Runs on this PC with Ollama — nothing leaves your machine."
                                                         : "Connected to Ollama at " + (d.status ? d.status.endpoint : "")
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                            }
                        }
                    }

                    // ------------------------------------------------ the message box (one instance, moved between slots)
                    Rectangle {
                        id: composer
                        parent: page.conv ? dockSlot : heroSlot
                        anchors.left: parent ? parent.left : undefined
                        anchors.right: parent ? parent.right : undefined
                        anchors.top: parent ? parent.top : undefined
                        visible: page.online && page.models.length > 0
                        property alias text: input.text
                        function focusInput() { input.forceActiveFocus() }
                        readonly property var attachments: d.attachments || []
                        readonly property int inputHeight: 100          // fixed: ~4 lines, the rest scrolls inside
                        implicitHeight: (attachments.length ? 50 : 0) + inputHeight + 52
                        radius: 18
                        color: Theme.dark ? "#11222A" : Theme.c.surface
                        border.color: input.activeFocus ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.7) : Theme.c.border
                        Rectangle {   // focus glow
                            anchors.fill: parent; anchors.margins: -4
                            radius: 22; color: "transparent"
                            border.width: 4
                            border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, input.activeFocus ? 0.10 : 0)
                        }

                        ColumnLayout {
                            anchors.fill: parent
                            spacing: 0
                            // attachments
                            Flow {
                                visible: composer.attachments.length > 0
                                Layout.fillWidth: true
                                Layout.leftMargin: 12; Layout.rightMargin: 12; Layout.topMargin: 10
                                Layout.preferredHeight: 40
                                spacing: 8
                                Repeater {
                                    model: composer.attachments
                                    Rectangle {
                                        required property var modelData
                                        required property int index
                                        width: chipRow.implicitWidth + 16; height: 40; radius: 10
                                        color: Theme.c.surfaceElevated; border.color: Theme.c.border
                                        RowLayout {
                                            id: chipRow
                                            anchors.centerIn: parent
                                            spacing: 9
                                            Rectangle { width: 26; height: 26; radius: 7; color: Qt.rgba(Theme.c.accentSecondary.r, Theme.c.accentSecondary.g, Theme.c.accentSecondary.b, 0.16); NxIcon { anchors.centerIn: parent; name: "file"; size: 14; color: Theme.c.accentSecondary } }
                                            ColumnLayout {
                                                spacing: -1
                                                Text { text: modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5 }
                                                Text { text: (modelData.lang || "text").toUpperCase() + " · " + Theme.bytes(modelData.size); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 11 }
                                            }
                                            NxIconButton { iconName: "x"; iconSize: 13; implicitWidth: 22; implicitHeight: 22; tip: "Remove"; onClicked: controller.detach(index) }
                                        }
                                    }
                                }
                            }
                            // fixed-height text area
                            ScrollView {
                                id: inputScroll
                                Layout.fillWidth: true
                                Layout.preferredHeight: composer.inputHeight
                                Layout.maximumHeight: composer.inputHeight
                                Layout.topMargin: 6
                                clip: true
                                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                                ScrollBar.vertical: ScrollBar {
                                    parent: inputScroll
                                    x: inputScroll.width - width - 4; y: 4
                                    height: inputScroll.height - 8
                                    policy: ScrollBar.AsNeeded
                                    contentItem: Rectangle { implicitWidth: 4; radius: 2; color: Theme.c.border }
                                }
                                TextArea {
                                    id: input
                                    wrapMode: TextArea.Wrap
                                    placeholderText: d.streaming ? "Nexus AI is answering… you can type your next message" : "Ask Nexus AI anything…"
                                    placeholderTextColor: Theme.c.textSecondary
                                    color: Theme.c.text
                                    selectionColor: Theme.c.accent; selectedTextColor: Theme.c.textOnAccent
                                    font.family: Theme.fontFamily; font.pixelSize: 14
                                    leftPadding: 16; rightPadding: 18; topPadding: 8; bottomPadding: 6
                                    background: null
                                    Keys.onPressed: e => {
                                        if ((e.key === Qt.Key_Return || e.key === Qt.Key_Enter) && !(e.modifiers & Qt.ShiftModifier)) {
                                            page.sendNow(); e.accepted = true
                                        }
                                    }
                                }
                            }
                            // tools
                            RowLayout {
                                Layout.fillWidth: true
                                Layout.leftMargin: 10; Layout.rightMargin: 10; Layout.bottomMargin: 10; Layout.topMargin: 4
                                spacing: 6
                                NxIconButton { iconName: "clip"; iconSize: 17; implicitWidth: 32; implicitHeight: 32; tip: "Attach a text file (code, logs, configs)"; onClicked: attachDialog.open() }

                                // persona / system prompt
                                AbstractButton {
                                    id: personaBtn
                                    readonly property var match: (d.personas || []).find(p => p.prompt === (page.conv ? page.conv.system_prompt : d.systemPrompt))
                                    implicitHeight: 32
                                    implicitWidth: personaRow.implicitWidth + 20
                                    hoverEnabled: true
                                    onClicked: personaPop.open()
                                    background: Rectangle { radius: 8; color: personaBtn.hovered ? Theme.c.surfaceElevated : "transparent"; border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.4) }
                                    contentItem: Item { RowLayout { id: personaRow; anchors.centerIn: parent; spacing: 6; NxIcon { name: "user"; size: 14; color: Theme.c.accent } Text { text: personaBtn.match ? personaBtn.match.name : "Custom prompt"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5 } NxIcon { name: "chevdown"; size: 13 } } }
                                    ToolTip.visible: hovered; ToolTip.delay: 500; ToolTip.text: "Persona (system prompt) for this chat"
                                    Popup {
                                        id: personaPop
                                        y: -height - 8
                                        width: 380
                                        padding: 10
                                        onOpened: promptEdit.text = page.conv ? page.conv.system_prompt : (d.systemPrompt || "")
                                        background: Rectangle { color: Theme.c.surfaceElevated; radius: 12; border.color: Theme.c.border }
                                        contentItem: ColumnLayout {
                                            spacing: 6
                                            Text { text: "PERSONA"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold; font.letterSpacing: 0.9 }
                                            Repeater {
                                                model: d.personas || []
                                                ItemDelegate {
                                                    required property var modelData
                                                    Layout.fillWidth: true
                                                    onClicked: { controller.setSystemPrompt(modelData.prompt); personaPop.close() }
                                                    contentItem: ColumnLayout {
                                                        spacing: 0
                                                        Text { text: modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
                                                        Text { text: modelData.prompt || "No system prompt: the model's own behaviour"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                                    }
                                                    background: Rectangle { radius: 8; color: personaBtn.match && personaBtn.match.name === modelData.name ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.12) : parent.hovered ? Theme.c.surface : "transparent" }
                                                }
                                            }
                                            Text { text: "CUSTOM"; Layout.topMargin: 6; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 11; font.weight: Font.DemiBold; font.letterSpacing: 0.9 }
                                            ScrollView {
                                                Layout.fillWidth: true
                                                Layout.preferredHeight: 96
                                                TextArea {
                                                    id: promptEdit
                                                    wrapMode: TextArea.Wrap
                                                    placeholderText: "You are a helpful assistant that…"
                                                    placeholderTextColor: Theme.c.textSecondary
                                                    color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                                                    background: Rectangle { color: Theme.c.background; radius: 8; border.color: promptEdit.activeFocus ? Theme.c.accent : Theme.c.border }
                                                }
                                            }
                                            RowLayout {
                                                Text { text: page.conv ? "Applies to this chat and new chats" : "Applies to new chats"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; Layout.fillWidth: true }
                                                NxButton { text: "Use prompt"; variant: "primary"; onClicked: { controller.setSystemPrompt(promptEdit.text); personaPop.close() } }
                                            }
                                        }
                                    }
                                }

                                // creativity / context
                                AbstractButton {
                                    id: tempBtn
                                    readonly property real temp: (d.options || {}).temperature !== undefined && (d.options || {}).temperature !== null ? d.options.temperature : 0.7
                                    readonly property var preset: (d.temperatures || []).find(t => Math.abs(t.value - temp) < 0.01)
                                    implicitHeight: 32
                                    implicitWidth: tempRow.implicitWidth + 20
                                    hoverEnabled: true
                                    onClicked: tempPop.open()
                                    background: Rectangle { radius: 8; color: tempBtn.hovered ? Theme.c.surfaceElevated : "transparent"; border.color: Theme.c.border }
                                    contentItem: Item { RowLayout { id: tempRow; anchors.centerIn: parent; spacing: 6; NxIcon { name: "sliders"; size: 14 } Text { text: (tempBtn.preset ? tempBtn.preset.name : "Custom") + " · " + tempBtn.temp.toFixed(1); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5 } } }
                                    ToolTip.visible: hovered; ToolTip.delay: 500; ToolTip.text: "Creativity (temperature) and context window"
                                    Popup {
                                        id: tempPop
                                        y: -height - 8
                                        width: 340
                                        padding: 14
                                        background: Rectangle { color: Theme.c.surfaceElevated; radius: 12; border.color: Theme.c.border }
                                        contentItem: ColumnLayout {
                                            spacing: 10
                                            Text { text: "Creativity"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; font.pixelSize: Theme.fontBody }
                                            RowLayout {
                                                spacing: 6
                                                Repeater {
                                                    model: d.temperatures || []
                                                    NxButton {
                                                        required property var modelData
                                                        Layout.fillWidth: true
                                                        text: modelData.name
                                                        variant: tempBtn.preset && tempBtn.preset.name === modelData.name ? "primary" : "secondary"
                                                        onClicked: controller.setOptions(modelData.value, (d.options || {}).num_ctx || 0)
                                                    }
                                                }
                                            }
                                            RowLayout {
                                                Slider {
                                                    id: tempSlider
                                                    Layout.fillWidth: true
                                                    from: 0; to: 2; stepSize: 0.1
                                                    value: tempBtn.temp
                                                    onMoved: controller.setOptions(value, (d.options || {}).num_ctx || 0)
                                                }
                                                Text { text: tempSlider.value.toFixed(1); color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall + 1 }
                                            }
                                            Text { text: "Context window"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; font.pixelSize: Theme.fontBody }
                                            RowLayout {
                                                spacing: 6
                                                Repeater {
                                                    model: [{ n: "Default", v: 0 }, { n: "8k", v: 8192 }, { n: "16k", v: 16384 }, { n: "32k", v: 32768 }, { n: "64k", v: 65536 }]
                                                    NxButton {
                                                        required property var modelData
                                                        Layout.fillWidth: true
                                                        text: modelData.n
                                                        variant: ((d.options || {}).num_ctx || 0) === modelData.v ? "primary" : "secondary"
                                                        onClicked: controller.setOptions(tempBtn.temp, modelData.v)
                                                    }
                                                }
                                            }
                                            Text { text: "Larger windows remember more of the chat but use more memory."; wrapMode: Text.Wrap; Layout.fillWidth: true; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                        }
                                    }
                                }

                                Item { Layout.fillWidth: true }
                                Text {
                                    visible: composer.width > 620
                                    text: "<b>Enter</b> send   <b>Shift+Enter</b> new line"
                                    textFormat: Text.StyledText
                                    color: Theme.c.textSecondary; opacity: 0.85; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                }
                                Text {
                                    visible: input.length > 0
                                    Layout.leftMargin: 8
                                    text: "≈" + page.kTokens(Math.ceil(input.length / 4)) + " tokens"
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                }
                                // Send / Stop
                                AbstractButton {
                                    id: sendBtn
                                    Layout.leftMargin: 6
                                    implicitHeight: 38
                                    implicitWidth: d.streaming ? stopRow.implicitWidth + 26 : 38
                                    hoverEnabled: true
                                    enabled: d.streaming || input.length > 0 || composer.attachments.length > 0
                                    onClicked: d.streaming ? controller.stop() : page.sendNow()
                                    ToolTip.visible: hovered; ToolTip.delay: 500; ToolTip.text: d.streaming ? "Stop generating" : "Send (Enter)"
                                    background: Rectangle {
                                        radius: 11
                                        color: d.streaming ? Qt.rgba(Theme.c.negative.r, Theme.c.negative.g, Theme.c.negative.b, 0.15) : Theme.c.accent
                                        border.color: d.streaming ? Qt.rgba(Theme.c.negative.r, Theme.c.negative.g, Theme.c.negative.b, 0.55) : "transparent"
                                        opacity: sendBtn.enabled ? (sendBtn.hovered ? 0.88 : 1) : 0.4
                                    }
                                    contentItem: Item {
                                        NxIcon { visible: !d.streaming; anchors.centerIn: parent; name: "up"; size: 18; color: Theme.c.textOnAccent }
                                        RowLayout {
                                            id: stopRow
                                            visible: !!d.streaming
                                            anchors.centerIn: parent
                                            spacing: 7
                                            Rectangle { width: 10; height: 10; radius: 2; color: Theme.c.negative }
                                            Text { text: "Stop"; color: Theme.c.negative; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody - 0.5; font.weight: Font.DemiBold }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }

                // ================================================ models
                Item {
                    ColumnLayout {
                        anchors.fill: parent
                        anchors.margins: Theme.s5
                        spacing: Theme.s3
                        NxErrorState { message: controller ? controller.error : ""; onRetry: controller.refresh() }
                        RowLayout {
                            NxTextField { id: pullName; placeholderText: "Model to download, e.g. llama3.2:3b or qwen2.5-coder:7b"; Layout.fillWidth: true; enabled: page.online }
                            NxButton { text: "Download"; variant: "primary"; enabled: !!(page.online && pullName.text && !d.pull); onClicked: confirm.ask("Download model", "Download " + pullName.text + " from the Ollama registry? Models are several GB.", [], "Download", false, () => controller.pull(pullName.text)) }
                        }
                        RowLayout {
                            visible: !!d.pull
                            Text { text: d.pull ? d.pull.name + ": " + d.pull.status : ""; color: Theme.c.text; font.family: Theme.fontFamily }
                            NxProgress { value: d.pull ? d.pull.fraction : 0; Layout.fillWidth: true }
                            NxButton { text: "Cancel"; onClicked: controller.cancelPull() }
                        }
                        NxTable {
                            id: modelTable
                            Layout.fillWidth: true; Layout.fillHeight: true
                            rows: page.models
                            emptyText: page.online ? "No local models" : "Ollama is not reachable"
                            columns: [{ title: "Model", role: "name", width: 0.3 }, { title: "Size", width: 0.12, format: r => Theme.bytes(r.size_bytes) }, { title: "Parameters", role: "parameter_size", width: 0.13 }, { title: "Quantisation", role: "quantization", width: 0.15 }, { title: "Context", width: 0.15, format: r => d.info && d.info[r.name] && d.info[r.name].context_length ? d.info[r.name].context_length : "" }, { title: "Family", role: "family", width: 0.15 }]
                            onCurrentRowChanged: if (currentRow) controller.showModel(currentRow.name)
                        }
                        RowLayout {
                            NxButton { text: "Delete model"; variant: "danger"; enabled: !!modelTable.currentRow; onClicked: confirm.ask("Delete model", "Delete " + modelTable.currentRow.name + " (" + Theme.bytes(modelTable.currentRow.size_bytes) + ")?", [], "Delete", true, () => controller.deleteModel(modelTable.currentRow.name)) }
                            Text { text: "Loaded now: " + ((d.running || []).map(r => r.name + " " + Theme.bytes(r.size_bytes) + " (" + r.mode + (r.vram_bytes ? ", VRAM " + Theme.bytes(r.vram_bytes) : "") + ")").join(", ") || "none"); color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                        }
                        Text { text: d.gpu ? "GPU acceleration: " + (d.gpu.nvidia.length ? "NVIDIA " + d.gpu.nvidia.join("; ") : d.gpu.amd_rocm_device ? "AMD ROCm device present" : "none detected (CPU inference)") : ""; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                    }
                }
            }
        }
    }

}
