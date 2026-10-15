# Mobile layout verification — 2026-10-15

Deployed static shell v25 without service restart. Backup: /opt/backups/akis-mobile-20261015-155042.

- Live browser at 390×844: header 76 px; link form starts at y=284.625; input 51 px; primary action 48 px; document width 390 px, no horizontal overflow.
- At 320×740: input width 246 px; primary action 48 px; document width 320 px; account menu bounds x=76..292.
- Account menu opens, selecting Settings closes it; Escape closes and restores toggle focus.
- Light appearance rendered at 320 px (mobile-v25-light.jpg); dark at 390 px (mobile-v25-dark.jpg).
- At 1280×900: account toggle hidden; navigation flex row; document width 1280 px; main view restored successfully.
- App browser error log empty. Browser tooling telemetry errors are unrelated to the application.
- JS syntax and diff whitespace checks passed before deployment. Scoped temporary UI member deleted after checks.

These are browser viewport checks, not physical iPhone/Safari validation. Downloader/media behavior was not changed or retested in this layout-only update.
