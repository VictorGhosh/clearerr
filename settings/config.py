import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

class Config:

    # App
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO").upper() # INFO DEBUG
    LOG_SIZE_MB = int(os.environ.get("LOG_SIZE_MB", "5"))

    # Schedule. cron is only used until one is saved on the runs page
    BACKEND_CRON = os.environ.get("BACKEND_CRON") or "0 0 * * *"
    RUN_EVERY_HOURS = None
    RUN_START = "00:00"
    
    # Internal APIs. only used until they are saved on the connections page
    PLEX_URL = os.environ.get("PLEX_URL") # "http://x.x.x.x:32400"
    PLEX_TOKEN = os.environ.get("PLEX_TOKEN")

    # no longer in use, only here for jellyfin_api.py
    JELLYFIN_URL = os.environ.get("JELLYFIN_URL") # "http://x.x.x.x:8096"
    JELLYFIN_TOKEN = os.environ.get("JELLYFIN_TOKEN")
    
    TAUTULLI_URL = os.environ.get("TAUTULLI_URL") # "http://x.x.x.x:8181"
    TAUTULLI_KEY = os.environ.get("TAUTULLI_KEY")

    SEERR_URL = os.environ.get("SEERR_URL") # "http://x.x.x.x:5055"
    SEERR_KEY = os.environ.get("SEERR_KEY")

    SONARR_URL = os.environ.get("SONARR_URL") # "http://x.x.x.x:8989"
    SONARR_KEY = os.environ.get("SONARR_KEY")

    RADARR_URL = os.environ.get("RADARR_URL") # "http://x.x.x.x:7878"
    RADARR_KEY = os.environ.get("RADARR_KEY")

    PROMETHEUS_URL = os.environ.get("PROMETHEUS_URL") # "http://x.x.x.x:9090"

    # for the links on the library page, only set on the connections page
    SEERR_PUBLIC_URL = None
    JELLYFIN_PUBLIC_URL = None

    # no longer in use, only here for grafana_api.py
    GRAFANA_URL = os.environ.get("GRAFANA_URL") # "http://x.x.x.x:3000"
    GRAFANA_TOKEN = os.environ.get("GRAFANA_TOKEN")

    # Cloudflare Access login
    CLOUDFLARE_URL = os.environ.get("CLOUDFLARE_URL") # "https://yourteam.cloudflareaccess.com"
    CLOUDFLARE_AUD = os.environ.get("CLOUDFLARE_AUD")
    ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "")
    # everyone here is admin without a login. off if empty
    LOCAL_ADMIN_NETWORK = os.environ.get("LOCAL_ADMIN_NETWORK") # "x.x.x.x" or "x.x.x.0/24"

    # External APIs
    TMDB_TOKEN = os.environ.get("TMDB_TOKEN")
    TMDB_IMAGE_SIZE = os.environ.get("TMDB_IMAGE_SIZE", "w342") # w92, w154, w185, w342, w500, w780, original

    MOVIE_DIR = os.environ.get("_MOVIE_DIR", "/movies")
    SHOWS_DIR = os.environ.get("_SHOWS_DIR", "/tv")

    # Paths should not be changed
    _LOG_PATH = os.environ.get("_LOG_PATH", str(BASE_DIR / "logs" / "clearerr.log"))
    _DB_PATH = os.environ.get("_DB_PATH", str(BASE_DIR / "db" / "clearerr.db"))
    _CONNECTIONS_PATH = os.environ.get("_CONNECTIONS_PATH", str(BASE_DIR / "db" / "connections.json"))
    _SCHEDULE_PATH = os.environ.get("_SCHEDULE_PATH", str(BASE_DIR / "db" / "schedule.json"))
    _LAST_RUN_PATH = os.environ.get("_LAST_RUN_PATH", str(BASE_DIR / "db" / "last_run.json"))
    _LOCK_PATH = os.environ.get("_LOCK_PATH", "/tmp/clearerr.lock")
    _GRAPHS_PATH = os.environ.get("_GRAPHS_PATH", str(BASE_DIR / "db" / "graphs"))
    _RULES_PATH = os.environ.get("_RULES_PATH", str(BASE_DIR / "settings" / "rules.yaml"))
    _PATH_TO_MEDIA = os.environ.get("_PATH_TO_MEDIA", "/media") # map /media

    # Everything that is saved on the connections page
    CONNECTIONS = [
        "PLEX_URL", "PLEX_TOKEN",
        "TAUTULLI_URL", "TAUTULLI_KEY",
        "SONARR_URL", "SONARR_KEY",
        "RADARR_URL", "RADARR_KEY",
        "SEERR_URL", "SEERR_KEY", "SEERR_PUBLIC_URL",
        "JELLYFIN_PUBLIC_URL",
        "TMDB_TOKEN",
        "PROMETHEUS_URL",
    ]

    # Everything that is saved on the runs page
    SCHEDULE = ["RUN_EVERY_HOURS", "RUN_START"]

    def __init__(self):
        self._load(self._CONNECTIONS_PATH, self.CONNECTIONS)
        self._load(self._SCHEDULE_PATH, self.SCHEDULE)

    def _load(self, path: str, names: list) -> None:
        if not os.path.exists(path):
            return
        with open(path) as f:
            saved = json.load(f)
        for name in names:
            if saved.get(name):
                setattr(self, name, saved[name])

    def _save(self, path: str, names: list, changes: dict) -> None:
        '''Saves everything in names, not only the changes, so the template is not needed after this'''
        settings = {name: getattr(self, name) for name in names}
        settings.update(changes)

        # replace it in one step, the backend could be starting right now
        temp_path = f"{path}.tmp"
        with open(temp_path, "w") as f:
            os.chmod(temp_path, 0o600) # can have api keys
            json.dump(settings, f, indent=4)
        os.replace(temp_path, path)

        for name, value in changes.items():
            setattr(self, name, value)

    def save_connections(self, changes: dict) -> None:
        self._save(self._CONNECTIONS_PATH, self.CONNECTIONS, changes)

    def save_schedule(self, changes: dict) -> None:
        self._save(self._SCHEDULE_PATH, self.SCHEDULE, changes)

config = Config()