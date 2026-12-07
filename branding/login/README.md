# Login (SDDM) branding

The login screen is the `nexus` SDDM theme (`desktop/sddm/nexus/`, packaged in
`nexusos-theme`); see `configs/sddm/README.md`. It reuses the brand masters, with no
duplicate copies:

| Asset | Source |
|-------|--------|
| Greeter background | `branding/wallpapers/nexusos-aurora.svg` (rendered by nexusos-branding) |
| Greeter logo | `branding/logo/nexusos-logo-horizontal.svg` |
| User picture | the user's own picture, else their initial in a teal ring |
