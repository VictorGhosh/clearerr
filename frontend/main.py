from fastapi import FastAPI, Request
from fastapi.templating import Jinja2Templates
import sqlite3
import os
import time
from pathlib import Path
from datetime import datetime

from backend.api.os_storage import human_size, OS_Storage
from settings.config import config

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI()

templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))

def datetimeformat(value):
    return datetime.fromtimestamp(value).strftime("%m-%d-%y")

templates.env.filters["datetimeformat"] = datetimeformat
templates.env.filters["humansize"] = human_size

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

def obfuscate_email(email: str) -> str:
    if not email or email == "unknown":
        return "unknown"
    local = email.split("@")[0]
    if len(local) <= 3:
        return local[0] + "*" * (len(local) - 1)
    return local[:3] + "*" * (min(len(local) - 5, 5)) + local[-2:]

@app.get("/")
def index(request: Request):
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
    return templates.TemplateResponse(request=request, name="index.html", context={"media": media, "seasons": seasons})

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

@app.get("/search")
def search(request: Request, q: str = "", sort: str = "title"):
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
    return templates.TemplateResponse(request=request, name="partials/media_grid.html", context={"media": media, "seasons": seasons})

@app.get("/exempt/confirm/{rating_key}")
def exempt_confirm(request: Request, rating_key: str):
    conn = get_db()
    item = get_item(conn, rating_key)
    conn.close()
    return templates.TemplateResponse(request=request, name="exempt_confirm.html", context={"item": item})

@app.post("/exempt/toggle/{rating_key}")
def exempt_toggle(request: Request, rating_key: str):
    user = obfuscate_email(request.headers.get("Cf-Access-Authenticated-User-Email", "unknown"))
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
    user = obfuscate_email(request.headers.get("Cf-Access-Authenticated-User-Email", "unknown"))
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