# systemd units

These units are examples. The control panel can install, start, stop, and restart
the worker user service automatically; the files remain useful for manual or
packaged deployments. The web viewer and worker are supervised independently.
PostgreSQL is their only shared runtime dependency, and journald stores their logs.

To install them as user services:

1. Edit the service files so `ExecStart` points to the installed `video-library`
   executable and `VIDEO_LIBRARY_DSN` points to the intended PostgreSQL database.
2. Copy the service and timer files to `~/.config/systemd/user/`.
3. Reload and enable them:

   ```console
   systemctl --user daemon-reload
   systemctl --user enable --now video-library-worker.service
   systemctl --user enable --now video-library-web.service
   systemctl --user enable --now video-library-source-sync.timer
   ```

`video-library-source-sync.timer` wakes twice a day. Its oneshot service only
enqueues sources whose `next_scheduled_at` is due; the supervised worker owns
all YouTube/network activity. Active-job uniqueness prevents a second sync job
for a source that is already queued or running.

Use `journalctl --user -u video-library-worker.service -f` (or the web unit name)
to follow logs. The worker's application-level liveness is stored in the
`worker_heartbeats` table. `WatchdogSec` remains commented out until native
`sd_notify` watchdog pings are implemented.
