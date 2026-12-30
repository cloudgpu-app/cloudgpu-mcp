class CloudGPUError(RuntimeError):
    """`code` is stable and safe to log. `message` is the server's explanation, kept out of str()."""

    def __init__(self, code, status=None, message=None, retry_after=None):
        self.code, self.status, self.message, self.retry_after = code, status, message, retry_after
        super().__init__(code)  # Never include response bodies, keys or signed URLs.
