import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

Rectangle {
    id: page
    property var tab
    color: Theme.c.background
    gradient: Gradient {
        GradientStop { position: 0; color: Qt.tint(Theme.c.background, Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, Theme.dark ? 0.08 : 0.05)) }
        GradientStop { position: 0.45; color: Theme.c.background }
    }
    function fmt(n) { return Number(n).toLocaleString(Qt.locale(), "f", 0) }
    B.ScrollView {
        anchors.fill: parent
        contentWidth: availableWidth
        Column {
            id: col
            width: Math.min(820, page.width - 60)
            x: (page.width - width) / 2
            topPadding: Math.max(40, page.height * 0.12); spacing: 0; bottomPadding: 40
            Logo { size: 84; anchors.horizontalCenter: parent.horizontalCenter }
            Item { width: 1; height: 18 }
            Text { anchors.horizontalCenter: parent.horizontalCenter; text: "Nexus Browser"; color: Theme.c.text; font.pixelSize: 30; font.weight: Font.Bold }
            Item { width: 1; height: 26 }
            Rectangle {
                width: parent.width; height: 54; radius: 27
                color: Theme.c.surface; border.color: search.activeFocus ? Theme.c.accent : Theme.c.border
                Icon { x: 22; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 20 }
                B.TextField {
                    id: search
                    anchors.left: parent.left; anchors.leftMargin: 52; anchors.right: hint.left; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter
                    placeholderText: "Search with " + Browser.engineName + " or type an address"
                    placeholderTextColor: Theme.c.textSecondary
                    color: Theme.c.text; font.pixelSize: 16; background: null
                    onAccepted: if (text.trim()) page.tab.win.go(text)
                    Component.onCompleted: forceActiveFocus()
                }
                Text { id: hint; anchors.right: parent.right; anchors.rightMargin: 22; anchors.verticalCenter: parent.verticalCenter; text: "Ctrl L"; color: Theme.c.textSecondary; font.pixelSize: 13 }
            }
            Item { width: 1; height: 34 }
            Flow {
                id: sites
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width, (Browser.topSites.length + 1) * 118)
                spacing: 14
                Repeater {
                    model: Browser.topSites
                    delegate: Column {
                        required property var modelData
                        width: 104; spacing: 8
                        Rectangle {
                            width: 68; height: 68; radius: 18; anchors.horizontalCenter: parent.horizontalCenter
                            color: tma.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface; border.color: Theme.c.border
                            Favicon { anchors.centerIn: parent; size: 30; title: modelData.title; url: modelData.url }
                            Icon { visible: modelData.pinned; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 5; name: "pin"; size: 11 }
                            MouseArea {
                                id: tma; anchors.fill: parent; hoverEnabled: true; acceptedButtons: Qt.LeftButton | Qt.RightButton | Qt.MiddleButton; cursorShape: Qt.PointingHandCursor
                                onClicked: m => {
                                    if (m.button === Qt.RightButton) { siteMenu.site = modelData; siteMenu.popup() }
                                    else if (m.button === Qt.MiddleButton) page.tab.win.openTab(modelData.url, true)
                                    else page.tab.navigate(modelData.url)
                                }
                            }
                        }
                        Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: modelData.title; elide: Text.ElideRight; maximumLineCount: 2; wrapMode: Text.Wrap; color: Theme.c.textSecondary; font.pixelSize: 13 }
                    }
                }
                Column {
                    width: 104; spacing: 8
                    Rectangle {
                        width: 68; height: 68; radius: 18; anchors.horizontalCenter: parent.horizontalCenter
                        color: ama.containsMouse ? Theme.c.surfaceElevated : Theme.c.surface; border.color: Theme.c.border
                        Icon { anchors.centerIn: parent; name: "plus"; size: 22 }
                        MouseArea { id: ama; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: addDialog.open() }
                    }
                    Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Add"; color: Theme.c.textSecondary; font.pixelSize: 13 }
                }
            }
            Item { width: 1; height: 34 }
            // ---- Nexus Applications ----
            Column {
                width: parent.width; spacing: 12
                visible: Browser.nexusApps.length > 0 && Browser.settings.show_nexus_apps
                Item {
                    width: parent.width; height: 20
                    Text { text: "NEXUS APPLICATIONS"; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1 }
                    Text { anchors.right: parent.right; text: "Open Nexus Applications"; color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Browser.openCommandCenter() } }
                }
                Grid {
                    columns: 3; columnSpacing: 12; rowSpacing: 12
                    Repeater {
                        model: Browser.nexusApps.slice(0, 6)
                        delegate: Rectangle {
                            required property var modelData
                            width: (col.width - 24) / 3; height: 64; radius: 12
                            color: nma.containsMouse && modelData.url ? Theme.c.surfaceElevated : Theme.c.surface; border.color: Theme.c.border
                            Rectangle { x: 14; width: 38; height: 38; radius: 10; anchors.verticalCenter: parent.verticalCenter; color: Theme.c.backgroundSecondary
                                Icon { anchors.centerIn: parent; name: "apps"; size: 18; color: Theme.c.accent } }
                            Column {
                                x: 64; width: parent.width - 96; anchors.verticalCenter: parent.verticalCenter
                                Text { width: parent.width; text: modelData.name; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                                Text { width: parent.width; text: modelData.running === false ? "not running" : modelData.address; elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 12 }
                            }
                            Rectangle { anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; width: 8; height: 8; radius: 4
                                color: modelData.running === true ? Theme.c.positive : Theme.c.textSecondary; opacity: modelData.running === null ? 0 : 1 }
                            MouseArea { id: nma; anchors.fill: parent; hoverEnabled: true; enabled: !!modelData.url && modelData.running !== false; cursorShape: Qt.PointingHandCursor; onClicked: page.tab.navigate(modelData.url) }
                        }
                    }
                }
                Item { width: 1; height: 16 }
            }
            // ---- protection ----
            Column {
                width: parent.width; spacing: 12
                Item {
                    width: parent.width; height: 20
                    Text { text: "PROTECTION THIS WEEK"; color: Theme.c.textSecondary; font.pixelSize: 12; font.weight: Font.Bold; font.letterSpacing: 1 }
                    Text { anchors.right: parent.right; text: "Details"; color: Theme.c.accent; font.pixelSize: 13; font.weight: Font.DemiBold
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: page.tab.navigate("nexus://settings/privacy") } }
                }
                Row {
                    spacing: 12
                    Repeater {
                        model: [{ i: "shield", n: page.fmt(Browser.stats.blocked), l: "trackers and ads blocked" },
                                { i: "lock", n: Browser.stats.https_percent + " %", l: "pages on HTTPS" },
                                { i: "key", n: Browser.passwordsAvailable ? page.fmt(Browser.passwordCount) : "–", l: Browser.passwordsAvailable ? "passwords in KDE Wallet" : "KDE Wallet not available" }]
                        delegate: Rectangle {
                            required property var modelData
                            width: (col.width - 24) / 3; height: 70; radius: 12
                            color: Theme.c.surface; border.color: Theme.c.border
                            Rectangle { x: 14; width: 38; height: 38; radius: 10; anchors.verticalCenter: parent.verticalCenter; color: Theme.c.backgroundSecondary
                                Icon { anchors.centerIn: parent; name: modelData.i; size: 18; color: Theme.c.accent } }
                            Column { x: 64; width: parent.width - 74; anchors.verticalCenter: parent.verticalCenter
                                Text { text: modelData.n; color: Theme.c.text; font.pixelSize: 20; font.weight: Font.Bold }
                                Text { width: parent.width; text: modelData.l; elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 13 } }
                        }
                    }
                }
            }
        }
    }
    StyledMenu {
        id: siteMenu
        property var site: ({})
        B.MenuItem { text: "Open in new tab"; onTriggered: page.tab.win.openTab(siteMenu.site.url, true) }
        B.MenuItem { text: siteMenu.site.pinned ? "Unpin" : "Keep on this page"; onTriggered: siteMenu.site.pinned ? Browser.unpin(siteMenu.site.url) : Browser.pin(siteMenu.site.url, siteMenu.site.title) }
        B.MenuItem { text: "Remove from history"; enabled: !siteMenu.site.pinned; onTriggered: Browser.deleteHistory(siteMenu.site.url) }
    }
    Popover {
        id: addDialog
        anchors.centerIn: parent; width: 380
        contentItem: Column {
            spacing: 10
            Text { text: "Add a site"; color: Theme.c.text; font.pixelSize: 16; font.weight: Font.Bold }
            B.TextField { id: addName; width: 350; placeholderText: "Name"; color: Theme.c.text; placeholderTextColor: Theme.c.textSecondary; background: Rectangle { radius: 8; color: Theme.c.field; border.color: Theme.c.border } }
            B.TextField { id: addUrl; width: 350; placeholderText: "Address, e.g. router.lan"; color: Theme.c.text; placeholderTextColor: Theme.c.textSecondary; background: Rectangle { radius: 8; color: Theme.c.field; border.color: Theme.c.border }
                onAccepted: addBtn.clicked() }
            Row { spacing: 8; anchors.right: parent.right
                Button2 { text: "Cancel"; flat: true; onClicked: addDialog.close() }
                Button2 { id: addBtn; text: "Add"; primary: true; enabled: addUrl.text.trim() !== ""
                    onClicked: { const u = Browser.toUrl(addUrl.text); Browser.pin(u, addName.text.trim() || Browser.hostOf(u)); addName.text = ""; addUrl.text = ""; addDialog.close() } } }
        }
    }
}
