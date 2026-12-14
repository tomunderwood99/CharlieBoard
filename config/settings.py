"""Settings management for CharlieBoard."""

import json
import logging
import os
import tempfile
from typing import Any

from dotenv import load_dotenv

from .validation import DEFAULT_SETTINGS, validate_settings

logger = logging.getLogger(__name__)


def _format_env_value(value: Any) -> str:
    """Format one settings value the way load_settings expects to parse it."""
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return "None"
    return str(value)


def _render_env_text(existing_text: str, settings: dict[str, Any]) -> str:
    """Update managed keys in place and keep comments and unknown keys.

    A managed key that appears twice is written once and the later copy is
    dropped, so a stale duplicate cannot override the new value.
    """
    managed = {key.upper(): _format_env_value(value) for key, value in settings.items()}
    written = set()
    output = []
    for line in existing_text.splitlines(keepends=True):
        content = line.rstrip("\r\n")
        stripped = content.strip()
        has_newline = line.endswith(("\n", "\r"))
        if not stripped or stripped.startswith("#") or "=" not in content:
            output.append(line if has_newline else line + "\n")
            continue
        raw_key, _unused = content.split("=", 1)
        key = raw_key.strip()
        if key.startswith("export "):
            key = key[len("export ") :].strip()
        upper = key.upper()
        if upper in managed:
            if upper not in written:
                output.append(f"{upper}={managed[upper]}\n")
                written.add(upper)
            continue
        output.append(line if has_newline else line + "\n")
    for upper, value in managed.items():
        if upper not in written:
            output.append(f"{upper}={value}\n")
    return "".join(output)


# Keys preserved on web save (route is setup-only in the UI)
DEFAULT_PRESERVE_KEYS = ["route", "show_debugger_options", "save_error_data"]
CLI_PRESERVE_KEYS = ["show_debugger_options", "save_error_data"]


class SettingsManager:
    """Manages loading and saving of display settings."""

    def __init__(self, env_file: str = ".env") -> None:
        """Initialize the settings manager.

        Args:
            env_file: Path to .env file
        """
        # Set up paths - try multiple locations for .env file
        self.utilities_dir = os.path.dirname(os.path.abspath(__file__))
        self.project_root = os.path.dirname(self.utilities_dir)

        # Look for .env file in multiple locations (in order of preference)
        possible_env_paths = [
            # 1. Absolute path if provided
            env_file if os.path.isabs(env_file) else None,
            # 2. Relative to current working directory (most common)
            os.path.join(os.getcwd(), env_file) if not os.path.isabs(env_file) else None,
            # 3. In project root directory
            os.path.join(self.project_root, env_file),
            # 4. In utilities directory (legacy location)
            os.path.join(self.utilities_dir, env_file),
        ]

        # Find the first existing .env file
        self.env_file = None
        for path in possible_env_paths:
            if path and os.path.exists(path):
                self.env_file = path
                break

        # If no existing file found, default to project root for new file creation
        if self.env_file is None:
            self.env_file = os.path.join(self.project_root, env_file)

        self.last_modified = None
        # Missing or unreadable .env is logged once so the stream loop does not
        # spam the log on every SSE event. Cleared after a successful read.
        self._env_problem_logged = False

        # Use the centralized DEFAULT_SETTINGS from validation.py
        self._default_settings = DEFAULT_SETTINGS.copy()

    def get_default_settings(self) -> dict[str, Any]:
        """Get default settings.

        Returns:
            Dictionary containing default settings
        """
        return self._default_settings.copy()

    def load_settings(self) -> dict[str, Any]:
        """Load settings from .env file.

        Returns:
            Dictionary containing settings
        """
        try:
            if not os.path.exists(self.env_file):
                return self.get_default_settings()

            # Force reload environment variables from .env file
            # This ensures we get the latest values, overriding any cached ones
            load_dotenv(self.env_file, override=True)

            # Helper function to get environment variable with default
            def get_env(key: str, default: Any, cast_type: type = str) -> Any:
                value = os.getenv(key)
                if value is None:
                    return default
                if cast_type is float:
                    try:
                        return float(value)
                    except (ValueError, TypeError):
                        return default
                elif cast_type is bool:
                    return value.lower() in ("true", "1", "yes", "on")
                return value

            # Load settings from environment variables
            settings = {
                "route": get_env("ROUTE", self._default_settings["route"]),
                "brightness": get_env("BRIGHTNESS", self._default_settings["brightness"], float),
                "power_switch": get_env("POWER_SWITCH", self._default_settings["power_switch"]),
                "bedtime_start": get_env("BEDTIME_START", self._default_settings["bedtime_start"]),
                "bedtime_end": get_env("BEDTIME_END", self._default_settings["bedtime_end"]),
                "display_mode": get_env("DISPLAY_MODE", self._default_settings["display_mode"]),
            }

            # Handle JSON color arrays
            color_keys = [
                "stopped_color",
                "incoming_color",
                "transit_color",
                "min_speed_color",
                "max_speed_color",
                "null_speed_color",
                "min_occupancy_color",
                "max_occupancy_color",
                "null_occupancy_color",
            ]

            for key in color_keys:
                env_value = os.getenv(key.upper())
                if env_value:
                    try:
                        settings[key] = json.loads(env_value)
                    except (json.JSONDecodeError, TypeError):
                        logger.warning(f"Invalid JSON for {key}, using default")
                        settings[key] = self._default_settings[key]
                else:
                    settings[key] = self._default_settings[key]

            # Handle API key specially - convert 'None' string to None value
            api_key = os.getenv("MBTA_API_KEY")
            settings["mbta_api_key"] = None if api_key in ["None", "none", "", None] else api_key

            # Handle debugger options - try JSON first, fall back to comma-separated
            debugger_str = os.getenv("DEBUGGER", "[]")
            try:
                settings["debugger"] = json.loads(debugger_str)
            except (json.JSONDecodeError, TypeError):
                settings["debugger"] = [
                    opt.strip() for opt in debugger_str.split(",") if opt.strip()
                ]

            # Handle show_debugger_options setting
            settings["show_debugger_options"] = get_env(
                "SHOW_DEBUGGER_OPTIONS", self._default_settings["show_debugger_options"], bool
            )

            # Handle save_error_data setting (for debugging problematic API responses)
            settings["save_error_data"] = get_env(
                "SAVE_ERROR_DATA", self._default_settings["save_error_data"], bool
            )

            # Validate settings
            settings = validate_settings(settings, self._default_settings)
            self.last_modified = os.path.getmtime(self.env_file)
            return settings

        except Exception as e:
            logger.error(f"Error loading settings: {e}")
            return self.get_default_settings()

    def _backup_env_file(self) -> None:
        """Create a .env.bak copy before overwriting settings.

        The display service runs as root and may leave a root-owned .env.bak
        from web UI saves. Skip backup when a non-root user cannot overwrite
        that file; align ownership when saving as root.
        """
        backup_file = f"{self.env_file}.bak"
        try:
            if os.path.exists(backup_file) and not os.access(backup_file, os.W_OK):
                if os.geteuid() != 0:
                    logger.debug(
                        "Skipping .env backup: %s is not writable by current user",
                        backup_file,
                    )
                    return
            with open(self.env_file) as src, open(backup_file, "w") as dst:
                dst.write(src.read())
            if os.path.exists(self.env_file):
                env_stat = os.stat(self.env_file)
                os.chmod(backup_file, env_stat.st_mode)
                try:
                    os.chown(backup_file, env_stat.st_uid, env_stat.st_gid)
                except OSError:
                    try:
                        os.chown(backup_file, -1, env_stat.st_gid)
                    except OSError as exc:
                        logger.debug("Could not copy .env backup group: %s", exc)
        except OSError as e:
            logger.warning(f"Failed to create .env backup: {e}")

    def _log_env_problem_once(self, message: str) -> None:
        """Log a settings-file problem on the first occurrence only."""
        if self._env_problem_logged:
            return
        logger.error(message)
        self._env_problem_logged = True

    def _atomic_write_env(self, text: str) -> None:
        """Replace .env via a temp file in the same directory.

        fsync then os.replace so a power cut cannot leave a truncated file.
        The original inode's mode and owner are copied onto the temp file
        when permitted, because replace would otherwise create a new inode
        owned by whoever is saving.
        """
        directory = os.path.dirname(os.path.abspath(self.env_file)) or "."
        saved_acl = None
        if os.path.exists(self.env_file) and hasattr(os, "getxattr"):
            try:
                saved_acl = os.getxattr(self.env_file, "system.posix_acl_access")
            except OSError:
                saved_acl = None
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".env.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            if os.path.exists(self.env_file):
                original = os.stat(self.env_file)
                try:
                    os.chmod(tmp_path, original.st_mode)
                except OSError as exc:
                    logger.debug("Could not copy .env mode: %s", exc)
                try:
                    os.chown(tmp_path, original.st_uid, original.st_gid)
                except OSError as exc:
                    logger.debug("Could not copy .env owner: %s", exc)
                    # The login user may not be allowed to restore the owner.
                    # Restoring the group keeps the web service able to write.
                    try:
                        os.chown(tmp_path, -1, original.st_gid)
                    except OSError as group_exc:
                        logger.debug("Could not copy .env group: %s", group_exc)
                if saved_acl is not None and hasattr(os, "setxattr"):
                    try:
                        os.setxattr(tmp_path, "system.posix_acl_access", saved_acl)
                    except OSError as exc:
                        logger.debug("Could not copy .env ACL: %s", exc)
            os.replace(tmp_path, self.env_file)
            tmp_path = None
        finally:
            if tmp_path is not None and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass

    def save_settings(
        self,
        settings: dict[str, Any],
        preserve_keys: list[str] | None = None,
    ) -> bool:
        """Save settings to .env file.

        Args:
            settings: Dictionary containing settings to save
            preserve_keys: Setting keys to keep from the existing .env instead of
                the incoming values. None uses DEFAULT_PRESERVE_KEYS (web behavior).

        Returns:
            bool: True if save successful, False otherwise
        """
        try:
            # Validate settings before saving
            settings_dict = validate_settings(settings, self._default_settings)

            if preserve_keys is None:
                preserve_keys = DEFAULT_PRESERVE_KEYS

            # Load current settings to preserve values for non-overwritable keys
            if preserve_keys and os.path.exists(self.env_file):
                current_settings = self.load_settings()
                for preserve_key in preserve_keys:
                    if preserve_key in current_settings:
                        settings_dict[preserve_key] = current_settings[preserve_key]

            # Create backup of existing .env file
            existing_text = ""
            if os.path.exists(self.env_file):
                self._backup_env_file()
                with open(self.env_file) as handle:
                    existing_text = handle.read()

            self._atomic_write_env(_render_env_text(existing_text, settings_dict))
            self.last_modified = os.path.getmtime(self.env_file)
            return True

        except Exception as e:
            logger.error(f"Error saving settings: {e}")
            return False

    def patch_settings(
        self,
        updates: dict[str, Any],
        *,
        preserve_route: bool = True,
    ) -> bool:
        """Merge updates into current settings, validate, and save to .env.

        Args:
            updates: Partial settings to apply
            preserve_route: If True, keep the existing route (CLI default for
                non-route commands). If False, allow route to change (CLI route).

        Returns:
            bool: True if save successful, False otherwise
        """
        current = self.load_settings()
        merged = {**current, **updates}
        preserve_keys = list(CLI_PRESERVE_KEYS)
        if preserve_route:
            preserve_keys = ["route"] + preserve_keys
        return self.save_settings(merged, preserve_keys=preserve_keys)

    def check_and_reload(self) -> dict[str, Any] | None:
        """Check if settings file has been modified and reload if needed.

        Returns None when nothing changed, the file is missing, or the read
        failed. Callers treat any dict as a real change, so a missing file
        must not look like new settings.

        Returns:
            Dictionary containing new settings if reload occurred, None otherwise
        """
        try:
            if not os.path.exists(self.env_file):
                self._log_env_problem_once(f"Settings file missing: {self.env_file}")
                return None

            current_mtime = os.path.getmtime(self.env_file)
            if self.last_modified is not None and current_mtime <= self.last_modified:
                return None

            # load_settings updates last_modified only when the read succeeds.
            # A failure leaves it unchanged, which would look like a change on
            # every later event if we returned the fallback defaults.
            previous_mtime = self.last_modified
            settings = self.load_settings()
            if self.last_modified == previous_mtime:
                self._log_env_problem_once(f"Could not load settings from {self.env_file}")
                try:
                    self.last_modified = os.path.getmtime(self.env_file)
                except OSError:
                    pass
                return None

            self._env_problem_logged = False
            return settings

        except OSError as e:
            self._log_env_problem_once(f"Error checking settings: {e}")
            return None

    def force_reload(self) -> dict[str, Any]:
        """Force reload settings from .env file, ignoring modification time checks.

        This is useful when you know the file has been updated but the modification
        time might not have changed (e.g., rapid successive saves).

        Returns:
            Dictionary containing current settings
        """
        self.last_modified = None
        return self.load_settings()
