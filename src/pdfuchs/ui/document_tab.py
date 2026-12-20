"""Ein Tab pro Dokument: Thumbnails/Gliederung links, Seiten Mitte, Eigenschaften rechts."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pdfuchs.core import annotations as an
from pdfuchs.core import pages as page_ops
from pdfuchs.core.session import DocumentSession
from pdfuchs.ui.annot_panels import AnnotationPanel, CommentsPanel
from pdfuchs.ui.icons import icon
from pdfuchs.ui.page_view import PageView
from pdfuchs.ui.search_bar import SearchBar
from pdfuchs.ui.side_panels import OutlinePanel, PropertiesPanel
from pdfuchs.ui.theme import Theme
from pdfuchs.ui.thumbnails import ThumbnailPanel
from pdfuchs.ui.tools import ToolContext, ToolController


class InfoBar(QWidget):
    """Schmaler Hinweis über der Seite, z. B. „Formular erkannt – Ausfüllen“."""

    accepted = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("infoBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.label = QLabel()
        self.label.setWordWrap(True)
        self.button = QPushButton()
        self.button.setDefault(True)
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._accept)
        self.close_btn = QToolButton()
        self.close_btn.setToolTip("Hinweis schliessen")
        self.close_btn.clicked.connect(self.hide)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 7, 8, 7)
        lay.addWidget(self.label, 1)
        lay.addWidget(self.button)
        lay.addWidget(self.close_btn)
        self.hide()

    def show_message(self, text: str, button: str) -> None:
        self.label.setText(text)
        self.button.setText(button)
        self.show()

    def _accept(self) -> None:
        self.hide()
        self.accepted.emit()


class DocumentTab(QWidget):
    stateChanged = Signal()  # Titel, Dirty-Flag, Undo/Redo, Seitenzahl
    fillRequested = Signal()  # Hinweis „Formular erkannt“ angenommen
    currentPageChanged = Signal(int)
    zoomChanged = Signal(float)
    insertFilesRequested = Signal(list, int)

    def __init__(
        self,
        session: DocumentSession,
        theme: Theme,
        context: ToolContext | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.session = session
        self._closed = False
        self.theme = theme
        self.context = context or ToolContext()

        self.view = PageView(session, theme)
        self.search = SearchBar(session, theme)
        self.search.hide()
        self.search.current_page_fn = lambda: self.view.current_page
        self.search.highlightsChanged.connect(self._on_highlights)
        self.search.closed.connect(self.view.setFocus)

        self.thumbs = ThumbnailPanel(session, theme)
        self.outline = OutlinePanel(session)
        self.sidebar = QTabWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setDocumentMode(True)
        self.sidebar.tabBar().setExpanding(True)
        self.sidebar.tabBar().setUsesScrollButtons(False)
        self.sidebar.addTab(self.thumbs, "")
        self.sidebar.addTab(self.outline, "")
        self.sidebar.setTabToolTip(0, "Seiten")
        self.sidebar.setTabToolTip(1, "Lesezeichen")
        self.props = PropertiesPanel(session)
        self.tools = ToolController(self, self.context)
        self.comments = CommentsPanel(session)
        self.sidebar.addTab(self.comments, "")
        self.sidebar.setTabToolTip(2, "Kommentare")
        self.annot_panel = AnnotationPanel(self.tools, self.context)
        self.right = QStackedWidget()
        self.right.setMinimumWidth(200)
        self.right.setMaximumWidth(380)
        self.right.addWidget(self.props)
        self.right.addWidget(self.annot_panel)

        center = QWidget()
        cl = QVBoxLayout(center)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)
        self.info_bar = InfoBar()
        self.info_bar.accepted.connect(self.fillRequested)
        cl.addWidget(self.info_bar)
        cl.addWidget(self.search)
        cl.addWidget(self.view, 1)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(center)
        self.splitter.addWidget(self.right)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.sidebar.setMaximumWidth(360)
        self.splitter.setSizes([250, 900, 260])
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.splitter)

        self.view.currentPageChanged.connect(self._on_page_changed)
        self.view.zoomChanged.connect(self.zoomChanged)
        self.thumbs.pageActivated.connect(self.view.go_to_page)
        self.thumbs.thumb_model.moveRequested.connect(self.move_pages)
        self.thumbs.thumb_model.insertFilesRequested.connect(self.insertFilesRequested)
        self.outline.destinationActivated.connect(self.view.go_to_page)
        self.comments.activated.connect(self._comment_activated)
        self.comments.deleteRequested.connect(self._comment_delete)
        self.tools.toolChanged.connect(lambda _t: self._update_right())
        self.tools.toolChanged.connect(
            lambda t: t == "fill" and self.info_bar.isVisible() and self.info_bar.hide()
        )
        self.tools.selectionChanged.connect(lambda _i: self._update_right())
        # Offene Editoren wandern beim Scrollen/Umbrechen mit, beim Zoomen werden sie übernommen
        self.view.layoutChanged.connect(self.tools.reposition_editors)
        self.view.horizontalScrollBar().valueChanged.connect(
            lambda _v: self.tools.reposition_editors()
        )
        self.view.verticalScrollBar().valueChanged.connect(
            lambda _v: self.tools.reposition_editors()
        )
        self.set_theme(theme)

    # ---- Zustand --------------------------------------------------------------

    @property
    def title(self) -> str:
        return ("● " if self.session.dirty else "") + self.session.display_name

    @property
    def current_page(self) -> int:
        return self.view.current_page

    def target_pages(self) -> list[int]:
        """Ausgewählte Thumbnails, sonst die aktuelle Seite."""
        sel = self.thumbs.selected_pages()
        return sel or [self.view.current_page]

    def offer_fill(self) -> None:
        """Formular oder ausfüllbare Kästchen erkannt? Dann das Ausfüllen anbieten."""
        QTimer.singleShot(120, self, self._offer_fill_now)

    def _offer_fill_now(self) -> None:
        if self._closed or self.session.doc.is_closed or self.tools.tool == "fill":
            return
        with self.session.lock:
            has_fields = self.session.doc.is_form_pdf
        if has_fields:
            self.info_bar.show_message(
                "Dieses PDF ist ein Formular. Klick in ein Feld und schreib los – "
                "Tab oder Enter springt zum nächsten.",
                "Ausfüllen",
            )
            return
        n = self.tools.count_fill_areas(3)
        if n >= 2:
            self.info_bar.show_message(
                f"PDFuchs hat {n} Stellen zum Ausfüllen erkannt. Klick einfach hinein – "
                "Tab oder Enter springt zum nächsten Feld.",
                "Ausfüllen",
            )

    def _on_page_changed(self, page: int) -> None:
        self.thumbs.set_current_page(page)
        self.props.refresh(page)
        self.currentPageChanged.emit(page)

    def _update_right(self) -> None:
        show_annot = self.tools.selected is not None or self.tools.tool not in ("select", "hand")
        self.right.setCurrentWidget(self.annot_panel if show_annot else self.props)

    def _comment_activated(self, page: int, xref: int) -> None:
        if self.tools.tool != "select":
            self.tools.set_tool("select")
        self.tools.select(page, xref, scroll=True)

    def _comment_delete(self, page: int, xref: int) -> None:
        if self.tools.selected is not None and self.tools.selected.xref == xref:
            self.tools.clear_selection()
        self.apply("Kommentar löschen", lambda d: an.delete_annotation(d[page], xref))

    def _on_highlights(self, hits: dict, active) -> None:
        self.view.set_highlights(hits, active)
        if active:
            self.view.ensure_rect_visible(active[0], active[1])

    def refresh(self, select: list[int] | None = None) -> None:
        """Alle Ansichten nach einer Änderung am Dokument aktualisieren."""
        self.view.reload()
        self.thumbs.reload()
        if select is not None:
            self.thumbs.select_pages(select)
        self.outline.reload()
        self.comments.reload()
        self.tools.refresh_selection()
        self.tools.refresh_field_selection()
        self.props.refresh(self.view.current_page)
        if self.search.isVisible() and self.search.field.text().strip():
            self.search.start_search()
        self.stateChanged.emit()

    # ---- Änderungen -----------------------------------------------------------

    def apply(self, label: str, fn: Callable, select: Callable[[object], list[int]] | None = None):
        """Führt eine Änderung aus (Fehler gehen als FuchsError an den Aufrufer)."""
        result = self.session.modify(label, fn)
        self.refresh(select(result) if select else None)
        return result

    def undo(self) -> str:
        label = self.session.undo()
        if label:
            self.refresh()
        return label

    def redo(self) -> str:
        label = self.session.redo()
        if label:
            self.refresh()
        return label

    def delete_pages(self, pages: list[int]) -> None:
        n = len(pages)
        self.apply(
            f"{n} Seite{'n' if n > 1 else ''} löschen", lambda d: page_ops.delete_pages(d, pages)
        )

    def rotate_pages(self, pages: list[int], delta: int) -> None:
        self.apply(
            "Seiten drehen",
            lambda d: page_ops.rotate_pages(d, pages, delta),
            select=lambda _r: pages,
        )

    def move_pages(self, pages: list[int], target: int) -> None:
        moved = self.apply(
            "Seiten verschieben",
            lambda d: page_ops.move_pages(d, pages, target),
            select=lambda r: r,
        )
        if moved:
            self.view.go_to_page(moved[0])

    def insert_blank(self, at: int) -> None:
        self.apply(
            "Leere Seite einfügen",
            lambda d: page_ops.insert_blank_page(d, at),
            select=lambda r: [r],
        )
        self.view.go_to_page(at)

    def insert_file(self, path: Path, at: int, password: str | None = None) -> int:
        count = self.apply(
            "Seiten einfügen",
            lambda d: page_ops.insert_pdf_pages(d, path, at, password),
            select=lambda n: list(range(at, at + n)),
        )
        self.view.go_to_page(at)
        return count

    def crop_pages(self, pages: list[int], margins: tuple[float, float, float, float]) -> None:
        self.apply(
            "Seiten zuschneiden",
            lambda d: page_ops.crop_pages(d, pages, *margins),
            select=lambda _r: pages,
        )

    def reset_crop(self, pages: list[int]) -> None:
        self.apply(
            "Zuschnitt entfernen", lambda d: page_ops.reset_crop(d, pages), select=lambda _r: pages
        )

    def save(self, path: Path | None = None) -> Path:
        result = self.session.save(path)
        self.props.refresh()
        self.stateChanged.emit()
        return result

    # ---- Darstellung ----------------------------------------------------------

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.view.set_theme(theme)
        self.thumbs.set_theme(theme)
        self.search.set_theme(theme)
        self.sidebar.setTabIcon(0, icon("pages", theme.text))
        self.sidebar.setTabIcon(1, icon("bookmark", theme.text))
        self.sidebar.setTabIcon(2, icon("comment", theme.text))
        self.info_bar.close_btn.setIcon(icon("close", theme.muted))

    def shutdown(self) -> None:
        self._closed = True
        self.tools.cancel_editing()
        self.search.shutdown()
        self.view.shutdown()
        self.thumbs.shutdown()
        self.session.close()
