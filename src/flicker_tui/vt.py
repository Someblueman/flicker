"""Incremental VT subset derived from Hydra. See ORIGIN.md."""

from __future__ import annotations

import unicodedata
from collections import Counter
from dataclasses import dataclass, field, replace

from .limits import MAX_WORK, require, size

DEC_GRAPHICS = {
    "j": "┘",
    "k": "┐",
    "l": "┌",
    "m": "└",
    "n": "┼",
    "q": "─",
    "t": "├",
    "u": "┤",
    "v": "┴",
    "w": "┬",
    "x": "│",
    "a": "▒",
    "`": "◆",
}
BLINK_NS = 100_000_000


@dataclass(slots=True)
class Cell:
    # Published cells are never mutated. Only the current SGR pen is mutable.
    glyph: str = " "
    width: int = 1
    fg: int | tuple | None = None
    bg: int | tuple | None = None
    bold: bool = False
    dim: bool = False
    reverse: bool = False
    underline: bool = False
    italic: bool = False
    strike: bool = False
    hidden: bool = False

    def painted(self, glyph, width):
        return Cell(
            glyph,
            width,
            self.fg,
            self.bg,
            self.bold,
            self.dim,
            self.reverse,
            self.underline,
            self.italic,
            self.strike,
            self.hidden,
        )


@dataclass(slots=True)
class SavedCursor:
    x: int = 0
    y: int = 0
    pen: Cell = field(default_factory=Cell)

    def clamp(self, cols, rows):
        self.x = min(self.x, cols - 1)
        self.y = min(self.y, rows - 1)


class Screen:
    """Primary and alternate buffers, DEC private modes and SGR attributes."""

    def __init__(self, cols: int, rows: int, rapid_ns=BLINK_NS) -> None:
        size([cols, rows])
        self.work = 0
        self.rapid_ns = rapid_ns
        self.heat = Counter()
        self.warnings = set()
        self.cols, self.rows = cols, rows
        self.primary = [[Cell() for _ in range(cols)] for _ in range(rows)]
        self.alternate = [[Cell() for _ in range(cols)] for _ in range(rows)]
        self.alt_active = False
        self.x = self.y = 0
        self.csi_saved = [SavedCursor(), SavedCursor()]
        self.dec_saved = [SavedCursor(), SavedCursor()]
        self.return_cursor = SavedCursor()
        self.last_graphic = None
        self.top, self.bottom = 0, rows - 1
        self.pending_wrap = False
        self.cursor_visible = True
        self.attr = Cell()
        self.blank = Cell()
        self.autowrap = True
        self.g0_graphics = self.shift_graphics = False
        self.g1_graphics = True
        self.state = "ground"
        self.params = ""
        self.intermediate = ""
        self.string_length = 0
        self.utf8 = bytearray()
        self.now_ns = 0  # set by a replaying analyser before each feed
        self.metrics = {
            "full_clears": 0,
            "writes": 0,
            "unchanged": 0,
            "resets": 0,
            "switches": 0,
            "idle_cursor_moves": 0,
            "rapid": 0,
            "scrolls": 0,
        }
        self._moved_without_write = False
        self._erased: dict[tuple[int, int], tuple[str, int]] = {}

    # Buffers and resize -----------------------------------------------------
    @property
    def cells(self) -> list[list[Cell]]:
        return self.alternate if self.alt_active else self.primary

    def resize(self, cols: int, rows: int) -> None:
        size([cols, rows])
        self.charge(2 * cols * rows)
        self._erased.clear()
        self.pending_wrap = False
        for cursor in (*self.csi_saved, *self.dec_saved, self.return_cursor):
            cursor.clamp(cols, rows)
        for name in ("primary", "alternate"):
            old = getattr(self, name)
            new = [[Cell() for _ in range(cols)] for _ in range(rows)]
            for y in range(min(rows, len(old))):
                n = min(cols, len(old[y]))
                new[y][:n] = old[y][:n]
                if new[y][-1].width == 2:
                    new[y][-1] = Cell()
            setattr(self, name, new)
        self.cols, self.rows = cols, rows
        self.top, self.bottom = 0, rows - 1
        self.x, self.y = min(self.x, cols - 1), min(self.y, rows - 1)

    def new_frame(self) -> None:
        self._flush_idle_move()

    def text(self):
        return "\n".join(
            "".join((" " * c.width if c.hidden else c.glyph) for c in row) for row in self.cells
        )

    def charge(self, units):
        self.work += units
        require(self.work <= MAX_WORK, "model work limit exceeded")

    def finish(self):
        self.new_frame()
        require(self.state == "ground" and not self.utf8, "unfinished terminal sequence")

    # Feeding ----------------------------------------------------------------
    def feed(self, data: bytes) -> None:
        for byte in data:
            self._byte(byte)

    def _byte(self, b: int) -> None:
        if self.state.startswith(("osc", "string")):
            self.string_length += 1
            require(self.string_length <= 8192, "control string limit exceeded")
        if self.state == "ground":
            self._ground(b)
        elif self.state == "esc":
            self._escape(b)
        elif self.state == "csi":
            self._csi(b)
        elif self.state == "osc":
            # Inspect only the selector. Never retain title or payload bytes.
            if self.osc_selector is not None:
                if not self.osc_selector and b in b"012":
                    self.osc_selector = chr(b)
                else:
                    title = self.osc_selector and b == ord(";")
                    self.warnings.add("ignored OSC title" if title else "ignored OSC")
                    self.osc_selector = None
            if b == 7:
                self.state = "ground"
            elif b == 0x1B:
                self.state = "osc_esc"
        elif self.state == "osc_esc":
            self.state = "ground" if b == ord("\\") else "osc"
        elif self.state == "string":
            if b == 0x1B:
                self.state = "string_esc"
        elif self.state == "string_esc":
            self.state = "ground" if b == ord("\\") else "string"
        elif self.state == "charset":
            if b not in b"B0":
                self.warnings.add("unsupported charset")
            self.g0_graphics = b == ord("0")
            self.state = "ground"
        elif self.state == "charset1":
            self.g1_graphics = b == ord("0")
            if b not in b"B0":
                self.warnings.add("unsupported charset")
            self.state = "ground"

    def _ground(self, b: int) -> None:
        if self.utf8:
            if 0x80 <= b < 0xC0:
                self.utf8.append(b)
                need = 2 if self.utf8[0] < 0xE0 else 3 if self.utf8[0] < 0xF0 else 4
                if len(self.utf8) == need:
                    try:
                        self._print(self.utf8.decode("utf-8"))
                    except UnicodeDecodeError:
                        self.warnings.add("invalid UTF-8")
                        self._print("?")
                        self.last_graphic = ""
                    self.utf8.clear()
                return
            self.utf8.clear()
            self.warnings.add("invalid UTF-8")
            self._print("?")
            self.last_graphic = ""
        if b == 0x1B:
            self.state = "esc"
        elif b == 0x0E:
            self.shift_graphics = True
        elif b == 0x0F:
            self.shift_graphics = False
        elif b == 0x0A or b == 0x0B or b == 0x0C:
            self._linefeed()
        elif b == 0x0D:
            self.x, self.pending_wrap = 0, False
        elif b == 0x08:
            self.x, self.pending_wrap = max(0, self.x - 1), False
        elif b == 0x09:
            self.x = min(self.cols - 1, (self.x // 8 + 1) * 8)
        elif b == 0x07 or b < 0x20 or b == 0x7F:
            return
        elif b >= 0xC0:
            self.utf8.append(b)
        elif b < 0x80:
            self._print(chr(b))
        else:
            self.warnings.add("invalid UTF-8")
            self.last_graphic = ""

    def _snapshot(self):
        return SavedCursor(self.x, self.y, replace(self.attr))

    def _restore(self, cursor):
        self.x, self.y = cursor.x, cursor.y
        self.pending_wrap = False
        self.attr = replace(cursor.pen)

    def _escape(self, b: int) -> None:
        c = chr(b)
        self.state = "ground"
        if c == "[":
            self.state, self.params, self.intermediate = "csi", "", ""
        elif c == "]":
            self.state, self.string_length = "osc", 0
            self.osc_selector = ""
        elif c in "PX^_":
            self.state, self.string_length = "string", 0
            self.warnings.add("ignored control string")
        elif c == "(":
            self.state = "charset"
        elif c == ")":
            self.state = "charset1"
        elif c == "7":
            self.dec_saved[self.alt_active] = self._snapshot()
        elif c == "8":
            self._restore(self.dec_saved[self.alt_active])
        elif c == "M":
            if self.y == self.top:
                self._scroll(-1)
            else:
                self.y = max(0, self.y - 1)
        elif c == "D":
            self._linefeed()
        elif c == "E":
            self.x = 0
            self._linefeed()
        elif c == "c":
            self.new_frame()
            self.charge(2 * self.cols * self.rows)
            work, heat, warnings = self.work, self.heat, self.warnings
            metrics, now_ns = self.metrics, self.now_ns
            self.__init__(self.cols, self.rows, self.rapid_ns)  # RIS: full reset
            self.metrics, self.now_ns = metrics, now_ns  # the measurement goes on
            self.work, self.heat, self.warnings = work, heat, warnings
            self.metrics["resets"] += 1
        elif c not in "=>":
            self.warnings.add("unsupported ESC")

    def _csi(self, b: int) -> None:
        c = chr(b)
        require(len(self.params) + len(self.intermediate) < 256, "CSI length limit exceeded")
        if 0x30 <= b <= 0x3F:
            self.params += c
            return
        if 0x20 <= b <= 0x2F:
            self.intermediate += c
            return
        self.state = "ground"
        if b < 0x40 or b > 0x7E:
            self.warnings.add("invalid CSI")
            return
        private = self.params[:1] in ("?", ">", "=", "<")
        raw = self.params[1:] if private else self.params
        if self.intermediate or any(not (p.isdigit() or not p) for p in raw.split(";")):
            self.warnings.add("unsupported CSI syntax")
            return
        values = [int(p) if p.isdigit() else 0 for p in raw.split(";")] if raw else []
        require(
            len(values) <= 64 and all(v <= 65535 for v in values), "CSI parameter limit exceeded"
        )
        n = values[0] if values and values[0] else 1
        if private:
            if c in "hl" and self.params.startswith("?"):
                self._private_mode(values, c == "h")
            else:
                self.warnings.add("unsupported private CSI")
            return
        if c in "LMST":
            n = min(n, self.rows)
        elif c in "@P":
            n = min(n, self.cols)
        if c in "Hf":
            row = values[0] if values else 1
            col = values[1] if len(values) > 1 else 1
            self._move(
                max(0, min(self.cols - 1, (col or 1) - 1)),
                max(0, min(self.rows - 1, (row or 1) - 1)),
            )
        elif c == "A":
            self._move(self.x, max(self.top, self.y - n))
        elif c == "B":
            self._move(self.x, min(self.bottom, self.y + n))
        elif c == "C":
            self._move(min(self.cols - 1, self.x + n), self.y)
        elif c == "D":
            self._move(max(0, self.x - n), self.y)
        elif c == "E":
            self._move(0, min(self.bottom, self.y + n))
        elif c == "F":
            self._move(0, max(self.top, self.y - n))
        elif c == "G":
            self._move(max(0, min(self.cols - 1, n - 1)), self.y)
        elif c == "d":
            self._move(self.x, max(0, min(self.rows - 1, n - 1)))
        elif c == "J":
            self._erase_display(values[0] if values else 0)
        elif c == "K":
            self._erase_line(values[0] if values else 0)
        elif c == "m":
            self._sgr(values if values else [0])
        elif c == "r":
            top = (values[0] if values else 1) or 1
            bottom = (values[1] if len(values) > 1 else self.rows) or self.rows
            if top < bottom <= self.rows:
                self.top, self.bottom = top - 1, bottom - 1
            self._move(0, 0)
        elif c == "L":
            self._insert_lines(n)
        elif c == "M":
            self._delete_lines(n)
        elif c == "S":
            for _ in range(n):
                self._scroll(1)
        elif c == "T":
            for _ in range(n):
                self._scroll(-1)
        elif c == "X":
            self._repair_edges(self.y, self.x, min(self.cols, self.x + n))
            for x in range(self.x, min(self.cols, self.x + n)):
                self._write_cell(x, self.y, " ", 1, erase=True)
        elif c == "P":
            self._erased.clear()
            self.charge(self.cols)
            row = self.cells[self.y]
            self._repair_edges(self.y, self.x, min(self.cols, self.x + n))
            del row[self.x : self.x + n]
            row.extend(Cell() for _ in range(self.cols - len(row)))
        elif c == "@":
            self._erased.clear()
            self.charge(self.cols)
            row = self.cells[self.y]
            self._repair_edges(self.y, self.x, self.x)
            row[self.x : self.x] = [Cell() for _ in range(n)]
            del row[self.cols :]
            if row[-1].width == 2:
                row[-1] = Cell()
        elif c == "s" and not values:
            self.csi_saved[self.alt_active] = SavedCursor(self.x, self.y)
        elif c == "u" and not values:
            cursor = self.csi_saved[self.alt_active]
            self._move(cursor.x, cursor.y)
        elif c == "b" and len(values) <= 1:
            if self.last_graphic == "":
                self.warnings.add("unsupported REP glyph")
            elif self.last_graphic is not None:
                for _ in range(n):
                    self._print(self.last_graphic)
        else:
            self.warnings.add("unsupported CSI")

    def _private_mode(self, values: list[int], on: bool) -> None:
        for v in values:
            if v in (1049, 1047, 47):
                if on != self.alt_active:
                    self.metrics["switches"] += 1
                    self._erased.clear()
                    self.pending_wrap = False
                if on and not self.alt_active:
                    self.alt_active = True
                    if v == 1049:
                        self.return_cursor = self._snapshot()
                    self.charge(self.cols * self.rows)
                    self.alternate = [[Cell() for _ in range(self.cols)] for _ in range(self.rows)]
                elif not on and self.alt_active:
                    self.alt_active = False
                    if v == 1049:
                        self._restore(self.return_cursor)
            elif v == 7:
                self.autowrap = on
                self.pending_wrap = False
            elif v == 25:
                self.cursor_visible = on
            elif v == 2026:
                self.warnings.add("synchronized output grouped by reads")
            elif v not in (1000, 1002, 1003, 1004, 1006, 2004, 1):
                self.warnings.add("unsupported private mode")

    # Painting ---------------------------------------------------------------
    def _move(self, x: int, y: int) -> None:
        self._flush_idle_move()
        self.x, self.y, self.pending_wrap = x, y, False
        self._moved_without_write = True

    def _flush_idle_move(self) -> None:
        if self._moved_without_write:
            self.metrics["idle_cursor_moves"] += 1
        self._moved_without_write = False

    def _linefeed(self) -> None:
        self.pending_wrap = False
        if self.y == self.bottom:
            self._scroll(1)
        elif self.y < self.rows - 1:
            self.y += 1

    def _scroll(self, direction: int) -> None:
        self.metrics["scrolls"] += 1
        self._erased.clear()
        cells = self.cells
        self.charge(self.cols + self.rows)
        region = cells[self.top : self.bottom + 1]
        if direction > 0:
            region = region[1:] + [[Cell() for _ in range(self.cols)]]
        else:
            region = [[Cell() for _ in range(self.cols)]] + region[:-1]
        cells[self.top : self.bottom + 1] = region

    def _insert_lines(self, n: int) -> None:
        self._erased.clear()
        if not self.top <= self.y <= self.bottom:
            return
        n = min(n, self.bottom - self.y + 1)
        self.charge((self.cols + self.rows) * n)
        cells = self.cells
        for _ in range(n):
            del cells[self.bottom]
            cells.insert(self.y, [Cell() for _ in range(self.cols)])

    def _delete_lines(self, n: int) -> None:
        self._erased.clear()
        if not self.top <= self.y <= self.bottom:
            return
        n = min(n, self.bottom - self.y + 1)
        self.charge((self.cols + self.rows) * n)
        cells = self.cells
        for _ in range(n):
            del cells[self.y]
            cells.insert(self.bottom, [Cell() for _ in range(self.cols)])

    def _erase_display(self, mode: int) -> None:
        if mode == 2:
            self._erased.clear()
            self.metrics["full_clears"] += 1
            for y in range(self.rows):
                for x in range(self.cols):
                    self._write_cell(x, y, " ", 1, erase=True, full=True)
        elif mode == 0:
            self._erase_line(0)
            for y in range(self.y + 1, self.rows):
                for x in range(self.cols):
                    self._write_cell(x, y, " ", 1, erase=True)
        elif mode == 1:
            self._erase_line(1)
            for y in range(0, self.y):
                for x in range(self.cols):
                    self._write_cell(x, y, " ", 1, erase=True)

        elif mode != 3:
            self.warnings.add("unsupported ED")

    def _erase_line(self, mode: int) -> None:
        if mode not in (0, 1, 2):
            self.warnings.add("unsupported EL")
            return
        start, end = (
            (self.x, self.cols) if mode == 0 else (0, self.x + 1) if mode == 1 else (0, self.cols)
        )
        self._repair_edges(self.y, start, end)
        for x in range(start, end):
            self._write_cell(x, self.y, " ", 1, erase=True)

    def _repair_edges(self, y, start, end):
        """Do not leave orphan halves when a span cuts a wide glyph.
        Structural repairs outside the explicit span are not extra writes.
        """
        row = self.cells[y]
        if start and row[start].width == 0:
            row[start - 1] = Cell()
        if end < self.cols and row[end].width == 0:
            row[end] = Cell()

    def _print(self, glyph: str) -> None:
        # None denotes no predecessor. An empty string marks uncertain REP.
        self.last_graphic = glyph if " " <= glyph <= "~" else ""
        width = 2 if unicodedata.east_asian_width(glyph) in ("W", "F") else 1
        if unicodedata.combining(glyph):
            x = self.x if self.pending_wrap else self.x - 1
            if x >= 0 and not self.cells[self.y][x].width:
                x -= 1
            if x >= 0:
                base = self.cells[self.y][x]
                require(len(base.glyph) < 64, "combining sequence limit exceeded")
                self._write_cell(x, self.y, base.glyph + glyph, base.width)
            return
        width = min(width, self.cols)
        graphics = self.g1_graphics if self.shift_graphics else self.g0_graphics
        if graphics and glyph in DEC_GRAPHICS:
            glyph = DEC_GRAPHICS[glyph]
        if not self.autowrap:
            width = min(width, self.cols - self.x)
        if self.pending_wrap or self.x + width > self.cols:
            self.x = 0
            self._linefeed()
        self._repair_edges(self.y, self.x, self.x + width)
        self._write_cell(self.x, self.y, glyph, width)
        if width == 2 and self.x + 1 < self.cols:
            self._write_cell(self.x + 1, self.y, "", 0)
        self.x += width
        if self.x >= self.cols:
            self.x = self.cols - 1
            self.pending_wrap = self.autowrap

    def _write_cell(
        self, x: int, y: int, glyph: str, width: int, erase: bool = False, full: bool = False
    ) -> None:
        """Track candidate restorations by glyph, separate from exact style equality."""
        if not (0 <= x < self.cols and 0 <= y < self.rows):
            return
        self._moved_without_write = False
        cell = self.cells[y][x]
        if erase:
            if self.blank.bg != self.attr.bg:
                self.blank = Cell(bg=self.attr.bg)
            new = self.blank
        else:
            new = self.attr.painted(glyph, width)
        self.charge(1)
        self.metrics["writes"] += 1
        key = (x, y)
        if cell == new:
            self.heat[y * self.cols + x] += 1
            self.metrics["unchanged"] += 1
        elif erase and not full and cell.glyph not in (" ", ""):
            self._erased[key] = (cell.glyph, self.now_ns)
        elif glyph != " " and key in self._erased:
            before, when = self._erased.pop(key)
            if before == glyph and self.now_ns - when <= self.rapid_ns:
                self.metrics["rapid"] += 1
        self.cells[y][x] = new

    def _sgr(self, values: list[int]) -> None:
        i = 0
        while i < len(values):
            v = values[i]
            if v == 0:
                self.attr = Cell()
            elif v == 1:
                self.attr.bold = True
            elif v == 2:
                self.attr.dim = True
            elif v in (3, 23):
                self.attr.italic = v == 3
            elif v in (8, 28):
                self.attr.hidden = v == 8
            elif v in (9, 29):
                self.attr.strike = v == 9
            elif v == 4:
                self.attr.underline = True
            elif v == 7:
                self.attr.reverse = True
            elif v == 22:
                self.attr.bold = self.attr.dim = False
            elif v == 24:
                self.attr.underline = False
            elif v == 27:
                self.attr.reverse = False
            elif 30 <= v <= 37:
                self.attr.fg = v - 30
            elif 90 <= v <= 97:
                self.attr.fg = v - 90 + 8
            elif 40 <= v <= 47:
                self.attr.bg = v - 40
            elif 100 <= v <= 107:
                self.attr.bg = v - 100 + 8
            elif v == 39:
                self.attr.fg = None
            elif v == 49:
                self.attr.bg = None
            elif v in (38, 48) and i + 1 < len(values):
                if values[i + 1] == 5 and i + 2 < len(values):
                    setattr(self.attr, "fg" if v == 38 else "bg", values[i + 2])
                    i += 2
                elif values[i + 1] == 2 and i + 4 < len(values):
                    r, g, b = values[i + 2 : i + 5]
                    setattr(self.attr, "fg" if v == 38 else "bg", (r, g, b))
                    i += 4
                else:
                    self.warnings.add("unsupported colour")
            else:
                self.warnings.add("unsupported SGR")
            i += 1
