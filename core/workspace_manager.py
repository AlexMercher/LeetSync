import logging
from pathlib import Path
from typing import Optional

from core.settings_manager import SettingsManager

class WorkspaceManager:
    """Manages the dedicated LeetSync workspace directory and its structure."""
    
    def __init__(self, settings_manager: SettingsManager) -> None:
        self.settings_manager = settings_manager
        self.workspace_root: Optional[Path] = None
        self.load_workspace()
        
    def load_workspace(self) -> None:
        """Loads and validates the workspace root from settings."""
        root_str = self.settings_manager.get("workspace", "root")
        if root_str:
            self.workspace_root = Path(root_str).resolve()
            if self.workspace_root.exists():
                self._ensure_structure()
        else:
            self.workspace_root = None

    def clear_cache(self) -> None:
        """Invalidates cached workspace path references and reloads from settings."""
        self.load_workspace()
            
    def _check_nested_git(self, path: Path) -> None:
        """Checks if the workspace is being initialized inside an existing Git repository."""
        current = path.resolve()
        for parent in [current] + list(current.parents):
            if (parent / ".git").exists() and (parent / ".git").is_dir():
                logging.warning(f"Workspace '{path}' is nested inside an existing Git repository at '{parent}'.")
                break
                
    def initialize_workspace(self, root_path: str) -> bool:
        """Creates a new workspace at the given path or reuses an existing one."""
        path = Path(root_path).resolve()
        try:
            self._check_nested_git(path)
            
            path.mkdir(parents=True, exist_ok=True)
            self.workspace_root = path
            self.settings_manager.set("workspace", "root", str(path))
            
            repo_path = path / "repository"
            self.settings_manager.set("workspace", "repository_path", str(repo_path))
            self.settings_manager.save_settings()
            
            self._ensure_structure()
            return True
        except OSError as e:
            logging.error(f"Error initializing workspace: {e}")
            return False
            
    def _ensure_structure(self) -> None:
        """Ensures all necessary subdirectories exist within the workspace."""
        if not self.workspace_root:
            return
            
        directories = ["config", "database", "logs", "cache", "temp", "repository"]
        for d in directories:
            try:
                # Use resolve() explicitly to prevent traversal tricks if d was manipulated
                dir_path = (self.workspace_root / d).resolve()
                if not dir_path.is_relative_to(self.workspace_root):
                    logging.error(f"Path traversal detected in workspace structure: {d}")
                    continue
                dir_path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                logging.error(f"Error creating workspace directory {d}: {e}")
                
    def get_workspace_root(self) -> Optional[Path]:
        return self.workspace_root
        
    def get_safe_path(self, sub_path: str) -> Optional[Path]:
        """
        Securely resolves a sub-path within the workspace.
        Mathematically prevents path traversal (e.g. '../', symlink escapes).
        """
        if not self.workspace_root:
            return None
        
        # Build path and fully resolve it to its absolute real path
        target_path = (self.workspace_root / sub_path).resolve()
        
        # Ensure the final resolved path is strictly inside the workspace root
        if not target_path.is_relative_to(self.workspace_root):
            logging.error(f"Path traversal attempt blocked: {sub_path}")
            return None
            
        return target_path
        
    def get_database_path(self) -> Optional[Path]:
        return self.get_safe_path("database/leetsync.db")
        
    def get_repository_path(self) -> Optional[Path]:
        return self.get_safe_path("repository")
        
    def is_valid(self) -> bool:
        """Checks if the workspace is currently valid and accessible."""
        if not self.workspace_root:
            return False
        return self.workspace_root.exists() and self.workspace_root.is_dir()
