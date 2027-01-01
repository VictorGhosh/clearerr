from fastapi import FastAPI, Request, Depends, HTTPException
from fastapi.templating import Jinja2Templates
import sqlite3
import yaml
import os
import time
from ipaddress import ip_address, ip_network
from pathlib import Path
from datetime import datetime

from backend.api.cloudflare_api import Cloudflare_API
from backend.api.os_storage import human_size, OS_Storage
from settings.config import config

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI()
cloudflare = Cloudflare_API()

templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

def datetimeformat(value):
    return datetime.fromtimestamp(value).strftime("%m-%d-%y")

templates.env.filters["datetimeformat"] = datetimeformat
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

def is_admin(request: Request) -> bool:
    email = get_email(request)
    return bool(email) and email.lower() == config.ADMIN_EMAIL.strip().lower()

def require_admin(request: Request):
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Admin only")

templates.env.globals["is_admin"] = is_admin

def get_db():
    conn = sqlite3.connect(config._DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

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

@app.get("/")
def index(request: Request, section: str = ""):
    conn = get_db()
    media = conn.execute("""
        SELECT m.*, e.exempted_at, e.exempted_by, r.queued_at, r.queued_by
        FROM media m
        LEFT JOIN exempt e ON e.rating_key = m.rating_key
        LEFT JOIN removal_queue r ON r.rating_key = m.rating_key
        ORDER BY title
    """).fetchall()
    seasons = get_seasons(conn)
    conn.close()
    return templates.TemplateResponse(request=request, name="index.html", context={"media": media, "seasons": seasons, "section": section})

@app.get("/stats")
def stats(request: Request):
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

    return templates.TemplateResponse(request=request, name="stats.html", context={
        "stat_tiles": stat_tiles,
        "removals": removals,
    })

@app.get("/settings/rules")
def settings_rules(request: Request):
    with open(config._RULES_PATH) as f:
        rules = yaml.safe_load(f)
    return templates.TemplateResponse(request=request, name="settings_rules.html", context={"rules": rules})

@app.get("/settings/connections", dependencies=[Depends(require_admin)])
def settings_connections(request: Request):
    # never send the keys to the page, only if they are set
    connections = [
        {"name": "Plex", "url": config.PLEX_URL, "has_key": bool(config.PLEX_TOKEN)},
        {"name": "Tautulli", "url": config.TAUTULLI_URL, "has_key": bool(config.TAUTULLI_KEY)},
        {"name": "Sonarr", "url": config.SONARR_URL, "has_key": bool(config.SONARR_KEY)},
        {"name": "Radarr", "url": config.RADARR_URL, "has_key": bool(config.RADARR_KEY)},
        {"name": "Seerr", "url": config.SEERR_URL, "has_key": bool(config.SEERR_KEY)},
        {"name": "TMDB", "url": "https://api.themoviedb.org", "has_key": bool(config.TMDB_TOKEN)},
    ]
    return templates.TemplateResponse(request=request, name="settings_connections.html", context={"connections": connections})

@app.get("/search")
def search(request: Request, q: str = "", sort: str = "title", section: str = ""):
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
    return templates.TemplateResponse(request=request, name="partials/media_grid.html", context={"media": media, "seasons": seasons, "section": section})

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
    from fastapi.responses import RedirectResponse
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
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/", status_code=303)