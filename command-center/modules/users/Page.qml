import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs
import QtQuick.Effects
import Nexus.Design

// Users & Sign-in: accounts (create, edit, delete, password, sessions, rules) and, per account,
// Security & Authentication.
// Every switch and button calls nexus-authd (which asks polkit) or the admin helper; nothing is simulated.
Item {
    id: page
    objectName: "usersPage"
    property var controller
    property var confirm
    property string intent: ""
    // "admin": Users & Sign-in (accounts, services, rules, system camera); "profile": one person's
    // own sign-in methods, phones and history (the user menu's Edit profile).
    property string mode: "admin"
    readonly property bool admin: mode === "admin"
    Component.onCompleted: {
        if (!controller) return
        const m = /^user:(\d+)$/.exec(intent)
        if (m && App.canAdmin) controller.selectUser(Number(m[1]))
        else if (!page.admin && d.uid !== d.me) controller.selectUser(d.me)
        if (intent === "password") passwordDialog.show()
    }
    readonly property var smokeStates: ["add-phone", "face", "add-user", "edit-user"]   // screenshots: open the wizards without side effects
    function applySmokeState(name) {
        phoneWizard.close(); faceWizard.close(); addUserDialog.close(); editDialog.close()
        if (name === "add-user") addUserDialog.show()
        if (name === "edit-user") editDialog.show(false)
        if (name === "add-phone") { phoneWizard.step = 0; phoneWizard.open() }
        if (name === "face") { faceWizard.step = 0; faceWizard.open() }
    }
    readonly property var d: controller ? controller.data : ({})
    readonly property var st: d.status || ({})
    readonly property var pol: st.policy || ({})
    readonly property var enr: st.enrolled || ({})
    readonly property var eff: (st.effective || {}).lock || ({})
    readonly property var devices: (st.devices || [])
    readonly property var activeDevices: devices.filter(x => x.active)
    readonly property var user: (d.users || []).find(u => u.uid === d.uid) || ({ name: st.user || "", full_name: "", administrator: false })
    readonly property bool self: d.uid === d.me
    readonly property bool busy: controller ? controller.busy : false
    readonly property var signin: d.signin || ({})
    readonly property var fp: d.fingerprints || ({})
    readonly property bool installed: d.installed === true
    readonly property var camera: (d.cameras || []).find(c => c.id === pol.camera) || null

    function ago(ts) {
        if (!ts) return "never"
        const s = Math.max(0, Math.round(Date.now() / 1000 - ts))
        return s < 60 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : s < 172800 ? "yesterday" : Math.floor(s / 86400) + " days ago"
    }
    function when(ts) {
        const t = new Date(ts * 1000)
        return (Date.now() / 1000 - ts < 86400) ? Qt.formatTime(t, "hh:mm") : Qt.formatDateTime(t, "d MMM hh:mm")
    }
    function day(ts) { return ts ? Qt.formatDate(new Date(ts * 1000), "d MMM yyyy") : "" }
    readonly property var methodNames: ({ password: "Password", face: "Face", phone_key: "Phone Key", proximity: "Proximity", remote_unlock: "Remote unlock", pairing: "Pairing", policy: "Settings", pam: "Sign-in", admin: "Administrator" })
    readonly property var serviceNames: ({ sddm: "Sign-in", "kde-fingerprint": "Lock screen", "nexus-auth-test": "Test" })
    function tone(state) { return state === "ok" || state === "active" || state === "allowed" || state === "paired" ? Theme.c.positive : state === "failed" || state === "denied" || state === "error" || state === "revoked" ? Theme.c.negative : state === "warning" || state === "activating" ? Theme.c.warning : Theme.c.textSecondary }

    component Pill: Rectangle {
        property string label: ""
        property color c: Theme.c.textSecondary
        implicitWidth: pt.implicitWidth + 18; implicitHeight: 22; radius: 11
        color: Qt.rgba(c.r, c.g, c.b, 0.14)
        Text { id: pt; anchors.centerIn: parent; text: parent.label; color: parent.c; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; font.weight: Font.DemiBold }
    }
    component Label2: Text { color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall; wrapMode: Text.WordWrap }
    component Title: Text { color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold; font.pixelSize: Theme.fontBody + 1 }
    component Panel: Rectangle {
        default property alias content: inner.data
        Layout.fillWidth: true
        implicitHeight: inner.implicitHeight + Theme.s4 * 2
        radius: Theme.radius; color: Theme.c.surface; border.color: Theme.c.border
        ColumnLayout { id: inner; anchors.fill: parent; anchors.margins: Theme.s4; spacing: Theme.s2 }
    }
    // one sign-in method: icon, title, detail, switch, actions
    component Method: Panel {
        id: m
        property string iconName
        property color iconColor: Theme.c.accent
        property string title
        property string detail
        property bool on: false
        property bool canTurnOn: true
        property string switchName: ""
        signal toggled(bool on)
        default property alias extra: more.data
        Layout.preferredWidth: 1
        Layout.fillHeight: true
        RowLayout {
            spacing: Theme.s3
            Layout.fillWidth: true
            Rectangle {
                Layout.alignment: Qt.AlignTop
                width: 40; height: 40; radius: 10; color: Qt.rgba(m.iconColor.r, m.iconColor.g, m.iconColor.b, 0.14)
                NxIcon { anchors.centerIn: parent; name: m.iconName; size: 20; color: m.iconColor }
            }
            ColumnLayout {
                Layout.fillWidth: true; spacing: 2
                Title { text: m.title }
                Label2 { text: m.detail; Layout.fillWidth: true }
            }
            Switch {
                objectName: m.switchName
                Layout.alignment: Qt.AlignTop
                checked: m.on
                enabled: !page.busy && (m.on || m.canTurnOn)
                onToggled: { const want = checked; checked = Qt.binding(() => m.on); m.toggled(want) }
            }
        }
        ColumnLayout { id: more; Layout.fillWidth: true; Layout.leftMargin: 40 + Theme.s3; spacing: Theme.s2 }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: Theme.s5
        spacing: Theme.s3
        NxPageHeader {
            breadcrumb: page.admin ? ["Users & Sign-in"] : page.self ? ["Profile"] : ["Users & Sign-in", page.user.full_name || page.user.name || ""]
            title: page.admin ? "Users & Sign-in" : page.self ? "My profile" : "Sign-in methods"
            ComboBox {
                objectName: "userPicker"
                visible: page.admin && (d.users || []).length > 1
                model: (d.users || []).map(u => (u.full_name || u.name) + (u.uid === d.me ? " (you)" : ""))
                currentIndex: (d.users || []).findIndex(u => u.uid === d.uid)
                onActivated: i => controller.selectUser(d.users[i].uid)
            }
            NxButton { objectName: "addUser"; visible: page.admin; text: "Add user"; iconName: "plus"; enabled: App.canAdmin && !page.busy; onClicked: addUserDialog.show() }
            NxButton { text: "Refresh"; iconName: "refresh"; enabled: !page.busy; onClicked: controller.refresh() }
        }
        NxErrorState { message: controller ? controller.error : ""; onRetry: controller.refresh() }

        ScrollView {
            id: scroll
            Layout.fillWidth: true; Layout.fillHeight: true
            contentWidth: availableWidth
            RowLayout {
                width: scroll.availableWidth
                spacing: Theme.s4

                // ------------------------------------------------ left column
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    Layout.preferredWidth: 330; Layout.maximumWidth: 360
                    spacing: Theme.s4
                    Panel {
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: Theme.s2
                            Item {
                                Layout.alignment: Qt.AlignHCenter
                                width: 84; height: 84
                                Rectangle {
                                    id: avatarBg
                                    anchors.fill: parent; radius: 42; color: Theme.c.backgroundSecondary
                                    Text { visible: avatarImg.status !== Image.Ready; anchors.centerIn: parent; text: (page.user.full_name || page.user.name || "?").charAt(0).toUpperCase(); color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 36; font.weight: Font.Bold }
                                }
                                Image { id: avatarImg; anchors.fill: parent; visible: false; source: page.user.icon ? "file://" + page.user.icon : ""; fillMode: Image.PreserveAspectCrop; cache: false; sourceSize: Qt.size(168, 168) }
                                Rectangle { id: avatarMask; anchors.fill: parent; radius: 42; visible: false; layer.enabled: true }
                                MultiEffect { anchors.fill: parent; visible: avatarImg.status === Image.Ready; source: avatarImg; maskEnabled: true; maskSource: avatarMask }
                                MouseArea {
                                    anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                                    enabled: (page.self || App.canAdmin) && !page.busy
                                    onClicked: avatarFile.open()
                                }
                            }
                            Text { Layout.alignment: Qt.AlignHCenter; text: page.user.full_name || page.user.name || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle; font.weight: Font.DemiBold }
                            Label2 { Layout.alignment: Qt.AlignHCenter; text: (page.user.name || st.user || "") + " · UID " + d.uid }
                            Row {
                                Layout.alignment: Qt.AlignHCenter; spacing: Theme.s2
                                Pill { label: page.user.administrator ? "Administrator" : "Standard user"; c: Theme.c.accent }
                                Pill { visible: (d.sessions || []).some(x => x.uid === d.uid); label: "● Signed in"; c: Theme.c.positive }
                                Pill { visible: !!page.user.locked; label: "Locked"; c: Theme.c.negative }
                            }
                            Label2 { Layout.alignment: Qt.AlignHCenter; text: "Last sign-in " + page.ago(page.user.last_login) + (d.autologin === page.user.name ? " · signs in automatically" : "") }
                            Flow {
                                Layout.alignment: Qt.AlignHCenter; spacing: Theme.s2
                                NxButton { visible: !page.admin; text: "Picture…"; enabled: (page.self || App.canAdmin) && !page.busy; onClicked: avatarFile.open() }
                                NxButton { objectName: "changePassword"; text: "Password…"; enabled: (page.self || App.canAdmin) && !page.busy; onClicked: passwordDialog.show() }
                                NxButton { objectName: "editUser"; text: "Edit…"; enabled: (page.self || App.canAdmin) && !page.busy; onClicked: editDialog.show() }
                                NxButton {
                                    objectName: "manageMethods"
                                    visible: page.admin && page.installed
                                    text: page.self ? "Edit profile" : "Sign-in methods…"
                                    enabled: (page.self || App.canAdmin) && !page.busy
                                    onClicked: App.navigate("profile", page.self ? "" : "user:" + d.uid)
                                }
                            }
                            Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border; Layout.topMargin: Theme.s2 }
                            Repeater {
                                model: [
                                    { icon: "key", name: "Password", value: "Always on", on: true },
                                    { icon: "fingerprint", name: "Fingerprint", value: page.self ? ((page.fp.fingers || []).length ? (page.fp.fingers.length + (page.fp.fingers.length === 1 ? " finger" : " fingers")) : "Not set up") : (page.signin.fingerprint ? "On" : "Off"), on: !!page.signin.fingerprint && (!page.self || (page.fp.fingers || []).length > 0) },
                                    { icon: "usb", name: "Security key", value: page.self ? ((d.keys || []).length ? d.keys.length + ((d.keys.length === 1) ? " key" : " keys") : "None") : (page.signin.security_key ? "On" : "Off"), on: !!page.signin.security_key && (!page.self || (d.keys || []).length > 0) },
                                    { icon: "face", name: "Face unlock", value: enr.face_samples ? (pol.face ? enr.face_samples + " samples" : "Off · " + enr.face_samples + " samples") : "Not set up", on: !!eff.face },
                                    { icon: "phone", name: "Phone Key", value: enr.phones ? (pol.phone_key ? enr.phones + (enr.phones === 1 ? " phone" : " phones") : "Off") : "No phone", on: !!eff.phone_key },
                                    { icon: "bluetooth", name: "Proximity", value: eff.proximity_wake ? "Wake only" : "Off", on: !!eff.proximity_wake },
                                    { icon: "send", name: "Remote unlock", value: eff.remote_unlock ? "On" : "Off", on: !!eff.remote_unlock }
                                ]
                                RowLayout {
                                    required property var modelData
                                    Layout.fillWidth: true; spacing: Theme.s3
                                    NxIcon { name: modelData.icon; size: 16 }
                                    Text { text: modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true }
                                    Pill { label: modelData.value; c: modelData.on ? Theme.c.positive : Theme.c.textSecondary }
                                }
                            }
                        }
                    }
                    Panel {
                        objectName: "sessionsPanel"
                        visible: page.admin
                        Title { text: "Signed in now" }
                        Label2 { visible: (d.sessions || []).length === 0; text: "No sessions." }
                        Repeater {
                            model: d.sessions || []
                            RowLayout {
                                id: ses
                                required property var modelData
                                Layout.fillWidth: true; spacing: Theme.s2
                                Rectangle { width: 8; height: 8; radius: 4; color: ses.modelData.active ? Theme.c.positive : Theme.c.textSecondary }
                                ColumnLayout {
                                    Layout.fillWidth: true; spacing: 0
                                    Text { text: ses.modelData.user + (ses.modelData.uid === d.me ? " (you)" : ""); color: Theme.c.text; font.family: Theme.fontFamily }
                                    Label2 { text: [ses.modelData.remote ? "remote " + ses.modelData.where : ses.modelData.where, ses.modelData.type, ses.modelData.active ? "active" : ses.modelData.state].filter(x => x).join(" · ") }
                                }
                                NxButton {
                                    text: "Sign out"; variant: "danger"
                                    enabled: (ses.modelData.uid === d.me || App.canAdmin) && !page.busy
                                    onClicked: confirm.ask("Sign out " + ses.modelData.user, "Open apps in that session close without saving.", [], "Sign out", true, () => controller.signOut(ses.modelData.id, ses.modelData.uid))
                                }
                            }
                        }
                    }
                    Panel {
                        visible: page.installed && page.admin
                        RowLayout {
                            Layout.fillWidth: true
                            Title { text: "Services"; Layout.fillWidth: true }
                            NxButton { text: "Logs"; enabled: (d.services || []).length > 0; onClicked: logsDialog.show((d.services || [])[0].unit) }
                        }
                        Repeater {
                            model: d.services || []
                            RowLayout {
                                id: svcRow
                                required property var modelData
                                Layout.fillWidth: true; spacing: Theme.s2
                                Rectangle { width: 8; height: 8; radius: 4; color: page.tone(svcRow.modelData.active) }
                                Text { text: svcRow.modelData.unit.replace(".service", ""); color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true }
                                Label2 { text: svcRow.modelData.status || (svcRow.modelData.active === "active" ? "running" : svcRow.modelData.active === "inactive" ? "stopped" : svcRow.modelData.active) }
                                NxIconButton {
                                    iconName: "more"; tip: "Start, stop, restart, logs"
                                    enabled: App.canAdmin && !page.busy
                                    onClicked: svcMenu.popup()
                                    Menu {
                                        id: svcMenu
                                        MenuItem { text: svcRow.modelData.active === "active" ? "Restart" : "Start"; onTriggered: controller.controlService(svcRow.modelData.unit, svcRow.modelData.active === "active" ? "restart" : "start") }
                                        MenuItem {
                                            text: "Stop"; enabled: svcRow.modelData.active === "active"
                                            onTriggered: confirm.ask("Stop " + svcRow.modelData.unit, "Methods that need it stop working until it starts again. The password keeps working.", [], "Stop", true, () => controller.controlService(svcRow.modelData.unit, "stop"))
                                        }
                                        MenuItem { text: "Logs"; onTriggered: logsDialog.show(svcRow.modelData.unit) }
                                    }
                                }
                            }
                        }
                    }
                    Panel {
                        visible: page.installed && page.admin
                        Title { text: "Recovery" }
                        Label2 {
                            Layout.fillWidth: true
                            text: "The password always works on the sign-in and lock screens. " + (d.pam && (d.pam.sddm || d.pam["kde-fingerprint"]) ? "NexusOS methods are on for " + [d.pam.sddm ? "sign-in" : "", d.pam["kde-fingerprint"] ? "the lock screen" : ""].filter(x => x).join(" and ") + "." : "The sign-in and lock screens are password only.")
                        }
                        Flow {
                            Layout.fillWidth: true; spacing: Theme.s2
                            NxButton { objectName: "signInCheck"; text: "Sign-in check"; enabled: App.canAdmin && !page.busy; onClicked: { controller.signInCheck(); checkDialog.open() } }
                            NxButton {
                                visible: !!(d.pam && (d.pam.sddm || d.pam["kde-fingerprint"]))
                                text: "Password only"; enabled: App.canAdmin && !page.busy
                                onClicked: confirm.ask("Password only", "Takes the NexusOS lines out of the sign-in and lock-screen PAM files for every account. Paired phones and face data stay.", [], "Password only", true, () => controller.setPam(false))
                            }
                            NxButton {
                                visible: !(d.pam && (d.pam.sddm || d.pam["kde-fingerprint"]))
                                text: "Use on sign-in screens"; enabled: App.canAdmin && !page.busy
                                onClicked: controller.setPam(true)
                            }
                            NxButton { text: "Restore PAM files…"; variant: "danger"; enabled: App.canAdmin && !page.busy; onClicked: { controller.loadBackups(); restoreDialog.open() } }
                        }
                    }
                }

                // ------------------------------------------------ right column
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    Layout.fillWidth: true
                    spacing: Theme.s4
                    GridLayout {
                        Layout.fillWidth: true
                        visible: page.installed
                        columns: width > 760 && !page.admin ? 2 : 1
                        columnSpacing: Theme.s4; rowSpacing: Theme.s4

                        Method {
                            iconName: "face"; iconColor: Theme.c.warning; switchName: "faceSwitch"
                            title: "Face unlock"
                            visible: page.installed && !page.admin
                            detail: enr.face_samples ? [(page.camera ? page.camera.name : pol.camera || "camera"), page.camera ? (page.camera.ir ? "IR" : "RGB") : "", enr.face_samples + " samples", "match " + Number(pol.face_threshold || 0.42).toFixed(2)].filter(x => x).join(" · ") : "Not set up yet"
                            on: !!pol.face
                            canTurnOn: (enr.face_samples || 0) > 0
                            onToggled: v => controller.setMethod("face", v)
                            Flow {
                                Layout.fillWidth: true; spacing: Theme.s2
                                NxButton { objectName: "faceSetup"; text: enr.face_samples ? "Add sample" : "Set up"; iconName: "plus"; variant: enr.face_samples ? "secondary" : "primary"; enabled: !page.busy; onClicked: faceWizard.start(enr.face_samples ? 1 : 0) }
                                NxButton { visible: !!enr.face_samples; text: "Test"; enabled: !page.busy; onClicked: faceWizard.start(5) }
                                NxButton { visible: !!enr.face_samples; text: "Camera…"; enabled: !page.busy; onClicked: faceWizard.start(1) }
                                NxButton {
                                    visible: !!enr.face_samples; text: "Remove"; variant: "danger"; enabled: !page.busy
                                    onClicked: confirm.ask("Remove face data", "Deletes the face samples of " + (st.user || "") + " and turns face unlock off.", [], "Remove", true, () => controller.removeFace())
                                }
                            }
                            RowLayout {
                                visible: !!enr.face_samples && !(page.camera && page.camera.ir)
                                spacing: Theme.s2
                                NxIcon { name: "alert"; size: 14; color: Theme.c.warning }
                                Label2 { text: "RGB camera: a photo could fool it. Not used for admin prompts."; color: Theme.c.warning; Layout.fillWidth: true }
                            }
                        }
                        Method {
                            iconName: "phone"; iconColor: "#5AA9E6"; switchName: "phoneSwitch"
                            title: "Phone Key"
                            visible: page.installed && !page.admin
                            detail: "Approve on your phone with fingerprint or PIN"
                            on: !!pol.phone_key
                            onToggled: v => controller.setMethod("phone_key", v)
                            RowLayout {
                                spacing: Theme.s3
                                NxButton { objectName: "addPhone"; text: "Add phone"; iconName: "plus"; variant: "primary"; enabled: page.self && !page.busy; onClicked: phoneWizard.start() }
                                Label2 { text: enr.phones ? enr.phones + (enr.phones === 1 ? " phone" : " phones") + " paired to " + (st.user || "") + " only" : (page.self ? "" : "Only " + (st.user || "the owner") + " can pair a phone"); Layout.fillWidth: true }
                            }
                        }
                        Method {
                            iconName: "bluetooth"; iconColor: "#A38BF5"; switchName: "proximitySwitch"
                            title: "Bluetooth proximity"
                            visible: page.installed && !page.admin
                            detail: "Wakes the screen when your phone is near. Never unlocks."
                            on: !!pol.proximity
                            canTurnOn: (enr.proximity_phones || 0) > 0
                            onToggled: v => controller.setMethod("proximity", v)
                            Repeater {
                                model: page.activeDevices.filter(x => x.proximity)
                                RowLayout {
                                    required property var modelData
                                    spacing: Theme.s2
                                    Rectangle { width: 8; height: 8; radius: 4; color: modelData.near ? Theme.c.positive : Theme.c.textSecondary }
                                    Label2 { text: modelData.name + (modelData.near ? " nearby · " + modelData.rssi + " dBm · rotating ID verified" : " not in range") }
                                }
                            }
                            Label2 { visible: (enr.proximity_phones || 0) === 0; text: "Needs a paired phone with Bluetooth sharing on." }
                        }
                        Method {
                            objectName: "phoneCamera"
                            Layout.fillHeight: false
                            iconName: "camera"; iconColor: "#E6A35A"; switchName: "cameraSwitch"
                            title: "Phone camera"
                            visible: page.installed && page.admin
                            detail: "A paired phone as the webcam for every app on this computer. Never used for face unlock."
                            readonly property var cam: d.camera || null
                            on: !!cam && !!cam.available
                            canTurnOn: App.canAdmin && page.activeDevices.length > 0
                            onToggled: v => controller.setPhoneCamera(v)
                            Label2 {
                                Layout.fillWidth: true
                                text: !parent.cam ? "Needs nexus-auth 2.0 or later."
                                    : parent.cam.streaming ? "● Streaming from " + parent.cam.streaming.name + " (" + parent.cam.streaming.user + ")"
                                    : parent.cam.available ? "On · open Nexus Phone Key on the phone and tap Use as camera"
                                    : page.activeDevices.length === 0 ? "Needs a paired phone." : "Off for all users"
                                color: parent.cam && parent.cam.streaming ? Theme.c.positive : Theme.c.textSecondary
                            }
                        }
                        Method {
                            iconName: "send"; iconColor: Theme.c.accent; switchName: "remoteSwitch"
                            title: "Remote unlock"
                            visible: page.installed && !page.admin
                            detail: "Tap Unlock in Nexus Phone Key. Each request is a fresh signed challenge."
                            on: !!pol.remote_unlock
                            canTurnOn: (enr.phones || 0) > 0
                            onToggled: v => controller.setMethod("remote_unlock", v)
                        }
                        Method {
                            iconName: "fingerprint"; iconColor: Theme.c.positive; switchName: "fingerprintSwitch"
                            visible: !page.admin
                            title: "Fingerprint"
                            detail: !page.signin.fingerprint_available ? "Needs fprintd and libpam-fprintd" : page.self ? (page.fp.reader ? ((page.fp.fingers || []).length ? page.fp.fingers.length + " enrolled" : "Reader found · no fingers yet") : "No fingerprint reader found") : "Sign-in, lock screen and administrator prompts"
                            on: !!page.signin.fingerprint
                            canTurnOn: !!page.signin.fingerprint_available && App.canAdmin
                            onToggled: v => controller.setSignInMethod("fingerprint", v)
                            Flow {
                                visible: page.self && !!page.fp.reader
                                Layout.fillWidth: true; spacing: Theme.s2
                                NxButton { objectName: "addFinger"; text: "Add finger"; iconName: "plus"; variant: (page.fp.fingers || []).length ? "secondary" : "primary"; enabled: !page.busy; onClicked: fingerDialog.show() }
                                Repeater {
                                    model: page.fp.fingers || []
                                    NxButton {
                                        required property var modelData
                                        text: modelData.replace(/-/g, " ").replace(" finger", "") + "  ✕"
                                        enabled: !page.busy
                                        onClicked: confirm.ask("Remove fingerprint", "Removes " + modelData.replace(/-/g, " ") + ".", [], "Remove", true, () => controller.removeFinger(modelData))
                                    }
                                }
                            }
                            Label2 { visible: !page.self; text: "Each person enrols their own fingers when signed in." }
                        }
                        Method {
                            iconName: "usb"; iconColor: "#E6A35A"; switchName: "securityKeySwitch"
                            visible: !page.admin
                            title: "Security key"
                            detail: !page.signin.security_key_available ? "Needs libpam-u2f and pamu2fcfg" : "FIDO2 key with PIN or touch. Accounts without a key keep using the password."
                            on: !!page.signin.security_key
                            canTurnOn: !!page.signin.security_key_available && App.canAdmin
                            onToggled: v => controller.setSignInMethod("security_key", v)
                            Flow {
                                visible: page.self && !!page.signin.security_key_available
                                Layout.fillWidth: true; spacing: Theme.s2
                                NxButton {
                                    objectName: "addKey"; text: "Add key"; iconName: "plus"; variant: (d.keys || []).length ? "secondary" : "primary"; enabled: !page.busy
                                    onClicked: confirm.ask("Add a security key", "Plug in the key and press OK, then touch it (and enter its PIN) when it blinks. You have 30 seconds.", [], "OK", false, () => controller.addSecurityKey())
                                }
                                Repeater {
                                    model: d.keys || []
                                    NxButton {
                                        required property var modelData
                                        text: "Key " + modelData.id + "  ✕"; enabled: !page.busy
                                        onClicked: confirm.ask("Remove security key", "Key " + modelData.id + " can no longer sign in to " + (page.user.name || "") + ".", [], "Remove", true, () => controller.removeSecurityKey(modelData.index))
                                    }
                                }
                            }
                        }
                    }

                    Panel {
                        objectName: "authInstall"
                        visible: !page.installed
                        RowLayout {
                            spacing: Theme.s3
                            Layout.fillWidth: true
                            NxIcon { name: "phone"; size: 22; color: Theme.c.accent }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 2
                                Text { text: "Link a phone · Face unlock"; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                Label2 { Layout.fillWidth: true; text: "Phone Key, Bluetooth proximity, remote unlock, phone camera and face unlock. Not installed on this computer." }
                            }
                            NxButton {
                                objectName: "installAuth"
                                text: "Install"; iconName: "update"; variant: "primary"
                                enabled: App.canAdmin && !page.busy
                                onClicked: confirm.ask("Install phone linking and face unlock",
                                    "Installs the nexus-auth package. The password stays the way to sign in; each method is turned on separately afterwards.",
                                    ["apt install nexus-auth"], "Install", false, () => controller.installAuth())
                            }
                        }
                    }

                    Panel {
                        objectName: "rulesPanel"
                        visible: page.admin
                        Title { text: "Password rules and sign-in" }
                        GridLayout {
                            Layout.fillWidth: true; columns: width > 640 ? 4 : 2; columnSpacing: Theme.s4; rowSpacing: Theme.s2
                            enabled: App.canAdmin && !page.busy
                            Label2 { text: "Minimum length" }
                            SpinBox { id: minLen; from: 6; to: 64; value: page.signin.min_length || 8; editable: true }
                            Label2 { text: "Character types" }
                            SpinBox { id: minClasses; from: 0; to: 4; value: page.signin.min_classes === undefined ? 1 : page.signin.min_classes }
                            Label2 { text: "Lock after failures" }
                            SpinBox { id: lockAttempts; from: 0; to: 20; value: page.signin.lockout_attempts || 0; textFromValue: v => v === 0 ? "Never" : String(v) }
                            Label2 { text: "Lock for (minutes)" }
                            SpinBox { id: lockMinutes; from: 1; to: 1440; value: page.signin.lockout_minutes || 10; enabled: lockAttempts.value > 0; editable: true }
                        }
                        RowLayout {
                            Layout.fillWidth: true; spacing: Theme.s3
                            Label2 { Layout.fillWidth: true; text: "Types: lowercase, uppercase, digits, symbols. Lockout applies to sign-in, sudo and the lock screen." + (page.signin.rules_available === false ? " Needs libpam-pwquality." : "") }
                            NxButton {
                                objectName: "saveRules"; text: "Save"; variant: "primary"; enabled: App.canAdmin && !page.busy
                                onClicked: controller.savePolicy(minLen.value, minClasses.value, lockAttempts.value, lockMinutes.value)
                            }
                        }
                        Rectangle { Layout.fillWidth: true; height: 1; color: Theme.c.border }
                        RowLayout {
                            Layout.fillWidth: true; spacing: Theme.s3
                            Text { text: "Automatic sign-in"; color: Theme.c.text; font.family: Theme.fontFamily; Layout.fillWidth: true }
                            ComboBox {
                                objectName: "autologin"
                                enabled: App.canAdmin && !page.busy
                                model: ["Off"].concat((d.users || []).map(u => u.full_name || u.name))
                                currentIndex: d.autologin ? 1 + (d.users || []).findIndex(u => u.name === d.autologin) : 0
                                onActivated: i => controller.setAutologin(i === 0 ? "" : d.users[i - 1].name)
                            }
                        }
                        Label2 { visible: !!d.autologin; text: "Anyone who turns on this computer gets " + d.autologin + "'s desktop. The lock screen still asks for the password."; color: Theme.c.warning; Layout.fillWidth: true }
                    }

                    Panel {
                        visible: page.installed && !page.admin
                        Title { text: "Authorized devices" }
                        Label2 { visible: page.devices.length === 0; text: "No phones paired." }
                        Repeater {
                            model: page.devices
                            Rectangle {
                                id: dev
                                required property var modelData
                                Layout.fillWidth: true; implicitHeight: 58; radius: Theme.radiusSmall
                                color: "transparent"; border.color: Theme.c.border
                                opacity: dev.modelData.active ? 1 : 0.6
                                RowLayout {
                                    anchors.fill: parent; anchors.leftMargin: Theme.s3; anchors.rightMargin: Theme.s3; spacing: Theme.s3
                                    NxIcon { name: "phone"; size: 18 }
                                    ColumnLayout {
                                        Layout.fillWidth: true; spacing: 1
                                        Text { text: dev.modelData.name; color: Theme.c.text; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                                        Label2 { text: [dev.modelData.platform, "key " + dev.modelData.key, "paired " + page.day(dev.modelData.paired_at)].filter(x => x).join(" · ") }
                                    }
                                    Text { text: dev.modelData.user; color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 90 }
                                    Text { text: page.ago(dev.modelData.last_used); color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 90 }
                                    Pill { label: dev.modelData.active ? "Active" : "Revoked"; c: dev.modelData.active ? Theme.c.positive : Theme.c.negative }
                                    NxButton {
                                        visible: dev.modelData.active; text: "Rename"; enabled: !page.busy
                                        onClicked: renameDialog.show(dev.modelData.id, dev.modelData.name)
                                    }
                                    NxButton {
                                        visible: dev.modelData.active; text: "Revoke"; variant: "danger"; enabled: !page.busy
                                        onClicked: confirm.ask("Revoke " + dev.modelData.name, "The phone can no longer approve sign-ins or unlock this computer. This takes effect immediately; open requests are cancelled.", [], "Revoke", true, () => controller.revoke(dev.modelData.id, dev.modelData.name))
                                    }
                                }
                            }
                        }
                    }

                    Panel {
                        visible: page.installed
                        RowLayout {
                            Layout.fillWidth: true
                            Title { text: "Sign-in history"; Layout.fillWidth: true }
                            Label2 { text: "passwords, keys and face data are never logged" }
                        }
                        Label2 { visible: (d.history || []).length === 0; text: "Nothing yet." }
                        Repeater {
                            model: d.history || []
                            RowLayout {
                                required property var modelData
                                Layout.fillWidth: true; spacing: Theme.s3
                                Text { text: page.when(modelData.ts); color: Theme.c.textSecondary; font.family: Theme.fontFamily; Layout.preferredWidth: 110 }
                                Text { text: page.serviceNames[modelData.service] || (modelData.service ? modelData.service : "—"); color: Theme.c.text; font.family: Theme.fontFamily; Layout.preferredWidth: 100 }
                                Text { text: (page.methodNames[modelData.method] || modelData.method) + (modelData.device ? " · " + modelData.device : ""); color: Theme.c.text; font.family: Theme.fontFamily; Layout.preferredWidth: 220; elide: Text.ElideRight }
                                Pill {
                                    label: ({ allowed: "Allowed", denied: "Denied", error: "Error", unavailable: "Skipped", changed: "Changed", info: "Info", revoked: "Revoked", paired: "Paired" })[modelData.result] || modelData.result
                                    c: page.tone(modelData.result)
                                }
                                Label2 { text: modelData.reason || ""; Layout.fillWidth: true; elide: Text.ElideRight; wrapMode: Text.NoWrap }
                            }
                        }
                    }
                }
            }
        }
    }

    Timer { interval: 5000; repeat: true; running: page.visible && !phoneWizard.visible && !faceWizard.visible && !addUserDialog.visible && !editDialog.visible && !passwordDialog.visible && !fingerDialog.visible; onTriggered: if (!page.busy) controller.refresh() }

    // ================================================================ wizards
    component Wizard: Dialog {
        id: wz
        property string heading
        property string sub
        property var steps: []
        property int step: 0
        default property alias pages: stack.data
        property alias footer2: buttons.data
        parent: Overlay.overlay
        modal: true
        anchors.centerIn: parent
        width: Math.min((parent ? parent.width : 1100) - 48, 1000)
        height: Math.min((parent ? parent.height : 760) - 48, 600)
        padding: 0
        closePolicy: Popup.CloseOnEscape
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius + 4; border.color: Theme.c.border }
        RowLayout {
            anchors.fill: parent; spacing: 0
            Rectangle {
                Layout.fillHeight: true; Layout.preferredWidth: 250; color: Theme.c.backgroundSecondary; radius: Theme.radius + 4
                ColumnLayout {
                    anchors.fill: parent; anchors.margins: Theme.s5; spacing: Theme.s3
                    Title { text: wz.heading; font.pixelSize: Theme.fontTitle }
                    Label2 { text: wz.sub; Layout.bottomMargin: Theme.s3 }
                    Repeater {
                        model: wz.steps
                        RowLayout {
                            required property var modelData
                            required property int index
                            spacing: Theme.s3
                            Rectangle {
                                width: 26; height: 26; radius: 13
                                color: index < wz.step ? Qt.rgba(Theme.c.positive.r, Theme.c.positive.g, Theme.c.positive.b, 0.2) : index === wz.step ? Theme.c.accent : Theme.c.surface
                                NxIcon { anchors.centerIn: parent; visible: index < wz.step; name: "check"; size: 14; color: Theme.c.positive }
                                Text { anchors.centerIn: parent; visible: index >= wz.step; text: index + 1; color: index === wz.step ? Theme.c.textOnAccent : Theme.c.textSecondary; font.family: Theme.fontFamily; font.weight: Font.DemiBold }
                            }
                            Text { text: modelData; color: index === wz.step ? Theme.c.accent : Theme.c.text; font.family: Theme.fontFamily; font.weight: index === wz.step ? Font.DemiBold : Font.Normal }
                        }
                    }
                    Item { Layout.fillHeight: true }
                }
            }
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.margins: Theme.s5; spacing: Theme.s3
                StackLayout { id: stack; currentIndex: wz.step; Layout.fillWidth: true; Layout.fillHeight: true }
                RowLayout { id: buttons; Layout.alignment: Qt.AlignRight; spacing: Theme.s2 }
            }
        }
    }
    component StepPage: ColumnLayout {
        property string heading
        property string text
        spacing: Theme.s3
        Text { text: parent.heading; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle + 2; font.weight: Font.DemiBold }
        Label2 { visible: parent.text !== ""; text: parent.text; Layout.fillWidth: true; font.pixelSize: Theme.fontBody }
    }
    component Check: RowLayout {
        property string text
        property bool ok: true
        spacing: Theme.s2
        NxIcon { name: parent.ok ? "check" : "history"; size: 16; color: parent.ok ? Theme.c.positive : Theme.c.textSecondary }
        Text { text: parent.text; color: Theme.c.text; font.family: Theme.fontFamily; wrapMode: Text.WordWrap; Layout.fillWidth: true }
    }

    // ---------------------------------------------------------------- Add phone (7 steps)
    Wizard {
        id: phoneWizard
        objectName: "phoneWizard"
        readonly property var p: d.pairing || ({})
        property real now: Date.now() / 1000
        property string newName: ""
        heading: "Add phone"
        sub: "for " + (st.user || "")
        steps: ["Get the app", "Scan", "Name", "Confirm code", "Approve", "Options", "Done"]
        function start() { step = 0; newName = ""; controller.cancelPairing(); open() }
        onClosed: if (p.state !== "paired") controller.cancelPairing()
        Timer { interval: 1000; repeat: true; running: phoneWizard.visible && phoneWizard.step >= 1 && phoneWizard.step <= 4; onTriggered: { phoneWizard.now = Date.now() / 1000; controller.pollPairing() } }
        // move forward on its own as the phone gets through pairing
        Connections {
            target: phoneWizard
            function onPChanged() {
                const s = phoneWizard.p.state
                if (s === "confirm" && phoneWizard.step < 2) { phoneWizard.newName = phoneWizard.p.device_name || ""; phoneWizard.step = 2 }
                if (s === "paired" && phoneWizard.step < 5) phoneWizard.step = 5
            }
        }

        StepPage {
            heading: "Install Nexus Phone Key"
            text: "Install the Nexus Phone Key app on your Android phone, open it and tap Pair with a computer. Your phone and this computer need to be on the same network."
            Check { text: "The phone keeps its private keys in its secure keystore; they never leave it" }
            Check { text: "Each sign-in asks for your fingerprint or PIN on the phone" }
            Check { text: "Pairs to " + (st.user || "") + " only; other accounts can't use it" }
            Label2 { visible: !App.canAdmin && !(d.services || []).some(s => s.unit === "nexus-phone-key.service" && s.active === "active"); text: "An administrator needs to start the Phone Key service first."; color: Theme.c.warning }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Scan with Nexus Phone Key"
            text: phoneWizard.p.id ? "The code holds this computer's certificate fingerprint and a one-time pairing secret. It expires in " + Math.max(0, Math.floor((phoneWizard.p.expires - phoneWizard.now) / 60)) + ":" + ("0" + Math.max(0, Math.floor((phoneWizard.p.expires - phoneWizard.now) % 60))).slice(-2) + "." : "Starting Phone Key…"
            RowLayout {
                spacing: Theme.s5
                Rectangle {
                    width: 300; height: 300; radius: Theme.radius; color: "white"
                    Canvas {
                        id: qr
                        objectName: "pairingQr"
                        anchors.fill: parent; anchors.margins: 16
                        readonly property var rows: d.qr || []
                        onRowsChanged: requestPaint()
                        onPaint: {
                            const ctx = getContext("2d"); ctx.reset()
                            ctx.fillStyle = "white"; ctx.fillRect(0, 0, width, height)
                            const n = rows.length; if (!n) return
                            const cell = Math.floor(width / n), off = Math.floor((width - cell * n) / 2)
                            ctx.fillStyle = "black"
                            for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (rows[y][x] === "1") ctx.fillRect(off + x * cell, off + y * cell, cell, cell)
                        }
                    }
                    NxLoading { anchors.centerIn: parent; visible: (d.qr || []).length === 0 }
                }
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop; Layout.fillWidth: true; spacing: Theme.s3
                    Check { text: "Pairs to " + (st.user || "") + " only" }
                    Check { text: "The private key stays in the phone's keystore" }
                    Check { text: "TLS with a pinned certificate" }
                    Check { ok: false; text: phoneWizard.p.state === "expired" ? "The code expired" : phoneWizard.p.state === "failed" ? "Pairing failed: " + (phoneWizard.p.error || "") : "Waiting for the phone…" }
                    Label2 { visible: !!phoneWizard.p.firewall; text: "Firewall: " + (phoneWizard.p.firewall || ""); color: Theme.c.warning; Layout.fillWidth: true }
                    Label2 { text: "PC: " + (st.pc_name || "") + (phoneWizard.p.pc_id ? " · SHA-256 " + phoneWizard.p.pc_id.slice(0, 11).toUpperCase().match(/.{1,2}/g).join(":") + "…" : ""); Layout.fillWidth: true }
                    NxButton { visible: phoneWizard.p.state === "expired" || phoneWizard.p.state === "failed"; text: "New code"; onClicked: controller.startPairing() }
                    NxButton { visible: phoneWizard.p.state === "waiting"; text: "Copy code"; onClicked: controller.copyPairingCode() }
                }
            }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Name this phone"
            text: "The name shows in the device list and the sign-in history."
            NxTextField { objectName: "phoneName"; Layout.preferredWidth: 360; text: phoneWizard.newName; onTextEdited: phoneWizard.newName = text }
            Label2 { text: phoneWizard.p.platform ? "Reported by the phone: " + phoneWizard.p.device_name + " · " + phoneWizard.p.platform : "" }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Confirm the code"
            text: "Check that the phone shows the same code. If it doesn't, cancel: someone else may be trying to pair."
            Text { objectName: "pairingCode"; text: (phoneWizard.p.code || "").replace(/(\d{3})(\d{3})/, "$1 $2"); color: Theme.c.text; font.family: Theme.monoFamily || Theme.fontFamily; font.pixelSize: 48; font.weight: Font.Bold; font.letterSpacing: 6 }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Approve"
            text: "Registering the phone's public keys to " + (st.user || "") + ". Your password may be asked."
            NxLoading { visible: phoneWizard.p.state !== "paired" }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Options"
            text: "You can change these later on the Security & Authentication page."
            NxFormRow { label: "Approve sign-ins with this phone"; Switch { checked: !!pol.phone_key; enabled: !page.busy; onToggled: controller.setMethod("phone_key", checked) } }
            NxFormRow { label: "Wake the screen when it's near"; Switch { checked: !!pol.proximity; enabled: !page.busy && (enr.proximity_phones || 0) > 0; onToggled: controller.setMethod("proximity", checked) } }
            NxFormRow { label: "Allow remote unlock"; Switch { checked: !!pol.remote_unlock; enabled: !page.busy; onToggled: controller.setMethod("remote_unlock", checked) } }
            Label2 { visible: (enr.proximity_phones || 0) === 0; text: "Bluetooth proximity needs Bluetooth sharing turned on in the app." }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Done"
            text: (phoneWizard.newName || phoneWizard.p.device_name || "The phone") + " is paired to " + (st.user || "") + ". Lock the screen (Meta+L) and approve on the phone to try it."
            Check { text: "Revoke it any time from Authorized devices; it stops working immediately" }
            Check { text: "Your password keeps working" }
            Item { Layout.fillHeight: true }
        }

        footer2: [
            NxButton { text: phoneWizard.step === 6 ? "Close" : "Cancel"; onClicked: phoneWizard.close() },
            NxButton { visible: phoneWizard.step === 3; text: "Codes don't match"; variant: "danger"; onClicked: { controller.confirmPairing(false); phoneWizard.close() } },
            NxButton {
                objectName: "phoneNext"
                visible: phoneWizard.step !== 6 && phoneWizard.step !== 1 && phoneWizard.step !== 4
                variant: "primary"
                enabled: !page.busy && (phoneWizard.step !== 2 || phoneWizard.newName.trim() !== "")
                text: phoneWizard.step === 3 ? "Codes match" : phoneWizard.step === 0 ? "Show code" : "Next"
                onClicked: {
                    if (phoneWizard.step === 0) { controller.startPairing(); phoneWizard.step = 1 }
                    else if (phoneWizard.step === 2) phoneWizard.step = 3
                    else if (phoneWizard.step === 3) { controller.confirmPairing(true); phoneWizard.step = 4 }
                    else if (phoneWizard.step === 5) {
                        const id = phoneWizard.p.device_id
                        if (id && phoneWizard.newName.trim() && phoneWizard.newName !== phoneWizard.p.device_name) controller.rename(id, phoneWizard.newName)
                        phoneWizard.step = 6
                    }
                }
            }
        ]
    }

    // ---------------------------------------------------------------- Face enrolment (7 steps)
    Wizard {
        id: faceWizard
        objectName: "faceWizard"
        property string cam: ""
        readonly property var pv: d.preview || ({})
        readonly property var models: d.models || ({})
        readonly property bool modelsReady: !!models.ready
        readonly property var test: d.face_test || ({})
        heading: "Face unlock"
        sub: "for " + (st.user || "")
        steps: ["Before you start", "Camera", "Face models", "Position", "Capture", "Test", "Done"]
        function start(at) { step = at; cam = pol.camera || ""; controller.openFace(); open() }
        onCamChanged: if (cam) controller.preview(cam)
        Timer { interval: 1200; repeat: true; running: faceWizard.visible && faceWizard.cam !== "" && (faceWizard.step === 1 || faceWizard.step === 3) && !page.busy; onTriggered: controller.preview(faceWizard.cam) }

        component Preview: Rectangle {
            width: 400; height: 300; radius: Theme.radius; color: "black"; clip: true
            Image {
                id: img
                anchors.fill: parent; fillMode: Image.PreserveAspectFit; cache: false
                source: faceWizard.pv.jpeg ? "data:image/jpeg;base64," + faceWizard.pv.jpeg : ""
            }
            Repeater {
                model: faceWizard.pv.faces || []
                Rectangle {
                    required property var modelData
                    readonly property real pw: img.paintedWidth
                    readonly property real ph: img.paintedHeight
                    x: (img.width - pw) / 2 + modelData[0] * pw; y: (img.height - ph) / 2 + modelData[1] * ph
                    width: modelData[2] * pw; height: modelData[3] * ph
                    color: "transparent"; border.width: 2; border.color: faceWizard.pv.ready ? Theme.c.positive : Theme.c.warning; radius: 6
                }
            }
            Label2 { anchors.centerIn: parent; visible: !faceWizard.pv.jpeg; text: faceWizard.pv.error || (faceWizard.cam ? "Starting the camera…" : "Choose a camera"); color: "white" }
        }

        StepPage {
            heading: "Before you start"
            text: "Face unlock compares your face with a few saved samples. Only numbers describing your face are kept, encrypted on this computer. Pictures and video are never saved."
            RowLayout {
                spacing: Theme.s2
                NxIcon { name: "alert"; size: 16; color: Theme.c.warning }
                Label2 { Layout.fillWidth: true; color: Theme.c.warning; font.pixelSize: Theme.fontBody; text: "An ordinary (RGB) webcam can be fooled by a photo of you. Face unlock is never used for administrator prompts, and your password always works." }
            }
            Check { text: "Each account enrols its own face; one face can't unlock another account" }
            Check { text: "If the camera is missing or busy, the password field is right there" }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Choose a camera"
            text: (d.cameras || []).length === 0 ? "No camera found." : "The picture shows what the camera sees; a box marks a face it found."
            RowLayout {
                spacing: Theme.s4
                Preview {}
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop; spacing: Theme.s2
                    Repeater {
                        model: d.cameras || []
                        RadioButton {
                            required property var modelData
                            text: modelData.name + " (" + modelData.id + ")" + (modelData.ir ? " · infrared" : "")
                            checked: faceWizard.cam === modelData.id
                            onClicked: faceWizard.cam = modelData.id
                            contentItem: Text { leftPadding: 28; text: parent.text; color: Theme.c.text; font.family: Theme.fontFamily; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                    Label2 { text: faceWizard.pv.jpeg ? ((faceWizard.pv.faces || []).length ? "Face detected" : "No face detected") : "" }
                }
            }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Face models"
            text: faceWizard.modelsReady ? "The face detection and recognition models are installed and verified." : "Face unlock uses two open models from the OpenCV model zoo (about 39 MB). They are downloaded once and checked against fixed SHA-256 checksums."
            Check { visible: faceWizard.modelsReady; text: "YuNet face detector and SFace recognizer ready" }
            NxButton { visible: !faceWizard.modelsReady; text: "Download and verify"; variant: "primary"; enabled: !page.busy; onClicked: controller.downloadModels() }
            NxLoading { visible: page.busy && !faceWizard.modelsReady }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Position your face"
            text: "Look at the camera in good light, about an arm's length away, with no one else in view."
            RowLayout {
                spacing: Theme.s4
                Preview {}
                ColumnLayout {
                    Layout.alignment: Qt.AlignTop
                    Check { ok: !!faceWizard.pv.ready; text: faceWizard.pv.ready ? "Ready" : (faceWizard.pv.reason || "Waiting for the camera…") }
                }
            }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Capture"
            text: "Keep looking at the camera. Capturing takes a few seconds and saves up to three samples. Add more later from different angles or lighting."
            Text { text: (enr.face_samples || 0) + " samples saved"; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle }
            RowLayout {
                spacing: Theme.s2
                NxButton { objectName: "faceCapture"; text: (enr.face_samples || 0) ? "Add samples" : "Capture"; variant: "primary"; enabled: !page.busy && faceWizard.modelsReady && faceWizard.cam !== ""; onClicked: controller.enrollFace(faceWizard.cam, false) }
                NxButton { visible: (enr.face_samples || 0) > 0; text: "Start over"; enabled: !page.busy; onClicked: controller.enrollFace(faceWizard.cam, true) }
                NxLoading { visible: page.busy }
            }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Test"
            text: "Look at the camera and press Test. Nothing unlocks; this only checks the match."
            RowLayout {
                spacing: Theme.s3
                NxButton { objectName: "faceTest"; text: "Test"; variant: "primary"; enabled: !page.busy && (enr.face_samples || 0) > 0; onClicked: controller.testFace(faceWizard.cam) }
                Pill {
                    visible: faceWizard.test.match !== undefined || !!faceWizard.test.error
                    label: faceWizard.test.error ? faceWizard.test.error : faceWizard.test.match ? "Match · " + Number(faceWizard.test.score || 0).toFixed(2) : "No match" + (faceWizard.test.score !== undefined ? " · " + Number(faceWizard.test.score).toFixed(2) : "")
                    c: faceWizard.test.match ? Theme.c.positive : Theme.c.negative
                }
            }
            NxFormRow {
                label: "Match level"
                RowLayout {
                    Slider { id: thr; from: 0.30; to: 0.70; stepSize: 0.01; value: pol.face_threshold || 0.42; onPressedChanged: if (!pressed) controller.setFaceThreshold(value) }
                    Label2 { text: thr.value.toFixed(2) + (thr.value >= 0.5 ? " · stricter" : thr.value <= 0.36 ? " · looser" : "") }
                }
            }
            Item { Layout.fillHeight: true }
        }
        StepPage {
            heading: "Done"
            text: (enr.face_samples || 0) + " samples saved for " + (st.user || "") + "."
            NxFormRow { label: "Use face unlock"; Switch { objectName: "faceOn"; checked: !!pol.face; enabled: !page.busy && (enr.face_samples || 0) > 0; onToggled: controller.setMethod("face", checked) } }
            Label2 { text: "Face unlock works on the lock screen and, with the password field left empty, on the sign-in screen." }
            Item { Layout.fillHeight: true }
        }

        footer2: [
            NxButton { text: faceWizard.step === 6 ? "Close" : "Cancel"; onClicked: faceWizard.close() },
            NxButton { visible: faceWizard.step > 0 && faceWizard.step < 6; text: "Back"; onClicked: faceWizard.step -= 1 },
            NxButton {
                objectName: "faceNext"
                visible: faceWizard.step < 6
                variant: "primary"; text: "Next"
                enabled: !page.busy && (faceWizard.step !== 1 || faceWizard.cam !== "") && (faceWizard.step !== 2 || faceWizard.modelsReady) && (faceWizard.step !== 4 || (enr.face_samples || 0) > 0)
                onClicked: faceWizard.step += 1
            }
        ]
    }

    // ---------------------------------------------------------------- small dialogs
    Dialog {
        id: renameDialog
        property string device
        function show(id, name) { device = id; field.text = name; open() }
        parent: Overlay.overlay; modal: true; anchors.centerIn: parent; width: 420; padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius; border.color: Theme.c.border }
        ColumnLayout {
            anchors.fill: parent; spacing: Theme.s3
            Title { text: "Rename phone" }
            NxTextField { id: field; Layout.fillWidth: true }
            RowLayout { Item { Layout.fillWidth: true } NxButton { text: "Cancel"; onClicked: renameDialog.close() } NxButton { text: "Rename"; variant: "primary"; enabled: field.text.trim() !== ""; onClicked: { controller.rename(renameDialog.device, field.text); renameDialog.close() } } }
        }
    }
    Dialog {
        id: logsDialog
        property string unit
        function show(u) { unit = u; controller.loadLogs(u); open() }
        parent: Overlay.overlay; modal: true; anchors.centerIn: parent
        width: Math.min((parent ? parent.width : 900) - 48, 900); height: Math.min((parent ? parent.height : 640) - 48, 600); padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius; border.color: Theme.c.border }
        ColumnLayout {
            anchors.fill: parent; spacing: Theme.s3
            RowLayout {
                Title { text: "Logs"; Layout.fillWidth: true }
                ComboBox { model: (d.services || []).map(s => s.unit); currentIndex: Math.max(0, model.indexOf(logsDialog.unit)); onActivated: i => logsDialog.show(model[i]) }
                NxButton { text: "Close"; onClicked: logsDialog.close() }
            }
            NxLogView { text: d.logs || ""; Layout.fillWidth: true; Layout.fillHeight: true }
        }
    }
    Dialog {
        id: checkDialog
        parent: Overlay.overlay; modal: true; anchors.centerIn: parent; width: 560; padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius; border.color: Theme.c.border }
        ColumnLayout {
            anchors.fill: parent; spacing: Theme.s3
            Title { text: "Sign-in check" }
            NxLoading { visible: page.busy }
            Repeater {
                model: d.check || []
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true; spacing: Theme.s3
                    NxIcon { name: modelData.state === "ok" ? "check" : modelData.state === "failed" ? "cross" : "info"; size: 16; color: page.tone(modelData.state) }
                    Text { text: modelData.label; color: Theme.c.text; font.family: Theme.fontFamily; Layout.preferredWidth: 180 }
                    Label2 { text: modelData.detail; Layout.fillWidth: true }
                }
            }
            RowLayout { Item { Layout.fillWidth: true } NxButton { text: "Close"; onClicked: checkDialog.close() } }
        }
    }
    Dialog {
        id: restoreDialog
        parent: Overlay.overlay; modal: true; anchors.centerIn: parent; width: 620; padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius; border.color: Theme.c.border }
        ColumnLayout {
            anchors.fill: parent; spacing: Theme.s3
            Title { text: "Restore PAM files" }
            Label2 { Layout.fillWidth: true; text: "NexusOS backs up the sign-in and lock-screen PAM files before every change. Restoring puts a backup back (after backing up the current files)." }
            Label2 { visible: (d.backups || []).length === 0 && !page.busy; text: "No backups yet." }
            Repeater {
                model: d.backups || []
                RowLayout {
                    required property var modelData
                    Layout.fillWidth: true; spacing: Theme.s3
                    Text { text: page.when(modelData.created); color: Theme.c.text; font.family: Theme.fontFamily; Layout.preferredWidth: 130 }
                    Label2 { text: modelData.reason + " · " + Object.keys(modelData.files || {}).join(", "); Layout.fillWidth: true }
                    NxButton {
                        text: "Restore"; variant: "danger"; enabled: !page.busy
                        onClicked: confirm.ask("Restore PAM files", "Puts back the files from " + page.when(modelData.created) + ". The current files are backed up first.", [], "Restore", true, () => { controller.restorePam(modelData.id); restoreDialog.close() })
                    }
                }
            }
            RowLayout { Item { Layout.fillWidth: true } NxButton { text: "Close"; onClicked: restoreDialog.close() } }
        }
    }

    // ================================================================ accounts
    component Form: Dialog {
        id: fd
        default property alias body: col.data
        property string heading
        parent: Overlay.overlay; modal: true; anchors.centerIn: parent; width: 480; padding: Theme.s5
        background: Rectangle { color: Theme.c.surface; radius: Theme.radius; border.color: Theme.c.border }
        ColumnLayout { id: col; anchors.fill: parent; spacing: Theme.s3; Title { text: fd.heading; font.pixelSize: Theme.fontTitle } }
    }
    component Field: ColumnLayout {
        property string label
        default property alias input: holder.data
        Layout.fillWidth: true; spacing: 4
        Label2 { text: parent.label }
        Item { id: holder; Layout.fillWidth: true; implicitHeight: childrenRect.height }
    }
    readonly property var usernameRe: /^[a-z_][a-z0-9_-]{0,31}$/

    FileDialog {
        id: avatarFile
        title: "Choose a picture"
        nameFilters: ["Pictures (*.png *.jpg *.jpeg *.webp *.bmp)"]
        onAccepted: controller.setAvatar(selectedFile.toString())
    }

    Form {
        id: addUserDialog
        objectName: "addUserDialog"
        heading: "Add user"
        function show() { newFull.text = ""; newName.text = ""; newPass.text = ""; newPass2.text = ""; newAdmin.checked = false; newMust.checked = false; nameTouched = false; open() }
        property bool nameTouched: false
        readonly property bool nameOk: page.usernameRe.test(newName.text) && !(d.users || []).some(u => u.name === newName.text)
        Field { label: "Full name"; NxTextField { id: newFull; width: parent.width; placeholderText: "Alex Doe"; onTextEdited: if (!addUserDialog.nameTouched) newName.text = text.trim().split(/\s+/)[0].toLowerCase().normalize("NFD").replace(/[^a-z0-9_-]/g, "") } }
        Field { label: "User name"; NxTextField { id: newName; width: parent.width; invalid: text !== "" && !addUserDialog.nameOk; onTextEdited: addUserDialog.nameTouched = true } }
        Label2 { visible: newName.text !== "" && !addUserDialog.nameOk; color: Theme.c.negative; text: (d.users || []).some(u => u.name === newName.text) ? "That name is taken." : "Lowercase letters, digits, - and _; start with a letter." }
        Field { label: "Password"; NxTextField { id: newPass; width: parent.width; echoMode: TextInput.Password } }
        Field { label: "Repeat password"; NxTextField { id: newPass2; width: parent.width; echoMode: TextInput.Password; invalid: text !== "" && text !== newPass.text } }
        Label2 { visible: newPass.text.length > 0 && newPass.text.length < (page.signin.min_length || 8); text: "At least " + (page.signin.min_length || 8) + " characters."; color: Theme.c.warning }
        CheckBox { id: newAdmin; text: "Administrator (can install software and change the system)" }
        CheckBox { id: newMust; text: "Ask for a new password at the first sign-in" }
        RowLayout {
            Item { Layout.fillWidth: true }
            NxButton { text: "Cancel"; onClicked: addUserDialog.close() }
            NxButton {
                objectName: "createUser"; text: "Add"; variant: "primary"
                enabled: addUserDialog.nameOk && newPass.text.length >= (page.signin.min_length || 8) && newPass.text === newPass2.text && !page.busy
                onClicked: { controller.createUser(newName.text, newFull.text.trim(), newAdmin.checked, newPass.text, newMust.checked); newPass.text = ""; newPass2.text = ""; addUserDialog.close() }
            }
        }
    }

    Form {
        id: editDialog
        objectName: "editDialog"
        heading: "Edit " + (page.user.name || "")
        readonly property var info: (d.info && d.info.name === page.user.name) ? d.info : ({})
        function show(details) {
            editFull.text = page.user.full_name || ""
            editAdmin.checked = !!page.user.administrator
            editGroups.chosen = (page.user.groups || []).filter(g => (d.groups_offered || []).includes(g))
            editLocked.checked = !!page.user.locked
            editExpires.text = ""
            if (App.canAdmin && details !== false) controller.loadInfo()
            open()
        }
        Connections {
            target: editDialog
            function onInfoChanged() { if (editDialog.info.name) { editLocked.checked = !!editDialog.info.locked; editExpires.text = page.isoDate(editDialog.info.expires) } }
        }
        Field { label: "Full name"; NxTextField { id: editFull; width: parent.width } }
        ColumnLayout {
            enabled: App.canAdmin
            Layout.fillWidth: true; spacing: Theme.s2
            CheckBox { id: editAdmin; text: "Administrator"; enabled: !page.self }
            Label2 { text: "Groups" }
            Flow {
                id: editGroups
                property var chosen: []
                Layout.fillWidth: true; spacing: Theme.s2
                Repeater {
                    model: d.groups_offered || []
                    CheckBox {
                        required property string modelData
                        text: modelData; checked: editGroups.chosen.includes(modelData)
                        onToggled: editGroups.chosen = checked ? editGroups.chosen.concat([modelData]) : editGroups.chosen.filter(g => g !== modelData)
                    }
                }
            }
            RowLayout {
                spacing: Theme.s3
                CheckBox { id: editLocked; text: "Locked (can't sign in)"; enabled: !page.self }
                Item { Layout.fillWidth: true }
                Label2 { text: "Expires" }
                NxTextField { id: editExpires; Layout.preferredWidth: 130; placeholderText: "never"; enabled: !page.self; invalid: text !== "" && !/^\d{4}-\d{2}-\d{2}$/.test(text) }
            }
            RowLayout {
                visible: (editDialog.info.failures || 0) > 0
                spacing: Theme.s3
                Label2 { text: editDialog.info.failures + " failed sign-ins"; color: Theme.c.warning; Layout.fillWidth: true }
                NxButton { text: "Clear"; enabled: !page.busy; onClicked: controller.resetFailures() }
            }
        }
        Label2 { visible: !App.canAdmin; text: "Only your name can be changed without an administrator."; Layout.fillWidth: true }
        RowLayout {
            NxButton {
                objectName: "deleteUser"; text: "Delete account…"; variant: "danger"
                visible: App.canAdmin && !page.self; enabled: !page.busy
                onClicked: { editDialog.close(); deleteDialog.open() }
            }
            Item { Layout.fillWidth: true }
            NxButton { text: "Cancel"; onClicked: editDialog.close() }
            NxButton {
                objectName: "saveUser"; text: "Save"; variant: "primary"
                enabled: !page.busy && !editExpires.invalid
                onClicked: { controller.updateUser(editFull.text.trim(), editAdmin.checked, editGroups.chosen, editLocked.checked, editExpires.text); editDialog.close() }
            }
        }
    }
    function isoDate(text) {
        if (!text) return ""
        const t = new Date(text + " 12:00")
        return isNaN(t) ? text : Qt.formatDate(t, "yyyy-MM-dd")
    }

    Form {
        id: deleteDialog
        heading: "Delete " + (page.user.name || "") + "?"
        Label2 { Layout.fillWidth: true; text: "The account can no longer sign in, and its sign-in methods stop working." + ((d.sessions || []).some(x => x.uid === d.uid) ? " Sign its sessions out first." : "") }
        CheckBox { id: delHome; text: "Also delete " + (page.user.home || "the home folder") + " and everything in it" }
        RowLayout {
            Item { Layout.fillWidth: true }
            NxButton { text: "Cancel"; onClicked: deleteDialog.close() }
            NxButton { text: delHome.checked ? "Delete account and files" : "Delete account"; variant: "danger"; enabled: !page.busy; onClicked: { controller.deleteUser(delHome.checked); delHome.checked = false; deleteDialog.close() } }
        }
    }

    Form {
        id: passwordDialog
        objectName: "passwordDialog"
        heading: page.self ? "Change your password" : "Set a password for " + (page.user.name || "")
        function show() { pwCurrent.text = ""; pwNew.text = ""; pwNew2.text = ""; pwMust.checked = !page.self; open() }
        Field { visible: page.self; label: "Current password"; NxTextField { id: pwCurrent; width: parent.width; echoMode: TextInput.Password } }
        Field { label: "New password"; NxTextField { id: pwNew; width: parent.width; echoMode: TextInput.Password } }
        Field { label: "Repeat new password"; NxTextField { id: pwNew2; width: parent.width; echoMode: TextInput.Password; invalid: text !== "" && text !== pwNew.text } }
        CheckBox { id: pwMust; visible: !page.self; text: "Ask for a new password at the next sign-in" }
        Label2 { Layout.fillWidth: true; text: page.self ? "Your keyring and saved passwords keep working; other devices need the new password." : "Their keyring (saved Wi-Fi and website passwords) won't open with the new password until they change it back or reset it." }
        RowLayout {
            Item { Layout.fillWidth: true }
            NxButton { text: "Cancel"; onClicked: passwordDialog.close() }
            NxButton {
                text: "Change"; variant: "primary"
                enabled: pwNew.text.length > 0 && pwNew.text === pwNew2.text && (!page.self || pwCurrent.text.length > 0) && !page.busy
                onClicked: {
                    if (page.self) controller.changeOwnPassword(pwCurrent.text, pwNew.text)
                    else controller.setPassword(pwNew.text, pwMust.checked)
                    pwCurrent.text = ""; pwNew.text = ""; pwNew2.text = ""
                    passwordDialog.close()
                }
            }
        }
    }

    Form {
        id: fingerDialog
        heading: "Add a fingerprint"
        readonly property var en: d.enroll || ({})
        property bool started: false
        function show() { started = false; open() }
        onVisibleChanged: if (!visible) started = false
        Connections {
            target: fingerDialog
            function onEnChanged() { if (fingerDialog.started && !fingerDialog.en.finger && fingerDialog.visible) fingerDialog.close() }
        }
        Field {
            label: "Finger"
            ComboBox {
                id: fingerPick; width: parent.width; enabled: !fingerDialog.started
                model: (d.fingers || []).filter(f => !(page.fp.fingers || []).includes(f))
                displayText: (currentText || "").replace(/-/g, " ")
            }
        }
        Label2 {
            Layout.fillWidth: true
            text: !fingerDialog.started ? "Press Start, then touch the reader again and again, lifting your finger each time." :
                  fingerDialog.en.stage === "failed" ? "Not saved: " + (fingerDialog.en.message || "try again") :
                  fingerDialog.en.stage === "enroll-stage-passed" ? "Good. Lift and touch again." :
                  fingerDialog.en.stage === "enroll-retry-scan" || fingerDialog.en.stage === "enroll-swipe-too-short" || fingerDialog.en.stage === "enroll-finger-not-centered" ? "Try again: put the finger flat on the reader." :
                  "Touch the reader…"
            color: fingerDialog.en.stage === "failed" ? Theme.c.negative : Theme.c.text
        }
        RowLayout {
            Item { Layout.fillWidth: true }
            NxButton { text: "Close"; onClicked: fingerDialog.close() }
            NxButton {
                text: fingerDialog.en.stage === "failed" ? "Try again" : "Start"; variant: "primary"
                enabled: fingerPick.currentText !== "" && (!fingerDialog.started || fingerDialog.en.stage === "failed") && !(page.busy && !fingerDialog.started)
                onClicked: { fingerDialog.started = true; controller.enrollFinger(fingerPick.currentText) }
            }
        }
    }
}
