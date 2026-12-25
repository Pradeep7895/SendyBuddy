"""Serialize access to a single account's non-thread-safe Google HTTP clients."""
from functools import wraps


def serialized(method):
    @wraps(method)
    def call(self, *args, **kwargs):
        with self.provider_lock:
            return method(self, *args, **kwargs)
    return call
