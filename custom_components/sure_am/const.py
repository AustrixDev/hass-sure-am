"""Constants for the Sure integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "sure_am"

DEFAULT_TITLE: Final = "Sure"  # if the household has no name
UPDATE_INTERVAL: Final = timedelta(minutes=15)
