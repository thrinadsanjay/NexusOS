import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Dialogs
import NexusMedia

PageBase {
    id: pg
    title: "Settings"
    searchable: false
    readonly property var s: Player.settings

    component SettingRow: Rectangle {
        id: sr
        property string label: ""
        property string hint: ""
        default property alias control: slot.data
        width: parent ? parent.width : 600
        height: Math.max(58, col.implicitHeight + 24)
        color: "transparent"
        Rectangle { width: parent.width; height: 1; color: Theme.c.border; visible: sr.y > 0 }
        Column {
            id: col
            x: 16; anchors.verticalCenter: parent.verticalCenter; width: parent.width - slot.width - 48; spacing: 2
            Text { text: sr.label; color: Theme.c.text; font.pixelSize: 14; font.weight: Font.DemiBold }
            Text { visible: sr.hint !== ""; width: parent.width; wrapMode: Text.WordWrap; text: sr.hint; color: Theme.c.textSecondary; font.pixelSize: 12 }
        }
        Item { id: slot; anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; width: childrenRect.width; height: childrenRect.height }
    }
    component Card: Rectangle {
        default property alias rows: inner.data
        property string heading: ""
        width: parent ? parent.width : 600
        height: inner.implicitHeight + 46
        radius: 12; color: Theme.c.surface; border.color: Theme.c.border
        Text { x: 16; y: 14; text: parent.heading; color: Theme.c.textSecondary; font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 0.8; font.capitalization: Font.AllUppercase }
        Column { id: inner; y: 36; width: parent.width }
    }

    Card {
        heading: "Playback"
        SettingRow { label: "Resume where you left off"; hint: "Videos longer than a minute start again where you stopped"; Toggle { checked: pg.s.resume; onToggled: v => Player.setSetting("resume", v) } }
        SettingRow { label: "Hardware decoding"; hint: Player.hwdecActive && Player.hwdecActive !== "no" ? "In use: " + Player.hwdecActive : "Uses the graphics card when it supports the format; turn off if video shows artefacts"; Toggle { checked: pg.s.hwdec; onToggled: v => Player.setSetting("hwdec", v) } }
        SettingRow {
            label: "Hide controls after"
            Segmented { model: [{ label: "1 s", value: 1000 }, { label: "2 s", value: 2000 }, { label: "4 s", value: 4000 }]; value: pg.s.controls_hide_ms; onPicked: v => Player.setSetting("controls_hide_ms", v) }
        }
    }
    Card {
        heading: "Subtitles"
        SettingRow { label: "Load matching subtitle files"; hint: "Picks up movie.srt, movie.en.srt and similar next to the video"; Toggle { checked: pg.s.sub_auto; onToggled: v => Player.setSetting("sub_auto", v) } }
        SettingRow {
            label: "Preferred languages"; hint: "Language codes in order, e.g. en,hi"
            LangField { value: pg.s.sub_lang; onCommitted: v => Player.setSetting("sub_lang", v) }
        }
        SettingRow { label: "Size"; Segmented { model: [{ label: "S", value: 0.8 }, { label: "M", value: 1.0 }, { label: "L", value: 1.25 }, { label: "XL", value: 1.6 }]; value: Player.subScale; onPicked: v => Player.setSubScale(v) } }
        SettingRow { label: "Background"; Segmented { model: [{ label: "None", value: "none" }, { label: "Box", value: "box" }, { label: "Outline", value: "outline" }]; value: Player.subStyle; onPicked: v => Player.setSubStyle(v) } }
    }
    Card {
        heading: "Audio"
        SettingRow { label: "Preferred audio languages"; hint: "e.g. hi,en"; LangField { value: pg.s.audio_lang; onCommitted: v => Player.setSetting("audio_lang", v) } }
        SettingRow { label: "Volume levelling (ReplayGain)"; hint: "Uses loudness tags in music files"; Segmented { model: [{ label: "Off", value: "no" }, { label: "Track", value: "track" }, { label: "Album", value: "album" }]; value: pg.s.replaygain; onPicked: v => Player.setSetting("replaygain", v) } }
        SettingRow { label: "Equalizer"; Toggle { checked: pg.s.eq_on; onToggled: v => Player.setSetting("eq_on", v) } }
        SettingRow { visible: pg.s.eq_on; label: "Bass"; Segmented { model: [-6, -3, 0, 3, 6].map(v => ({ label: (v > 0 ? "+" : "") + v + " dB", value: v })); value: pg.s.eq_bass; onPicked: v => Player.setSetting("eq_bass", v) } }
        SettingRow { visible: pg.s.eq_on; label: "Treble"; Segmented { model: [-6, -3, 0, 3, 6].map(v => ({ label: (v > 0 ? "+" : "") + v + " dB", value: v })); value: pg.s.eq_treble; onPicked: v => Player.setSetting("eq_treble", v) } }
    }
    Card {
        heading: "General"
        SettingRow {
            label: "Theme"
            Segmented { model: [{ label: "Follow NexusOS", value: "" }, { label: "Dark", value: "dark" }, { label: "Light", value: "light" }]; value: pg.s.dark === null || pg.s.dark === undefined ? "" : (pg.s.dark ? "dark" : "light"); onPicked: v => App.setTheme(v) }
        }
        SettingRow {
            label: "Screenshots"; hint: App.screenshotDir
            Button2 { text: "Change…"; onClicked: shotDialog.open() }
        }
        SettingRow {
            label: "Default player"; hint: App.isDefault ? "Nexus Media opens videos and music" : "Open videos and music with Nexus Media"
            Button2 { text: App.isDefault ? "Is default" : "Make default"; enabled: !App.isDefault; primary: !App.isDefault; onClicked: pg.toast(App.makeDefault()) }
        }
        SettingRow { label: "About"; hint: "Nexus Media " + App.version + " · libmpv " + App.mpvVersion; Item { width: 1; height: 1 } }
    }
    FolderDialog { id: shotDialog; title: "Screenshot folder"; onAccepted: Player.setSetting("screenshot_dir", App.localPath(selectedFolder.toString())) }
}
