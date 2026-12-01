from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QButtonGroup, QLabel, QLineEdit, QScrollArea, QSizePolicy, QToolButton,
                               QGraphicsDropShadowEffect, QVBoxLayout, QWidget)

from app.icons import action_icon_name, icon
from app import theme
from app.theme import TEXT_SECONDARY, studio_icon, theme_changed_signal

try:
    from fluent_blue import EmptyState
except ImportError:
    EmptyState = None

_SECTION_ICONS = {
    "page management": "file",
    "objects": "layers",
    "image tools": "image",
    "annotation": "edit",
    "forms & signing": "form",
    "document operations": "file-text",
    "optimize": "archive",
    "ocr": "wand",
    "security": "shield",
    "compare": "columns",
    "help": "help",
    "converter hub": "zap",
    "selection tools": "cursor",
    "text editing": "type",
    "document": "file",
}

_TOOL_KINDS = {
    "add text…": "text",
    "add image…": "image",
    "stamp…": "stamp",
    "highlight": "highlight",
    "underline": "underline",
    "strikethrough": "strikeout",
    "rectangle": "rect",
    "ellipse": "ellipse",
    "line": "line",
    "arrow": "arrow",
    "edit text…": "edit_text",
    "delete text": "delete_text",
    "type text (match font)": "type_text",
    "highlight text": "t_highlight",
    "underline text": "t_underline",
    "strikethrough text": "t_strike",
    "select text (copy)": "select_text",
    "pen (freehand)": "pen",
    "move object": "obj_move",
    "delete object": "obj_delete",
    "scale object…": "obj_scale",
    "replace image…": "obj_image",
    "redact area…": "redact",
    "add link…": "link",
    "add text field": "field_text",
    "add checkbox": "field_check",
    "sign (visible)…": "sign_vis",
}

def _icon_name(label):
    return action_icon_name(label)[0]


class _Section(QWidget):
    def __init__(self, panel, title, expanded):
        super().__init__()
        self._panel = panel
        self.buttons = []
        self.setObjectName("toolSection")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(3, 4, 3, 6)
        lay.setSpacing(4)
        self.head = QToolButton()
        self.head.setObjectName("toolSectionHeader")
        self.head.setText(title)
        self.head.setIcon(icon(_SECTION_ICONS.get(title.casefold(), "settings"), 16))
        self.head.setProperty("fluentIconName", _SECTION_ICONS.get(title.casefold(), "settings"))
        self.head.setProperty("fluentIconSize", 16)
        self.head.setProperty("fluentIconColor", "text-secondary")
        self.head.setCheckable(True)
        self.head.setChecked(expanded)
        self.head.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.head.setArrowType(Qt.ArrowType.DownArrow if expanded else Qt.ArrowType.RightArrow)
        self.head.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.head.setMinimumHeight(32)
        self.head.toggled.connect(self._toggle)
        self.body = QWidget()
        self.blay = QVBoxLayout(self.body)
        self.blay.setContentsMargins(4, 1, 4, 3)
        self.blay.setSpacing(2)
        self.body.setVisible(expanded)
        lay.addWidget(self.head)
        lay.addWidget(self.body)

    def _toggle(self, on):
        self.head.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow)
        self.body.setVisible(on)

    def add(self, text, slot, tip="", needs_doc=True):
        button = QToolButton()
        button.setObjectName("toolAction")
        button.setText(text)
        button.setIcon(studio_icon(_icon_name(text), "text-secondary", 16))
        button.setProperty("fluentIconName", _icon_name(text))
        button.setProperty("fluentIconSize", 16)
        button.setProperty("fluentIconColor", "text-secondary")
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        button.setToolTip(tip or text)
        button.setStatusTip(tip or text)
        button.setMinimumHeight(32)
        button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        kind = _TOOL_KINDS.get(text.casefold())
        if kind:
            button.setCheckable(True)
            button.setProperty("toolKind", kind)
            self._panel._tool_group.addButton(button)
            button.toggled.connect(lambda checked, target=button: self._set_active_effect(target, checked))
        button.clicked.connect(lambda _checked=False, action=slot: action())
        self.blay.addWidget(button)
        self.buttons.append(button)
        self._panel._doc_buttons.append((button, needs_doc))
        return button

    @staticmethod
    def _set_active_effect(button, active):
        if active:
            effect = QGraphicsDropShadowEffect(button)
            effect.setBlurRadius(14)
            effect.setOffset(0, 0)
            glow = QColor(theme.NEON_CYAN)
            glow.setAlpha(120)
            effect.setColor(glow)
            button.setGraphicsEffect(effect)
        else:
            button.setGraphicsEffect(None)


class ToolPanel(QWidget):
    """Searchable, compact tool library that keeps existing actions connected."""

    def __init__(self):
        super().__init__()
        self._sections: list[_Section] = []
        self._doc_buttons = []
        self._tool_group = QButtonGroup(self)
        self._tool_group.setExclusive(True)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 6)
        lay.setSpacing(8)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Search tools")
        self.filter.setClearButtonEnabled(True)
        self.filter.setMinimumHeight(32)
        self._search_icon_action = self.filter.addAction(
            icon("search", 16), QLineEdit.ActionPosition.LeadingPosition)
        self.filter.textChanged.connect(self._apply_filter)
        lay.addWidget(self.filter)
        self.empty_state = (
            EmptyState("No tools found", description="Try a different search term.", icon="search", parent=self)
            if EmptyState is not None else QLabel("No tools found")
        )
        self.empty_state.setVisible(False)
        lay.addWidget(self.empty_state)
        self._host = QWidget()
        self._hlay = QVBoxLayout(self._host)
        self._hlay.setContentsMargins(0, 0, 0, 0)
        self._hlay.setSpacing(2)
        self._hlay.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setWidget(self._host)
        lay.addWidget(scroll)
        self._scroll = scroll
        self.setMinimumWidth(232)
        theme_changed_signal().connect(self._refresh_theme)

    def section(self, title, expanded=False, index=None) -> _Section:
        section = _Section(self, title, expanded)
        position = self._hlay.count() - 1 if index is None else index
        self._hlay.insertWidget(position, section)
        self._sections.append(section)
        return section

    def set_active_tool(self, kind):
        for button in self._tool_group.buttons():
            active = button.property("toolKind") == kind if kind else False
            button.setChecked(active)
            color = "primary-text" if active else "text-secondary"
            button.setIcon(studio_icon(_icon_name(button.text()), color, 16))
            button.setProperty("fluentIconColor", color)

    def set_doc_enabled(self, on):
        for button, needs_doc in self._doc_buttons:
            button.setEnabled(on or not needs_doc)

    def _apply_filter(self, text):
        query = text.strip().casefold()
        any_match = False
        for section in self._sections:
            any_visible = False
            for button in section.buttons:
                visible = not query or query in (button.text() + " " + button.toolTip()).casefold()
                button.setVisible(visible)
                any_visible = any_visible or visible
            section.setVisible(any_visible or not query)
            section.body.setVisible(True if query and any_visible else section.head.isChecked())
            any_match = any_match or any_visible
        self.empty_state.setVisible(bool(query) and not any_match)
        self._scroll.setVisible(not (bool(query) and not any_match))

    def _refresh_theme(self, _name):
        self._search_icon_action.setIcon(icon("search", 16))
        for section in self._sections:
            section_name = section.head.text().casefold()
            name = _SECTION_ICONS.get(section_name, "settings")
            section.head.setIcon(icon(name, 16))
            section.head.setProperty("fluentIconName", name)
        active = next((button.property("toolKind") for button in self._tool_group.buttons()
                       if button.isChecked()), None)
        self.set_active_tool(active)
        for button in self._tool_group.buttons():
            _Section._set_active_effect(button, button.isChecked())
        self._apply_filter(self.filter.text())
