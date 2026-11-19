"""Main window for the Video Grabber & Downloader app."""

import os

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QPushButton,
    QComboBox, QCheckBox, QFileDialog, QTableWidget, QTableWidgetItem,
    QLabel, QTextEdit, QHeaderView, QMessageBox, QProgressBar
)

from gui.worker import DownloadWorker, QUALITY_PRESETS
from gui.links_dialog import LinksDialog

COL_TITLE, COL_STATUS, COL_PROGRESS, COL_SPEED, COL_ETA = range(5)

STATUS_PENDING = "Pending"
STATUS_RUNNING = "Downloading"
STATUS_DONE = "Done"
STATUS_ERROR = "Error"
STATUS_CANCELLED = "Cancelled"


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Video Grabber & Downloader")
        self.resize(900, 600)

        self.queue = []  # list of dicts: {url, row, status}
        self.active_worker = None
        self.active_row = None
        self.default_out_dir = os.path.join(os.path.expanduser("~"), "Downloads", "VideoDownloader")

        self._build_ui()

    # ---------- UI construction ----------

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        # URL input row
        url_row = QHBoxLayout()
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Paste a video/movie page URL here...")
        self.url_edit.returnPressed.connect(self.add_to_queue)
        add_btn = QPushButton("Add to Queue")
        add_btn.clicked.connect(self.add_to_queue)
        url_row.addWidget(self.url_edit)
        url_row.addWidget(add_btn)
        root.addLayout(url_row)

        # Options row
        opts_row = QHBoxLayout()
        opts_row.addWidget(QLabel("Quality:"))
        self.quality_combo = QComboBox()
        self.quality_combo.addItems(QUALITY_PRESETS.keys())
        opts_row.addWidget(self.quality_combo)

        self.playlist_check = QCheckBox("Whole playlist")
        opts_row.addWidget(self.playlist_check)

        self.subs_check = QCheckBox("Embed subtitles")
        opts_row.addWidget(self.subs_check)

        self.thumb_check = QCheckBox("Embed thumbnail")
        opts_row.addWidget(self.thumb_check)

        self.grab_only_check = QCheckBox("Link-grab only (no download)")
        opts_row.addWidget(self.grab_only_check)
        opts_row.addStretch()
        root.addLayout(opts_row)

        # Output folder row
        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Save to:"))
        self.out_dir_edit = QLineEdit(self.default_out_dir)
        out_row.addWidget(self.out_dir_edit)
        browse_btn = QPushButton("Browse...")
        browse_btn.clicked.connect(self.browse_folder)
        out_row.addWidget(browse_btn)
        root.addLayout(out_row)

        # Queue table
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["Title / URL", "Status", "Progress", "Speed", "ETA"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        root.addWidget(self.table)

        # Control buttons
        ctrl_row = QHBoxLayout()
        self.start_btn = QPushButton("Start Queue")
        self.start_btn.clicked.connect(self.start_queue)
        self.cancel_btn = QPushButton("Cancel Current")
        self.cancel_btn.clicked.connect(self.cancel_current)
        self.remove_btn = QPushButton("Remove Selected")
        self.remove_btn.clicked.connect(self.remove_selected)
        self.clear_btn = QPushButton("Clear Finished")
        self.clear_btn.clicked.connect(self.clear_finished)
        ctrl_row.addWidget(self.start_btn)
        ctrl_row.addWidget(self.cancel_btn)
        ctrl_row.addWidget(self.remove_btn)
        ctrl_row.addWidget(self.clear_btn)
        ctrl_row.addStretch()
        root.addLayout(ctrl_row)

        # Log console
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(120)
        root.addWidget(self.log_view)

    # ---------- Queue management ----------

    def add_to_queue(self):
        url = self.url_edit.text().strip()
        if not url:
            return
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, COL_TITLE, QTableWidgetItem(url))
        self.table.setItem(row, COL_STATUS, QTableWidgetItem(STATUS_PENDING))
        self.table.setItem(row, COL_PROGRESS, QTableWidgetItem("0%"))
        self.table.setItem(row, COL_SPEED, QTableWidgetItem(""))
        self.table.setItem(row, COL_ETA, QTableWidgetItem(""))
        self.queue.append({"url": url, "row": row, "status": STATUS_PENDING})
        self.url_edit.clear()

    def browse_folder(self):
        path = QFileDialog.getExistingDirectory(self, "Choose download folder", self.out_dir_edit.text())
        if path:
            self.out_dir_edit.setText(path)

    def remove_selected(self):
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            if self.active_worker is not None and row == self.active_row:
                continue  # don't remove a row that's actively downloading
            self.table.removeRow(row)
            self.queue = [q for q in self.queue if q["row"] != row]
        self._reindex_rows()

    def clear_finished(self):
        keep = []
        for row_data in self.queue:
            if row_data["status"] in (STATUS_DONE, STATUS_ERROR, STATUS_CANCELLED):
                continue
            keep.append(row_data)
        rows_to_remove = [q["row"] for q in self.queue if q not in keep]
        for row in sorted(rows_to_remove, reverse=True):
            self.table.removeRow(row)
        self.queue = keep
        self._reindex_rows()

    def _reindex_rows(self):
        for i, row_data in enumerate(self.queue):
            row_data["row"] = i

    # ---------- Download orchestration ----------

    def start_queue(self):
        if self.active_worker is not None:
            self._log("A download is already running.")
            return
        self._process_next()

    def _process_next(self):
        next_item = next((q for q in self.queue if q["status"] == STATUS_PENDING), None)
        if next_item is None:
            self._log("Queue complete.")
            return

        row = next_item["row"]
        self.active_row = row
        next_item["status"] = STATUS_RUNNING
        self.table.setItem(row, COL_STATUS, QTableWidgetItem(STATUS_RUNNING))

        out_dir = self.out_dir_edit.text().strip() or self.default_out_dir
        quality_label = self.quality_combo.currentText()
        grab_only = self.grab_only_check.isChecked()

        worker = DownloadWorker(
            url=next_item["url"],
            out_dir=out_dir,
            quality_label=quality_label,
            grab_links_only=grab_only,
            download_playlist=self.playlist_check.isChecked(),
            embed_subs=self.subs_check.isChecked(),
            embed_thumbnail=self.thumb_check.isChecked(),
        )
        worker.status.connect(self._log)
        worker.progress.connect(self._on_progress)
        worker.title_known.connect(self._on_title_known)
        worker.links_ready.connect(self._on_links_ready)
        worker.finished_ok.connect(self._on_finished_ok)
        worker.finished_err.connect(self._on_finished_err)
        self.active_worker = worker
        worker.start()

    def cancel_current(self):
        if self.active_worker is not None:
            self.active_worker.cancel()
            self._log("Cancelling current download...")

    def _on_progress(self, pct, speed, eta):
        if self.active_row is None:
            return
        self.table.setItem(self.active_row, COL_PROGRESS, QTableWidgetItem(f"{pct:.1f}%"))
        self.table.setItem(self.active_row, COL_SPEED, QTableWidgetItem(speed))
        self.table.setItem(self.active_row, COL_ETA, QTableWidgetItem(eta))

    def _on_title_known(self, title):
        if self.active_row is None:
            return
        self.table.setItem(self.active_row, COL_TITLE, QTableWidgetItem(title))

    def _on_links_ready(self, links):
        if not links:
            QMessageBox.information(self, "No links found", "No direct stream links could be extracted from this URL.")
            return
        dlg = LinksDialog(links, self)
        dlg.exec()

    def _finish_row(self, status_text):
        if self.active_row is not None:
            self.table.setItem(self.active_row, COL_STATUS, QTableWidgetItem(status_text))
            for q in self.queue:
                if q["row"] == self.active_row:
                    q["status"] = status_text
        self.active_worker = None
        self.active_row = None
        self._process_next()

    def _on_finished_ok(self, message):
        self._log(message)
        self._finish_row(STATUS_DONE)

    def _on_finished_err(self, message):
        if "Cancelled" in message:
            self._log("Download cancelled.")
            self._finish_row(STATUS_CANCELLED)
        else:
            self._log(f"Error: {message}")
            self._finish_row(STATUS_ERROR)

    def _log(self, message):
        self.log_view.append(message)

    # ---------- Window lifecycle ----------

    def closeEvent(self, event):
        if self.active_worker is not None:
            self.active_worker.cancel()
            self.active_worker.wait(3000)
        event.accept()
