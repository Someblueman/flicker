"""Synthetic oracle, originally run with Hydra's unmodified vt.py."""

CASES = [
    (b"\x1b[1;7H8", (1, 0, 0, 0)),
    (b"\rJobs: 8", (7, 6, 0, 0)),
    (b"\r\x1b[2KJobs: 8", (87, 75, 0, 5)),
    (b"\x1b[2J\x1b[HJobs: 8", (1927, 1915, 1, 0)),
]

if __name__ == "__main__":
    from vt import Screen

    grids = []
    for update, expected in CASES:
        screen = Screen(80, 24)
        screen.feed(b"Jobs: 7")
        screen.new_frame()
        before = screen.metrics.copy()
        screen.now_ns = 10_000_000
        screen.feed(update)
        screen.new_frame()
        observed = tuple(
            screen.metrics[k] - before[k]
            for k in ("writes", "identical_rewrites", "full_clears", "blinks")
        )
        print(observed)
        assert observed == expected
        assert (screen.x, screen.y, screen.cursor_visible) == (7, 0, True)
        assert "".join(c.glyph for c in screen.cells[0]).rstrip() == "Jobs: 8"
        grids.append(
            [tuple(getattr(c, k) for k in c.__slots__) for row in screen.cells for c in row]
        )
    assert all(grid == grids[0] for grid in grids)
