/*   SPDX-License-Identifier: GPL-3.0-or-later
 *
 *   NexusOS installer: welcome page (Calamares "welcomeq" module, loaded from the branding
 *   directory). Original NexusOS design; uses the module's config object (languages,
 *   requirements, links) and the Calamares Branding singleton.
 */
import io.calamares.ui 1.0

import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Page {
    id: page

    // NexusOS palette (desktop, Plymouth and the installer sidebar)
    readonly property color base: "#0B171B"
    readonly property color surface: "#12262C"
    readonly property color line: "#1F3A40"
    readonly property color text: "#E8F1F2"
    readonly property color muted: "#9DB3B7"
    readonly property color teal: "#31C6BD"
    readonly property color amber: "#E0A341"
    readonly property color red: "#E86A6A"
    readonly property color copper: "#C47750"

    readonly property var reqs: config.requirementsModel
    readonly property bool checking: checks.count === 0  // the checks fill the list when they finish
    readonly property bool blocked: !checking && !reqs.satisfiedMandatory
    readonly property bool warnings: !checking && reqs.satisfiedMandatory && !reqs.satisfiedRequirements
    readonly property color stateColor: checking ? muted : (blocked ? red : (warnings ? amber : teal))

    // Short labels for passed checks (Calamares' own texts are sentence fragments such as
    // "is plugged in to a power source")
    function passed(name, fallback) {
        switch (name) {
        case "storage": return qsTr("Enough disk space");
        case "ram": return qsTr("Enough memory");
        case "power": return qsTr("Connected to a power source");
        case "internet": return qsTr("Connected to the Internet");
        case "root": return qsTr("Running with administrator rights");
        case "screen": return qsTr("Screen size is fine");
        }
        return fallback;
    }

    // What an unmet requirement means for the user, and what to do about it
    function hint(name, mandatory) {
        switch (name) {
        case "internet":
            return qsTr("Optional. NexusOS installs completely offline; updates and extra packages can be downloaded later.");
        case "power":
            return qsTr("Connect the power adapter so the computer does not run out of battery during the installation.");
        case "storage":
            return qsTr("NexusOS needs at least 25 GB on the disk you install to (more for containers and AI models).");
        case "ram":
            return mandatory ? qsTr("This computer has too little memory to run NexusOS.")
                             : qsTr("NexusOS runs with less memory, but the desktop and containers will be slower.");
        case "root":
            return qsTr("Start the installer with the Install NexusOS icon on the desktop.");
        case "screen":
            return qsTr("The screen is small: some pages may need scrolling.");
        }
        return "";
    }

    background: Rectangle {
        gradient: Gradient {
            GradientStop { position: 0.0; color: "#10232A" }
            GradientStop { position: 1.0; color: page.base }
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 48
        anchors.rightMargin: 48
        anchors.topMargin: 32
        anchors.bottomMargin: 20
        spacing: 0

        // ------------------------------------------------------------------ hero
        Image {
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: Math.min(380, page.width * 0.55)
            Layout.preferredHeight: Layout.preferredWidth * 200 / 880
            source: "file:" + Branding.imagePath(Branding.ProductWelcome)
            sourceSize.width: 760
            fillMode: Image.PreserveAspectFit
            smooth: true
        }
        Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 22
            text: qsTr("Welcome to %1").arg(Branding.string(Branding.ShortProductName))
            color: page.text
            font.pixelSize: 28
            font.weight: Font.DemiBold
        }
        Label {
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 8
            Layout.maximumWidth: 620
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.WordWrap
            text: qsTr("This installer sets up %1 on your computer in a few steps. Nothing on your disks is changed until you confirm the summary.")
                  .arg(Branding.string(Branding.VersionedName))
            color: page.muted
            font.pixelSize: 14
            lineHeight: 1.2
        }

        // ------------------------------------------------------------------ readiness
        Rectangle {
            Layout.fillWidth: true
            Layout.maximumWidth: 720
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 26
            implicitHeight: statusRow.implicitHeight + 28
            radius: 10
            color: page.surface
            border.color: Qt.rgba(page.stateColor.r, page.stateColor.g, page.stateColor.b, 0.55)
            border.width: 1

            Rectangle {  // accent bar
                width: 4
                radius: 2
                anchors { left: parent.left; top: parent.top; bottom: parent.bottom; margins: 8 }
                color: page.stateColor
            }
            RowLayout {
                id: statusRow
                anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                anchors.leftMargin: 26
                anchors.rightMargin: 18
                spacing: 14
                StateBadge {
                    kind: page.checking ? "busy" : (page.blocked ? "error" : (page.warnings ? "warning" : "ok"))
                    size: 30
                }
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 2
                    Label {
                        text: page.checking ? qsTr("Checking this computer…")
                            : page.blocked ? qsTr("NexusOS cannot be installed on this computer")
                            : page.warnings ? qsTr("Ready to install")
                            : qsTr("This computer is ready for NexusOS")
                        color: page.text
                        font.pixelSize: 16
                        font.weight: Font.DemiBold
                    }
                    Label {
                        Layout.fillWidth: true
                        wrapMode: Text.WordWrap
                        text: page.checking ? (page.reqs.progressMessage || qsTr("Memory, disk space, power and network are checked."))
                            : page.blocked ? qsTr("Resolve the items marked in red below, then start the installer again.")
                            : page.warnings ? qsTr("Some recommendations are not met. You can continue; see the notes below.")
                            : qsTr("All checks passed. Choose your language and press Next.")
                        color: page.muted
                        font.pixelSize: 13
                    }
                }
            }
        }

        // ------------------------------------------------------------------ checks
        ListView {
            id: checks
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.maximumWidth: 720
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: 12
            Layout.minimumHeight: 60
            clip: true
            spacing: 4
            model: page.reqs
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

            delegate: Rectangle {
                width: ListView.view.width
                implicitHeight: row.implicitHeight + (satisfied ? 8 : 16)
                radius: 8
                color: satisfied ? "transparent" : Qt.rgba(1, 1, 1, 0.03)
                border.color: satisfied ? "transparent" : page.line

                RowLayout {
                    id: row
                    anchors { left: parent.left; right: parent.right; verticalCenter: parent.verticalCenter }
                    anchors.leftMargin: 14
                    anchors.rightMargin: 14
                    spacing: 12
                    StateBadge {
                        Layout.alignment: Qt.AlignTop
                        Layout.topMargin: 1
                        kind: satisfied ? "ok" : (mandatory ? "error" : "warning")
                        size: 20
                    }
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 2
                        Label {
                            Layout.fillWidth: true
                            wrapMode: Text.WordWrap
                            text: satisfied ? page.passed(name, details) : negatedText
                            color: satisfied ? page.muted : page.text
                            font.pixelSize: 14
                            font.weight: satisfied ? Font.Normal : Font.Medium
                        }
                        Label {
                            Layout.fillWidth: true
                            visible: !satisfied && text !== ""
                            wrapMode: Text.WordWrap
                            text: page.hint(name, mandatory)
                            color: page.muted
                            font.pixelSize: 12
                        }
                    }
                }
            }
        }

        // ------------------------------------------------------------------ language and links
        Rectangle {
            Layout.fillWidth: true
            Layout.topMargin: 12
            implicitHeight: 1
            color: page.line
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.topMargin: 14
            spacing: 12

            Label {
                text: qsTr("Language")
                color: page.muted
                font.pixelSize: 13
            }
            ComboBox {
                id: languages
                Layout.preferredWidth: 280
                textRole: "label"
                model: config.languagesModel
                currentIndex: config.localeIndex
                onActivated: config.localeIndex = currentIndex
            }
            Item { Layout.fillWidth: true }
            LinkButton {
                text: qsTr("Support")
                url: config.supportUrl
            }
            LinkButton {
                text: qsTr("Known issues")
                url: config.knownIssuesUrl
            }
            LinkButton {
                text: qsTr("Release notes")
                url: config.releaseNotesUrl
            }
        }
    }

    // ---------------------------------------------------------------------- components
    // Round status badge: ok (teal check), warning (amber !), error (red ×), busy (spinner)
    component StateBadge: Item {
        property string kind: "ok"
        property int size: 20
        readonly property color tint: kind === "ok" ? page.teal : kind === "warning" ? page.amber
                                    : kind === "error" ? page.red : page.muted
        implicitWidth: size
        implicitHeight: size

        BusyIndicator {
            anchors.fill: parent
            visible: kind === "busy"
            running: visible
        }
        Rectangle {
            anchors.fill: parent
            visible: kind !== "busy"
            radius: width / 2
            color: Qt.rgba(tint.r, tint.g, tint.b, 0.16)
            border.color: tint
            border.width: 1.5
            Label {
                anchors.centerIn: parent
                text: kind === "ok" ? "✓" : kind === "warning" ? "!" : "✕"
                color: tint
                font.pixelSize: Math.round(size * 0.58)
                font.weight: Font.Bold
            }
        }
    }

    component LinkButton: Label {
        property string url
        visible: url !== ""
        color: mouse.containsMouse ? page.text : page.teal
        font.pixelSize: 13
        font.underline: mouse.containsMouse
        MouseArea {
            id: mouse
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: Qt.openUrlExternally(parent.url)
        }
    }
}
