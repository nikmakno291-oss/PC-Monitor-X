
import sys
import psutil
import platform
from datetime import datetime

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout,
    QHBoxLayout, QLabel, QFrame, QProgressBar,
    QPushButton, QStackedWidget
)


STYLE = """
QMainWindow, QWidget {
    background-color: #080d18;
    color: #e8efff;
    font-family: Segoe UI;
}
QFrame#card {
    background-color: #111a2b;
    border: 1px solid #202e46;
    border-radius: 14px;
}
QLabel#title {
    font-size: 25px;
    font-weight: bold;
}
QLabel#value {
    font-size: 30px;
    font-weight: bold;
    color: #42a5ff;
}
QLabel#muted {
    color: #8293ad;
    font-size: 12px;
}
QPushButton {
    background-color: #111a2b;
    color: #dce8ff;
    border: none;
    border-radius: 9px;
    padding: 12px;
    text-align: left;
}
QPushButton:hover {
    background-color: #1c3150;
}
QProgressBar {
    background-color: #202b40;
    border: none;
    border-radius: 5px;
    height: 9px;
    text-align: center;
}
QProgressBar::chunk {
    background-color: #328cff;
    border-radius: 5px;
}
"""


class MonitorCard(QFrame):
    def __init__(self, title, description=""):
        super().__init__()
        self.setObjectName("card")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)

        self.title = QLabel(title)
        self.title.setStyleSheet("font-size:15px;font-weight:bold;")

        self.value = QLabel("--")
        self.value.setObjectName("value")

        self.description = QLabel(description)
        self.description.setObjectName("muted")

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)

        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.description)
        layout.addWidget(self.progress)

    def update_value(self, value, description, percentage):
        self.value.setText(value)
        self.description.setText(description)
        self.progress.setValue(max(0, min(100, int(percentage))))


class PCMonitor(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("PC Monitor X")
        self.resize(1100, 720)
        self.setMinimumSize(850, 600)

        root = QWidget()
        self.setCentralWidget(root)

        main_layout = QHBoxLayout(root)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(14)

        sidebar = QFrame()
        sidebar.setObjectName("card")
        sidebar.setFixedWidth(205)

        side_layout = QVBoxLayout(sidebar)

        logo = QLabel("PC MONITOR X")
        logo.setStyleSheet(
            "font-size:19px;font-weight:900;color:#42a5ff;"
        )
        side_layout.addWidget(logo)

        side_layout.addSpacing(25)

        self.pages = QStackedWidget()

        self.dashboard = self.create_dashboard()
        self.system_page = self.create_system_page()

        self.pages.addWidget(self.dashboard)
        self.pages.addWidget(self.system_page)

        btn_dashboard = QPushButton("▦   Обзор")
        btn_system = QPushButton("⚙   Система")

        btn_dashboard.clicked.connect(
            lambda: self.pages.setCurrentIndex(0)
        )
        btn_system.clicked.connect(
            lambda: self.pages.setCurrentIndex(1)
        )

        side_layout.addWidget(btn_dashboard)
        side_layout.addWidget(btn_system)
        side_layout.addStretch()

        version = QLabel("VERSION 1.0.0\nBUILD 001")
        version.setObjectName("muted")
        side_layout.addWidget(version)

        main_layout.addWidget(sidebar)
        main_layout.addWidget(self.pages, 1)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1000)

        self.refresh()

    def create_dashboard(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(16)

        heading = QHBoxLayout()

        title = QLabel("Обзор системы")
        title.setObjectName("title")

        self.clock = QLabel()
        self.clock.setObjectName("muted")

        heading.addWidget(title)
        heading.addStretch()
        heading.addWidget(self.clock)

        layout.addLayout(heading)

        subtitle = QLabel("Мониторинг производительности в реальном времени")
        subtitle.setObjectName("muted")
        layout.addWidget(subtitle)

        grid = QHBoxLayout()

        self.cpu = MonitorCard("CPU", "Процессор")
        self.ram = MonitorCard("RAM", "Оперативная память")
        self.disk = MonitorCard("DISK", "Основной накопитель")

        grid.addWidget(self.cpu)
        grid.addWidget(self.ram)
        grid.addWidget(self.disk)

        layout.addLayout(grid)

        network_card = QFrame()
        network_card.setObjectName("card")
        network_layout = QVBoxLayout(network_card)

        network_title = QLabel("СЕТЕВАЯ АКТИВНОСТЬ")
        network_title.setStyleSheet("font-weight:bold;")

        self.network = QLabel("Получение данных...")
        self.network.setStyleSheet(
            "font-size:20px;color:#42a5ff;font-weight:bold;"
        )

        network_layout.addWidget(network_title)
        network_layout.addWidget(self.network)

        layout.addWidget(network_card)

        info = QFrame()
        info.setObjectName("card")
        info_layout = QVBoxLayout(info)

        info_layout.addWidget(QLabel("ИНФОРМАЦИЯ О КОМПЬЮТЕРЕ"))

        self.pc_info = QLabel()
        self.pc_info.setObjectName("muted")
        info_layout.addWidget(self.pc_info)

        layout.addWidget(info)
        layout.addStretch()

        return page

    def create_system_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)

        title = QLabel("Информация о системе")
        title.setObjectName("title")
        layout.addWidget(title)

        self.system_info = QLabel()
        self.system_info.setWordWrap(True)
        self.system_info.setStyleSheet(
            "font-size:15px;color:#a9bddb;"
        )

        layout.addWidget(self.system_info)
        layout.addStretch()

        return page

    def refresh(self):
        cpu = psutil.cpu_percent(interval=None)

        memory = psutil.virtual_memory()
        disk = psutil.disk_usage("C:\\")

        self.cpu.update_value(
            f"{cpu:.1f}%",
            "Загрузка процессора",
            cpu
        )

        self.ram.update_value(
            f"{memory.percent:.1f}%",
            f"{memory.used / 1024**3:.1f} ГБ из "
            f"{memory.total / 1024**3:.1f} ГБ",
            memory.percent
        )

        self.disk.update_value(
            f"{disk.percent:.1f}%",
            f"Свободно {disk.free / 1024**3:.1f} ГБ",
            disk.percent
        )

        net = psutil.net_io_counters()

        self.network.setText(
            f"Получено: {net.bytes_recv / 1024**2:.1f} MB"
            f"     Отправлено: {net.bytes_sent / 1024**2:.1f} MB"
        )

        self.clock.setText(datetime.now().strftime("%H:%M:%S"))

        self.pc_info.setText(
            f"ОС: {platform.system()} {platform.release()}\n"
            f"Процессор: {platform.processor()}\n"
            f"Архитектура: {platform.machine()}"
        )

        self.system_info.setText(
            f"Операционная система: {platform.platform()}\n\n"
            f"Процессор: {platform.processor()}\n\n"
            f"Архитектура: {platform.machine()}\n\n"
            f"Количество логических ядер: {psutil.cpu_count()}\n\n"
            f"Оперативная память: {memory.total / 1024**3:.2f} ГБ\n\n"
            f"Загрузка CPU: {cpu:.1f}%"
        )


if __name__ == "__main__":
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)

    window = PCMonitor()
    window.show()

    sys.exit(app.exec())
