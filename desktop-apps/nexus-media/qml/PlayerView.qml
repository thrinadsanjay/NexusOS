import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

// Controls over the video: top bar (title, format, queue, back), seek bar with chapters and
// previews, transport, volume, speed, subtitle/audio tracks, A-B loop, screenshot,
// picture-in-picture and full screen. Hides after a pause in mouse movement while playing.
Item {
    id: view
    property bool compact: false
    property bool fullscreen: false
    property bool queueOpen: false
    signal back()
    signal fullscreenToggled()
    signal compactToggled()
    signal openRequested()
    signal addRequested()
    signal subtitleRequested()
    onControlsShownChanged: Player.setSubtitleLift(controlsShown)

    readonly property bool popupOpen: tracksPop.opened || speedPop.opened
    readonly property bool controlsShown: hover.recent || Player.paused || popupOpen || seek.active || Player.idle
    readonly property int hideMs: Player.settings.controls_hide_ms || 2000

    function toggleQueue() { queueOpen = !queueOpen }
    function cycleTrack(kind) {
        const list = Player.tracks.filter(t => t.type === kind)
        if (!list.length) { Player.message(kind === "sub" ? "No subtitles" : "No other audio tracks"); return }
        let i = list.findIndex(t => t.selected)
        const ids = kind === "sub" ? [0].concat(list.map(t => t.id)) : list.map(t => t.id)
        const cur = i < 0 ? 0 : list[i].id
        const next = ids[(ids.indexOf(cur) + 1) % ids.length]
        Player.setTrack(kind, next)
        const t = list.find(x => x.id === next)
        Player.message((kind === "sub" ? "Subtitles: " : "Audio: ") + (t ? t.label : "off"))
    }

    // mouse activity: show controls, hide cursor when idle
    MouseArea {
        id: hover
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        property bool recent: true
        cursorShape: view.controlsShown ? Qt.ArrowCursor : Qt.BlankCursor
        onPositionChanged: { recent = true; hideTimer.restart() }
        onClicked: mouse => {
            if (mouse.button === Qt.RightButton) { Player.togglePause(); return }
            if (clickTimer.running) { clickTimer.stop(); view.fullscreenToggled() } else clickTimer.start()
        }
        onWheel: wheel => Player.changeVolume(wheel.angleDelta.y > 0 ? 5 : -5)
        Timer { id: clickTimer; interval: 250; onTriggered: Player.togglePause() }
        Timer { id: hideTimer; interval: view.hideMs; running: true; onTriggered: hover.recent = false }
    }

    // buffering / error
    Rectangle {
        anchors.centerIn: parent
        visible: Player.buffering
        width: 64; height: 64; radius: 32; color: Qt.rgba(0, 0, 0, 0.55)
        B.BusyIndicator { anchors.centerIn: parent; running: parent.visible; width: 40; height: 40 }
    }
    Column {
        anchors.centerIn: parent
        visible: Player.idle && Player.path === ""
        spacing: 14
        Logo { size: 72; anchors.horizontalCenter: parent.horizontalCenter }
        Text { text: "Nothing is playing"; color: Theme.osd; font.pixelSize: 18; font.weight: Font.DemiBold; anchors.horizontalCenter: parent.horizontalCenter }
        Row {
            spacing: 8; anchors.horizontalCenter: parent.horizontalCenter
            Button2 { text: "Open…"; iconName: "folder"; primary: true; onClicked: view.openRequested() }
            Button2 { text: "Library"; iconName: "home"; onClicked: view.back() }
        }
    }

    // ---- top bar --------------------------------------------------------------------------
    Rectangle {
        id: topBar
        anchors.left: parent.left; anchors.right: queuePanel.left; anchors.top: parent.top
        height: view.compact ? 44 : 86
        opacity: view.controlsShown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.rgba(0, 0, 0, 0.72) }
            GradientStop { position: 1; color: "transparent" }
        }
        Row {
            anchors.left: parent.left; anchors.leftMargin: view.compact ? 8 : 18
            anchors.top: parent.top; anchors.topMargin: view.compact ? 4 : 14
            spacing: 10
            IconButton { osd: true; iconName: "back"; tip: "Library (Ctrl+L)"; onClicked: view.back(); visible: !view.compact }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                visible: !view.compact
                Text { text: Player.title; color: Theme.osd; font.pixelSize: 15; font.weight: Font.Bold; elide: Text.ElideRight; width: Math.min(implicitWidth, topBar.width - 360) }
                Text {
                    text: [Player.fileName !== Player.title ? Player.fileName : "", Player.info].filter(x => x).join(" · ")
                    color: Theme.osdDim; font.pixelSize: 12; elide: Text.ElideRight; width: Math.min(implicitWidth, topBar.width - 360)
                }
            }
        }
        Row {
            anchors.right: parent.right; anchors.rightMargin: view.compact ? 4 : 14
            anchors.top: parent.top; anchors.topMargin: view.compact ? 3 : 14
            spacing: 4
            IconButton { osd: true; iconName: "heart"; active: Player.favourite; tip: Player.favourite ? "Remove from favourites" : "Favourite"; onClicked: Player.toggleFavourite(); visible: !view.compact }
            IconButton { osd: true; iconName: "list"; active: view.queueOpen; tip: "Up next (Q)"; onClicked: view.toggleQueue(); visible: !view.compact }
            IconButton { osd: true; iconName: view.compact ? "full" : "close"; tip: view.compact ? "Back to the full window" : "Close and go to the library"; onClicked: { if (view.compact) view.compactToggled(); else { Player.stop(); view.back() } } }
        }
        // drag the frameless picture-in-picture window
        MouseArea {
            anchors.fill: parent; anchors.rightMargin: 60
            visible: view.compact
            property point start
            onPressed: mouse => { Window.window.startSystemMove() }
        }
    }

    // ---- bottom controls ---------------------------------------------------------------------
    Rectangle {
        id: bottomBar
        anchors.left: parent.left; anchors.right: queuePanel.left; anchors.bottom: parent.bottom
        height: view.compact ? 74 : 128
        opacity: view.controlsShown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 200 } }
        gradient: Gradient {
            GradientStop { position: 0; color: "transparent" }
            GradientStop { position: 1; color: Qt.rgba(0, 0, 0, 0.85) }
        }
        MouseArea { anchors.fill: parent; hoverEnabled: true; onPositionChanged: { hover.recent = true; hideTimer.restart() } }

        SeekBar {
            id: seek
            anchors.left: parent.left; anchors.right: parent.right
            anchors.leftMargin: view.compact ? 10 : 26; anchors.rightMargin: view.compact ? 10 : 26
            anchors.bottom: controls.top; anchors.bottomMargin: view.compact ? 2 : 10
            position: Player.position
            duration: Player.duration
            chapters: Player.chapters
            loopA: Player.loopA; loopB: Player.loopB
            previewImage: Player.previewImage ? "file://" + Player.previewImage : ""
            previewCount: Player.previewCount
            showPreview: !view.compact
            onSeek: seconds => Player.seek(seconds)
        }

        Row {
            id: controls
            anchors.left: parent.left; anchors.leftMargin: view.compact ? 6 : 20
            anchors.bottom: parent.bottom; anchors.bottomMargin: view.compact ? 6 : 16
            spacing: 6
            IconButton { osd: true; iconName: "prev"; tip: "Previous (Shift+N)"; onClicked: Player.previous(); anchors.verticalCenter: parent.verticalCenter }
            IconButton { osd: true; round: true; implicitWidth: view.compact ? 40 : 48; implicitHeight: implicitWidth; iconSize: 22; iconName: Player.paused || Player.idle ? "play" : "pause"; tip: Player.paused ? "Play (Space)" : "Pause (Space)"; onClicked: Player.togglePause(); anchors.verticalCenter: parent.verticalCenter }
            IconButton { osd: true; iconName: "next"; tip: "Next (N)"; onClicked: Player.next(); anchors.verticalCenter: parent.verticalCenter }
            IconButton {
                osd: true; anchors.verticalCenter: parent.verticalCenter
                iconName: Player.muted || Player.volume === 0 ? "mute" : (Player.volume < 50 ? "volLow" : "vol")
                tip: Player.muted ? "Unmute (M)" : "Mute (M)"
                onClicked: Player.toggleMute()
            }
            VolumeBar { visible: !view.compact; value: Player.muted ? 0 : Player.volume; onMoved: value => Player.setVolume(value); anchors.verticalCenter: parent.verticalCenter }
            Text {
                leftPadding: 12
                anchors.verticalCenter: parent.verticalCenter
                text: Player.positionText + " / " + Player.durationText
                color: Theme.osd; font.family: Theme.monoFamily; font.pixelSize: 13
            }
            Text {
                visible: !view.compact && Player.chapter >= 0 && Player.chapters.length > 0
                anchors.verticalCenter: parent.verticalCenter
                leftPadding: 6
                text: visible ? "· " + Player.chapters[Math.min(Player.chapter, Player.chapters.length - 1)].title : ""
                color: Theme.osdDim; font.pixelSize: 13
                elide: Text.ElideRight
                width: Math.min(implicitWidth, Math.max(0, bottomBar.width - 980))
            }
        }

        Row {
            anchors.right: parent.right; anchors.rightMargin: view.compact ? 6 : 20
            anchors.verticalCenter: controls.verticalCenter
            spacing: 4
            visible: !view.compact
            Rectangle {
                anchors.verticalCenter: parent.verticalCenter
                width: speedText.implicitWidth + 20; height: 28; radius: 14
                color: speedMa.containsMouse || speedPop.opened ? Qt.rgba(1, 1, 1, 0.22) : Qt.rgba(1, 1, 1, 0.12)
                Text { id: speedText; anchors.centerIn: parent; text: Number(Player.speed).toLocaleString(Qt.locale("C"), "f", 2).replace(/0$/, "").replace(/\.0$/, "") + "×"; color: Theme.osd; font.pixelSize: 13; font.weight: Font.DemiBold }
                MouseArea { id: speedMa; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: speedPop.opened ? speedPop.close() : speedPop.open() }
                B.ToolTip.visible: speedMa.containsMouse; B.ToolTip.text: "Speed ([ and ])"; B.ToolTip.delay: 600
            }
            IconButton { osd: true; iconName: "cc"; active: Player.tracks.some(t => t.type === "sub" && t.selected); tip: "Subtitles (C)"; onClicked: { tracksPop.tab = "sub"; tracksPop.opened ? tracksPop.close() : tracksPop.open() } }
            IconButton { osd: true; iconName: "audio"; tip: "Audio track"; onClicked: { tracksPop.tab = "audio"; tracksPop.opened ? tracksPop.close() : tracksPop.open() } }
            IconButton { osd: true; iconName: "loop"; active: Player.loopA >= 0; tip: Player.loopB >= 0 ? "Stop A-B loop (A)" : Player.loopA >= 0 ? "Set loop end (A)" : "Loop from here (A)"; onClicked: Player.abLoop() }
            IconButton { osd: true; iconName: "camera"; tip: "Screenshot (S)"; enabled: Player.hasVideo; onClicked: Player.screenshot() }
            IconButton { osd: true; iconName: "pip"; tip: "Picture in picture (P)"; onClicked: view.compactToggled() }
            IconButton { osd: true; iconName: view.fullscreen ? "unfull" : "full"; tip: view.fullscreen ? "Exit full screen (F)" : "Full screen (F)"; onClicked: view.fullscreenToggled() }
        }
        Row {
            anchors.right: parent.right; anchors.rightMargin: 6
            anchors.verticalCenter: controls.verticalCenter
            visible: view.compact
            IconButton { osd: true; iconName: "full"; tip: "Back to the full window"; onClicked: view.compactToggled() }
        }
    }

    // ---- popovers ----------------------------------------------------------------------------------
    Popover {
        id: speedPop
        objectName: "speedPop"
        x: bottomBar.width - width - 300; y: view.height - height - 96
        width: 200
        contentItem: Column {
            spacing: 2
            Repeater {
                model: [0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 3.0]
                delegate: MenuRow {
                    required property var modelData
                    width: 172
                    label: modelData + "×" + (modelData === 1 ? "  Normal" : "")
                    selected: Math.abs(Player.speed - modelData) < 0.001
                    onClicked: { Player.setSpeed(modelData); speedPop.close() }
                }
            }
        }
    }
    TracksPopover {
        id: tracksPop
        objectName: "tracksPop"
        x: bottomBar.width - width - 200; y: view.height - height - 96
        onLoadSubtitle: { close(); view.subtitleRequested() }
    }

    // ---- queue -------------------------------------------------------------------------------------
    QueuePanel {
        id: queuePanel
        anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        width: view.queueOpen && !view.compact ? 340 : 0
        visible: width > 0
        clip: true
        Behavior on width { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
        onCloseRequested: view.queueOpen = false
        onOpenRequested: view.addRequested()
    }
}
