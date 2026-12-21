import logging
import os
from logging.handlers import RotatingFileHandler
from paths import ROOT_DIR

LOG_PATH = os.path.join(ROOT_DIR, "companion.log")

def get_logger(name="companion"):
    log = logging.getLogger(name)
    if not log.handlers:
        log.setLevel(logging.INFO)
        fmt = logging.Formatter("[%(asctime)s] [%(name)s] %(message)s", "%H:%M:%S")

        file_handler = RotatingFileHandler(LOG_PATH, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
        file_handler.setFormatter(fmt)
        log.addHandler(file_handler)

        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        log.addHandler(stream_handler)
    return log
