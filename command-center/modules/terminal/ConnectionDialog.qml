import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import Nexus.Design

// Add or edit an SSH connection: Connection · Sign-in · Jump & tunnels · Advanced.
// A password or key passphrase is only held in this dialog until Save puts it in KDE Wallet.
Dialog {
    id: dlg
    objectName: "connectionDialog"
    property var controller
    property var profiles: []
    readonly property var d: controller ? controller.data : ({})
    property var form: null
    property bool editing: false
    property string password: ""
    property string passphrase: ""
    property bool remember: false
    property string pasteStatus: ""
    property bool pasteOk: false
    property bool focusPaste: false
    property int savedSeq: 0
    property bool newKeyOpen: false

    parent: Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(780, parent.width - 48)
    height: Math.min(720, parent.height - 48)
    modal: true
    closePolicy: Popup.CloseOnEscape
    padding: Theme.s5
    header: null
    footer: null
    background: Rectangle { color: Theme.c.surface; border.color: Theme.c.border; radius: Theme.radius + 8 }

    function blank() {
        return { id: "", name: "", host: "", port: 22, user: "", auth: "agent", key_path: null, credential_ref: null, jump_profile_id: null,
                 agent_forwarding: false, agent_forwarding_consent: null, forwards: [], options: {}, group: "Custom", tags: [], favorite: false,
                 konsole_profile: "Nexus", reconnect_on_restore: false, notes: "", production: false }
    }
    function clean(p) {
        const f = JSON.parse(JSON.stringify(p))
        delete f.last; delete f.hostkey
        return f
    }
    function start(f, isEdit) {
        form = f
        editing = isEdit
        password = ""; passphrase = ""
        remember = !!f.credential_ref && f.auth === "key"
        pasteStatus = ""; pasteOk = false
        newKeyOpen = false
        savedSeq = d.saveSeq || 0
        tabBar.currentIndex = 0
        open()
    }
    function startNew(mode) {
        focusPaste = mode === "paste"
        const f = blank()
        const keys = d.keys || []
        if (keys.length) { f.auth = "key"; f.key_path = (keys.find(k => !k.weak) || keys[0]).path }
        start(f, false)
    }
    function edit(p) { focusPaste = false; start(clean(p), true) }
    function duplicate(p) {
        focusPaste = false
        const f = clean(p)
        f.id = ""; f.name = p.name + " copy"; f.credential_ref = null   // the copy gets its own wallet entry
        start(f, false)
    }
    function set(fn) { const f = JSON.parse(JSON.stringify(form)); fn(f); form = f }
    function applyPaste(text) {
        if (!text.trim()) { pasteStatus = ""; return }
        const r = controller.parseCommand(text)
        if (r.error) { pasteStatus = r.error; pasteOk = false; return }
        set(f => {
            f.host = r.host
            if (r.port) f.port = r.port
            if (r.user) f.user = r.user
            if (!f.name) f.name = r.name
            if (r.key_path) { f.auth = "key"; f.key_path = r.key_path }
            if (r.jump) {
                const j = dlg.profiles.find(p => p.name === r.jump || p.host === r.jump.replace(/^.*@/, ""))
                if (j) f.jump_profile_id = j.id
            }
        })
        pasteOk = true
        pasteStatus = "Filled in " + ["host", r.port ? "port" : "", r.user ? "user" : "", r.key_path ? "key" : ""].filter(x => x).join(", ")
    }

    // what blocks Save, by tab
    readonly property var problems: {
        const out = []
        if (!form) return out
        if (!form.name.trim()) out.push({ tab: 0, text: "Give the connection a name" })
        if (!form.host.trim()) out.push({ tab: 0, text: "Enter the host" })
        if (!form.user.trim()) out.push({ tab: 0, text: "Enter the user" })
        if (form.port < 1 || form.port > 65535) out.push({ tab: 0, text: "Port 1–65535" })
        if (form.auth === "key" && !form.key_path) out.push({ tab: 1, text: "Choose a key" })
        if (form.auth === "password" && !password && !form.credential_ref) out.push({ tab: 1, text: "Enter the password" })
        if (form.auth === "key" && remember && !passphrase && !form.credential_ref) out.push({ tab: 1, text: "Enter the key passphrase to remember it" })
        if (form.forwards.some(t => !t.listen_port || (t.kind !== "dynamic" && (!t.dest_host || !t.dest_port)))) out.push({ tab: 2, text: "Complete or remove the tunnel" })
        return out
    }
    function save() {
        if (problems.length) { tabBar.currentIndex = problems[0].tab; return }
        const f = JSON.parse(JSON.stringify(form))
        f.port = Number(f.port)
        f.forwards = f.forwards.map(t => t.kind === "dynamic" ? { kind: t.kind, bind_address: "127.0.0.1", listen_port: Number(t.listen_port) }
                                                            : { kind: t.kind, bind_address: "127.0.0.1", listen_port: Number(t.listen_port), dest_host: t.dest_host, dest_port: Number(t.dest_port) })
        f.rememberPassphrase = remember
        if (f.auth !== "key") f.key_path = null
        controller.saveConnection(JSON.stringify(f), form.auth === "password" ? password : "", form.auth === "key" && remember ? passphrase : "")
    }

    Connections {
        target: dlg.controller
        function onDataChanged() {
            if (dlg.visible && (dlg.d.saveSeq || 0) > dlg.savedSeq) { dlg.savedSeq = dlg.d.saveSeq; dlg.password = ""; dlg.passphrase = ""; dlg.close() }
            if (dlg.visible && dlg.d.newKey && dlg.newKeyOpen) { dlg.set(f => { f.auth = "key"; f.key_path = dlg.d.newKey }); dlg.newKeyOpen = false }
        }
    }
    onClosed: { password = ""; passphrase = "" }

    FileDialog {
        id: keyFile
        title: "Choose a private key"
        currentFolder: "file://" + dlg.controller.homeDir() + "/.ssh"
        onAccepted: dlg.set(f => { f.auth = "key"; f.key_path = dlg.controller.localPath(selectedFile.toString()) })
    }

    // ------------------------------------------------------------ pieces
    component Label2: Text { color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
    component Note: Text { color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.Wrap }
    component Field: ColumnLayout {
        property string label: ""
        default property alias content: fieldBody.data
        spacing: 5
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Label2 { text: parent.label }
        ColumnLayout { id: fieldBody; spacing: 4; Layout.fillWidth: true }
    }
    component Toggle: Rectangle {
        id: tg
        property string icon: ""
        property color iconTone: Theme.c.accent
        property string title: ""
        property string text: ""
        property bool checked: false
        property bool enabled_: true
        signal toggled(bool on)
        Layout.fillWidth: true
        implicitHeight: tgRow.implicitHeight + 2 * Theme.s3
        radius: Theme.radius + 2
        color: Theme.c.background; border.color: Theme.c.border
        opacity: enabled_ ? 1 : 0.55
        RowLayout {
            id: tgRow
            x: Theme.s3; y: Theme.s3; width: parent.width - 2 * Theme.s3
            spacing: Theme.s3
            NxIcon { name: tg.icon; size: 16; color: tg.iconTone }
            ColumnLayout {
                spacing: 1
                Layout.fillWidth: true
                Label2 { text: tg.title; Layout.fillWidth: true; wrapMode: Text.Wrap }
                Note { text: tg.text; visible: text !== ""; Layout.fillWidth: true }
            }
            Switch { checked: tg.checked; enabled: tg.enabled_; onToggled: tg.toggled(checked) }
        }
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
        contentItem: TextInput {
            leftPadding: Theme.s2; rightPadding: 24
            text: combo.editable ? combo.editText : combo.displayText
            readOnly: !combo.editable
            enabled: combo.editable
            color: Theme.c.text; font: combo.font; verticalAlignment: Text.AlignVCenter; clip: true
            onTextEdited: combo.editText = text
        }
        indicator: NxIcon { x: combo.width - width - Theme.s2; anchors.verticalCenter: parent.verticalCenter; name: "chevdown"; size: 14; color: Theme.c.textSecondary }
        popup.background: Rectangle { color: Theme.c.surface; border.color: Theme.c.border; radius: Theme.radiusSmall }
        delegate: ItemDelegate {
            id: comboItem
            required property int index
            required property var modelData
            width: combo.width
            highlighted: combo.highlightedIndex === index
            contentItem: Text { text: typeof comboItem.modelData === "string" ? comboItem.modelData : comboItem.modelData[combo.textRole]; color: Theme.c.text; font: combo.font; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
            background: Rectangle { color: comboItem.highlighted ? Theme.c.backgroundSecondary : "transparent" }
        }
    }

    contentItem: ColumnLayout {
        spacing: 0
        RowLayout {
            spacing: Theme.s3
            Rectangle {
                width: 40; height: 40; radius: 10
                color: Theme.c.surfaceElevated; border.color: Theme.c.border
                NxIcon { anchors.centerIn: parent; name: "services"; size: 19; color: Theme.c.accent }
            }
            ColumnLayout {
                spacing: 1
                Layout.fillWidth: true
                Text { text: dlg.editing ? "Edit " + (dlg.form ? dlg.form.name : "") : "Add connection"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 18; font.weight: Font.Bold; elide: Text.ElideRight; Layout.fillWidth: true }
                Text {
                    visible: !!dlg.form && dlg.form.host !== ""
                    text: dlg.form ? (dlg.form.user ? dlg.form.user + "@" : "") + dlg.form.host + ":" + dlg.form.port : ""
                    color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall + 1
                }
            }
            NxIconButton { iconName: "x"; tip: "Close"; onClicked: dlg.close() }
        }
        NxTabBar {
            id: tabBar
            objectName: "connTabs"
            Layout.fillWidth: true
            Layout.topMargin: Theme.s3
            tabs: ["Connection", "Sign-in", "Jump & tunnels", "Advanced"]
            badges: [0, 1, 2, 3].map(i => dlg.problems.filter(p => p.tab === i).length && dlg.problems.length ? dlg.problems.filter(p => p.tab === i).length : 0)
            badgeTones: ["warning", "warning", "warning", "warning"]
        }

        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.topMargin: Theme.s4
            currentIndex: tabBar.currentIndex
            visible: !!dlg.form

            // -------------------------------------------------- connection
            ScrollView {
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Field {
                        label: "Paste an ssh command or address" + (dlg.editing ? "" : " (optional)")
                        NxTextField {
                            id: pasteField
                            objectName: "pasteCommand"
                            Layout.fillWidth: true
                            font.family: "monospace"
                            placeholderText: "ssh -p 2222 admin@10.0.0.5"
                            onTextEdited: pasteTimer.restart()
                            Timer { id: pasteTimer; interval: 350; onTriggered: dlg.applyPaste(pasteField.text) }
                            Connections { target: dlg; function onOpened() { pasteField.text = ""; if (dlg.focusPaste) pasteField.forceActiveFocus(); else nameField.forceActiveFocus() } }
                        }
                        RowLayout {
                            visible: dlg.pasteStatus !== ""
                            spacing: 4
                            NxIcon { name: dlg.pasteOk ? "check" : "alert"; size: 12; color: dlg.pasteOk ? Theme.c.positive : Theme.c.warning }
                            Note { text: dlg.pasteStatus; color: dlg.pasteOk ? Theme.c.positive : Theme.c.warning }
                        }
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: Theme.s4; rowSpacing: Theme.s3
                        Field {
                            label: "Name"
                            NxTextField { id: nameField; objectName: "connName"; Layout.fillWidth: true; text: dlg.form ? dlg.form.name : ""; onTextEdited: dlg.set(f => f.name = text) }
                        }
                        Field {
                            label: "Group"
                            Combo {
                                Layout.fillWidth: true
                                editable: true
                                model: dlg.d.groups || []
                                editText: dlg.form ? dlg.form.group : ""
                                onActivated: i => dlg.set(f => f.group = (dlg.d.groups || [])[i])
                                onEditTextChanged: if (dlg.form && editText && editText !== dlg.form.group) dlg.set(f => f.group = editText)
                            }
                        }
                        Field {
                            label: "Host"
                            NxTextField { objectName: "connHost"; Layout.fillWidth: true; font.family: "monospace"; text: dlg.form ? dlg.form.host : ""; onTextEdited: dlg.set(f => f.host = text.trim()); placeholderText: "server.example.net or 10.0.0.5" }
                        }
                        RowLayout {
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            spacing: Theme.s3
                            Field {
                                label: "Port"
                                Layout.preferredWidth: 90
                                Layout.fillWidth: false
                                NxTextField { Layout.preferredWidth: 90; font.family: "monospace"; text: dlg.form ? String(dlg.form.port) : "22"; validator: IntValidator { bottom: 1; top: 65535 }
                                    onTextEdited: dlg.set(f => f.port = Number(text) || 0) }
                            }
                            Field {
                                label: "User"
                                NxTextField { objectName: "connUser"; Layout.fillWidth: true; font.family: "monospace"; text: dlg.form ? dlg.form.user : ""; onTextEdited: dlg.set(f => f.user = text.trim()) }
                            }
                        }
                        Field {
                            label: "Tags"
                            NxTextField { Layout.fillWidth: true; placeholderText: "Optional, comma-separated"; text: dlg.form ? dlg.form.tags.join(", ") : ""; onEditingFinished: dlg.set(f => f.tags = text.split(",").map(t => t.trim()).filter(t => t)) }
                        }
                        Field {
                            label: "Notes"
                            NxTextField { Layout.fillWidth: true; placeholderText: "Optional"; text: dlg.form ? dlg.form.notes : ""; onTextEdited: dlg.set(f => f.notes = text) }
                        }
                    }
                    Toggle {
                        icon: "star"; iconTone: Theme.c.warning
                        title: "Favorite"; text: "Shown first in the list"
                        checked: !!dlg.form && dlg.form.favorite
                        onToggled: on => dlg.set(f => f.favorite = on)
                    }
                    Toggle {
                        objectName: "productionToggle"
                        icon: "alert"; iconTone: Theme.c.negative
                        title: "Production server"; text: "Red tag, asks before connecting, never reconnects by itself"
                        checked: !!dlg.form && dlg.form.production
                        onToggled: on => dlg.set(f => { f.production = on; if (on) f.reconnect_on_restore = false })
                    }
                }
            }

            // -------------------------------------------------- sign-in
            ScrollView {
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Rectangle {
                        implicitWidth: authRow.implicitWidth + 8; implicitHeight: 40; radius: Theme.radiusSmall + 2
                        color: Theme.c.background; border.color: Theme.c.border
                        Row {
                            id: authRow
                            anchors.centerIn: parent
                            spacing: 3
                            Seg { objectName: "authKey"; label: "SSH key"; icon: "key"; on: !!dlg.form && dlg.form.auth === "key"; onClicked: dlg.set(f => f.auth = "key") }
                            Seg { objectName: "authPassword"; label: "Password"; icon: "lock"; on: !!dlg.form && dlg.form.auth === "password"; onClicked: dlg.set(f => f.auth = "password") }
                            Seg { objectName: "authAgent"; label: "SSH agent"; icon: "shield"; on: !!dlg.form && dlg.form.auth === "agent"; onClicked: dlg.set(f => f.auth = "agent") }
                        }
                    }

                    // key
                    ColumnLayout {
                        visible: !!dlg.form && dlg.form.auth === "key"
                        spacing: Theme.s2
                        Layout.fillWidth: true
                        Note { text: (dlg.d.keys || []).length ? "Keys in ~/.ssh" : "No keys in ~/.ssh yet"; font.pixelSize: Theme.fontBody }
                        Repeater {
                            model: dlg.d.keys || []
                            Rectangle {
                                id: kr
                                required property var modelData
                                readonly property bool on: !!dlg.form && dlg.form.key_path === modelData.path
                                objectName: "key-" + modelData.name
                                Layout.fillWidth: true
                                implicitHeight: 52
                                radius: Theme.radius + 2
                                color: on ? Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.08) : Theme.c.background
                                border.width: on ? 2 : 1
                                border.color: on ? Theme.c.accent : Theme.c.border
                                TapHandler { onTapped: dlg.set(f => f.key_path = kr.modelData.path) }
                                RowLayout {
                                    anchors.fill: parent
                                    anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                                    spacing: Theme.s3
                                    Rectangle {
                                        width: 16; height: 16; radius: 8
                                        color: kr.on ? Theme.c.accent : "transparent"
                                        border.width: 2; border.color: kr.on ? Theme.c.accent : Theme.c.border
                                        Rectangle { visible: kr.on; anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: Theme.c.background }
                                    }
                                    NxIcon { name: "key"; size: 16; color: kr.on ? Theme.c.accent : Theme.c.textSecondary }
                                    ColumnLayout {
                                        spacing: 1
                                        Layout.fillWidth: true
                                        Text { text: kr.modelData.name; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody }
                                        Note {
                                            Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap
                                            text: [kr.modelData.type + (kr.modelData.type === "RSA" && kr.modelData.bits ? " " + kr.modelData.bits : ""), kr.modelData.comment,
                                                   kr.modelData.protected === true ? "protected by a passphrase" : kr.modelData.protected === false ? "no passphrase" : ""].filter(x => x).join(" · ")
                                        }
                                    }
                                    Rectangle {
                                        visible: kr.modelData.weak || kr.modelData.usedBy > 0
                                        readonly property color tone: kr.modelData.weak ? Theme.c.warning : Theme.c.positive
                                        implicitWidth: usedText.implicitWidth + 18; implicitHeight: 24; radius: 12
                                        color: Qt.rgba(tone.r, tone.g, tone.b, 0.14)
                                        Text { id: usedText; anchors.centerIn: parent; text: kr.modelData.weak ? "Weak" : "Used by " + kr.modelData.usedBy; color: parent.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold }
                                    }
                                }
                            }
                        }
                        Rectangle {
                            // a key chosen outside ~/.ssh
                            visible: !!dlg.form && !!dlg.form.key_path && !(dlg.d.keys || []).some(k => k.path === dlg.form.key_path)
                            Layout.fillWidth: true
                            implicitHeight: 44; radius: Theme.radius + 2
                            color: Theme.c.background; border.width: 2; border.color: Theme.c.accent
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3
                                NxIcon { name: "key"; size: 16; color: Theme.c.accent }
                                Text { text: dlg.form && dlg.form.key_path ? dlg.form.key_path : ""; color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody; Layout.fillWidth: true; elide: Text.ElideMiddle }
                            }
                        }
                        Flow {
                            Layout.fillWidth: true
                            spacing: Theme.s2
                            NxButton { objectName: "newKey"; text: "Create a new key"; iconName: "plus"; onClicked: dlg.newKeyOpen = !dlg.newKeyOpen }
                            NxButton { text: "Choose file…"; iconName: "folder"; onClicked: keyFile.open() }
                            NxButton {
                                text: "Copy public key to server"; iconName: "up"
                                enabled: dlg.editing && !!dlg.form && !!dlg.form.key_path
                                ToolTip.visible: hovered; ToolTip.text: dlg.editing ? "Runs ssh-copy-id in a terminal; you type the server's password there" : "Save the connection first"
                                onClicked: dlg.controller.copyKey(dlg.form.id, dlg.form.key_path)
                            }
                        }
                        Rectangle {
                            visible: dlg.newKeyOpen
                            Layout.fillWidth: true
                            implicitHeight: nkCol.implicitHeight + 2 * Theme.s3
                            radius: Theme.radius + 2
                            color: Theme.c.background; border.color: Theme.c.accent
                            ColumnLayout {
                                id: nkCol
                                x: Theme.s3; y: Theme.s3; width: parent.width - 2 * Theme.s3
                                spacing: Theme.s2
                                Label2 { text: "New Ed25519 key in ~/.ssh" }
                                RowLayout {
                                    spacing: Theme.s2
                                    NxTextField { id: nkName; objectName: "newKeyName"; Layout.fillWidth: true; font.family: "monospace"; placeholderText: "id_ed25519_server"; text: "id_ed25519" + (dlg.form && dlg.form.name ? "_" + dlg.form.name.toLowerCase().replace(/[^a-z0-9]+/g, "_") : "") }
                                    NxTextField { id: nkComment; Layout.fillWidth: true; placeholderText: "Comment (optional)" }
                                }
                                RowLayout {
                                    spacing: Theme.s2
                                    NxTextField { id: nkPass; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Passphrase (recommended)" }
                                    NxTextField { id: nkPass2; Layout.fillWidth: true; echoMode: TextInput.Password; placeholderText: "Repeat passphrase"; invalid: text !== "" && text !== nkPass.text }
                                }
                                RowLayout {
                                    Note { Layout.fillWidth: true; text: nkPass.text === "" ? "Without a passphrase anyone who copies the file can use the key." : "" ; color: Theme.c.warning }
                                    NxButton { text: "Cancel"; onClicked: { dlg.newKeyOpen = false; nkPass.text = ""; nkPass2.text = "" } }
                                    NxButton {
                                        objectName: "createKey"
                                        text: "Create"; variant: "primary"
                                        enabled: /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/.test(nkName.text) && nkPass.text === nkPass2.text
                                        onClicked: {
                                            dlg.controller.generateKey(nkName.text, nkComment.text, nkPass.text)
                                            if (nkPass.text) { dlg.remember = true; dlg.passphrase = nkPass.text }
                                            nkPass.text = ""; nkPass2.text = ""
                                        }
                                    }
                                }
                            }
                        }
                        Toggle {
                            icon: "lock"
                            title: "Remember the key passphrase"
                            text: dlg.form && dlg.form.credential_ref && dlg.form.auth === "key" ? "Saved in KDE Wallet" : "Stored in KDE Wallet, never in a file"
                            checked: dlg.remember
                            onToggled: on => dlg.remember = on
                        }
                        NxTextField {
                            visible: dlg.remember
                            Layout.fillWidth: true
                            echoMode: TextInput.Password
                            text: dlg.passphrase
                            placeholderText: dlg.form && dlg.form.credential_ref ? "Saved · type to change" : "Key passphrase"
                            onTextEdited: dlg.passphrase = text
                        }
                    }

                    // password
                    ColumnLayout {
                        visible: !!dlg.form && dlg.form.auth === "password"
                        spacing: Theme.s2
                        Layout.fillWidth: true
                        Field {
                            label: "Password"
                            NxTextField {
                                objectName: "connPassword"
                                Layout.fillWidth: true
                                echoMode: TextInput.Password
                                text: dlg.password
                                placeholderText: dlg.form && dlg.form.credential_ref ? "Saved · type to change" : ""
                                onTextEdited: dlg.password = text
                            }
                            Note { text: "Saved in KDE Wallet and given to ssh only when it asks. Keys are safer: create one on the SSH key tab." }
                        }
                    }

                    // agent
                    Note {
                        visible: !!dlg.form && dlg.form.auth === "agent"
                        Layout.fillWidth: true
                        font.pixelSize: Theme.fontBody
                        text: "Uses the keys loaded in your SSH agent (ssh-add -l). Nothing is stored by NexusOS."
                    }

                    Toggle {
                        icon: "shield"; iconTone: Theme.c.warning
                        title: "Let this server use my keys (agent forwarding)"
                        text: "Anyone with root on the server can use them while you are connected"
                        checked: !!dlg.form && dlg.form.agent_forwarding
                        onToggled: on => dlg.set(f => { f.agent_forwarding = on; f.agent_forwarding_consent = on ? Date.now() / 1000 : null })
                    }
                }
            }

            // -------------------------------------------------- jump & tunnels
            ScrollView {
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Field {
                        label: "Connect through"
                        Combo {
                            readonly property var options: [{ id: null, label: "Direct" }, ...dlg.profiles.filter(p => !dlg.form || p.id !== dlg.form.id).map(p => ({ id: p.id, label: p.name + " · " + p.user + "@" + p.host }))]
                            Layout.fillWidth: true
                            model: options
                            textRole: "label"
                            currentIndex: Math.max(0, options.findIndex(o => dlg.form && o.id === dlg.form.jump_profile_id))
                            onActivated: i => dlg.set(f => f.jump_profile_id = options[i].id)
                        }
                        Note { text: "For servers only reachable via another host (ProxyJump)" }
                    }
                    Label2 { text: "Tunnels"; Layout.topMargin: Theme.s2 }
                    Repeater {
                        model: dlg.form ? dlg.form.forwards.length : 0
                        Rectangle {
                            id: tr
                            required property int index
                            readonly property var t: dlg.form.forwards[index] || ({})
                            Layout.fillWidth: true
                            implicitHeight: 52
                            radius: Theme.radius + 2
                            color: Theme.c.background; border.color: Theme.c.border
                            RowLayout {
                                anchors.fill: parent
                                anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s2
                                spacing: Theme.s2
                                NxIcon { name: "tunnel"; size: 16; color: Theme.c.accent }
                                Text { text: tr.t.kind === "dynamic" ? "SOCKS" : tr.t.kind === "local" ? "Local" : "Remote"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.weight: Font.DemiBold; Layout.preferredWidth: 58 }
                                Text { text: tr.t.kind === "remote" ? "server :" : "127.0.0.1 :"; color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall + 1 }
                                NxTextField {
                                    Layout.preferredWidth: 80; font.family: "monospace"; placeholderText: "port"
                                    text: tr.t.listen_port ? String(tr.t.listen_port) : ""
                                    validator: IntValidator { bottom: 1; top: 65535 }
                                    onTextEdited: dlg.set(f => f.forwards[tr.index].listen_port = Number(text) || 0)
                                }
                                Text { visible: tr.t.kind !== "dynamic"; text: "→"; color: Theme.c.textSecondary }
                                NxTextField {
                                    visible: tr.t.kind !== "dynamic"
                                    Layout.fillWidth: true; font.family: "monospace"; placeholderText: tr.t.kind === "local" ? "host seen from the server" : "host seen from here"
                                    text: tr.t.dest_host || ""
                                    onTextEdited: dlg.set(f => f.forwards[tr.index].dest_host = text.trim())
                                }
                                Text { visible: tr.t.kind !== "dynamic"; text: ":"; color: Theme.c.textSecondary }
                                NxTextField {
                                    visible: tr.t.kind !== "dynamic"
                                    Layout.preferredWidth: 80; font.family: "monospace"; placeholderText: "port"
                                    text: tr.t.dest_port ? String(tr.t.dest_port) : ""
                                    validator: IntValidator { bottom: 1; top: 65535 }
                                    onTextEdited: dlg.set(f => f.forwards[tr.index].dest_port = Number(text) || 0)
                                }
                                Item { visible: tr.t.kind === "dynamic"; Layout.fillWidth: true }
                                NxIconButton { iconName: "x"; tip: "Remove"; onClicked: dlg.set(f => f.forwards.splice(tr.index, 1)) }
                            }
                        }
                    }
                    Flow {
                        Layout.fillWidth: true
                        spacing: Theme.s2
                        NxButton { text: "Local"; iconName: "plus"; ToolTip.visible: hovered; ToolTip.text: "Reach a port behind the server from this computer"; onClicked: dlg.set(f => f.forwards.push({ kind: "local", listen_port: 0, dest_host: "localhost", dest_port: 0 })) }
                        NxButton { text: "Remote"; iconName: "plus"; ToolTip.visible: hovered; ToolTip.text: "Let the server reach a port on this computer"; onClicked: dlg.set(f => f.forwards.push({ kind: "remote", listen_port: 0, dest_host: "localhost", dest_port: 0 })) }
                        NxButton { text: "SOCKS"; iconName: "plus"; ToolTip.visible: hovered; ToolTip.text: "Browse through the server"; onClicked: dlg.set(f => f.forwards.push({ kind: "dynamic", listen_port: 1080 })) }
                    }
                    Note { text: "Tunnels listen on 127.0.0.1 only and are open while you are connected." }
                }
            }

            // -------------------------------------------------- advanced
            ScrollView {
                contentWidth: availableWidth
                clip: true
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    GridLayout {
                        Layout.fillWidth: true
                        columns: 2
                        columnSpacing: Theme.s4; rowSpacing: Theme.s3
                        Field {
                            label: "Keep-alive (seconds)"
                            NxTextField {
                                Layout.fillWidth: true; font.family: "monospace"; placeholderText: "30"
                                text: dlg.form && dlg.form.options.ServerAliveInterval ? dlg.form.options.ServerAliveInterval : ""
                                validator: IntValidator { bottom: 0; top: 9999 }
                                onTextEdited: dlg.set(f => { if (text) f.options.ServerAliveInterval = text; else delete f.options.ServerAliveInterval })
                            }
                        }
                        Field {
                            label: "Connect timeout (seconds)"
                            NxTextField {
                                Layout.fillWidth: true; font.family: "monospace"; placeholderText: "default"
                                text: dlg.form && dlg.form.options.ConnectTimeout ? dlg.form.options.ConnectTimeout : ""
                                validator: IntValidator { bottom: 1; top: 9999 }
                                onTextEdited: dlg.set(f => { if (text) f.options.ConnectTimeout = text; else delete f.options.ConnectTimeout })
                            }
                        }
                        Field {
                            label: "Konsole profile"
                            NxTextField { Layout.fillWidth: true; text: dlg.form ? dlg.form.konsole_profile : "Nexus"; onTextEdited: dlg.set(f => f.konsole_profile = text || "Nexus") }
                        }
                    }
                    Toggle {
                        icon: "archive"
                        title: "Compression"; text: "Helps on slow links"
                        checked: !!dlg.form && dlg.form.options.Compression === "yes"
                        onToggled: on => dlg.set(f => { if (on) f.options.Compression = "yes"; else delete f.options.Compression })
                    }
                    Toggle {
                        icon: "refresh"
                        title: "Reconnect when the session is restored"
                        text: dlg.form && dlg.form.production ? "Off for production servers" : "Reopens this connection with your saved session layout"
                        enabled_: !!dlg.form && !dlg.form.production
                        checked: !!dlg.form && dlg.form.reconnect_on_restore
                        onToggled: on => dlg.set(f => f.reconnect_on_restore = on)
                    }
                }
            }
        }

        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border; Layout.topMargin: Theme.s3 }
        RowLayout {
            Layout.topMargin: Theme.s3
            spacing: Theme.s2
            RowLayout {
                visible: dlg.problems.length > 0
                spacing: 6
                Layout.fillWidth: true
                NxIcon { name: "alert"; size: 14; color: Theme.c.warning }
                Text {
                    objectName: "connProblem"
                    text: dlg.problems.length ? dlg.problems[0].text : ""
                    color: Theme.c.warning; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1
                    elide: Text.ElideRight; Layout.fillWidth: true
                    TapHandler { onTapped: tabBar.currentIndex = dlg.problems[0].tab }
                }
            }
            Item { visible: dlg.problems.length === 0; Layout.fillWidth: true }
            BusyIndicator { running: !!dlg.controller && dlg.controller.busy; visible: running; implicitWidth: 24; implicitHeight: 24 }
            NxButton { text: "Cancel"; onClicked: dlg.close() }
            NxButton { visible: tabBar.currentIndex > 0; text: "Back"; onClicked: tabBar.currentIndex-- }
            NxButton { visible: tabBar.currentIndex < 3 && !dlg.editing; text: "Next"; onClicked: tabBar.currentIndex++ }
            NxButton {
                objectName: "connSave"
                text: "Save"; iconName: "check"; variant: "primary"
                enabled: dlg.problems.length === 0 && !(dlg.controller && dlg.controller.busy)
                onClicked: dlg.save()
            }
        }
    }
}
