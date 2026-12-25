import sys
import logging
from logging import StreamHandler
from logging.handlers import RotatingFileHandler

from const import LOGGER_FILE_HANDLER_PATH

__all__ = ['setup_logger']

logger = logging.getLogger('logger')
logger.setLevel(logging.DEBUG)

formatter \
    = logging.Formatter('%(asctime)s [%(levelname)s]: %(message)s', datefmt = '%d.%m.%Y %H:%M:%S')

console = StreamHandler(stream = sys.stdout)
console.setLevel(logging.INFO)
console.setFormatter(formatter)

file \
    = RotatingFileHandler(LOGGER_FILE_HANDLER_PATH, maxBytes = 5_000_000, backupCount = 3, encoding = 'utf-8')
file.setLevel(logging.INFO)
file.setFormatter(formatter)


def setup_logger():
    logger.addHandler(console)
    logger.addHandler(file)
