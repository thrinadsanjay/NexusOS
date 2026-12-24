import QtQuick
import QtQuick.Layouts
import NexusSoftware
import NexusTasks.Backend

// Run new task: start a program by name, with arguments.
Dialog2 {
    id: rd
    title: "Run new task"
    width: 460
    onOpened: { error.text = ""; field.forceActiveFocus(); field.selectAll() }
    function run() {
        const msg = Tasks.runTask(field.text)
        if (msg === "") { field.text = ""; close() } else error.text = msg
    }
    Label2 { text: "Type the name of a program, with any arguments." }
    Field { id: field; Layout.fillWidth: true; placeholderText: "e.g. konsole"; onAccepted: rd.run() }
    Text { id: error; visible: text !== ""; color: Theme.c.negative; font.family: Theme.fontFamily; font.pixelSize: Theme.fontSmall }
    buttons: [
        Button2 { text: "Cancel"; flat: true; onClicked: rd.close() },
        Button2 { text: "Run"; primary: true; enabled: field.text.trim() !== ""; onClicked: rd.run() }
    ]
}
