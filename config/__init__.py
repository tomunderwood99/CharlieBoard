"""
MTA LED Controller - Configuration Module

This module contains all configuration, settings, and data mapping functionality.
Hardware-independent map modules can be imported without pulling in dotenv.
"""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .settings import SettingsManager
    from .validation import validate_vehicle_data, validate_settings
    from .bedtime import BedtimeManager

__all__ = ['SettingsManager', 'validate_vehicle_data', 'validate_settings', 'BedtimeManager']


def __getattr__(name: str):
    if name == 'SettingsManager':
        from .settings import SettingsManager
        return SettingsManager
    if name == 'validate_vehicle_data':
        from .validation import validate_vehicle_data
        return validate_vehicle_data
    if name == 'validate_settings':
        from .validation import validate_settings
        return validate_settings
    if name == 'BedtimeManager':
        from .bedtime import BedtimeManager
        return BedtimeManager
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
