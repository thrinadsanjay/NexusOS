import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

// Site information: connection, permission tiles (click to change), tracker blocking, cookies.
Popover {
    id: panel
    property var window
    property var tab: null
    property var s: ({})
    property var cookies: ({ count: 0, bytes: 0 })
    width: 400
    padding: 0
    function openFor(t) { tab = t; refresh(); open() }
    function refresh() {
        if (!tab) return
        s = Browser.siteSettings(tab.address)
        cookies = Browser.cookiesFor(tab.address, tab.isPrivate)
    }
    Connections { target: Browser; function onCookiesChanged() { if (panel.opened) panel.cookies = Browser.cookiesFor(panel.tab.address, panel.tab.isPrivate) } function onSiteSettingsChanged() { if (panel.opened) panel.refresh() } }
    function kb(n) { return n < 1000 ? n + " B" : Math.round(n / 1000) + " KB" }
    contentItem: Column {
        padding: 18; spacing: 14
        Item {
            width: panel.width - 36; height: 44
            Icon { id: lockIcon; name: panel.tab && panel.tab.secure ? "lock" : "unlock"; size: 22; color: panel.tab && panel.tab.secure ? Theme.c.positive : Theme.c.warning; anchors.verticalCenter: parent.verticalCenter }
            Column {
                anchors.left: lockIcon.right; anchors.leftMargin: 12; anchors.right: closeBtn.left; anchors.verticalCenter: parent.verticalCenter
                Text { width: parent.width; text: panel.tab ? Browser.hostOf(panel.tab.address) : ""; elide: Text.ElideMiddle; color: Theme.c.text; font.pixelSize: 16; font.weight: Font.Bold }
                Text {
                    text: panel.tab && panel.tab.secure ? "✓ Secure connection" : "Not secure: what you send can be read"
                    color: panel.tab && panel.tab.secure ? Theme.c.positive : Theme.c.warning; font.pixelSize: 13
                }
            }
            IconButton { id: closeBtn; anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; implicitWidth: 30; implicitHeight: 30; iconSize: 16; iconName: "close"; onClicked: panel.close() }
        }
        Rectangle { width: panel.width - 36; height: 1; color: Theme.c.border }
        Text { text: "PERMISSIONS · TAP TO CHANGE"; color: Theme.c.textSecondary; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 0.8 }
        Grid {
            columns: 2; columnSpacing: 8; rowSpacing: 8
            Repeater {
                model: [{ k: "camera", l: "Camera", i: "video" }, { k: "microphone", l: "Microphone", i: "mic" }, { k: "location", l: "Location", i: "location" },
                        { k: "notifications", l: "Notifications", i: "bell" }, { k: "popups", l: "Pop-ups", i: "popup" }, { k: "screen", l: "Screen sharing", i: "screen" }]
                delegate: Tile {
                    required property var modelData
                    width: (panel.width - 36 - 8) / 2
                    iconName: modelData.i; label: modelData.l
                    value: panel.s[modelData.k] || "ask"
                    onCycled: next => { Browser.setSiteSetting(panel.tab.address, modelData.k, next); panel.refresh() }
                }
            }
        }
        Rectangle { width: panel.width - 36; height: 1; color: Theme.c.border }
        Item {
            width: panel.width - 36; height: 30
            Icon { id: sh; name: "shield"; size: 18; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.left: sh.right; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter; textFormat: Text.StyledText
                text: "Block trackers" + (panel.tab ? ' <font color="' + Theme.c.textSecondary + '">· ' + panel.tab.blocked + " blocked</font>" : "")
                color: Theme.c.text; font.pixelSize: 14
            }
            Toggle {
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                checked: Browser.settings.block_trackers && panel.s.trackers !== "allow"
                enabled: Browser.settings.block_trackers
                onToggled: on => { Browser.setSiteSetting(panel.tab.address, "trackers", on ? "block" : "allow"); panel.refresh(); panel.tab.reload(false) }
            }
        }
        Item {
            width: panel.width - 36; height: 30
            Icon { id: ck; name: "cookie"; size: 18; anchors.verticalCenter: parent.verticalCenter }
            Text {
                anchors.left: ck.right; anchors.leftMargin: 12; anchors.verticalCenter: parent.verticalCenter; textFormat: Text.StyledText
                text: "Cookies" + ' <font color="' + Theme.c.textSecondary + '">· ' + panel.cookies.count + " · " + panel.kb(panel.cookies.bytes) + "</font>"
                color: Theme.c.text; font.pixelSize: 14
            }
            Text {
                anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
                text: "Clear"; color: Theme.c.accent; font.pixelSize: 14; font.weight: Font.DemiBold
                opacity: panel.cookies.count ? 1 : 0.4
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; enabled: panel.cookies.count > 0; onClicked: { Browser.clearCookies(panel.tab.address, panel.tab.isPrivate); panel.tab.reload(false) } }
            }
        }
        Rectangle { width: panel.width - 36; height: 1; color: Theme.c.border }
        Item {
            width: panel.width - 36; height: 22
            Text {
                text: "All site settings"; color: Theme.c.accent; font.pixelSize: 14; font.weight: Font.DemiBold
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { panel.close(); panel.window.openInternal("settings/sites") } }
            }
            Text {
                anchors.right: parent.right
                text: "Forget this site"; color: Theme.c.accent; font.pixelSize: 14; font.weight: Font.DemiBold
                MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: { Browser.forgetSite(Browser.hostOf(panel.tab.address)); Browser.clearCookies(panel.tab.address, panel.tab.isPrivate); panel.refresh() } }
            }
        }
    }
}
