import time


def wait_until(qapp, condition, timeout=8.0):
    """Run the Qt event loop until `condition()` is true."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.005)


def press(win, menu, label):
    win.open_menu(menu)
    for _ in range(3):
        for b in win.softkeys.buttons:
            if b.property("key_label") == label:
                b.click()
                return
        win.softkeys.more.click()
    raise AssertionError(f"{label} not found in {menu}")
