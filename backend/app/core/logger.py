import logging
import sys

def setup_logger(name: str = "copilot") -> logging.Logger:
    logger = logging.getLogger(name)
    logger.propagate = False
    if not logger.handlers:
        logger.setLevel(logging.INFO)
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(
            logging.Formatter("%(asctime)s [%(levelname)s] [%(name)s]: %(message)s")
        )
        logger.addHandler(handler)
    return logger

logger = setup_logger("copilot")


# Third-party request logs can contain OAuth codes and mailbox URLs.
for name in ("uvicorn.access", "googleapiclient.http", "googleapiclient.discovery", "httpx"):
    logging.getLogger(name).disabled = True
