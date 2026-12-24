import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import QtQuick.Layouts
import Nexus.Design

// SSH Connections: saved servers on the left, the selected one on the right
// (Overview · Files · History). Sessions open in Konsole tabs; local terminals live on Home.
Item {
    id: page
    objectName: "sshPage"
    property var controller
    property var confirm
    property string intent: ""
    readonly property var d: controller ? controller.data : ({})
    readonly property var all: d.profiles || []
    property string filter: ""
    property string chip: "All"
    property string selectedId: ""
    readonly property var sel: all.find(p => p.id === selectedId) || null
    readonly property var visible_: all.filter(p =>
        (chip === "All" || (chip === "★ Favorites" ? p.favorite : p.group === chip)) &&
        (filter === "" || [p.name, p.host, p.user, p.group, ...p.tags].join(" ").toLowerCase().indexOf(filter.toLowerCase()) >= 0))
    readonly property var groupsShown: [...new Set(all.map(p => p.group))]
    readonly property var sorted: {
        const order = groupsShown.slice().sort((a, b) => (a === "Production" ? -1 : b === "Production" ? 1 : a.localeCompare(b)))
        return visible_.slice().sort((a, b) => order.indexOf(a.group) - order.indexOf(b.group) || (b.favorite - a.favorite) || a.name.localeCompare(b.name))
    }

    function byId(id) { return all.find(p => p.id === id) || null }
    function stateOf(p) { return (d.states || {})[p.id] || "" }
    function dotColor(p) {
        const s = stateOf(p)
        return s === "up" || s === "via-up" ? Theme.c.positive : s === "down" ? Theme.c.textSecondary : s === "via-down" ? Theme.c.warning : Theme.c.border
    }
    function stateText(p) {
        const s = stateOf(p)
        return s === "up" ? "Reachable" : s === "down" ? "Not reachable" : s === "via-up" ? "Jump host reachable" : s === "via-down" ? "Jump host not reachable" : "Checking…"
    }
    function addr(p) { return p.user + "@" + p.host + (p.port !== 22 ? ":" + p.port : "") }
    function when(ts) {
        if (!ts) return "never"
        const dt = new Date(ts * 1000), now = new Date()
        const time = dt.toLocaleTimeString(Qt.locale(), "hh:mm")
        if (dt.toDateString() === now.toDateString()) return "today, " + time
        const y = new Date(now); y.setDate(now.getDate() - 1)
        if (dt.toDateString() === y.toDateString()) return "yesterday, " + time
        return dt.toLocaleDateString(Qt.locale(), "d MMM yyyy")
    }
    function connect(p) {
        if (!p) return
        if (p.production)
            confirm.ask("Connect to " + p.name + "?", "This is a production server.", [addr(p)], "Connect", false, () => controller.connect(p.id))
        else
            controller.connect(p.id)
    }
    function openFiles(p) { selectedId = p.id; tabs.currentIndex = 1 }

    Component.onCompleted: {
        if (intent.startsWith("profile:")) selectedId = intent.slice(8)
        else if (intent === "add") Qt.callLater(() => editor.startNew(""))
    }
    onAllChanged: if (!sel && all.length) selectedId = sorted.length ? sorted[0].id : all[0].id

    Connections {
        target: page.controller
        function onDataChanged() {
            const hc = page.d.hostcheck
            if (hc && !hostDialog.visible) hostDialog.open()
            if (!hc && hostDialog.visible) hostDialog.close()
        }
    }

    // ------------------------------------------------------------ small pieces
    component Label2: Text { color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; font.weight: Font.DemiBold }
    component Note: Text { color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.Wrap }
    component Mono: Text { color: Theme.c.text; font.family: "monospace"; font.pixelSize: Theme.fontBody }
    component Pill: Rectangle {
        id: pill
        property string text: ""
        property string icon: ""
        property color tone: Theme.c.textSecondary
        implicitWidth: pillRow.implicitWidth + 18; implicitHeight: 24; radius: 12
        color: Qt.rgba(tone.r, tone.g, tone.b, 0.14)
        Row {
            id: pillRow
            anchors.centerIn: parent
            spacing: 5
            NxIcon { visible: pill.icon !== ""; name: pill.icon; size: 12; color: pill.tone; anchors.verticalCenter: parent.verticalCenter }
            Text { text: pill.text; color: pill.tone; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold; anchors.verticalCenter: parent.verticalCenter }
        }
    }
    component Card: Rectangle {
        default property alias content: cardCol.data
        property string title: ""
        Layout.fillWidth: true
        implicitHeight: cardCol.implicitHeight + 2 * Theme.s4
        radius: Theme.radius + 2
        color: Theme.c.background
        border.color: Theme.c.border
        ColumnLayout {
            id: cardCol
            x: Theme.s4; y: Theme.s4; width: parent.width - 2 * Theme.s4
            spacing: Theme.s2
            Label2 { text: parent.parent.title; visible: text !== "" }
        }
    }
    component Kv: RowLayout {
        property string k: ""
        property string v: ""
        property bool mono: false
        default property alias extra: kvExtra.data
        spacing: Theme.s3
        Layout.fillWidth: true
        Text { text: parent.k; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody; Layout.preferredWidth: 110; Layout.alignment: Qt.AlignTop }
        Text { visible: parent.v !== ""; text: parent.v; color: Theme.c.text; font.family: parent.mono ? "monospace" : Theme.fontFamily; font.pixelSize: Theme.fontBody; elide: Text.ElideMiddle; Layout.fillWidth: true }
        RowLayout { id: kvExtra; spacing: Theme.s1; Layout.fillWidth: parent.v === "" }
    }
    component Option: Rectangle {
        id: opt
        property string icon: ""
        property string title: ""
        property string text: ""
        property bool mono: false
        signal clicked()
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        implicitHeight: optCol.implicitHeight + 2 * Theme.s4
        radius: Theme.radius + 4
        color: optHover.hovered ? Theme.c.surface : Theme.c.background
        border.color: optHover.hovered ? Theme.c.accent : Theme.c.border
        HoverHandler { id: optHover; cursorShape: Qt.PointingHandCursor }
        TapHandler { onTapped: opt.clicked() }
        ColumnLayout {
            id: optCol
            x: Theme.s4; y: Theme.s4; width: parent.width - 2 * Theme.s4
            spacing: Theme.s1
            NxIcon { name: opt.icon; size: 20; color: Theme.c.accent; Layout.alignment: Qt.AlignHCenter }
            Label2 { text: opt.title; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: Theme.s1 }
            Text { text: opt.text; color: Theme.c.textSecondary; font.family: opt.mono ? "monospace" : Theme.fontFamily; font.pixelSize: Theme.fontBody; Layout.alignment: Qt.AlignHCenter }
        }
    }

    // ------------------------------------------------------------ first visit
    ColumnLayout {
        visible: !!page.d.loaded && page.all.length === 0
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s3
        Text { text: "SSH Connections"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontDisplay; font.weight: Font.DemiBold }
        Item { Layout.fillHeight: true }
        Rectangle {
            Layout.alignment: Qt.AlignHCenter
            width: 64; height: 64; radius: 18
            color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.12)
            border.color: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.3)
            NxIcon { anchors.centerIn: parent; name: "services"; size: 30; color: Theme.c.accent }
        }
        Text { Layout.alignment: Qt.AlignHCenter; text: "No connections yet"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 18; font.weight: Font.Bold }
        Text {
            Layout.alignment: Qt.AlignHCenter; Layout.maximumWidth: 480
            horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
            text: "Save the servers you sign in to. NexusOS keeps passwords in KDE Wallet and checks each server's host key before connecting."
            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: Math.min(780, page.width - 2 * Theme.s5)
            Layout.maximumWidth: 780
            Layout.fillWidth: false
            Layout.topMargin: Theme.s3
            spacing: Theme.s3
            Option { objectName: "emptyAdd"; icon: "plus"; title: "Add a connection"; text: "Host, user and how to sign in"; onClicked: editor.startNew("") }
            Option { objectName: "emptyPaste"; icon: "paste"; title: "Paste an ssh command"; text: "ssh -p 2222 admin@10.0.0.5"; mono: true; onClicked: editor.startNew("paste") }
            Option {
                objectName: "emptyImport"
                icon: "download"; title: "Import ~/.ssh/config"; text: "Hosts you already use"
                onClicked: importDialog.open()
            }
        }
        Item { Layout.fillHeight: true }
    }

    // ------------------------------------------------------------ list + detail
    RowLayout {
        visible: page.all.length > 0
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s4

        ColumnLayout {
            Layout.preferredWidth: 330
            Layout.maximumWidth: 330
            Layout.fillHeight: true
            spacing: Theme.s2
            RowLayout {
                spacing: Theme.s2
                Text { text: "SSH Connections"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontDisplay; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                NxIconButton {
                    id: pageMenuButton
                    iconName: "more"; tip: "More"
                    onClicked: pageMenu.popup(pageMenuButton, 0, pageMenuButton.height)
                }
                NxButton { objectName: "sshAdd"; text: "Add"; iconName: "plus"; variant: "primary"; onClicked: editor.startNew("") }
            }
            NxTextField { Layout.fillWidth: true; placeholderText: "Search hosts, users, tags"; onTextChanged: page.filter = text }
            Flow {
                Layout.fillWidth: true
                spacing: 6
                Repeater {
                    model: ["All", "★ Favorites", ...page.groupsShown]
                    Rectangle {
                        id: chipItem
                        required property string modelData
                        readonly property bool on: page.chip === modelData
                        visible: modelData !== "★ Favorites" || page.all.some(p => p.favorite)
                        width: visible ? chipText.implicitWidth + 22 : 0; height: 26; radius: 13
                        color: on ? Theme.c.backgroundSecondary : "transparent"
                        border.color: on ? Theme.c.accent : Theme.c.border
                        Text {
                            id: chipText
                            anchors.centerIn: parent
                            text: chipItem.modelData + (chipItem.modelData === "All" ? " " + page.all.length : "")
                            color: chipItem.on ? Theme.c.text : Theme.c.textSecondary
                            font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall + 1; font.weight: Font.DemiBold
                        }
                        TapHandler { onTapped: page.chip = chipItem.modelData }
                    }
                }
            }
            ListView {
                id: hostList
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: Theme.s2
                model: page.sorted
                section.property: "group"
                section.delegate: Text {
                    required property string section
                    text: section.toUpperCase(); topPadding: Theme.s2; bottomPadding: 2
                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.Bold; font.letterSpacing: 1
                }
                delegate: Rectangle {
                    id: hc
                    required property var modelData
                    readonly property bool cur: page.selectedId === modelData.id
                    objectName: "host-" + modelData.name
                    width: hostList.width
                    height: 58
                    radius: Theme.radius + 2
                    color: cur ? Theme.c.backgroundSecondary : hcHover.hovered ? Theme.c.surfaceElevated : Theme.c.surface
                    border.color: cur ? Qt.darker(Theme.c.accent, 1.6) : Theme.c.border
                    HoverHandler { id: hcHover }
                    TapHandler { onTapped: page.selectedId = hc.modelData.id; onDoubleTapped: page.connect(hc.modelData) }
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s2
                        spacing: Theme.s3
                        Rectangle {
                            width: 34; height: 34; radius: 9
                            color: Theme.c.surfaceElevated; border.color: Theme.c.border
                            NxIcon { anchors.centerIn: parent; name: "services"; size: 17; color: hc.modelData.production ? Theme.c.negative : Theme.c.accent }
                            Rectangle {
                                x: parent.width - 8; y: parent.height - 8; width: 11; height: 11; radius: 6
                                color: page.dotColor(hc.modelData)
                                border.width: 2; border.color: hc.color
                                ToolTip.visible: dotHover.hovered; ToolTip.text: page.stateText(hc.modelData)
                                HoverHandler { id: dotHover }
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 2
                            Label2 { text: hc.modelData.name; elide: Text.ElideRight; Layout.fillWidth: true }
                            Text {
                                Layout.fillWidth: true; elide: Text.ElideRight
                                text: page.addr(hc.modelData) + (hc.modelData.jump_profile_id && page.byId(hc.modelData.jump_profile_id) ? "  ·  via " + page.byId(hc.modelData.jump_profile_id).name : "")
                                color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall
                            }
                        }
                        Rectangle {
                            width: 30; height: 30; radius: Theme.radiusSmall + 2
                            color: starHover.hovered ? Theme.c.surfaceElevated : "transparent"
                            NxIcon {
                                anchors.centerIn: parent; name: "star"; size: 16
                                filled: hc.modelData.favorite
                                color: hc.modelData.favorite ? Theme.c.warning : Theme.c.textSecondary
                            }
                            HoverHandler { id: starHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: page.controller.setFavorite(hc.modelData.id, !hc.modelData.favorite) }
                            ToolTip.visible: starHover.hovered; ToolTip.text: hc.modelData.favorite ? "Remove from favorites" : "Add to favorites"
                        }
                        NxIconButton {
                            id: rowMenuButton
                            iconName: "more"; iconSize: 16; tip: "More"
                            onClicked: { hostMenu.target = hc.modelData; hostMenu.popup(rowMenuButton, 0, rowMenuButton.height) }
                        }
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: hostList.count === 0
                    text: "No matches"; color: Theme.c.textSecondary; font.family: Theme.fontFamily
                }
            }
        }

        // -------------------------------------------------------- detail
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: Theme.radius + 6
            color: Theme.c.surface
            border.color: Theme.c.border

            ColumnLayout {
                visible: !!page.sel
                anchors.fill: parent
                anchors.margins: Theme.s5
                spacing: Theme.s3

                RowLayout {
                    spacing: Theme.s3
                    Rectangle {
                        width: 46; height: 46; radius: 12
                        color: Theme.c.surfaceElevated; border.color: Theme.c.border
                        NxIcon { anchors.centerIn: parent; name: "services"; size: 22; color: page.sel && page.sel.production ? Theme.c.negative : Theme.c.accent }
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        RowLayout {
                            spacing: Theme.s2
                            Text { text: page.sel ? page.sel.name : ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontDisplay; font.weight: Font.Bold; elide: Text.ElideRight; Layout.maximumWidth: 320 }
                            Pill { visible: !!page.sel && page.sel.production; text: "Production"; tone: Theme.c.negative }
                            Pill {
                                visible: !!page.sel && !!page.sel.hostkey && !!page.sel.hostkey.fingerprint
                                icon: "shield"; text: "Host key verified"; tone: Theme.c.positive
                            }
                        }
                        Text { text: page.sel ? page.addr(page.sel) + (page.sel.port === 22 ? ":22" : "") : ""; color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontBody }
                    }
                    NxButton { objectName: "sshConnect"; text: "Connect"; iconName: "terminal"; variant: "primary"; onClicked: page.connect(page.sel) }
                    NxButton { text: "Files"; iconName: "folder"; onClicked: tabs.currentIndex = 1 }
                    NxIconButton {
                        id: detailMenuButton
                        iconName: "more"; tip: "More"
                        onClicked: { hostMenu.target = page.sel; hostMenu.popup(detailMenuButton, 0, detailMenuButton.height) }
                    }
                }

                NxTabBar { id: tabs; objectName: "sshTabs"; Layout.fillWidth: true; tabs: ["Overview", "Files", "History"] }

                StackLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    currentIndex: tabs.currentIndex
                    onCurrentIndexChanged: if (currentIndex === 1 && page.sel && page.d.sftpFor !== page.sel.id) page.controller.sftpOpen(page.sel.id)

                    // -------------------------------------------- overview
                    ScrollView {
                        contentWidth: availableWidth
                        clip: true
                        ColumnLayout {
                            width: parent.width
                            spacing: Theme.s3
                            GridLayout {
                                Layout.fillWidth: true
                                columns: width > 640 ? 2 : 1
                                columnSpacing: Theme.s3; rowSpacing: Theme.s3
                                Card {
                                    title: "Connection"
                                    Layout.alignment: Qt.AlignTop
                                    Layout.preferredWidth: 1
                                    Kv { k: "Address"; v: page.sel ? page.sel.host + " : " + page.sel.port : ""; mono: true }
                                    Kv { k: "User"; v: page.sel ? page.sel.user : ""; mono: true }
                                    Kv {
                                        k: "Sign-in"
                                        NxIcon { name: !page.sel ? "key" : page.sel.auth === "password" ? "lock" : page.sel.auth === "key" ? "key" : "shield"; size: 14; color: Theme.c.accent }
                                        Text {
                                            text: !page.sel ? "" : page.sel.auth === "password" ? "Password (KDE Wallet)" : page.sel.auth === "key" ? "Key" : "SSH agent"
                                            color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                                        }
                                        Text {
                                            visible: !!page.sel && page.sel.auth === "key"
                                            text: page.sel && page.sel.key_path ? page.sel.key_path : ""
                                            color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall + 1
                                            elide: Text.ElideMiddle; Layout.fillWidth: true
                                        }
                                    }
                                    Kv { k: "Through"; v: page.sel && page.sel.jump_profile_id && page.byId(page.sel.jump_profile_id) ? page.byId(page.sel.jump_profile_id).name : "Direct" }
                                    Kv { k: "Last connected"; v: page.sel ? page.when(page.sel.last) : "" }
                                    Kv { k: "Status"; v: page.sel ? page.stateText(page.sel) : "" }
                                }
                                Card {
                                    title: "Tunnels"
                                    Layout.alignment: Qt.AlignTop
                                    Layout.fillHeight: true
                                    Layout.preferredWidth: 1
                                    Repeater {
                                        model: page.sel ? page.sel.forwards : []
                                        RowLayout {
                                            id: fw
                                            required property var modelData
                                            spacing: Theme.s2
                                            Layout.fillWidth: true
                                            NxIcon { name: "tunnel"; size: 15 }
                                            Mono {
                                                Layout.fillWidth: true; elide: Text.ElideRight
                                                text: fw.modelData.kind === "dynamic" ? "localhost:" + fw.modelData.listen_port
                                                    : fw.modelData.kind === "local" ? "localhost:" + fw.modelData.listen_port + " → " + fw.modelData.dest_host + ":" + fw.modelData.dest_port
                                                    : "server:" + fw.modelData.listen_port + " → " + fw.modelData.dest_host + ":" + fw.modelData.dest_port
                                            }
                                            Pill { text: fw.modelData.kind === "dynamic" ? "SOCKS" : fw.modelData.kind }
                                        }
                                    }
                                    Note { visible: !!page.sel && page.sel.forwards.length === 0; text: "None. Add one in Edit → Jump & tunnels." }
                                    Note { visible: !!page.sel && page.sel.forwards.length > 0; text: "Open while connected · bound to 127.0.0.1"; Layout.topMargin: Theme.s1 }
                                }
                                Card {
                                    title: "Host key"
                                    Layout.alignment: Qt.AlignTop
                                    Layout.preferredWidth: 1
                                    Rectangle {
                                        Layout.fillWidth: true
                                        implicitHeight: 38; radius: Theme.radiusSmall + 2
                                        color: Theme.c.surface; border.color: Theme.c.border
                                        Mono {
                                            anchors.verticalCenter: parent.verticalCenter; x: Theme.s3; width: parent.width - 2 * Theme.s3
                                            elide: Text.ElideMiddle
                                            text: page.sel && page.sel.hostkey && page.sel.hostkey.fingerprint ? page.sel.hostkey.type + "  " + page.sel.hostkey.fingerprint : "Not trusted yet: checked on the first Connect"
                                            color: page.sel && page.sel.hostkey && page.sel.hostkey.fingerprint ? Theme.c.text : Theme.c.textSecondary
                                        }
                                    }
                                    RowLayout {
                                        spacing: Theme.s1
                                        NxIcon { name: "refresh"; size: 12; color: Theme.c.accent }
                                        Text {
                                            text: "Check again"; color: Theme.c.accent; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold
                                            TapHandler { onTapped: page.controller.checkHostKey(page.sel.id) }
                                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                                        }
                                    }
                                }
                                Card {
                                    title: "Notes"
                                    Layout.alignment: Qt.AlignTop
                                    Layout.fillHeight: true
                                    Layout.preferredWidth: 1
                                    Text {
                                        Layout.fillWidth: true; wrapMode: Text.Wrap
                                        text: page.sel && page.sel.notes ? page.sel.notes : "No notes"
                                        color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                                    }
                                }
                            }
                            NxBanner {
                                Layout.fillWidth: true
                                visible: !!page.sel && page.sel.production
                                kind: "warning"
                                text: "Production: Connect asks first, and the session is never reconnected automatically."
                            }
                        }
                    }

                    // -------------------------------------------- files (SFTP)
                    SftpView { controller: page.controller; confirm: page.confirm; profile: page.sel }

                    // -------------------------------------------- history
                    ListView {
                        clip: true
                        model: (page.d.history || []).filter(h => page.sel && h.profile_id === page.sel.id)
                        delegate: RowLayout {
                            id: hr
                            required property var modelData
                            width: ListView.view.width
                            height: 36
                            spacing: Theme.s3
                            NxIcon { name: hr.modelData.event === "connect" ? "terminal" : "history"; size: 15 }
                            Text { text: hr.modelData.event === "connect" ? "Connected" : hr.modelData.event; color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true }
                            Text { text: new Date(hr.modelData.ts * 1000).toLocaleString(Qt.locale(), "d MMM yyyy, hh:mm"); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                        }
                        Text { anchors.centerIn: parent; visible: parent.count === 0; text: "Not connected yet"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------ menus
    Menu {
        id: pageMenu
        MenuItem { text: "Import ~/.ssh/config…"; onTriggered: importDialog.open() }
        MenuItem { text: "Saved passwords…"; onTriggered: passwordsDialog.open() }
    }
    Menu {
        id: hostMenu
        property var target: null
        MenuItem { text: "Connect"; onTriggered: page.connect(hostMenu.target) }
        MenuItem { text: "Files"; onTriggered: page.openFiles(hostMenu.target) }
        MenuItem { text: "Edit…"; objectName: "sshEdit"; onTriggered: editor.edit(hostMenu.target) }
        MenuItem { text: "Duplicate…"; onTriggered: editor.duplicate(hostMenu.target) }
        MenuItem { text: "Copy ssh command"; onTriggered: page.controller.copyText("ssh " + (hostMenu.target.port !== 22 ? "-p " + hostMenu.target.port + " " : "") + hostMenu.target.user + "@" + hostMenu.target.host) }
        MenuSeparator {}
        MenuItem {
            text: "Delete"
            onTriggered: {
                const t = hostMenu.target
                page.confirm.ask("Delete " + t.name + "?", "The connection and its saved password are removed. Keys in ~/.ssh stay.", [], "Delete", true, () => page.controller.deleteProfile(t.id))
            }
        }
    }

    // ------------------------------------------------------------ dialogs
    ConnectionDialog { id: editor; controller: page.controller; profiles: page.all }

    Dialog {
        id: hostDialog
        objectName: "hostKeyDialog"
        readonly property var hc: page.d.hostcheck || ({ state: "", keys: [] })
        readonly property var target: page.byId(hc.profileId || "")
        readonly property bool bad: hc.state === "changed"
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 620
        modal: true
        closePolicy: Popup.CloseOnEscape
        onClosed: if (page.d.hostcheck) page.controller.closeHostCheck()
        padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; border.color: hostDialog.bad ? Theme.c.negative : Theme.c.border; radius: Theme.radius + 8 }
        header: null
        footer: null
        contentItem: ColumnLayout {
            spacing: Theme.s3
            RowLayout {
                spacing: Theme.s3
                Rectangle {
                    width: 38; height: 38; radius: 10
                    readonly property color tone: hostDialog.bad ? Theme.c.negative : hostDialog.hc.state === "known" ? Theme.c.positive : Theme.c.warning
                    color: Qt.rgba(tone.r, tone.g, tone.b, 0.15)
                    NxIcon { anchors.centerIn: parent; name: hostDialog.bad ? "alert" : "shield"; size: 19; color: parent.tone }
                }
                ColumnLayout {
                    spacing: 2
                    Layout.fillWidth: true
                    Text {
                        text: !hostDialog.target ? "" : hostDialog.bad ? "The host key of " + hostDialog.target.name + " has changed"
                            : hostDialog.hc.state === "known" ? "Host key of " + hostDialog.target.name + " matches"
                            : hostDialog.hc.state === "via" ? "Host key of " + hostDialog.target.name
                            : "First connection to " + hostDialog.target.name
                        color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 18; font.weight: Font.Bold
                        Layout.fillWidth: true; wrapMode: Text.Wrap
                    }
                    Text { text: hostDialog.target ? hostDialog.target.host + ":" + hostDialog.target.port : ""; color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontBody }
                }
            }
            Text {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
                textFormat: Text.StyledText
                text: hostDialog.bad
                    ? "The server presents a different key than the one you trusted. This happens after a reinstall, but it is also what an attacker in the middle looks like. NexusOS does not connect. Ask the server's administrator, then remove the old key with <tt>ssh-keygen -R " + (hostDialog.target ? hostDialog.target.host : "") + "</tt>."
                    : hostDialog.hc.state === "known" ? "The server presents the key you trusted."
                    : hostDialog.hc.state === "via" ? "This server is reached through a jump host, so its key is checked by OpenSSH in the terminal on the first connection."
                    : "NexusOS has not seen this server before. Compare the fingerprint with the one shown on the server's console (<tt>ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub</tt>)."
            }
            Repeater {
                model: (hostDialog.hc.keys || []).slice(0, 1)
                Rectangle {
                    id: fpBox
                    required property var modelData
                    Layout.fillWidth: true
                    implicitHeight: 40; radius: Theme.radiusSmall + 2
                    color: Theme.c.background; border.color: Theme.c.border
                    Mono {
                        anchors.verticalCenter: parent.verticalCenter; x: Theme.s3; width: parent.width - 2 * Theme.s3
                        elide: Text.ElideMiddle
                        text: fpBox.modelData.key_type.replace("ssh-", "").toUpperCase() + "   " + fpBox.modelData.fingerprint
                    }
                }
            }
            Note {
                visible: (hostDialog.hc.keys || []).length > 1
                text: "Also offered: " + (hostDialog.hc.keys || []).slice(1).map(k => k.key_type.replace("ssh-", "").replace(/-.*/, "").toUpperCase()).join(", ")
            }
            RowLayout {
                Layout.topMargin: Theme.s2
                spacing: Theme.s2
                Item { Layout.fillWidth: true }
                NxButton { text: hostDialog.hc.state === "new" ? "Cancel" : "Close"; onClicked: page.controller.closeHostCheck() }
                NxButton {
                    objectName: "trustConnect"
                    visible: hostDialog.hc.state === "new"
                    text: hostDialog.hc.mode === "connect" ? "Trust and connect" : "Trust"
                    iconName: "check"; variant: "primary"
                    onClicked: page.controller.trustHostKeys(hostDialog.hc.mode === "connect")
                }
            }
        }
    }

    Dialog {
        id: importDialog
        objectName: "importDialog"
        property var picked: ({})
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 620
        height: Math.min(560, parent.height - 80)
        modal: true
        padding: Theme.s5
        header: null
        footer: null
        onAboutToShow: { picked = {}; page.controller.loadImport() }
        background: Rectangle { color: Theme.c.surface; border.color: Theme.c.border; radius: Theme.radius + 8 }
        readonly property var items: page.d.importList || []
        contentItem: ColumnLayout {
            spacing: Theme.s3
            Text { text: "Import ~/.ssh/config"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 18; font.weight: Font.Bold }
            Note { Layout.fillWidth: true; text: "Hosts from your OpenSSH configuration. Your file is not changed."; font.pixelSize: Theme.fontBody }
            ListView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                spacing: Theme.s1
                model: importDialog.items
                delegate: Rectangle {
                    id: ir
                    required property var modelData
                    readonly property bool can: !modelData.exists && !modelData.problem
                    width: ListView.view.width
                    height: 52
                    radius: Theme.radius
                    color: Theme.c.background; border.color: Theme.c.border
                    opacity: can ? 1 : 0.6
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s2; anchors.rightMargin: Theme.s3
                        spacing: Theme.s2
                        CheckBox {
                            enabled: ir.can
                            checked: !!importDialog.picked[ir.modelData.name]
                            onToggled: { const p = Object.assign({}, importDialog.picked); p[ir.modelData.name] = checked; importDialog.picked = p }
                        }
                        ColumnLayout {
                            spacing: 1
                            Layout.fillWidth: true
                            Label2 { text: ir.modelData.name }
                            Text {
                                text: ir.modelData.user + "@" + ir.modelData.host + (ir.modelData.port !== 22 ? ":" + ir.modelData.port : "") + (ir.modelData.jump ? "  ·  via " + ir.modelData.jump : "")
                                color: Theme.c.textSecondary; font.family: "monospace"; font.pixelSize: Theme.fontSmall
                            }
                        }
                        Note { text: ir.modelData.exists ? "Already saved" : ir.modelData.problem; color: ir.modelData.problem ? Theme.c.warning : Theme.c.textSecondary; Layout.maximumWidth: 220; elide: Text.ElideRight }
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: parent.count === 0
                    text: "No hosts in ~/.ssh/config"; color: Theme.c.textSecondary; font.family: Theme.fontFamily
                }
            }
            RowLayout {
                spacing: Theme.s2
                Text {
                    text: "Select all"; visible: importDialog.items.some(i => !i.exists && !i.problem)
                    color: Theme.c.accent; font.family: Theme.fontFamily; font.weight: Font.DemiBold
                    TapHandler { onTapped: { const p = {}; importDialog.items.forEach(i => { if (!i.exists && !i.problem) p[i.name] = true }); importDialog.picked = p } }
                }
                Item { Layout.fillWidth: true }
                NxButton { text: "Cancel"; onClicked: importDialog.close() }
                NxButton {
                    readonly property var names: Object.keys(importDialog.picked).filter(k => importDialog.picked[k])
                    text: names.length ? "Import " + names.length : "Import"
                    variant: "primary"; enabled: names.length > 0
                    onClicked: { page.controller.importConfig(names); importDialog.close() }
                }
            }
        }
    }

    Dialog {
        id: passwordsDialog
        parent: Overlay.overlay
        anchors.centerIn: parent
        width: 560
        modal: true
        padding: Theme.s5
        header: null
        footer: null
        background: Rectangle { color: Theme.c.surface; border.color: Theme.c.border; radius: Theme.radius + 8 }
        contentItem: ColumnLayout {
            spacing: Theme.s3
            Text { text: "Saved passwords"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 18; font.weight: Font.Bold }
            Note { Layout.fillWidth: true; text: "Kept in KDE Wallet. NexusOS never writes them to files, logs or command lines."; font.pixelSize: Theme.fontBody }
            NxBanner { Layout.fillWidth: true; visible: !!page.d.credentialsError; kind: "error"; text: page.d.credentialsError || "" }
            Repeater {
                model: page.d.credentials || []
                Rectangle {
                    id: cr
                    required property var modelData
                    readonly property var users: page.all.filter(p => p.credential_ref === modelData.ref).map(p => p.name)
                    Layout.fillWidth: true
                    implicitHeight: 50; radius: Theme.radius
                    color: Theme.c.background; border.color: Theme.c.border
                    RowLayout {
                        anchors.fill: parent
                        anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s2
                        spacing: Theme.s3
                        NxIcon { name: cr.modelData.kind === "ssh-password" ? "lock" : "key"; size: 16; color: Theme.c.accent }
                        ColumnLayout {
                            spacing: 1
                            Layout.fillWidth: true
                            Label2 { text: cr.users.length ? cr.users.join(", ") : cr.modelData.ref }
                            Note { text: (cr.modelData.kind === "ssh-password" ? "Password" : cr.modelData.kind === "ssh-key-passphrase" ? "Key passphrase" : "Secret") + (cr.users.length ? "" : " · not used by a connection") }
                        }
                        NxButton {
                            text: "Remove"; variant: "danger"
                            onClicked: page.confirm.ask("Remove from KDE Wallet?", cr.users.length ? cr.users.join(", ") + " will ask for it again." : "", [], "Remove", true, () => page.controller.deleteCredential(cr.modelData.ref))
                        }
                    }
                }
            }
            Note { visible: (page.d.credentials || []).length === 0 && !page.d.credentialsError; text: "No saved passwords"; font.pixelSize: Theme.fontBody }
            RowLayout { Item { Layout.fillWidth: true } NxButton { text: "Close"; onClicked: passwordsDialog.close() } }
        }
    }
}
