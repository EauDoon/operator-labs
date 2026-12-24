"""Desktop theme, scrolling tab and chart canvas for the Tkinter interface.

Nothing here imports Tkinter at module load, so the command line keeps working
on Python builds without it. Callers pass in the ``tkinter`` and ``ttk``
modules they already loaded.
"""

from __future__ import annotations

from .charts import PALETTE
from .figure import Figure

TEXT_FAMILIES = ("Segoe UI Variable Text", "Segoe UI", "SF Pro Text", "Helvetica Neue", "Inter", "Noto Sans", "Cantarell", "DejaVu Sans")
CODE_FAMILIES = ("Cascadia Mono", "Consolas", "SF Mono", "Menlo", "Noto Sans Mono", "DejaVu Sans Mono", "Liberation Mono")
FIELD = "#101112"
HOVER = "#2d3033"


def _family(available: set[str], preferred: tuple[str, ...], fallback: str) -> str:
    return next((name for name in preferred if name in available), fallback)


def apply_theme(root: object, tk: object, ttk: object) -> dict[str, tuple]:
    """Style every ttk widget class the app uses and return the fonts by role."""
    from tkinter import font as tkfont

    available = set(tkfont.families(root))
    base = tkfont.nametofont("TkDefaultFont", root=root)
    text = _family(available, TEXT_FAMILIES, base.actual("family"))
    code = _family(available, CODE_FAMILIES, tkfont.nametofont("TkFixedFont", root=root).actual("family"))
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name, root=root).configure(family=text, size=10)
    tkfont.nametofont("TkFixedFont", root=root).configure(family=code, size=10)
    fonts = {"title": (text, 17, "bold"), "heading": (text, 13, "bold"), "strong": (text, 10, "bold"),
             "body": (text, 10), "small": (text, 9), "code": (code, 10)}

    canvas, panel, raised, rule = PALETTE["canvas"], PALETTE["panel"], PALETTE["raised"], PALETTE["rule"]
    ink, muted, accent = PALETTE["ink"], PALETTE["muted"], PALETTE["accent"]
    root.configure(background=canvas)
    # The drop-down list of a combobox is a classic Tk listbox.
    for option, value in (("background", raised), ("foreground", ink), ("selectBackground", accent), ("selectForeground", PALETTE["on_accent"])):
        root.option_add(f"*TCombobox*Listbox.{option}", value)

    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=canvas, foreground=ink, fieldbackground=FIELD, bordercolor=rule, lightcolor=panel,
                    darkcolor=panel, troughcolor=canvas, focuscolor=accent, insertcolor=ink, selectbackground=accent,
                    selectforeground=PALETTE["on_accent"], font=fonts["body"])
    style.configure("Title.TLabel", font=fonts["title"])
    style.configure("Heading.TLabel", font=fonts["heading"])
    style.configure("Muted.TLabel", foreground=muted)
    style.configure("Source.TLabel", background=panel, foreground=ink, padding=(12, 9))
    style.configure("Card.TFrame", background=panel)
    style.configure("Card.TLabel", background=panel)
    style.configure("CardMuted.TLabel", background=panel, foreground=muted, font=fonts["small"])
    style.configure("CardStrong.TLabel", background=panel, font=fonts["heading"])
    style.configure("TLabelframe", background=canvas, bordercolor=rule, lightcolor=canvas, darkcolor=canvas, relief="solid", borderwidth=1)
    style.configure("TLabelframe.Label", background=canvas, foreground=ink, font=fonts["strong"])
    style.configure("TButton", background=raised, bordercolor=rule, lightcolor=raised, darkcolor=raised, padding=(12, 6), relief="flat", width=-8)
    style.map("TButton", background=[("disabled", panel), ("pressed", rule), ("active", HOVER)], foreground=[("disabled", muted)],
              bordercolor=[("focus", accent)], lightcolor=[("active", HOVER)], darkcolor=[("active", HOVER)])
    style.configure("Primary.TButton", background=accent, foreground=PALETTE["on_accent"], bordercolor=accent, lightcolor=accent, darkcolor=accent, font=fonts["strong"])
    style.map("Primary.TButton", background=[("disabled", panel), ("pressed", PALETTE["accent_press"]), ("active", PALETTE["accent_hover"])],
              foreground=[("disabled", muted)], bordercolor=[("focus", ink)],
              lightcolor=[("active", PALETTE["accent_hover"])], darkcolor=[("active", PALETTE["accent_hover"])])
    for widget in ("TEntry", "TCombobox"):
        style.configure(widget, fieldbackground=FIELD, foreground=ink, bordercolor=rule, lightcolor=FIELD, darkcolor=FIELD,
                        arrowcolor=muted, background=raised, padding=6)
        style.map(widget, fieldbackground=[("readonly", panel)], foreground=[("readonly", ink)], bordercolor=[("focus", accent)],
                  selectbackground=[("readonly", panel)], selectforeground=[("readonly", ink)])
    style.configure("TCheckbutton", background=canvas, foreground=ink, indicatorbackground=FIELD, indicatorforeground=accent, padding=4)
    style.map("TCheckbutton", background=[("active", canvas)], indicatorbackground=[("selected", FIELD)])
    style.configure("TNotebook", background=canvas, borderwidth=0, tabmargins=(0, 0, 0, 0), bordercolor=rule, lightcolor=canvas, darkcolor=canvas)
    style.configure("TNotebook.Tab", background=canvas, foreground=muted, padding=(16, 9), borderwidth=0, lightcolor=canvas, bordercolor=canvas)
    style.map("TNotebook.Tab", background=[("selected", raised), ("active", panel)], foreground=[("selected", ink), ("active", ink)],
              lightcolor=[("selected", raised)], bordercolor=[("selected", raised)], padding=[("selected", (16, 9))], expand=[("selected", (0, 0, 0, 0))])
    for orientation in ("Vertical", "Horizontal"):
        style.configure(f"{orientation}.TScrollbar", background=rule, troughcolor=canvas, bordercolor=canvas, lightcolor=rule,
                        darkcolor=rule, arrowcolor=muted, gripcount=0, relief="flat")
        style.map(f"{orientation}.TScrollbar", background=[("disabled", canvas), ("active", muted)],
                  lightcolor=[("disabled", canvas)], darkcolor=[("disabled", canvas)])
    # The wheel scrolls the page. By default it would also change the choice under the pointer.
    for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
        root.unbind_class("TCombobox", sequence)
    return fonts


def style_text(widget: object, fonts: dict[str, tuple], *, code: bool = True) -> None:
    """Give a classic Tk text widget the same colours as the ttk fields."""
    widget.configure(background=PALETTE["panel"], foreground=PALETTE["ink"], insertbackground=PALETTE["ink"],
                     selectbackground=PALETTE["accent"], selectforeground=PALETTE["on_accent"], relief="flat", borderwidth=0,
                     highlightthickness=1, highlightbackground=PALETTE["rule"], highlightcolor=PALETTE["accent"],
                     padx=14, pady=12, font=fonts["code" if code else "body"])


class ScrollArea:
    """A frame that scrolls when its content is larger than the window.

    Every control stays reachable at any window size and font. Lay content out
    in ``body``.
    """

    def __init__(self, parent: object, tk: object, ttk: object, *, padding: int = 14) -> None:
        self.frame = ttk.Frame(parent)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self.frame, background=PALETTE["canvas"], highlightthickness=0, borderwidth=0)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.vertical = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)
        self.horizontal = ttk.Scrollbar(self.frame, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self._show(self.vertical, row=0, column=1, sticky="ns"),
                              xscrollcommand=self._show(self.horizontal, row=1, column=0, sticky="ew"))
        self.body = ttk.Frame(self.canvas, padding=padding)
        self._window = self.canvas.create_window(0, 0, anchor="nw", window=self.body)
        self._padding = padding
        self.body.bind("<Configure>", self._resize)
        self.canvas.bind("<Configure>", self._resize)
        # Tk 8.6 on macOS leaves the body unmapped when a tab is shown again at the same size.
        self.canvas.bind("<Map>", self._resize)
        self.body.bind_all("<MouseWheel>", self._wheel, add="+")
        self.body.bind_all("<Button-4>", self._wheel, add="+")
        self.body.bind_all("<Button-5>", self._wheel, add="+")
        self.body.bind_all("<FocusIn>", self._reveal, add="+")

    @staticmethod
    def _show(bar: object, **place: object):
        """Show a scrollbar only while there is something to scroll."""
        def update(first: str, last: str) -> None:
            if float(first) <= 0 and float(last) >= 1:
                bar.grid_remove()
            else:
                bar.grid(**place)
            bar.set(first, last)

        return update

    def _resize(self, _event: object = None) -> None:
        width = max(self.canvas.winfo_width(), self.body.winfo_reqwidth())
        height = max(self.canvas.winfo_height(), self.body.winfo_reqheight())
        self.canvas.itemconfigure(self._window, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def _owns(self, widget: object) -> bool:
        path = str(widget)
        return self.canvas.winfo_ismapped() and (path == str(self.canvas) or path.startswith(str(self.canvas) + "."))

    def _wheel(self, event: object) -> None:
        if not self._owns(event.widget) or self.body.winfo_reqheight() <= self.canvas.winfo_height():
            return
        if getattr(event, "num", None) in (4, 5):
            self.canvas.yview_scroll(-2 if event.num == 4 else 2, "units")
        elif event.delta:
            # Windows reports multiples of 120 per notch; macOS reports small line counts.
            steps = event.delta / 120 * 2 if abs(event.delta) >= 120 else event.delta
            self.canvas.yview_scroll(int(-steps) or (-1 if steps > 0 else 1), "units")

    def _reveal(self, event: object) -> None:
        """Scroll a control that takes keyboard focus into view."""
        widget = event.widget
        if isinstance(widget, str) or not self._owns(widget) or widget is self.canvas:
            return
        for start, size, visible, total, first, move in (
            (widget.winfo_rooty() - self.body.winfo_rooty(), widget.winfo_height(), self.canvas.winfo_height(), self.body.winfo_height(), self.canvas.yview()[0], self.canvas.yview_moveto),
            (widget.winfo_rootx() - self.body.winfo_rootx(), widget.winfo_width(), self.canvas.winfo_width(), self.body.winfo_width(), self.canvas.xview()[0], self.canvas.xview_moveto),
        ):
            if total <= visible or visible <= 1:
                continue
            offset = first * total
            if start < offset:
                move(max(start - self._padding, 0) / total)
            elif start + size > offset + visible:
                move((start + size + self._padding - visible) / total)


def draw_figure(canvas: object, figure: Figure, x: float, y: float, scale: float, fonts: dict[str, tuple]) -> None:
    """Draw one figure's marks with its top-left corner at (x, y)."""
    # A negative size is in pixels, which keeps text in step with the geometry.
    font = (fonts["body"][0], -max(round(14 * scale), 9))
    for mark in figure.marks:
        points = [value * scale + (y if index % 2 else x) for index, value in enumerate(mark.points)]
        color = PALETTE[mark.role]
        if mark.kind == "line":
            canvas.create_line(*points, fill=color, width=mark.width, dash=(5, 4) if mark.dashed else ())
        elif mark.kind == "rect":
            left, top = points[:2]
            canvas.create_rectangle(left, top, left + mark.points[2] * scale, top + mark.points[3] * scale, fill=color, width=0)
        elif mark.kind == "dot":
            radius = mark.points[2] * scale
            canvas.create_oval(points[0] - radius, points[1] - radius, points[0] + radius, points[1] + radius, fill=color, width=0)
        elif mark.kind == "path":
            if len(points) >= 4:
                canvas.create_line(*points, fill=color, width=mark.width, joinstyle="round")
        else:
            anchor = {"start": "w", "middle": "center", "end": "e"}[mark.anchor]
            canvas.create_text(points[0], points[1] - 5 * scale, text=mark.text, fill=color, anchor=anchor, font=font)


class ChartPane:
    """Report headline plus charts, laid out in as many columns as fit."""

    GAP = 14
    PAD = 18

    def __init__(self, parent: object, tk: object, ttk: object, fonts: dict[str, tuple]) -> None:
        self.frame = ttk.Frame(parent)
        self.frame.columnconfigure(0, weight=1)
        self.frame.rowconfigure(0, weight=1)
        self._fonts = fonts
        self._content: tuple[str, str, list[Figure], str, list[tuple[str, str]]] = ("", "", [], "ink", [])
        self._width = 0
        self.canvas = tk.Canvas(self.frame, background=PALETTE["canvas"], highlightthickness=0, borderwidth=0, yscrollincrement=20, takefocus=1)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        bar = ttk.Scrollbar(self.frame, orient="vertical", command=self.canvas.yview)
        # Chart height follows the canvas width. Keep the bar's width reserved, or
        # hiding it could widen the canvas, make the charts taller and show it again.
        self.frame.columnconfigure(1, minsize=bar.winfo_reqwidth())
        self.canvas.configure(yscrollcommand=ScrollArea._show(bar, row=0, column=1, sticky="ns"))
        self.canvas.bind("<Configure>", self._configure)
        self.canvas.bind("<MouseWheel>", lambda event: self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units"))
        self.canvas.bind("<Button-4>", lambda _event: self.canvas.yview_scroll(-2, "units"))
        self.canvas.bind("<Button-5>", lambda _event: self.canvas.yview_scroll(2, "units"))
        for key, amount in (("<Up>", -2), ("<Down>", 2), ("<Prior>", -12), ("<Next>", 12)):
            self.canvas.bind(key, lambda _event, step=amount: self.canvas.yview_scroll(step, "units"))

    def show(self, title: str, lede: str, figures: list[Figure], *, role: str = "ink", notes: list[tuple[str, str]] | None = None) -> None:
        """Draw a headline in the colour of ``role``, a sentence, the charts, then headed notes."""
        self._content = (title, lede, figures, role, notes or [])
        self._draw()
        self.canvas.yview_moveto(0)

    def _configure(self, event: object) -> None:
        if abs(event.width - self._width) > 2:
            self._draw()

    def _draw(self) -> None:
        canvas, (title, lede, figures, role, notes) = self.canvas, self._content
        self._width = canvas.winfo_width()
        edge = self.GAP
        width = max(self._width, 360) - edge * 2
        canvas.delete("all")
        wrap = width
        item = canvas.create_text(edge, edge, text=title, anchor="nw", fill=PALETTE[role], font=self._fonts["title"], width=wrap)
        item = canvas.create_text(edge, canvas.bbox(item)[3] + 6, text=lede, anchor="nw", fill=PALETTE["muted"], font=self._fonts["body"], width=min(wrap, 760))
        top = canvas.bbox(item)[3] + 18
        columns = min(max(1, width // 380), 3, max(len(figures), 1))
        column = min((width - self.GAP * (columns - 1)) / columns, 560)
        for start in range(0, len(figures), columns):
            tallest, cards = 0.0, []
            for index, figure in enumerate(figures[start:start + columns]):
                x = edge + index * (column + self.GAP)
                card = canvas.create_rectangle(x, top, x + column, top + 10, fill=PALETTE["panel"], width=0)
                inner = column - self.PAD * 2
                item = canvas.create_text(x + self.PAD, top + self.PAD - 4, text=figure.title, anchor="nw", fill=PALETTE["ink"], font=self._fonts["strong"], width=inner)
                item = canvas.create_text(x + self.PAD, canvas.bbox(item)[3] + 3, text=figure.summary, anchor="nw", fill=PALETTE["muted"], font=self._fonts["small"], width=inner)
                chart_top, scale = canvas.bbox(item)[3] + 12, inner / figure.width
                draw_figure(canvas, figure, x + self.PAD, chart_top, scale, self._fonts)
                cards.append((card, x))
                tallest = max(tallest, chart_top + figure.height * scale + self.PAD - 4)
            for card, x in cards:
                canvas.coords(card, x, top, x + column, tallest)
            top = tallest + self.GAP
        for heading, text in notes:
            item = canvas.create_text(edge, top + 6, text=heading, anchor="nw", fill=PALETTE["ink"], font=self._fonts["strong"], width=wrap)
            item = canvas.create_text(edge, canvas.bbox(item)[3] + 3, text=text, anchor="nw", fill=PALETTE["muted"], font=self._fonts["body"], width=min(wrap, 760))
            top = canvas.bbox(item)[3] + self.GAP
        canvas.configure(scrollregion=(0, 0, width + edge * 2, top))
