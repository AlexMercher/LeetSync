"""ui/__init__.py – exposes theme singleton and component factories."""
from ui.theme import theme
from ui import components

__all__ = ["theme", "components"]
