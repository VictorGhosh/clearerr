from backend.obj.library_obj import Library
from backend.obj.media_obj import Show
import sqlite3
import time

import logging
log = logging.getLogger(__name__)

class DB_Handler:

    @staticmethod
    def write_to_sqlite(l: Library, db_path: str) -> None:
        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()

        # media table. clearerr owns this entirely, drop and rebuild
        cursor.execute("DROP TABLE IF EXISTS media")
        cursor.execute("""
            CREATE TABLE media (
                rating_key TEXT PRIMARY KEY,
                tmdb_key TEXT,
                title TEXT,
                media_type TEXT,
                deletion_score REAL,
                poster_url TEXT,
                size INTEGER
            )
        """)

        cursor.execute("DROP TABLE IF EXISTS seasons")
        cursor.execute("""
            CREATE TABLE seasons (
                rating_key TEXT PRIMARY KEY,
                show_rating_key TEXT,
                tmdb_key TEXT,
                title TEXT,
                size INTEGER,
                FOREIGN KEY (show_rating_key) REFERENCES media(rating_key)
            )
        """)

        # exempt table. web app owns this, just has to exist
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS exempt (
                rating_key TEXT PRIMARY KEY,
                exempted_by TEXT,
                exempted_at INTEGER
            )
        """)

        # removal table. web app also owns this one
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS removal_queue (
                rating_key TEXT PRIMARY KEY,
                queued_by TEXT,
                queued_at INTEGER
            )
        """)

        # history of completed removals. clearerr owns this, appended to over time
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS removal_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rating_key TEXT,
                title TEXT,
                media_type TEXT,
                size INTEGER,
                trigger TEXT,
                removed_at INTEGER
            )
        """)

        # write all media
        for item in l.movies + l.shows:
            cursor.execute("""
                INSERT INTO media VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (item.rating_key, item.ids.get('tmdb'), item.title, item.media_type, item.deletion_score,
                    item.poster_url, item.size))

            if isinstance(item, Show):
                for season in item.seasons:
                    cursor.execute("""
                        INSERT INTO seasons VALUES (?, ?, ?, ?, ?)
                    """, (season.rating_key, item.rating_key, season.ids.get('tmdb'), season.title, season.size))

        # clean up exempt and removal entries for media no longer in library
        cursor.execute("""
            DELETE FROM exempt WHERE rating_key NOT IN 
            (SELECT rating_key FROM media UNION SELECT rating_key FROM seasons)
        """)
        cursor.execute("""
            DELETE FROM removal_queue WHERE rating_key NOT IN 
            (SELECT rating_key FROM media UNION SELECT rating_key FROM seasons)
        """)

        conn.commit()
        conn.close()
        log.info(f"Library written to SQLite: {len(l.movies)} movies, {len(l.shows)} shows")

    @staticmethod
    def log_removals(attempted: list, still_present: list, trigger: str, db_path: str) -> None:
        actually_removed = [m for m in attempted if m not in still_present]
        if not actually_removed:
            return

        removed_at = int(time.time())
        rows = [(m.rating_key, m.title, m.media_type, m.size, trigger, removed_at) for m in actually_removed]

        conn = sqlite3.connect(db_path)
        cursor = conn.cursor()
        cursor.executemany("""
            INSERT INTO removal_history (rating_key, title, media_type, size, trigger, removed_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, rows)
        conn.commit()
        conn.close()
        log.info(f"Logged {len(actually_removed)} removals to history (trigger={trigger})")