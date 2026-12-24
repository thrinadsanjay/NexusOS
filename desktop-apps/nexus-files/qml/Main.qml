import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

B.ApplicationWindow {
    id: window
    width: 1280; height: 800
    minimumWidth: 760; minimumHeight: 480
    visible: true
    title: cur ? cur.title + " — Files" : "Files"
    color: Theme.c.background
    font.family: Theme.fontFamily

    property var panes: []
    property int currentTab: 0
    readonly property Item cur: panes[currentTab] || null
    readonly property int tabCount: panes.length
    property bool previewOn: Files.setting("preview", false)
    property bool navOn: Files.setting("nav", true)
    property alias connectDialog: connectDlg
    property alias openWithDialog: openWithDlg
    property alias sortMenu: sortMenuStandalone
    property alias viewMenu: viewMenuStandalone
    property alias moreMenu: moreMenuItem

    // ------------------------------------------------------------------ tabs
    Component { id: paneComponent; FilePane { onItemMenu: (i) => window.showItemMenu(); onBackgroundMenu: window.showBackgroundMenu(); onOpenFailed: (what, p) => window.openFailed(what, p) } }
    function newTab(path, background) {
        var p = paneComponent.createObject(stack, { visible: false })
        p.go(path || "home:")
        panes = panes.concat([p])
        if (!background) selectTab(panes.length - 1)
        return p
    }
    function selectTab(i) {
        if (i < 0 || i >= panes.length) return
        for (var k = 0; k < panes.length; k++) panes[k].visible = k === i
        currentTab = i
        panes[i].focusView()
    }
    function closeTab(i) {
        if (panes.length <= 1) { window.close(); return }
        var p = panes[i]
        var rest = panes.slice(0, i).concat(panes.slice(i + 1))
        panes = rest
        p.destroy()
        selectTab(Math.min(i, panes.length - 1))
    }
    function openPaths(paths) {
        if (!paths || !paths.length) { newTab("home:"); return }
        for (var i = 0; i < paths.length; i++) {
            var info = Files.info(paths[i])
            if (!info.path) continue
            if (info.isDir) newTab(paths[i])
            else { var p = newTab(info.folder); p.selectAndShow([paths[i]]) }
        }
        if (!panes.length) newTab("home:")
    }
    Component.onCompleted: openPaths(StartPaths)

    // ------------------------------------------------------------------ actions
    function setView(mode) { if (cur) { cur.viewMode = mode; Files.setSetting("view", mode); cur.focusView() } }
    function toggleHidden() { if (cur) cur.model.showHidden = !cur.model.showHidden }
    function togglePreview() { previewOn = !previewOn; Files.setSetting("preview", previewOn) }
    function toggleNav() { navOn = !navOn; Files.setSetting("nav", navOn) }
    function cutOrCopy(cut) { if (cur && cur.model.selectionCount) Files.setClipboard(cur.model.selectedPaths, cut) }
    function deleteSelection(permanently) {
        if (!cur || !cur.model.selectionCount) return
        var paths = cur.model.selectedPaths
        if (cur.model.isTrash) { confirmDeleteFromTrash(); return }
        if (permanently) {
            confirm.ask("Delete " + (paths.length === 1 ? paths[0].split("/").pop() : paths.length + " items") + " permanently?",
                        "This can't be undone.", "Delete", function () { Files.start("delete", paths, "") })
        } else Files.moveToTrash(paths)
    }
    function confirmDeleteFromTrash() {
        var ids = cur.model.selectedPaths
        confirm.ask("Delete " + (ids.length === 1 ? cur.model.get(cur.model.firstSelected()).name : ids.length + " items") + " permanently?",
                    "This can't be undone.", "Delete", function () { Files.deleteFromTrash(ids) })
    }
    function confirmEmptyTrash() {
        confirm.ask("Empty the trash?", "Everything in the trash is deleted for good.", "Empty trash", function () { Files.emptyTrash() })
    }
    function showProperties() {
        if (!cur) return
        var p = cur.model.selectedPaths
        var target = p.length === 1 ? p[0] : (cur.isFolder ? cur.path : "")
        if (target && !cur.model.isTrash) props.show(target)
    }
    function openFailed(what, path) {
        if (what === "run") confirm.ask("Run " + path.split("/").pop() + "?", "It's a program. Only run programs you trust.", "Run", function () { Files.runProgram(path) })
        else openWithDlg.show([path])
    }
    function focusSearch() { search.forceActiveFocus() }

    // ------------------------------------------------------------------ layout
    ColumnLayout {
        anchors.fill: parent
        spacing: 0
        TabStrip {
            Layout.fillWidth: true
            panes: window.panes
            current: window.currentTab
            onSelected: (i) => window.selectTab(i)
            onClosed: (i) => window.closeTab(i)
            onAdded: window.newTab("home:")
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 52
            color: Theme.c.background
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 12
                spacing: 4
                IconButton { iconName: "back"; tip: "Back (Alt+Left)"; enabled: window.cur && window.cur.hpos > 0; onClicked: window.cur.back() }
                IconButton { iconName: "forward"; tip: "Forward (Alt+Right)"; enabled: window.cur && window.cur.hpos < window.cur.history.length - 1; onClicked: window.cur.forward() }
                IconButton { iconName: "up"; tip: "Up (Alt+Up)"; enabled: window.cur && window.cur.isFolder && window.cur.path !== "/"; onClicked: window.cur.up() }
                IconButton { iconName: "refresh"; tip: "Refresh (F5)"; onClicked: { window.cur.model.reload(); Files.refreshPlaces() } }
                AddressBar { id: address; Layout.fillWidth: true; Layout.leftMargin: 6; pane: window.cur }
                SearchField {
                    id: search
                    Layout.preferredWidth: 280; Layout.leftMargin: 6
                    placeholder: window.cur ? "Search " + window.cur.title : "Search"
                    onEdited: (t) => { if (window.cur && !window.cur.model.searching) window.cur.model.filter = t }
                    Keys.onReturnPressed: window.cur.model.search(search.text)
                    Keys.onEscapePressed: { search.text = ""; window.cur.model.filter = ""; window.cur.model.search(""); window.cur.focusView() }
                }
            }
            Connections {
                target: window
                function onCurrentTabChanged() { search.text = window.cur ? (window.cur.model.searching || window.cur.model.filter) : "" }
            }
        }
        CommandBar { Layout.fillWidth: true; pane: window.cur }
        RowLayout {
            Layout.fillWidth: true; Layout.fillHeight: true
            spacing: 0
            NavPane { Layout.preferredWidth: 236; Layout.fillHeight: true; visible: window.navOn; pane: window.cur }
            Item {
                id: stack
                Layout.fillWidth: true; Layout.fillHeight: true
                // panes are created here; only the current one is visible
                onChildrenChanged: { for (var i = 0; i < children.length; i++) children[i].anchors.fill = stack }
            }
            PreviewPane { Layout.preferredWidth: 300; Layout.fillHeight: true; visible: window.previewOn && window.cur && !window.cur.path.endsWith(":"); pane: window.cur }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 28
            color: Theme.c.chrome
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16
                spacing: 14
                Text {
                    visible: window.cur && (!window.cur.path.endsWith(":") || window.cur.model.isTrash)
                    text: window.cur ? window.cur.model.count + (window.cur.model.count === 1 ? " item" : " items") + (window.cur.model.busy ? "…" : "") : ""
                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                }
                Text {
                    visible: window.cur && window.cur.model.selectionCount > 0
                    text: window.cur ? window.cur.model.selectionCount + " selected" + (window.cur.model.selectionSize ? "  " + window.cur.model.selectionSize : "") : ""
                    color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall
                }
                Item { Layout.fillWidth: true }
                IconButton { implicitWidth: 26; implicitHeight: 24; iconSize: 15; iconName: "list"; active: window.cur && window.cur.viewMode !== "icons"; tip: "Details (Ctrl+1)"; onClicked: window.setView("details") }
                IconButton { implicitWidth: 26; implicitHeight: 24; iconSize: 15; iconName: "grid"; active: window.cur && window.cur.viewMode === "icons"; tip: "Large icons (Ctrl+2)"; onClicked: window.setView("icons") }
            }
        }
    }

    // back / forward mouse buttons
    MouseArea {
        anchors.fill: parent
        acceptedButtons: Qt.BackButton | Qt.ForwardButton
        onClicked: (mouse) => mouse.button === Qt.BackButton ? window.cur.back() : window.cur.forward()
    }

    JobsPanel { anchors.right: parent.right; anchors.bottom: parent.bottom; anchors.margins: 16; anchors.bottomMargin: 40; z: 20 }
    Rectangle {
        id: toast
        property string kind: "info"
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom; anchors.bottomMargin: 44
        z: 30
        width: Math.min(toastText.implicitWidth + 36, window.width - 80); height: 40; radius: 20
        color: kind === "error" ? Theme.c.negative : Theme.c.popup
        border.color: Theme.c.border
        opacity: toastTimer.running ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 } }
        Text { id: toastText; anchors.centerIn: parent; width: Math.min(implicitWidth, window.width - 116); elide: Text.ElideRight; color: toast.kind === "error" ? "#FFFFFF" : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
        Timer { id: toastTimer; interval: 3500 }
    }
    Connections {
        target: Files
        function onToast(kind, text) { toast.kind = kind; toastText.text = text; toastTimer.restart() }
        function onConflict(id, details) { conflictDlg.ask(id, details) }
        function onJobFinished(kind, folder, created) {
            if (window.cur && window.cur.path === folder && created.length) { window.cur.model.reload(); window.cur.model.selectPaths(created) }
        }
        function onMounted(kind, key, path) { if (window.cur && path && (key === "open" || kind !== "drive")) window.cur.go(path) }
    }

    // ------------------------------------------------------------------ menus
    property var menuApps: []
    property var menuSend: []
    property var menuInfo: ({})
    function showItemMenu() {
        var paths = cur.model.selectedPaths
        menuInfo = paths.length === 1 ? Files.info(paths[0]) : ({})
        menuApps = paths.length && !menuInfo.isDir && !cur.model.isTrash ? Files.appsFor(paths[0]).slice(0, 6) : []
        menuSend = paths.length && !cur.model.isTrash ? Files.sendTargets(paths) : []
        placeSubmenus()
        itemMenu.popup()
    }
    // "Open with" and "Send to" are left out when they'd be empty (folders, the trash)
    function hasMenu(menu) { for (var i = 0; i < itemMenu.count; i++) if (itemMenu.menuAt(i) === menu) return i; return -1 }
    function setSubmenu(menu, want, index) {
        var at = hasMenu(menu)
        if (at >= 0 && !want) itemMenu.takeMenu(at)
        else if (at < 0 && want) itemMenu.insertMenu(index, menu)
    }
    function placeSubmenus() {
        var files = !menuInfo.isDir && !cur.model.isTrash && cur.model.selectionCount > 0
        setSubmenu(openWithMenu, files, 5)
        setSubmenu(sendMenu, menuSend.length > 0, 15 + (hasMenu(openWithMenu) >= 0 ? 1 : 0))
    }
    function showBackgroundMenu() { if (cur.isFolder || cur.model.isTrash) bgMenu.popup() }
    property string placePath: ""
    function placeMenu(path) { placePath = path; placeMenuItem.popup() }
    function recentMenu(path) { placePath = path; recentMenuItem.popup() }

    Menu2 {
        id: itemMenu
        readonly property var fm: window.cur ? window.cur.model : null
        readonly property int n: fm ? fm.selectionCount : 0
        readonly property bool trash: fm ? fm.isTrash : false
        readonly property bool dir: !!window.menuInfo.isDir
        MenuItem2 { visible: itemMenu.trash; text: "Restore"; iconName: "restore"; onTriggered: Files.restore(itemMenu.fm.selectedPaths) }
        MenuItem2 { visible: itemMenu.trash; text: "Delete permanently"; iconName: "close"; danger: true; onTriggered: window.confirmDeleteFromTrash() }
        MenuItem2 { visible: !itemMenu.trash; text: "Open"; iconName: itemMenu.dir ? "folder" : "external"; shortcutText: "Enter"; onTriggered: window.cur.openSelection() }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.dir; text: "Open in new tab"; iconName: "tabs"; onTriggered: window.newTab(window.menuInfo.path) }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.dir; text: "Open in new window"; iconName: "newWindow"; onTriggered: App.openRequested([window.menuInfo.path], true) }
        Menu2 {
            id: openWithMenu
            title: "Open with"
            Instantiator {
                model: window.menuApps
                delegate: MenuItem2 {
                    required property var modelData
                    text: modelData.name
                    onTriggered: Files.openWith(window.cur.model.selectedPaths, modelData.id)
                }
                onObjectAdded: (index, object) => openWithMenu.insertItem(index, object)
                onObjectRemoved: (index, object) => openWithMenu.removeItem(object)
            }
            Sep {}
            MenuItem2 { text: "Choose another app…"; onTriggered: openWithDlg.show(window.cur.model.selectedPaths) }
        }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.dir; text: "Open terminal here"; iconName: "terminal"; onTriggered: Files.openTerminal(window.menuInfo.path) }
        Sep { visible: !itemMenu.trash }
        MenuItem2 { visible: !itemMenu.trash; text: "Cut"; iconName: "cut"; shortcutText: "Ctrl+X"; onTriggered: window.cutOrCopy(true) }
        MenuItem2 { visible: !itemMenu.trash; text: "Copy"; iconName: "copy"; shortcutText: "Ctrl+C"; onTriggered: window.cutOrCopy(false) }
        MenuItem2 { visible: !itemMenu.trash; text: "Copy path"; iconName: "link"; onTriggered: Files.copyPaths(itemMenu.fm.selectedPaths) }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.n === 1; text: "Rename"; iconName: "edit"; shortcutText: "F2"; onTriggered: window.cur.startRename() }
        MenuItem2 { visible: !itemMenu.trash; text: "Move to trash"; iconName: "trash"; shortcutText: "Del"; onTriggered: window.deleteSelection(false) }
        Sep { visible: !itemMenu.trash }
        MenuItem2 { visible: !itemMenu.trash; text: "Compress…"; iconName: "archive"; onTriggered: compressDlg.show(itemMenu.fm.selectedPaths) }
        MenuItem2 { visible: !itemMenu.trash && !!window.menuInfo.archive; text: "Extract here"; iconName: "archive"; onTriggered: Files.extract(window.menuInfo.path, "") }
        Menu2 {
            id: sendMenu
            title: "Send to"
            Instantiator {
                model: window.menuSend
                delegate: MenuItem2 {
                    required property var modelData
                    text: modelData.name
                    onTriggered: Files.openWith(window.cur.model.selectedPaths, modelData.id)
                }
                onObjectAdded: (index, object) => sendMenu.insertItem(index, object)
                onObjectRemoved: (index, object) => sendMenu.removeItem(object)
            }
        }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.dir; text: Files.isPinned(window.menuInfo.path || "") ? "Unpin from Quick access" : "Pin to Quick access"; iconName: "pin"; onTriggered: Files.pin(window.menuInfo.path, !Files.isPinned(window.menuInfo.path)) }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.n === 1 && !itemMenu.dir; text: "Checksums"; iconName: "hash"; onTriggered: { props.show(window.menuInfo.path); props.page = "checksums" } }
        Sep { visible: !itemMenu.trash && itemMenu.n === 1 }
        MenuItem2 { visible: !itemMenu.trash && itemMenu.n === 1; text: "Properties"; iconName: "info"; shortcutText: "Alt+Enter"; onTriggered: props.show(window.menuInfo.path) }
    }
    Menu2 {
        id: bgMenu
        readonly property bool trash: window.cur ? window.cur.model.isTrash : false
        Menu2 {
            title: "New"
            enabled: !bgMenu.trash && window.cur && window.cur.model.writable
            MenuItem2 { text: "Folder"; iconName: "newFolder"; shortcutText: "Ctrl+Shift+N"; onTriggered: window.cur.newFolder() }
            MenuItem2 { text: "Text file"; iconName: "file"; onTriggered: window.cur.newFile() }
        }
        MenuItem2 { visible: !bgMenu.trash; text: "Paste"; iconName: "paste"; shortcutText: "Ctrl+V"; enabled: Files.canPaste && window.cur && window.cur.model.writable; onTriggered: Files.paste(window.cur.path) }
        MenuItem2 { visible: bgMenu.trash; text: "Empty trash"; iconName: "trash"; enabled: window.cur && window.cur.model.count > 0; onTriggered: window.confirmEmptyTrash() }
        Sep {}
        SortMenu { fm: window.cur ? window.cur.model : null }
        ViewMenu { pane: window.cur }
        Sep {}
        MenuItem2 { text: "Select all"; shortcutText: "Ctrl+A"; onTriggered: window.cur.model.selectAll() }
        MenuItem2 { visible: !bgMenu.trash; text: "Open terminal here"; iconName: "terminal"; onTriggered: Files.openTerminal(window.cur.path) }
        MenuItem2 { visible: !bgMenu.trash; text: window.cur && Files.isPinned(window.cur.path) ? "Unpin from Quick access" : "Pin to Quick access"; iconName: "pin"; onTriggered: Files.pin(window.cur.path, !Files.isPinned(window.cur.path)) }
        MenuItem2 { visible: !bgMenu.trash; text: "Properties"; iconName: "info"; onTriggered: props.show(window.cur.path) }
    }
    SortMenu { id: sortMenuStandalone; fm: window.cur ? window.cur.model : null }
    ViewMenu { id: viewMenuStandalone; pane: window.cur }
    Menu2 {
        id: moreMenuItem
        MenuItem2 { text: "Select all"; shortcutText: "Ctrl+A"; onTriggered: window.cur.model.selectAll() }
        MenuItem2 { text: "Select none"; onTriggered: window.cur.model.clearSelection() }
        MenuItem2 { text: "Invert selection"; onTriggered: window.cur.model.invertSelection() }
        Sep {}
        MenuItem2 { text: "Compress…"; iconName: "archive"; enabled: window.cur && window.cur.model.selectionCount > 0 && window.cur.isFolder; onTriggered: compressDlg.show(window.cur.model.selectedPaths) }
        MenuItem2 { text: "Copy path"; iconName: "link"; enabled: window.cur && window.cur.isFolder; onTriggered: Files.copyPaths(window.cur.model.selectionCount ? window.cur.model.selectedPaths : [window.cur.path]) }
        MenuItem2 { text: "Open terminal here"; iconName: "terminal"; shortcutText: "Shift+F4"; enabled: window.cur && window.cur.isFolder; onTriggered: Files.openTerminal(window.cur.path) }
        MenuItem2 { text: "Add network location"; iconName: "network"; onTriggered: connectDlg.openFor("") }
        MenuItem2 { text: "New window"; iconName: "newWindow"; shortcutText: "Ctrl+N"; onTriggered: App.openRequested([window.cur.isFolder ? window.cur.path : Files.home], true) }
        Sep {}
        MenuItem2 { text: "Properties"; iconName: "info"; shortcutText: "Alt+Enter"; onTriggered: window.showProperties() }
    }
    Menu2 {
        id: placeMenuItem
        MenuItem2 { text: "Open in new tab"; iconName: "tabs"; onTriggered: window.newTab(window.placePath) }
        MenuItem2 { text: "Open terminal here"; iconName: "terminal"; onTriggered: Files.openTerminal(window.placePath) }
        MenuItem2 { text: Files.isPinned(window.placePath) ? "Unpin from Quick access" : "Pin to Quick access"; iconName: "pin"; onTriggered: Files.pin(window.placePath, !Files.isPinned(window.placePath)) }
        MenuItem2 { text: "Properties"; iconName: "info"; onTriggered: props.show(window.placePath) }
    }
    Menu2 {
        id: recentMenuItem
        MenuItem2 { text: "Open"; iconName: "external"; onTriggered: Files.openFiles([window.placePath]) }
        MenuItem2 { text: "Open file location"; iconName: "folder"; onTriggered: { var f = window.placePath.substring(0, window.placePath.lastIndexOf("/")); window.cur.go(f); window.cur.selectAndShow([window.placePath]) } }
        MenuItem2 { text: "Copy path"; iconName: "link"; onTriggered: Files.copyPaths([window.placePath]) }
        MenuItem2 { text: "Properties"; iconName: "info"; onTriggered: props.show(window.placePath) }
    }

    // ------------------------------------------------------------------ dialogs
    PropertiesDialog { id: props }
    ConflictDialog { id: conflictDlg }
    ConnectDialog { id: connectDlg }
    CompressDialog { id: compressDlg }
    OpenWithDialog { id: openWithDlg }
    ConfirmDialog { id: confirm }

    // ------------------------------------------------------------------ keyboard
    component Key: Shortcut { context: Qt.WindowShortcut }
    Key { sequence: "Ctrl+T"; onActivated: window.newTab(window.cur && window.cur.isFolder ? window.cur.path : "home:") }
    Key { sequence: "Ctrl+W"; onActivated: window.closeTab(window.currentTab) }
    Key { sequence: "Ctrl+Tab"; onActivated: window.selectTab((window.currentTab + 1) % window.panes.length) }
    Key { sequence: "Ctrl+Shift+Tab"; onActivated: window.selectTab((window.currentTab + window.panes.length - 1) % window.panes.length) }
    Key { sequence: "Ctrl+N"; onActivated: App.openRequested([window.cur.isFolder ? window.cur.path : Files.home], true) }
    Key { sequences: ["Ctrl+L", "Alt+D"]; onActivated: address.edit() }
    Key { sequences: ["Ctrl+F", "F3"]; onActivated: window.focusSearch() }
    Key { sequences: ["F5", "Ctrl+R"]; onActivated: window.cur.model.reload() }
    Key { sequence: "Alt+Left"; onActivated: window.cur.back() }
    Key { sequence: "Alt+Right"; onActivated: window.cur.forward() }
    Key { sequence: "Alt+Up"; onActivated: window.cur.up() }
    Key { sequence: "Alt+Home"; onActivated: window.cur.go("home:") }
    Key { sequences: [StandardKey.Copy]; onActivated: window.cutOrCopy(false) }
    Key { sequences: [StandardKey.Cut]; onActivated: window.cutOrCopy(true) }
    Key { sequences: [StandardKey.Paste]; onActivated: if (window.cur.isFolder) Files.paste(window.cur.path) }
    Key { sequences: [StandardKey.SelectAll]; onActivated: window.cur.model.selectAll() }
    Key { sequence: "Del"; onActivated: window.deleteSelection(false) }
    Key { sequence: "Shift+Del"; onActivated: window.deleteSelection(true) }
    Key { sequence: "F2"; onActivated: window.cur.startRename() }
    Key { sequence: "Ctrl+Shift+N"; onActivated: window.cur.newFolder() }
    Key { sequence: "Ctrl+H"; onActivated: window.toggleHidden() }
    Key { sequence: "Alt+Return"; onActivated: window.showProperties() }
    Key { sequence: "Alt+P"; onActivated: window.togglePreview() }
    Key { sequence: "Ctrl+1"; onActivated: window.setView("details") }
    Key { sequence: "Ctrl+2"; onActivated: window.setView("icons") }
    Key { sequence: "Shift+F4"; onActivated: if (window.cur.isFolder) Files.openTerminal(window.cur.path) }

    // ------------------------------------------------------------------ screenshots (--smoke --screenshots)
    function applySmokeState(name) {
        for (var i = 0; i < B.Overlay.overlay.children.length; i++) { var c = B.Overlay.overlay.children[i]; if (c.close) c.close() }
        itemMenu.close(); bgMenu.close(); props.close(); connectDlg.close(); conflictDlg.close()
        if (name === "home") { cur.go("home:"); previewOn = false }
        else if (name === "details") { cur.go(Files.home + "/Documents"); setView("details"); previewOn = true; cur.model.select(2, "single") }
        else if (name === "icons") { cur.go(Files.home + "/Pictures"); setView("icons"); previewOn = true; cur.model.select(0, "single") }
        else if (name === "menu") { cur.go(Files.home + "/Documents"); setView("details"); previewOn = false; cur.model.select(5, "single"); menuInfo = Files.info(cur.model.selectedPaths[0]); menuApps = Files.appsFor(cur.model.selectedPaths[0]); menuSend = Files.sendTargets(cur.model.selectedPaths); placeSubmenus(); itemMenu.popup(560, 220) }
        else if (name === "properties") { props.show(cur.model.selectedPaths[0]) }
        else if (name === "computer") { cur.go("computer:") }
        else if (name === "trash") { cur.go("trash:///"); setView("details") }
        else if (name === "connect") { cur.go("network:"); connectDlg.openFor("smb://nas/photos") }
        else if (name === "conflict") { cur.go(Files.home + "/Documents"); conflictDlg.ask("smoke", { name: "Budget 2026.ods", sourceSize: "48.2 KB", targetSize: "41.0 KB", sourceDate: "Today 09:12", targetDate: "3 Dec 14:40", source_mtime: 2, target_mtime: 1, source_is_dir: false, target_is_dir: false }) }
    }
}
