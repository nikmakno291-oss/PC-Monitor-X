"""Дополнительные системные инструменты Windows для PC Monitor X."""
import os
import re
import subprocess
import sys
from pathlib import Path

import psutil
from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QTableWidget, QTableWidgetItem, QMessageBox, QHeaderView, QTabWidget,
    QLineEdit
)


PROTECTED_NAMES = {
    "system", "registry", "smss.exe", "csrss.exe", "wininit.exe",
    "services.exe", "lsass.exe", "winlogon.exe", "svchost.exe",
    "fontdrvhost.exe", "dwm.exe", "ntoskrnl.exe", "explorer.exe"
}
WINDOWS_ROOT = os.environ.get("WINDIR", r"C:\Windows").casefold()


def process_snapshot():
    rows = []
    current_user = os.environ.get("USERNAME", "").casefold()
    for proc in psutil.process_iter(["pid", "name", "username", "memory_info", "exe"]):
        try:
            info = proc.info
            name = info.get("name") or "—"
            username = (info.get("username") or "").casefold()
            memory = info.get("memory_info")
            # CPU percent is sampled without blocking; it becomes meaningful on later refreshes.
            cpu = proc.cpu_percent(None)
            rows.append({
                "pid": int(info["pid"]), "name": name, "cpu": cpu,
                "memory": memory.rss if memory else 0,
                "username": username, "exe": info.get("exe") or ""
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, KeyError):
            continue
    return rows


def service_snapshot():
    if sys.platform != "win32":
        return []
    command = (
        "Get-CimInstance Win32_Service | "
        "Select-Object Name,DisplayName,State,StartMode | ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, timeout=35, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Не удалось получить список служб")
    import json
    data = json.loads(result.stdout or "[]")
    if isinstance(data, dict):
        data = [data]
    return data


def power_snapshot():
    if sys.platform != "win32":
        return {"active": "", "plans": []}
    result = subprocess.run(
        ["powercfg", "/list"], capture_output=True, text=True, timeout=15,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "powercfg завершился с ошибкой")
    plans = []
    active = ""
    for line in result.stdout.splitlines():
        match = re.search(r"([0-9a-fA-F-]{36}).*?\((.*?)\)", line)
        if match:
            item = {"guid": match.group(1), "name": match.group(2).strip()}
            plans.append(item)
            if "*" in line:
                active = item["guid"]
    return {"active": active, "plans": plans}


def driver_snapshot():
    if sys.platform != "win32":
        return []
    command = (
        "Get-CimInstance Win32_PnPSignedDriver | "
        "Select-Object DeviceName,Manufacturer,DriverVersion,DriverDate,InfName | "
        "ConvertTo-Json -Compress"
    )
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, timeout=45,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "Не удалось получить список драйверов")
    import json
    data = json.loads(result.stdout or "[]")
    return [data] if isinstance(data, dict) else data


class Worker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn, self.args = fn, args

    def run(self):
        try:
            self.completed.emit(self.fn(*self.args))
        except Exception as exc:
            self.failed.emit(str(exc))


def fmt_bytes(value):
    value = float(value or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if value < 1024 or unit == "ТБ":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} ТБ"


class SystemToolsPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.worker = None
        self.process_rows = []
        self.setStyleSheet("""
            QFrame#panel { background:#111c2e; border:1px solid #20314b; border-radius:13px; }
            QLabel#muted { color:#8da2bf; font-size:12px; }
            QPushButton { background:#193252; color:#eaf1ff; border:1px solid #2b4b70; border-radius:8px; padding:8px 12px; }
            QPushButton:hover { background:#23466f; }
            QTableWidget { background:#0d1524; color:#eaf1ff; gridline-color:#20314b; border:0; }
            QHeaderView::section { background:#16253a; color:#9eb1cc; padding:7px; border:0; }
            QTabWidget::pane { border:1px solid #20314b; background:#111c2e; }
            QTabBar::tab { background:#0d1524; color:#9eb1cc; padding:9px 15px; }
            QTabBar::tab:selected { background:#193252; color:white; }
            QLineEdit { background:#0d1524; color:#eaf1ff; border:1px solid #2b3d58; border-radius:7px; padding:8px; }
        """)
        root = QVBoxLayout(self)
        title = QLabel("Системные инструменты")
        title.setStyleSheet("color:#f1f6ff;font-size:26px;font-weight:750;")
        root.addWidget(title)
        desc = QLabel("Процессы, службы Windows, схемы питания и установленные драйверы.")
        desc.setObjectName("muted")
        root.addWidget(desc)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self._build_processes()
        self._build_services()
        self._build_power()
        self._build_drivers()
        self.status = QLabel("Готово. Выбери вкладку и нажми «Обновить».")
        self.status.setObjectName("muted")
        root.addWidget(self.status)

    def make_table(self, headers):
        table = QTableWidget(0, len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, len(headers)):
            table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        table.setAlternatingRowColors(True)
        return table

    def _build_processes(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        self.process_search = QLineEdit()
        self.process_search.setPlaceholderText("Поиск процесса или PID…")
        self.process_search.textChanged.connect(self.render_processes)
        refresh = QPushButton("Обновить процессы")
        refresh.clicked.connect(self.load_processes)
        terminate = QPushButton("Завершить выбранный")
        terminate.clicked.connect(self.terminate_selected)
        row.addWidget(self.process_search, 1)
        row.addWidget(refresh)
        row.addWidget(terminate)
        layout.addLayout(row)
        self.process_table = self.make_table(["Процесс", "PID", "CPU", "RAM", "Пользователь"])
        self.process_table.setSortingEnabled(True)
        layout.addWidget(self.process_table)
        note = QLabel("Завершение доступно только для обычных процессов текущего пользователя; системные процессы защищены.")
        note.setObjectName("muted")
        layout.addWidget(note)
        self.tabs.addTab(page, "Процессы")

    def _build_services(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        button = QPushButton("Обновить службы")
        button.clicked.connect(self.load_services)
        open_button = QPushButton("Открыть services.msc")
        open_button.clicked.connect(lambda: os.startfile("services.msc") if sys.platform == "win32" else None)
        row.addWidget(button)
        row.addWidget(open_button)
        row.addStretch()
        layout.addLayout(row)
        self.service_table = self.make_table(["Служба", "Системное имя", "Состояние", "Тип запуска"])
        layout.addWidget(self.service_table)
        note = QLabel("Список доступен только для просмотра. Отключение служб может нарушить работу Windows.")
        note.setObjectName("muted")
        layout.addWidget(note)
        self.tabs.addTab(page, "Службы")

    def _build_power(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        self.power_info = QLabel("Нажми «Показать схемы», чтобы получить список из Windows.")
        self.power_info.setObjectName("muted")
        layout.addWidget(self.power_info)
        row = QHBoxLayout()
        self.power_table = self.make_table(["Схема питания", "GUID", "Статус"])
        layout.addWidget(self.power_table)
        refresh = QPushButton("Показать схемы")
        refresh.clicked.connect(self.load_power)
        apply_button = QPushButton("Сделать выбранную активной")
        apply_button.clicked.connect(self.activate_power)
        row.addWidget(refresh)
        row.addWidget(apply_button)
        row.addStretch()
        layout.addLayout(row)
        self.tabs.addTab(page, "Электропитание")

    def _build_drivers(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        row = QHBoxLayout()
        refresh = QPushButton("Обновить список драйверов")
        refresh.clicked.connect(self.load_drivers)
        row.addWidget(refresh)
        row.addStretch()
        layout.addLayout(row)
        self.driver_table = self.make_table(["Устройство", "Производитель", "Версия", "Дата", "INF"])
        layout.addWidget(self.driver_table)
        note = QLabel("Информация для диагностики. Удаление и замена драйверов автоматически не выполняются.")
        note.setObjectName("muted")
        layout.addWidget(note)
        self.tabs.addTab(page, "Драйверы")

    def run_worker(self, fn, callback, label, *args):
        if self.worker is not None and self.worker.isRunning():
            self.status.setText("Подожди завершения текущей операции…")
            return
        self.status.setText(label)
        self.worker = Worker(fn, *args, parent=self)
        self.worker.completed.connect(callback)
        self.worker.failed.connect(lambda error: self.status.setText("Ошибка: " + error))
        self.worker.start()

    def load_processes(self):
        self.run_worker(process_snapshot, self.processes_loaded, "Получаю список процессов…")

    def processes_loaded(self, rows):
        self.process_rows = rows
        self.render_processes()
        self.status.setText(f"Найдено процессов: {len(rows)}")

    def render_processes(self):
        if not hasattr(self, "process_table"):
            return
        query = self.process_search.text().casefold()
        rows = [p for p in self.process_rows if query in p["name"].casefold() or query in str(p["pid"])]
        self.process_table.setSortingEnabled(False)
        self.process_table.setRowCount(len(rows))
        for i, p in enumerate(rows):
            values = [p["name"], str(p["pid"]), f'{p["cpu"]:.1f}%', fmt_bytes(p["memory"]), p["username"] or "—"]
            for col, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col == 1:
                    item.setData(Qt.ItemDataRole.UserRole, p["pid"])
                self.process_table.setItem(i, col, item)
        self.process_table.setSortingEnabled(True)

    def terminate_selected(self):
        row = self.process_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Процессы", "Сначала выбери процесс в таблице.")
            return
        pid_item = self.process_table.item(row, 1)
        name_item = self.process_table.item(row, 0)
        try:
            pid = int(pid_item.text())
            proc = psutil.Process(pid)
            name = proc.name()
            username = (proc.username() or "").casefold()
            exe = (proc.exe() or "").casefold()
            current_user = os.environ.get("USERNAME", "").casefold()
            if pid in (0, 4, os.getpid()) or name.casefold() in PROTECTED_NAMES:
                raise PermissionError("Этот процесс защищён от завершения.")
            if username and current_user and current_user not in username:
                raise PermissionError("Можно завершать только процессы текущего пользователя.")
            if exe.startswith(WINDOWS_ROOT + os.sep.casefold()):
                raise PermissionError("Процессы из каталога Windows защищены.")
            answer = QMessageBox.question(
                self, "Подтверждение",
                f"Завершить процесс «{name}» (PID {pid})? Несохранённые данные приложения могут быть потеряны.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
            proc.terminate()
            self.status.setText(f"Отправлен запрос на завершение: {name} (PID {pid}).")
            self.load_processes()
        except (psutil.Error, ValueError, PermissionError) as exc:
            QMessageBox.warning(self, "Не удалось завершить процесс", str(exc))

    def load_services(self):
        self.run_worker(service_snapshot, self.services_loaded, "Читаю службы Windows…")

    def services_loaded(self, rows):
        self.service_table.setRowCount(len(rows))
        for i, item in enumerate(rows):
            values = [item.get("DisplayName") or "—", item.get("Name") or "—",
                      item.get("State") or "—", item.get("StartMode") or "—"]
            for col, value in enumerate(values):
                self.service_table.setItem(i, col, QTableWidgetItem(str(value)))
        self.status.setText(f"Служб Windows: {len(rows)}")

    def load_power(self):
        self.run_worker(power_snapshot, self.power_loaded, "Читаю схемы электропитания…")

    def power_loaded(self, data):
        self.power_data = data
        self.power_table.setRowCount(len(data["plans"]))
        for i, plan in enumerate(data["plans"]):
            active = plan["guid"].casefold() == data["active"].casefold()
            values = [plan["name"], plan["guid"], "Активна" if active else ""]
            for col, value in enumerate(values):
                self.power_table.setItem(i, col, QTableWidgetItem(value))
        self.power_info.setText("Активная схема: " + (data["active"] or "не определена"))
        self.status.setText(f"Найдено схем питания: {len(data['plans'])}")

    def activate_power(self):
        row = self.power_table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Электропитание", "Выбери схему в таблице.")
            return
        guid = self.power_table.item(row, 1).text()
        name = self.power_table.item(row, 0).text()
        answer = QMessageBox.question(
            self, "Подтверждение",
            f"Переключить Windows на схему «{name}»?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.run_worker(self.set_power_plan, self.power_changed, "Переключаю схему питания…", guid)

    @staticmethod
    def set_power_plan(guid):
        result = subprocess.run(
            ["powercfg", "/setactive", guid], capture_output=True, text=True, timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "Windows не смогла переключить схему")
        return guid

    def power_changed(self, guid):
        self.status.setText("Схема питания изменена.")
        self.load_power()

    def load_drivers(self):
        self.run_worker(driver_snapshot, self.drivers_loaded, "Собираю сведения о драйверах…")

    def drivers_loaded(self, rows):
        self.driver_table.setRowCount(len(rows))
        for i, item in enumerate(rows):
            values = [item.get("DeviceName") or "—", item.get("Manufacturer") or "—",
                      item.get("DriverVersion") or "—", item.get("DriverDate") or "—",
                      item.get("InfName") or "—"]
            for col, value in enumerate(values):
                self.driver_table.setItem(i, col, QTableWidgetItem(str(value)))
        self.status.setText(f"Записей о драйверах: {len(rows)}")
