# Clearerr v2

A self-hosted automation tool for managing storage on a Plexarr stack. Built out of my personal annoyance with existing options that don't account for actual disk usage or user preferences when deciding what to remove.

## The Problem

A media server with only 50% storage used is wasting expensive disk space, while the same server running at 95% requires a full time babysitter to manually and frequently cleanup. Existing tools like Maintainerr don't solve this issue as the removal logic is not ideal and data collection limited by the plex api.

## How it Works

### APIs

The plex api does not provide watch statistics for any users besides the owner, even if they are in the same plex home account, and has wildly inacctuate storage estemates.

Clearerr builds a library model by hitting internal APIs for Plex and Tautulli. It validates the model with Sonarr and Radarr (all media accounted for and pointing to the same folders). Anything they do not have is logged and skipped. Accurate watch data is derived as the most recent value between Plex and Tautulli.

The sonarr and radarr apis are used to safely unmonitor and remove selected items. Shows are removed one season at a time, and the show itself goes with its last season. The seerr api then clears the old request so the media can be requested again. Afterwards targeted update requests are put to Plex and the entire library is validated again.

### Storage and Rules

Clearerr walks the actual library directories to see the real space used by the media and compares it to the free space on the share to determine if and how much removal is required.

It uses a weighted rules engine (defined in settings/rules.yaml) to pick what gets deleted. These rule settings are normalized and weighted such that any media attribute can be added to the yaml file and used as a deciding factor. My current rules include:

- Time since added
- Watch history stats
- Current disk utilization
- User set exemptions and requests

### User Interface

A previous iteration relied on users making specially named Jellyfin playlists to mark media as exempt as Plex will not provide other users collection or playlist data. This method was functional but clunky and required multiple accounts for each user.

In this iteration the media exemptions are set by a custom built and hosted web interface. The data and images are set by the backend script via an internal SQLite database, while the frontend app updates the exemptions on a similar table. Users can log in and mark or unmark media as exempt or schedule for removal. Media scheduled for removal is put at the top of the queue for automated deletions and will be deleted regardless if left queued for a specified amount of time.

 Note this container has no login of its own, in production that is being handled by cloudflare tunnel authentication which supports google oauth. Clearerr uses the email from that login, and only ADMIN_EMAIL can see and edit the connections page. This needs CLOUDFLARE_URL and CLOUDFLARE_AUD to be set. Devices in LOCAL_ADMIN_NETWORK are also admin when they open Clearerr directly, without cloudflare.

\*The images are from an old version before the ability to schedule removals was added
<p align="center">
    <img src=".images/sort_name_iphone.jpg" width="260" alt="Mobile front page sorted by title">
    <img src=".images/sort_remove_iphone.jpg" width="260" alt="Mobile front page sorted by closest removal">
    <img src=".images/change_page_iphone.jpg" width="260" alt="Changes confirmation page">
</p>

### Usage

The container was built on unraid and can be added and setup using the template, my-Clearerr.xml. It currently only works if your media library has separate sub-directories for movies and tv shows, as is recommended by most arr guides anyway. You can set the names of these sub-directories in the template as well.

The connections to Plex, Tautulli, Sonarr, Radarr, Seerr and TMDB are set on the connections page, which needs ADMIN_EMAIL and either the Cloudflare settings or LOCAL_ADMIN_NETWORK in the template. Each one is tested before it is saved. Seerr and Jellyfin can also get a public URL there, it is only used for the links in the library and a link is hidden without it. On a new install start a run on the runs page after saving them to build the library, otherwise it waits for the next scheduled run. They are saved with their API keys in connections.json next to the database. Connections from an older template still work and are all copied there the first time anything is saved.

The schedule is set on the runs page, which is also only for the admin. A run can be started by hand there too, and it really removes media unless dry_run is on in settings/rules.yaml. Until a schedule is saved it runs every day at midnight, or with BACKEND_CRON from an older template.

The folder names in Plex, Sonarr and Radarr must match in order for validation to pass, again this is already recommended by most guides, i.e.

Plex: path : /data/media → /mnt/user/data/media/
Sonarr: path : /data/media/tv/ → /mnt/user/data/media/tv/
Radarr: path : /data/media/movies/ → /mnt/user/data/media/movies/

The graphs on the stats page are drawn at the end of each run with data from Prometheus. Without it the page just has no graphs. Add Clearerr to prometheus.yml, the job name has to be clearerr, then save the Prometheus URL on the connections page.
```yaml
  - job_name: "clearerr"
    static_configs:
      - targets: ["x.x.x.x:8000"]
        labels:
          instance: clearerr
```
There is also a Grafana dashboard in grafana/clearerr.json, Clearerr does not need it. It shows the health of Clearerr and its connections, cleanup stats, the container (needs cAdvisor), the server (needs node exporter) and the logs (needs Loki). Panels without their source just stay empty. Everything that depends on your setup is a dropdown at the top. If there are no logs, change Log label to the Loki label that has the container name.

You can get a TMDB token for free on their website but this will ultimately be an optional backup for fetching image urls if Tautulli becomes unresponsive.

## Future Features

- [x] Support for saving and removing seasons
- [x] Improve UI: add "requested by" field
- [ ] Improve UI: storage metrics and "recently deleted" - most likely be a new page in the UI
- [x] Add periodic health checks, especially for less used api connections like Seererr
- [ ] Migrate to Tautulli for image api instead of direct to tmdb. We can keep tmdb as a backup - less WAN calls and fewer accounts needed
- [ ] to_namespace to a shared util clean up the Actions class (no duplicate to_namespace)
- [ ] Replace sys.exit in process_storage_needs with a return so the function is reusable and testable

## Bugs

- [ ] Sonarr removal requests also somtimes reutrn error codes but are functional
- [x] Possible that tautuli watch data updates are not working for shows or seasons. Logs and comments in that area imply that I left something obvious temporarily that I've since forgotten
- [ ] remove broad except: clauses in clearerr.py and library_obj.py
- [ ] SQLite race condition: backend drops and recreates the media table while the frontend serves queries against it
