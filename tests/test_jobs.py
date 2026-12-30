"""Test running of jobs."""

from __future__ import annotations

import email.utils
import ftplib
import importlib.util
import logging
import os
import socket
import ssl
import struct
import subprocess
import sys
import threading
import traceback
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, ClassVar, cast

import pytest
import yaml
from httpx2 import HTTPStatusError
from requests import HTTPError

from tests.conftest import close_ssdb_storage
from webchanges import __user_agent__
from webchanges.config import CommandConfig
from webchanges.handler import JobState, Snapshot
from webchanges.jobs import (
    BrowserJob,
    BrowserResponseError,
    Job,
    JobBase,
    NotModifiedError,
    ShellJob,
    TransientHTTPError,
    UrlJob,
)
from webchanges.jobs._base import DEPRECATED_DIRECTIVES, replace_deprecated_directives
from webchanges.jobs._browser import _proxy_settings
from webchanges.jobs._exceptions import EMPTY_RESPONSE_STATUS_CODE
from webchanges.jobs._shell import _add_python_verbosity, _logger_verbosity
from webchanges.jobs._url import (
    RETRY_AFTER_MAX,
    RETRY_BACKOFF_MAX,
    retry_after_seconds,
    weak_dh_requests_adapter,
)
from webchanges.main import Urlwatch
from webchanges.storage import SsdbSQLite3Storage, YamlConfigStorage, YamlJobsStorage, _Config
from webchanges.util import SettingError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from contextlib import ExitStack
    from unittest.mock import Mock

    import pytest_mock

playwright_is_installed = importlib.util.find_spec('playwright') is not None
if playwright_is_installed:
    from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
else:
    PlaywrightTimeoutError = Exception

# Checks that curl_cffi actually imports, not just that it is installed: on Windows free-threaded Python 3.15t its
# compiled extension fails to load ('DLL load failed while importing _wrapper'), which webchanges handles like a
# missing package.
try:
    importlib.import_module('curl_cffi.requests')
    curl_cffi_is_installed = True
except ImportError:
    curl_cffi_is_installed = False

here = Path(__file__).parent
data_path = here.joinpath('data')


def is_connected() -> bool:
    """Check if connected to Internet."""
    try:
        # connect to the host -- tells us if the host is actually reachable
        sock = socket.create_connection(('connectivitycheck.gstatic.com', 80))
        if sock is not None:
            sock.close()
        return True
    except OSError:
        pass
    return False


connection_required = cast(
    'Callable[[Callable], Callable]', pytest.mark.skipif(not is_connected(), reason='no Internet connection')
)
py_latest_only = cast(
    'Callable[[Callable], Callable]',
    pytest.mark.skipif(
        sys.version_info < (3, 15),
        reason='Latest python only (time consuming)',
    ),
)
playwright_required = cast(
    'Callable[[Callable], Callable]', pytest.mark.skipif(not playwright_is_installed, reason='Playwright not installed')
)

TEST_JOBS: list[tuple[dict[str, Any], str | bytes]] = [
    (
        {
            'url': 'https://www.google.com/',
            'note': 'Google with no name (grab title)',
            'cookies': {'X-test': 'test'},
            'encoding': 'ascii',
            'headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/141.0.0.0 Safari/537.36'
            },
            'ignore_cached': True,
            'ignore_connection_errors': False,
            'ignore_dh_key_too_small': False,  # as of Jan25 weak cyphers no longer supported
            'ignore_http_error_codes': 200,
            'ignore_timeout_errors': False,
            'ignore_too_many_redirects': False,
            'method': 'GET',
            'no_redirects': False,
            'ssl_no_verify': False,
            'timeout': 0,
            'user_visible_url': 'https://www.google.com/',
        },
        'Google',
    ),
    (
        {
            'url': 'https://www.cloudflare.com/cdn-cgi/trace',
            'note': 'Cloudflare with requests',
            'headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
                'Chrome/118.0.0.0 Safari/537.36'
            },
            'http_client': 'requests',
            'filter': [{'keep_lines_containing': 'h='}],
            'timeout': 0,
        },
        'h=www.cloudflare.com',
    ),
    (
        {
            'url': 'https://www.google.com/',
            'name': 'testing url job with use_browser and Playwright',
            'use_browser': True,
            'block_elements': ['stylesheet', 'font', 'image', 'media'],
            'cookies': {'X-test': '', 'X-test-2': ''},
            'headers': {'Accept-Language': 'en-US,en'},
            'init_script': "Object.defineProperty(navigator, 'webdriver', { get: () => undefined });",
            'ignore_https_errors': False,
            'switches': ['--window-size=1298,1406'],
            'timeout': 60,
            'user_visible_url': 'https://www.google.com/',
            'wait_for_navigation': 'https://www.google.com/*',
            'wait_until': 'load',
        },
        'Google',
    ),
    (
        {
            'url': 'https://postman-echo.com/post',
            'name': 'testing POST url job without use_browser',
            'data': {'fieldname': 'fieldvalue'},
        },
        '"json":{"fieldname":"fieldvalue"}',
    ),
    (
        {
            'url': 'https://postman-echo.com/post',
            'name': 'testing POST url job with use_browser and Playwright',
            'use_browser': True,
            'data': {'fieldname': 'fieldvalue'},
        },
        '"form":{"fieldname":"fieldvalue"}',  # parsed by the server as sent with its Content-Type
    ),
    (
        {
            'url': data_path.joinpath('file-test.txt').as_uri(),
        },
        'This is text\n',
    ),
    (
        {
            'url': data_path.joinpath('file-test.txt').as_uri(),
            'filter': [{'pdf2text': {}}],
        },
        b'This is text\n',
    ),
    (
        {
            'command': 'echo test echo command',
        },
        'test echo command',
    ),
]
# These dicts are shared by every test parametrized over them: a test must never mutate one in place (copy first,
# e.g. `job_data = job_data | {...}`), or it pollutes other tests when pytest-randomly reorders the run.
ALL_JOB_TYPES: list[dict[str, str | bool]] = [
    {},
    {'use_browser': True},
]
if importlib.util.find_spec('requests') is not None:
    ALL_JOB_TYPES.append({'http_client': 'requests'})


def job_type_str(v: dict[str, Any]) -> str:
    return 'BrowserJob' if v.get('use_browser') else f'UrlJob-{v.get("http_client", "httpx2")}'


def new_command_config(config_file: Path, jobs_file: Path, hooks_file: Path) -> CommandConfig:
    """Create a new command config (in-memory ssdb)."""
    return CommandConfig(
        args=[],
        config_path=here,
        config_file=config_file,
        jobs_def_file=jobs_file,
        hooks_def_file=hooks_file,
        ssdb_file=':memory:',  # ty:ignore[invalid-argument-type]
    )


def test_check_429_transient_error(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """Check for 429 Too Many Requests response, which should raise a TransientError."""
    job = JobBase.unserialize({'url': 'https://www.google.com/'})

    # Process the job for the first time
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()

        # Create a mock response object
        mock_response = mocker.Mock()
        mock_response.status_code = 429
        mock_response.reason_phrase = 'Too Many Requests'
        mock_response.url = 'https://example.com/too-many-requests'
        mock_response.request = mocker.Mock()
        mock_response.text = 'Rate limit exceeded'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}

        # Mock the httpx2 client's request method to return our mock response
        mocker.patch('httpx2.Client.request', return_value=mock_response)

        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)
        job_state.load()

        job_state.process()

    # 4. Assert that a TransientError was raised and handled
    assert isinstance(job_state.exception, TransientHTTPError)
    assert '429 Client Error: Too Many Requests' in str(job_state.exception)
    assert job_state.error_ignored is False
    assert job_state.new_data == job_state.old_data


def test_check_429_transient_error_requests(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """Check for 429 Too Many Requests response, which should raise a TransientError."""
    job = JobBase.unserialize({'url': 'https://www.google.com/', 'http_client': 'requests'})

    # Process the job for the first time
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()

        ###########################################################################################################
        # Create a mock response object
        mock_response = mocker.Mock()
        mock_response.status_code = 429
        mock_response.reason = 'Too Many Requests'
        mock_response.url = 'https://example.com/too-many-requests'
        mock_response.request = mocker.Mock()
        mock_response.text = 'Rate limit exceeded'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}

        # Mock the requests Session's request method to return our mock response
        mocker.patch('requests.sessions.Session.request', return_value=mock_response)

        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)
        job_state.load()

        job_state.process()

    # 4. Assert that a TransientError was raised and handled
    assert isinstance(job_state.exception, TransientHTTPError)
    assert '429 Client Error: Too Many Requests' in str(job_state.exception)
    assert job_state.error_ignored is False
    assert job_state.new_data == job_state.old_data


@pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed')
def test_check_429_transient_error_curl_cffi(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """Check for 429 Too Many Requests response with curl_cffi backend, which should raise a TransientError."""
    job = JobBase.unserialize({'url': 'https://www.google.com/', 'http_client': 'curl_cffi'})

    # Process the job for the first time
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()

        ###########################################################################################################
        # Create a mock response object
        mock_response = mocker.Mock()
        mock_response.status_code = 429
        mock_response.reason = 'Too Many Requests'
        mock_response.url = 'https://example.com/too-many-requests'
        mock_response.request = mocker.Mock()
        mock_response.text = 'Rate limit exceeded'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}

        # Mock the curl_cffi Session's request method to return our mock response
        mocker.patch('curl_cffi.requests.Session.request', return_value=mock_response)

        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)
        job_state.load()

        job_state.process()

    # 4. Assert that a TransientError was raised and handled
    assert isinstance(job_state.exception, TransientHTTPError)
    assert '429 Client Error: Too Many Requests' in str(job_state.exception)
    assert job_state.error_ignored is False
    assert job_state.new_data == job_state.old_data


def test_empty_as_error(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """With empty_as_error, an empty response raises a TransientHTTPError (status code 999).

    The last non-empty snapshot is preserved, so a later restoration of the same content shows as unchanged.
    """
    job = JobBase.unserialize({'url': 'https://www.example.com/', 'empty_as_error': True})

    # Create a mock response object returning valid content
    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mock_response.text = 'value: 1'
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    # First run: the content is saved as the snapshot
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == 'value: 1'
        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)

    # Second run: the empty response is treated as an error and the old data is preserved
    mock_response.text = ''
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.exception.status_code == 999
        assert 'empty_as_error' in str(job_state.exception)
        assert job_state.error_ignored is False
        assert job_state.old_data == 'value: 1'
        job_state.save()  # on error, save() retains the old data in the snapshot
        ssdb_storage._copy_temp_to_permanent(delete=True)

    # Third run: the content is restored unchanged, so it matches the last non-empty snapshot (no change to report)
    mock_response.text = 'value: 1'
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == job_state.old_data == 'value: 1'


def test_empty_as_error_error_ignored(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """The error raised by empty_as_error (status code 999) can be silenced with ignore_http_error_codes."""
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'empty_as_error': True, 'ignore_http_error_codes': 999}
    )

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mock_response.text = ''
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.error_ignored is True


def test_empty_as_error_not_ignored_by_ignore_connection_errors(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """ignore_connection_errors does not silence the error raised by empty_as_error.

    The server did respond, so an empty response is not a connection problem.
    """
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'empty_as_error': True, 'ignore_connection_errors': True}
    )

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mock_response.text = ''
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.error_ignored is False

    # ...while a genuine transient HTTP error still is silenced by it.
    assert job.ignore_error(TransientHTTPError('503 Server Error', status_code=503)) is True


def test_empty_as_error_whitespace_only(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """Check that a whitespace-only response counts as empty."""
    job = JobBase.unserialize({'url': 'https://www.example.com/', 'empty_as_error': True})

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mock_response.text = '   \n\n  '
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.exception.status_code == 999


def test_empty_response_without_empty_as_error(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """Check that without empty_as_error an empty response is accepted as valid (empty) content."""
    job = JobBase.unserialize({'url': 'https://www.example.com/'})

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mock_response.text = ''
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == ''


def test_empty_as_error_after_filtering(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """With empty_as_error, a response the filters leave empty also raises a TransientHTTPError (999).

    E.g. a page that did not render fully. The last non-empty snapshot is preserved, so a later restoration of the same
    content shows as unchanged.
    """
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'empty_as_error': True, 'filters': [{'keep_lines_containing': 'value'}]}
    )

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mock_response.text = 'header\nvalue: 1\nfooter'
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    # First run: the filtered content is saved as the snapshot
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == 'value: 1'
        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)

    # Second run: the filters leave nothing, which is treated as an error and the old data is preserved
    mock_response.text = 'header\nfooter'
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.exception.status_code == 999
        assert 'after filtering' in str(job_state.exception)
        assert job_state.error_ignored is False
        assert job_state.old_data == 'value: 1'
        job_state.save()  # on error, save() retains the old data in the snapshot
        ssdb_storage._copy_temp_to_permanent(delete=True)

    # Third run: the content is restored unchanged, so it matches the last non-empty snapshot (no change to report)
    mock_response.text = 'header\nvalue: 1\nfooter'
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == job_state.old_data == 'value: 1'


def test_empty_as_error_ignore(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """empty_as_error: ignore ignores the error for an empty (or filtered-to-empty) response only.

    Such an error is neither reported nor counted towards max_tries; other errors are not ignored.
    """
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'empty_as_error': 'ignore', 'filters': [{'keep_lines_containing': 'value'}]}
    )

    mock_response = mocker.Mock()
    mock_response.status_code = 200
    mock_response.url = 'https://www.example.com/'
    mock_response.history = []
    mock_response.headers = {'Content-Type': 'text/plain'}
    mocker.patch('httpx2.Client.request', return_value=mock_response)

    for text in ('', 'header\nfooter'):
        mock_response.text = text
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            assert isinstance(job_state.exception, TransientHTTPError)
            assert job_state.exception.status_code == 999
            assert job_state.error_ignored is True
            assert job_state.tries == 0

    mock_response.status_code = 503
    mock_response.reason_phrase = 'Service Unavailable'
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.exception.status_code == 503
        assert job_state.error_ignored is False


def test_command_job_empty_as_error_ignore(ssdb_storage: SsdbSQLite3Storage) -> None:
    """empty_as_error: ignore also silences command jobs, which have no ignore_http_error_codes directive."""
    job = JobBase.unserialize({'command': f'"{sys.executable}" -c "pass"', 'empty_as_error': 'ignore'})

    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, TransientHTTPError)
        assert job_state.exception.status_code == 999
        assert job_state.error_ignored is True


def test_empty_as_error_invalid_value() -> None:
    """Check that empty_as_error only accepts true, false and 'ignore'."""
    with pytest.raises(ValueError, match='empty_as_error'):
        JobBase.unserialize({'url': 'https://www.example.com/', 'empty_as_error': 'yes'})


def test_command_job_empty_as_error(ssdb_storage: SsdbSQLite3Storage) -> None:
    """With empty_as_error, a command job with no output raises a TransientHTTPError (status code 999).

    The last non-empty snapshot is preserved, so a later restoration of the same output shows as unchanged.
    """
    print_job = JobBase.unserialize({'command': f'"{sys.executable}" -c "print(\'value: 1\')"', 'empty_as_error': True})
    # Same guid (i.e. same snapshot) as print_job, but producing no output at all.
    silent_job = JobBase.unserialize({'command': 'this is replaced below', 'empty_as_error': True})
    silent_job.command = f'"{sys.executable}" -c "pass"'
    silent_job.guid = print_job.guid
    # ...and one producing whitespace only, which also counts as empty.
    newline_job = JobBase.unserialize({'command': 'this is replaced below', 'empty_as_error': True})
    newline_job.command = f'"{sys.executable}" -c "print()"'
    newline_job.guid = print_job.guid

    # First run: the output is saved as the snapshot
    with JobState(ssdb_storage, print_job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == 'value: 1\n'
        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)

    # Second and third runs: the empty output is treated as an error and the old data is preserved
    for job in (silent_job, newline_job):
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            assert isinstance(job_state.exception, TransientHTTPError)
            assert job_state.exception.status_code == 999
            assert 'empty_as_error' in str(job_state.exception)
            assert job_state.error_ignored is False  # command jobs have no ignore_http_error_codes directive
            assert job_state.old_data == 'value: 1\n'
            job_state.save()  # on error, save() retains the old data in the snapshot
            ssdb_storage._copy_temp_to_permanent(delete=True)

    # Fourth run: the output is restored unchanged, so it matches the last non-empty snapshot (no change to report)
    with JobState(ssdb_storage, print_job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == job_state.old_data == 'value: 1\n'


def test_command_job_empty_output_without_empty_as_error(ssdb_storage: SsdbSQLite3Storage) -> None:
    """Check that without empty_as_error a command producing no output is accepted as valid (empty) content."""
    job = JobBase.unserialize({'command': f'"{sys.executable}" -c "pass"'})

    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert job_state.new_data == ''


@pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed')
def test_curl_cffi_impersonate_passthrough(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """Verify the impersonate directive is passed to curl_cffi.requests.Session, defaulting to 'chrome'."""
    captured: dict[str, object] = {}

    def fake_session(**kwargs: object) -> Mock:
        captured.update(kwargs)
        instance = mocker.MagicMock()
        instance.__enter__ = lambda self: self
        instance.__exit__ = lambda self, *a: None
        mock_response = mocker.Mock()
        mock_response.status_code = 200
        mock_response.reason = 'OK'
        mock_response.url = 'https://example.com/'
        mock_response.text = 'ok'
        mock_response.content = b'ok'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}
        mock_response.encoding = 'utf-8'
        instance.request.return_value = mock_response
        return instance

    mocker.patch('curl_cffi.requests.Session', side_effect=fake_session)

    # Default impersonate
    job = JobBase.unserialize({'url': 'https://example.com/', 'http_client': 'curl_cffi'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert captured.get('impersonate') == 'chrome'

    # Explicit impersonate
    captured.clear()
    job = JobBase.unserialize({'url': 'https://example.com/', 'http_client': 'curl_cffi', 'impersonate': 'safari17_0'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert captured.get('impersonate') == 'safari17_0'


def test_httpx_http_version_passthrough(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """Verify http_version=v1 forces http2=False on httpx2.Client, and v2 forces http2=True."""
    captured: dict[str, object] = {}

    def fake_client(**kwargs: object) -> Mock:
        captured.update(kwargs)
        instance = mocker.MagicMock()
        instance.__enter__ = lambda self: self
        instance.__exit__ = lambda self, *a: None
        mock_response = mocker.Mock()
        mock_response.status_code = 200
        mock_response.reason_phrase = 'OK'
        mock_response.url = 'https://example.com/'
        mock_response.text = 'ok'
        mock_response.content = b'ok'
        mock_response.history = []
        mock_response.is_redirect = False
        mock_response.headers = {'Content-Type': 'text/plain'}
        mock_response.encoding = 'utf-8'
        instance.request.return_value = mock_response
        return instance

    mocker.patch('httpx2.Client', side_effect=fake_client)

    job = JobBase.unserialize({'url': 'https://example.com/', 'http_version': 'v1'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert captured.get('http1') is True
    assert captured.get('http2') is False

    if importlib.util.find_spec('h2') is not None:
        captured.clear()
        job = JobBase.unserialize({'url': 'https://example.com/', 'http_version': 'v2'})
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
        assert captured.get('http2') is True


def test_httpx_http_version_invalid(ssdb_storage: SsdbSQLite3Storage) -> None:
    """http_version=v3 with httpx2 should raise ValueError at retrieve time."""
    job = JobBase.unserialize({'url': 'https://example.com/', 'http_version': 'v3'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert isinstance(job_state.exception, ValueError)
    assert 'http_version' in str(job_state.exception)


@pytest.mark.parametrize('http_client', ['httpx2', 'httpx'])
def test_http_client_httpx_alias(ssdb_storage: SsdbSQLite3Storage, http_client: str) -> None:
    """'http_client: httpx' is an alias of 'httpx2': both select the httpx2 (or httpx) client."""
    job = JobBase.unserialize({'url': 'https://example.com/', 'http_client': http_client})
    assert isinstance(job, UrlJob)
    with JobState(ssdb_storage, job) as job_state:
        assert job._select_http_client(job_state) == job._retrieve_httpx2
    assert job_state._http_client_used == 'httpx2'


@pytest.mark.parametrize(
    ('http_client', 'job_headers', 'expected'),
    [
        pytest.param(
            'curl_cffi',
            None,
            None,
            marks=pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed'),
        ),
        pytest.param(
            'curl_cffi',
            {'User-Agent': 'mine'},
            'mine',
            marks=pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed'),
        ),
        ('httpx2', None, __user_agent__),
        ('requests', None, __user_agent__),
    ],
)
def test_default_user_agent_per_http_client(
    mocker: pytest_mock.MockerFixture, http_client: str, job_headers: dict[str, str] | None, expected: str | None
) -> None:
    """The default User-Agent is not sent with curl_cffi, which sends the impersonated browser's; a job's is kept."""
    retrieve = mocker.patch.object(UrlJob, f'_retrieve_{http_client}', return_value=('ok', '', 'text/plain'))
    job_data: dict[str, Any] = {'url': 'https://example.com/', 'http_client': http_client}
    if job_headers:
        job_data['headers'] = job_headers
    job = JobBase.unserialize(job_data)
    with JobState(None, job) as job_state:  # ty:ignore[invalid-argument-type]
        job.retrieve(job_state)
    assert retrieve.call_args.kwargs['headers'].get('User-Agent') == expected


def test_http_version_invalid_with_requests(ssdb_storage: SsdbSQLite3Storage) -> None:
    """http_version with http_client: requests should raise ValueError at retrieve time."""
    job = JobBase.unserialize({'url': 'https://example.com/', 'http_client': 'requests', 'http_version': 'v1'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert isinstance(job_state.exception, ValueError)
    assert 'http_version' in str(job_state.exception)


@pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed')
def test_curl_cffi_http_version_passthrough(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """Verify http_version is forwarded to curl_cffi.requests.Session kwargs."""
    captured: dict[str, object] = {}

    def fake_session(**kwargs: object) -> Mock:
        captured.update(kwargs)
        instance = mocker.MagicMock()
        instance.__enter__ = lambda self: self
        instance.__exit__ = lambda self, *a: None
        mock_response = mocker.Mock()
        mock_response.status_code = 200
        mock_response.reason = 'OK'
        mock_response.url = 'https://example.com/'
        mock_response.text = 'ok'
        mock_response.content = b'ok'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}
        mock_response.encoding = 'utf-8'
        instance.request.return_value = mock_response
        return instance

    mocker.patch('curl_cffi.requests.Session', side_effect=fake_session)

    job = JobBase.unserialize({'url': 'https://example.com/', 'http_client': 'curl_cffi', 'http_version': 'v3'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert captured.get('http_version') == 'v3'


@pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed')
def test_curl_cffi_fingerprints_passthrough(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """Verify the fingerprints directive forwards ja3/akamai/extra_fp to curl_cffi.requests.Session kwargs."""
    captured: dict[str, object] = {}

    def fake_session(**kwargs: object) -> Mock:
        captured.update(kwargs)
        instance = mocker.MagicMock()
        instance.__enter__ = lambda self: self
        instance.__exit__ = lambda self, *a: None
        mock_response = mocker.Mock()
        mock_response.status_code = 200
        mock_response.reason = 'OK'
        mock_response.url = 'https://example.com/'
        mock_response.text = 'ok'
        mock_response.content = b'ok'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}
        mock_response.encoding = 'utf-8'
        instance.request.return_value = mock_response
        return instance

    mocker.patch('curl_cffi.requests.Session', side_effect=fake_session)

    fingerprints = {
        'ja3': '771,4865-4866,0',
        'akamai': '1:65536;4:6291456|15663105|0|m,s,a,p',
        'extra_fp': {'tls_grease': True},
    }
    job = JobBase.unserialize(
        {
            'url': 'https://example.com/',
            'http_client': 'curl_cffi',
            'fingerprints': fingerprints,
        }
    )
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert captured.get('ja3') == fingerprints['ja3']
    assert captured.get('akamai') == fingerprints['akamai']
    assert captured.get('extra_fp') == fingerprints['extra_fp']


@pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed')
def test_curl_cffi_fingerprints_unknown_key(
    ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture
) -> None:
    """Unknown fingerprints keys should raise ValueError."""
    mocker.patch('curl_cffi.requests.Session', side_effect=AssertionError('should not be called'))
    job = JobBase.unserialize(
        {
            'url': 'https://example.com/',
            'http_client': 'curl_cffi',
            'fingerprints': {'bogus': 'x'},
        }
    )
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
    assert isinstance(job_state.exception, ValueError)
    assert 'fingerprints' in str(job_state.exception)


def test_check_429_ignore_4xx(ssdb_storage: SsdbSQLite3Storage, mocker: pytest_mock.MockerFixture) -> None:
    """Check for 429 Too Many Requests response, which should raise a TransientError."""
    job = JobBase.unserialize({'url': 'https://www.google.com/', 'ignore_http_error_codes': '4xx, 5xx'})

    # Process the job for the first time
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()

        # Create a mock response object
        mock_response = mocker.Mock()
        mock_response.status_code = 429
        mock_response.reason_phrase = 'Too Many Requests'
        mock_response.url = 'https://example.com/too-many-requests'
        mock_response.request = mocker.Mock()
        mock_response.text = 'Rate limit exceeded'
        mock_response.history = []
        mock_response.headers = {'Content-Type': 'text/plain'}

        # Mock the httpx2 client's request method to return our mock response
        mocker.patch('httpx2.Client.request', return_value=mock_response)

        job_state.save()
        ssdb_storage._copy_temp_to_permanent(delete=True)
        job_state.load()

        job_state.process()

    # 4. Assert that a TransientError was raised and handled
    assert isinstance(job_state.exception, TransientHTTPError)
    assert '429 Client Error: Too Many Requests' in str(job_state.exception)
    assert job_state.error_ignored is True
    assert job_state.new_data == job_state.old_data


# TODO: Failing with Error
# 'It looks like you are using Playwright Sync API inside the asyncio loop.\nPlease use the Async API instead.'
# def test_check_transient_errors_browser(page: Page) -> None:
#     """Check for 429 Too Many Requests response and for a 'net::ERR_CONNECTION_CLOSED' browser error, both of which
#     should raise a TransientError."""
#     job = JobBase.unserialize({'url': 'https://www.google.com/', 'use_browser': True})

#     # Process the job for the first time
#     with JobState(ssdb_storage, job) as job_state:
#         job_state.process()

#         ###########################################################################################################
#         # Create a mock response object
#         page.route(
#             job.url,
#             lambda route: route.fulfill(
#                 status=429,
#                 ok=False,
#                 content_type='text/html',
#                 status_text='Too Many Requests',
#                 url=job.url,
#                 headers={'Content-Type': 'text/plain'},
#                 body='',
#             ),
#         )

#         job_state.save()
#         ssdb_storage._copy_temp_to_permanent(delete=True)
#         job_state.load()

#         job_state.process()

#         # 4. Assert that a TransientError was raised and handled
#         assert isinstance(job_state.exception, TransientError)
#         assert '429 Client Error: Too Many Requests' in str(job_state.exception)
#         assert job_state.error_ignored is False
#         assert job_state.new_data == job_state.old_data

#         # 5. Create a mock response object
#         page.route(job.url, lambda route: route.abort('connectionclosed'))

#         job_state.save()
#         ssdb_storage._copy_temp_to_permanent(delete=True)
#         job_state.load()

#         job_state.process()

#         # 6. Assert that a TransientError was raised and handled
#         assert isinstance(job_state.exception, TransientError)
#         assert 'net::ERR_CONNECTION_CLOSED' in str(job_state.exception)
#         assert job_state.error_ignored is False
#         assert job_state.new_data == job_state.old_data


def test_kind() -> None:
    with pytest.raises(ValueError) as e:
        JobBase.unserialize({'kind': 'url'})
    assert e.value.args[0] == "Job None: Required directive 'url' missing: '{'kind': 'url'}' (None)"

    with pytest.raises(ValueError) as e:
        JobBase.unserialize({'kind': 'anykind'})
    assert e.value.args[0] == (
        "Error in jobs file: Job directive 'kind: anykind' does not match any known job kinds:\nkind: anykind\n"
    )


def test__dict_deep__merge() -> None:
    job = JobBase.unserialize({'url': 'test'})
    assert JobBase._dict_deep_merge(job, {'a': {'b': 'c'}}, {'a': {'d': 'e'}}) == {'a': {'b': 'c', 'd': 'e'}}
    assert JobBase._dict_deep_merge(job, {'a': {'b': 'c'}}, {'a': {'b': 'e'}}) == {'a': {'b': 'c'}}
    assert JobBase._dict_deep_merge(job, {'a': {}}, {'a': {'b': 'c'}}) == {'a': {'b': 'c'}}
    assert JobBase._dict_deep_merge(job, {'a': 1}, {'b': 2}) == {'a': 1, 'b': 2}


@connection_required
@pytest.mark.parametrize(
    ('input_job', 'output'),
    TEST_JOBS,
    ids=(f'{job_type_str(v[0])}: {v[1]!r}' for v in TEST_JOBS),
)
def test_run_job(
    input_job: dict[str, str | dict[str, str] | bool | int],
    output: str | bytes,
    ssdb_storage: SsdbSQLite3Storage,
    caplog: pytest.LogCaptureFixture,
) -> None:
    job = JobBase.unserialize(input_job)
    if 'wait_for_navigation' in input_job:
        assert "'wait_for_navigation' is deprecated" in caplog.text
    if job.use_browser and not playwright_is_installed:
        pytest.skip('Playwright not installed')
    else:
        with JobState(ssdb_storage, job) as job_state:
            data, _, _ = job.retrieve(job_state)
            if job.filters == [{'pdf2text': {}}]:
                assert isinstance(data, bytes)
            assert output in data  # ty:ignore[unsupported-operator]


@connection_required
@pytest.mark.xfail(raises=(ftplib.error_temp, socket.timeout, socket.gaierror))
def test_run_ftp_job(ssdb_storage: SsdbSQLite3Storage) -> None:
    job = JobBase.unserialize({'url': 'ftp://tgftp.nws.noaa.gov/logmsg.txt', 'timeout': 2})
    with JobState(ssdb_storage, job) as job_state:
        data, _, _ = job.retrieve(job_state)
        assert len(data) == 319


# @connection_required
# @pytest.mark.xfail(raises=(ftplib.error_temp, socket.timeout, EOFError, OSError))
# def test_run_ftp_job_needs_bytes() -> None:
#     if os.getenv('GITHUB_ACTIONS'):
#         pytest.skip('Test website cannot be reached from GitHub Actions')
#
#     job = JobBase.unserialize(
#         {'url': 'ftp://speedtest.tele2.net/1KB.zip', 'timeout': 2, 'filter': [{'pdf2text': {}}]}
#     )
#     with JobState(ssdb_storage, job) as job_state:
#         data, etag, mime_type = job.retrieve(job_state)
#         assert isinstance(data, bytes)
#         assert len(data) == 1024


@connection_required
@pytest.mark.parametrize(
    'job_data',
    ALL_JOB_TYPES,
    ids=(job_type_str(v) for v in ALL_JOB_TYPES),
)
def test_check_etag(job_data: dict[str, Any], ssdb_storage: SsdbSQLite3Storage) -> None:
    job_data = job_data | {'url': 'https://github.githubassets.com/assets/discussions-1958717f4567.css'}
    job = JobBase.unserialize(job_data)
    if job.use_browser and not playwright_is_installed:
        pytest.skip('Playwright not installed')
    else:
        with JobState(ssdb_storage, job) as job_state:
            _, etag, _ = job.retrieve(job_state)
            assert etag


@connection_required
@pytest.mark.parametrize(
    'job_data',
    ALL_JOB_TYPES,
    ids=(job_type_str(v) for v in ALL_JOB_TYPES),
)
def test_check_etag_304_request(
    job_data: dict[str, Any], ssdb_storage: SsdbSQLite3Storage, doctest_namespace: dict
) -> None:
    """Check for 304 Not Modified response."""
    if job_data.get('use_browser'):
        pytest.skip('Capturing of 304 cannot be implemented in Chrome')  # last tested with Chromium 89
    job_data = job_data | {'url': 'https://github.githubassets.com/assets/discussions-1958717f4567.css'}
    job = JobBase.unserialize(job_data)
    if job.use_browser and not playwright_is_installed:
        pytest.skip('Playwright not installed')
    else:
        with JobState(ssdb_storage, job) as job_state:
            if 'check__etag_304_etag' not in doctest_namespace:
                job.index_number = 1
                _, etag, _ = job.retrieve(job_state)
                doctest_namespace['check_etag_304_etag'] = etag
                doctest_namespace['check_etag_304_timestamp'] = job_state.old_timestamp

            job_state.old_etag = doctest_namespace['check_etag_304_etag']
            job_state.old_timestamp = doctest_namespace['check_etag_304_timestamp']
            job.index_number = 2
            with pytest.raises(NotModifiedError) as pytest_wrapped_e:
                job.retrieve(job_state)

            assert str(pytest_wrapped_e.value) == '304'


@connection_required
@pytest.mark.parametrize(
    'job_data',
    ALL_JOB_TYPES,
    ids=(job_type_str(v) for v in ALL_JOB_TYPES),
)
def test_check_ignore_connection_errors(job_data: dict[str, Any], ssdb_storage: SsdbSQLite3Storage) -> None:
    job_data = job_data | {'url': 'http://localhost:9999'}
    job = JobBase.unserialize(job_data)
    if job.use_browser and not playwright_is_installed:
        pytest.skip('Playwright not installed')
    else:
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            assert job_state.exception
            assert any(
                x in str(job_state.exception.args)
                for x in ('Connection refused', 'No connection could be made', 'net::ERR_CONNECTION_REFUSED')
            )
            assert getattr(job_state, 'error_ignored', False) is False

        job_data['ignore_connection_errors'] = True
        job = JobBase.unserialize(job_data)
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            assert job_state.error_ignored is True
            # also check that it's using the correct HTTP client library
            if not job_data.get('use_browser'):
                assert job_state._http_client_used == job_data.get('http_client', 'httpx2')


@connection_required
@pytest.mark.parametrize(
    'job_data',
    ALL_JOB_TYPES,
    ids=(job_type_str(v) for v in ALL_JOB_TYPES),
)
def test_check_bad_proxy(job_data: dict[str, Any], ssdb_storage: SsdbSQLite3Storage) -> None:
    job_data = job_data | {
        'url': 'http://connectivitycheck.gstatic.com/generate_204',
        'http_proxy': 'http://notworking:ever@localhost:8080',
    }
    job = JobBase.unserialize(job_data)
    if job.use_browser and not playwright_is_installed:
        pytest.skip('Playwright not installed')
    else:
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            assert job_state.exception
            assert any(
                x in str(job_state.exception.args)
                for x in ('Connection refused', 'No connection could be made', 'net::ERR_PROXY_CONNECTION_FAILED')
            )
            assert job_state.error_ignored is False


@pytest.mark.parametrize(
    ('proxy', 'expected'),
    [
        ('http://proxy.example.com:3128', {'server': 'http://proxy.example.com:3128'}),
        ('https://proxy.example.com', {'server': 'https://proxy.example.com'}),
        ('proxy.example.com:3128', {'server': 'http://proxy.example.com:3128'}),
        ('http://[::1]:3128', {'server': 'http://[::1]:3128'}),
        ('socks5://proxy.example.com:1080', {'server': 'socks5://proxy.example.com:1080'}),
        (
            'https://user:p%40ss@proxy.example.com:8080',
            {'server': 'https://proxy.example.com:8080', 'username': 'user', 'password': 'p@ss'},
        ),
        ('http://user@proxy.example.com:8080', {'server': 'http://proxy.example.com:8080', 'username': 'user'}),
    ],
)
def test_proxy_settings(proxy: str, expected: dict[str, str]) -> None:
    """Credentials and port are passed to Playwright only if present in the proxy URL."""
    assert _proxy_settings(proxy) == expected


@connection_required
@pytest.mark.parametrize(
    'job_data',
    ALL_JOB_TYPES,
    ids=(job_type_str(v) for v in ALL_JOB_TYPES),
)
def test_check_ignore_http_error_codes_and_error_message(
    job_data: dict[str, Any], ssdb_storage: SsdbSQLite3Storage
) -> None:
    # if job_data.get('use_browser'):
    #     pytest.skip('Cannot debug due to a Playwright or Windows bug')

    job_data = job_data | {'url': 'https://www.google.com/teapot', 'timeout': 30}
    job = JobBase.unserialize(job_data)
    if job.use_browser and not playwright_is_installed:
        pytest.skip('Playwright not installed')
    else:
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            if isinstance(job_state.exception, (HTTPStatusError, HTTPError)):
                body = (
                    ' for url: https://www.google.com/teapot\n[](https://www.google.com/)\n'
                    '**418.** i’m a teapot.\nthe requested entity body is short and stout. '
                    'tip me over and pour me out.'
                )
                assert job_state.exception.args[0].lower() in {
                    f"418 client error: i'm a teapot{body}",
                    f'418 client error: unknown{body}',
                }
            elif isinstance(job_state.exception, BrowserResponseError):
                assert job_state.exception.status_code == 418
                assert job_state.exception.args[0] == (
                    '418. I’m a teapot. The requested entity body is short and stout. Tip me over and pour me out.'
                )
            elif job_state.exception:
                pytest.fail(
                    f'418 Teapot raised Exception type {type(job_state.exception)} (incorrect):\n{job_state.traceback}'
                )
            else:
                pytest.fail('No exception raised with 418 Teapot')
            assert job_state.error_ignored is False

        job_data['ignore_http_error_codes'] = [418]
        job = JobBase.unserialize(job_data)
        with JobState(ssdb_storage, job) as job_state:
            job_state.process()
            assert job_state.error_ignored is True


@py_latest_only
@connection_required
@playwright_required
def test_stress_use_browser(ssdb_storage: SsdbSQLite3Storage) -> None:
    jobs_file = data_path.joinpath('jobs-use_browser.yaml')
    config_file = data_path.joinpath('config.yaml')
    hooks_file = Path()

    config_storage = YamlConfigStorage(config_file)
    jobs_storage = YamlJobsStorage([jobs_file])

    if not os.getenv('GITHUB_ACTIONS'):
        from webchanges.cli import setup_logger

        setup_logger()

    urlwatch_config = new_command_config(config_file, jobs_file, hooks_file)
    urlwatcher = Urlwatch(urlwatch_config, config_storage, ssdb_storage, jobs_storage)
    urlwatcher.run_jobs()


def test_shell_exception_and_with_defaults(ssdb_storage: SsdbSQLite3Storage) -> None:
    job_data = {'command': 'this_command_does_not_exist'}
    job = JobBase.unserialize(job_data)
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, Exception)
        assert str(job_state.exception)


def test_no_required_directive() -> None:
    job_data = {'url_typo': 'this directive does not exist'}
    with pytest.raises(ValueError) as pytest_wrapped_e:
        JobBase.unserialize(job_data)
    assert str(pytest_wrapped_e.value) == (
        f"Error in jobs file: Job directive has no value or doesn't match a job type (check for errors/typos/escaping "
        f'or documentation):\n{yaml.safe_dump(job_data)}'
    )


def test_no_required_directive_plural() -> None:
    job_data = {'url_typo': 'this directive does not exist', 'timeout': '10'}
    with pytest.raises(ValueError) as pytest_wrapped_e:
        JobBase.unserialize(job_data)
    assert str(pytest_wrapped_e.value) == (
        f"Error in jobs file: Job directives (with values) don't match a job type (check for errors/typos/escaping):\n"
        f'{yaml.safe_dump(job_data)}'
    )


def test_url_and_command_are_mutually_exclusive() -> None:
    job_data = {'url': 'https://www.example.com', 'command': 'echo test'}
    with pytest.raises(ValueError) as pytest_wrapped_e:
        JobBase.unserialize(job_data)
    assert str(pytest_wrapped_e.value) == (
        f"Error in jobs file: Job directives 'url' and 'command' are mutually exclusive (a job monitors either a URL "
        f'or the output of a command):\n{yaml.safe_dump(job_data)}'
    )

    # An explicit 'kind' does not make the combination acceptable.
    job_data = {'kind': 'command', 'url': 'https://www.example.com', 'command': 'echo test'}
    with pytest.raises(ValueError, match="'url' and 'command' are mutually exclusive"):
        JobBase.unserialize(job_data)

    # A falsy value in either directive is not a conflict (it fails the 'no job type' check instead).
    with pytest.raises(ValueError, match="don't match a job type"):
        JobBase.unserialize({'url': '', 'command': ''})


def test_invalid_directive() -> None:
    job_data = {'url': 'https://www.example.com', 'directive_with_typo': 'this directive does not exist'}
    with pytest.raises(ValueError) as pytest_wrapped_e:
        JobBase.unserialize(job_data)
    assert str(pytest_wrapped_e.value) == (
        "Directive 'directive_with_typo' is unrecognized in the following job of kind 'url'\n"
        '   \n'
        '   ---\n'
        '   directive_with_typo: this directive does not exist\n'
        '   url: https://www.example.com\n'
        '   ---\n'
        '\n'
        '   Please check for typos or refer to the documentation.'
    )


@pytest.mark.parametrize(
    'job_data',
    [
        {'url': 'https://www.example.com/'},
        {'url': 'https://www.example.com/', 'use_browser': True},
        {'command': 'echo test'},
        None,  # a plain Job, i.e. what a job class defined in hooks.py inherits from
    ],
    ids=['url', 'browser', 'command', 'base'],
)
def test_format_error_transient_http_error_has_no_traceback(job_data: dict[str, Any] | None) -> None:
    """Reports show a TransientHTTPError's or a SettingError's message rather than a full Python traceback.

    They describe a condition of the monitored resource or a wrong setting in the job, not a webchanges failure.
    """
    job = JobBase.unserialize(job_data) if job_data else Job()

    for exception in (
        TransientHTTPError('503 Server Error: Service Unavailable for url: https://www.example.com/', status_code=503),
        TransientHTTPError('No data received and empty_as_error is set', status_code=999),
        SettingError("Unknown method bogus for filter 'html2text'. (Job 1: https://www.example.com/)"),
    ):
        try:
            raise exception
        except (TransientHTTPError, SettingError) as e:
            formatted = job.format_error(e, traceback.format_exc())
        assert formatted == str(exception)
        assert 'Traceback (most recent call last)' not in formatted


def test_browser_wait_for_url(mocker: pytest_mock.MockerFixture) -> None:
    """'wait_for_url' is passed to Playwright as the URL if a string, or as the options if a dict."""
    page = mocker.Mock()
    job = cast(
        'BrowserJob',
        JobBase.unserialize({'url': 'https://www.example.com/', 'use_browser': True, 'wait_until': 'load'}),
    )
    job.wait_for_url = 'https://www.example.com/done'
    job._wait_for_url(page, 1000)
    page.wait_for_url.assert_called_once_with('https://www.example.com/done', wait_until='load', timeout=1000)

    page.reset_mock()
    job.wait_for_url = {'url': '**/done', 'timeout': 5000}
    job._wait_for_url(page)
    page.wait_for_url.assert_called_once_with(url='**/done', timeout=5000)


def test_format_error_other_exception_keeps_traceback() -> None:
    """Exceptions that are not recognized still fall back to the full traceback, which aids debugging."""
    for job_data in ({'url': 'https://www.example.com/'}, {'command': 'echo test'}):
        job = JobBase.unserialize(job_data)
        try:
            raise RuntimeError('something unexpected')
        except RuntimeError as e:
            formatted = job.format_error(e, traceback.format_exc())
        assert formatted.startswith('Traceback (most recent call last)')
        assert 'RuntimeError: something unexpected' in formatted


def test_job_defaults_dict_does_not_leak_between_jobs() -> None:
    """Applying a dict-valued job_default (e.g. headers) must not leak into other jobs.

    A job that doesn't set the directive itself reads the class attribute (``JobBase.headers`` is a shared, mutable
    ``Headers`` object), so ``_set_defaults`` must merge into a copy rather than in place.
    """
    config = cast('_Config', {'job_defaults': {'url_jobs': {'headers': {'X-Test': 'from-job-defaults'}}}})

    url_job = JobBase.unserialize({'url': 'https://www.example.com/'})
    job_with_defaults = url_job.with_defaults(config)
    assert job_with_defaults.headers['X-Test'] == 'from-job-defaults'  # the default did get applied...

    # ...but only to that job: not to the class attribute, nor to any other job (of any kind).
    assert 'X-Test' not in JobBase.headers
    assert 'X-Test' not in url_job.headers
    assert 'X-Test' not in JobBase.unserialize({'url': 'https://www.example.org/'}).headers

    command_job = JobBase.unserialize({'command': 'echo test'})
    assert 'X-Test' not in command_job.headers
    assert command_job.serialize() == {'command': 'echo test'}


def test_validate_wrong_type_bool() -> None:
    job_data = {'url': 'https://www.example.com', 'enabled': 'yes'}
    with pytest.raises(ValueError) as pytest_wrapped_e:
        JobBase.unserialize(job_data)
    assert str(pytest_wrapped_e.value).startswith("Error in directive 'enabled' of job")


def test_validate_wrong_type_markdown_extras() -> None:
    """markdown_extras takes a dict of options, not a list of their names."""
    job_data = {'url': 'https://www.example.com', 'markdown_extras': ['tables']}
    with pytest.raises(ValueError, match="Error in directive 'markdown_extras'"):
        JobBase.unserialize(job_data)


def test_validate_wrong_type_numeric() -> None:
    job_data = {'url': 'https://www.example.com', 'timeout': 'soon'}
    with pytest.raises(ValueError, match="Error in directive 'timeout'"):
        JobBase.unserialize(job_data)


def test_validate_wrong_type_list() -> None:
    job_data = {'url': 'https://www.example.com', 'use_browser': True, 'block_elements': 'div'}
    with pytest.raises(ValueError, match="Error in directive 'block_elements'"):
        JobBase.unserialize(job_data)


def test_validate_wrong_literal() -> None:
    job_data = {'url': 'https://www.example.com', 'method': 'BREW'}
    with pytest.raises(ValueError, match="Error in directive 'method'"):
        JobBase.unserialize(job_data)


def test_validate_accepts_valid_types() -> None:
    job_data = {'url': 'https://www.example.com', 'enabled': True, 'timeout': 30.0, 'method': 'POST'}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, UrlJob)
    assert job.enabled is True
    assert job.timeout == 30.0
    assert job.method == 'POST'


def test_validate_accepts_none_for_nullable() -> None:
    job_data = {'url': 'https://www.example.com', 'enabled': None, 'timeout': None}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, UrlJob)
    assert job.enabled is None
    assert job.timeout is None


def test_navigate_directive() -> None:
    job_data = {'navigate': 'http://www.example.com'}
    with pytest.deprecated_call() as pytest_wrapped_warning:
        job = JobBase.unserialize(job_data.copy())
    assert str(pytest_wrapped_warning.list[0].message) == (
        f"Error in jobs file: Job directive 'navigate' is deprecated: replace with 'url' and add 'use_browser: true':\n"
        f'{yaml.safe_dump(job_data)}'
    )
    # Translated, not kept: until 3.39 the job failed when run ("Directive 'navigate' is deprecated with Playwright")
    assert isinstance(job, BrowserJob)
    assert job.navigate is None
    assert job.serialize() == {'url': 'http://www.example.com', 'use_browser': True}


@pytest.mark.filterwarnings('ignore::DeprecationWarning')  # of 'navigate'
@pytest.mark.parametrize(
    ('directives', 'use_browser', 'user_agent'),
    [
        ({'useragent': 'UA/1', 'browser': 'firefox'}, 'firefox', 'UA/1'),
        ({'browser': 'chromium'}, True, None),
        ({'useragent': 'UA/1', 'headers': {'user-agent': 'mine'}}, True, 'mine'),  # an explicit header wins
        ({'wait_for': 'div.content'}, True, None),
    ],
)
def test_urlwatch_browser_directives(
    directives: dict[str, Any], use_browser: str | bool, user_agent: str | None, caplog: pytest.LogCaptureFixture
) -> None:
    """Urlwatch's 'useragent', 'browser' and 'wait_for' directives of 'navigate' jobs are translated.

    They become a 'User-Agent' header, 'use_browser' and 'wait_for_selector', with a deprecation warning (until 3.39
    they were rejected as unrecognized, and 'wait_for' failed the job).
    """
    job = cast('BrowserJob', JobBase.unserialize({'navigate': 'https://example.com/', **directives}))
    assert job.use_browser == use_browser
    assert (job.headers or {}).get('User-Agent') == user_agent
    assert job.wait_for is None
    assert job.wait_for_selector == directives.get('wait_for')
    assert 'is deprecated' in caplog.text


def test_urlwatch_browser_directive_url_job() -> None:
    """Urlwatch's 'browser' directive does not turn a 'url' job into a browser job."""
    job = JobBase.unserialize({'url': 'https://example.com/', 'browser': 'firefox'})
    assert isinstance(job, UrlJob)
    assert not job.use_browser


# def test_kind_directive_deprecation() -> None:
#     job_data = {'kind': 'url', 'url': 'http://www.example.com'}
#     with pytest.deprecated_call() as pytest_wrapped_warning:
#         JobBase.unserialize(job_data.copy())
#     assert str(pytest_wrapped_warning.list[0].message) == (
#         f"Job directive 'kind' is deprecated and ignored: delete from job ({job_data})"
#     )


@pytest.mark.parametrize(('old', 'new'), DEPRECATED_DIRECTIVES.items())
def test_replace_deprecated_directives(old: str, new: str) -> None:
    directives = {'url': 'https://www.example.com', old: 'value'}
    replace_deprecated_directives(directives)
    assert directives == {'url': 'https://www.example.com', new: 'value'}


@pytest.mark.parametrize(
    ('url', 'expected'),
    [
        ('http://www.example.com', 'http://for-http'),
        ('HTTP://www.example.com', 'http://for-http'),
        ('view-source:http://www.example.com', 'http://for-http'),
        ('https://www.example.com', 'http://for-https'),
    ],
)
@pytest.mark.parametrize('section', [None, 'url_jobs', 'all_jobs'])
def test_http_proxy_and_https_proxy(section: str | None, url: str, expected: str) -> None:
    """If both are set, in the job or in job_defaults, the one for the scheme of the URL is used."""
    proxies = {'http_proxy': 'http://for-http', 'https_proxy': 'http://for-https'}
    if section is None:
        job = JobBase.unserialize({'url': url, **proxies})
    else:
        config = cast('_Config', {'job_defaults': {section: proxies}})
        JobBase.validate_job_defaults(config['job_defaults'])
        job = JobBase.unserialize({'url': url}).with_defaults(config)
        own = JobBase.unserialize({'url': url, 'proxy': 'http://own'}).with_defaults(config)
        assert own.proxy == 'http://own'
    assert job.proxy == expected


@pytest.mark.parametrize('scheme', ['http', 'https'])
@pytest.mark.parametrize('proxy', [None, ''])
def test_get_proxy_not_set(proxy: str | None, scheme: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a proxy, the environment variable for the scheme of the URL is used, if there is one."""
    job = JobBase.unserialize({'url': f'{scheme}://www.example.com', 'proxy': proxy})
    monkeypatch.delenv(f'{scheme.upper()}_PROXY', raising=False)
    assert job.get_proxy() is None
    monkeypatch.setenv(f'{scheme.upper()}_PROXY', 'http://from-environment')
    assert job.get_proxy() == 'http://from-environment'


def test_replace_deprecated_directives_leaves_current_ones_alone() -> None:
    directives = {'url': 'https://www.example.com', 'filters': 'html2text', 'proxy': 'https://proxy'}
    replace_deprecated_directives(directives)
    assert directives == {'url': 'https://www.example.com', 'filters': 'html2text', 'proxy': 'https://proxy'}


def test_deprecated_directives_in_job_defaults(caplog: pytest.LogCaptureFixture) -> None:
    """Deprecated directives in job_defaults are accepted, with one warning, and applied to the jobs."""
    job_defaults = {'all_jobs': {'filter': ['strip']}, 'url_jobs': {'json': True, 'http_proxy': 'http://proxy'}}
    JobBase.validate_job_defaults(job_defaults)
    assert [record.getMessage() for record in caplog.records] == [
        "job_defaults 'all_jobs': Replacing deprecated directive 'filter' with 'filters'",
        "job_defaults 'url_jobs': Replacing deprecated directive 'http_proxy' with 'proxy'",
        "job_defaults 'url_jobs': Replacing deprecated directive 'json' with 'data_as_json'",
    ]
    caplog.clear()
    config = cast('_Config', {'job_defaults': job_defaults})
    job = JobBase.unserialize({'url': 'https://www.example.com'}).with_defaults(config)
    assert (job.filters, job.data_as_json, job.proxy) == (['strip'], True, 'http://proxy')
    job = JobBase.unserialize({'url': 'https://www.example.com', 'filters': ['sort']}).with_defaults(config)
    assert job.filters == ['sort']
    assert not caplog.records
    assert job_defaults['all_jobs'] == {'filter': ['strip']}


def test_deprecated_filter_directive_in_job() -> None:
    job = JobBase.unserialize({'url': 'https://www.example.com', 'filter': 'html2text'})
    assert job.filters == 'html2text'
    assert not hasattr(job, 'filter')


@pytest.mark.parametrize(
    ('old', 'new', 'value'),
    [
        ('filter', 'filters', 'html2text'),
        ('diff_filter', 'diff_filters', 'html2text'),
        ('https_proxy', 'proxy', 'https://proxy'),
        ('http_proxy', 'proxy', 'http://proxy'),
        ('json', 'data_as_json', True),
        ('comment', 'note', 'a note'),
    ],
)
def test_from_dict_accepts_deprecated_directives(old: str, new: str, value: str | bool) -> None:
    """Deprecated directives must survive from_dict()'s unrecognized-directive check."""
    job = JobBase.unserialize({'url': 'https://www.example.com', old: value})
    assert getattr(job, new) == value


@pytest.mark.parametrize(
    ('tags', 'expected'),
    [
        (None, set()),
        ('personal', {'personal'}),
        (['personal'], {'personal'}),
        (['personal', 'team'], {'personal', 'team'}),
    ],
)
def test_tags_set(tags: str | list[str] | None, expected: set[str]) -> None:
    """The 'tags' job directive accepts either a single tag or a list of them."""
    job = JobBase.unserialize({'url': 'https://www.example.com', 'tags': tags})
    assert job.tags_set() == expected


@pytest.mark.parametrize(
    ('tags', 'select', 'expected'),
    [
        (None, ['personal'], set()),
        ('personal', ['personal'], {'personal'}),
        ('personal', ['team'], set()),
        (['personal', 'team'], ['team', 'ops'], {'team'}),
        (['personal', 'team'], [], set()),
    ],
)
def test_matching_tags(tags: str | list[str] | None, select: list[str], expected: set[str]) -> None:
    job = JobBase.unserialize({'url': 'https://www.example.com', 'tags': tags})
    assert job.matching_tags(select) == expected


def test_tags_directive_is_serialized() -> None:
    """'tags' survives a serialize()/unserialize() round trip (i.e. it is in __optional__)."""
    job = JobBase.unserialize({'url': 'https://www.example.com', 'tags': ['personal', 'team']})
    assert job.serialize()['tags'] == ['personal', 'team']
    job.validate()


def test_url_job_without_kind() -> None:
    job_data = {'url': 'https://www.example.com'}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, UrlJob)


def test_url_job_use_browser_false_without_kind() -> None:
    job_data = {'url': 'https://www.example.com', 'use_browser': False}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, UrlJob)


def test_browser_job_without_kind() -> None:
    job_data = {'url': 'https://www.example.com', 'use_browser': True}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, BrowserJob)


@pytest.mark.parametrize('value', ['chrome', 'chrome-beta', 'msedge', 'msedge-dev', 'firefox', 'webkit'])
def test_browser_job_use_browser_string(value: str) -> None:
    job_data = {'url': 'https://www.example.com', 'use_browser': value}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, BrowserJob)
    assert job.use_browser == value


def test_browser_job_use_browser_invalid_string() -> None:
    with pytest.raises(ValueError, match="Error in directive 'use_browser' of job 0: 'safari' is not 'firefox'"):
        JobBase.unserialize({'url': 'https://www.example.com', 'use_browser': 'safari'})


def test_shell_job_without_kind() -> None:
    job_data = {'command': 'ls'}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, ShellJob)


def test_unserialize_leaves_input_dict_unmodified() -> None:
    """unserialize() does not modify the caller's dict (e.g. one owned by hooks.py code).

    Its backwards-compatibility migrations rewrite 'kind', add 'differ' and remove other job types' required keys.
    """
    job_data = {'kind': 'shell', 'command': 'echo test', 'diff_tool': 'wdiff', 'url': ''}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, ShellJob)
    assert job.__kind__ == 'command'
    assert job_data == {'kind': 'shell', 'command': 'echo test', 'diff_tool': 'wdiff', 'url': ''}


def test_with_defaults() -> None:
    job_data = {'url': 'https://www.example.com'}
    job = JobBase.unserialize(job_data)
    config: _Config = {'job_defaults': {'all_jobs': {'timeout': 999}}}  # ty:ignore[missing-typed-dict-key]
    job = job.with_defaults(config)
    assert job.timeout == 999
    assert job.get_indexed_location() == 'Job 0: https://www.example.com'


@pytest.mark.parametrize('headers', [5, 'Accept: text/html', ['Accept: text/html']], ids=['int', 'str', 'list'])
def test_headers_not_a_mapping(headers: Any) -> None:
    with pytest.raises(ValueError, match="Error in directive 'headers' of job 0"):
        JobBase.unserialize({'url': 'https://www.example.com/', 'headers': headers})


def test_headers_null() -> None:
    """'headers:' with no value means no headers."""
    job = JobBase.unserialize({'url': 'https://www.example.com/', 'headers': None})
    assert dict(job.headers) == {}


def test_with_defaults_headers() -> None:
    """More specific default headers (``url_jobs``, ``browser_jobs``) override ``all_jobs`` ones."""
    job_data = {'url': 'https://www.example.com'}
    job = JobBase.unserialize(job_data)
    config: _Config = {  # ty:ignore[missing-typed-dict-key]
        'job_defaults': {
            'all_jobs': {'headers': {'a': '1', 'b': '2'}},
            'url_jobs': {'headers': {'b': '3', 'c': '4'}},
            'browser_jobs': {'headers': {'c': '5', 'd': '6'}},
        }
    }
    job = job.with_defaults(config)
    assert dict(job.headers) == {'a': '1', 'b': '3', 'c': '4'}
    assert job.get_indexed_location() == 'Job 0: https://www.example.com'


def test_with_defaults_headers_job_wins_case_insensitively() -> None:
    """The docs/configuration.rst example: the job's headers win over url_jobs ones, which win over all_jobs ones.

    Header by header and case-insensitively.
    """
    job = JobBase.unserialize({'url': 'https://www.example.com', 'headers': {'user-agent': 'Lynx'}})
    config: _Config = {  # ty:ignore[missing-typed-dict-key]
        'job_defaults': {
            'all_jobs': {'headers': {'Accept-Language': 'en-US,en;q=0.9', 'User-Agent': 'Mozilla/5.0'}},
            'url_jobs': {'headers': {'DNT': '1', 'User-Agent': 'Chrome'}},
        }
    }
    job = job.with_defaults(config)
    assert dict(job.headers) == {'user-agent': 'Lynx', 'dnt': '1', 'accept-language': 'en-US,en;q=0.9'}


def test_with_defaults_headers_null_removes_default() -> None:
    """A job's header set to null stops the job_defaults from supplying it, is not sent, and is saved back as null."""
    job = JobBase.unserialize({'url': 'https://www.example.com', 'headers': {'user-agent': None, 'DNT': None}})
    config: _Config = {  # ty:ignore[missing-typed-dict-key]
        'job_defaults': {
            'all_jobs': {'headers': {'Accept-Language': 'en-US', 'User-Agent': 'Mozilla/5.0'}},
            'url_jobs': {'headers': {'DNT': '1'}},
        }
    }
    job_with_defaults = cast('UrlJob', job.with_defaults(config))
    job_state = cast('JobState', SimpleNamespace(tries=0, old_etag='', old_timestamp=None))
    headers = job_with_defaults.get_headers(job_state, user_agent='webchanges-test')
    assert dict(headers) == {'accept-language': 'en-US', 'user-agent': 'webchanges-test'}
    assert job.to_dict()['headers'] == {'user-agent': None, 'dnt': None}


def test_with_defaults_cookies_null_removes_default() -> None:
    """A job's cookie set to null stops the job_defaults from supplying it, is not sent, and is saved back as null."""
    job = JobBase.unserialize({'url': 'https://www.example.com', 'cookies': {'session': None, 'theme': 'dark'}})
    config: _Config = {  # ty:ignore[missing-typed-dict-key]
        'job_defaults': {
            'all_jobs': {'cookies': {'consent': 'yes', 'session': 'abc'}},
            'url_jobs': {'cookies': {'theme': 'light'}},
        }
    }
    job_with_defaults = cast('UrlJob', job.with_defaults(config))
    assert job_with_defaults.get_cookies() == {'theme': 'dark', 'consent': 'yes'}
    assert job.to_dict()['cookies'] == {'session': None, 'theme': 'dark'}
    only_removed = JobBase.unserialize({'url': 'https://www.example.com', 'cookies': {'session': None}})
    assert cast('UrlJob', only_removed).get_cookies() is None


def test_ignore_error() -> None:
    job_data = {'url': 'https://www.example.com'}
    job = JobBase.unserialize(job_data)
    assert job.ignore_error(Exception()) is False


def test_ignore_incomplete_reads() -> None:
    """ignore_incomplete_reads silences the incomplete-read error of each HTTP client, and only that error."""
    import httpx2
    import requests

    incomplete_reads: list[Exception] = [
        httpx2.RemoteProtocolError(
            'peer closed connection without sending complete message body: incomplete chunked read'
        ),
        requests.exceptions.ChunkedEncodingError('Connection broken: IncompleteRead(0 bytes read)'),
    ]
    if curl_cffi_is_installed:
        from curl_cffi.requests import exceptions as curl_cffi_exceptions

        incomplete_reads.extend(
            [curl_cffi_exceptions.ChunkedEncodingError('chunked'), curl_cffi_exceptions.IncompleteRead('partial')]
        )

    job = JobBase.unserialize({'url': 'https://www.example.com', 'ignore_incomplete_reads': True})
    assert all(job.ignore_error(exception) for exception in incomplete_reads)
    assert job.ignore_error(httpx2.ConnectError('Connection refused')) is False
    assert job.ignore_error(requests.exceptions.ConnectionError('Connection refused')) is False

    job = JobBase.unserialize({'url': 'https://www.example.com'})
    assert not any(job.ignore_error(exception) for exception in incomplete_reads)


def test_browser_switches_not_str_or_list() -> None:
    """A non-list/None ``switches`` value is rejected by ``JobBase.unserialize`` (3.36.0+ type check)."""
    job_data = {
        'url': 'https://www.example.com',
        'use_browser': True,
        'switches': {'dict key': ''},
    }
    with pytest.raises(ValueError, match="Error in directive 'switches'"):
        JobBase.unserialize(job_data)


def test_browser_connect_over_cdp_bool() -> None:
    """``connect_over_cdp: true`` is accepted by ``JobBase.unserialize``."""
    job_data = {'url': 'https://www.example.com', 'use_browser': True, 'connect_over_cdp': True}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, BrowserJob)
    assert job.connect_over_cdp is True


def test_browser_connect_over_cdp_string() -> None:
    """A CDP WebSocket URL string is accepted by ``JobBase.unserialize``."""
    job_data = {
        'url': 'https://www.example.com',
        'use_browser': True,
        'connect_over_cdp': 'ws://127.0.0.1:9222',
    }
    job = JobBase.unserialize(job_data)
    assert isinstance(job, BrowserJob)
    assert job.connect_over_cdp == 'ws://127.0.0.1:9222'


def test_browser_connect_over_cdp_wrong_type() -> None:
    """A non-bool/string ``connect_over_cdp`` value is rejected by ``JobBase.unserialize``."""
    job_data = {
        'url': 'https://www.example.com',
        'use_browser': True,
        'connect_over_cdp': ['ws://127.0.0.1:9222'],
    }
    with pytest.raises(ValueError, match="Error in directive 'connect_over_cdp'"):
        JobBase.unserialize(job_data)


def test_browser_job_empty_as_error_accepted() -> None:
    """``empty_as_error`` is accepted by ``JobBase.unserialize`` for browser jobs (extended in 3.38)."""
    job_data = {'url': 'https://www.example.com', 'use_browser': True, 'empty_as_error': True}
    job = JobBase.unserialize(job_data)
    assert isinstance(job, BrowserJob)
    assert job.empty_as_error is True


# --- CDP cache teardown (connect_over_cdp) ------------------------------------
# These tests fake the Playwright + Browser objects, so no real browser is needed.


@pytest.fixture
def reset_cdp_cache() -> Iterator[None]:
    """Reset the thread-local CDP cache before and after a test that populates it."""
    from webchanges.jobs import _browser

    def _reset() -> None:
        _browser._cdp_cache.playwright = None
        _browser._cdp_cache.browsers = {}

    _reset()
    yield
    _reset()


def test_close_current_thread_cdp_cache(reset_cdp_cache: None) -> None:
    """The helper closes cached browsers, stops Playwright, and clears the thread-local cache."""
    from webchanges.jobs import _browser

    closed: list[bool] = []
    stopped: list[bool] = []

    class FakeBrowser:
        def close(self) -> None:
            closed.append(True)

    class FakePlaywright:
        def stop(self) -> None:
            stopped.append(True)

    cache = _browser._cdp_cache
    cache.playwright = FakePlaywright()  # ty:ignore[invalid-assignment]
    cache.browsers = {'ws://x': FakeBrowser()}  # ty:ignore[invalid-assignment]

    _browser._close_current_thread_cdp_cache()

    assert closed == [True]
    assert stopped == [True]
    assert cache.playwright is None
    assert cache.browsers == {}


def test_close_current_thread_cdp_cache_runs_on_owning_thread(reset_cdp_cache: None) -> None:
    """Teardown must happen on the worker thread that owns the (thread-bound) Playwright instance."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from webchanges.jobs import _browser

    record: dict[str, int] = {}

    class FakeBrowser:
        def close(self) -> None:
            record['close_tid'] = threading.get_ident()

    class FakePlaywright:
        def stop(self) -> None:
            record['stop_tid'] = threading.get_ident()

    def populate_and_close() -> int:
        cache = _browser._cdp_cache  # this worker thread's view
        cache.playwright = FakePlaywright()  # ty:ignore[invalid-assignment]
        cache.browsers = {'ws://x': FakeBrowser()}  # ty:ignore[invalid-assignment]
        _browser._close_current_thread_cdp_cache()
        return threading.get_ident()

    with ThreadPoolExecutor(max_workers=1) as executor:
        worker_tid = executor.submit(populate_and_close).result()

    assert record['close_tid'] == worker_tid
    assert record['stop_tid'] == worker_tid
    assert worker_tid != threading.get_ident()


def test_close_current_thread_cdp_cache_noop(reset_cdp_cache: None) -> None:
    """With nothing cached the helper is a safe no-op."""
    from webchanges.jobs import _browser

    _browser._close_current_thread_cdp_cache()  # must not raise
    assert _browser._cdp_cache.playwright is None
    assert _browser._cdp_cache.browsers == {}


def test_run_jobs_triggers_cdp_cleanup(
    urlwatcher: Urlwatch, monkeypatch: pytest.MonkeyPatch, reset_cdp_cache: None
) -> None:
    """``run_jobs`` runs the CDP cache teardown on an executor worker thread for each job_runner call."""
    import threading

    from webchanges.jobs import _browser

    calls: list[int] = []

    def spy() -> None:
        calls.append(threading.get_ident())

    monkeypatch.setattr(_browser, '_close_current_thread_cdp_cache', spy)
    urlwatcher.run_jobs()

    assert calls, 'CDP cache teardown was never invoked'
    assert all(tid != threading.get_ident() for tid in calls), 'teardown must run on a worker thread'


def test_acquire_cdp_browser_caches_and_releases(reset_cdp_cache: None, monkeypatch: pytest.MonkeyPatch) -> None:
    """``_acquire_cdp_browser`` reuses the cached browser; ``_close_current_thread_cdp_cache`` releases it."""
    from contextlib import ExitStack

    from webchanges.jobs import _browser

    monkeypatch.setenv('WEBCHANGES_BROWSER_CDP_CACHE', '1')

    closed: list[bool] = []
    stopped: list[bool] = []

    class FakeBrowser:
        def is_connected(self) -> bool:
            return True

        def close(self) -> None:
            closed.append(True)

    class FakeChromium:
        def connect_over_cdp(self, cdp_url: str, timeout: int = 0) -> FakeBrowser:
            return FakeBrowser()

    class FakePlaywright:
        chromium = FakeChromium()

        def stop(self) -> None:
            stopped.append(True)

    class FakeSyncCM:
        def __enter__(self) -> FakePlaywright:
            return FakePlaywright()

        def __exit__(self, *exc: object) -> bool:
            return False

    def fake_sync_playwright() -> FakeSyncCM:
        return FakeSyncCM()

    cdp_url = 'ws://test'
    with ExitStack() as stack:
        p1, b1, from_cache1 = _browser._acquire_cdp_browser(cdp_url, stack, fake_sync_playwright)
        assert from_cache1 is False
        assert _browser._cdp_cache.playwright is p1
        assert _browser._cdp_cache.browsers[cdp_url] is b1

        # second call for the same URL reuses the cached, still-connected browser
        p2, b2, from_cache2 = _browser._acquire_cdp_browser(cdp_url, stack, fake_sync_playwright)
        assert from_cache2 is True
        assert p2 is p1
        assert b2 is b1

    _browser._close_current_thread_cdp_cache()
    assert closed == [True]
    assert stopped == [True]
    assert _browser._cdp_cache.playwright is None
    assert _browser._cdp_cache.browsers == {}


# --- empty_as_error for browser jobs -------------------------------------------
# These tests fake the Playwright objects (via a patched _acquire_cdp_browser), so no real browser is needed;
# playwright and psutil must still be importable because BrowserJob.retrieve() imports them up front.


class _FakeBrowserResponse:
    """Minimal fake of a Playwright Response."""

    def __init__(self, body: bytes) -> None:
        self._body = body
        self.status = 200
        self.ok = True

    def body(self) -> bytes:
        return self._body

    def header_value(self, name: str) -> str | None:
        return None


class _FakeBrowserPage:
    """Minimal fake of a Playwright Page."""

    # even for a zero-byte response, a real browser synthesizes a document skeleton
    dom_skeleton = '<html><head></head><body></body></html>'

    def __init__(self, response: _FakeBrowserResponse) -> None:
        self._response = response

    def goto(self, url: str, wait_until: str | None = None, referer: str | None = None) -> _FakeBrowserResponse:
        return self._response

    def content(self) -> str:
        return self.dom_skeleton

    def close(self) -> None:
        pass


class _FakeBrowserContext:
    """Minimal fake of a Playwright BrowserContext."""

    def __init__(self, page: _FakeBrowserPage) -> None:
        self._page = page
        self.pages: list[Any] = []

    def set_default_timeout(self, timeout: float) -> None:
        pass

    def new_page(self) -> _FakeBrowserPage:
        return self._page


class _FakeCdpBrowser:
    """Minimal fake of a Playwright Browser attached over CDP."""

    class _FakeBrowserType:
        name = 'chromium'

    browser_type = _FakeBrowserType()
    version = '999.0'

    def __init__(self, context: _FakeBrowserContext) -> None:
        self.contexts = [context]


def _make_faked_browser_job(monkeypatch: pytest.MonkeyPatch, body: bytes, job_extra: dict[str, Any]) -> BrowserJob:
    """Build a connect_over_cdp BrowserJob whose navigation returns a fake response with the given raw body."""
    from webchanges.jobs import _browser

    browser = _FakeCdpBrowser(_FakeBrowserContext(_FakeBrowserPage(_FakeBrowserResponse(body))))

    def fake_acquire(cdp_url: str, stack: ExitStack, sync_playwright_fn: Callable[[], Any]) -> tuple[Any, Any, bool]:
        return None, browser, False

    monkeypatch.setattr(_browser, '_acquire_cdp_browser', fake_acquire)
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'use_browser': True, 'connect_over_cdp': 'ws://127.0.0.1:1'} | job_extra
    )
    assert isinstance(job, BrowserJob)
    return job


@playwright_required
@pytest.mark.parametrize('body', [b'', b'  \n\n '], ids=['zero-byte', 'whitespace-only'])
def test_browser_empty_as_error_empty_body(
    ssdb_storage: SsdbSQLite3Storage, monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    """With empty_as_error, an empty document raises a TransientHTTPError with the synthetic status 999."""
    job = _make_faked_browser_job(monkeypatch, body, {'empty_as_error': True})
    with JobState(ssdb_storage, job) as job_state, pytest.raises(TransientHTTPError) as exc_info:
        job.retrieve(job_state)
    assert exc_info.value.status_code == 999
    assert 'empty_as_error' in str(exc_info.value)


@playwright_required
def test_browser_empty_as_error_nonempty_body(
    ssdb_storage: SsdbSQLite3Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """With empty_as_error, a non-empty document is retrieved normally."""
    job = _make_faked_browser_job(monkeypatch, b'<html><body>value: 1</body></html>', {'empty_as_error': True})
    with JobState(ssdb_storage, job) as job_state:
        data, etag, _mime_type = job.retrieve(job_state)
    assert data == _FakeBrowserPage.dom_skeleton
    assert etag == ''


@playwright_required
def test_browser_empty_body_without_empty_as_error(
    ssdb_storage: SsdbSQLite3Storage, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Without empty_as_error, a zero-byte document is retrieved as the (skeleton) rendered page."""
    job = _make_faked_browser_job(monkeypatch, b'', {})
    with JobState(ssdb_storage, job) as job_state:
        data, _etag, _mime_type = job.retrieve(job_state)
    assert data == _FakeBrowserPage.dom_skeleton


@playwright_required
def test_browser_ignore_error_transient_http_codes() -> None:
    """In browser jobs, ignore_http_error_codes also silences TransientHTTPError (fixed in 3.38).

    Including the synthetic 999 raised by empty_as_error.
    """
    job = JobBase.unserialize({'url': 'https://www.example.com/', 'use_browser': True, 'ignore_http_error_codes': 999})
    assert job.ignore_error(TransientHTTPError('No data and empty_as_error is set', status_code=999)) is True
    assert job.ignore_error(TransientHTTPError('Server Error', status_code=500)) is False


@playwright_required
def test_browser_ignore_connection_errors_does_not_silence_empty() -> None:
    """In browser jobs, ignore_connection_errors does not silence empty_as_error's synthetic 999.

    It still silences genuine transient errors: the server did respond, so an empty response is not a connection
    problem.
    """
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'use_browser': True, 'ignore_connection_errors': True}
    )
    assert job.ignore_error(TransientHTTPError('No data and empty_as_error is set', status_code=999)) is False
    assert job.ignore_error(TransientHTTPError('Server Error', status_code=503)) is True

    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'use_browser': True, 'ignore_http_error_codes': '5xx'}
    )
    assert job.ignore_error(TransientHTTPError('Service Unavailable', status_code=503)) is True

    job = JobBase.unserialize({'url': 'https://www.example.com/', 'use_browser': True})
    assert job.ignore_error(TransientHTTPError('No data and empty_as_error is set', status_code=999)) is False


# @playwright_required
# def test_browser_block_elements_not_str_or_list():
#     job_data = {
#         'url': 'https://www.example.com',
#         'use_browser': True,
#         'block_elements': {'dict key': ''},
#     }
#     job = JobBase.unserialize(job_data)
#     with JobState(ssdb_storage, job) as job_state:
#         job_state.process()
#         assert isinstance(job_state.exception, TypeError)
#
#
# @playwright_required
# def test_browser_block_elements_invalid():
#     job_data = {
#         'url': 'https://www.example.com',
#         'use_browser': True,
#         'block_elements': ['fake element'],
#     }
#     job = JobBase.unserialize(job_data)
#     with JobState(ssdb_storage, job) as job_state:
#         job_state.process()
#         assert isinstance(job_state.exception, ValueError)


def test_shell_error(ssdb_storage: SsdbSQLite3Storage) -> None:
    job_data = {'command': 'this_command_does_not_exist'}
    job = JobBase.unserialize(job_data)
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, subprocess.CalledProcessError)


@pytest.fixture
def root_logger_level() -> Iterator[Callable[[int], None]]:
    """Temporarily set the level of the root logger, restoring it afterwards.

    The root logger's level is how the verbosity (-v) that webchanges is being run with is passed around: cli's
    setup_logger() sets it from the number of -v's, and _shell's _logger_verbosity() reads it back out.
    """
    root = logging.getLogger()
    saved_level = root.level

    yield root.setLevel

    root.setLevel(saved_level)


@pytest.mark.parametrize(
    ('level', 'verbosity'),
    [
        (logging.NOTSET, 3),  # webchanges run with -vvv
        (logging.DEBUG, 2),  # webchanges run with -vv
        (logging.INFO, 1),  # webchanges run with -v
        (logging.WARNING, 0),  # webchanges run without -v
        (logging.ERROR, 0),
    ],
)
def test_logger_verbosity(level: int, verbosity: int, root_logger_level: Callable[[int], None]) -> None:
    root_logger_level(level)
    assert _logger_verbosity() == verbosity


@pytest.mark.parametrize(
    ('command', 'verbosity', 'expected'),
    [
        # Not run verbosely (the common case): never touched.
        ('python foo.py', 0, 'python foo.py'),
        # Not a Python interpreter: never touched.
        ('ls -l', 2, 'ls -l'),
        ('nice python foo.py', 2, 'nice python foo.py'),  # python is not the command being run, nice is
        # The flag is added at the end, i.e. where the script (and not the interpreter) will see it.
        ('python foo.py', 2, 'python foo.py -vv'),
        ('python3 foo.py --arg x', 1, 'python3 foo.py --arg x -v'),
        ('python -m mymod', 3, 'python -m mymod -vvv'),
        # The interpreter can be spelled in a number of ways.
        ('python3.14 foo.py', 1, 'python3.14 foo.py -v'),
        ('python3.14t foo.py', 1, 'python3.14t foo.py -v'),  # free-threaded build
        ('/usr/bin/python3 foo.py', 1, '/usr/bin/python3 foo.py -v'),
        (r'"C:\Program Files\Python\python.exe" foo.py', 1, r'"C:\Program Files\Python\python.exe" foo.py -v'),
        # The flag goes before any redirection or pipe, and the file descriptor of a redirection is not an argument.
        ('python foo.py > out.txt', 2, 'python foo.py -vv > out.txt'),
        ('python foo.py 2> err.txt', 2, 'python foo.py -vv 2> err.txt'),
        ('python foo.py 2>&1 | grep x', 2, 'python foo.py -vv 2>&1 | grep x'),
        ('python foo.py | jq .', 2, 'python foo.py -vv | jq .'),
        # Every Python invocation in the command line gets the flag, not just the first one.
        ('python a.py | python b.py', 2, 'python a.py -vv | python b.py -vv'),
        ('cd /x && python foo.py', 2, 'cd /x && python foo.py -vv'),
        # An existing flag is raised, but never removed or lowered.
        ('python foo.py -v', 2, 'python foo.py -vv'),
        ('python foo.py -v --arg x', 3, 'python foo.py -vvv --arg x'),
        ('python foo.py -v', 1, 'python foo.py -v'),
        ('python foo.py -vvv', 2, 'python foo.py -vvv'),
        ('python foo.py --verbose', 3, 'python foo.py --verbose'),
        ('python a.py -vvv | python b.py', 1, 'python a.py -vvv | python b.py -v'),
        # The code string of a -c invocation is opaque: a -v inside it is neither detected nor modified.
        ('python -c "print(1)"', 2, 'python -c "print(1)" -vv'),
        ('python -c "x = \'-v\'"', 2, 'python -c "x = \'-v\'" -vv'),
        ('python -c "print(1)" -v', 2, 'python -c "print(1)" -vv'),
    ],
)
def test_add_python_verbosity(command: str, verbosity: int, expected: str) -> None:
    assert _add_python_verbosity(command, verbosity) == expected


@pytest.mark.parametrize(
    ('level', 'expected'),
    [
        (logging.DEBUG, "['-vv']"),  # webchanges run with -vv
        (logging.WARNING, '[]'),  # webchanges run without -v
    ],
)
def test_shell_python_command_receives_verbosity(
    level: int,
    expected: str,
    ssdb_storage: SsdbSQLite3Storage,
    root_logger_level: Callable[[int], None],
) -> None:
    """The Python interpreter run by a command job is passed the verbosity webchanges itself is being run with."""
    root_logger_level(level)
    job_data = {'command': f'"{sys.executable}" -c "import sys; print(sys.argv[1:])"'}
    job = JobBase.unserialize(job_data)
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert job_state.exception is None
        assert isinstance(job_state.new_data, str)
        assert expected in job_state.new_data
        assert job_state.job.command == job_data['command']  # the job's own command (and therefore its guid) is intact


def test_shell_command_stdin_is_null_device(ssdb_storage: SsdbSQLite3Storage) -> None:
    """A command prompting for input reads EOF (stdin is the null device) and fails instead of hanging."""
    job_data = {'command': f'"{sys.executable}" -c "print(input())"'}
    job = JobBase.unserialize(job_data)
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, subprocess.CalledProcessError)
        assert 'EOFError' in (job_state.exception.stderr or '')


@pytest.mark.parametrize(
    ('stderr', 'exit_code', 'data', 'error', 'forwarded'),
    [
        (None, 0, 'out\n', None, ''),
        ('ignore', 0, 'out\n', None, ''),
        ('ignore', 1, None, 'Error: Exit status 1 returned from subprocess:\nerr', ''),
        ('forward', 0, 'out\n', None, 'err\n'),
        ('forward', 1, None, 'Error: Exit status 1 returned from subprocess:\nerr', 'err\n'),
        ('urlwatch', 0, 'out\n', None, 'err\n'),  # urlwatch's name for 'forward'
        ('fail', 0, None, 'Error: Output on standard error (directive stderr: fail):\nerr', ''),
        ('stdout', 0, 'out\nerr\n', None, ''),
    ],
)
def test_shell_stderr_directive(
    stderr: str | None,
    exit_code: int,
    data: str | None,
    error: str | None,
    forwarded: str,
    ssdb_storage: SsdbSQLite3Storage,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The stderr directive of command jobs (until 3.39, any value failed the job).

    'ignore' (the default) reports stderr only in the error of a failed command, 'forward' (urlwatch's 'urlwatch') also
    writes it to webchanges' stderr, 'fail' fails the job on any stderr output, and 'stdout' merges it into the data.
    """
    script = f"import sys; print('out', flush=True); print('err', file=sys.stderr, flush=True); sys.exit({exit_code})"
    job_data: dict[str, Any] = {'command': f'"{sys.executable}" -c "{script}"'}
    if stderr:
        job_data['stderr'] = stderr
    job = JobBase.unserialize(job_data)
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        if error is None:
            assert job_state.exception is None
            assert str(job_state.new_data).replace('\r\n', '\n') == data
        else:
            assert job_state.exception is not None
            assert job.format_error(job_state.exception, '').replace('\r\n', '\n') == error
    assert capsys.readouterr().err.replace('\r\n', '\n') == forwarded


def test_shell_stderr_directive_invalid(ssdb_storage: SsdbSQLite3Storage) -> None:
    """An unknown value of the stderr directive is an error naming the valid ones."""
    job = JobBase.unserialize({'command': 'echo hi', 'stderr': 'nope'})
    with JobState(ssdb_storage, job) as job_state:
        job_state.process()
        assert isinstance(job_state.exception, ValueError)
        assert "Invalid value 'nope' for directive 'stderr'; must be one of ignore, forward, fail, stdout." in str(
            job_state.exception
        )


def test_compared_versions(ssdb_storage: SsdbSQLite3Storage) -> None:
    config_file = data_path.joinpath('config.yaml')
    hooks_file = Path()
    jobs_file = data_path.joinpath('jobs-time.yaml')
    config_storage = YamlConfigStorage(config_file)
    jobs_storage = YamlJobsStorage([jobs_file])
    urlwatch_config = new_command_config(config_file, jobs_file, hooks_file)
    urlwatcher = Urlwatch(urlwatch_config, config_storage, ssdb_storage, jobs_storage)

    # compared_versions = 2
    urlwatcher.jobs[0].command = 'python3 -c "import random; print(random.randint(0, 1))"'
    urlwatcher.jobs[0].compared_versions = 2
    results = set()
    for _ in range(20):
        urlwatcher.run_jobs()
        ssdb_storage._copy_temp_to_permanent(delete=True)
        if urlwatcher.report.job_states[-1].new_data in results:
            assert urlwatcher.report.job_states[-1].verb == 'unchanged'
        else:
            results.add(urlwatcher.report.job_states[-1].new_data)
            assert urlwatcher.report.job_states[-1].verb in {'new', 'changed'}

    # compared_versions = 3  (may trigger fuzzy match search)
    ssdb_storage.flushdb()
    urlwatcher.jobs[0].command = 'python3 -c "import random; print(random.randint(0, 2))"'
    urlwatcher.jobs[0].compared_versions = 3
    results = set()
    for _ in range(20):
        urlwatcher.run_jobs()
        ssdb_storage._copy_temp_to_permanent(delete=True)
        if urlwatcher.report.job_states[-1].new_data in results:
            assert urlwatcher.report.job_states[-1].verb == 'unchanged'
        else:
            results.add(urlwatcher.report.job_states[-1].new_data)
            assert urlwatcher.report.job_states[-1].verb in {'new', 'changed'}
    print(0)
    ssdb_storage.close()


def test_differ_name_not_str_dict_raises_valueerror() -> None:
    job_data = {'differ': [2]}
    with pytest.raises(ValueError) as pytest_wrapped_e:
        JobBase.unserialize(job_data)
    assert str(pytest_wrapped_e.value).splitlines() == [
        "Error in jobs file: Job directive 'differ: [2]' has to be a string or dict:",
        'differ:',
        '- 2',
    ]


@pytest.fixture
def time_jobs_urlwatcher(
    workspace: Path,
    loaded_config_storage: YamlConfigStorage,
) -> Iterator[Urlwatch]:
    """``Urlwatch`` built from ``jobs-time.yaml`` with the job command set to ``echo TEST``.

    Used by the job-state ``verb`` tests below; gives every test a fresh in-memory ssdb that
    supports the ``_copy_temp_to_permanent`` lifecycle.
    """
    jobs_path = workspace / 'jobs-time.yaml'
    cmd = CommandConfig(
        args=[],
        config_path=workspace,
        config_file=workspace / 'config.yaml',
        jobs_def_file=jobs_path,
        hooks_def_file=workspace / 'hooks_example.py',
        ssdb_file=':memory:',  # ty:ignore[invalid-argument-type]
    )
    storage = SsdbSQLite3Storage(':memory:')  # ty:ignore[invalid-argument-type]
    urlwatcher = Urlwatch(cmd, loaded_config_storage, storage, YamlJobsStorage([jobs_path]))
    urlwatcher.jobs[0].command = 'echo TEST'
    urlwatcher.jobs[0].name = 'echo TEST'
    yield urlwatcher
    close_ssdb_storage(storage)


def test_job_states_verb(time_jobs_urlwatcher: Urlwatch) -> None:
    """First run produces ``new``; second run with no change produces ``unchanged``."""
    urlwatcher = time_jobs_urlwatcher
    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[missing-attribute]
    assert urlwatcher.report.job_states[-1].verb == 'new'

    urlwatcher.run_jobs()
    assert urlwatcher.report.job_states[-1].verb == 'unchanged'


def test_job_states_verb_notimestamp_unchanged(time_jobs_urlwatcher: Urlwatch) -> None:
    """A snapshot with ``timestamp=0`` and a re-run still classifies as ``unchanged``."""
    urlwatcher = time_jobs_urlwatcher
    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[missing-attribute]
    assert urlwatcher.report.job_states[-1].verb == 'new'

    guid = urlwatcher.ssdb_storage.get_guids()[0]
    snapshot = urlwatcher.ssdb_storage.load(guid)
    urlwatcher.ssdb_storage.delete(guid)
    urlwatcher.ssdb_storage.save(
        guid=guid,
        snapshot=Snapshot(
            data=snapshot.data,
            timestamp=0,
            tries=1,
            etag=snapshot.etag,
            mime_type=snapshot.mime_type,
            error_data=snapshot.error_data,
        ),
    )
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[missing-attribute]

    urlwatcher.run_jobs()
    assert urlwatcher.report.job_states[-1].verb == 'unchanged'


def test_job_states_verb_notimestamp_changed(time_jobs_urlwatcher: Urlwatch) -> None:
    """Multiple snapshot rewrites (no timestamp / 1 try / both) all stay ``unchanged`` for the same data."""
    urlwatcher = time_jobs_urlwatcher
    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[missing-attribute]
    assert urlwatcher.report.job_states[-1].verb == 'new'

    guid = urlwatcher.jobs[0].guid
    snapshot = urlwatcher.ssdb_storage.load(guid)
    urlwatcher.ssdb_storage.delete(guid)
    urlwatcher.ssdb_storage.save(guid=guid, snapshot=snapshot)
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[missing-attribute]

    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[missing-attribute]
    assert urlwatcher.report.job_states[-1].verb == 'unchanged'

    snapshot = urlwatcher.ssdb_storage.load(guid)
    urlwatcher.ssdb_storage.delete(guid)
    urlwatcher.ssdb_storage.save(guid=guid, snapshot=snapshot)
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)
    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)
    assert urlwatcher.report.job_states[-1].verb == 'unchanged'

    urlwatcher.ssdb_storage.delete(guid)
    new_snapshot = Snapshot(snapshot.data, 0, snapshot.tries, snapshot.etag, snapshot.mime_type, snapshot.error_data)
    urlwatcher.ssdb_storage.save(guid=guid, snapshot=new_snapshot)
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)
    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)
    assert urlwatcher.report.job_states[-1].verb == 'unchanged'

    urlwatcher.ssdb_storage.delete(guid)
    new_snapshot = Snapshot(snapshot.data, 0, 1, snapshot.etag, snapshot.mime_type, {})
    urlwatcher.ssdb_storage.save(guid=guid, snapshot=new_snapshot)
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)
    urlwatcher.run_jobs()
    urlwatcher.ssdb_storage._copy_temp_to_permanent(delete=True)
    assert urlwatcher.report.job_states[-1].verb == 'unchanged'


# ---------------------------------------------------------------- retries directive


class _FlakyHandler(BaseHTTPRequestHandler):
    """Fails the first ``failures`` requests, then answers 200 'ok'.

    A failure resets the connection, or answers with the status code ``mode``.
    """

    count = 0
    failures = 1
    mode = 'reset'
    retry_after: str | None = None

    def do_GET(self) -> None:
        cls = type(self)
        cls.count += 1
        if cls.count <= cls.failures:
            if cls.mode == 'reset':
                # Close with RST instead of FIN
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack('ii', 1, 0))
                self.connection.close()
                return
            self.send_response(int(cls.mode))
            if cls.retry_after:
                self.send_header('Retry-After', cls.retry_after)
            self.send_header('Content-Length', '0')
            self.end_headers()
            return
        body = b'ok'
        self.send_response(200)
        self.send_header('Content-Type', 'text/plain')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


@pytest.fixture
def flaky_server() -> Iterator[str]:
    """A local HTTP server with a _FlakyHandler; yields its URL."""
    _FlakyHandler.count, _FlakyHandler.failures, _FlakyHandler.mode, _FlakyHandler.retry_after = 0, 1, 'reset', None
    server = ThreadingHTTPServer(('127.0.0.1', 0), _FlakyHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}/'
    finally:
        server.shutdown()
        server.server_close()


RETRY_CLIENTS = [
    'httpx2',
    'requests',
    pytest.param('curl_cffi', marks=pytest.mark.skipif(not curl_cffi_is_installed, reason='curl_cffi not installed')),
]


@pytest.mark.parametrize('client', RETRY_CLIENTS)
@pytest.mark.parametrize(('mode', 'retry_after', 'expected_wait'), [('reset', None, 1), ('503', '7', 7)])
def test_retries_transient_error(
    flaky_server: str,
    mocker: pytest_mock.MockerFixture,
    client: str,
    mode: str,
    retry_after: str | None,
    expected_wait: float,
) -> None:
    """With 'retries', a connection reset or a transient HTTP response is retried (issue #196).

    The wait is the server's Retry-After, else the backoff.
    """
    _FlakyHandler.mode, _FlakyHandler.retry_after = mode, retry_after
    sleep = mocker.patch('webchanges.jobs._url.time.sleep')
    job = JobBase.unserialize({'url': flaky_server, 'http_client': client, 'retries': 2, 'timeout': 5})
    with JobState(None, job) as job_state:  # ty:ignore[invalid-argument-type]
        data, _, _ = job.retrieve(job_state)
    assert data == 'ok'
    assert _FlakyHandler.count == 2
    sleep.assert_called_once_with(expected_wait)


@pytest.mark.parametrize('client', RETRY_CLIENTS)
def test_retries_not_set_does_not_retry(flaky_server: str, client: str) -> None:
    """Without 'retries', a failed request is not repeated."""
    job = JobBase.unserialize({'url': flaky_server, 'http_client': client, 'timeout': 5})
    with (
        JobState(None, job) as job_state,  # ty:ignore[invalid-argument-type]
        pytest.raises(Exception) as exc_info,
    ):
        job.retrieve(job_state)
    assert UrlJob.is_transient_error(exc_info.value)
    assert _FlakyHandler.count == 1


def test_retries_exhausted(flaky_server: str, mocker: pytest_mock.MockerFixture) -> None:
    """When every attempt fails, the last error is raised after 1 + 'retries' backed-off attempts."""
    _FlakyHandler.mode, _FlakyHandler.failures = '503', 99
    sleep = mocker.patch('webchanges.jobs._url.time.sleep')
    job = JobBase.unserialize({'url': flaky_server, 'retries': 2, 'timeout': 5})
    with (
        JobState(None, job) as job_state,  # ty:ignore[invalid-argument-type]
        pytest.raises(TransientHTTPError),
    ):
        job.retrieve(job_state)
    assert _FlakyHandler.count == 3
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2]


def test_retries_permanent_error_not_retried(flaky_server: str, mocker: pytest_mock.MockerFixture) -> None:
    """An error that a new attempt cannot fix (e.g. HTTP 404) is not retried."""
    _FlakyHandler.mode = '404'
    sleep = mocker.patch('webchanges.jobs._url.time.sleep')
    job = JobBase.unserialize({'url': flaky_server, 'retries': 2, 'timeout': 5})
    with (
        JobState(None, job) as job_state,  # ty:ignore[invalid-argument-type]
        pytest.raises(HTTPStatusError),
    ):
        job.retrieve(job_state)
    assert _FlakyHandler.count == 1
    sleep.assert_not_called()


@pytest.mark.parametrize(
    ('value', 'expected'),
    [(None, None), ('', None), ('5', 5.0), ('-3', 0.0), ('not a date', None), ('Wed, 21 Oct 2015 07:28:00 GMT', 0.0)],
)
def test_retry_after_seconds(value: str | None, expected: float | None) -> None:
    """A Retry-After header is read as seconds or as an HTTP date (a past one meaning no wait)."""
    assert retry_after_seconds(value) == expected


def test_retry_after_seconds_future_date() -> None:
    """A Retry-After HTTP date in the future is the number of seconds until then."""
    value = email.utils.format_datetime(datetime.now(UTC) + timedelta(seconds=100), usegmt=True)
    seconds = retry_after_seconds(value)
    assert seconds is not None
    assert 95 < seconds <= 100


def test_retry_wait_caps() -> None:
    """The backoff and the server's Retry-After are both capped, so a job can't stall a run."""
    assert UrlJob.retry_wait(ValueError(), 1) == 1
    assert UrlJob.retry_wait(ValueError(), 3) == 4
    assert UrlJob.retry_wait(ValueError(), 20) == RETRY_BACKOFF_MAX
    assert UrlJob.retry_wait(TransientHTTPError('', status_code=429, retry_after=3600), 1) == RETRY_AFTER_MAX
    assert not UrlJob.is_transient_error(TransientHTTPError('', status_code=EMPTY_RESPONSE_STATUS_CODE))


@pytest.mark.parametrize(('ssl_no_verify', 'verify_mode'), [(False, ssl.CERT_REQUIRED), (True, ssl.CERT_NONE)])
def test_ignore_dh_key_too_small_httpx_context(
    mocker: pytest_mock.MockerFixture, ssl_no_verify: bool, verify_mode: ssl.VerifyMode
) -> None:
    """With ignore_dh_key_too_small, httpx2 gets an SSL context with a lowered security level.

    It still verifies certificates against CA certificates (unless ssl_no_verify is set).
    """
    client = mocker.patch('webchanges.jobs._url.httpx2.Client', side_effect=RuntimeError('stop'))
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'ignore_dh_key_too_small': True, 'ssl_no_verify': ssl_no_verify}
    )
    with (
        JobState(None, job) as job_state,  # ty:ignore[invalid-argument-type]
        pytest.raises(RuntimeError, match='stop'),
    ):
        job.retrieve(job_state)
    context = client.call_args.kwargs['verify']
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == verify_mode
    if not ssl_no_verify:
        # httpx2 verifies against the OS certificate store via truststore on Windows/macOS (no CA certificates loaded)
        assert type(context).__module__.startswith('truststore') or context.cert_store_stats()['x509_ca'] > 0


@pytest.mark.parametrize(('verify', 'verify_mode'), [(True, ssl.CERT_REQUIRED), (False, ssl.CERT_NONE)])
def test_weak_dh_requests_adapter(verify: bool, verify_mode: ssl.VerifyMode) -> None:
    """The requests adapter of ignore_dh_key_too_small passes its SSL context to direct and proxied connections."""
    adapter = weak_dh_requests_adapter(verify)
    context = adapter.poolmanager.connection_pool_kw['ssl_context']
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == verify_mode
    assert adapter.proxy_manager_for('http://proxy.example.com:3128').connection_pool_kw['ssl_context'] is context


def test_ignore_dh_key_too_small_requests_mounts_adapter(mocker: pytest_mock.MockerFixture) -> None:
    """With ignore_dh_key_too_small and http_client: requests, HTTPS requests go through the weak-DH adapter."""
    import requests

    adapters: list[str] = []

    def capture(session: requests.Session, *args: Any, **kwargs: Any) -> None:
        adapters.append(type(session.get_adapter('https://www.example.com/')).__name__)
        raise RuntimeError('stop')

    mocker.patch.object(requests.Session, 'request', autospec=True, side_effect=capture)
    job = JobBase.unserialize(
        {'url': 'https://www.example.com/', 'http_client': 'requests', 'ignore_dh_key_too_small': True}
    )
    with (
        JobState(None, job) as job_state,  # ty:ignore[invalid-argument-type]
        pytest.raises(RuntimeError, match='stop'),
    ):
        job.retrieve(job_state)
    assert adapters == ['WeakDHAdapter']


# ---------------------------------------------------------------- HTTP clients behave the same

# UrlJob has one implementation per HTTP client (httpx2, requests, curl_cffi), and the fallback chain between them means
# a user can end up on any of them, so they must give the same data, ETag, media type and error messages.


class _ScriptedHandler(BaseHTTPRequestHandler):
    """Answers each path as set in ``ROUTES``; '/cookies' answers with the Cookie request header received.

    ``ROUTES`` sets the status, Content-Type, body and extra headers of each path.
    """

    ROUTES: dict[str, tuple[int, str | None, bytes, dict[str, str]]] = {
        '/etag': (200, 'text/plain; charset=utf-8', b'hello', {'ETag': '"v1"'}),
        '/no-charset': (200, 'text/plain', 'café crème brûlée naïve résumé façade'.encode(), {}),
        '/redirect': (302, 'text/plain', b'moved', {'Location': '/etag'}),
        '/redirect-html': (301, 'text/html', b'<p>moved</p>', {'Location': 'https://example.com/new'}),
        '/redirect-json': (307, 'application/json', b'{}', {'Location': 'https://example.com/new'}),
        '/redirect-other': (308, 'image/png', b'', {'Location': 'https://example.com/new'}),
        '/not-modified': (304, None, b'', {}),
        '/json-400': (400, 'application/json', b'{"error": "bad",\n "code": 7}', {}),
        '/html-403': (
            403,
            'text/html',
            b'<html><head><title>Forbidden</title></head><body><h1>Access denied</h1><p>Go away</p></body></html>',
            {},
        ),
        '/text-404': (404, 'text/plain', b'not here', {}),
        '/text-500': (500, 'text/plain', b'oops', {}),
        '/text-503': (503, 'text/plain', b'try later', {'Retry-After': '30'}),
    }

    def do_GET(self) -> None:
        if self.path == '/cookies':
            status, content_type, body, extra = 200, 'text/plain', (self.headers.get('Cookie') or '').encode(), {}
        elif self.path == '/redirect-to-localhost':  # to '/cookies' on another host
            port = self.connection.getsockname()[1]
            status, content_type, body, extra = 302, None, b'', {'Location': f'http://localhost:{port}/cookies'}
        else:
            status, content_type, body, extra = self.ROUTES[self.path]
        self.send_response(status)
        if content_type:
            self.send_header('Content-Type', content_type)
        for key, value in extra.items():
            self.send_header(key, value)
        if status != 304:
            self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        if status != 304:
            self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


@pytest.fixture(scope='module')
def scripted_server() -> Iterator[str]:
    """A local HTTP server with a _ScriptedHandler; yields its URL (without a trailing slash)."""
    server = ThreadingHTTPServer(('127.0.0.1', 0), _ScriptedHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_address[1]}'
    finally:
        server.shutdown()
        server.server_close()


def _retrieve(url: str, client: str, **directives: Any) -> tuple[str | bytes, str, str]:
    job = JobBase.unserialize({'url': url, 'http_client': client, 'timeout': 5, **directives})
    with JobState(None, job) as job_state:  # ty:ignore[invalid-argument-type]
        return job.retrieve(job_state)


@pytest.mark.parametrize('client', RETRY_CLIENTS)
@pytest.mark.parametrize(
    ('path', 'directives', 'expected'),
    [
        pytest.param('/etag', {}, ('hello', '"v1"', 'text/plain'), id='etag'),
        pytest.param('/no-charset', {}, ('café crème brûlée naïve résumé façade', '', 'text/plain'), id='no-charset'),
        pytest.param('/redirect', {}, ('hello', '', 'text/plain'), id='followed-redirect-drops-etag'),
        pytest.param(
            '/redirect', {'no_redirects': True}, ('Redirect 302 Found to /etag:\nmoved', '', 'text/plain'), id='text'
        ),
        pytest.param(
            '/redirect-html',
            {'no_redirects': True},
            (
                (
                    'Redirect <b>301 Moved Permanently</b> to <a href="https://example.com/new">'
                    'https://example.com/new</a>:<br><p>moved</p>'
                ),
                '',
                'text/html',
            ),
            id='html',
        ),
        pytest.param(
            '/redirect-json',
            {'no_redirects': True},
            ('{"Redirect 307 Temporary Redirect":"https://example.com/new"}', '', 'application/json'),
            id='json',
        ),
        pytest.param(
            '/redirect-other',
            {'no_redirects': True},
            ('Redirect 308 Permanent Redirect to https://example.com/new.', '', 'image/png'),
            id='other',
        ),
    ],
)
def test_http_clients_response(
    scripted_server: str, client: str, path: str, directives: dict[str, Any], expected: tuple[str, str, str]
) -> None:
    """Every HTTP client returns the same data, ETag and media type.

    Including for a redirect not followed (no_redirects directive), whose data describes it according to its media type.
    """
    assert _retrieve(scripted_server + path, client, **directives) == expected


@pytest.mark.parametrize('client', RETRY_CLIENTS)
@pytest.mark.parametrize(
    ('path', 'transient', 'message', 'retry_after'),
    [
        pytest.param(
            '/json-400',
            False,
            '400 Client Error: Bad Request for url: {url}\n{{"error":"bad","code":7}}',
            None,
            id='json',
        ),
        pytest.param(
            '/html-403', False, '403 Client Error: Forbidden for url: {url}\n# Access denied\nGo away', None, id='html'
        ),
        pytest.param('/text-404', False, '404 Client Error: Not Found for url: {url}', None, id='404-no-body'),
        pytest.param('/text-500', True, '500 Server Error: Internal Server Error for url: {url}\noops', None, id='500'),
        pytest.param(
            '/text-503', True, '503 Server Error: Service Unavailable for url: {url}\ntry later', 30.0, id='503'
        ),
    ],
)
def test_http_clients_error_response(
    scripted_server: str, client: str, path: str, transient: bool, message: str, retry_after: float | None
) -> None:
    """Every HTTP client raises the same error message for an HTTP error.

    The response body is appended (except for a 404): JSON compacted, HTML converted to text without its title, else as
    is. 429 and 5xx errors are transient and carry the server's Retry-After.
    """
    url = scripted_server + path
    with pytest.raises(Exception) as exc_info:
        _retrieve(url, client)
    assert str(exc_info.value) == message.format(url=url)
    assert isinstance(exc_info.value, TransientHTTPError) is transient
    if transient:
        assert exc_info.value.retry_after == retry_after  # ty:ignore[missing-attribute]


@pytest.mark.parametrize('client', RETRY_CLIENTS)
def test_http_clients_not_modified(scripted_server: str, client: str) -> None:
    """Every HTTP client raises NotModifiedError for an HTTP 304 response."""
    with pytest.raises(NotModifiedError):
        _retrieve(scripted_server + '/not-modified', client)


@pytest.mark.parametrize('client', RETRY_CLIENTS)
def test_http_clients_send_cookies(scripted_server: str, client: str) -> None:
    """Every HTTP client sends the cookies of the 'cookies' directive, except those set to null."""
    data, _, _ = _retrieve(scripted_server + '/cookies', client, cookies={'session': 'abc', 'tracking': None})
    assert data == 'session=abc'


@pytest.mark.parametrize('client', RETRY_CLIENTS)
def test_http_clients_send_cookies_after_initialization_url_on_another_host(scripted_server: str, client: str) -> None:
    """The cookies reach url also when initialization_url is on another host (curl_cffi sent them to the first only)."""
    init_url = scripted_server.replace('127.0.0.1', 'localhost') + '/etag'
    data, _, _ = _retrieve(
        scripted_server + '/cookies', client, initialization_url=init_url, cookies={'session': 'abc'}
    )
    assert data == 'session=abc'


@pytest.mark.parametrize(
    ('client', 'expected'), [('httpx2', 'session=abc'), ('requests', 'session=abc'), ('curl_cffi', '')]
)
def test_http_clients_cookies_after_redirect_to_another_host(scripted_server: str, client: str, expected: str) -> None:
    """After a redirect to another host, httpx2 and requests still send the cookies, curl_cffi does not (documented)."""
    if client == 'curl_cffi' and not curl_cffi_is_installed:
        pytest.skip('curl_cffi not installed')
    data, _, _ = _retrieve(scripted_server + '/redirect-to-localhost', client, cookies={'session': 'abc'})
    assert data == expected


@pytest.mark.parametrize(
    ('final_url', 'url', 'expected'),
    [
        (
            'https://example.com/landing;token=abc',
            'https://example.com/data?t={token}',
            'https://example.com/data?t=abc',
        ),
        (
            'https://example.com/landing;token=abc;sid=x9',
            'https://example.com/data?t={token}&s={sid}',
            'https://example.com/data?t=abc&s=x9',
        ),
        ('https://example.com/landing', 'https://example.com/data', 'https://example.com/data'),
    ],
    ids=['one-param', 'two-params', 'no-params'],
)
def test_resolve_initialization_url(final_url: str, url: str, expected: str) -> None:
    """The ;-separated parameters of the URL that initialization_url lands on are substituted into 'url'."""
    job = cast('UrlJob', JobBase.unserialize({'url': url, 'initialization_url': 'https://example.com/'}))
    assert job._resolve_initialization_url(final_url) == expected


def test_resolve_initialization_url_missing_key() -> None:
    job = cast(
        'UrlJob',
        JobBase.unserialize({'url': 'https://example.com/{sid}', 'initialization_url': 'https://example.com/'}),
    )
    with pytest.raises(ValueError, match=r"did not find key 'sid'"):
        job._resolve_initialization_url('https://example.com/landing;token=abc')


class _RecordingHandler(BaseHTTPRequestHandler):
    """Records the host, method, Content-Type, Cookie and body of each request.

    Every path but '/pixel.png' is a page loading an image from the host third-party.test.
    """

    requests: ClassVar[list[tuple[str, str, str | None, str | None, bytes]]] = []

    def do_GET(self) -> None:
        host, port = self.headers['Host'].split(':')
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        self.requests.append((host, self.command, self.headers.get('Content-Type'), self.headers.get('Cookie'), body))
        page = b'' if self.path == '/pixel.png' else f'<img src="http://third-party.test:{port}/pixel.png">'.encode()
        self.send_response(200)
        self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    do_POST = do_PUT = do_GET  # noqa: N815

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        pass


@pytest.fixture
def recording_server() -> Iterator[int]:
    """A local HTTP server with a _RecordingHandler; yields its port (see _browser_retrieve for its host names)."""
    _RecordingHandler.requests.clear()
    server = ThreadingHTTPServer(('127.0.0.1', 0), _RecordingHandler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


def _browser_retrieve(**directives: Any) -> None:
    """Run a browser job in Chrome, which resolves all the hosts ending in .test to the local server."""
    job = JobBase.unserialize(
        {'use_browser': True, 'switches': ['host-resolver-rules=MAP *.test 127.0.0.1'], 'timeout': 20, **directives}
    )
    with JobState(None, job) as job_state:  # ty:ignore[invalid-argument-type]
        job.retrieve(job_state)


@playwright_required
def test_browser_sends_cookies_to_job_hosts_only(recording_server: int) -> None:
    """A browser job sends its cookies to the hosts of url and initialization_url, not to other sites of the page."""
    _browser_retrieve(
        url=f'http://site.test:{recording_server}/',
        initialization_url=f'http://init.test:{recording_server}/init',
        cookies={'session': 'abc', 'tracking': None},
    )
    assert {host: cookie for host, _, _, cookie, _ in _RecordingHandler.requests} == {
        'init.test': 'session=abc',
        'site.test': 'session=abc',
        'third-party.test': None,
    }


@playwright_required
@pytest.mark.parametrize(
    ('directives', 'expected'),
    [
        pytest.param(
            {'data': {'q': 'a b', 'n': 1}}, ('POST', 'application/x-www-form-urlencoded', b'q=a+b&n=1'), id='form'
        ),
        pytest.param(
            {'data': {'q': 'café'}, 'data_as_json': True},
            ('POST', 'application/json', '{"q":"café"}'.encode()),
            id='json',
        ),
        pytest.param({'data': 'q=a%20b'}, ('POST', 'application/x-www-form-urlencoded', b'q=a%20b'), id='str'),
        pytest.param(
            {'method': 'PUT', 'data': '{"q": 1}', 'headers': {'Content-Type': 'text/plain'}},
            ('PUT', 'text/plain', b'{"q": 1}'),
            id='put-with-content-type-header',
        ),
    ],
)
def test_browser_sends_data(
    recording_server: int, directives: dict[str, Any], expected: tuple[str, str, bytes]
) -> None:
    """A browser job sends 'data' as the HTTP clients do, with its Content-Type on its own request only."""
    _browser_retrieve(url=f'http://site.test:{recording_server}/', cookies={'session': 'abc'}, **directives)
    (_, *request, cookie, body), *images = _RecordingHandler.requests  # Chrome may request the image more than once
    assert (*request, body) == expected
    assert cookie == 'session=abc'  # the route sending the data keeps the cookies
    assert {image[:3] for image in images} == {('third-party.test', 'GET', None)}
