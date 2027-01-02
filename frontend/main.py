from fastapi import FastAPI, Request, Depends, Form, HTTPException, Query
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import sqlite3
import yaml
import logging
import os
import time
from contextlib import asynccontextmanager
from ipaddress import ip_address, ip_network
from pathlib import Path
from threading import Thread
from datetime import datetime, timedelta, time as dt_time
from typing import Literal

from backend.api.cloudflare_api import Cloudflare_API
from backend.api.os_storage import human_size, OS_Storage
from backend.api.plex_api import Plex_API
from backend.api.prometheus_api import Prometheus_API
from backend.api.radarr_api import Radarr_API
from backend.api.seerr_api import Seerr_API
from backend.api.sonarr_api import Sonarr_API
from backend.api.tautulli_api import Tautulli_API
from backend.api.tmdb_api import Tmdb_API
from backend.util.log_util import read_log
from backend.util.metrics_util import get_metrics
from backend.util.run_util import get_last_run, get_next_run, is_running, start_run, update_cron
from settings.config import config

BASE_DIR = Path(__file__).resolve().parent
LOGS_PER_PAGE = 100
HOUR_OPTIONS = [1, 2, 3, 4, 6, 8, 12, 24] # has to fit in a day

log = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    Thread(target=check_connections, daemon=True).start()
    yield

app = FastAPI(lifespan=lifespan)
cloudflare = Cloudflare_API()

# made by the backend, the folder is missing until it has run with Prometheus connected
app.mount("/graphs", StaticFiles(directory=config._GRAPHS_PATH, check_dir=False))

# api class, then the names of its url and key in config. those also need to be in config.CONNECTIONS
CONNECTIONS = {
    "Plex": (Plex_API, "PLEX_URL", "PLEX_TOKEN"),
    "Tautulli": (Tautulli_API, "TAUTULLI_URL", "TAUTULLI_KEY"),
    "Sonarr": (Sonarr_API, "SONARR_URL", "SONARR_KEY"),
    "Radarr": (Radarr_API, "RADARR_URL", "RADARR_KEY"),
    "Seerr": (Seerr_API, "SEERR_URL", "SEERR_KEY"),
    "Jellyfin": (None, None, None), # only has a public url
    "TMDB": (Tmdb_API, None, "TMDB_TOKEN"), # url never changes
    "Prometheus": (Prometheus_API, "PROMETHEUS_URL", None), # no login
}

# where users can open them, for the links on the library page. also need to be in config.CONNECTIONS
PUBLIC_URLS = {
    "Seerr": "SEERR_PUBLIC_URL",
    "Jellyfin": "JELLYFIN_PUBLIC_URL",
}

connection_health = {} # name and if it worked, for /metrics
plex_id = None # links to plex need the id of the server

def check_connections():
    '''runs in the background every 5 minutes, so /metrics never has to wait for the other apps'''
    global plex_id
    while True:
        for name, (api, url_setting, key_setting) in CONNECTIONS.items():
            args = {}
            if url_setting:
                args["base_url"] = getattr(config, url_setting)
            if key_setting:
                args["api_key"] = getattr(config, key_setting)
            # not set up, so it can not be down either
            if not api or not all(args.values()):
                continue

            try:
                connection_health[name] = api(**args).test_connection() is None
                if name == "Plex" and connection_health[name]:
                    plex_id = api(**args).get_api_query('get_identity')['machineIdentifier']
            except Exception as e:
                log.error(f"Failed to check {name}: {e}")
                connection_health[name] = False
        time.sleep(300)

templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

def datetimeformat(value):
    return datetime.fromtimestamp(value).strftime("%m-%d-%y")

def duration(seconds):
    return str(timedelta(seconds=int(seconds)))

def runtime(value):
    return datetime.fromtimestamp(value).strftime("%m-%d-%y %I:%M %p")

templates.env.filters["datetimeformat"] = datetimeformat
templates.env.filters["runtime"] = runtime
templates.env.filters["duration"] = duration
templates.env.filters["humansize"] = human_size

def is_local_admin(request: Request) -> bool:
    '''opened straight from LOCAL_ADMIN_NETWORK, not through cloudflare or another proxy'''
    if not config.LOCAL_ADMIN_NETWORK or "Cf-Ray" in request.headers or "X-Forwarded-For" in request.headers:
        return False
    return ip_address(request.client.host) in ip_network(config.LOCAL_ADMIN_NETWORK, strict=False)

def get_email(request: Request) -> str | None:
    if is_local_admin(request):
        return config.ADMIN_EMAIL
    # NOTE: Cf-Access-Authenticated-User-Email can be faked by anyone who skips cloudflare, the token can not
    return cloudflare.get_email(request.headers.get("Cf-Access-Jwt-Assertion"))

def has_admin_login(request: Request) -> bool:
    '''only for the view as user switch, everything else should use is_admin'''
    email = get_email(request)
    return bool(email) and email.lower() == config.ADMIN_EMAIL.strip().lower()

def is_admin(request: Request) -> bool:
    # the cookie can only take admin away, never give it
    return has_admin_login(request) and "view_as_user" not in request.cookies

def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Admin only")

def require_htmx(request: Request):
    '''other websites can send forms here from the browser of the admin, but not with this header'''
    if "HX-Request" not in request.headers:
        raise HTTPException(status_code=403, detail="Only works from the Clearerr page")

templates.env.globals["is_admin"] = is_admin
templates.env.globals["has_admin_login"] = has_admin_login

def get_db():
    conn = sqlite3.connect(config._DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def has_library() -> bool:
    '''new install, there is no library until the backend has run with working connections'''
    return os.path.exists(config._DB_PATH) and os.path.getsize(config._DB_PATH) > 0

def get_seasons(conn) -> dict:
    '''seasons grouped by the rating key of their show'''
    rows = conn.execute("""
        SELECT s.*, e.exempted_at, e.exempted_by, r.queued_at, r.queued_by
        FROM seasons s
        LEFT JOIN exempt e ON e.rating_key = s.rating_key
        LEFT JOIN removal_queue r ON r.rating_key = s.rating_key
        ORDER BY s.rowid
    """).fetchall()
    seasons = {}
    for row in rows:
        seasons.setdefault(row["show_rating_key"], []).append(row)
    return seasons

def get_library(q: str = "", sort: str = "title") -> tuple[list, dict]:
    '''movies and shows, and the seasons of the shows'''
    if not has_library():
        return [], {}

    conn = get_db()
    order = "title" if sort == "title" else "deletion_score ASC"
    media = conn.execute(f"""
        SELECT m.*, e.exempted_at, e.exempted_by, r.queued_at, r.queued_by
        FROM media m
        LEFT JOIN exempt e ON e.rating_key = m.rating_key
        LEFT JOIN removal_queue r ON r.rating_key = m.rating_key
        WHERE m.title LIKE ?
        ORDER BY {order}
    """, (f"%{q}%",)).fetchall()
    seasons = get_seasons(conn)
    conn.close()
    return media, seasons

def get_item(conn, rating_key: str):
    '''movie, show or season. seasons use the poster of their show'''
    return conn.execute("""
        SELECT m.*, e.exempted_at, r.queued_at
        FROM (
            SELECT rating_key, title, poster_url FROM media
            UNION ALL
            SELECT s.rating_key, s.title, p.poster_url
            FROM seasons s
            JOIN media p ON p.rating_key = s.show_rating_key
        ) m
        LEFT JOIN exempt e ON e.rating_key = m.rating_key
        LEFT JOIN removal_queue r ON r.rating_key = m.rating_key
        WHERE m.rating_key = ?
    """, (rating_key,)).fetchone()

def obfuscate_email(email: str | None) -> str:
    if not email or email == "unknown":
        return "unknown"
    local = email.split("@")[0]
    if len(local) <= 3:
        return local[0] + "*" * (len(local) - 1)
    return local[:3] + "*" * (min(len(local) - 5, 5)) + local[-2:]

def get_rules() -> dict:
    with open(config._RULES_PATH) as f:
        return yaml.safe_load(f)

def get_links() -> dict:
    '''what the links on the library page start with, the ones that are not set are hidden'''
    return {"plex_id": plex_id, "seerr_url": config.SEERR_PUBLIC_URL, "jellyfin_url": config.JELLYFIN_PUBLIC_URL}

def run_status(request: Request, running: bool, error: str | None = None):
    return templates.TemplateResponse(request=request, name="partials/run_status.html", context={
        "running": running,
        "error": error,
        "dry_run": get_rules()["goal"]["dry_run"],
        "last_run": get_last_run(),
        "next_run": get_next_run(),
        "every_hours": config.RUN_EVERY_HOURS,
        "cron": config.BACKEND_CRON,
    })

@app.exception_handler(403)
def forbidden(request: Request, e: HTTPException):
    return templates.TemplateResponse(request=request, name="forbidden.html", context={"message": e.detail}, status_code=403)

@app.get("/")
def index(request: Request, section: str = ""):
    if not has_library() and is_admin(request):
        return RedirectResponse(url="/settings/connections")
    media, seasons = get_library()
    return templates.TemplateResponse(request=request, name="index.html", context={"media": media, "seasons": seasons, "section": section, **get_links()})

@app.get("/stats")
def stats(request: Request):
    if not has_library():
        return RedirectResponse(url="/")

    conn = get_db()
    sizes = conn.execute("""
        SELECT media_type, SUM(size) AS total_size, COUNT(*) AS count
        FROM media GROUP BY media_type
    """).fetchall()
    removals = conn.execute("""
        SELECT * FROM removal_history ORDER BY removed_at DESC LIMIT 100
    """).fetchall()
    conn.close()

    disk_total, disk_used, disk_free = OS_Storage().get_disk_usage()

    stat_tiles = [
        {"title": f"{row['media_type'].capitalize()}s", "value": human_size(row['total_size']), "desc": f"{row['count']} items"}
        for row in sizes
    ] + [
        {"title": "Disk Used", "value": human_size(disk_used), "desc": f"of {human_size(disk_total)} total"},
        {"title": "Disk Free", "value": human_size(disk_free), "desc": None},
    ]

    graphs = []
    for path in sorted(Path(config._GRAPHS_PATH).glob("*.png")):
        # the time makes browsers get the new one after each run
        graphs.append({"title": path.stem.replace("_", " ").title(), "url": f"/graphs/{path.name}?v={int(path.stat().st_mtime)}"})

    return templates.TemplateResponse(request=request, name="stats.html", context={
        "stat_tiles": stat_tiles,
        "graphs": graphs,
        "removals": removals,
    })

@app.get("/metrics")
def metrics():
    if not has_library():
        raise HTTPException(status_code=503, detail="No library yet")

    conn = get_db()
    data = get_metrics(conn, get_rules(), dict(connection_health))
    conn.close()
    return Response(data, media_type="text/plain; version=0.0.4")

@app.get("/runs", dependencies=[Depends(require_admin)])
def runs(request: Request):
    return templates.TemplateResponse(request=request, name="runs.html", context={
        "every_hours": config.RUN_EVERY_HOURS or 24,
        "start": config.RUN_START,
        "hour_options": HOUR_OPTIONS,
        "now": datetime.now(),
    })

@app.get("/runs/status", dependencies=[Depends(require_admin)])
def runs_status(request: Request):
    return run_status(request, is_running())

@app.get("/runs/confirm", dependencies=[Depends(require_admin)])
def runs_confirm(request: Request):
    return templates.TemplateResponse(request=request, name="partials/run_confirm.html", context={"dry_run": get_rules()["goal"]["dry_run"]})

@app.post("/runs/start", dependencies=[Depends(require_admin), Depends(require_htmx)])
def runs_start(request: Request, dry_run: bool = Form()):
    # rules.yaml could have changed after the admin confirmed
    if dry_run != get_rules()["goal"]["dry_run"]:
        return run_status(request, is_running(), "Dry run was just changed, nothing was started")
    if not is_running():
        start_run()
    return run_status(request, True)

@app.post("/runs/schedule", dependencies=[Depends(require_admin), Depends(require_htmx)])
def runs_schedule(request: Request, every_hours: int = Form(), start: dt_time = Form()):
    if every_hours not in HOUR_OPTIONS:
        raise HTTPException(status_code=422, detail="Has to fit in a day")
    config.save_schedule({"RUN_EVERY_HOURS": every_hours, "RUN_START": start.strftime("%H:%M")})
    update_cron()
    return run_status(request, is_running())

@app.get("/settings/rules")
def settings_rules(request: Request):
    return templates.TemplateResponse(request=request, name="settings_rules.html", context={"rules": get_rules()})

@app.get("/settings/connections", dependencies=[Depends(require_admin)])
def settings_connections(request: Request):
    # never send the keys to the page, only if they are set
    connections = []
    for name, (api, url_setting, key_setting) in CONNECTIONS.items():
        public_setting = PUBLIC_URLS.get(name)
        required = [setting for setting in (url_setting, key_setting) if setting] or [public_setting]
        connections.append({
            "name": name,
            "has_test": api is not None,
            "has_url": url_setting is not None,
            "url": getattr(config, url_setting) if url_setting else None,
            "needs_key": key_setting is not None,
            "has_key": bool(key_setting and getattr(config, key_setting)),
            "has_public_url": public_setting is not None,
            "public_url": getattr(config, public_setting) if public_setting else None,
            "is_set": all(getattr(config, setting) for setting in required),
        })
    return templates.TemplateResponse(request=request, name="settings_connections.html", context={"connections": connections})

@app.post("/settings/connections/{name}", dependencies=[Depends(require_admin), Depends(require_htmx)])
def connection_submit(request: Request, name: str, action: str = Form(), url: str = Form(""), key: str = Form(""), public_url: str = Form("")):
    '''test a connection, and save it if the test passed and action is save. action is check for the label on a card'''
    if name not in CONNECTIONS:
        raise HTTPException(status_code=404, detail="Unknown connection")
    api, url_setting, key_setting = CONNECTIONS[name]

    args = {}
    changes = {}
    if url_setting:
        args["base_url"] = changes[url_setting] = url.strip().rstrip("/")
    if key_setting:
        # the page does not know the key, empty means it was not changed
        args["api_key"] = changes[key_setting] = key.strip() or getattr(config, key_setting)
    if name in PUBLIC_URLS:
        changes[PUBLIC_URLS[name]] = public_url.strip().rstrip("/")

    if not api:
        error = None # nothing to test
    elif not all(args.values()):
        error = "URL or API key is missing"
    else:
        error = api(**args).test_connection()

    if action == "save" and not error:
        config.save_connections(changes)
        return Response(headers={"HX-Refresh": "true"}) # closes the window and shows the new card

    return templates.TemplateResponse(request=request, name="partials/connection_result.html", context={"error": error, "action": action})

@app.get("/logs", dependencies=[Depends(require_admin)])
def logs(request: Request, name: Literal["clearerr", "removals", "exemptions"] = "clearerr", level: str = "", page: int = Query(1, ge=1)):
    start = (page - 1) * LOGS_PER_PAGE
    entries = read_log(config, name, level, start + LOGS_PER_PAGE + 1) # one more to know if there are older ones
    return templates.TemplateResponse(request=request, name="logs.html", context={
        "entries": entries[start:start + LOGS_PER_PAGE],
        "has_older": len(entries) > start + LOGS_PER_PAGE,
        "name": name,
        "level": level,
        "page": page,
    })

@app.post("/view-as-user")
def view_as_user(request: Request):
    '''switch between the admin and user view'''
    if not has_admin_login(request):
        raise HTTPException(status_code=403, detail="Admin only")
    resp = RedirectResponse(url="/", status_code=303)
    if "view_as_user" in request.cookies:
        resp.delete_cookie("view_as_user")
    else:
        resp.set_cookie("view_as_user", "1", httponly=True, samesite="lax") # gone when the browser closes
    return resp

@app.get("/search")
def search(request: Request, q: str = "", sort: str = "title", section: str = ""):
    media, seasons = get_library(q, sort)
    return templates.TemplateResponse(request=request, name="partials/media_grid.html", context={"media": media, "seasons": seasons, "section": section, **get_links()})

@app.get("/exempt/confirm/{rating_key}")
def exempt_confirm(request: Request, rating_key: str):
    conn = get_db()
    item = get_item(conn, rating_key)
    conn.close()
    return templates.TemplateResponse(request=request, name="exempt_confirm.html", context={"item": item})

@app.post("/exempt/toggle/{rating_key}")
def exempt_toggle(request: Request, rating_key: str):
    user = obfuscate_email(get_email(request))
    conn = get_db()
    existing = conn.execute("SELECT rating_key FROM exempt WHERE rating_key = ?", (rating_key,)).fetchone()
    if existing:
        conn.execute("DELETE FROM exempt WHERE rating_key = ?", (rating_key,))
    else:
        conn.execute("INSERT INTO exempt (rating_key, exempted_at, exempted_by) VALUES (?, ?, ?)", (rating_key, int(time.time()), user))
    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)

@app.get("/remove/confirm/{rating_key}")
def remove_confirm(request: Request, rating_key: str):
    conn = get_db()
    item = get_item(conn, rating_key)
    conn.close()
    return templates.TemplateResponse(request=request, name="remove_confirm.html", context={"item": item})

@app.post("/remove/{rating_key}")
def remove_media(request: Request, rating_key: str):
    user = obfuscate_email(get_email(request))
    conn = get_db()
    existing = conn.execute("SELECT rating_key FROM removal_queue WHERE rating_key = ?", (rating_key,)).fetchone()
    if existing:
        conn.execute("DELETE FROM removal_queue WHERE rating_key = ?", (rating_key,))
    else:
        conn.execute("INSERT INTO removal_queue (rating_key, queued_at, queued_by) VALUES (?, ?, ?)", (rating_key, int(time.time()), user))    
    conn.commit()
    conn.close()
    return RedirectResponse(url="/", status_code=303)