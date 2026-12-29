"""POSIX PTY capture. Only the slave's settings are changed."""

import errno
import fcntl
import os
import selectors
import signal
import struct
import subprocess
import termios
import time

from .limits import MAX_READ, Invalid, require
from .trace import Session, header


def set_size(fd, dimensions):
    cols, rows = dimensions
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


def no_echo(fd):
    attrs = termios.tcgetattr(fd)
    mask = termios.ECHO | termios.ECHONL
    if attrs[3] & mask:
        attrs[3] &= ~mask
        termios.tcsetattr(fd, termios.TCSANOW, attrs)


def controlling_terminal():
    # Popen has already called setsid() and duplicated the slave onto fd 0.
    fcntl.ioctl(0, termios.TIOCSCTTY, 0)


def launch(slave, command, dimensions):
    set_size(slave, dimensions)
    no_echo(slave)
    env = dict(os.environ, TERM="xterm-256color")
    for key in ("LINES", "COLUMNS"):
        env.pop(key, None)
    try:
        return subprocess.Popen(
            command,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            preexec_fn=controlling_terminal,
            env=env,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        raise Invalid("launch failed") from None


def stop(child):
    # Keep the leader unreaped until the last group signal so its ID cannot be reused.
    if child.returncode is None:
        try:
            os.killpg(child.pid, signal.SIGTERM)
            time.sleep(0.08)
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return child.wait(timeout=2)


class Driver:
    def __init__(self, master, session, timeout_ns):
        self.fd = master
        self.session = session
        self.start = time.monotonic_ns()
        self.timeout = timeout_ns
        self.eof = False
        self.sent_at = None
        os.set_blocking(master, False)

    def now(self):
        return time.monotonic_ns() - self.start

    def pump(self, until, data=None):
        """Read once and optionally advance a pending write, within a deadline."""
        timeout = max(0, (until - self.now()) / 1e9)
        with selectors.DefaultSelector() as selector:
            mask = selectors.EVENT_READ
            if data:
                mask |= selectors.EVENT_WRITE
            selector.register(self.fd, mask)
            ready = selector.select(timeout)
        if not ready:
            return 0
        mask = ready[0][1]
        if mask & selectors.EVENT_READ:
            try:
                block = os.read(self.fd, MAX_READ)
            except BlockingIOError:
                return 0
            except OSError as exc:
                if exc.errno != errno.EIO:
                    raise
                block = b""
            if not block:
                self.eof = True
                return 0
            self.session.event("output", self.now(), block)
        if data and mask & selectors.EVENT_WRITE:
            try:
                no_echo(self.fd)
                written = os.write(self.fd, data)
                self.sent_at = self.session.analysis.screen.metrics["writes"]
                return written
            except BlockingIOError:
                pass
        return 0

    def check(self, action):
        require(not self.eof, "unexpected EOF during " + action)
        require(self.now() < self.timeout, "timeout during " + action)

    def step(self, action, value):
        self.check(action)
        screen = self.session.analysis.screen
        if action == "wait_for":
            while True:
                fresh = self.sent_at is None or screen.metrics["writes"] > self.sent_at
                if fresh:
                    screen.charge(screen.cols * screen.rows)
                    if value in screen.text():
                        self.sent_at = None
                        return
                self.check(action)
                self.pump(self.timeout)
        elif action == "observe_ms":
            until = self.now() + value * 1_000_000
            while self.now() < until:
                self.check(action)
                self.pump(min(until, self.timeout))
            self.check(action)
        elif action == "send":
            data = memoryview(value.encode())
            while data:
                self.check(action)
                data = data[self.pump(self.timeout, data) :]
        else:
            if action == "phase" and self.sent_at is not None:
                require(
                    screen.metrics["writes"] > self.sent_at,
                    "no paint after input before phase change",
                )
                self.sent_at = None
            if action == "resize":
                set_size(self.fd, value)
            self.session.event(action, self.now(), value)

    def run(self, steps):
        for step in steps or ():
            self.step(*next(iter(step.items())))
        while not self.eof and self.now() < self.timeout:
            self.pump(self.timeout)
        if not self.eof:
            require(steps is None, "timeout waiting for exit")
            return "duration"
        return "exit"


def capture(command, dimensions, timeout_ns, steps=None, budgets=None, required=None, **timing):
    session = Session(header(dimensions, budgets=budgets, required=required, **timing))
    master, slave = os.openpty()
    child = driver = None
    reason = "failure"
    status = error = None
    try:
        try:
            child = launch(slave, command, dimensions)
        finally:
            os.close(slave)
        driver = Driver(master, session, timeout_ns)
        reason = driver.run(steps)
        if reason == "exit":
            remaining = max(0, (timeout_ns - driver.now()) / 1e9)
            try:
                status = child.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                if steps is not None:
                    raise Invalid("timeout waiting for exit") from None
                reason = "duration"
            require(status in (None, 0), "unexpected child failure")
    except Invalid as exc:
        error = str(exc)
    except KeyboardInterrupt:
        error = "interrupted"
    except (OSError, termios.error):
        error = "PTY operation failed"
    finally:
        ns = driver.now() if driver else 0
        try:
            if child is not None:
                status = stop(child)
        finally:
            os.close(master)
    try:
        return session, session.finish(ns, reason, status, error)
    except Invalid as exc:
        return session, session.finish(ns, reason, status, str(exc))
