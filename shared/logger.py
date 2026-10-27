"""
shared/logger.py
Centralised logging configuration for the whole project.
Usage in any file:
 
    from shared.logger import setup_logger
    logger = setup_logger(__name__)
 
    logger.info("Something happened")
    logger.warning("Something unexpected happened")
    logger.error("Something failed")
 
__name__ automatically becomes the module path, e.g.
"worker.usecases.detect_clothing" — so every log line tells you
exactly which file it came from.
 
This file has zero dependencies on the rest of the project.
Every layer — routes, usecases, adapters, workers — can import
from here safely without breaking the dependency direction rule.

"""

import logging
import sys

# Example output line:
# 2026-06-30 14:32:01 | INFO     | app.usecases.detect_clothing | Starting scan
LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

def setup_logger(name:str, level:int=logging.INFO) -> logging.Logger:
    """
    Args:
        name: usually __name__ of the calling module.
        level: logging.DEBUG, INFO, WARNING, ERROR, or CRITICAL.
               Defaults to INFO — DEBUG is too noisy for normal use.
 
    Returns:
        A configured logging.Logger instance.
    """
    logger = logging.getLogger(name)

    if logger.handlers:
        # Logger already configured, return it as is.
        return logger
    
    logger.setLevel(level)

    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT)
    handler.setFormatter(formatter)
 
    logger.addHandler(handler)

    logger.propagate = False
    
    return logger