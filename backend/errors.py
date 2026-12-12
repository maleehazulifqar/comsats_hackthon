class AppError(Exception):
    """Expected, user-facing error. The UI shows `msg` in a friendly message box."""

    def __init__(self, msg, code=400):
        super().__init__(msg)
        self.msg = msg
        self.code = code
