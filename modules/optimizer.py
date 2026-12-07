"""Safe Windows maintenance tools for PC Monitor X."""
import os
import sys
import time
import winreg
from pathlib import Path

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QTableWidget, QTableWidgetItem, QMessageBox, QHeaderView, QScrollArea
)


def fmt_size(value):
    value = float(value)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if value < 1024 or unit == "ТБ":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} ТБ"


def installed_apps():
    if sys.platform != "win32":
        return []
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    found = {}
    for root, path in roots:
        try:
            with winreg.OpenKey(root, path) as key:
                count = winreg.QueryInfoKey(key)[0]
                for index in range(count):
                    try:
                        sub_name = winreg.EnumKey(key, index)
                        with winreg.OpenKey(key, sub_name) as sub:
                            def read(name, default=""):
                                try:
                                    return winreg.QueryValueEx(sub, name)[0]
                                except OSError:
                                    return default
                            name = str(read("DisplayName")).strip()
                            if not name:
                                continue
                            system_component = int(read("SystemComponent", 0) or 0)
                            if system_component:
                                continue
                            size_kb = int(read("EstimatedSize", 0) or 0)
                            publisher = str(read("Publisher")).strip()
                            key_id = (name.casefold(), publisher.casefold())
                            found[key_id] = {
                                "name": name,
                                "publisher": publisher or "—",
                                "size": size_kb * 1024 if size_kb > 0 else 0,
                            }
                    except (OSError, ValueError, TypeError):
                        continue
        except OSError:
            continue
    return sorted(found.values(), key=lambda item: item["size"], reverse=True)


class Task(QThread):
    finished_data = Signal(object)
    failed = Signal(str)

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation

    def run(self):
        try:
            self.finished_data.emit(self.operation())
        except Exception as exc:
            self.failed.emit(str(exc))


def clean_user_temp():
    temp_value = os.environ.get("TEMP")
    if not temp_value:
        return {"deleted": 0, "bytes": 0, "skipped": 0}
    temp_path = Path(temp_value)
    if not temp_path.is_dir():
        return {"deleted": 0, "bytes": 0, "skipped": 0}
    cutoff = time.time() - 7 * 24 * 60 * 60
    deleted = total = skipped = 0
    for root, dirs, files in os.walk(temp_path, topdown=True, followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
        for filename in files:
            path = Path(root) / filename
            try:
                if path.is_symlink() or not path.is_file():
                    skipped += 1
                    continue
                stat = path.stat()
                if stat.st_mtime > cutoff:
                    continue
                size = stat.st_size
                path.unlink()
                deleted += 1
                total += size
            except (OSError, PermissionError):
                skipped += 1
    return {"deleted": deleted, "bytes": total, "skipped": skipped}


def find_large_files():
    home = Path.home()
    targets = [home / name for name in ("Downloads", "Desktop", "Documents")]
    results = []
    threshold = 500 * 1024 * 1024
    for base in targets:
        if not base.is_dir():
            continue
        for root, dirs, files in os.walk(base, topdown=True, followlinks=False):
            dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
            for filename in files:
                path = Path(root) / filename
                try:
                    if path.is_symlink() or not path.is_file():
                        continue
                    size = path.stat().st_size
                    if size >= threshold:
                        results.append((str(path), size))
                except OSError:
                    continue
    return sorted(results, key=lambda item: item[1], reverse=True)[:250]


class OptimizerPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.task = None
        self.setStyleSheet("""
            QFrame#panel { background:#111c2e; border:1px solid #20314b; border-radius:14px; }
            QLabel#heading { color:#eaf1ff; font-size:16px; font-weight:700; }
            QLabel#muted { color:#8da2bf; font-size:12px; }
            QPushButton { background:#193252; color:#eaf1ff; border:1px solid #2b4b70; border-radius:8px; padding:9px 13px; }
            QPushButton:hover { background:#23466f; }
            QTableWidget { background:#0d1524; color:#eaf1ff; gridline-color:#20314b; border:0; }
            QHeaderView::section { background:#16253a; color:#9eb1cc; padding:7px; border:0; }
        """)
        root = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        body = QVBoxLayout(content)
        body.setSpacing(12)
        scroll.setWidget(content)
        root.addWidget(scroll)
        title = QLabel("Оптимизация системы")
        title.setStyleSheet("color:#f1f6ff;font-size:26px;font-weight:750;")
        subtitle = QLabel("Безопасное обслуживание Windows: очистка, программы и крупные файлы.")
        subtitle.setObjectName("muted")
        body.addWidget(title)
        body.addWidget(subtitle)

        cleanup = QFrame()
        cleanup.setObjectName("panel")
        cl = QVBoxLayout(cleanup)
        cl.addWidget(self.heading("Очистка временных файлов"))
        cl.addWidget(QLabel("Удаляет только файлы из TEMP пользователя старше 7 дней. Занятые файлы пропускаются."))
        self.clean_button = QPushButton("Очистить временные файлы")
        self.clean_button.clicked.connect(self.start_cleanup)
        cl.addWidget(self.clean_button)
        body.addWidget(cleanup)

        apps = QFrame()
        apps.setObjectName("panel")
        al = QVBoxLayout(apps)
        al.addWidget(self.heading("Установленные программы"))
        al.addWidget(QLabel("Размер берётся из данных Windows и может быть указан не для всех программ."))
        row = QHBoxLayout()
        self.apps_button = QPushButton("Найти программы")
        self.apps_button.clicked.connect(self.load_apps)
        self.uninstall_button = QPushButton("Открыть удаление программ Windows")
        self.uninstall_button.clicked.connect(self.open_uninstaller)
        row.addWidget(self.apps_button)
        row.addWidget(self.uninstall_button)
        al.addLayout(row)
        self.apps_table = QTableWidget(0, 3)
        self.apps_table.setHorizontalHeaderLabels(["Программа", "Издатель", "Размер (оценка)"])
        self.apps_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.apps_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.apps_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.apps_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.apps_table.setSortingEnabled(True)
        self.apps_table.setMaximumHeight(230)
        al.addWidget(self.apps_table)
        body.addWidget(apps)

        large = QFrame()
        large.setObjectName("panel")
        ll = QVBoxLayout(large)
        ll.addWidget(self.heading("Крупные файлы"))
        ll.addWidget(QLabel("Ищет файлы от 500 МБ только в Загрузках, на Рабочем столе и в Документах."))
        self.large_button = QPushButton("Найти крупные файлы")
        self.large_button.clicked.connect(self.scan_large)
        ll.addWidget(self.large_button)
        self.large_table = QTableWidget(0, 2)
        self.large_table.setHorizontalHeaderLabels(["Путь к файлу", "Размер"])
        self.large_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.large_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.large_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.large_table.setMaximumHeight(190)
        ll.addWidget(self.large_table)
        body.addWidget(large)
        self.status = QLabel("Готово. Сначала можно проверить список программ и крупных файлов.")
        self.status.setObjectName("muted")
        body.addWidget(self.status)
        body.addStretch()

    def heading(self, text):
        label = QLabel(text)
        label.setObjectName("heading")
        return label

    def start_task(self, operation, callback, busy_text):
        if self.task is not None and self.task.isRunning():
            return
        self.set_busy(True)
        self.status.setText(busy_text)
        self.task = Task(operation, self)
        self.task.finished_data.connect(callback)
        self.task.failed.connect(self.task_failed)
        self.task.finished.connect(lambda: self.set_busy(False))
        self.task.start()

    def set_busy(self, busy):
        self.clean_button.setEnabled(not busy)
        self.apps_button.setEnabled(not busy)
        self.large_button.setEnabled(not busy)

    def start_cleanup(self):
        answer = QMessageBox.question(
            self, "Подтверждение очистки",
            "Удалить файлы из пользовательской временной папки, если они старше 7 дней? Личные документы и папки загрузок не затрагиваются.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.start_task(clean_user_temp, self.cleanup_done, "Очищаю пользовательские временные файлы…")

    def cleanup_done(self, result):
        self.status.setText(
            f"Очистка завершена: удалено {result['deleted']} файлов, освобождено {fmt_size(result['bytes'])}; пропущено {result['skipped']}."
        )

    def load_apps(self):
        self.start_task(installed_apps, self.apps_loaded, "Собираю список установленных программ…")

    def apps_loaded(self, apps):
        self.apps_table.setSortingEnabled(False)
        self.apps_table.setRowCount(len(apps))
        for row, app in enumerate(apps):
            self.apps_table.setItem(row, 0, QTableWidgetItem(app["name"]))
            self.apps_table.setItem(row, 1, QTableWidgetItem(app["publisher"]))
            size = QTableWidgetItem(fmt_size(app["size"]) if app["size"] else "Не указан")
            size.setData(Qt.ItemDataRole.UserRole, app["size"])
            self.apps_table.setItem(row, 2, size)
        self.apps_table.setSortingEnabled(True)
        self.status.setText(f"Найдено программ: {len(apps)}. Для удаления используйте штатный деинсталлятор Windows.")

    def open_uninstaller(self):
        if sys.platform == "win32":
            os.startfile("appwiz.cpl")
        else:
            QMessageBox.information(self, "Недоступно", "Удаление программ доступно только в Windows.")

    def scan_large(self):
        self.start_task(find_large_files, self.large_loaded, "Ищу крупные файлы в пользовательских папках…")

    def large_loaded(self, files):
        self.large_table.setRowCount(len(files))
        for row, (path, size) in enumerate(files):
            self.large_table.setItem(row, 0, QTableWidgetItem(path))
            self.large_table.setItem(row, 1, QTableWidgetItem(fmt_size(size)))
        self.status.setText(f"Найдено крупных файлов: {len(files)}. Проверьте каждый файл перед ручным удалением.")

    def task_failed(self, error):
        self.status.setText(f"Операция не выполнена: {error}")
