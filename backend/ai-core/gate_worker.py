"""Asynchronous gate API worker - dry run only."""

from concurrent.futures import ThreadPoolExecutor
from gate_api_client import send_gate_event


class GateWorker:

    def __init__(self, sender=send_gate_event):
        self.sender = sender
        self.executor = ThreadPoolExecutor(max_workers=1)
        self.future = None
        self.event = None
        self.session = None

    @property
    def busy(self):
        return self.future is not None

    def submit(self, event, confidence, session):
        if self.busy:
            return False

        self.event = dict(event)
        self.session = session

        self.future = self.executor.submit(
            self.sender,
            self.event,
            confidence
        )

        return True

    def poll(self):
        if not self.busy or not self.future.done():
            return None

        result = {
            "event": self.event,
            "session": self.session,
            "response": None,
            "error": None
        }

        try:
            result["response"] = self.future.result()
        except Exception as exc:
            result["error"] = type(exc).__name__
        finally:
            self.future = None
            self.event = None
            self.session = None

        return result

    def shutdown(self):
        self.executor.shutdown(wait=True)
