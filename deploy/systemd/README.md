# systemd units

These units are examples. The control panel can install, start, stop, and restart
the worker user service automatically; the files remain useful for manual or
packaged deployments. The web viewer and worker are supervised independently.
PostgreSQL is their only shared runtime dependency, and journald stores their logs.

To install them as user services:

1. Edit both files so `ExecStart` points to the installed `video-library`
   executable and `VIDEO_LIBRARY_DSN` points to the intended PostgreSQL database.
2. Copy both files to `~/.config/systemd/user/`.
3. Reload and enable them:

   ```console
   systemctl --user daemon-reload
   systemctl --user enable --now video-library-worker.service
   systemctl --user enable --now video-library-web.service
   ```

Use `journalctl --user -u video-library-worker.service -f` (or the web unit name)
to follow logs. The worker's application-level liveness is stored in the
`worker_heartbeats` table. `WatchdogSec` remains commented out until native
`sd_notify` watchdog pings are implemented.
