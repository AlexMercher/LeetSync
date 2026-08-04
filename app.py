import sys
from PySide6.QtWidgets import QApplication
from main import MainWindow

def main() -> None:
    """Launch the LeetSync application."""
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
