from prometheus_client import CollectorRegistry, Gauge, generate_latest

from backend.api.os_storage import OS_Storage
from backend.util.run_util import get_last_run, get_next_run, is_running

def get_metrics(conn, rules: dict, connections: dict) -> bytes:
    '''Everything on /metrics for Prometheus. Only totals, anyone who can open Clearerr can open it'''
    # new registry each time, all the values are read from the database and disk anyway
    registry = CollectorRegistry()

    library_size = Gauge("clearerr_library_size_bytes", "Size of the library", ["type"], registry=registry)
    library_items = Gauge("clearerr_library_items", "Items in the library", ["type"], registry=registry)
    # the graphs need both, even if there are only movies
    for media_type in ["movie", "show"]:
        library_size.labels(media_type).set(0)
        library_items.labels(media_type).set(0)
    for media_type, size, count in conn.execute("SELECT media_type, SUM(size), COUNT(*) FROM media GROUP BY media_type"):
        library_size.labels(media_type).set(size or 0)
        library_items.labels(media_type).set(count)
    library_items.labels("season").set(conn.execute("SELECT COUNT(*) FROM seasons").fetchone()[0])

    exempt = Gauge("clearerr_exempt_items", "Items marked as exempt", registry=registry)
    exempt.set(conn.execute("SELECT COUNT(*) FROM exempt").fetchone()[0])
    queued = Gauge("clearerr_queued_items", "Items scheduled for removal", registry=registry)
    queued.set(conn.execute("SELECT COUNT(*) FROM removal_queue").fetchone()[0])

    removed_size = Gauge("clearerr_removed_bytes", "Size of everything removed so far", ["trigger"], registry=registry)
    removed_items = Gauge("clearerr_removed_items", "Items removed so far", ["trigger"], registry=registry)
    # start at 0 or the first removal has nothing to be compared to
    for trigger in ["scheduled", "storage_cleanup"]:
        removed_size.labels(trigger).set(0)
        removed_items.labels(trigger).set(0)
    for trigger, size, count in conn.execute("SELECT trigger, SUM(size), COUNT(*) FROM removal_history GROUP BY trigger"):
        removed_size.labels(trigger).set(size or 0)
        removed_items.labels(trigger).set(count)

    disk_total, disk_used, disk_free = OS_Storage().get_disk_usage()
    Gauge("clearerr_disk_total_bytes", "Size of the share", registry=registry).set(disk_total)
    Gauge("clearerr_disk_used_bytes", "Used space on the share", registry=registry).set(disk_used)
    Gauge("clearerr_disk_free_bytes", "Free space on the share", registry=registry).set(disk_free)

    target = Gauge("clearerr_target_free_bytes", "Free space that cleanup aims for", registry=registry)
    target.set(rules["goal"]["free_percentage"] * 0.01 * disk_total)

    Gauge("clearerr_dry_run", "1 if nothing is really removed", registry=registry).set(rules["goal"]["dry_run"])
    Gauge("clearerr_running", "1 during a run", registry=registry).set(is_running())
    last_run = get_last_run()
    if last_run and "finished_at" in last_run: # not in files from older versions
        Gauge("clearerr_last_run_timestamp_seconds", "When the last run finished", registry=registry).set(last_run["finished_at"])
        Gauge("clearerr_last_run_duration_seconds", "How long the last run took", registry=registry).set(last_run["finished_at"] - last_run["started_at"])
        Gauge("clearerr_last_run_success", "1 if the last run did not fail", registry=registry).set(not last_run["failed"])
    next_run = get_next_run()
    if next_run:
        Gauge("clearerr_next_run_timestamp_seconds", "When the next run starts", registry=registry).set(next_run.timestamp())

    connection_up = Gauge("clearerr_connection_up", "1 if the app answered the last check", ["app"], registry=registry)
    for name, up in connections.items():
        connection_up.labels(name).set(up)

    return generate_latest(registry)
