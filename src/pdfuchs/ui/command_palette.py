"""Befehlspalette (Ctrl+K): alle Menübefehle per Tastatur durchsuchen und ausführen."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeyEvent
from PySide6.QtWidgets import QDialog, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout


def _clean(text: str) -> str:
    return text.replace("&&", "\0").replace("&", "").replace("\0", "&").replace("…", "").strip()


def matches(query: str, text: str) -> bool:
    """Alle Wörter der Anfrage müssen (als Wortanfang oder Teilstring) vorkommen."""
    hay = text.lower()
    return all(word in hay for word in query.lower().split())


class CommandPalette(QDialog):
    def __init__(self, actions: list[tuple[str, QAction]], parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("commandPalette")
        self.actions = actions
        self.field = QLineEdit(placeholderText="Befehl suchen …")
        self.field.setObjectName("paletteField")
        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.addWidget(self.field)
        layout.addWidget(self.list)
        self.field.textChanged.connect(self._filter)
        self.field.installEventFilter(self)
        self.list.itemActivated.connect(self._run)
        self.resize(560, 400)
        self._filter("")

    def _filter(self, text: str) -> None:
        self.list.clear()
        for group, act in self.actions:
            if not act.isEnabled() or not act.isVisible():
                continue
            label = f"{group}: {_clean(act.text())}"
            if not matches(text, label):
                continue
            shortcut = act.shortcut().toString()
            item = QListWidgetItem(f"{label}    {shortcut}" if shortcut else label)
            item.setData(Qt.ItemDataRole.UserRole, act)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, obj, event) -> bool:
        if (
            obj is self.field
            and isinstance(event, QKeyEvent)
            and event.type() == event.Type.KeyPress
        ):
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                row = self.list.currentRow() + (1 if key == Qt.Key.Key_Down else -1)
                if 0 <= row < self.list.count():
                    self.list.setCurrentRow(row)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                item = self.list.currentItem()
                if item:
                    self._run(item)
                return True
        return super().eventFilter(obj, event)

    def _run(self, item: QListWidgetItem) -> None:
        act: QAction = item.data(Qt.ItemDataRole.UserRole)
        self.accept()
        act.trigger()

    def visible_labels(self) -> list[str]:
        return [self.list.item(i).text() for i in range(self.list.count())]
