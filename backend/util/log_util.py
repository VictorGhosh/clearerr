import logging
import re
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

def setup_logging(config):
    log_path = Path(config._LOG_PATH)
    if not log_path.parent.exists():
        log_path.parent.mkdir(parents=True, exist_ok=True)

    max_bytes = config.LOG_SIZE_MB * 1024 * 1024
    log_level = getattr(logging, config.LOG_LEVEL)
    formatter = logging.Formatter("%(levelname)s %(asctime)s: %(message)s", datefmt="%y-%m-%d %H:%M:%S")

    # main log
    file_handler = RotatingFileHandler(log_path, maxBytes=max_bytes, backupCount=3)
    file_handler.setFormatter(formatter)
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("requests").setLevel(logging.WARNING)
    logging.getLogger("matplotlib").setLevel(logging.WARNING)
    logging.getLogger("PIL").setLevel(logging.WARNING)

    # removals log
    removals_logger = logging.getLogger("removals")
    removals_handler = RotatingFileHandler(log_path.parent / "removals.log", maxBytes=max_bytes, backupCount=3)
    removals_handler.setFormatter(formatter)
    removals_logger.addHandler(removals_handler)
    removals_logger.propagate = False

    # exemptions log
    exemptions_logger = logging.getLogger("exemptions")
    exemptions_handler = RotatingFileHandler(log_path.parent / "exemptions.log", maxBytes=max_bytes, backupCount=3)
    exemptions_handler.setFormatter(formatter)
    exemptions_logger.addHandler(exemptions_handler)
    exemptions_logger.propagate = False

def hide_keys(text: str, config) -> str:
    '''failed requests are logged with their full url, which can have an api key in it'''
    text = re.sub(r"(token|api_?key)=[^&\s]+", r"\1=***", text, flags=re.IGNORECASE)
    for name in dir(config):
        if name.endswith(("_KEY", "_TOKEN")) and getattr(config, name):
            text = text.replace(getattr(config, name), "***")
    return text

def read_log(config, name: str, level: str, limit: int) -> list[dict]:
    '''entries of a log, newest first. name is clearerr, removals or exemptions'''
    log_path = Path(config._LOG_PATH)
    if name != "clearerr":
        log_path = log_path.parent / f"{name}.log"

    entries = []
    # newest file first, backupCount is 3
    for suffix in ["", ".1", ".2", ".3"]:
        path = Path(f"{log_path}{suffix}")
        if not path.exists():
            continue
        file_entries = []
        text = hide_keys(path.read_text(errors="replace"), config)
        for line in text.split("\n"):
            match = re.match(r"([A-Z]+) (\d\d-\d\d-\d\d \d\d:\d\d:\d\d): (.*)", line)
            if match:
                file_entries.append({"level": match[1], "time": match[2], "message": match[3], "details": []})
            elif line and file_entries:
                # traceback or library dump, belongs to the entry above
                file_entries[-1]["details"].append(line)
        entries += [e for e in reversed(file_entries) if not level or e["level"] == level]

        # the files are large, only read the older ones if they are needed
        if len(entries) >= limit:
            break
    return entries[:limit]
