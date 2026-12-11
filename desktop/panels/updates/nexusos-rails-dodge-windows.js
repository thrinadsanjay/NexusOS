/*
 * NexusOS: the launcher and System Status rails dodge windows (existing users).
 * SPDX-License-Identifier: GPL-2.0-or-later
 *
 * Plasma runs each script in .../shells/org.kde.plasma.desktop/contents/updates/ once per user
 * (recorded in plasmashellrc, [Updates]). Earlier NexusOS layouts made both rails always visible,
 * so maximized windows stopped short of them. Only the two NexusOS rails change; any other panel,
 * and everything inside the rails, stays as the user left it.
 */
panels().forEach(function (panel) {
    var ours = panel.widgets("org.nexusos.launcher").length > 0 || panel.widgets("org.nexusos.status").length > 0;
    if (ours && (panel.location === "left" || panel.location === "right")) {
        panel.hiding = "dodgewindows";
    }
});
