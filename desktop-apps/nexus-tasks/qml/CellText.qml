import QtQuick
import NexusSoftware

Text {
    color: Theme.c.text
    font.family: Theme.fontFamily; font.pixelSize: Theme.fontBody
    elide: Text.ElideRight
    font.features: { "tnum": 1 }
}
