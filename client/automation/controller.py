"""
Thread-safe bridge between the CustomTkinter GUI (main thread) and the
Playwright automation engine, which owns its own background thread and
asyncio event loop (Playwright's async API and Tkinter's mainloop can't
share a thread).

The GUI only ever talks to `AutomationController`:
- `start(run_config)` / `stop()` / `pause()` / `resume()`
- `confirm_manual_step()` - user clicked "I've Logged In" / "I've solved
  the CAPTCHA / entered the OTP"
- `provide_manual_answer(request_id, answer)` - user answered an
  unrecognized screening question
- `poll_events()` - called from a Tkinter `after()` loop to drain
  progress/log/error events produced by the bot
"""

from __future__ import annotations

import asyncio
import threading
from queue import Empty, Queue

from automation.naukri_bot import NaukriBot
from utils.logger import get_logger

logger = get_logger(__name__)


class AutomationController:
    def __init__(self, api=None):
        # Backend ApiClient (licensing / quota / AI proxy); handed to
        # every NaukriBot. The run-authorization call happens inside the
        # bot's own thread so neither the GUI nor the scheduler blocks
        # on the network.
        self.api = api
        self._thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._bot: NaukriBot | None = None

        self.status_queue: "Queue[dict]" = Queue()

        self._manual_step_event: asyncio.Event | None = None
        self._stop_event: asyncio.Event | None = None
        self._pause_event: asyncio.Event | None = None

        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def start(self, run_config: dict) -> bool:
        if self._running:
            logger.warning("Automation already running; ignoring start request")
            return False
        self._thread = threading.Thread(target=self._thread_main, args=(run_config,), daemon=True)
        self._thread.start()
        return True

    def _thread_main(self, run_config: dict) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        self._manual_step_event = asyncio.Event()
        self._stop_event = asyncio.Event()
        self._pause_event = asyncio.Event()
        self._pause_event.set()  # start unpaused
        self._running = True

        try:
            self._loop.run_until_complete(self._run_bot(run_config))
        except Exception as exc:
            logger.exception("Automation thread crashed")
            self.status_queue.put({"type": "error", "message": str(exc)})
        finally:
            self._running = False
            self._bot = None
            pending = asyncio.all_tasks(loop=self._loop) if not self._loop.is_closed() else []
            for task in pending:
                task.cancel()
            self._loop.close()

    async def _run_bot(self, run_config: dict) -> None:
        self._bot = NaukriBot(
            run_config=run_config,
            emit=self.status_queue.put,
            stop_event=self._stop_event,
            pause_event=self._pause_event,
            manual_step_event=self._manual_step_event,
            loop=self._loop,
            api=self.api,
        )
        await self._bot.run()

    def poll_events(self) -> list[dict]:
        events = []
        while True:
            try:
                events.append(self.status_queue.get_nowait())
            except Empty:
                break
        return events

    def stop(self) -> None:
        if self._loop and self._stop_event and self._running:
            self._loop.call_soon_threadsafe(self._stop_event.set)
            self._loop.call_soon_threadsafe(self._pause_event.set)  # unblock if paused

    def pause(self) -> None:
        if self._loop and self._pause_event and self._running:
            self._loop.call_soon_threadsafe(self._pause_event.clear)

    def resume(self) -> None:
        if self._loop and self._pause_event and self._running:
            self._loop.call_soon_threadsafe(self._pause_event.set)

    def confirm_manual_step(self) -> None:
        if self._loop and self._manual_step_event and self._running:
            self._loop.call_soon_threadsafe(self._manual_step_event.set)

    def provide_manual_answer(self, request_id: str, answer: str) -> None:
        if self._bot:
            self._bot.provide_manual_answer(request_id, answer)

    def join(self, timeout: float | None = None) -> None:
        """Blocks until the background automation thread exits (or
        `timeout` elapses). Call after stop() when the caller needs the
        browser/Playwright cleanup to actually finish - e.g. the GUI's
        window-close handler, so the process doesn't start tearing down
        the interpreter while the background thread is still mid-async
        -cleanup (observed to corrupt Playwright's connection state and
        print a spurious traceback on exit otherwise)."""
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout)
