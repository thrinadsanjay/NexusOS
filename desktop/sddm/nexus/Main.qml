/*   SPDX-License-Identifier: GPL-2.0-or-later
 *
 *   NexusOS login screen (SDDM greeter theme "nexus"). Original NexusOS design.
 *   Uses only SDDM's documented theme API: sddm, userModel, sessionModel, keyboard, config.
 */
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: root
    width: 1280
    height: 800
    color: base

    // NexusOS palette (desktop, Plymouth, installer)
    readonly property color base: "#0B171B"
    readonly property color surface: "#12262C"
    readonly property color line: "#1F3A40"
    readonly property color text: "#E8F1F2"
    readonly property color muted: "#9DB3B7"
    readonly property color teal: "#31C6BD"
    readonly property color amber: "#E0A341"
    readonly property color red: "#E86A6A"

    property int userIndex: userModel.lastIndex >= 0 ? userModel.lastIndex : 0
    property bool otherUser: userModel.count === 0  // type a user name instead of picking one
    property string message: ""
    property bool busy: false

    function userData(role) {
        // read from the invisible user list (count: re-evaluated when the users arrive)
        const item = userRepeater.count > 0 ? userRepeater.itemAt(root.userIndex) : null
        return item && item[role] ? String(item[role]) : ""
    }
    readonly property string selectedLogin: otherUser ? loginField.text : userData("login")
    readonly property string selectedName: otherUser ? qsTr("Other user") : (userData("realName") || userData("login"))

    function fileUrl(path) {  // SDDM gives some paths as plain paths and some as file:// URLs
        if (!path)
            return ""
        return path.startsWith("/") ? "file://" + path : path
    }

    function login() {
        if (selectedLogin === "" || busy)
            return
        busy = true
        message = ""
        sddm.login(selectedLogin, password.text, session.currentIndex)
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            root.busy = false
            root.message = qsTr("The password is not correct. Try again.")
            password.selectAll()
            password.forceActiveFocus()
            shake.start()
        }
        function onLoginSucceeded() {
            root.message = ""
            card.opacity = 0
        }
    }

    // Invisible list of the users: gives the selected user's name, real name and picture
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

    // ------------------------------------------------------------------ background
    Image {
        id: wallpaper
        anchors.fill: parent
        source: root.fileUrl(config.background)
        fillMode: Image.PreserveAspectCrop
        asynchronous: false
        smooth: true
    }
    Rectangle {  // keeps the card readable on any wallpaper (and the gradient when there is none)
        anchors.fill: parent
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: wallpaper.status === Image.Ready ? Qt.rgba(0.04, 0.09, 0.11, 0.35) : "#10232A" }
            GradientStop { position: 0.5; color: wallpaper.status === Image.Ready ? Qt.rgba(0.04, 0.09, 0.11, 0.55) : root.base }
            GradientStop { position: 1.0; color: wallpaper.status === Image.Ready ? Qt.rgba(0.04, 0.09, 0.11, 0.35) : "#10232A" }
        }
    }

    // ------------------------------------------------------------------ top bar
    RowLayout {
        anchors { left: parent.left; right: parent.right; top: parent.top; margins: 24 }
        spacing: 14
        Image {
            id: logo
            source: root.fileUrl(config.logo)
            sourceSize.height: 48
            Layout.preferredHeight: 48
            fillMode: Image.PreserveAspectFit
            visible: status === Image.Ready
        }
        Label {
            visible: !logo.visible
            text: "Nexus<font color='#31C6BD'>OS</font>"
            textFormat: Text.StyledText
            color: root.text
            font.pixelSize: 22
            font.weight: Font.DemiBold
        }
        Item { Layout.fillWidth: true }
        Label {
            text: sddm.hostName
            color: root.muted
            font.pixelSize: 14
        }
    }

    // ------------------------------------------------------------------ clock and login card
    ColumnLayout {
        id: centre
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: -20
        spacing: 0

        Label {
            id: clock
            Layout.alignment: Qt.AlignHCenter
            color: root.text
            font.pixelSize: 64
            font.weight: Font.Light
            text: Qt.formatTime(new Date(), config.clockFormat || "hh:mm")
        }
        Label {
            id: date
            Layout.alignment: Qt.AlignHCenter
            Layout.bottomMargin: 26
            color: root.muted
            font.pixelSize: 16
            text: Qt.formatDate(new Date(), "dddd, d MMMM yyyy")
        }
        Timer {
            interval: 1000
            running: true
            repeat: true
            onTriggered: {
                clock.text = Qt.formatTime(new Date(), config.clockFormat || "hh:mm")
                date.text = Qt.formatDate(new Date(), "dddd, d MMMM yyyy")
            }
        }

        Rectangle {
            id: card
            Layout.alignment: Qt.AlignHCenter
            implicitWidth: 380
            implicitHeight: cardColumn.implicitHeight + 56
            radius: 16
            color: Qt.rgba(0.07, 0.15, 0.17, 0.86)
            border.color: root.line
            border.width: 1
            Behavior on opacity { NumberAnimation { duration: 250 } }

            Rectangle {  // teal accent along the top edge
                anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 24; rightMargin: 24 }
                height: 2
                radius: 1
                color: root.teal
                opacity: 0.8
            }

            ColumnLayout {
                id: cardColumn
                anchors { left: parent.left; right: parent.right; top: parent.top; margins: 28 }
                spacing: 0

                // avatar: the user's picture, else the initial in a teal ring
                Rectangle {
                    Layout.alignment: Qt.AlignHCenter
                    width: 88
                    height: 88
                    radius: 44
                    color: Qt.rgba(0.19, 0.78, 0.74, 0.12)
                    border.color: root.teal
                    border.width: 2
                    clip: true
                    Image {
                        id: face
                        anchors.fill: parent
                        anchors.margins: 3
                        // SDDM's generic silhouette (no picture set) is replaced by the initial
                        source: root.otherUser || root.userData("icon").indexOf("/sddm/faces/.face.icon") >= 0
                                ? "" : root.fileUrl(root.userData("icon"))
                        fillMode: Image.PreserveAspectCrop
                        visible: status === Image.Ready
                    }
                    Label {
                        anchors.centerIn: parent
                        visible: !face.visible && !root.otherUser && root.selectedName !== ""
                        text: root.selectedName.charAt(0).toUpperCase()
                        color: root.teal
                        font.pixelSize: 38
                        font.weight: Font.DemiBold
                    }
                    Image {
                        anchors.centerIn: parent
                        visible: root.otherUser
                        source: "icons/user.svg"
                        sourceSize: Qt.size(40, 40)
                        opacity: 0.8
                    }
                }

                Label {
                    id: nameLabel
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 14
                    text: root.selectedName
                    color: root.text
                    font.pixelSize: 20
                    font.weight: Font.DemiBold
                }

                TextField {
                    id: loginField
                    Layout.fillWidth: true
                    Layout.topMargin: 12
                    visible: root.otherUser
                    placeholderText: qsTr("User name")
                    color: root.text
                    placeholderTextColor: root.muted
                    font.pixelSize: 15
                    leftPadding: 14
                    implicitHeight: 42
                    background: Rectangle {
                        radius: 10
                        color: Qt.rgba(0.04, 0.09, 0.11, 0.85)
                        border.color: loginField.activeFocus ? root.teal : root.line
                        border.width: loginField.activeFocus ? 2 : 1
                    }
                    onAccepted: password.forceActiveFocus()
                }

                // password and the sign-in arrow; its centre sits about 50 px under the name
                Item {
                    Layout.fillWidth: true
                    Layout.topMargin: 12
                    implicitHeight: 42
                    TextField {
                        id: password
                        anchors.fill: parent
                        echoMode: TextInput.Password
                        passwordCharacter: "•"
                        placeholderText: qsTr("Password")
                        color: root.text
                        placeholderTextColor: root.muted
                        font.pixelSize: 15
                        leftPadding: 14
                        rightPadding: 48
                        enabled: !root.busy
                        focus: true
                        background: Rectangle {
                            radius: 10
                            color: Qt.rgba(0.04, 0.09, 0.11, 0.85)
                            border.color: root.message !== "" ? root.red : (password.activeFocus ? root.teal : root.line)
                            border.width: password.activeFocus || root.message !== "" ? 2 : 1
                        }
                        onAccepted: root.login()
                        onTextEdited: root.message = ""
                        Keys.onEscapePressed: text = ""
                    }
                    Rectangle {
                        id: go
                        anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: 5 }
                        width: 32
                        height: 32
                        radius: 8
                        color: goMouse.containsMouse ? Qt.lighter(root.teal, 1.15) : root.teal
                        opacity: root.busy ? 0.5 : 1
                        Image {
                            anchors.centerIn: parent
                            source: "icons/arrow.svg"
                            sourceSize: Qt.size(18, 18)
                        }
                        MouseArea {
                            id: goMouse
                            anchors.fill: parent
                            hoverEnabled: true
                            cursorShape: Qt.PointingHandCursor
                            onClicked: root.login()
                        }
                    }
                    transform: Translate { id: shakeX }
                    SequentialAnimation {
                        id: shake
                        NumberAnimation { target: shakeX; property: "x"; from: 0; to: -10; duration: 50 }
                        NumberAnimation { target: shakeX; property: "x"; from: -10; to: 10; duration: 80 }
                        NumberAnimation { target: shakeX; property: "x"; from: 10; to: -6; duration: 70 }
                        NumberAnimation { target: shakeX; property: "x"; from: -6; to: 0; duration: 60 }
                    }
                }

                Label {
                    Layout.fillWidth: true
                    Layout.topMargin: 10
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    text: root.busy ? qsTr("Signing in…")
                        : root.message !== "" ? root.message
                        : keyboard.capsLock ? qsTr("Caps Lock is on")
                        : ""
                    visible: text !== ""
                    color: root.message !== "" ? root.red : (keyboard.capsLock && !root.busy ? root.amber : root.muted)
                    font.pixelSize: 13
                }

                // other users on this computer, and typing a user name
                Flow {
                    Layout.alignment: Qt.AlignHCenter
                    Layout.topMargin: 16
                    Layout.maximumWidth: 324
                    spacing: 8
                    visible: userModel.count > 1 || (userModel.count > 0 && root.otherUser)
                    Repeater {
                        model: userModel
                        delegate: Chip {
                            required property int index
                            required property string name
                            required property string realName
                            visible: root.otherUser || index !== root.userIndex
                            text: realName || name
                            onClicked: {
                                root.otherUser = false
                                root.userIndex = index
                                root.message = ""
                                password.text = ""
                                password.forceActiveFocus()
                            }
                        }
                    }
                    Chip {
                        visible: !root.otherUser
                        text: qsTr("Other user…")
                        onClicked: {
                            root.otherUser = true
                            root.message = ""
                            password.text = ""
                            loginField.forceActiveFocus()
                        }
                    }
                }
            }
        }
    }

    // ------------------------------------------------------------------ bottom bar
    RowLayout {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 24 }
        spacing: 10

        Item { Layout.fillWidth: true }

        Selector {
            id: session
            icon: "icons/session.svg"
            model: sessionModel
            textRole: "name"
            currentIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
            visible: sessionModel.rowCount() > 1
        }
        Selector {
            icon: "icons/keyboard.svg"
            model: keyboard.layouts
            textRole: "shortName"
            currentIndex: keyboard.currentLayout
            onActivated: keyboard.currentLayout = currentIndex
            visible: keyboard.layouts.length > 1
        }
        Item { width: 12 }
        PowerButton {
            icon: "icons/sleep.svg"
            text: qsTr("Sleep")
            visible: sddm.canSuspend
            onClicked: sddm.suspend()
        }
        PowerButton {
            icon: "icons/restart.svg"
            text: qsTr("Restart")
            visible: sddm.canReboot
            onClicked: sddm.reboot()
        }
        PowerButton {
            icon: "icons/power.svg"
            text: qsTr("Shut down")
            visible: sddm.canPowerOff
            onClicked: sddm.powerOff()
        }
    }

    Component.onCompleted: (otherUser ? loginField : password).forceActiveFocus()

    // ---------------------------------------------------------------------- components
    component Chip: Rectangle {
        id: chip
        property alias text: chipLabel.text
        signal clicked()
        implicitWidth: chipLabel.implicitWidth + 24
        implicitHeight: 28
        radius: 14
        color: chipMouse.containsMouse ? Qt.rgba(0.19, 0.78, 0.74, 0.18) : Qt.rgba(1, 1, 1, 0.05)
        border.color: root.line
        Label {
            id: chipLabel
            anchors.centerIn: parent
            color: root.text
            font.pixelSize: 13
        }
        MouseArea {
            id: chipMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: chip.clicked()
        }
    }

    component PowerButton: Rectangle {
        id: button
        property alias text: buttonLabel.text
        property alias icon: buttonIcon.source
        signal clicked()
        implicitWidth: buttonRow.implicitWidth + 20
        implicitHeight: 36
        radius: 10
        color: buttonMouse.containsMouse ? Qt.rgba(1, 1, 1, 0.08) : "transparent"
        RowLayout {
            id: buttonRow
            anchors.centerIn: parent
            spacing: 8
            Image {
                id: buttonIcon
                sourceSize: Qt.size(18, 18)
                opacity: 0.85
            }
            Label {
                id: buttonLabel
                color: root.muted
                font.pixelSize: 13
            }
        }
        MouseArea {
            id: buttonMouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: button.clicked()
        }
    }

    component Selector: ComboBox {
        id: combo
        property url icon
        implicitHeight: 36
        implicitWidth: Math.max(140, contentItem.implicitWidth + 64)
        font.pixelSize: 13
        leftPadding: 36
        contentItem: Label {
            text: combo.displayText
            color: root.muted
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            font: combo.font
        }
        background: Rectangle {
            radius: 10
            color: combo.hovered ? Qt.rgba(1, 1, 1, 0.08) : Qt.rgba(0.04, 0.09, 0.11, 0.6)
            border.color: root.line
            Image {
                anchors { left: parent.left; leftMargin: 10; verticalCenter: parent.verticalCenter }
                source: combo.icon
                sourceSize: Qt.size(18, 18)
                opacity: 0.85
            }
        }
        indicator: Label {
            x: combo.width - width - 12
            anchors.verticalCenter: parent.verticalCenter
            text: "▾"
            color: root.muted
        }
        popup: Popup {
            y: -implicitHeight - 6
            width: Math.max(combo.width, 200)
            padding: 6
            implicitHeight: contentItem.implicitHeight + 12
            background: Rectangle {
                radius: 10
                color: root.surface
                border.color: root.line
            }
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
                font.pixelSize: 13
            }
            background: Rectangle {
                radius: 6
                color: highlighted ? Qt.rgba(0.19, 0.78, 0.74, 0.16) : "transparent"
            }
        }
    }
}
