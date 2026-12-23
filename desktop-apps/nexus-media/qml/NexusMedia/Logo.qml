import QtQuick

// The Nexus Media icon (NexusOS hexagon, play glyph, copper node), drawn from SVG.
Image {
    property int size: 32
    width: size; height: size
    sourceSize: Qt.size(size * 2, size * 2)
    source: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs>'
        + '<linearGradient id="h" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1B3036"/><stop offset="1" stop-color="#0B171B"/></linearGradient>'
        + '<linearGradient id="g" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#FFC56B"/><stop offset="1" stop-color="#F08A3C"/></linearGradient></defs>'
        + '<polygon points="128,12 228.5,70 228.5,186 128,244 27.5,186 27.5,70" fill="url(#h)" stroke="#F08A3C" stroke-opacity=".75" stroke-width="5" stroke-linejoin="round"/>'
        + '<path d="M98 76 L184 128 L98 180 Z" fill="url(#g)" stroke="url(#g)" stroke-width="14" stroke-linejoin="round"/>'
        + '<path d="M70 92v72" stroke="#E8F1F2" stroke-width="8" stroke-linecap="round" stroke-opacity=".85"/>'
        + '<path d="M186 76 L206 62" stroke="#C47750" stroke-width="5" stroke-linecap="round"/><circle cx="208" cy="60" r="9" fill="#C47750"/></svg>')
}
