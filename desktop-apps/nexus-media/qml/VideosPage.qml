import QtQuick
import NexusMedia

PageBase {
    id: pg
    title: "Videos"
    Text { visible: Library.videos.length === 0; text: "No videos yet. Add a folder or open a file."; color: Theme.c.textSecondary; font.pixelSize: 14; topPadding: 20 }
    CardFlow {
        items: Library.videos
        detailFn: it => [it.length, it.info, it.watched ? "watched" : (it.fraction > 0 ? Math.round(it.fraction * 100) + " %" : "")].filter(x => x).join(" · ")
        onPlay: it => pg.playRequested([it.path])
    }
}
