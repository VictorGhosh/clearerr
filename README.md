# Clearerr v3

A self-hosted automation tool for managing storage on a Plexarr stack. Built out of my personal annoyance with existing options that don't account for actual disk usage or user preferences when deciding what to remove.

v1: relied on jellyfin collections
v2: added a front end gui
v3: I finally caved and used AI to flesh out the front end to match arr apps.

## The Problem

A media server with only 50% storage used is wasting expensive disk space, while the same server running at 95% requires a full time babysitter to manually and frequently cleanup. Existing tools like Maintainerr don't solve this issue as the removal logic is not ideal and data collection limited by the plex api.

## How it Works

### APIs

The plex api does not provide watch statistics for any users besides the owner, even if they are in the same plex home account, and has wildly inaccurate storage estimates.

Clearerr builds a library model from Plex and Tautulli and uses the most recent watch date between the two. It validates the model with Sonarr and Radarr, anything they do not have is logged and skipped.

Sonarr and Radarr also do the actual removal, one season at a time for shows. The old Seerr request is cleared so the media can be requested again, then Plex is updated and checked to make sure it is really gone.

### Storage and Rules

Clearerr walks the actual library directories to see the real space used by the media and compares it to the free space on the share to determine if and how much removal is required.

It uses a weighted rules engine (defined in settings/rules.yaml) to pick what gets deleted. These rule settings are normalized and weighted such that any media attribute can be added to the yaml file and used as a deciding factor. My current rules include:

- Time since added
- Watch history stats
- Current disk utilization
- User set exemptions and requests

Exempt media goes to the back of the line, but it can still be removed if nothing else is left.

### User Interface

A previous iteration relied on users making specially named Jellyfin playlists to mark media as exempt as Plex will not provide other users collection or playlist data. This method was functional but clunky and required multiple accounts for each user.

In this iteration the media exemptions are set by a custom built and hosted web interface. The data and images are set by the backend script via an internal SQLite database, while the frontend app updates the exemptions on a similar table. Users can log in and mark or unmark movies, shows or single seasons as exempt or schedule for removal. Media scheduled for removal is put at the top of the queue for automated deletions and will be deleted regardless if left queued for a specified amount of time.

There are also links to Plex, Jellyfin and Seerr, a stats page, and admin pages for connections, runs and logs.

Note this container has no login of its own, in production that is being handled by cloudflare tunnel authentication which supports google oauth. Whoever logs in with ADMIN_EMAIL is admin. No cloudflare? Set LOCAL_ADMIN_NETWORK too and everyone on that network is admin.

<p align="center">
    <img src=".images/library_desktop.jpg" width="800" alt="Library page on desktop">
</p>
<p align="center">
    <img src=".images/seasons_phone.jpg" width="260" alt="Seasons of a show on mobile">
    <img src=".images/remove_phone.jpg" width="260" alt="Removal confirmation on mobile">
    <img src=".images/stats_phone.jpg" width="260" alt="Stats page on mobile">
</p>

### Usage

The container was built on unraid and can be added and setup using the template, my-Clearerr.xml. It currently only works if your media library has separate sub-directories for movies and tv shows, as is recommended by most arr guides anyway. You can set the names of these sub-directories in the template as well.

1. In the template set ADMIN_EMAIL, and either LOCAL_ADMIN_NETWORK or CLOUDFLARE_URL and CLOUDFLARE_AUD
2. Add your apps under Settings > Connections. The Seerr and Jellyfin links need a public URL there
3. Start the first run under System > Runs and set a schedule, the default is every day at midnight

**Runs really delete media.** To try it safely first, map your own copy of settings/rules.yaml to /app/settings/rules.yaml with dry_run set to true.

The folder names in Plex, Sonarr and Radarr must match in order for validation to pass, again this is already recommended by most guides, i.e.

Plex: path : /data/media → /mnt/user/data/media/
Sonarr: path : /data/media/tv/ → /mnt/user/data/media/tv/
Radarr: path : /data/media/movies/ → /mnt/user/data/media/movies/

The graphs on the stats page are optional and need Prometheus. Add this to prometheus.yml (keep the job name), then add Prometheus under Connections.
```yaml
  - job_name: "clearerr"
    static_configs:
      - targets: ["x.x.x.x:8000"]
        labels:
          instance: clearerr
```
There is also a Grafana dashboard in grafana/clearerr.json. Some panels need cAdvisor, node exporter or Loki, without them they just stay empty.

You can get a TMDB token for free on their website but this will ultimately be an optional backup for fetching image urls if Tautulli becomes unresponsive.

## Future Features

- [x] Support for saving and removing seasons
- [x] Improve UI: add "requested by" field
- [x] Improve UI: storage metrics and "recently deleted" - most likely be a new page in the UI
- [x] Add periodic health checks, especially for less used api connections like Seererr
- [ ] Migrate to Tautulli for image api instead of direct to tmdb. We can keep tmdb as a backup - less WAN calls and fewer accounts needed
- [ ] to_namespace to a shared util clean up the Actions class (no duplicate to_namespace)
- [ ] Replace sys.exit in process_storage_needs with a return so the function is reusable and testable

## Bugs

- [ ] Sonarr removal requests also somtimes reutrn error codes but are functional
- [x] Possible that tautuli watch data updates are not working for shows or seasons. Logs and comments in that area imply that I left something obvious temporarily that I've since forgotten
- [ ] remove broad except: clauses in clearerr.py and library_obj.py
- [ ] SQLite race condition: backend drops and recreates the media table while the frontend serves queries against it
