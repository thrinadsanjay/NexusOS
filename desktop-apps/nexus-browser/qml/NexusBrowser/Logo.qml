import QtQuick

// The Nexus Browser icon (NexusOS hexagon, globe, orbit, copper node), drawn from SVG.
Image {
    property int size: 32
    width: size; height: size
    sourceSize: Qt.size(size * 2, size * 2)
    source: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256"><defs><linearGradient id="h" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#1'
        + 'B3036"/><stop offset="1" stop-color="#0B171B"/></linearGradient><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#6FC3F'
        + 'F"/><stop offset="1" stop-color="#2F7FE0"/></linearGradient></defs><polygon points="128,12 228.5,70 228.5,186 128,244 27.5,186 27.5,70" fill="url(#h)"'
        + ' stroke="#3A9BEA" stroke-opacity=".8" stroke-width="5" stroke-linejoin="round"/><circle cx="128" cy="128" r="54" fill="url(#g)" fill-opacity=".22" str'
        + 'oke="url(#g)" stroke-width="9"/><path d="M74 128h108M128 74c16 15 24 33 24 54s-8 39-24 54c-16-15-24-33-24-54s8-39 24-54z" fill="none" stroke="url(#g)"'
        + ' stroke-width="8" stroke-linejoin="round"/><ellipse cx="128" cy="128" rx="82" ry="30" transform="rotate(-24 128 128)" fill="none" stroke="#E8F1F2" str'
        + 'oke-opacity=".9" stroke-width="7"/><circle cx="200" cy="86" r="10" fill="#C47750"/></svg>')
}
