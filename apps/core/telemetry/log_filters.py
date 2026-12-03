import logging


class WithoutTraceback(logging.Filter):
    """A failed send is expected on a network that blocks PostHog, not a
    fault to debug: the PostHog library logs it with the whole traceback,
    which this keeps to its one-line message."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.exc_info = None
        record.exc_text = None
        return True
