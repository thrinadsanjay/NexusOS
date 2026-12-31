import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

Item {
    id: page
    objectName: "securityPage"
    property var controller
    property var confirm
    property string intent: ""
    readonly property var d: controller ? controller.data : ({})
    readonly property var fw: d.firewall || ({})
    readonly property bool fwKnown: fw.active !== undefined
    readonly property var tabIds: ["overview", "firewall", "ports", "protection", "signin", "ssh", "updates", "privileges"]
    readonly property var smokeStates: ["firewall", "ports", "protection", "signin", "ssh", "updates", "privileges"]
    readonly property var sc: d.score || ({})
    function applySmokeState(name) { tabs.currentIndex = Math.max(0, tabIds.indexOf(name)) }
    Component.onCompleted: {
        if (intent && tabIds.indexOf(intent) >= 0) tabs.currentIndex = tabIds.indexOf(intent)
    }

    function tone(state) { return state === "ok" ? Theme.c.positive : state === "info" || state === "unknown" ? Theme.c.textSecondary : Theme.statusColor(state) }
    readonly property var fwLabels: ({
        local: ["This computer only", "info"], off: ["Firewall off", "warning"], allowed: ["Allowed · anywhere", "ok"],
        lan: ["Allowed · local network", "ok"], blocked: ["Blocked", "failed"], denied: ["Blocked by a rule", "failed"], unknown: ["Unknown", "unknown"] })
    function ago(ts) {
        if (!ts) return "never"
        const s = Math.max(0, Math.round(Date.now() / 1000 - ts))
        return s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.floor(s / 86400) + " days ago"
    }

    // small status pill
    component Pill: Rectangle {
        property string label: ""
        property string level: "info"
        readonly property color c: page.tone(level)
        implicitWidth: pillText.implicitWidth + 18
        implicitHeight: 22
        radius: 11
        color: Qt.rgba(c.r, c.g, c.b, 0.14)
        border.color: Qt.rgba(c.r, c.g, c.b, 0.4)
        Text { id: pillText; anchors.centerIn: parent; text: parent.label; color: parent.c; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold }
    }
    // one setting as a tile: icon, title, status, detail; with a target, a click opens the page
    // where it is changed (otherwise it only reports).
    component SettingRow: Rectangle {
        id: tileRow
        property string title: ""
        property string detail: ""
        property string value: ""
        property string level: "info"
        property string icon: "info"
        property string target: ""
        property string intent: ""
        readonly property color c: page.tone(level)
        Layout.fillWidth: true
        Layout.preferredWidth: 1
        Layout.fillHeight: true
        implicitHeight: Math.max(108, tileCol.implicitHeight + Theme.s4 * 2)
        radius: Theme.radius
        color: target && tileHover.hovered ? Theme.c.surfaceElevated : Theme.c.surface
        border.color: level === "warning" || level === "error" ? Qt.rgba(c.r, c.g, c.b, 0.6) : Theme.c.border
        Accessible.role: target ? Accessible.Button : Accessible.StaticText
        Accessible.name: title + ": " + value
        HoverHandler { id: tileHover; cursorShape: tileRow.target ? Qt.PointingHandCursor : Qt.ArrowCursor }
        TapHandler { enabled: tileRow.target !== ""; onTapped: App.navigate(tileRow.target, tileRow.intent) }
        ColumnLayout {
            id: tileCol
            anchors.fill: parent; anchors.margins: Theme.s4
            spacing: Theme.s2
            RowLayout {
                Layout.fillWidth: true
                spacing: Theme.s3
                Rectangle {
                    width: 36; height: 36; radius: 10
                    color: Qt.rgba(tileRow.c.r, tileRow.c.g, tileRow.c.b, 0.14)
                    NxIcon { anchors.centerIn: parent; name: tileRow.icon; size: 18; color: tileRow.c }
                }
                Text { text: tileRow.title; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody + 1; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                NxIcon { visible: tileRow.target !== ""; name: "chevron"; size: 14 }
            }
            Text {
                visible: tileRow.value !== ""
                text: tileRow.value
                color: tileRow.level === "info" || tileRow.level === "unknown" ? Theme.c.text : tileRow.c
                font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold
                Layout.fillWidth: true; elide: Text.ElideRight
            }
            Text { visible: tileRow.detail !== ""; text: tileRow.detail; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
        }
    }
    // the tiles of one tab: as many columns as fit; notes and headings span the row
    component Tiles: GridLayout {
        width: parent.width
        columns: Math.max(1, Math.min(3, Math.floor((width + Theme.s3) / 300)))
        columnSpacing: Theme.s3; rowSpacing: Theme.s3
    }
    component Locked: ColumnLayout {
        visible: !!(page.fw.installed && !page.fwKnown)
        Layout.fillWidth: true
        spacing: Theme.s2
        RowLayout {
            spacing: Theme.s3
            NxIcon { name: "lock"; size: 18 }
            Text { text: page.fw.denied ? "You are not allowed to read the firewall." : "The firewall can be read by administrators only."; color: Theme.c.text; font.family: Theme.fontFamily }
            NxButton { visible: !page.fw.denied && App.access.admin !== "none"; text: "Unlock…"; iconName: "lock"; onClicked: controller.unlock() }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s3
        NxPageHeader {
            title: "Security"
            NxButton { text: "Refresh"; iconName: "refresh"; enabled: !(controller && controller.busy); onClicked: controller.refresh() }
        }
        NxErrorState { message: controller ? controller.error : ""; onRetry: controller.refresh() }
        NxTabBar {
            id: tabs
            objectName: "securityTabs"
            Layout.fillWidth: true
            tabs: ["Overview", "Firewall", "Open ports", "App protection", "Sign-in", "SSH", "Updates", "Privileges"]
        }
        StackLayout {
            currentIndex: tabs.currentIndex
            Layout.fillWidth: true
            Layout.fillHeight: true

            // ---------------------------------------------------------------- overview
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                width: parent.width
                spacing: Theme.s3
                Rectangle {
                    objectName: "securityScore"
                    visible: page.sc.score !== undefined
                    Layout.fillWidth: true
                    implicitHeight: Math.max(132, todoCol.implicitHeight + Theme.s4 * 2)
                    radius: Theme.radius
                    color: Theme.c.surface
                    border.color: Theme.c.border
                    RowLayout {
                        anchors.fill: parent; anchors.margins: Theme.s4
                        spacing: Theme.s5
                        Item {
                            implicitWidth: 100; implicitHeight: 100
                            readonly property color c: page.tone(page.sc.level || "info")
                            Canvas {
                                id: ring
                                anchors.fill: parent
                                readonly property real value: (page.sc.score || 0) / 100
                                readonly property color c: parent.c
                                onValueChanged: requestPaint()
                                onCChanged: requestPaint()
                                onPaint: {
                                    const ctx = getContext("2d"); ctx.reset()
                                    const r = width / 2 - 6
                                    ctx.lineWidth = 9; ctx.lineCap = "round"
                                    ctx.strokeStyle = Qt.rgba(c.r, c.g, c.b, 0.16)
                                    ctx.beginPath(); ctx.arc(width / 2, height / 2, r, 0, 2 * Math.PI); ctx.stroke()
                                    ctx.strokeStyle = c
                                    ctx.beginPath(); ctx.arc(width / 2, height / 2, r, -Math.PI / 2, -Math.PI / 2 + 2 * Math.PI * value); ctx.stroke()
                                }
                            }
                            Column {
                                anchors.centerIn: parent
                                Text { anchors.horizontalCenter: parent.horizontalCenter; text: page.sc.score !== undefined ? String(page.sc.score) : ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 30; font.weight: Font.DemiBold }
                                Text { anchors.horizontalCenter: parent.horizontalCenter; text: "of 100"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                            }
                        }
                        ColumnLayout {
                            id: todoCol
                            Layout.fillWidth: true
                            spacing: Theme.s1
                            Text { text: page.sc.label || ""; color: page.tone(page.sc.level || "info"); font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
                            Text {
                                text: (page.sc.todo || []).length === 0 ? "Nothing to improve." : (page.sc.todo || []).length === 1 ? "1 thing to improve:" : (page.sc.todo || []).length + " things to improve:"
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily
                            }
                            Repeater {
                                model: (page.sc.todo || []).slice(0, 5)
                                Rectangle {
                                    id: todo
                                    required property var modelData
                                    Layout.fillWidth: true
                                    implicitHeight: 30
                                    radius: Theme.radiusSmall
                                    color: todoHover.hovered ? Theme.c.surfaceElevated : "transparent"
                                    HoverHandler { id: todoHover; cursorShape: Qt.PointingHandCursor }
                                    TapHandler { onTapped: tabs.currentIndex = Math.max(0, page.tabIds.indexOf(todo.modelData.tab)) }
                                    RowLayout {
                                        anchors.fill: parent; anchors.leftMargin: Theme.s2; anchors.rightMargin: Theme.s2
                                        spacing: Theme.s2
                                        Rectangle { implicitWidth: 7; implicitHeight: 7; radius: 4; color: page.tone(todo.modelData.state) }
                                        Text { Layout.fillWidth: true; text: todo.modelData.advice; color: Theme.c.text; font.family: Theme.fontFamily; elide: Text.ElideRight }
                                        Text { text: "+" + Math.round(todo.modelData.max - todo.modelData.earned); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                        NxIcon { name: "chevron"; size: 12 }
                                    }
                                }
                            }
                            Text {
                                visible: (page.sc.unknown || []).length > 0
                                Layout.fillWidth: true
                                text: "Not counted (can't be read here): " + (page.sc.unknown || []).join(", ")
                                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap
                            }
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: width > 900 ? 3 : 2
                    columnSpacing: Theme.s3; rowSpacing: Theme.s3
                    Repeater {
                        model: d.tiles || []
                        Rectangle {
                            id: tile
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            implicitHeight: 96
                            radius: Theme.radius
                            color: tileHover.hovered ? Theme.c.surfaceElevated : Theme.c.surface
                            border.color: tile.modelData.state === "ok" || tile.modelData.state === "info" || tile.modelData.state === "unknown" ? Theme.c.border : Qt.rgba(page.tone(tile.modelData.state).r, page.tone(tile.modelData.state).g, page.tone(tile.modelData.state).b, 0.6)
                            HoverHandler { id: tileHover; cursorShape: Qt.PointingHandCursor }
                            TapHandler { onTapped: tabs.currentIndex = page.tabIds.indexOf(tile.modelData.id) }
                            RowLayout {
                                anchors.fill: parent; anchors.margins: Theme.s4
                                spacing: Theme.s3
                                Rectangle {
                                    width: 40; height: 40; radius: 10
                                    readonly property color c: page.tone(tile.modelData.state)
                                    color: Qt.rgba(c.r, c.g, c.b, 0.14)
                                    NxIcon {
                                        anchors.centerIn: parent; size: 20; color: parent.c
                                        name: ({ firewall: "shield", ports: "network", protection: "lock", signin: "key", ssh: "terminal", updates: "update", privileges: "disk" })[tile.modelData.id] || "info"
                                    }
                                }
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 2
                                    Text { text: tile.modelData.title; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody + 1; font.weight: Font.DemiBold }
                                    Text { text: tile.modelData.detail; color: tile.modelData.state === "ok" ? Theme.c.textSecondary : page.tone(tile.modelData.state); font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; elide: Text.ElideRight; Layout.fillWidth: true }
                                }
                                NxIcon { name: "chevron"; size: 14 }
                            }
                        }
                    }
                }
                }
            }

            // ---------------------------------------------------------------- firewall
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Text { visible: page.fw.installed === false; text: "ufw is not installed."; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                    Locked {}
                    Rectangle {
                        visible: page.fwKnown
                        Layout.fillWidth: true
                        implicitHeight: 72
                        radius: Theme.radius
                        color: Theme.c.surface
                        border.color: page.fw.active ? Theme.c.border : Theme.c.negative
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: Theme.s4; anchors.rightMargin: Theme.s4
                            spacing: Theme.s3
                            NxIcon { name: "shield"; size: 24; color: page.fw.active ? Theme.c.positive : Theme.c.negative }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text { text: page.fw.active ? "Firewall is on" : "Firewall is off"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
                                Text {
                                    text: page.fw.defaults ? "Incoming: " + (page.fw.defaults.incoming || "?") + "  ·  Outgoing: " + (page.fw.defaults.outgoing || "?") + "  ·  Logging: " + (page.fw.logging || "?") : ""
                                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                                }
                            }
                            NxButton {
                                objectName: "firewallToggle"
                                text: page.fw.active ? "Turn off" : "Turn on"
                                variant: page.fw.active ? "danger" : "primary"
                                enabled: !(controller && controller.busy) && App.access.admin !== "none"
                                onClicked: {
                                    const on = !page.fw.active
                                    confirm.ask(on ? "Turn the firewall on" : "Turn the firewall off",
                                        on ? "Incoming connections are blocked except the rules below. Check that SSH is allowed if you manage this computer remotely."
                                           : "Every listening port becomes reachable from the network.",
                                        [], on ? "Turn on" : "Turn off", !on, () => controller.setFirewall(on))
                                }
                            }
                        }
                    }
                    NxSectionTitle { visible: page.fwKnown; text: "Rules" }
                    Text { visible: page.fwKnown && (page.fw.rules || []).length === 0; text: "No rules"; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                    Repeater {
                        model: page.fwKnown ? page.fw.rules.filter(r => !r.v6) : []
                        Rectangle {
                            id: rule
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: 46
                            radius: Theme.radiusSmall
                            color: Theme.c.surface
                            border.color: Theme.c.border
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: Theme.s4; anchors.rightMargin: Theme.s2
                                spacing: Theme.s3
                                Pill { label: rule.modelData.action.toUpperCase() + (rule.modelData.direction === "out" ? " OUT" : ""); level: rule.modelData.action === "allow" || rule.modelData.action === "limit" ? "ok" : "failed"; Layout.preferredWidth: 86 }
                                Text { text: rule.modelData.to; color: Theme.c.text; font.family: Theme.monoFamily; Layout.preferredWidth: 200; elide: Text.ElideRight }
                                Text { text: "from " + (rule.modelData.lan ? rule.modelData.from + " (local network)" : rule.modelData.from); color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                                Text { visible: rule.modelData.comment !== ""; text: rule.modelData.comment; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                NxIconButton {
                                    iconName: "trash"; iconSize: 15; implicitWidth: 30; implicitHeight: 30
                                    tip: "Delete rule"
                                    enabled: !(controller && controller.busy) && App.access.admin !== "none"
                                    onClicked: confirm.ask("Delete firewall rule", rule.modelData.text, [], "Delete", true, () => controller.deleteRule(rule.modelData.number, rule.modelData.text))
                                }
                            }
                        }
                    }
                    // add a rule
                    RowLayout {
                        visible: page.fwKnown
                        Layout.topMargin: Theme.s2
                        spacing: Theme.s2
                        NxTextField { id: newPort; placeholderText: "Port"; Layout.preferredWidth: 110; validator: IntValidator { bottom: 1; top: 65535 } }
                        ComboBox { id: newProto; model: ["tcp", "udp"]; Layout.preferredWidth: 90 }
                        ComboBox { id: newFrom; model: ["From the local network", "From anywhere"]; Layout.preferredWidth: 230 }
                        NxButton {
                            text: "Add rule"; iconName: "plus"
                            enabled: newPort.acceptableInput && !(controller && controller.busy) && App.access.admin !== "none"
                            onClicked: controller.allowPort(parseInt(newPort.text), newProto.currentText, newFrom.currentIndex === 0)
                        }
                    }
                }
            }

            // ---------------------------------------------------------------- open ports
            ColumnLayout {
                spacing: Theme.s2
                Locked {}
                RowLayout {
                    Layout.fillWidth: true
                    Layout.leftMargin: Theme.s4; Layout.rightMargin: Theme.s4
                    spacing: Theme.s3
                    Repeater {
                        model: [["Port", 90], ["Service", 150], ["Program", 150], ["Listens on", 150], ["Firewall", 0]]
                        Text {
                            required property var modelData
                            text: modelData[0]; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold
                            Layout.preferredWidth: modelData[1]; Layout.fillWidth: modelData[1] === 0
                        }
                    }
                }
                ListView {
                    objectName: "portList"
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    model: d.ports || []
                    delegate: Rectangle {
                        id: portRow
                        required property var modelData
                        readonly property var fwl: page.fwLabels[modelData.firewall] || ["", "info"]
                        width: ListView.view.width
                        height: 48
                        radius: Theme.radiusSmall
                        color: Theme.c.surface
                        border.color: Theme.c.border
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: Theme.s4; anchors.rightMargin: Theme.s3
                            spacing: Theme.s3
                            Text { text: portRow.modelData.port + "/" + portRow.modelData.proto; color: Theme.c.text; font.family: Theme.monoFamily; Layout.preferredWidth: 90 }
                            Text { text: portRow.modelData.service || "—"; color: portRow.modelData.service ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 150; elide: Text.ElideRight }
                            Text {
                                text: (portRow.modelData.processes || []).join(", ") || (page.fwKnown ? "—" : "Unlock to see")
                                color: (portRow.modelData.processes || []).length ? Theme.c.text : Theme.c.textSecondary
                                font.family: Theme.monoFamily; font.pixelSize: Theme.fontSmall
                                Layout.preferredWidth: 150; elide: Text.ElideRight
                            }
                            Text { text: portRow.modelData.scope; color: portRow.modelData.exposed ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 150; elide: Text.ElideRight }
                            Pill { label: portRow.fwl[0]; level: portRow.fwl[1] }
                            Item { Layout.fillWidth: true }
                            NxButton {
                                objectName: "allowPort"
                                visible: portRow.modelData.exposed && portRow.modelData.firewall === "blocked"
                                text: "Allow"; iconName: "chevdown"
                                enabled: !(controller && controller.busy) && App.access.admin !== "none"
                                onClicked: allowMenu.popup()
                                Menu {
                                    id: allowMenu
                                    MenuItem { text: "From the local network"; onTriggered: controller.allowPort(portRow.modelData.port, portRow.modelData.proto, true) }
                                    MenuItem { text: "From anywhere"; onTriggered: confirm.ask("Allow " + portRow.modelData.port + "/" + portRow.modelData.proto + " from anywhere", "Any computer that can reach this one, including from the internet if a router forwards it, can connect to this port.", [], "Allow", true, () => controller.allowPort(portRow.modelData.port, portRow.modelData.proto, false)) }
                                }
                            }
                        }
                    }
                    NxEmptyState { anchors.centerIn: parent; visible: (d.ports || []).length === 0; title: "No listening ports" }
                }
            }

            // ---------------------------------------------------------------- app protection
            ScrollView {
                contentWidth: availableWidth
                Tiles {
                    readonly property var aa: d.mac ? d.mac.apparmor : ({})
                    SettingRow {
                        icon: "shield"
                        title: "AppArmor"
                        detail: parent.aa.enforce !== null && parent.aa.enforce !== undefined ? parent.aa.enforce + " profiles enforced · " + parent.aa.complain + " in complain mode" : "Confines programs to the files and capabilities they need"
                        value: parent.aa.enabled ? "On" : "Off"; level: parent.aa.enabled ? "ok" : "warning"
                    }
                    SettingRow {
                        icon: "shield"
                        title: "SELinux"
                        detail: d.mac && d.mac.selinux ? "" : "Not used on this system (Ubuntu uses AppArmor)"
                        value: d.mac && d.mac.selinux ? d.mac.selinux : "Not used"; level: d.mac && d.mac.selinux === "enforcing" ? "ok" : d.mac && d.mac.selinux ? "warning" : "info"
                    }
                    SettingRow {
                        icon: "cpu"
                        title: "Secure Boot"
                        value: !d.boot || d.boot.secure_boot == null ? "Unknown" : d.boot.secure_boot ? "On" : "Off"
                        level: !d.boot || d.boot.secure_boot == null ? "unknown" : d.boot.secure_boot ? "ok" : "warning"
                    }
                    SettingRow {
                        icon: "disk"; target: "storage"
                        title: "Disk encryption"
                        detail: "The system disk"
                        value: !d.boot || d.boot.root_encrypted == null ? "Unknown" : d.boot.root_encrypted ? "Encrypted" : "Not encrypted"
                        level: !d.boot || d.boot.root_encrypted == null ? "unknown" : d.boot.root_encrypted ? "ok" : "warning"
                    }
                    NxSectionTitle { text: "Nexus applications"; Layout.topMargin: Theme.s3; Layout.columnSpan: parent.columns; Layout.fillWidth: true }
                    SettingRow {
                        visible: (d.unconfined || []).length === 0
                        icon: "apps"; target: "applications"
                        title: "Every application is confined"
                        detail: "AppArmor and SELinux apply to every Nexus application's containers"
                        value: "On"; level: "ok"
                    }
                    Repeater {
                        model: d.unconfined || []
                        Rectangle {
                            id: unc
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.columnSpan: parent ? parent.columns : 1
                            implicitHeight: 52
                            radius: Theme.radiusSmall
                            color: Theme.c.surface
                            border.color: Theme.c.border
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: Theme.s4; anchors.rightMargin: Theme.s3
                                spacing: Theme.s3
                                ColumnLayout {
                                    Layout.fillWidth: true
                                    spacing: 1
                                    Text { text: unc.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                    Text { text: "Confinement turned off for its containers"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                }
                                Pill { label: "Off"; level: "warning" }
                                NxButton {
                                    text: "Turn back on"
                                    enabled: !(controller && controller.busy)
                                    onClicked: confirm.ask("Turn confinement back on for " + unc.modelData.name, "Its containers are recreated (data is kept). If it was turned off because the application needs it, the application may stop working.", [], "Turn on", false, () => controller.confineApp(unc.modelData.id))
                                }
                            }
                        }
                    }
                }
            }

            // ---------------------------------------------------------------- sign-in
            ScrollView {
                contentWidth: availableWidth
                Tiles {
                    readonly property var si: d.signin || ({})
                    readonly property var na: si.nexus_auth || ({})
                    SettingRow {
                        icon: "lock"; target: "users"
                        title: "Lockout after wrong passwords"
                        detail: parent.si.lockout_attempts ? "Waits " + parent.si.lockout_minutes + " min after " + parent.si.lockout_attempts + " wrong tries" : "Sign-in, sudo and the lock screen"
                        value: parent.si.lockout_attempts ? "On" : "Off"; level: parent.si.lockout_attempts ? "ok" : "warning"
                    }
                    SettingRow {
                        icon: "key"; target: "users"
                        title: "Password rules"
                        detail: parent.si.rules_available === false ? "libpam-pwquality is not installed" : "At least " + (parent.si.min_length || 8) + " characters, " + (parent.si.min_classes || 1) + (parent.si.min_classes === 1 ? " kind" : " kinds") + " of character"
                        value: (parent.si.min_length || 8) >= 10 || (parent.si.min_classes || 1) >= 3 ? "Strong" : "Basic"
                        level: (parent.si.min_length || 8) >= 10 || (parent.si.min_classes || 1) >= 3 ? "ok" : "warning"
                    }
                    SettingRow { icon: "fingerprint"; target: "profile"; title: "Fingerprint"; value: parent.si.fingerprint ? "On" : "Off"; level: parent.si.fingerprint ? "ok" : "info" }
                    SettingRow { icon: "usb"; target: "profile"; title: "Security key"; detail: "FIDO2 key with PIN or touch"; value: parent.si.security_key ? "On" : "Off"; level: parent.si.security_key ? "ok" : "info" }
                    SettingRow { visible: !!parent.si.nexus_auth; icon: "face"; target: "profile"; title: "Face unlock"; value: parent.na.face ? "On" : "Off"; level: parent.na.face ? "ok" : "info" }
                    SettingRow { visible: !!parent.si.nexus_auth; icon: "phone"; target: "profile"; title: "Phone Key"; detail: parent.na.remote_unlock ? "Remote approval on" : ""; value: parent.na.phone_key ? "On" : "Off"; level: parent.na.phone_key ? "ok" : "info" }
                    SettingRow { visible: !!parent.si.nexus_auth; icon: "bluetooth"; target: "profile"; title: "Lock when the phone leaves"; value: parent.na.proximity_lock ? "On" : "Off"; level: parent.na.proximity_lock ? "ok" : "info" }
                    Text { Layout.columnSpan: parent.columns; Layout.topMargin: Theme.s1; text: "The password always works, whatever else is on."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                }
            }

            // ---------------------------------------------------------------- SSH
            ScrollView {
                contentWidth: availableWidth
                Tiles {
                    readonly property var s: d.ssh || ({})
                    SettingRow { icon: "terminal"; title: "SSH server"; detail: parent.s.installed ? "" : "openssh-server is not installed"; value: parent.s.active ? "Running" : "Not running"; level: parent.s.active ? "ok" : "info" }
                    SettingRow { visible: !!parent.s.installed; icon: "network"; title: "Port"; value: parent.s.port || "22"; level: "info" }
                    SettingRow {
                        visible: !!parent.s.installed
                        icon: "user"
                        title: "Root login"
                        value: ({ "yes": "Allowed", "no": "Not allowed", "prohibit-password": "Keys only", "without-password": "Keys only", "forced-commands-only": "Commands only" })[parent.s.root_login] || parent.s.root_login || ""
                        level: parent.s.root_login === "yes" ? "warning" : "ok"
                    }
                    SettingRow { visible: !!parent.s.installed; icon: "key"; title: "Password sign-in"; value: parent.s.passwords === "no" ? "Off" : "On"; level: parent.s.passwords === "no" ? "ok" : "warning" }
                    SettingRow { visible: !!parent.s.installed; icon: "cert"; title: "Key sign-in"; value: parent.s.keys === "no" ? "Off" : "On"; level: "info" }
                    SettingRow {
                        visible: !!parent.s.active
                        readonly property var row: (d.ports || []).find(p => String(p.port) === String((d.ssh || {}).port || "22") && p.proto === "tcp")
                        icon: "shield"; target: "security"; intent: "ports"
                        title: "Reachable through the firewall"
                        value: row ? (page.fwLabels[row.firewall] || [""])[0] : ""
                        level: row ? (page.fwLabels[row.firewall] || ["", "info"])[1] : "info"
                    }
                }
            }

            // ---------------------------------------------------------------- updates
            ScrollView {
                contentWidth: availableWidth
                Tiles {
                    readonly property var u: d.updates || ({})
                    SettingRow {
                        icon: "update"; target: "packages"
                        title: "Automatic security updates"
                        detail: parent.u.unattended_installed === false ? "unattended-upgrades is not installed" : ""
                        value: parent.u.unattended ? "On" : "Off"; level: parent.u.unattended ? "ok" : "warning"
                    }
                    SettingRow {
                        icon: "download"; target: "packages"
                        title: "Waiting updates"
                        value: parent.u.pending == null ? "Unknown" : parent.u.pending + (parent.u.security ? " (" + parent.u.security + " security)" : "")
                        level: parent.u.security ? "warning" : parent.u.pending == null ? "unknown" : "ok"
                    }
                    SettingRow { icon: "refresh"; title: "Restart needed"; value: parent.u.reboot ? "Yes" : "No"; level: parent.u.reboot ? "warning" : "ok" }
                    SettingRow { icon: "history"; title: "Package lists refreshed"; value: page.ago(parent.u.last_refresh); level: "info" }
                }
            }

            // ---------------------------------------------------------------- privileges
            ScrollView {
                contentWidth: availableWidth
                Tiles {
                    Repeater {
                        model: d.checks || []
                        SettingRow {
                            required property var modelData
                            icon: modelData.status === "ok" ? "check" : modelData.status === "warn" ? "warn" : "info"
                            title: modelData.title; detail: modelData.detail
                            value: ({ ok: "OK", warn: "Check", info: "Info", unknown: "Unknown" })[modelData.status] || modelData.status
                            level: modelData.status === "warn" ? "warning" : modelData.status
                        }
                    }
                    SettingRow { icon: "user"; target: "users"; title: "Administrators"; detail: (d.sudoers || []).join(", ") || "none"; value: String((d.sudoers || []).length); level: "info" }
                    Text { Layout.columnSpan: parent.columns; text: "Administrative actions are logged in /var/log/nexusos/agent-audit.log."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                }
            }
        }
    }
}
