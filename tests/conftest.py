import os

# Settings are read at import time; tests that touch the DB/app need these. Pure unit tests do not use the DB.
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-123")
os.environ.setdefault("DATABASE_URL", "postgresql://test:test@localhost/test")
