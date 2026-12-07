"""N7/N8 log frame mapping, plus exception parsing for module-qualified custom exceptions."""
from backend.app.agent.tools import map_to_repo
from backend.app.ingestion.parsers.logs import exception_of

PATHS = {"src/itsdangerous/timed.py", "src/itsdangerous/url_safe.py", "src/app/utils.py"}


def test_other_machine_paths_suffix_match():                         # N8
    assert map_to_repo("/home/ci/app/src/app/utils.py", PATHS) == "src/app/utils.py"
    assert map_to_repo(r"C:\build\src\app\utils.py", PATHS) == "src/app/utils.py"


def test_site_packages_frame_maps_when_repo_is_that_package():
    assert map_to_repo("/v/lib/python3.12/site-packages/itsdangerous/timed.py", PATHS) == "src/itsdangerous/timed.py"
    assert map_to_repo("C:/b/venv/Lib/site-packages/itsdangerous/url_safe.py", PATHS) == "src/itsdangerous/url_safe.py"


def test_third_party_frames_stay_external():                         # N7
    assert map_to_repo("/v/site-packages/requests/utils.py", PATHS) is None   # same file name, other package
    assert map_to_repo("/v/site-packages/six.py", PATHS) is None
    assert map_to_repo("/usr/lib/python3.12/json/decoder.py", PATHS) is None


def test_exception_line_parsing():
    assert exception_of("x\nValueError: bad value") == ("ValueError", "bad value")
    assert exception_of("itsdangerous.exc.SignatureExpired: Signature age 3700 > 3600 seconds")[0] \
        == "itsdangerous.exc.SignatureExpired"
    assert exception_of("2026-12-07 10:00:00 INFO webapp.auth: ok") == (None, None)
