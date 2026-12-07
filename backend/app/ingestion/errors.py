class IngestError(Exception):
    """Raised for invalid sources. `status_code` maps to the HTTP response when raised synchronously."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message
