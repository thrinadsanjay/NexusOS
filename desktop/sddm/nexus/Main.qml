/*   SPDX-License-Identifier: GPL-2.0-or-later
 *
 *   NexusOS login screen (SDDM greeter). Original NexusOS design.
 *   One greeter, four layouts chosen by theme.conf "layout=" (the SDDM themes nexus,
 *   nexus-minimal, nexus-console and nexus-spotlight share this file):
 *     glass      Aurora Glass: wallpaper, clock and a frosted card on the left
 *     minimal    Centered Minimal: blurred wallpaper, centred clock, avatar and password
 *     console    Engineering Console: account list on the left, wallpaper and system card right
 *     spotlight  User Spotlight: status bar, accounts side by side, the selected one enlarged
 *   Uses only SDDM's documented theme API: sddm, userModel, sessionModel, keyboard, config.
 */
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: root
    width: 1440
    height: 810
    color: base

    // NexusOS palette (desktop, Plymouth, installer, Command Center)
    readonly property color base: "#0B171B"
    readonly property color surface: "#142328"
    readonly property color elevated: "#1B3036"
    readonly property color line: "#29434A"
    readonly property color text: "#E8F1F2"
    readonly property color muted: "#9EB3B7"
    readonly property color teal: "#31C6BD"
    readonly property color tealDark: "#1E8F88"
    readonly property color copper: "#C47750"
    readonly property color amber: "#E0A341"
    readonly property color red: "#E86A6A"
    readonly property var avatarColors: ["#31C6BD", "#C47750", "#A38BF5", "#5AA9E6", "#3DBE7A", "#E0AE4A"]

    // sizes follow the screen: designed at 1440x810, kept readable from 1280x720 to 4K
    readonly property real s: Math.max(0.85, Math.min(1.6, Math.min(width / 1440, height / 810)))
    function px(v) { return Math.round(v * s) }

    readonly property string layout: ["glass", "minimal", "console", "spotlight"].indexOf(String(config.layout)) >= 0
                                      ? String(config.layout) : "glass"

    // ------------------------------------------------------------------ state shared by the layouts
    property int userIndex: userModel.lastIndex >= 0 ? userModel.lastIndex : 0
    property bool otherUser: userModel.count === 0  // type a user name instead of picking one
    property string message: ""
    property bool busy: false
    property string passwordText: ""
    property string loginText: ""
    property bool reveal: false
    property int sessionIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
    property var passwordItem: null  // the active layout's fields register here
    property var loginItem: null
    property date now: new Date()
    signal failed()

    function userAt(i, role) {
        const item = i >= 0 && i < userRepeater.count ? userRepeater.itemAt(i) : null
        return item && item[role] ? String(item[role]) : ""
    }
    function displayName(i) { return userAt(i, "realName") || userAt(i, "login") }
    // SDDM's generic silhouette (no picture set) is replaced by the initial
    function faceUrl(i) {
        const icon = userAt(i, "icon")
        return icon === "" || icon.indexOf("/sddm/faces/.face.icon") >= 0 ? "" : fileUrl(icon)
    }
    readonly property string selectedLogin: otherUser ? loginText : userAt(userIndex, "login")
    readonly property string selectedName: otherUser ? qsTr("Other user") : displayName(userIndex)

    function fileUrl(path) {  // SDDM gives some paths as plain paths and some as file:// URLs
        if (!path)
            return ""
        return String(path).startsWith("/") ? "file://" + path : String(path)
    }
    function timeText() { return Qt.formatTime(now, config.clockFormat || "hh:mm") }

    function focusInput() {
        const target = otherUser && loginText === "" ? loginItem : passwordItem
        if (target)
            target.forceActiveFocus()
    }
    function clearPassword() {
        passwordText = ""
        if (passwordItem)
            passwordItem.text = ""
    }
    function selectUser(i) {
        if (i < 0 || i >= userModel.count)
            return
        otherUser = false
        userIndex = i
        message = ""
        clearPassword()
        focusInput()
    }
    function selectOther() {
        otherUser = true
        message = ""
        loginText = ""
        if (loginItem)
            loginItem.text = ""
        clearPassword()
        Qt.callLater(focusInput)
    }
    function step(delta) {  // previous/next account; "Other user" sits after the last one
        const n = userModel.count
        const current = otherUser ? n : userIndex
        const next = Math.max(0, Math.min(n, current + delta))
        if (next === n) selectOther(); else selectUser(next)
    }
    function login() {
        if (selectedLogin === "" || busy)
            return
        busy = true
        message = ""
        sddm.login(selectedLogin, passwordText, sessionIndex)
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false
            root.message = qsTr("The password is not correct. Try again.")
            if (root.passwordItem) {
                root.passwordItem.selectAll()
                root.passwordItem.forceActiveFocus()
            }
            root.failed()
        }
        function onLoginSucceeded() {
            root.message = ""
            stage.opacity = 0
        }
    }

    Timer {
        interval: 1000
        running: true
        repeat: true
        onTriggered: root.now = new Date()
    }

    // Invisible list of the users: gives names and pictures by index
    Repeater {
        id: userRepeater
        model: userModel
        delegate: Item {
            required property string name
            required property string realName
            required property string icon
            readonly property string login: name
            visible: false
        }
    }

    Loader {
        id: stage
        anchors.fill: parent
        focus: true
        Behavior on opacity { NumberAnimation { duration: 250 } }
        sourceComponent: root.layout === "minimal" ? minimalLayout
                       : root.layout === "console" ? consoleLayout
                       : root.layout === "spotlight" ? spotlightLayout
                       : glassLayout
        onLoaded: Qt.callLater(root.focusInput)
    }

    // ====================================================================== A: Aurora Glass
    Component {
        id: glassLayout
        Item {
            Wallpaper { anchors.fill: parent; path: config.background }
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    orientation: Gradient.Horizontal
                    GradientStop { position: 0.0; color: Qt.rgba(0.03, 0.06, 0.07, 0.84) }
                    GradientStop { position: 0.38; color: Qt.rgba(0.03, 0.06, 0.07, 0.56) }
                    GradientStop { position: 0.72; color: Qt.rgba(0.03, 0.06, 0.07, 0.06) }
                }
            }
            Logo { x: root.px(88); y: root.px(52); height: root.px(34) }

            ColumnLayout {
                x: root.px(88)
                width: root.px(420)
                anchors.verticalCenter: parent.verticalCenter
                anchors.verticalCenterOffset: root.px(10)
                spacing: 0
                Clock { size: 96 }
                DateLabel { size: 18; Layout.topMargin: root.px(4) }

                Rectangle {
                    Layout.fillWidth: true
                    Layout.topMargin: root.px(44)
                    implicitHeight: glassCard.implicitHeight + root.px(56)
                    radius: root.px(22)
                    color: Qt.rgba(0.08, 0.14, 0.16, 0.72)
                    border.color: Qt.rgba(0.91, 0.95, 0.95, 0.10)
                    ColumnLayout {
                        id: glassCard
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.px(28) }
                        spacing: root.px(16)
                        RowLayout {
                            spacing: root.px(16)
                            Avatar { user: root.otherUser ? -2 : root.userIndex; size: 56 }
                            ColumnLayout {
                                spacing: root.px(2)
                                Layout.fillWidth: true
                                Label { text: root.selectedName; color: root.text; font.pixelSize: root.px(20); font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                                Label { text: root.otherUser ? qsTr("Type your user name") : root.userAt(root.userIndex, "login"); color: root.muted; font.pixelSize: root.px(13); elide: Text.ElideRight; Layout.fillWidth: true }
                            }
                            LinkButton {
                                visible: userModel.count > 0
                                text: glassUsers.visible ? qsTr("Done") : qsTr("Switch user")
                                onClicked: glassUsers.visible = !glassUsers.visible
                            }
                        }
                        Flow {
                            id: glassUsers
                            visible: false
                            Layout.fillWidth: true
                            spacing: root.px(8)
                            Repeater {
                                model: userModel
                                delegate: Chip {
                                    required property int index
                                    visible: root.otherUser || index !== root.userIndex
                                    text: root.displayName(index)
                                    onClicked: { glassUsers.visible = false; root.selectUser(index) }
                                }
                            }
                            Chip {
                                visible: !root.otherUser
                                text: qsTr("Other user…")
                                onClicked: { glassUsers.visible = false; root.selectOther() }
                            }
                        }
                        LoginField { visible: root.otherUser; Layout.fillWidth: true }
                        PasswordField { Layout.fillWidth: true; eye: true }
                        StatusLine { Layout.fillWidth: true; collapse: true; horizontalAlignment: Text.AlignLeft }
                        RowLayout {
                            spacing: root.px(10)
                            SessionSelector {}
                            KeyboardSelector {}
                        }
                    }
                }
            }
            RowLayout {
                anchors { left: parent.left; bottom: parent.bottom; leftMargin: root.px(88); bottomMargin: root.px(40) }
                spacing: root.px(10)
                PowerButtons { pill: true }
            }
            HostLabel { anchors { right: parent.right; bottom: parent.bottom; margins: root.px(44) } }
        }
    }

    // ====================================================================== B: Centered Minimal
    Component {
        id: minimalLayout
        Item {
            Wallpaper { anchors.fill: parent; path: config.background; blurred: true }
            Rectangle { anchors.fill: parent; color: Qt.rgba(0.04, 0.09, 0.11, 0.55) }
            Rectangle {  // darker edges
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0.0; color: Qt.rgba(0.04, 0.09, 0.11, 0.55) }
                    GradientStop { position: 0.45; color: Qt.rgba(0.04, 0.09, 0.11, 0.0) }
                    GradientStop { position: 1.0; color: Qt.rgba(0.04, 0.09, 0.11, 0.7) }
                }
            }
            RowLayout {
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.px(28); leftMargin: root.px(40); rightMargin: root.px(40) }
                Logo { Layout.preferredHeight: root.px(24) }
                Item { Layout.fillWidth: true }
                KeyboardSelector { plain: true }
                SessionSelector { plain: true }
            }

            ColumnLayout {
                anchors.horizontalCenter: parent.horizontalCenter
                y: Math.round(parent.height * 0.13)
                spacing: 0
                Clock { size: 120; Layout.alignment: Qt.AlignHCenter }
                DateLabel { size: 18; withYear: false; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: root.px(8) }
                Avatar { user: root.otherUser ? -2 : root.userIndex; size: 104; ring: true; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: root.px(56) }
                Label { text: root.selectedName; color: root.text; font.pixelSize: root.px(24); font.weight: Font.DemiBold; Layout.alignment: Qt.AlignHCenter; Layout.topMargin: root.px(16) }
                LoginField { visible: root.otherUser; pill: true; Layout.preferredWidth: root.px(340); Layout.alignment: Qt.AlignHCenter; Layout.topMargin: root.px(18) }
                PasswordField { pill: true; Layout.preferredWidth: root.px(340); Layout.alignment: Qt.AlignHCenter; Layout.topMargin: root.px(root.otherUser ? 10 : 20) }
                StatusLine { Layout.preferredWidth: root.px(380); Layout.alignment: Qt.AlignHCenter; Layout.topMargin: root.px(12); idleText: qsTr("Press Enter to sign in") }
            }

            // other accounts as small avatars, bottom left
            Row {
                anchors { left: parent.left; bottom: parent.bottom; leftMargin: root.px(40); bottomMargin: root.px(32) }
                spacing: root.px(-8)
                visible: userModel.count > 1 || root.otherUser
                Repeater {
                    model: userModel
                    delegate: Avatar {
                        required property int index
                        user: index
                        visible: root.otherUser || index !== root.userIndex
                        size: 40
                        outline: true
                        clickable: true
                        tip: root.displayName(index)
                        onClicked: root.selectUser(index)
                    }
                }
                Avatar { visible: !root.otherUser; user: -1; size: 40; outline: true; clickable: true; tip: qsTr("Other user…"); onClicked: root.selectOther() }
            }
            Row {
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: root.px(32) }
                spacing: root.px(12)
                PowerButtons { round: true }
            }
        }
    }

    // ====================================================================== C: Engineering Console
    Component {
        id: consoleLayout
        Item {
            Item {
                id: rightSide
                anchors { left: leftPanel.right; right: parent.right; top: parent.top; bottom: parent.bottom }
                clip: true
                Wallpaper { anchors.fill: parent; path: config.background }
                Rectangle {
                    anchors.fill: parent
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.0; color: Qt.rgba(0.04, 0.09, 0.11, 0.55) }
                        GradientStop { position: 1.0; color: Qt.rgba(0.04, 0.09, 0.11, 0.1) }
                    }
                }
                ColumnLayout {
                    anchors { right: parent.right; top: parent.top; margins: root.px(56) }
                    spacing: root.px(4)
                    Clock { size: 84; Layout.alignment: Qt.AlignRight }
                    DateLabel { size: 16; Layout.alignment: Qt.AlignRight }
                }
                Rectangle {
                    anchors { right: parent.right; bottom: parent.bottom; margins: root.px(56) }
                    width: root.px(360)
                    height: sysCol.implicitHeight + root.px(40)
                    radius: root.px(16)
                    color: Qt.rgba(0.04, 0.09, 0.11, 0.72)
                    border.color: root.line
                    ColumnLayout {
                        id: sysCol
                        anchors { left: parent.left; right: parent.right; top: parent.top; margins: root.px(20) }
                        spacing: 0
                        RowLayout {
                            spacing: root.px(8)
                            Layout.bottomMargin: root.px(6)
                            Icon { source: "icons/shield.svg"; size: 14; opacity: 1 }
                            Label { text: qsTr("THIS COMPUTER"); color: root.teal; font.pixelSize: root.px(12); font.letterSpacing: 1 }
                        }
                        InfoRow { label: qsTr("Host"); value: sddm.hostName }
                        InfoRow { label: qsTr("NexusOS"); value: config.osVersion || "1.0" }
                        InfoRow { label: qsTr("Accounts"); value: String(userModel.count) }
                        InfoRow { label: qsTr("Session"); value: root.sessionName(root.sessionIndex, sessionNames.count); last: true }
                    }
                }
            }

            Rectangle {
                id: leftPanel
                anchors { left: parent.left; top: parent.top; bottom: parent.bottom }
                width: Math.min(root.px(560), parent.width * 0.48)
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#0E1D22" }
                    GradientStop { position: 1.0; color: root.base }
                }
                Rectangle { anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: 1; color: root.line }

                ColumnLayout {
                    anchors { fill: parent; leftMargin: root.px(64); rightMargin: root.px(64); topMargin: root.px(56); bottomMargin: root.px(40) }
                    spacing: 0
                    Logo { Layout.preferredHeight: root.px(32) }
                    Label { text: qsTr("Welcome back"); color: root.text; font.pixelSize: root.px(30); font.weight: Font.DemiBold; Layout.topMargin: root.px(54) }
                    Label {
                        text: qsTr("Choose an account to sign in to %1.").arg(sddm.hostName)
                        color: root.muted; font.pixelSize: root.px(15); wrapMode: Text.WordWrap
                        Layout.fillWidth: true; Layout.topMargin: root.px(8); Layout.bottomMargin: root.px(24)
                    }
                    ListView {
                        id: accounts
                        Layout.fillWidth: true
                        Layout.preferredHeight: Math.min(contentHeight, root.px(64) * 4)
                        clip: true
                        spacing: root.px(4)
                        model: userModel
                        boundsBehavior: Flickable.StopAtBounds
                        delegate: AccountRow {
                            required property int index
                            width: accounts.width
                            selected: !root.otherUser && index === root.userIndex
                            avatarIndex: index
                            title: root.displayName(index)
                            subtitle: root.userAt(index, "login")
                            tag: index === userModel.lastIndex ? qsTr("LAST USED") : ""
                            onClicked: root.selectUser(index)
                        }
                        footer: AccountRow {
                            width: accounts.width
                            selected: root.otherUser
                            avatarIndex: -1
                            title: qsTr("Other user…")
                            subtitle: qsTr("type a user name")
                            onClicked: root.selectOther()
                        }
                    }
                    LoginField { visible: root.otherUser; Layout.fillWidth: true; Layout.topMargin: root.px(14) }
                    PasswordField { Layout.fillWidth: true; Layout.topMargin: root.px(root.otherUser ? 10 : 16); eye: true; go: false }
                    RowLayout {
                        Layout.fillWidth: true
                        Layout.topMargin: root.px(12)
                        SessionSelector { plain: true }
                        Item { Layout.fillWidth: true }
                        KeyboardSelector { plain: true }
                    }
                    Rectangle {
                        Layout.fillWidth: true
                        Layout.topMargin: root.px(18)
                        implicitHeight: root.px(48)
                        radius: root.px(12)
                        color: signMouse.containsMouse ? Qt.lighter(root.teal, 1.1) : root.teal
                        opacity: root.busy ? 0.6 : 1
                        RowLayout {
                            anchors.centerIn: parent
                            spacing: root.px(8)
                            Label { text: root.busy ? qsTr("Signing in…") : qsTr("Sign in"); color: root.base; font.pixelSize: root.px(16); font.weight: Font.DemiBold }
                            Icon { source: "icons/arrow-dark.svg"; size: 18; opacity: 1; visible: !root.busy }
                        }
                        MouseArea { id: signMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.login() }
                    }
                    StatusLine { Layout.fillWidth: true; Layout.topMargin: root.px(12); hideBusy: true }
                    Item { Layout.fillHeight: true }
                    RowLayout {
                        spacing: root.px(14)
                        PowerButtons {}
                    }
                }
            }
        }
    }

    // ====================================================================== D: User Spotlight
    Component {
        id: spotlightLayout
        Item {
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0.0; color: "#0F2A2E" }
                    GradientStop { position: 0.55; color: root.base }
                    GradientStop { position: 1.0; color: "#0A1417" }
                }
            }
            Canvas {  // soft teal glow behind the accounts
                anchors.fill: parent
                onPaint: {
                    const ctx = getContext("2d")
                    const cx = width / 2, cy = height * 0.36, r = Math.max(width, height) * 0.5
                    const g = ctx.createRadialGradient(cx, cy, 0, cx, cy, r)
                    g.addColorStop(0, Qt.rgba(0.19, 0.78, 0.74, 0.16))
                    g.addColorStop(1, Qt.rgba(0.19, 0.78, 0.74, 0))
                    ctx.fillStyle = g
                    ctx.fillRect(0, 0, width, height)
                }
                onWidthChanged: requestPaint()
                onHeightChanged: requestPaint()
            }
            Repeater {  // fine engineering grid
                model: Math.ceil(root.width / root.px(48))
                Rectangle { x: index * root.px(48); width: 1; height: root.height; color: Qt.rgba(0.91, 0.95, 0.95, 0.025); required property int index }
            }
            Repeater {
                model: Math.ceil(root.height / root.px(48))
                Rectangle { y: index * root.px(48); height: 1; width: root.width; color: Qt.rgba(0.91, 0.95, 0.95, 0.025); required property int index }
            }

            Rectangle {  // status bar
                anchors { left: parent.left; right: parent.right; top: parent.top }
                height: root.px(44)
                color: Qt.rgba(0.04, 0.09, 0.11, 0.6)
                Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Qt.rgba(0.91, 0.95, 0.95, 0.08) }
                RowLayout {
                    anchors { fill: parent; leftMargin: root.px(24); rightMargin: root.px(24) }
                    spacing: root.px(16)
                    Logo { Layout.preferredHeight: root.px(18) }
                    Label { text: sddm.hostName; color: root.muted; font.pixelSize: root.px(13) }
                    Item { Layout.fillWidth: true }
                    KeyboardSelector { plain: true }
                }
                Label {
                    anchors.centerIn: parent
                    text: Qt.formatDate(root.now, "ddd d MMM") + "  ·  " + root.timeText()
                    color: root.text
                    font.pixelSize: root.px(14)
                    font.weight: Font.Medium
                }
            }

            Row {  // the selected account stays in the middle; the others slide
                id: carousel
                readonly property int slot: root.px(120)
                readonly property int wide: root.px(200)
                readonly property int pos: root.otherUser ? userModel.count : root.userIndex
                x: Math.round(parent.width / 2 - pos * (slot + spacing) - wide / 2)
                y: Math.round(parent.height * 0.25)
                spacing: root.px(24)
                Behavior on x { NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
                Repeater {
                    model: userModel
                    delegate: SpotlightUser {
                        required property int index
                        avatarIndex: index
                        selected: !root.otherUser && index === root.userIndex
                        name: root.displayName(index)
                        onClicked: root.selectUser(index)
                    }
                }
                SpotlightUser {
                    avatarIndex: -1
                    selected: root.otherUser
                    name: qsTr("Other user")
                    onClicked: root.selectOther()
                }
            }

            ColumnLayout {
                anchors.horizontalCenter: parent.horizontalCenter
                y: carousel.y + root.px(270)
                width: root.px(380)
                spacing: root.px(12)
                LoginField { visible: root.otherUser; Layout.fillWidth: true }
                PasswordField { Layout.fillWidth: true; arrows: true }
                RowLayout {
                    Layout.alignment: Qt.AlignHCenter
                    spacing: root.px(10)
                    SessionSelector {}
                }
                StatusLine {
                    Layout.fillWidth: true
                    idleText: userModel.count > 0 ? qsTr("Use ← → to switch accounts") : ""
                }
            }
            Row {
                anchors { right: parent.right; bottom: parent.bottom; margins: root.px(24) }
                spacing: root.px(10)
                PowerButtons { pill: true; compact: true }
            }
        }
    }

    // ====================================================================== shared pieces
    function sessionName(i, count) {  // count: re-evaluate when the sessions arrive
        const item = i >= 0 && i < sessionNames.count ? sessionNames.itemAt(i) : null
        return item ? item.label : ""
    }
    Repeater {
        id: sessionNames
        model: sessionModel
        delegate: Item { required property string name; readonly property string label: name; visible: false }
    }

    component Icon: Image {
        property int size: 18
        sourceSize: Qt.size(root.px(size), root.px(size))
        width: root.px(size)
        height: root.px(size)
        opacity: 0.85
    }

    component Wallpaper: Item {
        id: wall
        property string path
        property bool blurred: false
        Rectangle {  // without a picture: the NexusOS gradient
            anchors.fill: parent
            visible: img.status !== Image.Ready
            gradient: Gradient {
                GradientStop { position: 0.0; color: "#10232A" }
                GradientStop { position: 1.0; color: root.base }
            }
        }
        Image {
            id: img
            anchors.fill: parent
            source: root.fileUrl(wall.path)
            fillMode: Image.PreserveAspectCrop
            // a small decode scaled up with smoothing is a soft blur without extra modules
            sourceSize: wall.blurred ? Qt.size(96, 54) : undefined
            smooth: true
            asynchronous: false
        }
    }

    component Logo: Item {
        implicitWidth: logoImg.visible ? logoImg.paintedWidth : logoText.implicitWidth
        implicitHeight: root.px(32)
        width: implicitWidth
        Image {
            id: logoImg
            height: parent.height
            source: root.fileUrl(config.logo)
            sourceSize.height: Math.max(64, parent.height * 2)
            fillMode: Image.PreserveAspectFit
            visible: status === Image.Ready
        }
        Label {
            id: logoText
            visible: !logoImg.visible
            anchors.verticalCenter: parent.verticalCenter
            text: "Nexus<font color='#31C6BD'>OS</font>"
            textFormat: Text.StyledText
            color: root.text
            font.pixelSize: Math.round(parent.height * 0.6)
            font.weight: Font.DemiBold
        }
    }

    component Clock: Label {
        property int size: 96
        text: root.timeText()
        color: root.text
        font.pixelSize: root.px(size)
        font.weight: Font.Light
        font.letterSpacing: -root.px(size) / 32
    }

    component DateLabel: Label {
        property int size: 16
        property bool withYear: true
        text: Qt.formatDate(root.now, withYear ? "dddd, d MMMM yyyy" : "dddd, d MMMM")
        color: root.muted
        font.pixelSize: root.px(size)
    }

    component HostLabel: Label {
        text: sddm.hostName
        color: root.muted
        font.pixelSize: root.px(13)
    }

    // the user's picture, else the initial on a colour (index -1: "other user", -2: typing a name)
    component Avatar: Rectangle {
        id: av
        property int user: 0
        property int size: 56
        property bool ring: false
        property bool outline: false
        property bool clickable: false
        property string tip: ""
        signal clicked()
        readonly property bool other: user < 0
        readonly property string face: other ? "" : root.faceUrl(user)
        width: root.px(size)
        height: width
        radius: width / 2
        color: other ? root.line : root.avatarColors[user % root.avatarColors.length]
        Rectangle {  // focus ring
            visible: av.ring
            anchors.centerIn: parent
            width: parent.width + root.px(10)
            height: width
            radius: width / 2
            color: "transparent"
            border.color: Qt.rgba(0.19, 0.78, 0.74, 0.35)
            border.width: root.px(4)
        }
        Rectangle {  // separates overlapping avatars
            visible: av.outline
            anchors.centerIn: parent
            width: parent.width + 4
            height: width
            radius: width / 2
            color: "transparent"
            border.color: root.base
            border.width: 2
        }
        Image {
            id: faceImg
            anchors.fill: parent
            source: av.face
            fillMode: Image.PreserveAspectCrop
            visible: status === Image.Ready
            layer.enabled: false
        }
        Label {
            anchors.centerIn: parent
            visible: !av.other && !faceImg.visible
            text: root.displayName(av.user).charAt(0).toUpperCase()
            color: root.base
            font.pixelSize: Math.round(av.width * 0.4)
            font.weight: Font.DemiBold
        }
        Icon {
            anchors.centerIn: parent
            visible: av.other
            source: av.user === -2 ? "icons/user.svg" : "icons/plus.svg"
            size: Math.round(av.size * 0.42)
        }
        MouseArea {
            id: avMouse
            anchors.fill: parent
            enabled: av.clickable
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: av.clicked()
        }
        ToolTip.visible: av.tip !== "" && avMouse.containsMouse
        ToolTip.text: av.tip
        scale: av.clickable && avMouse.containsMouse ? 1.08 : 1
        z: av.clickable && avMouse.containsMouse ? 1 : 0
        Behavior on scale { NumberAnimation { duration: 120 } }
    }

    component FieldBackground: Rectangle {
        property Item field
        property bool pill: false
        property bool error: false
        radius: pill ? height / 2 : root.px(12)
        color: pill ? Qt.rgba(0.91, 0.95, 0.95, 0.08) : Qt.rgba(0.04, 0.09, 0.11, 0.62)
        border.color: error ? root.red : (field && field.activeFocus ? root.teal : (pill ? Qt.rgba(0.91, 0.95, 0.95, 0.18) : root.line))
        border.width: field && field.activeFocus || error ? 2 : 1
    }

    component LoginField: TextField {
        id: lf
        property bool pill: false
        placeholderText: qsTr("User name")
        color: root.text
        placeholderTextColor: root.muted
        font.pixelSize: root.px(15)
        leftPadding: root.px(pill ? 22 : 16)
        implicitHeight: root.px(48)
        enabled: !root.busy
        background: FieldBackground { field: lf; pill: lf.pill }
        onTextEdited: { root.loginText = text; root.message = "" }
        onAccepted: if (root.passwordItem) root.passwordItem.forceActiveFocus()
        Component.onCompleted: root.loginItem = lf
        onVisibleChanged: if (visible) root.loginItem = lf
    }

    // password with the lock icon, optional eye (show) and arrow (sign in) buttons; shakes on failure
    component PasswordField: Item {
        id: pf
        property bool pill: false
        property bool eye: false
        property bool go: true
        property bool arrows: false  // left/right switch accounts (Spotlight)
        implicitHeight: root.px(pill ? 50 : 48)
        TextField {
            id: pw
            anchors.fill: parent
            echoMode: root.reveal ? TextInput.Normal : TextInput.Password
            passwordCharacter: "•"
            placeholderText: root.otherUser ? qsTr("Password") : qsTr("Password for %1").arg(root.selectedName)
            color: root.text
            placeholderTextColor: root.muted
            font.pixelSize: root.px(15)
            leftPadding: root.px(46)
            rightPadding: root.px(8) + (pf.go ? root.px(42) : 0) + (pf.eye ? root.px(34) : 0)
            enabled: !root.busy
            focus: true
            background: FieldBackground { field: pw; pill: pf.pill; error: root.message !== "" }
            onAccepted: root.login()
            onTextEdited: { root.passwordText = text; root.message = "" }
            Keys.onEscapePressed: { text = ""; root.passwordText = "" }
            Keys.onLeftPressed: event => { if (pf.arrows && text === "") root.step(-1); else event.accepted = false }
            Keys.onRightPressed: event => { if (pf.arrows && text === "") root.step(1); else event.accepted = false }
            Component.onCompleted: root.passwordItem = pw
        }
        Icon { source: "icons/lock.svg"; size: 17; anchors { left: parent.left; leftMargin: root.px(pf.pill ? 18 : 16); verticalCenter: parent.verticalCenter } }
        Icon {
            visible: pf.eye
            source: "icons/eye.svg"
            size: 17
            opacity: root.reveal ? 1 : 0.6
            anchors { right: parent.right; rightMargin: root.px(10) + (pf.go ? root.px(42) : 0); verticalCenter: parent.verticalCenter }
            MouseArea { anchors.fill: parent; anchors.margins: -6; cursorShape: Qt.PointingHandCursor; onClicked: { root.reveal = !root.reveal; pw.forceActiveFocus() } }
        }
        Rectangle {
            visible: pf.go
            anchors { right: parent.right; rightMargin: root.px(6); verticalCenter: parent.verticalCenter }
            width: root.px(36)
            height: width
            radius: pf.pill ? width / 2 : root.px(9)
            color: goMouse.containsMouse ? Qt.lighter(root.teal, 1.12) : root.teal
            opacity: root.busy ? 0.5 : 1
            Icon { anchors.centerIn: parent; source: "icons/arrow-dark.svg"; size: 18; opacity: 1 }
            MouseArea { id: goMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: root.login() }
        }
        transform: Translate { id: shakeX }
        SequentialAnimation {
            id: shake
            NumberAnimation { target: shakeX; property: "x"; from: 0; to: -10; duration: 50 }
            NumberAnimation { target: shakeX; property: "x"; from: -10; to: 10; duration: 80 }
            NumberAnimation { target: shakeX; property: "x"; from: 10; to: -6; duration: 70 }
            NumberAnimation { target: shakeX; property: "x"; from: -6; to: 0; duration: 60 }
        }
        Connections { target: root; function onFailed() { shake.start() } }
    }

    // signing in / wrong password / Caps Lock; otherwise idleText
    component StatusLine: Label {
        property string idleText: ""
        property bool hideBusy: false
        property bool collapse: false  // take no space while empty (a card), else keep the layout still
        visible: !collapse || text !== ""
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        text: root.busy && !hideBusy ? qsTr("Signing in…")
            : root.message !== "" ? root.message
            : keyboard.capsLock ? qsTr("Caps Lock is on")
            : idleText
        opacity: text !== "" ? 1 : 0
        color: root.message !== "" ? root.red : (keyboard.capsLock && !root.busy ? root.amber : root.muted)
        font.pixelSize: root.px(13)
    }

    component LinkButton: Label {
        id: link
        signal clicked()
        color: linkMouse.containsMouse ? Qt.lighter(root.teal, 1.2) : root.teal
        font.pixelSize: root.px(13)
        MouseArea { id: linkMouse; anchors.fill: parent; anchors.margins: -6; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: link.clicked() }
    }

    component Chip: Rectangle {
        id: chip
        property alias text: chipLabel.text
        signal clicked()
        implicitWidth: chipLabel.implicitWidth + root.px(26)
        implicitHeight: root.px(32)
        radius: height / 2
        color: chipMouse.containsMouse ? Qt.rgba(0.19, 0.78, 0.74, 0.18) : Qt.rgba(0.08, 0.14, 0.16, 0.55)
        border.color: Qt.rgba(0.91, 0.95, 0.95, 0.12)
        Label { id: chipLabel; anchors.centerIn: parent; color: root.text; font.pixelSize: root.px(13) }
        MouseArea { id: chipMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: chip.clicked() }
    }

    component InfoRow: Item {
        property string label
        property string value
        property bool last: false
        Layout.fillWidth: true
        implicitHeight: root.px(34)
        Label { anchors { left: parent.left; verticalCenter: parent.verticalCenter } text: parent.label; color: root.muted; font.pixelSize: root.px(13.5) }
        Label { anchors { right: parent.right; verticalCenter: parent.verticalCenter } text: parent.value; color: root.text; font.pixelSize: root.px(13); font.family: "monospace" }
        Rectangle { visible: !parent.last; anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Qt.rgba(0.16, 0.26, 0.29, 0.6) }
    }

    component AccountRow: Rectangle {
        id: row
        property bool selected: false
        property int avatarIndex: 0
        property string title
        property string subtitle
        property string tag: ""
        signal clicked()
        implicitHeight: root.px(64)
        radius: root.px(12)
        color: selected ? root.elevated : (rowMouse.containsMouse ? Qt.rgba(0.11, 0.19, 0.21, 0.5) : "transparent")
        border.color: selected ? root.line : "transparent"
        RowLayout {
            anchors { fill: parent; leftMargin: root.px(14); rightMargin: root.px(14) }
            spacing: root.px(14)
            Avatar { user: row.avatarIndex; size: 40 }
            ColumnLayout {
                spacing: root.px(1)
                Layout.fillWidth: true
                Label { text: row.title; color: root.text; font.pixelSize: root.px(15); font.weight: Font.DemiBold; elide: Text.ElideRight; Layout.fillWidth: true }
                Label { text: row.subtitle; color: root.muted; font.pixelSize: root.px(12.5); elide: Text.ElideRight; Layout.fillWidth: true }
            }
            Rectangle {
                visible: row.tag !== ""
                implicitWidth: tagLabel.implicitWidth + root.px(14)
                implicitHeight: root.px(22)
                radius: root.px(6)
                color: "transparent"
                border.color: Qt.rgba(0.19, 0.78, 0.74, 0.4)
                Label { id: tagLabel; anchors.centerIn: parent; text: row.tag; color: root.teal; font.pixelSize: root.px(11) }
            }
        }
        MouseArea { id: rowMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: row.clicked() }
    }

    component SpotlightUser: Item {
        id: su
        property int avatarIndex: 0
        property bool selected: false
        property string name
        signal clicked()
        width: selected ? root.px(200) : root.px(120)
        height: root.px(132) + root.px(48)
        opacity: selected ? 1 : (suMouse.containsMouse ? 0.8 : 0.55)
        Behavior on opacity { NumberAnimation { duration: 150 } }
        Avatar {
            id: suAvatar
            user: su.avatarIndex
            size: su.selected ? 132 : 72
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.bottom: suName.top
            anchors.bottomMargin: root.px(14)
            Behavior on width { NumberAnimation { duration: 160 } }
            Rectangle {  // selection ring
                visible: su.selected
                anchors.centerIn: parent
                width: parent.width + root.px(12)
                height: width
                radius: width / 2
                color: "transparent"
                border.color: root.teal
                border.width: root.px(3)
            }
        }
        Label {
            id: suName
            anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom }
            text: su.name
            color: su.selected ? root.text : root.muted
            width: su.width
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideRight
            font.pixelSize: root.px(su.selected ? 22 : 14)
            font.weight: su.selected ? Font.DemiBold : Font.Normal
        }
        MouseArea { id: suMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: su.clicked() }
    }

    // Sleep / Restart / Shut down: labelled pills, round icons, or text buttons
    component PowerButtons: Repeater {
        id: pb
        property bool pill: false
        property bool round: false
        property bool compact: false  // icons only, except "Shut down"
        model: [
            { icon: "icons/sleep.svg", label: qsTr("Sleep"), can: sddm.canSuspend, act: "suspend" },
            { icon: "icons/restart.svg", label: qsTr("Restart"), can: sddm.canReboot, act: "reboot" },
            { icon: "icons/power.svg", label: qsTr("Shut down"), can: sddm.canPowerOff, act: "powerOff" }
        ]
        delegate: Rectangle {
            id: btn
            required property var modelData
            readonly property bool showLabel: !pb.round && !(pb.compact && modelData.act !== "powerOff")
            visible: !!modelData.can
            implicitWidth: pb.round ? root.px(44) : btnRow.implicitWidth + root.px(pb.pill ? 30 : 12)
            implicitHeight: root.px(pb.round ? 44 : 40)
            width: implicitWidth
            height: implicitHeight
            radius: height / 2
            color: btnMouse.containsMouse ? Qt.rgba(0.91, 0.95, 0.95, 0.12)
                 : (pb.pill || pb.round ? Qt.rgba(0.08, 0.14, 0.16, 0.55) : "transparent")
            border.color: pb.pill || pb.round ? Qt.rgba(0.91, 0.95, 0.95, 0.14) : "transparent"
            RowLayout {
                id: btnRow
                anchors.centerIn: parent
                spacing: root.px(8)
                Icon { source: btn.modelData.icon; size: 17 }
                Label { visible: btn.showLabel; text: btn.modelData.label; color: root.muted; font.pixelSize: root.px(13) }
            }
            MouseArea {
                id: btnMouse
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onClicked: btn.modelData.act === "suspend" ? sddm.suspend() : btn.modelData.act === "reboot" ? sddm.reboot() : sddm.powerOff()
            }
            ToolTip.visible: !btn.showLabel && btnMouse.containsMouse
            ToolTip.text: modelData.label
        }
    }

    component SessionSelector: Selector {
        icon: "icons/session.svg"
        model: sessionModel
        textRole: "name"
        currentIndex: root.sessionIndex
        onActivated: index => root.sessionIndex = index
        visible: sessionModel.rowCount() > 1
    }

    component KeyboardSelector: Selector {
        icon: "icons/keyboard.svg"
        model: keyboard.layouts
        textRole: "shortName"
        currentIndex: keyboard.currentLayout
        onActivated: index => keyboard.currentLayout = index
        visible: keyboard.layouts.length > 1
    }

    component Selector: ComboBox {
        id: combo
        property url icon
        property bool plain: false
        implicitHeight: root.px(plain ? 32 : 34)
        implicitWidth: contentItem.implicitWidth + root.px(plain ? 50 : 62)
        font.pixelSize: root.px(13)
        leftPadding: root.px(plain ? 26 : 36)
        contentItem: Label {
            text: combo.displayText
            color: root.muted
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            font: combo.font
        }
        background: Rectangle {
            radius: height / 2
            color: combo.hovered ? Qt.rgba(0.91, 0.95, 0.95, 0.10) : (combo.plain ? "transparent" : Qt.rgba(0.08, 0.14, 0.16, 0.55))
            border.color: combo.plain ? "transparent" : Qt.rgba(0.91, 0.95, 0.95, 0.12)
            Icon {
                anchors { left: parent.left; leftMargin: root.px(combo.plain ? 4 : 12); verticalCenter: parent.verticalCenter }
                source: combo.icon
                size: 15
            }
        }
        indicator: Label {
            x: combo.width - width - root.px(12)
            anchors.verticalCenter: parent.verticalCenter
            text: "▾"
            color: root.muted
            font.pixelSize: root.px(11)
        }
        popup: Popup {
            y: combo.y > root.height / 2 ? -implicitHeight - 6 : combo.height + 6
            width: Math.max(combo.width, root.px(200))
            padding: 6
            implicitHeight: contentItem.implicitHeight + 12
            background: Rectangle { radius: root.px(10); color: root.surface; border.color: root.line }
            contentItem: ListView {
                implicitHeight: contentHeight
                clip: true
                model: combo.popup.visible ? combo.delegateModel : null
                currentIndex: combo.highlightedIndex
            }
        }
        delegate: ItemDelegate {
            required property int index
            width: ListView.view ? ListView.view.width : 200
            highlighted: combo.highlightedIndex === index
            contentItem: Label {
                text: combo.textAt(index)
                color: index === combo.currentIndex ? root.teal : root.text
                font.pixelSize: root.px(13)
            }
            background: Rectangle { radius: 6; color: highlighted ? Qt.rgba(0.19, 0.78, 0.74, 0.16) : "transparent" }
        }
    }
}
