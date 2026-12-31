import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Window
import QtWebEngine
import NexusBrowser

B.ApplicationWindow {
    id: win
    property bool isPrivate: false
    property WebEngineProfile profile
    property var startUrls: []
    width: 1280; height: 820
    minimumWidth: 560; minimumHeight: 380
    visible: false
    title: (current ? current.title + " — " : "") + (isPrivate ? "Nexus Browser (Private)" : "Nexus Browser")
    color: chromeColor
    font.family: Theme.fontFamily

    readonly property color chromeColor: isPrivate ? Theme.privateChrome : Theme.c.chrome
    readonly property bool vertical: Browser.settings.tab_layout === "vertical"
    readonly property bool compact: Browser.settings.compact
    readonly property bool webFullScreen: visibility === Window.FullScreen && fullScreenByPage
    property bool fullScreenByPage: false

    // ---- tabs --------------------------------------------------------------------------------
    ListModel { id: tabModel }  // uid, pinned, group
    readonly property alias tabModelRef: tabModel
    property var tabMap: ({})
    property string currentUid: ""
    readonly property var current: tabMap[currentUid] || null
    property var groups: ({})  // name -> {color, collapsed}
    property var closedTabs: []
    property int uidSeq: 0
    readonly property var groupColors: ["#31C6BD", "#3A9BEA", "#8A6FD1", "#D96BB0", "#F08A3C", "#3DBE7A", "#D9A441"]

    function tabObj(uid) { return tabMap[uid] || null }
    function indexOf(uid) { for (let i = 0; i < tabModel.count; i++) if (tabModel.get(i).uid === uid) return i; return -1 }
    function openTab(url, background, opts) {
        opts = opts || {}
        const uid = "t" + (++uidSeq)
        const t = tabComponent.createObject(viewHost, { uid: uid, profile: win.profile, isPrivate: win.isPrivate, win: win, address: "nexus://newtab" })
        const m = Object.assign({}, tabMap); m[uid] = t; tabMap = m
        let at = opts.index !== undefined ? opts.index : tabModel.count
        if (!opts.pinned) { let firstFree = 0; while (firstFree < tabModel.count && tabModel.get(firstFree).pinned) firstFree++; at = Math.max(at, firstFree) }
        tabModel.insert(at, { uid: uid, pinned: !!opts.pinned, group: opts.group || "" })
        if (url && url !== "nexus://newtab") t.navigate(url)
        if (!background || !currentUid) selectTab(uid)
        return t
    }
    function openFromRequest(request, background) {
        const i = indexOf(currentUid)
        const t = openTab("", background, { index: i + 1, group: tabModel.get(i) ? tabModel.get(i).group : "" })
        t.everWeb = true
        Qt.callLater(() => { if (t.view) t.view.acceptAsNewWindow(request) })
    }
    function selectTab(uid) {
        if (!tabMap[uid]) return
        currentUid = uid
        const i = indexOf(uid)
        const g = i >= 0 ? tabModel.get(i).group : ""
        if (g && groups[g] && groups[g].collapsed) setGroup(g, { collapsed: false })
        if (current && current.internal && current.internalPage === "newtab") Qt.callLater(() => abar.focusInput())
        else if (current && current.view) current.view.forceActiveFocus()
    }
    function closeTab(uid) {
        const i = indexOf(uid)
        if (i < 0) return
        const t = tabMap[uid]
        if (!win.isPrivate && t && !t.internal) closedTabs = closedTabs.concat([{ url: t.address, index: i }]).slice(-20)
        tabModel.remove(i)
        if (tabModel.count === 0) { if (win.isPrivate) { win.close(); return } openTab("nexus://newtab") }
        if (uid === currentUid) selectTab(tabModel.get(Math.min(i, tabModel.count - 1)).uid)
        const m = Object.assign({}, tabMap); delete m[uid]; tabMap = m
        if (t) t.destroy()
    }
    function reopenClosed() {
        if (!closedTabs.length) return
        const last = closedTabs[closedTabs.length - 1]
        closedTabs = closedTabs.slice(0, -1)
        openTab(last.url, false, { index: last.index })
    }
    function cycle(step) {
        const vis = visibleTabs()
        const i = vis.indexOf(currentUid)
        if (vis.length) selectTab(vis[(i + step + vis.length) % vis.length])
    }
    function visibleTabs() {
        const out = []
        for (let i = 0; i < tabModel.count; i++) out.push(tabModel.get(i).uid)
        return out
    }
    function setPinned(uid, on) {
        const i = indexOf(uid)
        if (i < 0) return
        let pinnedCount = 0
        for (let k = 0; k < tabModel.count; k++) if (tabModel.get(k).pinned) pinnedCount++
        tabModel.setProperty(i, "pinned", on)
        tabModel.setProperty(i, "group", "")
        tabModel.move(i, on ? pinnedCount : Math.max(0, pinnedCount - 1), 1)
    }
    function moveTab(from, to) {
        if (from === to || from < 0 || to < 0 || to >= tabModel.count) return
        if (tabModel.get(from).pinned !== tabModel.get(to).pinned) return
        tabModel.move(from, to, 1)
    }
    function setGroup(name, changes) {
        const g = Object.assign({}, groups)
        g[name] = Object.assign({ color: groupColors[Object.keys(groups).length % groupColors.length], collapsed: false }, g[name] || {}, changes)
        groups = g
    }
    function addToGroup(uid, name) {
        const i = indexOf(uid)
        if (i < 0 || tabModel.get(i).pinned) return
        if (!groups[name]) setGroup(name, {})
        tabModel.setProperty(i, "group", name)
        // keep a group's tabs next to each other
        let last = -1
        for (let k = 0; k < tabModel.count; k++) if (k !== i && tabModel.get(k).group === name) last = k
        if (last >= 0) tabModel.move(i, last < i ? last + 1 : last, 1)
        pruneGroups()
    }
    function removeFromGroup(uid) { const i = indexOf(uid); if (i >= 0) tabModel.setProperty(i, "group", ""); pruneGroups() }
    function closeGroup(name) { visibleTabs().filter(u => tabModel.get(indexOf(u)).group === name).forEach(u => closeTab(u)) }
    function pruneGroups() {
        const used = {}
        for (let k = 0; k < tabModel.count; k++) if (tabModel.get(k).group) used[tabModel.get(k).group] = true
        const g = {}
        for (const n in groups) if (used[n]) g[n] = groups[n]
        groups = g
    }
    function newGroupName() { let n = 1; while (groups["Group " + n]) n++; return "Group " + n }
    function sessionTabs() {
        const out = []
        for (let i = 0; i < tabModel.count; i++) {
            const m = tabModel.get(i), t = tabMap[m.uid]
            if (t) out.push({ url: t.address, title: t.title, pinned: m.pinned, group: m.group })
        }
        return out
    }
    function go(text) {
        const url = text.startsWith("nexus://") ? text : Browser.toUrl(text)
        if (!url || !current) return
        current.navigate(url)
        if (current.view) current.view.forceActiveFocus()
    }
    function openInternal(page) {
        for (let i = 0; i < tabModel.count; i++) {
            const t = tabMap[tabModel.get(i).uid]
            if (t && t.address.startsWith("nexus://" + page.split("/")[0])) { t.navigate("nexus://" + page); selectTab(t.uid); return }
        }
        if (current && current.internal && current.internalPage === "newtab") current.navigate("nexus://" + page)
        else openTab("nexus://" + page)
    }
    property alias toast: toastItem
    function openSitePanel() { if (current && !current.internal) toolbar.sitePanel.openFor(current) }
    function closePanels() { toolbar.sitePanel.close(); toolbar.downloadsPanel.close(); toolbar.mainMenu.close() }
    function openDownloadsPanel() { toolbar.downloadsPanel.open() }
    function toggleMainMenu() { toolbar.mainMenu.opened ? toolbar.mainMenu.close() : toolbar.mainMenu.open() }
    property alias toolbarRef: toolbar
    property alias findBarRef: findBar

    // ---- find in page ----
    property int findMatches: 0
    property int findActive: 0
    function findResult(n, active) { findMatches = n; findActive = active }

    Component { id: tabComponent; WebTab { anchors.fill: parent; visible: uid === win.currentUid } }

    // ---- layout ------------------------------------------------------------------------------
    Column {
        id: chrome
        width: parent.width
        visible: !win.webFullScreen
        TabStrip { id: strip; width: parent.width; visible: !win.vertical; window: win }
        Toolbar { id: toolbar; width: parent.width; window: win; addressBar: abar
            AddressBar { id: abar; window: win; parent: toolbar.addressSlot; anchors.fill: parent } }
        BookmarksBar {
            width: parent.width; window: win
            visible: Browser.settings.bookmarks_bar === "always" || (Browser.settings.bookmarks_bar === "newtab" && !!win.current && win.current.internalPage === "newtab" && !win.isPrivate)
        }
        Rectangle { width: parent.width; height: 1; color: Qt.rgba(0, 0, 0, Theme.dark ? 0.35 : 0.08) }
    }
    Row {
        anchors.top: win.webFullScreen ? parent.top : chrome.bottom
        anchors.bottom: parent.bottom
        width: parent.width
        VerticalTabs { id: vtabs; visible: win.vertical && !win.webFullScreen; height: parent.height; window: win }
        Item {
            width: parent.width - (vtabs.visible ? vtabs.width : 0)
            height: parent.height
            Item { id: viewHost; anchors.fill: parent }
            Rectangle {  // load progress
                anchors.top: parent.top; height: 2; color: Theme.c.accent
                visible: !!win.current && win.current.loading
                width: parent.width * (win.current ? win.current.progress / 100 : 0)
                Behavior on width { NumberAnimation { duration: 150 } }
            }
            Column {
                id: bars
                anchors.top: parent.top; width: parent.width
                PermissionBar { id: permissionBar; width: parent.width; window: win }
                InfoBar {
                    width: parent.width
                    visible: !!win.current && win.current.blockedPopup !== ""
                    iconName: "popup"
                    text: "Pop-up blocked" + (win.current ? " · " + Browser.hostOf(win.current.blockedPopup) : "")
                    actions: [{ label: "Always allow on this site", primary: false }, { label: "Open it", primary: true }]
                    onAction: i => {
                        const t = win.current
                        if (i === 0) Browser.setSiteSetting(t.address, "popups", "allow")
                        win.openTab(t.blockedPopup, false)
                        t.blockedPopup = ""
                    }
                    onDismissed: win.current.blockedPopup = ""
                }
                InfoBar {
                    id: loginBar
                    property var tab: null
                    width: parent.width
                    visible: !!tab && tab === win.current
                    iconName: "key"
                    text: tab ? "Save the password for " + (Browser.pendingLoginUser(tab.address) || "this login") + " in KDE Wallet?" : ""
                    actions: [{ label: "Never for this site", primary: false }, { label: "Save", primary: true }]
                    onAction: i => { Browser.answerSaveLogin(tab.address, i === 1 ? "save" : "never"); tab = null }
                    onDismissed: { Browser.answerSaveLogin(tab.address, "later"); tab = null }
                }
            }
            FindBar { id: findBar; anchors.right: parent.right; anchors.top: parent.top; anchors.margins: 10; window: win }
            Rectangle {  // link preview
                id: linkHint
                property string link: ""
                visible: link !== ""
                anchors.left: parent.left; anchors.bottom: parent.bottom; anchors.margins: 6
                width: Math.min(hintText.implicitWidth + 16, parent.width * 0.6); height: 24; radius: 6
                color: Theme.c.popup; border.color: Theme.c.border
                Text { id: hintText; anchors.fill: parent; anchors.margins: 8; verticalAlignment: Text.AlignVCenter; text: linkHint.link; elide: Text.ElideMiddle; color: Theme.c.textSecondary; font.pixelSize: 12 }
            }
        }
    }
    Connections {
        target: win.current ? win.current.view : null
        ignoreUnknownSignals: true
        function onLinkHovered(url) { linkHint.link = url.toString() }
    }
    Connections {
        target: win.current
        ignoreUnknownSignals: true
        function onPermissionAsked(permission, key) { permissionBar.ask(win.current, permission, key) }
        function onLoginOffered() { loginBar.tab = win.current }
        function onOpenRequested(request, background) { win.openFromRequest(request, background) }
        function onFullScreen(on) { win.fullScreenByPage = on; if (on) win.showFullScreen(); else win.showNormal() }
    }
    // background tabs also need their requests handled
    Instantiator {
        model: tabModel
        delegate: Connections {
            required property string uid
            target: win.tabMap[uid] || null
            ignoreUnknownSignals: true
            function onOpenRequested(request, background) { if (uid !== win.currentUid) win.openFromRequest(request, background) }
            function onPasskeyRequested(request, site) { passkeyDialog.show(request, site) }
        }
    }
    PasskeyDialog { id: passkeyDialog }

    Rectangle {
        id: toastItem
        property string text: ""
        function show(t) { text = t; opacity = 1; toastTimer.restart() }
        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 28
        width: toastText.implicitWidth + 32; height: 38; radius: 19
        color: Theme.c.popup; border.color: Theme.c.border
        opacity: 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Text { id: toastText; anchors.centerIn: parent; text: toastItem.text; color: Theme.c.text; font.pixelSize: 13 }
        Timer { id: toastTimer; interval: 2600; onTriggered: toastItem.opacity = 0 }
    }
    Connections { target: Browser; function onMessage(text) { if (win.active) toastItem.show(text) } }

    // ---- keyboard ----------------------------------------------------------------------------
    Shortcut { sequences: [StandardKey.AddTab]; onActivated: win.openTab("nexus://newtab") }
    Shortcut { sequences: [StandardKey.Close]; onActivated: win.closeTab(win.currentUid) }
    Shortcut { sequence: "Ctrl+Shift+T"; onActivated: win.reopenClosed() }
    Shortcut { sequences: ["Ctrl+Tab", "Ctrl+PgDown"]; onActivated: win.cycle(1) }
    Shortcut { sequences: ["Ctrl+Shift+Tab", "Ctrl+PgUp"]; onActivated: win.cycle(-1) }
    Repeater {
        model: 9
        delegate: Item {
            required property int index
            Shortcut { sequence: "Ctrl+" + (index + 1); onActivated: { const v = win.visibleTabs(); if (v.length) win.selectTab(index === 8 ? v[v.length - 1] : v[Math.min(index, v.length - 1)]) } }
        }
    }
    Shortcut { sequences: ["Ctrl+L", "F6", "Alt+D"]; onActivated: abar.focusInput() }
    Shortcut { sequences: ["Ctrl+R", "F5"]; onActivated: if (win.current) win.current.reload(false) }
    Shortcut { sequences: ["Ctrl+Shift+R", "Shift+F5"]; onActivated: if (win.current) win.current.reload(true) }
    Shortcut { sequences: ["Alt+Left", StandardKey.Back]; onActivated: if (win.current) win.current.goBack() }
    Shortcut { sequences: ["Alt+Right", StandardKey.Forward]; onActivated: if (win.current) win.current.goForward() }
    Shortcut { sequence: "Alt+Home"; onActivated: win.go("nexus://newtab") }
    Shortcut { sequence: "Ctrl+D"; onActivated: toolbar.toggleBookmark() }
    Shortcut { sequence: "Ctrl+Shift+B"; onActivated: Browser.setSetting("bookmarks_bar", Browser.settings.bookmarks_bar === "always" ? "newtab" : "always") }
    Shortcut { sequence: "Ctrl+H"; onActivated: win.openInternal("history") }
    Shortcut { sequence: "Ctrl+J"; onActivated: win.openInternal("downloads") }
    Shortcut { sequence: "Ctrl+Shift+O"; onActivated: win.openInternal("bookmarks") }
    Shortcut { sequence: "Ctrl+,"; onActivated: win.openInternal("settings") }
    Shortcut { sequences: [StandardKey.Find]; onActivated: findBar.open() }
    Shortcut { sequences: [StandardKey.FindNext]; onActivated: findBar.next(false) }
    Shortcut { sequences: [StandardKey.FindPrevious]; onActivated: findBar.next(true) }
    Shortcut { sequences: ["Ctrl+=", "Ctrl++"]; onActivated: if (win.current) win.current.setZoom(win.current.zoom + 0.1) }
    Shortcut { sequence: "Ctrl+-"; onActivated: if (win.current) win.current.setZoom(win.current.zoom - 0.1) }
    Shortcut { sequence: "Ctrl+0"; onActivated: if (win.current) win.current.setZoom(Browser.settings.zoom) }
    Shortcut { sequence: "Ctrl+N"; onActivated: App.newWindow(false) }
    Shortcut { sequence: "Ctrl+Shift+N"; onActivated: App.newWindow(true) }
    Shortcut { sequence: "F11"; onActivated: { win.fullScreenByPage = false; win.visibility === Window.FullScreen ? win.showNormal() : win.showFullScreen() } }
    Shortcut { sequence: "F12"; onActivated: win.openDevTools() }
    Shortcut { sequence: "Ctrl+Shift+I"; onActivated: win.openDevTools() }
    Shortcut { sequence: "Ctrl+P"; onActivated: win.saveAsPdf() }
    Shortcut { sequence: "Ctrl+S"; onActivated: win.savePage() }
    Shortcut { sequence: "Ctrl+U"; onActivated: if (win.current && !win.current.internal) win.openTab("view-source:" + win.current.address) }
    Shortcut {
        sequence: "Escape"
        onActivated: {
            if (abar.editing) abar.cancel()
            else if (findBar.visible) findBar.close()
            else if (win.webFullScreen && win.current && win.current.view) win.current.view.triggerWebAction(WebEngineView.ExitFullScreen)
            else if (win.current && win.current.loading) win.current.stop()
        }
    }
    Shortcut { sequence: "Ctrl+Q"; onActivated: Qt.quit() }

    function openDevTools() {
        if (!current || !current.view) return
        devToolsComponent.createObject(null, { inspected: current.view }).show()
    }
    Component {
        id: devToolsComponent
        Window {
            property var inspected
            width: 1000; height: 640; title: "Developer tools — " + (inspected ? inspected.title : "")
            WebEngineView { anchors.fill: parent; profile: win.profile; inspectedView: parent.inspected }
            onClosing: destroy()
        }
    }
    function saveAsPdf() {
        if (!current || !current.view) return
        const path = App.downloadPath((current.title || "page").replace(/[\/\\:*?"<>|]+/g, " ").trim().substring(0, 80) + ".pdf")
        current.view.printToPdf(path)
        toastItem.show("Saved as PDF in Downloads")
    }
    function savePage() {
        if (!current || !current.view) return
        const path = App.downloadPath((current.title || "page").replace(/[\/\\:*?"<>|]+/g, " ").trim().substring(0, 80) + ".mhtml")
        current.view.save(path, WebEngineDownloadRequest.MimeHtmlSaveFormat)
    }

    onClosing: {
        if (!isPrivate) Browser.saveSession(sessionTabs())
        for (const uid in tabMap) tabMap[uid].destroy()
    }
    Component.onCompleted: {
        let restored = false
        if (!isPrivate && startUrls.length === 0 && App.firstWindow()) {
            for (const t of Browser.restoreSession()) { openTab(t.url, true, { pinned: t.pinned, group: t.group }); if (t.group) setGroup(t.group, {}); restored = true }
        }
        for (const u of startUrls) openTab(u, false)
        if (tabModel.count === 0) openTab("nexus://newtab")
        else if (!currentUid || (restored && startUrls.length === 0)) selectTab(tabModel.get(tabModel.count - 1).uid)
    }
}
