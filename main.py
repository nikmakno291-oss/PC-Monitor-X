import sys
from datetime import datetime

import psutil
from PySide6.QtCore import Qt, QTimer, QPointF, QSize, QPropertyAnimation, QEasingCurve, QThread, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QMainWindow, QProgressBar, QPushButton, QStackedWidget,
    QVBoxLayout, QWidget, QScrollArea
)

from modules.cpu import get_cpu_info
from modules.ram import get_ram_info
from modules.disks import get_disks_info
from modules.network import get_network_info
from modules.gpu import get_gpu_info
from modules.system import get_system_info
from database.history import initialize, save_metrics, get_recent_metrics
from modules.optimizer import OptimizerPage
from modules.system_tools import SystemToolsPage


APP_STYLE = """
* { font-family: "Segoe UI"; }
QMainWindow, QWidget#root, QStackedWidget { background: #080d18; color: #eaf1ff; }
QFrame#sidebar { background: #0d1524; border: 1px solid #1b2a40; border-radius: 16px; }
QFrame#panel { background: #111c2e; border: 1px solid #20314b; border-radius: 15px; }
QLabel#brand { color: #55aaff; font-size: 19px; font-weight: 800; letter-spacing: 1px; }
QLabel#pageTitle { color: #f1f6ff; font-size: 26px; font-weight: 750; }
QLabel#muted { color: #8da2bf; font-size: 12px; }
QLabel#metricValue { color: #62b3ff; font-size: 29px; font-weight: 750; }
QLabel#section { color: #dce8fb; font-size: 14px; font-weight: 700; }
QPushButton#nav { background: transparent; color: #9eb1cc; border: 0; border-radius: 9px; padding: 11px 12px; text-align: left; font-size: 13px; }
QPushButton#nav:hover { background: #14243a; color: #ffffff; }
QPushButton#nav:checked { background: #193252; color: #ffffff; border-left: 3px solid #55aaff; }
QProgressBar { background: #202e43; border: 0; border-radius: 4px; height: 7px; }
QProgressBar::chunk { background: #389cff; border-radius: 4px; }
QScrollArea { border: 0; background: transparent; }
"""


def make_nav_icon(kind, color="#8faed3"):
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color), 1.8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if kind == "overview":
        painter.drawRoundedRect(3, 3, 8, 8, 2, 2)
        painter.drawRoundedRect(13, 3, 8, 8, 2, 2)
        painter.drawRoundedRect(3, 13, 8, 8, 2, 2)
        painter.drawRoundedRect(13, 13, 8, 8, 2, 2)
    elif kind == "disks":
        painter.drawRoundedRect(3, 4, 18, 6, 2, 2)
        painter.drawRoundedRect(3, 14, 18, 6, 2, 2)
        painter.drawEllipse(16, 6, 2, 2)
        painter.drawEllipse(16, 16, 2, 2)
    else:
        painter.drawEllipse(4, 4, 16, 16)
        painter.drawEllipse(9, 9, 6, 6)
        for angle in range(0, 360, 45):
            painter.save()
            painter.translate(12, 12)
            painter.rotate(angle)
            painter.drawLine(0, -9, 0, -11)
            painter.restore()
    painter.end()
    return QIcon(pixmap)


def fmt_bytes(value):
    value = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


class MiniChart(QWidget):
    def __init__(self, color="#48a5ff", parent=None):
        super().__init__(parent)
        self.values = []
        self.color = QColor(color)
        self.setMinimumHeight(54)

    def set_values(self, values):
        self.values = list(values)[-50:]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = self.rect().adjusted(3, 5, -3, -5)
        if len(self.values) < 2:
            painter.setPen(QPen(QColor("#30435f"), 1))
            painter.drawLine(rect.bottomLeft(), rect.bottomRight())
            return
        points = []
        low = min(0.0, min(self.values))
        high = max(100.0, max(self.values))
        span = max(high - low, 1.0)
        for index, value in enumerate(self.values):
            x = rect.left() + index * rect.width() / (len(self.values) - 1)
            y = rect.bottom() - ((value - low) / span) * rect.height()
            points.append(QPointF(x, y))
        painter.setPen(QPen(self.color, 2))
        for first, second in zip(points, points[1:]):
            painter.drawLine(first, second)


class MetricCard(QFrame):
    def __init__(self, title, accent="#48a5ff"):
        super().__init__()
        self.setObjectName("panel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(7)
        self.title = QLabel(title.upper())
        self.title.setObjectName("muted")
        self.value = QLabel("—")
        self.value.setObjectName("metricValue")
        self.detail = QLabel("Ожидание данных")
        self.detail.setObjectName("muted")
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setTextVisible(False)
        self.chart = MiniChart(accent)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.detail)
        layout.addWidget(self.progress)
        layout.addWidget(self.chart)

    def update_metric(self, value, detail, percent=None, history=None):
        self.value.setText(value)
        self.detail.setText(detail)
        if percent is not None:
            self.progress.setValue(max(0, min(100, int(percent))))
        self.chart.set_values(history or [])


class MetricsWorker(QThread):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, tick, cached_disks, cached_gpu, previous_io, previous_io_time, parent=None):
        super().__init__(parent)
        self.tick = tick
        self.cached_disks = cached_disks
        self.cached_gpu = cached_gpu
        self.previous_io = previous_io
        self.previous_io_time = previous_io_time

    def run(self):
        try:
            self.collect()\n        except Exception as error:
            self.failed.emit(str(error))
\n    def collect(self):
        cpu = get_cpu_info()
        ram = get_ram_info()
        network = get_network_info()
        disks = get_disks_info() if self.tick % 4 == 0 else self.cached_disks
        gpu = get_gpu_info() if self.tick % 12 == 0 else self.cached_gpu
        current_io = psutil.disk_io_counters()
        now = datetime.now()
        elapsed = max((now - self.previous_io_time).total_seconds(), 0.001)
        read_rate = write_rate = 0.0
        if current_io and self.previous_io:
            read_rate = max(0, current_io.read_bytes - self.previous_io.read_bytes) / elapsed
            write_rate = max(0, current_io.write_bytes - self.previous_io.write_bytes) / elapsed
        system_disk = next((d for d in disks if d["mountpoint"].upper().startswith("C:")), None)
        if system_disk is None and disks:
            system_disk = disks[0]
        disk_percent = float(system_disk["percent"]) if system_disk else 0.0
        if self.tick % 5 == 0:
            save_metrics(float(cpu["usage"]), float(ram["percent"]), disk_percent)
        self.completed.emit({
            "cpu": cpu, "ram": ram, "network": network, "disks": disks,
            "gpu": gpu, "current_io": current_io, "now": now,
            "read_rate": read_rate, "write_rate": write_rate,
            "disk_percent": disk_percent
        })


class PCMonitor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PC Monitor X")
        self.resize(1180, 780)
        self.setMinimumSize(900, 650)
        self.tick = 0
        self.cached_disks = []
        self.cached_gpu = {"name": "Определение…", "usage": None, "temperature": None, "memory_used": None, "memory_total": None}
        self.metrics_worker = None
        self.cached_system = get_system_info()
        self.cpu_history, self.ram_history, self.disk_history = [], [], []
        self.last_disk_info = []
        self.disk_widgets = {}
        self.previous_disk_io = psutil.disk_io_counters()
        self.previous_disk_io_time = datetime.now()
        initialize()

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(14, 14, 14, 14)
        outer.setSpacing(14)

        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(205)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 18, 14, 14)
        brand = QLabel("PC MONITOR X")
        brand.setObjectName("brand")
        side.addWidget(brand)
        side.addSpacing(22)
        self.nav_buttons = []
        side.addWidget(self.nav_button("Обзор", 0, "overview"))
        side.addWidget(self.nav_button("Диски", 1, "disks"))
        side.addWidget(self.nav_button("Система", 2, "system"))
        side.addWidget(self.nav_button("Оптимизация", 3, "optimizer"))
        side.addWidget(self.nav_button("Инструменты", 4, "tools"))
        self.nav_buttons[0].setChecked(True)
        side.addStretch()
        self.status_label = QLabel("●  СИСТЕМА АКТИВНА")
        self.status_label.setStyleSheet("color:#5bd6a0;font-size:11px;font-weight:700;")
        side.addWidget(self.status_label)
        version = QLabel("VERSION 1.6.0  •  BUILD 008")
        version.setObjectName("muted")
        side.addWidget(version)

        self.pages = QStackedWidget()
        self.pages.addWidget(self.create_overview())
        self.pages.addWidget(self.create_disks_page())
        self.pages.addWidget(self.create_system_page())
        self.pages.addWidget(OptimizerPage())
        self.pages.addWidget(SystemToolsPage())
        outer.addWidget(sidebar)
        outer.addWidget(self.pages, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(2500)
        self.refresh()

    def nav_button(self, text, index, icon_name):
        button = QPushButton(text)
        button.setObjectName("nav")
        button.setCheckable(True)
        button.setAutoExclusive(True)
        button.setIcon(make_nav_icon(icon_name))
        button.setIconSize(QSize(20, 20))
        button.setMinimumHeight(43)
        button.clicked.connect(lambda checked=False, i=index: self.change_page(i))
        self.nav_buttons.append(button)
        return button

    def change_page(self, index):
        if self.pages.currentIndex() == index:
            return
        self.pages.setCurrentIndex(index)
        if index == 1:
            self.refresh_disks(self.cached_disks)

    def page_header(self, title, subtitle):
        box = QVBoxLayout()
        heading = QHBoxLayout()
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        self.clock = QLabel("--:--:--")
        self.clock.setObjectName("muted")
        heading.addWidget(title_label)
        heading.addStretch()
        heading.addWidget(self.clock)
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("muted")
        box.addLayout(heading)
        box.addWidget(subtitle_label)
        return box

    def create_overview(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)
        layout.addLayout(self.page_header("Обзор системы", "Показатели компьютера обновляются автоматически"))
        grid = QGridLayout()
        grid.setSpacing(12)
        self.cpu_card = MetricCard("Процессор")
        self.ram_card = MetricCard("Оперативная память", "#65d6b0")
        self.disk_card = MetricCard("Системный диск", "#a88bff")
        grid.addWidget(self.cpu_card, 0, 0)
        grid.addWidget(self.ram_card, 0, 1)
        grid.addWidget(self.disk_card, 0, 2)
        layout.addLayout(grid)

        network = QFrame()
        network.setObjectName("panel")
        net_layout = QVBoxLayout(network)
        net_title = QLabel("СЕТЕВАЯ АКТИВНОСТЬ")
        net_title.setObjectName("section")
        self.network_value = QLabel("↓ 0 B/s       ↑ 0 B/s")
        self.network_value.setStyleSheet("font-size:22px;font-weight:700;color:#62b3ff;")
        self.network_total = QLabel("Всего получено: —    •    Всего отправлено: —")
        self.network_total.setObjectName("muted")
        net_layout.addWidget(net_title)
        net_layout.addWidget(self.network_value)
        net_layout.addWidget(self.network_total)
        layout.addWidget(network)

        hardware = QFrame()
        hardware.setObjectName("panel")
        hw_layout = QVBoxLayout(hardware)
        hw_title = QLabel("ОБОРУДОВАНИЕ")
        hw_title.setObjectName("section")
        self.gpu_label = QLabel("Видеокарта: определение…")
        self.gpu_label.setObjectName("muted")
        self.cpu_label = QLabel("Процессор: определение…")
        self.cpu_label.setObjectName("muted")
        self.cpu_temp_label = QLabel("Температура CPU (если датчик доступен): проверка…")
        self.cpu_temp_label.setObjectName("muted")
        self.gpu_metrics_label = QLabel("GPU: проверка датчиков…")
        self.gpu_metrics_label.setObjectName("muted")
        self.disk_io_label = QLabel("Диски: ожидание данных о чтении/записи…")
        self.disk_io_label.setObjectName("muted")
        hw_layout.addWidget(hw_title)
        hw_layout.addWidget(self.cpu_label)
        hw_layout.addWidget(self.cpu_temp_label)
        hw_layout.addWidget(self.gpu_label)
        hw_layout.addWidget(self.gpu_metrics_label)
        hw_layout.addWidget(self.disk_io_label)
        layout.addWidget(hardware)
        layout.addStretch()
        return page

    def create_disks_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(self.page_header("Накопители", "Разделы дисков, файловые системы и свободное место"))
        self.disks_content = QVBoxLayout()
        self.disks_content.setSpacing(10)
        layout.addLayout(self.disks_content)
        layout.addStretch()
        return page

    def create_system_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(self.page_header("Система", "Информация об операционной системе и оборудовании"))
        panel = QFrame()
        panel.setObjectName("panel")
        panel_layout = QVBoxLayout(panel)
        self.system_text = QLabel("Сбор информации…")
        self.system_text.setWordWrap(True)
        self.system_text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.system_text.setStyleSheet("font-size:14px;line-height:1.5;color:#c2d2e8;")
        panel_layout.addWidget(self.system_text)
        layout.addWidget(panel)
        layout.addStretch()
        return page

    def refresh_disks(self, disks):
        self.last_disk_info = disks
        keys = [disk["mountpoint"] for disk in disks]
        if set(keys) != set(self.disk_widgets):
            while self.disks_content.count():
                item = self.disks_content.takeAt(0)
                widget = item.widget()
                if widget:
                    widget.deleteLater()
            self.disk_widgets.clear()
            if not disks:
                label = QLabel("Подключённые диски не обнаружены.")
                label.setObjectName("muted")
                self.disks_content.addWidget(label)
                return
            for disk in disks:
                card = QFrame()
                card.setObjectName("panel")
                row = QVBoxLayout(card)
                title = QLabel()
                title.setObjectName("section")
                detail = QLabel()
                detail.setObjectName("muted")
                bar = QProgressBar()
                bar.setRange(0, 100)
                bar.setTextVisible(False)
                row.addWidget(title)
                row.addWidget(detail)
                row.addWidget(bar)
                self.disks_content.addWidget(card)
                self.disk_widgets[disk["mountpoint"]] = (title, detail, bar)
        for disk in disks:
            title, detail, bar = self.disk_widgets[disk["mountpoint"]]
            title.setText(f"{disk['device']}   •   {disk['mountpoint']}")
            detail.setText(
                f"{disk['fstype']}    •    Занято {fmt_bytes(disk['used'])} из {fmt_bytes(disk['total'])}"
                f"    •    Свободно {fmt_bytes(disk['free'])}"
            )
            bar.setValue(int(disk["percent"]))

    def refresh(self):
        if self.metrics_worker is not None and self.metrics_worker.isRunning():
            return
        self.metrics_worker = MetricsWorker(
            self.tick, self.cached_disks, self.cached_gpu,
            self.previous_disk_io, self.previous_disk_io_time, self
        )
        self.metrics_worker.completed.connect(self.apply_metrics)
        self.metrics_worker.failed.connect(self.metrics_failed)
        self.metrics_worker.finished.connect(self.metrics_worker_finished)
        self.metrics_worker.start()

    def metrics_failed(self, error):
        self.status_label.setText("●  ОШИБКА СБОРА ДАННЫХ")
        self.network_total.setText("Не удалось получить показатели: " + error)

    def metrics_worker_finished(self):
        self.metrics_worker = None

    def apply_metrics(self, data):
        try:
            cpu, ram = data["cpu"], data["ram"]
            network = data["network"]
            self.cached_disks, self.cached_gpu = data["disks"], data["gpu"]
            gpu, system = self.cached_gpu, self.cached_system
            system_disk = next((d for d in self.cached_disks if d["mountpoint"].upper().startswith("C:")), None)
            if system_disk is None and self.cached_disks:
                system_disk = self.cached_disks[0]
            cpu_value, ram_value = float(cpu["usage"]), float(ram["percent"])
            disk_percent = data["disk_percent"]
            self.cpu_history = (self.cpu_history + [cpu_value])[-50:]
            self.ram_history = (self.ram_history + [ram_value])[-50:]
            self.disk_history = (self.disk_history + [disk_percent])[-50:]
            self.cpu_card.update_metric(f"{cpu_value:.1f}%", f"{cpu['cores']} ядра • {cpu['threads']} потока", cpu_value, self.cpu_history)
            self.ram_card.update_metric(f"{ram_value:.1f}%", f"{fmt_bytes(ram['used'])} из {fmt_bytes(ram['total'])}", ram_value, self.ram_history)
            disk_detail = f"Свободно {fmt_bytes(system_disk['free'])}" if system_disk else "Диск не найден"
            self.disk_card.update_metric(f"{disk_percent:.1f}%", disk_detail, disk_percent, self.disk_history)
            self.network_value.setText(f"↓ {fmt_bytes(network['download'])}/s       ↑ {fmt_bytes(network['upload'])}/s")
            self.network_total.setText(f"Всего получено: {fmt_bytes(network['received_total'])}    •    Всего отправлено: {fmt_bytes(network['sent_total'])}")
            self.cpu_label.setText(f"Процессор: {system['processor']}")
            self.gpu_label.setText(f"Видеокарта: {gpu['name']}")
            cpu_temp = cpu.get("temperature")
            self.cpu_temp_label.setText(f"Температура CPU: {cpu_temp:.1f} °C" if cpu_temp is not None else "Температура CPU: датчик недоступен в этой системе")
            gpu_usage, gpu_temp = gpu.get("usage"), gpu.get("temperature")
            gpu_parts = [
                f"загрузка {gpu_usage:.1f}%" if gpu_usage is not None else "загрузка недоступна",
                f"температура {gpu_temp:.1f} °C" if gpu_temp is not None else "температура недоступна",
            ]
            if gpu.get("memory_used") is not None and gpu.get("memory_total") is not None:
                gpu_parts.append(f"память {gpu['memory_used']:.0f}/{gpu['memory_total']:.0f} MiB")
            self.gpu_metrics_label.setText("GPU: " + "  •  ".join(gpu_parts))
            self.disk_io_label.setText(f"Диски: чтение {fmt_bytes(data['read_rate'])}/s  •  запись {fmt_bytes(data['write_rate'])}/s")
            self.previous_disk_io, self.previous_disk_io_time = data["current_io"], data["now"]
            self.system_text.setText(
                f"Имя компьютера: {system['computer']}\n\n"
                f"Операционная система: {system['os']}\n\n"
                f"Процессор: {system['processor']}\n\n"
                f"Физические ядра: {system['cores']}\n\n"
                f"Логические потоки: {system['threads']}\n\n"
                f"Архитектура: {system['architecture']}\n\n"
                f"Видеокарта: {gpu['name']}\n\n"
                f"Оперативная память: {fmt_bytes(ram['total'])}"
            )
            self.clock.setText(datetime.now().strftime("%H:%M:%S"))
            if self.pages.currentIndex() == 1 and self.tick % 4 == 0:
                self.refresh_disks(self.cached_disks)
            self.tick += 1
        except Exception as error:
            self.status_label.setText("●  ОШИБКА ОБНОВЛЕНИЯ")
            self.network_total.setText(f"Не удалось обновить показатели: {error}")

if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(APP_STYLE)
    app.setFont(QFont("Segoe UI", 10))
    window = PCMonitor()
    window.show()
    sys.exit(app.exec())
