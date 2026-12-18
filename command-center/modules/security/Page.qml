import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

Item {
    id: page
    property var controller
    property var confirm
    property string intent: ""
    readonly property var d: controller ? controller.data : ({})
    readonly property var fw: d.firewall || ({})
    readonly property bool fwKnown: fw.active !== undefined
    readonly property var tabIds: ["overview", "firewall", "ports", "protection", "ssh", "updates", "privileges"]
    readonly property var smokeStates: ["firewall", "ports"]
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
    // one setting: title, detail, value pill
    component SettingRow: Rectangle {
        property string title: ""
        property string detail: ""
        property string value: ""
        property string level: "info"
        Layout.fillWidth: true
        implicitHeight: Math.max(52, rowCol.implicitHeight + Theme.s3 * 2)
        radius: Theme.radiusSmall
        color: Theme.c.surface
        border.color: Theme.c.border
        RowLayout {
            anchors.fill: parent; anchors.leftMargin: Theme.s4; anchors.rightMargin: Theme.s4
            spacing: Theme.s3
            ColumnLayout {
                id: rowCol
                Layout.fillWidth: true
                spacing: 1
                Text { text: title; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                Text { visible: detail !== ""; text: detail; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
            }
            Pill { label: value; level: parent.parent.level; visible: value !== "" }
        }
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
            tabs: ["Overview", "Firewall", "Open ports", "App protection", "SSH", "Updates", "Privileges"]
        }
        StackLayout {
            currentIndex: tabs.currentIndex
            Layout.fillWidth: true
            Layout.fillHeight: true

            // ---------------------------------------------------------------- overview
            ScrollView {
                contentWidth: availableWidth
                GridLayout {
                    width: parent.width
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
                                        name: ({ firewall: "shield", ports: "network", protection: "lock", ssh: "terminal", updates: "update", privileges: "disk" })[tile.modelData.id] || "info"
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
                        model: [["Port", 90], ["Service", 170], ["Listens on", 160], ["Firewall", 0]]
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
                            Text { text: portRow.modelData.service || "—"; color: portRow.modelData.service ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 170; elide: Text.ElideRight }
                            Text { text: portRow.modelData.scope; color: portRow.modelData.exposed ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 160; elide: Text.ElideRight }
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
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    readonly property var aa: d.mac ? d.mac.apparmor : ({})
                    SettingRow {
                        title: "AppArmor"
                        detail: parent.aa.enforce !== null && parent.aa.enforce !== undefined ? parent.aa.enforce + " profiles enforced · " + parent.aa.complain + " in complain mode" : "Confines programs to the files and capabilities they need"
                        value: parent.aa.enabled ? "On" : "Off"; level: parent.aa.enabled ? "ok" : "warning"
                    }
                    SettingRow {
                        title: "SELinux"
                        detail: d.mac && d.mac.selinux ? "" : "Not used on this system (Ubuntu uses AppArmor)"
                        value: d.mac && d.mac.selinux ? d.mac.selinux : "Not used"; level: d.mac && d.mac.selinux === "enforcing" ? "ok" : d.mac && d.mac.selinux ? "warning" : "info"
                    }
                    SettingRow {
                        title: "Secure Boot"
                        value: !d.boot || d.boot.secure_boot === null ? "Unknown" : d.boot.secure_boot ? "On" : "Off"
                        level: !d.boot || d.boot.secure_boot === null ? "unknown" : d.boot.secure_boot ? "ok" : "warning"
                    }
                    SettingRow {
                        title: "Disk encryption"
                        detail: "The system disk"
                        value: !d.boot || d.boot.root_encrypted === null ? "Unknown" : d.boot.root_encrypted ? "Encrypted" : "Not encrypted"
                        level: !d.boot || d.boot.root_encrypted === null ? "unknown" : d.boot.root_encrypted ? "ok" : "warning"
                    }
                }
            }

            // ---------------------------------------------------------------- SSH
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    readonly property var s: d.ssh || ({})
                    SettingRow { title: "SSH server"; detail: parent.s.installed ? "" : "openssh-server is not installed"; value: parent.s.active ? "Running" : "Not running"; level: parent.s.active ? "ok" : "info" }
                    SettingRow { visible: !!parent.s.installed; title: "Port"; value: parent.s.port || "22"; level: "info" }
                    SettingRow {
                        visible: !!parent.s.installed
                        title: "Root login"
                        value: ({ "yes": "Allowed", "no": "Not allowed", "prohibit-password": "Keys only", "without-password": "Keys only", "forced-commands-only": "Commands only" })[parent.s.root_login] || parent.s.root_login || ""
                        level: parent.s.root_login === "yes" ? "warning" : "ok"
                    }
                    SettingRow { visible: !!parent.s.installed; title: "Password sign-in"; value: parent.s.passwords === "no" ? "Off" : "On"; level: parent.s.passwords === "no" ? "ok" : "warning" }
                    SettingRow { visible: !!parent.s.installed; title: "Key sign-in"; value: parent.s.keys === "no" ? "Off" : "On"; level: "info" }
                    SettingRow {
                        visible: !!parent.s.active
                        readonly property var row: (d.ports || []).find(p => String(p.port) === String((d.ssh || {}).port || "22") && p.proto === "tcp")
                        title: "Reachable through the firewall"
                        value: row ? (page.fwLabels[row.firewall] || [""])[0] : ""
                        level: row ? (page.fwLabels[row.firewall] || ["", "info"])[1] : "info"
                    }
                }
            }

            // ---------------------------------------------------------------- updates
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    readonly property var u: d.updates || ({})
                    SettingRow {
                        title: "Automatic security updates"
                        detail: parent.u.unattended_installed === false ? "unattended-upgrades is not installed" : ""
                        value: parent.u.unattended ? "On" : "Off"; level: parent.u.unattended ? "ok" : "warning"
                    }
                    SettingRow {
                        title: "Waiting updates"
                        value: parent.u.pending === null || parent.u.pending === undefined ? "Unknown" : parent.u.pending + (parent.u.security ? " (" + parent.u.security + " security)" : "")
                        level: parent.u.security ? "warning" : parent.u.pending === null || parent.u.pending === undefined ? "unknown" : "ok"
                    }
                    SettingRow { title: "Restart needed"; value: parent.u.reboot ? "Yes" : "No"; level: parent.u.reboot ? "warning" : "ok" }
                    SettingRow { title: "Package lists refreshed"; value: page.ago(parent.u.last_refresh); level: "info" }
                    NxButton { text: "Open Software"; iconName: "package"; onClicked: App.navigate("packages", "") }
                }
            }

            // ---------------------------------------------------------------- privileges
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s2
                    Repeater {
                        model: d.checks || []
                        SettingRow {
                            required property var modelData
                            title: modelData.title; detail: modelData.detail
                            value: ({ ok: "OK", warn: "Check", info: "Info", unknown: "Unknown" })[modelData.status] || modelData.status
                            level: modelData.status === "warn" ? "warning" : modelData.status
                        }
                    }
                    SettingRow { title: "Administrators"; detail: (d.sudoers || []).join(", ") || "none"; value: String((d.sudoers || []).length); level: "info" }
                    Text { text: "Administrative actions are logged in /var/log/nexusos/agent-audit.log."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                }
            }
        }
    }
}
