import QtQuick
import NexusMedia

PageBase {
    id: pg
    title: Library.albumTracks.length ? "" : "Music"
    property bool songsView: false

    Row {
        spacing: 8
        visible: Library.albumTracks.length === 0
        Segmented {
            model: [{ label: "Albums", value: false }, { label: "Songs", value: true }]
            value: pg.songsView
            onPicked: v => pg.songsView = v
        }
    }
    Text { visible: Library.albums.length === 0; text: "No music yet. Add your Music folder."; color: Theme.c.textSecondary; font.pixelSize: 14; topPadding: 20 }

    // albums
    CardFlow {
        visible: !pg.songsView && Library.albumTracks.length === 0
        square: true
        items: Library.albums.map(a => ({ title: a.album, thumb: a.thumb, length: "", key: a.key, artist: a.artist, tracks: a.tracks, total: a.length, kind: "audio" }))
        detailFn: a => a.artist + " · " + a.tracks + (a.tracks === 1 ? " track" : " tracks")
        onPlay: a => Library.openAlbum(a.key)
    }

    // one album
    Column {
        visible: Library.albumTracks.length > 0
        width: parent.width; spacing: 10
        Row {
            spacing: 12
            IconButton { iconName: "back"; tip: "All albums"; onClicked: Library.openAlbum(""); anchors.verticalCenter: parent.verticalCenter }
            Column {
                anchors.verticalCenter: parent.verticalCenter
                Text { text: Library.albumTracks.length ? (Library.albumTracks[0].album || "Unknown album") : ""; color: Theme.c.text; font.pixelSize: 22; font.weight: Font.Bold }
                Text { text: Library.albumTracks.length ? (Library.albumTracks[0].artist || "Unknown artist") + " · " + Library.albumTracks.length + " tracks" : ""; color: Theme.c.textSecondary; font.pixelSize: 13 }
            }
        }
        Row {
            spacing: 8
            Button2 { text: "Play"; iconName: "play"; primary: true; onClicked: pg.playRequested(Library.albumTracks.map(t => t.path)) }
            Button2 { text: "Add to queue"; iconName: "plus"; onClicked: pg.enqueueRequested(Library.albumTracks.map(t => t.path)) }
        }
        TrackList { width: parent.width; tracks: Library.albumTracks; onPlayAt: i => pg.playRequested(Library.albumTracks.slice(i).map(t => t.path)) }
    }

    // songs
    TrackList {
        visible: pg.songsView && Library.albumTracks.length === 0
        width: parent.width
        showAlbum: true
        tracks: Library.songs
        onPlayAt: i => pg.playRequested(Library.songs.slice(i).map(t => t.path))
    }
}
