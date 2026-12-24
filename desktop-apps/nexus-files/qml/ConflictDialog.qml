import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic as B
import NexusSoftware
import NexusFiles.Backend

// "<name> already exists": replace, skip or keep both (optionally for the rest).
Dialog2 {
    id: cd
    property string jobId: ""
    property var d: ({})
    closePolicy: B.Popup.NoAutoClose
    width: 500
    title: (d.name || "") + " already exists"
    function ask(id, details) { jobId = id; d = details; forAll.checked = false; open() }
    function answer(choice) { Files.answer(jobId, choice, forAll.checked); close() }
    GridLayout {
        Layout.fillWidth: true
        columns: 3; columnSpacing: 14; rowSpacing: 6
        Item { implicitWidth: 1 }
        Text { text: "Copying"; color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
        Text { text: "Already there"; color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
        Text { text: "Size"; color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
        Text { text: cd.d.source_is_dir ? "Folder" : cd.d.sourceSize || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
        Text { text: cd.d.target_is_dir ? "Folder" : cd.d.targetSize || ""; color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
        Text { text: "Modified"; color: Theme.c.textTertiary; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
        Text { text: cd.d.sourceDate || ""; color: cd.d.source_mtime > cd.d.target_mtime ? Theme.c.positive : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
        Text { text: cd.d.targetDate || ""; color: cd.d.target_mtime > cd.d.source_mtime ? Theme.c.positive : Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody }
    }
    Check { id: forAll; text: "Do this for the rest" }
    buttons: [
        Button2 { text: "Cancel"; flat: true; onClicked: cd.answer("cancel") },
        Button2 { text: "Skip"; onClicked: cd.answer("skip") },
        Button2 { text: "Keep both"; onClicked: cd.answer("keep_both") },
        Button2 { text: cd.d.source_is_dir && cd.d.target_is_dir ? "Merge" : "Replace"; primary: true; onClicked: cd.answer("replace") }
    ]
}
