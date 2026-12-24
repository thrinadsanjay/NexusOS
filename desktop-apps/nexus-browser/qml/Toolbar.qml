import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

Rectangle {
    id: bar
    property var window
    property var addressBar
    property alias addressSlot: slot
    readonly property var tab: window ? window.current : null
    readonly property int btn: window && window.compact ? 30 : 36
    height: window && window.compact ? 40 : 50
    color: window && window.isPrivate ? Qt.lighter(window.chromeColor, 1.5) : Theme.c.tabActive
    function toggleBookmark() {
        if (!tab || tab.internal) return
        const id = Browser.toggleBookmark(tab.address, tab.title)
        window.toast.show(id ? "Bookmarked" : "Bookmark removed")
    }
    Row {
        id: leftRow
        anchors.left: parent.left; anchors.leftMargin: 8; anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        IconButton { implicitWidth: bar.btn; implicitHeight: bar.btn; iconName: "back"; tip: "Back (Alt+←)"; enabled: !!bar.tab && bar.tab.canGoBack; onClicked: bar.tab.goBack() }
        IconButton { implicitWidth: bar.btn; implicitHeight: bar.btn; iconName: "forward"; tip: "Forward (Alt+→)"; enabled: !!bar.tab && bar.tab.canGoForward; onClicked: bar.tab.goForward() }
        IconButton {
            implicitWidth: bar.btn; implicitHeight: bar.btn
            iconName: bar.tab && bar.tab.loading ? "close" : "reload"
            tip: bar.tab && bar.tab.loading ? "Stop (Esc)" : "Reload (Ctrl+R)"
            enabled: !!bar.tab && !bar.tab.internal
            onClicked: bar.tab.loading ? bar.tab.stop() : bar.tab.reload(false)
        }
    }
    Item {
        id: slot
        anchors.left: leftRow.right; anchors.leftMargin: 6
        anchors.right: rightRow.left; anchors.rightMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        height: bar.window && bar.window.compact ? 30 : 36
    }
    Row {
        id: rightRow
        anchors.right: parent.right; anchors.rightMargin: 8; anchors.verticalCenter: parent.verticalCenter
        spacing: 2
        Item {
            width: bar.btn; height: bar.btn
            IconButton {
                id: shield
                anchors.fill: parent
                iconName: Browser.settings.block_trackers && bar.tab && !Browser.siteSettings(bar.tab.address).trackers.startsWith("allow") ? "shield" : "shieldOff"
                active: !!bar.tab && bar.tab.blocked > 0
                tip: bar.tab && bar.tab.blocked ? bar.tab.blocked + " trackers and ads blocked on this page" : "Tracker blocking"
                onClicked: sitePanel.openFor(bar.tab)
            }
            Rectangle {
                visible: !!bar.tab && bar.tab.blocked > 0
                anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 1
                width: Math.max(16, cnt.implicitWidth + 8); height: 16; radius: 8
                color: Theme.c.accent
                Text { id: cnt; anchors.centerIn: parent; text: bar.tab ? (bar.tab.blocked > 99 ? "99+" : bar.tab.blocked) : ""; color: Theme.c.textOnAccent; font.pixelSize: 10; font.weight: Font.Bold }
            }
        }
        Item {
            width: bar.btn; height: bar.btn
            IconButton { anchors.fill: parent; iconName: "download"; tip: "Downloads (Ctrl+J)"; active: Browser.activeDownloads > 0; onClicked: downloadsPanel.open() }
            Rectangle {
                visible: Browser.activeDownloads > 0
                anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 2
                width: 14; height: 14; radius: 7; color: Theme.c.accent
                Text { anchors.centerIn: parent; text: Browser.activeDownloads; color: Theme.c.textOnAccent; font.pixelSize: 9; font.weight: Font.Bold }
            }
        }
        IconButton { implicitWidth: bar.btn; implicitHeight: bar.btn; iconName: "bookmarks"; tip: "Bookmarks (Ctrl+Shift+O)"; onClicked: bar.window.openInternal("bookmarks") }
        IconButton {
            implicitWidth: bar.btn; implicitHeight: bar.btn; iconName: "sidebar"
            tip: Browser.settings.tab_layout === "vertical" ? "Tabs on top" : "Tabs on the side"
            active: Browser.settings.tab_layout === "vertical"
            onClicked: Browser.setSetting("tab_layout", Browser.settings.tab_layout === "vertical" ? "horizontal" : "vertical")
        }
        IconButton { id: menuBtn; implicitWidth: bar.btn; implicitHeight: bar.btn; iconName: "menu"; tip: "Menu"; onClicked: mainMenu.open() }
    }
    SitePanel { id: sitePanel; window: bar.window; x: rightRow.x + shield.parent.x - width + bar.btn; y: bar.height - 2 }
    DownloadsPanel { id: downloadsPanel; window: bar.window; x: bar.width - width - 10; y: bar.height - 2 }
    MainMenu { id: mainMenu; window: bar.window; x: bar.width - width - 8; y: bar.height - 2 }
    property alias sitePanel: sitePanel
    property alias downloadsPanel: downloadsPanel
    property alias mainMenu: mainMenu
}
