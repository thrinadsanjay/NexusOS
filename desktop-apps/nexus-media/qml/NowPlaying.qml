import QtQuick
import QtQuick.Controls.Basic as B
import NexusMedia

// Music: cover art, title, seek bar, big transport controls; the queue and the equalizer.
Rectangle {
    id: np
    signal back()
    color: Theme.c.background
    gradient: Gradient {
        GradientStop { position: 0; color: Theme.dark ? "#2A1D12" : "#F6EDE4" }
        GradientStop { position: 0.6; color: Theme.c.background }
    }
    IconButton { x: 16; y: 14; iconName: "back"; tip: "Library (Ctrl+L)"; onClicked: np.back() }

    Item {
        id: leftPane
        width: Math.min(520, parent.width * 0.42)
        anchors.top: parent.top; anchors.bottom: parent.bottom
        Column {
            anchors.centerIn: parent
            width: Math.min(400, leftPane.width - 60)
            spacing: 18
            Rectangle {
                width: parent.width; height: width; radius: 18
                color: Theme.c.surfaceElevated
                clip: true
                Icon { anchors.centerIn: parent; name: "music"; size: 90; color: Theme.c.textSecondary; visible: art.status !== Image.Ready }
                Image { id: art; anchors.fill: parent; source: Player.cover ? "file://" + Player.cover : ""; fillMode: Image.PreserveAspectCrop; asynchronous: true }
            }
            Column {
                width: parent.width; spacing: 4
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: Player.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 22; font.weight: Font.Bold }
                Text { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: [Player.artist, Player.album, Player.info].filter(x => x).join(" · "); elide: Text.ElideRight; color: Theme.c.textSecondary; font.pixelSize: 13 }
            }
            Column {
                width: parent.width; spacing: 6
                SeekBar { width: parent.width; osd: false; showPreview: false; position: Player.position; duration: Player.duration; chapters: Player.chapters; loopA: Player.loopA; loopB: Player.loopB; onSeek: s => Player.seek(s) }
                Item {
                    width: parent.width; height: 16
                    Text { text: Player.positionText; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: 12 }
                    Text { anchors.right: parent.right; text: Player.durationText; color: Theme.c.textSecondary; font.family: Theme.monoFamily; font.pixelSize: 12 }
                }
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 14
                IconButton { iconName: "shuffle"; active: Player.shuffle; tip: "Shuffle"; onClicked: Player.setShuffle(!Player.shuffle); anchors.verticalCenter: parent.verticalCenter }
                IconButton { iconName: "prev"; tip: "Previous"; onClicked: Player.previous(); anchors.verticalCenter: parent.verticalCenter }
                IconButton { round: true; implicitWidth: 58; implicitHeight: 58; iconSize: 24; iconName: Player.paused || Player.idle ? "play" : "pause"; tip: "Play / pause (Space)"; onClicked: Player.togglePause(); anchors.verticalCenter: parent.verticalCenter }
                IconButton { iconName: "next"; tip: "Next"; onClicked: Player.next(); anchors.verticalCenter: parent.verticalCenter }
                IconButton { iconName: Player.repeat === "one" ? "repeatOne" : "repeat"; active: Player.repeat !== "off"; tip: "Repeat"; onClicked: Player.cycleRepeat(); anchors.verticalCenter: parent.verticalCenter }
            }
            Row {
                anchors.horizontalCenter: parent.horizontalCenter; spacing: 8
                IconButton { iconName: Player.muted ? "mute" : "vol"; tip: "Mute"; onClicked: Player.toggleMute(); anchors.verticalCenter: parent.verticalCenter }
                VolumeBar { osd: false; width: 160; value: Player.muted ? 0 : Player.volume; onMoved: v => Player.setVolume(v); anchors.verticalCenter: parent.verticalCenter }
            }
        }
    }

    Item {
        anchors.left: leftPane.right; anchors.right: parent.right; anchors.top: parent.top; anchors.bottom: parent.bottom
        anchors.margins: 30; anchors.leftMargin: 10
        Row {
            id: head
            width: parent.width; height: 40; spacing: 8
            Text { text: Player.album || "Up next"; color: Theme.c.text; font.pixelSize: 16; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter; elide: Text.ElideRight; width: Math.min(implicitWidth, parent.width - 340) }
            Text { text: Player.queue.length + " tracks" + (Player.queueLength ? " · " + Player.queueLength : ""); color: Theme.c.textSecondary; font.pixelSize: 13; anchors.verticalCenter: parent.verticalCenter }
        }
        Button2 { anchors.right: parent.right; y: 3; text: Player.favourite ? "Favourite" : "Favourite"; iconName: "heart"; onClicked: Player.toggleFavourite(); primary: Player.favourite }
        ListView {
            id: tracks
            anchors.top: head.bottom; anchors.topMargin: 8
            anchors.bottom: eq.top; anchors.bottomMargin: 16
            width: parent.width
            clip: true
            model: Player.queue
            B.ScrollBar.vertical: B.ScrollBar {}
            delegate: Rectangle {
                id: r
                required property var modelData
                required property int index
                width: tracks.width; height: 42; radius: 8
                color: modelData.playing ? Theme.c.backgroundSecondary : (ma.containsMouse ? Theme.c.surfaceElevated : "transparent")
                Text { x: 12; width: 24; text: r.modelData.playing ? "▶" : r.index + 1; color: r.modelData.playing ? Theme.c.accent : Theme.c.textSecondary; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                Text { x: 46; width: parent.width - 130; text: r.modelData.title; elide: Text.ElideRight; color: Theme.c.text; font.pixelSize: 14; font.weight: r.modelData.playing ? Font.DemiBold : Font.Normal; anchors.verticalCenter: parent.verticalCenter }
                Text { anchors.right: parent.right; anchors.rightMargin: 14; text: r.modelData.length; color: Theme.c.textSecondary; font.pixelSize: 12; anchors.verticalCenter: parent.verticalCenter }
                MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: Player.playIndex(r.modelData.index) }
            }
        }
        Rectangle {
            id: eq
            anchors.bottom: parent.bottom
            width: parent.width; height: eqCol.implicitHeight + 28; radius: 12
            color: Theme.c.surface; border.color: Theme.c.border
            Column {
                id: eqCol
                x: 16; y: 14; width: parent.width - 32; spacing: 10
                Item {
                    width: parent.width; height: 34
                    Row {
                        spacing: 10; anchors.verticalCenter: parent.verticalCenter
                        Icon { name: "eq"; size: 18; color: Theme.c.accent; anchors.verticalCenter: parent.verticalCenter }
                        Column {
                            Text { text: "Equalizer"; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
                            Text { text: "Bass " + np.db(Player.settings.eq_bass) + " · Treble " + np.db(Player.settings.eq_treble) + " · ReplayGain " + Player.settings.replaygain; color: Theme.c.textSecondary; font.pixelSize: 12 }
                        }
                    }
                    Toggle { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; checked: Player.settings.eq_on; onToggled: on => Player.setSetting("eq_on", on) }
                }
                Row {
                    visible: Player.settings.eq_on; spacing: 24
                    Repeater {
                        model: [{ key: "eq_bass", label: "Bass" }, { key: "eq_treble", label: "Treble" }]
                        delegate: Row {
                            required property var modelData
                            spacing: 8
                            Text { text: modelData.label; color: Theme.c.text; font.pixelSize: 13; width: 46; anchors.verticalCenter: parent.verticalCenter }
                            Segmented {
                                model: [-6, -3, 0, 3, 6].map(v => ({ label: (v > 0 ? "+" : "") + v, value: v }))
                                value: Player.settings[modelData.key]
                                onPicked: v => Player.setSetting(modelData.key, v)
                            }
                        }
                    }
                }
            }
        }
    }
    function db(v) { return (v > 0 ? "+" : v < 0 ? "−" : "") + Math.abs(v || 0) + " dB" }
}
