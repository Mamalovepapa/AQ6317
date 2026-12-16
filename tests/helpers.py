import time


def wait_until(qapp, condition, timeout=8.0):
    """Run the Qt event loop until `condition()` is true."""
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        qapp.processEvents()
        time.sleep(0.005)
