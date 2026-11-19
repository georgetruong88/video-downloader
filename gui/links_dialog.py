"""Dialog for displaying extracted direct stream links (link-grabber mode)."""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QFileDialog, QApplication, QLabel
)


class LinksDialog(QDialog):
    def __init__(self, links: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Extracted Stream Links")
        self.resize(700, 400)
        self.links = links

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(f"Found {len(links)} direct link(s). These are temporary/session URLs from the source site."))

        self.list_widget = QListWidget()
        for label, url in links:
            item = QListWidgetItem(f"{label}\n{url}")
            item.setData(1000, url)
            self.list_widget.addItem(item)
        layout.addWidget(self.list_widget)

        btn_row = QHBoxLayout()
        copy_selected_btn = QPushButton("Copy Selected")
        copy_selected_btn.clicked.connect(self.copy_selected)
        copy_all_btn = QPushButton("Copy All")
        copy_all_btn.clicked.connect(self.copy_all)
        save_btn = QPushButton("Save to File...")
        save_btn.clicked.connect(self.save_to_file)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)

        btn_row.addWidget(copy_selected_btn)
        btn_row.addWidget(copy_all_btn)
        btn_row.addWidget(save_btn)
        btn_row.addStretch()
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def copy_selected(self):
        items = self.list_widget.selectedItems()
        urls = [it.data(1000) for it in items]
        QApplication.clipboard().setText("\n".join(urls))

    def copy_all(self):
        urls = [url for _, url in self.links]
        QApplication.clipboard().setText("\n".join(urls))

    def save_to_file(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save Links", "links.txt", "Text Files (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                for label, url in self.links:
                    f.write(f"{label}\n{url}\n\n")
