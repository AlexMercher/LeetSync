from PySide6.QtWidgets import (
    QMainWindow, QWidget, QHBoxLayout, QVBoxLayout,
    QPushButton, QStackedWidget, QFrame
)
from PySide6.QtCore import Qt

from views.dashboard_view import DashboardView
from views.new_solution_view import NewSolutionView
from views.history_view import HistoryView
from views.statistics_view import StatisticsView
from views.settings_view import SettingsView

from core.settings_manager import SettingsManager
from core.workspace_manager import WorkspaceManager
from core.database_manager import DatabaseManager
from core.repository_manager import RepositoryManager
from core.solution_manager import SolutionManager
from core.metadata_manager import MetadataManager
from core.readme_manager import ReadmeManager
from core.template_manager import TemplateManager
from core.state_manager import StateManager
from core.health_manager import HealthManager
from core.repo_readme_manager import RepoReadmeManager

from ui.bootstrap import apply_saved_theme

class MainWindow(QMainWindow):
    """Main window for the LeetSync application."""
    
    def __init__(self) -> None:
        super().__init__()
        
        # Initialize Core Managers
        self.settings_manager    = SettingsManager()
        self.workspace_manager   = WorkspaceManager(self.settings_manager)
        self.database_manager    = DatabaseManager(self.workspace_manager)
        self.repository_manager  = RepositoryManager(self.workspace_manager, self.settings_manager)
        self.solution_manager    = SolutionManager(self.workspace_manager)
        self.metadata_manager    = MetadataManager()
        self.readme_manager      = ReadmeManager()
        self.template_manager    = TemplateManager()
        self.state_manager       = StateManager(self.workspace_manager)
        self.health_manager      = HealthManager(self.repository_manager, self.state_manager)
        self.repo_readme_manager = RepoReadmeManager()
        
        self.setWindowTitle("LeetSync")
        self.setMinimumSize(900, 600)
        
        # Central widget and main layout
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)
        
        # 1. Sidebar Setup
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(10, 20, 10, 20)
        sidebar_layout.setSpacing(10)
        sidebar.setFixedWidth(200)
        
        # 2. Stacked Widget Setup
        self.stacked_widget = QStackedWidget()
        self.stacked_widget.setObjectName("content_area")
        
        # Create pages
        self.dashboard_view = DashboardView(
            self.database_manager,
            self.repository_manager,
            self.settings_manager,
            self.health_manager,
        )
        self.new_solution_view = NewSolutionView(
            self.solution_manager,
            self.metadata_manager,
            self.readme_manager,
            self.template_manager,
            self.repository_manager,
            self.database_manager,
            self.state_manager,
            self.health_manager,
            self.repo_readme_manager,
            self.settings_manager,
        )

        self.history_view = HistoryView(self.database_manager)
        self.statistics_view = StatisticsView(self.database_manager)
        self.settings_view = SettingsView(self.settings_manager, self.workspace_manager)
        
        # Add pages to stacked widget
        self.stacked_widget.addWidget(self.dashboard_view)
        self.stacked_widget.addWidget(self.new_solution_view)
        self.stacked_widget.addWidget(self.history_view)
        self.stacked_widget.addWidget(self.statistics_view)
        self.stacked_widget.addWidget(self.settings_view)
        
        # 3. Create Navigation Buttons
        self.buttons = []
        nav_items = [
            ("Dashboard", 0),
            ("New Solution", 1),
            ("History", 2),
            ("Statistics", 3),
            ("Settings", 4)
        ]
        
        for name, index in nav_items:
            btn = QPushButton(name)
            btn.setObjectName("nav_button")
            btn.setCheckable(True)
            # Connect the button click to switch the page
            btn.clicked.connect(lambda checked, idx=index: self.switch_page(idx))
            sidebar_layout.addWidget(btn)
            self.buttons.append(btn)
            
        # Add a stretch at the bottom of the sidebar to push buttons up
        sidebar_layout.addStretch()
        
        # Add sidebar and content area to main layout
        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.stacked_widget)
        
        # Initialize workspace context and reload cache
        self.initialize_workspace_context()

        # Initialize default page
        self.switch_page(0)

        # Apply saved theme — MUST be last so QSS cascades to all children
        apply_saved_theme(self.settings_manager, self)

    def initialize_workspace_context(self) -> None:
        """
        Phase 17B Requirement:
        Single shared workspace initialization and context reload routine.

        Used by both application startup and workspace changes.
        """
        # 1. Invalidate manager caches
        if hasattr(self.workspace_manager, "clear_cache"):
            self.workspace_manager.clear_cache()
        if hasattr(self.repository_manager, "clear_cache"):
            self.repository_manager.clear_cache()

        # 2. Check repository health
        health_report = self.health_manager.check_repository_health()

        # 3. Reload state & rebuild SQLite cache if healthy
        if health_report.healthy or health_report.mode in ("online", "offline"):
            startup_state = self.state_manager.load_state()
            if startup_state:
                self.database_manager.rebuild_cache_from_state(startup_state)
            else:
                self.database_manager.clear_cache()
        else:
            self.database_manager.clear_cache()

        # 4. Refresh active views and UI elements
        if hasattr(self, "stacked_widget") and self.stacked_widget is not None:
            current_idx = self.stacked_widget.currentIndex()
            self.switch_page(current_idx)
        
    def switch_page(self, index: int) -> None:
        """Switch the stacked widget to the selected page and update button states."""
        self.stacked_widget.setCurrentIndex(index)

        # Explicitly refresh active view when user switches tabs
        widget = self.stacked_widget.widget(index)
        if hasattr(widget, "refresh"):
            widget.refresh()
        elif hasattr(widget, "refresh_ui"):
            widget.refresh_ui()
        
        # Update button active states
        for i, btn in enumerate(self.buttons):
            if i == index:
                btn.setChecked(True)
                btn.setProperty("active", True)
            else:
                btn.setChecked(False)
                btn.setProperty("active", False)
            # Force style re-evaluation
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            
    def closeEvent(self, event) -> None:
        """Propagate close to NewSolutionView for unsaved-changes guard."""
        if hasattr(self, 'new_solution_view'):
            if not self.new_solution_view.can_close():
                event.ignore()
                return
        super().closeEvent(event)
