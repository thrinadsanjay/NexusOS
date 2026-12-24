import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import NexusSoftware
import NexusFiles.Backend

// One tab: a place (folder, Home, This PC, Network, Trash) with its own history and view.
Item {
    id: pane
    property alias model: fm
    property var history: []
    property int hpos: -1
    property string viewMode: Files.setting("view", "details")
    property int iconSize: Files.setting("iconSize", 72)
    property string renaming: ""        // path being renamed in place
    property var cutPaths: Files.cutPaths
    readonly property string path: fm.path
    readonly property bool isFolder: path !== "" && !path.endsWith(":") && !fm.isTrash
    readonly property string title: path === "home:" ? "Home" : path === "computer:" ? "This PC" : path === "network:" ? "Network"
                                  : fm.isTrash ? "Trash" : fm.searching ? "Search: " + fm.searching
                                  : (path === Files.home ? "Home folder" : path.split("/").pop() || "/")
    readonly property string tabIcon: path === "home:" ? "home" : path === "computer:" ? "desk" : path === "network:" ? "network"
                                    : fm.isTrash ? "trash" : fm.searching ? "search" : "folder"
    readonly property Item view: viewMode === "icons" ? iconsView : detailsView
    signal itemMenu(int index)
    signal backgroundMenu()
    signal openFailed(string what, string path)

    FolderModel { id: fm }

    function go(p, keepHistory) {
        if (!p) return
        renaming = ""
        if (!keepHistory) {
            history = history.slice(0, hpos + 1).concat([p])
            hpos = history.length - 1
        }
        fm.go(p)
        if (view) view.currentIndex = -1
        focusView()
    }
    function back() { if (hpos > 0) { hpos--; fm.go(history[hpos]); focusView() } }
    function forward() { if (hpos < history.length - 1) { hpos++; fm.go(history[hpos]); focusView() } }
    function up() {
        if (!isFolder || path === "/") return
        var child = path
        go(path.substring(0, path.lastIndexOf("/")) || "/")
        fm.selectPaths([child])
        scrollToSelection()
    }
    function focusView() { if (view) view.forceActiveFocus() }
    function scrollToSelection() { var r = fm.firstSelected(); if (r >= 0 && view) { view.currentIndex = r; view.positionViewAtIndex(r, ListView.Contain) } }
    function selectAndShow(paths) { fm.selectPaths(paths); scrollToSelection() }

    // opening
    function activate(index) {
        var item = fm.get(index)
        if (!item.path) return
        if (fm.isTrash) { return }
        if (item.isDir) { go(item.path); return }
        openSelection()
    }
    function openSelection() {
        var paths = fm.selectedPaths
        if (paths.length === 1 && fm.get(fm.rowOf(paths[0])).isDir) { go(paths[0]); return }
        var files = []
        for (var i = 0; i < paths.length; i++) if (!fm.get(fm.rowOf(paths[i])).isDir) files.push(paths[i])
        var r = Files.openFiles(files)
        if (r.indexOf("run:") === 0) openFailed("run", r.slice(4))
        else if (r.indexOf("choose:") === 0) openFailed("choose", r.slice(7))
    }

    // clicks
    function clicked(index, mouse) {
        focusView()
        if (renaming) commitRename()
        var mode = (mouse.modifiers & Qt.ShiftModifier) && (mouse.modifiers & Qt.ControlModifier) ? "extend"
                 : (mouse.modifiers & Qt.ShiftModifier) ? "range" : (mouse.modifiers & Qt.ControlModifier) ? "toggle" : "single"
        if (mouse.button === Qt.RightButton) mode = "keep"
        fm.select(index, mode)
        view.currentIndex = index
        if (mouse.button === Qt.RightButton) itemMenu(index)
    }
    function middleClicked(index) {
        var item = fm.get(index)
        if (item.isDir) window.newTab(item.path)
    }
    function backgroundClicked(mouse) {
        focusView()
        if (renaming) commitRename()
        if (!(mouse.modifiers & (Qt.ControlModifier | Qt.ShiftModifier))) fm.clearSelection()
        if (mouse.button === Qt.RightButton) backgroundMenu()
    }

    // rename in place
    function startRename() {
        var p = fm.selectedPaths
        if (p.length !== 1 || fm.isTrash || !isFolder && !fm.searching) return
        renaming = p[0]
        scrollToSelection()
    }
    property string renameText: ""
    function commitRename() {
        var from = renaming
        renaming = ""
        var name = renameText.trim()
        if (!from || !name || name === from.split("/").pop()) { focusView(); return }
        var to = Files.rename(from, name)
        if (to) { fm.reload(); fm.selectPaths([to]); scrollToSelection() }
        focusView()
    }
    function cancelRename() { renaming = ""; focusView() }
    function newFolder() {
        if (!isFolder || !fm.writable) return
        var p = Files.newFolder(path, "New folder")
        if (p) { fm.reload(); fm.selectPaths([p]); renaming = p; scrollToSelection() }
    }
    function newFile() {
        if (!isFolder || !fm.writable) return
        var p = Files.newFile(path, "New text file.txt")
        if (p) { fm.reload(); fm.selectPaths([p]); renaming = p; scrollToSelection() }
    }

    // drag and drop
    function uriList(paths) {
        var out = []
        for (var i = 0; i < paths.length; i++) out.push("file://" + encodeURI(paths[i]).replace(/#/g, "%23").replace(/\?/g, "%3F"))
        return out.join("\r\n") + "\r\n"
    }
    function dropInto(folder, drop) {
        if (!drop.hasUrls) return
        var paths = []
        for (var i = 0; i < drop.urls.length; i++) {
            var u = String(drop.urls[i])
            if (u.indexOf("file://") === 0) paths.push(decodeURIComponent(u.slice(7)))
        }
        paths = paths.filter(function (p) { return p !== folder && p.substring(0, p.lastIndexOf("/")) !== folder })
        if (!paths.length) return
        var copy = drop.proposedAction === Qt.CopyAction || drop.proposedAction === Qt.LinkAction
        drop.accept(copy ? Qt.CopyAction : Qt.MoveAction)
        Files.start(copy ? "copy" : "move", paths, folder)
    }

    // keyboard
    property string typed: ""
    Timer { id: typedReset; interval: 900; onTriggered: pane.typed = "" }
    function keyPressed(event) {
        if (renaming) return
        var v = view, n = fm.count
        var shift = event.modifiers & Qt.ShiftModifier
        var cols = viewMode === "icons" ? Math.max(1, Math.floor(v.width / v.cellWidth)) : 1
        var step = 0
        if (event.key === Qt.Key_Down) step = cols
        else if (event.key === Qt.Key_Up) step = -cols
        else if (event.key === Qt.Key_Right && viewMode === "icons") step = 1
        else if (event.key === Qt.Key_Left && viewMode === "icons") step = -1
        else if (event.key === Qt.Key_PageDown) step = 12 * cols
        else if (event.key === Qt.Key_PageUp) step = -12 * cols
        else if (event.key === Qt.Key_Home) step = -n
        else if (event.key === Qt.Key_End) step = n
        if (step !== 0 && n > 0) {
            var i = Math.max(0, Math.min(n - 1, (v.currentIndex < 0 ? (step > 0 ? -1 : n) : v.currentIndex) + step))
            v.currentIndex = i
            fm.select(i, shift ? "range" : "single")
            v.positionViewAtIndex(i, ListView.Contain)
            event.accepted = true
            return
        }
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter) {
            if (event.modifiers & Qt.AltModifier) window.showProperties()
            else if (fm.selectionCount > 0) openSelection()
            event.accepted = true
        } else if (event.key === Qt.Key_Backspace) {
            back(); event.accepted = true
        } else if (event.key === Qt.Key_Escape) {
            fm.clearSelection(); event.accepted = true
        } else if (event.key === Qt.Key_Menu) {
            if (fm.selectionCount > 0) itemMenu(fm.firstSelected()); else backgroundMenu()
            event.accepted = true
        } else if (event.text.length === 1 && event.text > " " && !(event.modifiers & (Qt.ControlModifier | Qt.AltModifier))) {
            typed += event.text
            typedReset.restart()
            var r = fm.rowStartingWith(typed)
            if (r >= 0) { v.currentIndex = r; fm.select(r, "single"); v.positionViewAtIndex(r, ListView.Contain) }
            event.accepted = true
        }
    }

    // ------------------------------------------------------------------ content
    HomePage { anchors.fill: parent; visible: pane.path === "home:"; pane: pane }
    ComputerPage { anchors.fill: parent; visible: pane.path === "computer:"; pane: pane }
    NetworkPage { anchors.fill: parent; visible: pane.path === "network:"; pane: pane }

    Item {
        id: listing
        anchors.fill: parent
        visible: !pane.path.endsWith(":") || fm.isTrash
        DropArea {
            anchors.fill: parent
            enabled: pane.isFolder && fm.writable
            onDropped: (drop) => pane.dropInto(pane.path, drop)
        }
        DetailsView { id: detailsView; anchors.fill: parent; visible: pane.viewMode !== "icons"; pane: pane }
        IconsView { id: iconsView; anchors.fill: parent; visible: pane.viewMode === "icons"; pane: pane }
        Column {
            anchors.centerIn: parent
            spacing: 10
            visible: fm.count === 0 && !fm.busy
            Icon { anchors.horizontalCenter: parent.horizontalCenter; name: fm.error ? "warn" : fm.isTrash ? "trash" : fm.searching || fm.filter ? "search" : "folder"; size: 40; color: Theme.c.textTertiary }
            Text {
                anchors.horizontalCenter: parent.horizontalCenter
                text: fm.error ? fm.error : fm.isTrash ? "The trash is empty" : fm.searching || fm.filter ? "Nothing found" : "This folder is empty"
                color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontTitle
            }
        }
        B.BusyIndicator { anchors.centerIn: parent; running: fm.busy && fm.count === 0; width: 36; height: 36 }
    }
}
