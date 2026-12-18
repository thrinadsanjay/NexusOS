import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Nexus.Design

Item {
    id: page
    objectName: "settingsPage"
    readonly property var smokeStates: ["about", "login"]   // `nexus-center --smoke --screenshots` captures these tabs
    function applySmokeState(name) { tabs.currentIndex = name === "about" ? 4 : name === "login" ? 5 : 0 }
    property var controller
    property var confirm
    property string intent: ""
    readonly property var d: controller ? controller.data : ({})
    Component.onCompleted: { if (intent === "native:services") tabs.currentIndex = 2; else if (intent === "native:datetime" || intent === "native:hostname") tabs.currentIndex = 1; else if (intent === "about") tabs.currentIndex = 4; else if (intent === "login-screen") tabs.currentIndex = 5 }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s3
        NxPageHeader { title: "System Settings"; subtitle: "One entry point. Desktop settings open the mature KDE modules; system settings use polkit-protected system services." }
        NxErrorState { message: controller ? controller.error : ""; onRetry: controller.refresh() }
        NxTabBar { id: tabs; Layout.fillWidth: true; tabs: ["All settings", "System", "Services", "Users", "Command Center", "Login screen"]
            onCurrentIndexChanged: { if (currentIndex === 2) controller.loadUnits(); if (currentIndex === 1 && (d.timezones || []).length === 0) controller.loadTimezones() } }
        StackLayout {
            currentIndex: tabs.currentIndex
            Layout.fillWidth: true
            Layout.fillHeight: true

            ScrollView {
                contentWidth: availableWidth
                GridLayout {
                    width: parent.width
                    columns: Math.max(1, Math.floor(width / 420))
                    columnSpacing: Theme.s3
                    rowSpacing: Theme.s3
                    Repeater {
                        model: d.categories || []
                        NxCard {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.alignment: Qt.AlignTop
                            ColumnLayout {
                                width: parent.width
                                NxSectionTitle { text: modelData.name }
                                Repeater {
                                    model: modelData.entries
                                    RowLayout {
                                        required property var modelData
                                        Text { text: modelData.title; color: modelData.available ? Theme.c.text : Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.fillWidth: true; elide: Text.ElideRight }
                                        Text { visible: !modelData.available; text: "needs " + (modelData.package || ""); color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
                                        NxButton { text: modelData.kcm ? "Open" : "Show"; variant: "ghost"; enabled: !!modelData.available
                                            onClicked: modelData.kcm ? controller.openKcm(modelData.kcm) : (tabs.currentIndex = modelData.native === "services" ? 2 : 1) }
                                    }
                                }
                            }
                        }
                    }
                }
            }
            ColumnLayout {
                spacing: Theme.s3
                NxFormRow { label: "Hostname"; RowLayout { width: parent.width; NxTextField { id: host; text: d.hostname || ""; Layout.fillWidth: true } NxButton { admin: true; text: "Apply"; onClicked: confirm.ask("Change hostname", "Set the hostname to '" + host.text + "'? Network names and SSH known_hosts entries elsewhere may need updating.", ["$ hostnamectl set-hostname " + host.text], "Change", false, () => controller.setHostname(host.text)) } } }
                NxFormRow { label: "Time zone"; RowLayout { width: parent.width; ComboBox { id: tz; model: d.timezones || []; Layout.fillWidth: true; currentIndex: (d.timezones || []).indexOf(d.time ? d.time.timezone : "") } NxButton { admin: true; text: "Apply"; onClicked: controller.setTimezone(tz.currentText) } } }
                NxFormRow { label: "Network time (NTP)"; Switch { enabled: App.canAdmin; checked: d.time ? !!d.time.ntp_enabled : false; onToggled: controller.setNtp(checked) } }
                NxFormRow { label: "Clock synchronised"; Text { text: d.time ? (d.time.ntp_synchronized ? "yes" : "no") : "unknown"; color: Theme.c.text; font.family: Theme.fontFamily } }
                NxFormRow { label: "Locale"; Text { text: d.locale ? (d.locale["System Locale"] || "") : ""; color: Theme.c.text; font.family: Theme.fontFamily } }
                NxButton { text: "Language and region…"; onClicked: controller.openKcm("kcm_regionandlang") }
                Item { Layout.fillHeight: true }
            }
            ColumnLayout {
                RowLayout {
                    NxTextField { id: unitFilter; placeholderText: "Filter services"; Layout.fillWidth: true }
                    CheckBox { id: approvedOnly; text: "Manageable only"; checked: true }
                }
                NxTable {
                    id: unitTable
                    Layout.fillWidth: true; Layout.fillHeight: true
                    rows: (d.units || []).filter(u => (!approvedOnly.checked || u.approved) && u.name.indexOf(unitFilter.text) >= 0)
                    columns: [{ title: "Unit", role: "name", width: 0.3 }, { title: "Active", role: "active", width: 0.12 }, { title: "Sub", role: "sub", width: 0.12 }, { title: "Description", role: "description", width: 0.46 }]
                }
                RowLayout {
                    enabled: !!unitTable.currentRow
                    Repeater {
                        model: ["start", "stop", "restart", "enable", "disable"]
                        NxButton { admin: true; required property string modelData; text: modelData; enabled: !!(unitTable.currentRow && unitTable.currentRow.approved)
                            onClicked: confirm.ask(modelData + " " + unitTable.currentRow.name, "systemd will ask for administrator authentication.", ["$ systemctl " + modelData + " " + unitTable.currentRow.name], modelData, modelData === "stop" || modelData === "disable", () => controller.control(unitTable.currentRow.name, modelData)) }
                    }
                    NxButton { text: "Logs"; onClicked: controller.loadLogs(unitTable.currentRow.name) }
                }
                NxLogView { text: d.logs || ""; Layout.fillWidth: true; Layout.preferredHeight: 180 }
            }
            ColumnLayout {
                NxTable {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    rows: d.users || []
                    columns: [{ title: "User", role: "name", width: 0.2 }, { title: "Name", role: "full_name", width: 0.25 }, { title: "Administrator", width: 0.15, format: r => r.administrator ? "yes" : "no" }, { title: "Groups", width: 0.4, format: r => r.groups.join(", ") }]
                }
                NxButton { text: "Manage users and passwords…"; onClicked: controller.openKcm("kcm_users") }
            }
            ColumnLayout {
                NxFormRow { label: "Dark theme"; Switch { checked: App.dark; onToggled: App.dark = checked } }
                NxFormRow { label: "Hide the pages panel"; RowLayout { Switch { checked: App.navCollapsed; enabled: !App.navAutoHide; onToggled: App.navCollapsed = checked } Text { text: "Only the category rail stays; a category opens its pages on click (Ctrl+B or the button by your name)"; color: Theme.c.textSecondary; font.family: Theme.fontFamily } } }
                NxFormRow { label: "Separate windows from the system"; RowLayout { Switch { checked: App.appWindows; onToggled: App.appWindows = checked } Text { text: "Applications started from the application menu or search open in their own window. Inside the Command Center, pages open in place."; color: Theme.c.textSecondary; font.family: Theme.fontFamily; wrapMode: Text.Wrap; Layout.fillWidth: true } } }
                NxFormRow { label: "Auto-hide navigation"; RowLayout { Switch { checked: App.navAutoHide; onToggled: App.navAutoHide = checked } Text { text: "The pages panel opens while the pointer rests on a category and closes when you leave"; color: Theme.c.textSecondary; font.family: Theme.fontFamily } } }
                NxFormRow { label: "Monitoring interval"; RowLayout { SpinBox { from: 1; to: 60; value: Math.round(App.monitoringInterval / 1000); onValueModified: App.monitoringInterval = value * 1000 } Text { text: "seconds (only while a monitoring page is visible)"; color: Theme.c.textSecondary; font.family: Theme.fontFamily } } }
                NxFormRow { label: "Application health checks"; RowLayout { SpinBox { from: 0; to: 3600; stepSize: 15; value: App.healthInterval; onValueModified: App.healthInterval = value } Text { text: "seconds between checks of installed applications while the Command Center runs (0 = off); changes are notified once"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true } } }
                // About
                NxCard {
                    Layout.fillWidth: true
                    Layout.topMargin: Theme.s4
                    RowLayout {
                        width: parent.width
                        spacing: Theme.s4
                        Image { source: AppIconUrl; sourceSize.width: 56; sourceSize.height: 56 }
                        ColumnLayout {
                            spacing: 2
                            Layout.fillWidth: true
                            Text { text: "Nexus Command Center " + App.version; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
                            Text { text: "NexusOS Engineering Edition  ·  BUILD. AUTOMATE. DEPLOY."; color: Theme.c.textSecondary; font.family: Theme.fontFamily }
                            Text { textFormat: Text.StyledText; text: "Crafted by <b><font color='" + Theme.c.accentSecondary + "'>" + App.creator + "</font></b>"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody + 1; Layout.topMargin: Theme.s1 }
                            Text { text: "Built on Ubuntu 26.04 LTS and KDE Plasma 6 · open source (GPL-2.0-or-later) · not an official Ubuntu product"; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                        }
                    }
                }
                Item { Layout.fillHeight: true }
            }
            // Login screen: the four NexusOS SDDM themes (admin operation login.theme)
            ScrollView {
                contentWidth: availableWidth
                ColumnLayout {
                    width: parent.width
                    spacing: Theme.s3
                    Text {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        color: Theme.c.textSecondary
                        font.family: Theme.fontFamily
                        text: "The screen where you sign in. The new choice shows at the next sign-in or restart; the lock screen is not changed."
                    }
                    NxBanner {
                        kind: "warning"
                        text: d.login && d.login.current && !(d.login.themes || []).some(t => t.id === d.login.current) ? "This computer uses another login screen (" + d.login.current + ", set in " + d.login.source + "). Choosing one below replaces it." : ""
                    }
                    GridLayout {
                        Layout.fillWidth: true
                        columns: Math.max(1, Math.floor(width / 340))
                        columnSpacing: Theme.s3
                        rowSpacing: Theme.s3
                        Repeater {
                            model: d.login ? d.login.themes : []
                            NxCard {
                                id: themeCard
                                required property var modelData
                                readonly property bool current: !!(d.login && d.login.current === modelData.id)
                                Layout.fillWidth: true
                                Layout.alignment: Qt.AlignTop
                                border.color: current ? Theme.c.accent : Theme.c.border
                                border.width: current ? 2 : 1
                                ColumnLayout {
                                    id: themeCol
                                    width: parent.width
                                    spacing: Theme.s2
                                    Rectangle {
                                        Layout.fillWidth: true
                                        Layout.preferredHeight: width * 9 / 16
                                        radius: 8
                                        clip: true
                                        color: Theme.c.backgroundSecondary
                                        Image {
                                            anchors.fill: parent
                                            source: themeCard.modelData.preview ? "file://" + themeCard.modelData.preview : ""
                                            fillMode: Image.PreserveAspectCrop
                                            asynchronous: true
                                            smooth: true
                                        }
                                    }
                                    RowLayout {
                                        Text { text: themeCard.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold; Layout.fillWidth: true; elide: Text.ElideRight }
                                        NxStatusBadge { visible: themeCard.current; status: "running"; label: "in use" }
                                    }
                                    Text { text: themeCard.modelData.description; color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap; Layout.fillWidth: true }
                                    NxButton {
                                        admin: true
                                        text: themeCard.current ? "In use" : themeCard.modelData.installed ? "Use this login screen" : "Not installed"
                                        variant: "primary"
                                        enabled: !themeCard.current && themeCard.modelData.installed && !controller.busy
                                        onClicked: confirm.ask("Login screen: " + themeCard.modelData.name, "NexusOS sets this login screen for every account on this computer. It shows the next time you sign in or restart; the session you are in keeps running.",
                                            ["/etc/sddm.conf.d/60-nexusos-login-theme.conf: Current=" + themeCard.modelData.id], "Use it", false, () => controller.setLoginTheme(themeCard.modelData.id))
                                    }
                                }
                            }
                        }
                    }
                    Item { Layout.fillHeight: true }
                }
            }
        }
    }
}
