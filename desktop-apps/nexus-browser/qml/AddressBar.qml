import QtQuick
import QtQuick.Controls.Basic as B
import NexusBrowser

// Address and search field: host highlighted, path dimmed; completions from bookmarks and history.
Rectangle {
    id: ab
    property var window
    readonly property var tab: window ? window.current : null
    readonly property bool editing: input.activeFocus
    property var suggestions: []
    property int sel: -1
    property var logins: []
    radius: height / 2
    color: Theme.c.field
    border.color: editing ? (window && window.isPrivate ? Theme.privateTint : Theme.c.accent) : Theme.c.border
    border.width: editing ? 1.5 : 1
    function focusInput() { input.forceActiveFocus(); input.selectAll() }
    function cancel() { popup.visible = false; input.text = shownText(); if (tab && tab.view && !tab.internal) tab.view.forceActiveFocus(); else input.focus = false }
    function shownText() {
        if (!tab) return ""
        if (tab.internal && tab.internalPage === "newtab") return ""
        return tab.address
    }
    Connections {
        target: ab.window
        function onCurrentChanged() { popup.visible = false; if (!ab.editing) input.text = ab.shownText(); ab.refreshLogins() }
    }
    Connections {
        target: ab.tab
        ignoreUnknownSignals: true
        function onAddressChanged() { if (!ab.editing) input.text = ab.shownText(); ab.refreshLogins() }
        function onVisited() { ab.refreshLogins() }
    }
    Connections { target: Browser; function onPasswordsChanged() { ab.refreshLogins() } }
    function refreshLogins() { logins = tab && !tab.internal && tab.address.startsWith("http") ? Browser.loginsFor(tab.address) : [] }

    IconButton {
        id: siteBtn
        anchors.left: parent.left; anchors.leftMargin: 4; anchors.verticalCenter: parent.verticalCenter
        implicitWidth: parent.height - 6; implicitHeight: parent.height - 6; iconSize: 16
        iconName: !ab.tab || ab.tab.internal || ab.editing ? (ab.editing ? "search" : "globe") : (ab.tab.secure ? "lock" : "unlock")
        tint: ab.tab && !ab.tab.internal && !ab.editing ? (ab.tab.secure ? Theme.c.positive : Theme.c.warning) : Theme.c.textSecondary
        tip: !ab.tab || ab.tab.internal ? "" : (ab.tab.secure ? "Connection is secure · site settings" : "Connection is not secure · site settings")
        onClicked: if (ab.tab && !ab.tab.internal) ab.window.toolbarRef.sitePanel.openFor(ab.tab)
    }
    B.TextField {
        id: input
        anchors.left: siteBtn.right; anchors.leftMargin: 2
        anchors.right: tools.left; anchors.rightMargin: 4
        anchors.verticalCenter: parent.verticalCenter
        color: ab.editing ? Theme.c.text : "transparent"
        selectionColor: Qt.rgba(Theme.c.accent.r, Theme.c.accent.g, Theme.c.accent.b, 0.35)
        selectedTextColor: Theme.c.text
        font.pixelSize: 14
        background: null
        placeholderText: "Search with " + Browser.engineName + " or enter address"
        placeholderTextColor: Theme.c.textSecondary
        selectByMouse: true
        inputMethodHints: Qt.ImhUrlCharactersOnly | Qt.ImhNoAutoUppercase
        onTextEdited: { ab.suggestions = Browser.suggest(text); ab.sel = -1; popup.visible = ab.suggestions.length > 0 }
        onActiveFocusChanged: if (!activeFocus) { popup.visible = false; text = ab.shownText() } else Qt.callLater(selectAll)
        Keys.onDownPressed: if (popup.visible) ab.sel = Math.min(ab.sel + 1, ab.suggestions.length - 1)
        Keys.onUpPressed: if (popup.visible) ab.sel = Math.max(ab.sel - 1, -1)
        Keys.onEscapePressed: { popup.visible = false; text = ab.shownText(); if (ab.tab && ab.tab.view) ab.tab.view.forceActiveFocus() }
        onAccepted: {
            const target = ab.sel >= 0 ? ab.suggestions[ab.sel].url : text
            popup.visible = false
            ab.window.go(target)
        }
        // host highlighted, path and query dimmed while not editing
        Text {
            visible: !ab.editing
            anchors.fill: parent; anchors.leftMargin: input.leftPadding; anchors.rightMargin: input.rightPadding
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
            textFormat: Text.StyledText
            font.pixelSize: 14
            color: Theme.c.text
            text: {
                const p = Browser.displayParts(input.text)
                const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;")
                return esc(p[0]) + (p[1] ? '<font color="' + Theme.c.textSecondary + '">' + esc(p[1]) + '</font>' : "")
            }
        }
    }
    Row {
        id: tools
        anchors.right: parent.right; anchors.rightMargin: 4; anchors.verticalCenter: parent.verticalCenter
        spacing: 0
        IconButton {
            visible: !!ab.tab && !ab.tab.internal && Math.abs(ab.tab.zoom - Browser.settings.zoom) > 0.001
            implicitHeight: ab.height - 6; implicitWidth: zl.implicitWidth + 14
            tip: "Reset zoom (Ctrl+0)"; iconName: ""
            onClicked: ab.tab.setZoom(Browser.settings.zoom)
            Text { id: zl; anchors.centerIn: parent; text: ab.tab ? Math.round(ab.tab.zoom * 100) + " %" : ""; color: Theme.c.textSecondary; font.pixelSize: 12 }
        }
        IconButton {
            visible: ab.logins.length > 0 && !ab.editing
            implicitWidth: ab.height - 6; implicitHeight: ab.height - 6; iconSize: 16
            iconName: "key"; tip: "Fill a saved login"; active: true
            onClicked: loginMenu.popup()
            StyledMenu {
                id: loginMenu
                Instantiator {
                    model: ab.logins
                    delegate: B.MenuItem {
                        required property string modelData
                        text: modelData || "(no username)"
                        onTriggered: { const js = Browser.fillScript(ab.tab.address, modelData); if (js) ab.tab.view.runJavaScript(js, 1 /* ApplicationWorld */) }
                    }
                    onObjectAdded: (i, o) => loginMenu.insertItem(i, o)
                    onObjectRemoved: (i, o) => loginMenu.removeItem(o)
                }
            }
        }
        IconButton {
            visible: !!ab.tab && !ab.tab.internal
            implicitWidth: ab.height - 6; implicitHeight: ab.height - 6; iconSize: 16
            readonly property bool marked: { Browser.bookmarksBar; return !!ab.tab && Browser.bookmarkOf(ab.tab.address) > 0 }
            iconName: "star"; active: marked
            tip: marked ? "Remove bookmark (Ctrl+D)" : "Bookmark this page (Ctrl+D)"
            onClicked: ab.window.toolbarRef.toggleBookmark()
        }
    }

    B.Popup {
        id: popup
        y: ab.height + 4; x: 0; width: ab.width
        padding: 6
        closePolicy: B.Popup.NoAutoClose
        background: Rectangle { radius: 14; color: Theme.c.popup; border.color: Theme.c.border }
        contentItem: Column {
            Repeater {
                model: ab.suggestions
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: popup.width - 12; height: 38; radius: 8
                    color: index === ab.sel || sma.containsMouse ? Theme.c.surfaceElevated : "transparent"
                    Icon { x: 12; anchors.verticalCenter: parent.verticalCenter; size: 16; name: modelData.kind === "search" ? "search" : modelData.kind === "bookmark" ? "star" : modelData.kind === "go" ? "globe" : "history" }
                    Text {
                        x: 40; width: parent.width - 52; anchors.verticalCenter: parent.verticalCenter
                        elide: Text.ElideRight; textFormat: Text.StyledText; font.pixelSize: 13; color: Theme.c.text
                        text: modelData.kind === "search" ? modelData.title + ' <font color="' + Theme.c.textSecondary + '">— search with ' + Browser.engineName + '</font>'
                            : (modelData.title || modelData.url).replace(/</g, "&lt;") + (modelData.kind !== "go" ? ' <font color="' + Theme.c.accent + '">' + modelData.url.replace(/^https?:\/\/(www\.)?/, "").replace(/</g, "&lt;") + '</font>' : "")
                    }
                    MouseArea { id: sma; anchors.fill: parent; hoverEnabled: true; onClicked: { popup.visible = false; ab.window.go(modelData.url) } }
                }
            }
        }
    }
}
