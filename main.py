"""ProfileHub — менеджер профилей Google Chrome для macOS."""
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from app import config
from app.database import Database
from app.services.backup import create_backup, list_backups
from app.services.profiles import ProfileService
from app.ui.main_window import MainWindow
from app.ui.theme import stylesheet


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(config.APP_NAME)
    app.setApplicationDisplayName(config.APP_NAME)
    app.setFont(QFont(".AppleSystemUIFont", 13))
    icon = config.resource("icon.png")
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))

    settings = config.Settings()
    db = Database(config.DB_PATH)
    if settings["auto_backup"]:
        last = list_backups(config.BACKUP_DIR)
        if not last or time.time() - last[0].stat().st_mtime > 86400:
            create_backup(db.conn, config.BACKUP_DIR)

    svc = ProfileService(db, settings)
    app.setStyleSheet(stylesheet(settings["theme"]))
    win = MainWindow(svc)
    win.show()

    if settings["launch_favorites_on_start"]:
        favs = [p for p in db.profiles() if p.favorite and p.id not in win.running]
        for i, p in enumerate(favs):
            # первый запускает Chrome, остальные — когда он поднимется
            QTimer.singleShot(0 if i == 0 else 2500 + 400 * i, lambda p=p: win.launch(p))

    code = app.exec()
    db.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
