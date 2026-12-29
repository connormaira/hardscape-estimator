"""Job types. Adding one means adding a module here with NAME, REQUIRED,
LIMITS, NOT_FOR, SETTINGS and quantities(), and listing it below. Nothing else changes."""
from . import paver_patio

JOB_TYPES = {paver_patio.NAME: paver_patio}
