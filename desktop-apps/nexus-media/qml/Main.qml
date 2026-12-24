import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Dialogs
import NexusMedia
import NexusMedia.Video

// Nexus Media main window: the library (Home, Videos, Music, Folders, Settings) and the
// player. The video surface always exists (mpv needs it before loading a file); the library
// is drawn over it while browsing.
B.ApplicationWindow {
    id: win
    width: 1280; height: 800
    minimumWidth: 420; minimumHeight: 260
    visible: true
    title: Player.title ? Player.title + " — Nexus Media" : "Nexus Media"
    color: playerShown ? "#000000" : Theme.c.background
    font.family: Theme.fontFamily

    property string page: "home"
    property bool playerShown: false      // true: the player fills the window
    property bool compact: false          // picture-in-picture: small, frameless, on top
    property rect savedGeometry
    readonly property bool audioMode: Player.kind === "audio" && !Player.hasVideo

    function showPlayer() { playerShown = true }
    function showLibrary() { if (compact) toggleCompact(); playerShown = false; Library.changed() }
    function openFiles(urls) { Player.openMany(urls); showPlayer() }
    function toast(text) { toastText.text = text; toastBox.opacity = 1; toastTimer.restart() }
    function toggleFullscreen() {
        if (compact) toggleCompact()
        win.visibility = win.visibility === B.ApplicationWindow.FullScreen ? B.ApplicationWindow.Windowed : B.ApplicationWindow.FullScreen
    }
    function toggleCompact() {
        if (!compact) {
            if (win.visibility === B.ApplicationWindow.FullScreen) win.visibility = B.ApplicationWindow.Windowed
            savedGeometry = Qt.rect(win.x, win.y, win.width, win.height)
            compact = true
            win.flags = Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
            win.width = 480; win.height = 270
            win.x = Screen.desktopAvailableWidth - win.width - 24
            win.y = Screen.desktopAvailableHeight - win.height - 24
        } else {
            compact = false
            win.flags = Qt.Window
            win.x = savedGeometry.x; win.y = savedGeometry.y
            win.width = savedGeometry.width; win.height = savedGeometry.height
        }
        showPlayer()
    }

    Connections {
        target: Player
        function onMessage(text) { win.toast(text) }
        function onError(text) { win.toast(text) }
        function onMediaChanged() { if (Player.path !== "" && !Player.idle) win.playerShown = true }
    }
    Connections {
        target: App
        function onOpenRequested(urls) { win.openFiles(urls); win.raise(); win.requestActivate() }
    }

    // ---- video (always present) -----------------------------------------------------
    MpvVideo {
        id: video
        objectName: "video"
        anchors.fill: parent
        anchors.rightMargin: win.playerShown && playerView.queueOpen && !win.compact ? 340 : 0
        visible: true
    }
    Rectangle { anchors.fill: parent; color: "#000000"; visible: win.playerShown && !Player.hasVideo && !win.audioMode }

    PlayerView {
        id: playerView
        objectName: "playerView"
        anchors.fill: parent
        visible: win.playerShown && !win.audioMode
        compact: win.compact
        fullscreen: win.visibility === B.ApplicationWindow.FullScreen
        onBack: win.showLibrary()
        onFullscreenToggled: win.toggleFullscreen()
        onCompactToggled: win.toggleCompact()
        onOpenRequested: { fileDialog.append = false; fileDialog.open() }
        onAddRequested: { fileDialog.append = true; fileDialog.open() }
        onSubtitleRequested: subDialog.open()
    }

    NowPlaying {
        anchors.fill: parent
        visible: win.playerShown && win.audioMode
        onBack: win.showLibrary()
    }

    // ---- library ------------------------------------------------------------------------
    Rectangle {
        id: libraryView
        anchors.fill: parent
        visible: !win.playerShown
        color: Theme.c.background

        Rectangle {
            id: sidebar
            width: 230; height: parent.height
            color: Theme.c.sidebar
            Rectangle { anchors.right: parent.right; width: 1; height: parent.height; color: Theme.c.border }
            Column {
                anchors.fill: parent; anchors.margins: 14; anchors.topMargin: 20
                spacing: 3
                Row {
                    spacing: 10; leftPadding: 6; bottomPadding: 16
                    Logo { size: 34 }
                    Text { text: "Nexus Media"; color: Theme.c.text; font.pixelSize: 15; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
                }
                Repeater {
                    model: [
                        { id: "home", label: "Home", icon: "home" },
                        { id: "videos", label: "Videos", icon: "film" },
                        { id: "music", label: "Music", icon: "music" },
                        { id: "folders", label: "Folders", icon: "folder" }
                    ]
                    delegate: NavItem {
                        required property var modelData
                        label: modelData.label; iconName: modelData.icon
                        selected: win.page === modelData.id
                        onClicked: win.page = modelData.id
                    }
                }
                NavItem { label: "Network stream"; iconName: "link"; onClicked: streamDialog.open() }
            }
            Column {
                anchors.bottom: parent.bottom; anchors.left: parent.left; anchors.right: parent.right; anchors.margins: 14
                spacing: 6
                NowPlayingChip { width: parent.width; onClicked: win.showPlayer() }
                NavItem { width: parent.width; label: "Settings"; iconName: "gear"; selected: win.page === "settings"; onClicked: win.page = "settings" }
            }
        }

        Loader {
            id: pageLoader
            anchors.left: sidebar.right; anchors.right: parent.right
            anchors.top: parent.top; anchors.bottom: parent.bottom
            source: ({ home: "HomePage.qml", videos: "VideosPage.qml", music: "MusicPage.qml", folders: "FoldersPage.qml", settings: "SettingsPage.qml" })[win.page]
        }
        Connections {
            target: pageLoader.item
            ignoreUnknownSignals: true
            function onOpenRequested() { fileDialog.append = false; fileDialog.open() }
            function onFolderRequested() { folderDialog.open() }
            function onAddFolderRequested() { addFolderDialog.open() }
            function onStreamRequested() { streamDialog.open() }
            function onPlayRequested(paths) { win.openFiles(paths) }
            function onEnqueueRequested(paths) { Player.enqueue(paths) }
            function onToast(text) { win.toast(text) }
        }
    }

    // ---- drag and drop ---------------------------------------------------------------------
    DropArea {
        anchors.fill: parent
        onDropped: drop => {
            if (!drop.hasUrls) return
            const urls = drop.urls.map(u => u.toString())
            if (urls.length === 1 && /\.(srt|ass|ssa|vtt|sub)$/i.test(urls[0]) && !Player.idle) Player.loadSubtitle(urls[0])
            else if (!Player.idle && (drop.modifiers & Qt.ShiftModifier)) Player.enqueue(urls)
            else win.openFiles(urls)
            drop.accept()
        }
        Rectangle {
            anchors.fill: parent; anchors.margins: 12
            visible: parent.containsDrag
            radius: 18; color: Qt.rgba(0.07, 0.23, 0.25, 0.85)
            border.color: Theme.c.accent; border.width: 2
            Column {
                anchors.centerIn: parent; spacing: 10
                Icon { name: "drop"; size: 44; color: Theme.c.accent; anchors.horizontalCenter: parent.horizontalCenter }
                Text { text: "Drop to play"; color: "#E8F1F2"; font.pixelSize: 20; font.weight: Font.DemiBold; anchors.horizontalCenter: parent.horizontalCenter }
                Text { text: "Subtitles join what is playing · Shift adds to the queue"; color: "#B8C7CA"; font.pixelSize: 13; anchors.horizontalCenter: parent.horizontalCenter }
            }
        }
    }

    // ---- dialogs ------------------------------------------------------------------------------
    FileDialog {
        id: fileDialog
        title: "Open media"
        property bool append: false
        fileMode: FileDialog.OpenFiles
        nameFilters: ["Media files (" + App.mediaGlobs + ")", "All files (*)"]
        onAccepted: append ? Player.enqueue(selectedFiles.map(u => u.toString())) : win.openFiles(selectedFiles.map(u => u.toString()))
    }
    FolderDialog {
        id: folderDialog
        title: "Play a folder"
        onAccepted: win.openFiles([selectedFolder.toString()])
    }
    FolderDialog {
        id: addFolderDialog
        title: "Add a folder to the library"
        onAccepted: win.toast(Library.addFolder(selectedFolder.toString()))
    }
    FileDialog {
        id: subDialog
        title: "Load subtitles"
        nameFilters: ["Subtitles (*.srt *.ass *.ssa *.vtt *.sub)", "All files (*)"]
        onAccepted: Player.loadSubtitle(selectedFile.toString())
    }
    StreamDialog { id: streamDialog; onAccepted: url => win.openFiles([url]) }

    // ---- toast -----------------------------------------------------------------------------------
    Rectangle {
        id: toastBox
        anchors.horizontalCenter: parent.horizontalCenter
        y: win.playerShown ? 70 : parent.height - height - 30
        width: Math.min(parent.width - 40, toastText.implicitWidth + 32); height: 40; radius: 12
        color: Qt.rgba(0.05, 0.11, 0.13, 0.92); border.color: Theme.c.border
        opacity: 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 180 } }
        Text { id: toastText; anchors.centerIn: parent; width: parent.width - 24; elide: Text.ElideMiddle; horizontalAlignment: Text.AlignHCenter; color: "#E8F1F2"; font.pixelSize: 13 }
        Timer { id: toastTimer; interval: 2200; onTriggered: toastBox.opacity = 0 }
    }

    // ---- keyboard -------------------------------------------------------------------------------
    Shortcut { sequences: ["Space", "K", "Media Play"]; enabled: !win.activeFocusItemIsText; onActivated: Player.togglePause() }
    Shortcut { sequence: "Media Pause"; onActivated: if (!Player.paused) Player.togglePause() }
    Shortcut { sequence: "Media Next"; onActivated: Player.next() }
    Shortcut { sequence: "Media Previous"; onActivated: Player.previous() }
    Shortcut { sequence: "Media Stop"; onActivated: Player.stop() }
    Shortcut { sequence: "Right"; enabled: win.playerShown; onActivated: Player.seekRelative(5) }
    Shortcut { sequence: "Left"; enabled: win.playerShown; onActivated: Player.seekRelative(-5) }
    Shortcut { sequence: "Shift+Right"; enabled: win.playerShown; onActivated: Player.seekRelative(1) }
    Shortcut { sequence: "Shift+Left"; enabled: win.playerShown; onActivated: Player.seekRelative(-1) }
    Shortcut { sequence: "L"; enabled: win.playerShown; onActivated: Player.seekRelative(10) }
    Shortcut { sequence: "J"; enabled: win.playerShown; onActivated: Player.seekRelative(-10) }
    Shortcut { sequence: "Ctrl+Right"; enabled: win.playerShown; onActivated: Player.seekRelative(60) }
    Shortcut { sequence: "Ctrl+Left"; enabled: win.playerShown; onActivated: Player.seekRelative(-60) }
    Shortcut { sequence: "Up"; enabled: win.playerShown; onActivated: Player.changeVolume(5) }
    Shortcut { sequence: "Down"; enabled: win.playerShown; onActivated: Player.changeVolume(-5) }
    Shortcut { sequences: ["Volume Up"]; onActivated: Player.changeVolume(5) }
    Shortcut { sequences: ["Volume Down"]; onActivated: Player.changeVolume(-5) }
    Shortcut { sequences: ["M", "Volume Mute"]; enabled: !win.activeFocusItemIsText; onActivated: Player.toggleMute() }
    Shortcut { sequences: ["F", "F11"]; enabled: !win.activeFocusItemIsText; onActivated: win.toggleFullscreen() }
    Shortcut { sequence: "Escape"; onActivated: {
        if (win.visibility === B.ApplicationWindow.FullScreen) win.visibility = B.ApplicationWindow.Windowed
        else if (win.compact) win.toggleCompact()
    } }
    Shortcut { sequence: "P"; enabled: win.playerShown; onActivated: win.toggleCompact() }
    Shortcut { sequence: "N"; enabled: !win.activeFocusItemIsText; onActivated: Player.next() }
    Shortcut { sequence: "Shift+N"; enabled: !win.activeFocusItemIsText; onActivated: Player.previous() }
    Shortcut { sequence: "PgUp"; enabled: win.playerShown; onActivated: Player.seekChapter(-1) }
    Shortcut { sequence: "PgDown"; enabled: win.playerShown; onActivated: Player.seekChapter(1) }
    Shortcut { sequence: "]"; enabled: win.playerShown; onActivated: Player.stepSpeed(1) }
    Shortcut { sequence: "["; enabled: win.playerShown; onActivated: Player.stepSpeed(-1) }
    Shortcut { sequence: "Backspace"; enabled: win.playerShown; onActivated: Player.setSpeed(1.0) }
    Shortcut { sequence: "."; enabled: win.playerShown; onActivated: Player.frameStep() }
    Shortcut { sequence: ","; enabled: win.playerShown; onActivated: Player.frameBackStep() }
    Shortcut { sequence: "S"; enabled: win.playerShown && !win.activeFocusItemIsText; onActivated: Player.screenshot() }
    Shortcut { sequence: "A"; enabled: win.playerShown; onActivated: Player.abLoop() }
    Shortcut { sequence: "C"; enabled: win.playerShown; onActivated: playerView.cycleTrack("sub") }
    Shortcut { sequence: "Shift+A"; enabled: win.playerShown; onActivated: playerView.cycleTrack("audio") }
    Shortcut { sequence: "Z"; enabled: win.playerShown; onActivated: Player.changeSubDelay(-0.1) }
    Shortcut { sequence: "X"; enabled: win.playerShown; onActivated: Player.changeSubDelay(0.1) }
    Shortcut { sequence: "Q"; enabled: win.playerShown; onActivated: playerView.toggleQueue() }
    Shortcut { sequence: "Ctrl+O"; onActivated: { fileDialog.append = false; fileDialog.open() } }
    Shortcut { sequence: "Ctrl+Shift+O"; onActivated: folderDialog.open() }
    Shortcut { sequence: "Ctrl+U"; onActivated: streamDialog.open() }
    Shortcut { sequence: "Ctrl+L"; onActivated: win.playerShown ? win.showLibrary() : (Player.path !== "" ? win.showPlayer() : undefined) }
    Shortcut { sequence: "Ctrl+Q"; onActivated: Qt.quit() }
    readonly property bool activeFocusItemIsText: activeFocusItem !== null && activeFocusItem.hasOwnProperty("cursorPosition")
}
