import json
import logging
from pathlib import Path
from typing import Any, Dict

class SettingsManager:
    """Manages application settings, providing a single source of truth."""
    
    def __init__(self) -> None:
        self.config_dir = Path("config")
        self.settings_file = self.config_dir / "settings.json"
        self._settings: Dict[str, Any] = {}
        self.load_settings()

    def _get_default_settings(self) -> Dict[str, Any]:
        """Returns the default settings structure."""
        return {
            "workspace": {
                "root": "",
                "repository_path": "",
                "remote_url": "",
                "branch": "main"
            },
            "git": {
                "auto_commit": True,
                "auto_push": True
            },
            "ui": {
                "theme": "dark",
                "font_size": "medium"
            },
            "leetcode": {
                "default_language": "C++"
            }
        }
        
    def load_settings(self) -> None:
        """Loads settings from JSON or creates default if missing."""
        if not self.settings_file.exists():
            self._settings = self._get_default_settings()
            self.save_settings()
            return
            
        try:
            with open(self.settings_file, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                self._settings = self._merge_defaults(self._get_default_settings(), loaded)
        except (json.JSONDecodeError, OSError) as e:
            logging.error(f"Failed to load settings: {e}. Using defaults.")
            self._settings = self._get_default_settings()

    def _merge_defaults(self, defaults: Dict[str, Any], loaded: Dict[str, Any]) -> Dict[str, Any]:
        """Recursively merge loaded settings over defaults."""
        merged = defaults.copy()
        for key, value in loaded.items():
            if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
                merged[key] = self._merge_defaults(merged[key], value)
            else:
                merged[key] = value
        return merged

    def save_settings(self) -> None:
        """Writes current in-memory settings to JSON file."""
        self.config_dir.mkdir(parents=True, exist_ok=True)
        try:
            with open(self.settings_file, "w", encoding="utf-8") as f:
                json.dump(self._settings, f, indent=4)
        except OSError as e:
            logging.error(f"Failed to save settings: {e}")

    def get(self, section: str, key: str) -> Any:
        """Gets a setting value from a specific section."""
        return self._settings.get(section, {}).get(key)
        
    def set(self, section: str, key: str, value: Any) -> None:
        """Sets a setting value in a specific section."""
        if section not in self._settings:
            self._settings[section] = {}
        self._settings[section][key] = value

    def get_all(self) -> Dict[str, Any]:
        """Returns a copy of all settings."""
        import copy
        return copy.deepcopy(self._settings)

    def reset_to_defaults(self) -> None:
        """Resets in-memory settings to defaults (does not save to disk)."""
        self._settings = self._get_default_settings()
