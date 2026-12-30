"""Test reporting, primarily handling of diffs."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import logging
import re
import smtplib
import socket
import sys
import traceback
from smtplib import SMTPAuthenticationError
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, cast

import pytest

try:
    from httpx2 import UnsupportedProtocol
except ImportError:
    from requests.exceptions import MissingSchema as UnsupportedProtocol

from webchanges import mailer as mailer_module
from webchanges.handler import JobState, Report
from webchanges.jobs import JobBase
from webchanges.mailer import SMTP_TIMEOUT, SMTPMailer, smtp_have_password, smtp_set_password
from webchanges.reporters import ReporterBase, TelegramReporter
from webchanges.storage import DEFAULT_CONFIG
from webchanges.util import SettingError

if TYPE_CHECKING:
    from pathlib import Path
    from typing import Self

    from webchanges.storage import _ConfigReportStdout

try:
    from keyring.errors import NoKeyringError
except ImportError:
    NoKeyringError = None

try:
    from matrix_client.errors import MatrixError
except ImportError:
    MatrixError = Exception


matrix_client_is_installed = importlib.util.find_spec('matrix_client') is not None
slixmpp_is_installed = importlib.util.find_spec('slixmpp') is not None
# pushbullet.py not maintained, breaks at Python 3.12 or 3.13. See https://pypi.org/project/pushbullet.py/
pushbullet_broken = sys.version_info >= (3, 13) or sys.platform == 'win32'


ALL_REPORTERS = [
    reporter for reporter in DEFAULT_CONFIG['report'] if reporter not in {'tz', 'html', 'text', 'markdown'}
]


class UrlwatchTest:
    """A mock Urlwatch class for testing.

    Each instance carries its own deep copy of the default configuration, so that a test mutating a report's config
    can corrupt neither the shared DEFAULT_CONFIG nor the other tests.
    """

    def __init__(self) -> None:
        self.config_storage = SimpleNamespace(config=copy.deepcopy(DEFAULT_CONFIG))


def build_test_report() -> Report:
    """Builds a report with mock data for testing.

    :return: The test report.
    """

    def build_job(name: str, url: str, old: str, new: str) -> JobState:
        """Builds a job state with mock data for testing.

        :param name: The name of the job.
        :param url: The URL of the job.
        :param old: The old data of the job.
        :param new: The new data of the job.
        :return: The job state.
        """
        job = JobBase.unserialize({'name': name, 'url': url})

        # Can pass in None for ssdb_storage as we are not going to load or save the job state for testing; also no
        # need to use it as context manager, since no processing is called on the job
        job_state = JobState(None, job)  # ty:ignore[invalid-argument-type]

        job_state.old_data = old
        job_state.old_timestamp = 1605147837.511478  # initial release of webchanges!
        job_state.new_data = new
        job_state.new_timestamp = 1605147837.511478

        return job_state

    def set_error(job_state: JobState, message: str) -> JobState:
        """Sets an error on the job state.

        :param job_state: The job state to set the error on.
        :param message: The error message.
        :return: The job state with the error set.
        """
        try:
            raise ValueError(message)
        except ValueError as e:
            job_state.exception = e
            job_state.traceback = job_state.job.format_error(e, traceback.format_exc())

        return job_state

    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    test_report.new(build_job('Newly Added', 'https://example.com/new', '', ''))
    test_report.changed(
        build_job(
            'Something Changed',
            'https://example.com/changed',
            """
    Unchanged Line
    Previous Content
    Another Unchanged Line
    """,
            """
    Unchanged Line
    Updated Content
    Another Unchanged Line
    """,
        )
    )
    test_report.changed_no_report(build_job('Newly Added', 'https://example.com/changed_no_report', '', ''))
    test_report.unchanged(
        build_job('Same As Before', 'https://example.com/unchanged', 'Same Old, Same Old\n', 'Same Old, Same Old\n')
    )
    test_report.error(
        set_error(
            build_job(
                'Error Reporting',
                'https://example.com/error',
                '',
                '',
            ),
            'Sample error text',
        )
    )

    return test_report


@pytest.mark.filterwarnings('ignore::getpass.GetPassWarning')  # headless runs cannot control terminal echo
def test_smtp_password() -> None:
    if NoKeyringError is not None:
        try:
            assert smtp_have_password('fdsfdsfdsafdsf', '') is False
        except NoKeyringError:
            pass
        with pytest.raises((OSError, ImportError, NoKeyringError)):
            smtp_set_password('', '')
    else:
        assert smtp_have_password('fdsfdsfdsafdsf', '') is False


@pytest.mark.parametrize('reporter', ALL_REPORTERS)
def test_reporters(reporter: str, capsys: pytest.CaptureFixture) -> None:
    test_report = build_test_report()
    match reporter:
        case 'email':
            if NoKeyringError is not None:
                with pytest.raises((ValueError, NoKeyringError)) as pytest_wrapped_e:
                    test_report.finish_one(reporter, check_enabled=False)
            else:
                with pytest.raises(ValueError) as pytest_wrapped_e:
                    test_report.finish_one(reporter, check_enabled=False)
            assert sum(
                [
                    x in str(pytest_wrapped_e.value)
                    for x in (
                        'No password available in keyring for localhost ',
                        'No password available for localhost ',
                        'No recommended backend was available.',
                    )
                ]
            )
        case 'xmpp':
            if not slixmpp_is_installed:
                pytest.skip("'slixmpp' not installed")
            elif NoKeyringError is not None:
                with pytest.raises((ValueError, NoKeyringError)) as pytest_wrapped_e:
                    test_report.finish_one(reporter, check_enabled=False)
                assert sum(
                    [
                        x in str(pytest_wrapped_e.value)
                        for x in (
                            'No password available in keyring for ',
                            'No recommended backend was available.',
                        )
                    ]
                )
        case 'ifttt' | 'mailgun' | 'prowl' | 'pushover':
            with pytest.raises(RuntimeError) as pytest_wrapped_e:
                test_report.finish_one(reporter, check_enabled=False)
            assert reporter in str(pytest_wrapped_e.value).lower()
        case 'telegram':
            with pytest.raises(SettingError, match='Telegram bot token not found'):
                test_report.finish_one(reporter, check_enabled=False)
        case 'pushbullet':
            if not pushbullet_broken:
                with pytest.raises(RuntimeError) as pytest_wrapped_e:
                    test_report.finish_one(reporter, check_enabled=False)
                assert reporter in str(pytest_wrapped_e.value).lower()
        case 'matrix':
            if not matrix_client_is_installed:
                pytest.skip("'matrix' not installed")
            with pytest.raises(MatrixError) as pytest_wrapped_e:
                test_report.finish_one(reporter, check_enabled=False)
            assert str(pytest_wrapped_e.value) == 'No scheme in homeserver url '
        case 'discord' | 'gotify' | 'ntfy' | 'webhook':
            with pytest.raises(UnsupportedProtocol) as pytest_wrapped_e:
                test_report.finish_one(reporter, check_enabled=False)
            err_msg = str(pytest_wrapped_e.value)
            assert (
                err_msg == "Request URL is missing an 'http://' or 'https://' protocol."
                or err_msg == "Invalid URL '': No scheme supplied. Perhaps you meant https://?"
            )
        case 'run_command':
            # if os.getenv('GITHUB_ACTIONS'):
            #     pytest.skip('GitHub Actions Test triggers exit code 141 in ')
            with pytest.raises(ValueError) as pytest_wrapped_e:
                test_report.finish_one(reporter, check_enabled=False)
            assert str(pytest_wrapped_e.value) == 'Reporter "run_command" needs a command'
            if sys.platform == 'win32':
                test_report.config['report']['run_command']['command'] = 'cmd /C echo TEST'  # ty:ignore[invalid-assignment]
            else:
                test_report.config['report']['run_command']['command'] = 'echo TEST'
            test_report.finish_one(reporter, check_enabled=False)
            assert capsys.readouterr().out == 'TEST\n'
        case 'github_issue':
            pytest.skip('We cannot create GitHub issues')
        case _:
            if reporter != 'browser':
                test_report.config['footnote'] = 'Footnote'
                test_report.finish_one(reporter, check_enabled=False)
            elif sys.breakpointhook.__module__ != 'sys':  # debug, browser
                test_report.config['report']['html']['separate'] = True
                test_report.config['footnote'] = 'Footnote'
                test_report.finish_one(reporter, check_enabled=False)


def build_tagged_report() -> Report:
    """Builds a report of three changed jobs tagged 'personal', ['team', 'ops'] and nothing at all.

    :return: The test report.
    """

    def build_job_state(name: str, tags: str | list[str] | None) -> JobState:
        job = JobBase.unserialize({'name': name, 'url': f'https://example.com/{name}', 'tags': tags})
        job_state = JobState(None, job)  # ty:ignore[invalid-argument-type]
        job_state.old_data = 'old\n'
        job_state.old_timestamp = 1605147837.511478
        job_state.new_data = 'new\n'
        job_state.new_timestamp = 1605147837.511478
        return job_state

    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    test_report.changed(build_job_state('personal', 'personal'))
    test_report.changed(build_job_state('team', ['team', 'ops']))
    test_report.changed(build_job_state('untagged', None))
    return test_report


def stdout_config(**directives: object) -> _ConfigReportStdout:
    """Returns a configuration of the (enabled, uncolored) stdout reporter with the directives given."""
    defaults = cast('dict[str, Any]', copy.deepcopy(DEFAULT_CONFIG['report']['stdout']))
    return {**defaults, 'enabled': True, 'color': False, **directives}


def test_reporter_configured_multiple_times(capsys: pytest.CaptureFixture[str]) -> None:
    """A reporter configured with a list of configurations runs once per configuration, each on its own tags."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = [
        stdout_config(tags=['personal']),
        stdout_config(tags='team'),  # a single tag needs no list
    ]
    test_report.finish(jobs_file=[])

    out = capsys.readouterr().out
    assert out.count('CHANGED: personal') == 2  # once in the summary and once in the details
    assert out.count('CHANGED: team') == 2
    assert 'CHANGED: untagged' not in out
    assert test_report.reporters_enabled is True
    assert [(state.job.pretty_name(), state.reported_count) for state in test_report.job_states] == [
        ('personal', 1),
        ('team', 1),
        ('untagged', 0),
    ]


def test_reporter_without_tags_reports_on_every_job(capsys: pytest.CaptureFixture[str]) -> None:
    """A reporter with no 'tags' directive reports on every job, tagged or not, and its footer is unchanged."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config()
    test_report.finish(jobs_file=[])

    out = capsys.readouterr().out
    assert out.count('CHANGED: personal') == 2
    assert out.count('CHANGED: untagged') == 2
    assert 'Checked 3 sources in ' in out
    assert 'this report covers' not in out
    assert all(state.reported_count == 1 for state in test_report.job_states)


def test_reporter_tags_add_coverage_to_footer(capsys: pytest.CaptureFixture[str]) -> None:
    """A reporter restricted by tags states in its footer how many of the jobs run it covers."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config(tags=['personal', 'team'])
    test_report.finish(jobs_file=[])

    out = capsys.readouterr().out
    assert 'Checked 3 sources in ' in out
    assert '; this report covers 2.' in out


def test_reporter_tags_matching_no_job(capsys: pytest.CaptureFixture[str]) -> None:
    """A reporter whose tags match no job reports nothing, but still counts as enabled."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config(tags=['nonexistent'])
    test_report.finish(jobs_file=[])

    assert capsys.readouterr().out == ''
    assert test_report.reporters_enabled is True
    assert all(state.reported_count == 0 for state in test_report.job_states)


def test_no_reporters_enabled(caplog: pytest.LogCaptureFixture) -> None:
    """With every reporter disabled, submit_all warns and reports that none was enabled."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config(enabled=False)
    test_report.finish(jobs_file=[])

    assert test_report.reporters_enabled is False
    assert 'No reporters enabled.' in caplog.text


def test_disabled_reporter_in_list_is_skipped(capsys: pytest.CaptureFixture[str]) -> None:
    """Only the enabled configurations of a reporter configured multiple times are run."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = [
        stdout_config(enabled=False, tags=['personal']),
        stdout_config(tags=['team']),
    ]
    test_report.finish(jobs_file=[])

    out = capsys.readouterr().out
    assert 'CHANGED: personal' not in out
    assert out.count('CHANGED: team') == 2


def test_finish_one_of_reporter_configured_multiple_times(capsys: pytest.CaptureFixture[str]) -> None:
    """finish_one runs every configuration of the named reporter."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = [stdout_config(tags=['personal']), stdout_config(tags=['team'])]
    test_report.finish_one('stdout')

    out = capsys.readouterr().out
    assert out.count('CHANGED: personal') == 2
    assert out.count('CHANGED: team') == 2


def test_finish_one_can_ignore_tags(capsys: pytest.CaptureFixture[str]) -> None:
    """apply_tags=False (used by --test-reporter and --errors) reports on every job regardless of the tags."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config(tags=['nonexistent'])
    test_report.finish_one('stdout', apply_tags=False)

    out = capsys.readouterr().out
    assert out.count('CHANGED: personal') == 2
    assert out.count('CHANGED: untagged') == 2


def test_finish_one_of_disabled_reporter_raises() -> None:
    """finish_one of a reporter with no enabled configuration raises, as before."""
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = [stdout_config(enabled=False), stdout_config(enabled=False)]
    with pytest.raises(ValueError, match=r'^Reporter not enabled: stdout$'):
        test_report.finish_one('stdout')


@pytest.mark.parametrize(('color', 'intensity'), [(True, '9'), ('bright', '9'), ('normal', '3')])
def test_stdout_reporter_colors(
    color: bool | str, intensity: str, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stdout reporter emits ANSI escape sequences when stdout is a console that supports them."""
    monkeypatch.setattr(sys.stdout, 'isatty', lambda: True)
    monkeypatch.setattr('webchanges.reporters._stdout._enable_windows_ansi', lambda: True)
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config(color=color)
    test_report.finish_one('stdout')

    out = capsys.readouterr().out
    assert f'CHANGED: [{intensity}4mpersonal (' in out  # blue status line
    assert f'[{intensity}1m-old[0m' in out  # red deletion
    assert f'[{intensity}2m+new[0m' in out  # green addition


def test_stdout_reporter_no_colors_without_console_support(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The stdout reporter emits no ANSI escape sequences when the console cannot process them (e.g. old Windows)."""
    monkeypatch.setattr(sys.stdout, 'isatty', lambda: True)
    monkeypatch.setattr('webchanges.reporters._stdout._enable_windows_ansi', lambda: False)
    test_report = build_tagged_report()
    test_report.config['report']['stdout'] = stdout_config(color=True)
    test_report.finish_one('stdout')

    out = capsys.readouterr().out
    assert 'CHANGED: personal' in out
    assert '[' not in out


def test_html_markdown_to_html_extras() -> None:
    """Emphasis within words is off by default; the job's markdown_extras can reinstate it."""
    from webchanges.reporters import HtmlReporter

    assert HtmlReporter.markdown_to_html('snake_case_name\n_word_') == 'snake_case_name<br>\n<em>word</em>'
    assert HtmlReporter.markdown_to_html('snake_case_name', None, {'middle-word-em': True}) == 'snake<em>case</em>name'


def test_html_markdown_to_html_tables() -> None:
    """Markdown table rows are rendered as an HTML table, unless the job's markdown_tables is false."""
    from webchanges.reporters import HtmlReporter

    text = 'Prices\n| Model | Price |\n| --- | --- |\n| [A](https://a.com) | **$1** |\nEnd'
    cell = 'border:1px solid #999;padding:2px 6px;vertical-align:top;'
    assert HtmlReporter.markdown_to_html(text) == (
        'Prices\n'
        '<table style="border-collapse:collapse;">'
        f'<tr><th style="{cell}">Model</th><th style="{cell}">Price</th></tr>'
        f'<tr><td style="{cell}"><a style="font-family:inherit" rel="noopener" target="_blank" href="https://a.com">A'
        f'</a></td><td style="{cell}"><strong>$1</strong></td></tr>'
        '</table>\n'
        'End'
    )
    assert HtmlReporter.markdown_to_html(text, markdown_tables=False).count('<br>') == 4


def _html_report(data: str, mime_type: str, **directives: Any) -> str:
    """Return the HTML report of a new job with the data."""
    from webchanges.reporters import HtmlReporter

    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    job = JobBase.unserialize({'url': 'https://example.com/', **directives})
    job_state = JobState(None, job)  # ty:ignore[invalid-argument-type]
    job_state.new_data = data
    job_state.new_mime_type = mime_type
    test_report.new(job_state)
    config = test_report.config
    reporter = HtmlReporter(
        test_report,
        config['report']['html'],  # ty:ignore[invalid-argument-type]
        test_report.job_states,
        1.0,
        [],
        config['differ_defaults'],
    )
    return '\n'.join(reporter.submit())


def test_html_report_policy_comes_first() -> None:
    """The policy stopping scripts applies only to what follows it, so nothing with data can come before it."""
    report = _html_report('a', 'text/plain', name='</title><script>b</script>')
    assert report.startswith(
        '<!DOCTYPE html>\n<html>\n<head>\n<meta http-equiv="Content-Security-Policy" content="script-src \'none\'; '
    )
    assert '&lt;/title&gt;&lt;script&gt;b&lt;/script&gt;</title>' in report
    assert '<script' not in report


@pytest.mark.parametrize('mime_type', ['text/plain', 'text/markdown', 'text/html'])
def test_html_report_has_no_redirect(mime_type: str) -> None:
    """The data cannot add a <meta> tag, which could redirect the report to another page."""
    data = 'a <meta http-equiv="refresh" content="0;url=https://example.com/"> b <META\nhttp-equiv=refresh> <metal>'
    before, content = _html_report(data, mime_type).split('<h3>', 1)
    assert before.count('<meta ') == 5
    assert content.lower().count('&lt;meta') >= 2
    assert not re.search(r'<meta\b', content, re.IGNORECASE)


@pytest.mark.parametrize('monospace', [True, False])
def test_html_report_escapes_plain_text(monospace: bool) -> None:
    """Tags in data that is not HTML are shown as they are."""
    assert '&lt;b&gt;a&lt;/b&gt; &amp;amp;' in _html_report('<b>a</b> &amp;', 'text/plain', monospace=monospace)
    assert '<b>a</b>' in _html_report('<b>a</b>', 'text/html', monospace=monospace)


def test_html_report_rst(tmp_path: Path) -> None:
    """ReStructuredText data is converted, but cannot include files or raw HTML."""
    pytest.importorskip('docutils')
    file = tmp_path.joinpath('file.txt')
    file.write_text('private')
    data = f'*a*\n\n.. include:: {file.as_posix()}\n\n.. raw:: html\n\n   <u>raw</u>\n\n*b*\n'
    report = _html_report(data, 'text/x-rst')
    assert '<em>a</em>' in report
    assert '<em>b</em>' in report
    assert 'private' not in report
    assert '<u>' not in report


def _browser_reporter_report(old: str, new: str) -> tuple[Report, ReporterBase]:
    """Return a report with one changed job, and a browser reporter for it."""
    from webchanges.reporters import BrowserReporter

    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    job_state = JobState(None, JobBase.unserialize({'url': 'https://example.com/'}))  # ty:ignore[invalid-argument-type]
    job_state.old_data = old
    job_state.new_data = new
    job_state.old_timestamp = job_state.new_timestamp = 1605147837.511478
    test_report.changed(job_state)
    reporter = BrowserReporter(
        test_report,
        test_report.config['report']['browser'],  # ty:ignore[invalid-argument-type]
        test_report.job_states,
        1.0,
        [],
        test_report.config['differ_defaults'],
    )
    return test_report, reporter


def test_browser_reporter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The HTML report is written in UTF-8 to a temporary file, opened in the browser, then deleted."""
    import time
    import webbrowser
    from pathlib import Path
    from urllib.parse import urlsplit
    from urllib.request import url2pathname

    opened: dict[str, Any] = {}

    def fake_open(uri: str) -> bool:
        opened['path'] = Path(url2pathname(urlsplit(uri).path))
        opened['html'] = opened['path'].read_bytes().decode()  # strict UTF-8
        return True

    monkeypatch.setattr(webbrowser, 'open', fake_open)
    monkeypatch.setattr(time, 'sleep', lambda _seconds: None)
    _report, reporter = _browser_reporter_report('Price: 1 €\n', 'Price: 2 €\n')
    reporter.submit()
    assert opened['html'].startswith('<!DOCTYPE html>')
    assert 'Price: 2 €' in opened['html']
    assert not opened['path'].exists()


def test_browser_reporter_nothing_to_report(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing is opened when the only change turns out to have no reportable diff (e.g. whitespace only)."""
    import webbrowser

    monkeypatch.setattr(webbrowser, 'open', lambda _uri: pytest.fail('browser opened'))
    _report, reporter = _browser_reporter_report('Price: 1\n', 'Price:   1\n')
    reporter.job_states[0].job.differ = {'name': 'wdiff'}
    reporter.submit()
    assert reporter.job_states[0].verb == 'changed,no_report'


def test_markdown_reporter_new_job_reports_content() -> None:
    """A new job is reported with its content, as by the text and HTML reporters, not as a diff against nothing."""
    from webchanges.reporters import MarkdownReporter

    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    job_state = JobState(None, JobBase.unserialize({'url': 'https://example.com/new'}))  # ty:ignore[invalid-argument-type]
    job_state.new_data = '--- a\nline two'
    job_state.new_timestamp = 1605147837.511478
    test_report.new(job_state)
    reporter = MarkdownReporter(
        test_report,
        {},  # ty:ignore[invalid-argument-type]
        test_report.job_states,
        1.0,
        [],
        test_report.config['differ_defaults'],
    )
    out = '\n'.join(reporter.submit())
    assert '\n--- a\nline two\n' in out  # unchanged: not taken for the header of a unified diff
    assert '@@' not in out


@pytest.mark.parametrize('report_new', [True, False])
@pytest.mark.parametrize('kind', ['html', 'markdown', 'text'])
def test_report_new(kind: str, report_new: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """The content of a new job is reported only if report_new is true, but that of a job being tested always is."""
    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    config = cast('dict[str, Any]', test_report.config['report'])[kind]
    monkeypatch.setitem(config, 'report_new', report_new)
    for name, add in (('first', test_report.new), ('second', test_report.new)):
        job = JobBase.unserialize({'url': f'https://example.com/{name}', 'name': f'{name} job'})
        job_state = JobState(None, job)  # ty:ignore[invalid-argument-type]
        job_state.new_data = f'content of the {name}'
        job_state.new_mime_type = 'text/plain'
        add(job_state)
    test_report.job_states[1].verb = 'test'  # ty:ignore[invalid-assignment]
    monkeypatch.setattr(test_report, 'get_filtered_job_states', lambda job_states: job_states)
    reporter = ReporterBase.__subclasses__[kind](
        test_report, config, test_report.job_states, 1.0, [], test_report.config['differ_defaults']
    )
    out = '\n'.join(reporter.submit())
    assert 'first job' in out
    assert ('content of the first' in out) is report_new
    assert 'content of the second' in out


@pytest.mark.parametrize('report_new', [True, False])
@pytest.mark.parametrize('kind', ['html', 'markdown', 'text'])
def test_note(kind: str, report_new: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """The note of a job follows its header, whether or not the content is reported."""
    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    config = cast('dict[str, Any]', test_report.config['report'])[kind]
    monkeypatch.setitem(config, 'report_new', report_new)
    job = JobBase.unserialize({'url': 'https://example.com/', 'name': 'a job', 'note': 'the note'})
    job_state = JobState(None, job)  # ty:ignore[invalid-argument-type]
    job_state.new_data = 'the content'
    job_state.new_mime_type = 'text/plain'
    test_report.new(job_state)
    reporter = ReporterBase.__subclasses__[kind](
        test_report, config, test_report.job_states, 1.0, [], test_report.config['differ_defaults']
    )
    out = '\n'.join(reporter.submit())
    assert out.count('the note') == 1
    assert out.rindex('a job') < out.index('the note')
    if report_new:
        assert out.index('the note') < out.index('the content')


def test_markdown_reporter_code_span_diff_headers() -> None:
    """The header and range lines of a unified diff become code spans, closed before the line break."""
    from webchanges.reporters import MarkdownReporter

    diff = '--- @ old\n+++ @ new\n@@ -1 +1 @@\n-a\n+b'
    assert MarkdownReporter._code_span_diff_headers(diff) == '`--- @ old`\n`+++ @ new`\n`@@ -1 +1 @@`\n-a\n+b'
    assert MarkdownReporter._code_span_diff_headers('text\n@@ -1 +1 @@') == 'text\n@@ -1 +1 @@'


def _smtp_handshake_transcript(host: str, port: int) -> str:
    """Return a transcript of a fresh EHLO exchange with an SMTP server, to explain an unexpected mailer failure."""
    transcript = io.StringIO()
    try:
        with contextlib.redirect_stderr(transcript), smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT) as server:
            server.set_debuglevel(1)
            code, reply = server.ehlo()
            transcript.write(
                f'\nlocal_hostname sent in EHLO: {server.local_hostname!r} (socket.getfqdn(): {socket.getfqdn()!r})\n'
                f'EHLO reply: {code} {reply!r}\nextensions: {sorted(server.esmtp_features)}\n'
            )
    except (OSError, smtplib.SMTPException) as e:
        transcript.write(f'\nhandshake failed: {type(e).__name__}: {e}\n')
    return transcript.getvalue()


def test_mailer_send() -> None:
    # Amazon SES answers each failed AUTH mechanism with 535 and keeps the connection open, so smtplib raises
    # SMTPAuthenticationError. Gmail (used until 3.38) now drops the connection after the first failed mechanism,
    # which smtplib surfaces as SMTPServerDisconnected.
    host, port = 'email-smtp.us-east-1.amazonaws.com', 587
    mailer = SMTPMailer(
        smtp_user='test@example.com',
        smtp_server=host,
        smtp_port=port,
        tls=True,
        auth=True,
        insecure_password='password',  # noqa: S106 possible hardcoded password
    )
    try:
        with pytest.raises(SMTPAuthenticationError) as pytest_wrapped_e:
            mailer.send(msg=None)
    except smtplib.SMTPException as e:
        # Any other SMTP error (e.g. 'STARTTLS extension not supported by server') usually means the server rejected
        # the EHLO greeting; include what it said so that the cause is visible in the CI log
        pytest.fail(f'{type(e).__name__}: {e}\n{_smtp_handshake_transcript(host, port)}')
    assert pytest_wrapped_e.value.smtp_code == 535


def _fake_smtp(calls: list[tuple]) -> type:
    """A stand-in for smtplib.SMTP that records the calls made to it, in order."""

    class FakeSMTP:
        def __init__(self, host: str, port: int, local_hostname: str | None, timeout: float) -> None:
            calls.append(('connect', host, port, local_hostname, timeout))  # the real one connects here

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def ehlo(self) -> None:
            calls.append(('ehlo',))

        def starttls(self) -> None:
            calls.append(('starttls',))

        def login(self, user: str, password: str) -> None:
            calls.append(('login', user))

    return FakeSMTP


def test_mailer_send_timeout_and_hostname_before_connecting(monkeypatch: pytest.MonkeyPatch) -> None:
    """The SMTP connection has a timeout, and the local hostname is looked up before connecting.

    An unresponsive server cannot block the run forever, and a slow lookup of the EHLO hostname after connecting can
    make the server time out.
    """
    calls: list[tuple] = []
    monkeypatch.setattr('webchanges.mailer.socket.getfqdn', lambda: calls.append(('getfqdn',)) or 'host.example.com')
    monkeypatch.setattr('webchanges.mailer.smtplib.SMTP', _fake_smtp(calls))
    SMTPMailer(
        smtp_user='test@example.com',
        smtp_server='smtp.example.com',
        smtp_port=587,
        tls=True,
        auth=True,
        insecure_password='password',  # noqa: S106 possible hardcoded password
    ).send(msg=None)
    assert calls == [
        ('getfqdn',),
        ('connect', 'smtp.example.com', 587, 'host.example.com', SMTP_TIMEOUT),
        ('ehlo',),
        ('starttls',),
        ('login', 'test@example.com'),
    ]


def test_ehlo_hostname_falls_back_to_address_literal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Without a fully qualified domain name, EHLO uses the IP address as a domain literal, as smtplib does."""
    monkeypatch.setattr('webchanges.mailer.socket.getfqdn', lambda: 'localhostname')
    monkeypatch.setattr('webchanges.mailer.socket.gethostbyname', lambda _name: '192.0.2.1')
    assert mailer_module._ehlo_hostname() == '[192.0.2.1]'


# ---------------------------------------------------------------- Telegram MarkdownV2 escaping and chunking

# Telegram rejects a message longer than 4096 characters or whose MarkdownV2 doesn't parse (e.g. an unescaped
# character or an unclosed code block), so a broken chunk means a report that is never delivered.


def _telegram_chunks(text: str, max_length: int) -> list[str]:
    reporter = TelegramReporter.__new__(TelegramReporter)  # the chunking needs neither a report nor a config
    return reporter.telegram_chunk_by_line(text, max_length)


def test_telegram_escaping() -> None:
    r"""Text is escaped, except for the inline code (only ` and \ escaped), links and bolding."""
    assert _telegram_chunks('Go to [the site](https://ex.com/a_b) and run `x.y`! **New**', 4096) == [
        r'Go to [the site](https://ex.com/a_b) and run `x.y`\! *New*'
    ]


def test_telegram_code_block() -> None:
    r"""A code block keeps its fences (and language), and only ` and \ are escaped inside it.

    The same goes for a differ error's traceback.
    """
    text = 'Error:\n```python\nprint("a_b") # `x` \\ y\n```\nDone.'
    assert _telegram_chunks(text, 4096) == ['Error:\n```python\nprint("a_b") # \\`x\\` \\\\ y\n```\nDone\\.']


def test_telegram_code_block_across_chunks() -> None:
    """A code block too long for one chunk is closed and reopened (with its fence) across chunks.

    No chunk is longer than the maximum or holds an empty code block.
    """
    code = [f'line {i:02} = a.b(c)\n' for i in range(30)]
    text = 'Start\n```diff\n' + ''.join(code) + '```\nEnd\n'
    chunks = _telegram_chunks(text, 80)
    assert len(chunks) > 2
    assert all(len(chunk) <= 80 for chunk in chunks)
    assert all(chunk.count('```') == 2 for chunk in chunks)
    assert all(chunk.startswith('```diff\n') for chunk in chunks[1:])
    assert '```diff\n```' not in ''.join(chunks)
    received = [line for chunk in chunks for line in chunk.splitlines(keepends=True) if not line.startswith('```')]
    assert received == ['Start\n', *code, 'End\n']


def test_telegram_long_line() -> None:
    """A line longer than a chunk is split across chunks without losing or adding anything.

    Never between an escaping backslash and the character it escapes, and the next line is not merged into it.
    """
    text = 'a.b ' * 30 + '\nNext line.'
    chunks = _telegram_chunks(text, 25)
    assert all(len(chunk) <= 25 for chunk in chunks)
    assert ''.join(chunks) == 'a\\.b ' * 30 + '\nNext line\\.'
    assert not any(chunk.endswith('\\') for chunk in chunks)
    assert chunks[-1].endswith('\nNext line\\.')


def build_ntfy_report() -> Report:
    """Builds a report of two changed jobs, a URL one and a command one, with ntfy configured.

    :return: The test report.
    """
    test_report = Report(UrlwatchTest())  # ty:ignore[invalid-argument-type]
    test_report.job_states = []
    for directives in ({'name': 'url job', 'url': 'https://example.com/'}, {'name': 'shell job', 'command': 'echo'}):
        job_state = JobState(None, JobBase.unserialize(directives))  # ty:ignore[invalid-argument-type]
        job_state.old_data = 'old\n'
        job_state.old_timestamp = 1605147837.511478
        job_state.new_data = 'new\n'
        job_state.new_timestamp = 1605147837.511478
        test_report.changed(job_state)
    test_report.config['report']['ntfy']['topic_url'] = 'https://ntfy.example.com/topic'  # ty:ignore[invalid-assignment]
    return test_report


@pytest.mark.parametrize('client', ['httpx2', 'requests'])
def test_ntfy_publishes_every_job(client: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Ntfy publishes one message per job with either HTTP client.

    Until 3.39, the httpx client was closed after the first job and the requests fallback raised NameError. It offers to
    open the location of URL jobs only.
    """
    import requests

    from webchanges.reporters import _base as reporters_base
    from webchanges.reporters import _web as reporters_web

    calls: list[dict[str, Any]] = []

    def fake_post(_self: object, url: str, **kwargs: Any) -> SimpleNamespace:
        calls.append({'url': url, **kwargs})
        return SimpleNamespace(status_code=200, text='')

    if client == 'httpx2':
        import httpx2

        monkeypatch.setattr(httpx2.Client, 'post', fake_post)
    else:
        monkeypatch.setattr(reporters_base, 'httpx2', None)
        monkeypatch.setattr(reporters_base, 'requests', requests, raising=False)
        monkeypatch.setattr(reporters_web, 'httpx2', None)
        monkeypatch.setattr(requests.Session, 'post', fake_post)

    build_ntfy_report().finish_one('ntfy', check_enabled=False)

    assert [call['url'] for call in calls] == ['https://ntfy.example.com/topic'] * 2
    # The requests fallback sends the header values as UTF-8 bytes
    headers = [
        {key: value.decode() if isinstance(value, bytes) else value for key, value in call['headers'].items()}
        for call in calls
    ]
    by_title = {job_headers['Title']: job_headers for job_headers in headers}
    assert set(by_title) == {'WEBCHANGES CHANGED: url job', 'WEBCHANGES CHANGED: shell job'}
    assert by_title['WEBCHANGES CHANGED: url job']['Actions'] == 'view, Open URL, "https://example.com/", clear=true'
    assert 'Actions' not in by_title['WEBCHANGES CHANGED: shell job']


@pytest.mark.parametrize(
    ('name', 'config'),
    [
        ('ifttt', {'event': 'changed', 'key': 'secret'}),  # one post per job
        ('webhook', {'webhook_url': 'https://example.com/hook', 'max_message_length': 120}),  # one per chunk
        ('discord', {'webhook_url': 'https://example.com/hook', 'embed': False, 'max_message_length': 120}),
    ],
)
def test_reporters_post_more_than_once(name: str, config: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Reporters posting once per job or per chunk reuse one open HTTP client.

    Until 3.39, the httpx client was closed after the first post and the second one raised RuntimeError: Cannot reopen
    a client instance.
    """
    import httpx2

    calls: list[str] = []

    def fake_post(_self: object, url: str, **kwargs: Any) -> SimpleNamespace:
        calls.append(url)
        return SimpleNamespace(status_code=200, text='ok', content=b'ok')

    monkeypatch.setattr(httpx2.Client, 'post', fake_post)
    test_report = build_ntfy_report()
    report_config = cast('dict[str, Any]', test_report.config['report'])
    report_config[name] = {**report_config[name], 'enabled': True, **config}
    test_report.finish_one(name)

    assert len(calls) > 1


def test_ntfy_failure_does_not_stop_other_jobs(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failed publication is raised only after every job has been published."""
    import httpx2

    calls: list[str] = []

    def fake_post(_self: object, url: str, **kwargs: Any) -> SimpleNamespace:
        calls.append(kwargs['headers']['Title'])
        return SimpleNamespace(status_code=500 if len(calls) == 1 else 200, text='server error')

    monkeypatch.setattr(httpx2.Client, 'post', fake_post)
    with pytest.raises(RuntimeError) as pytest_wrapped_e:
        build_ntfy_report().finish_one('ntfy', check_enabled=False)
    assert len(calls) == 2
    assert str(pytest_wrapped_e.value) == (
        "Failed to publish to ntfy topic 'https://ntfy.example.com/topic': server error"
    )


@pytest.mark.parametrize(('count', 'expected'), [(1, '[webchanges] 1 change: '), (2, '[webchanges] 2 changes: ')])
def test_subject_with_args_singular(count: int, expected: str) -> None:
    """A single change reads '1 change', leaving the '[webchanges]' prefix alone (until 3.39 it read '1 changes')."""
    test_report = build_ntfy_report()
    job_states = test_report.job_states[:count]
    reporter = ReporterBase(test_report, {}, job_states, 0, [], {})  # ty:ignore[invalid-argument-type]
    subject = reporter.subject_with_args(job_states, '[webchanges] {count} changes{jobs_files}: {jobs}')
    assert subject == expected + ', '.join(job_state.job.pretty_name() for job_state in job_states)


def test_mailer_msg_reply_to() -> None:
    """The Reply-To header is set from reply_to, and omitted when it is blank."""
    reply_to = 'a@example.com, b@example.com'
    msg = SMTPMailer.msg('from@example.com', 'to@example.com', 'Subject', 'Body', reply_to=reply_to)
    assert msg['Reply-To'] == reply_to
    assert SMTPMailer.msg('from@example.com', 'to@example.com', 'Subject', 'Body', reply_to='')['Reply-To'] is None
    assert SMTPMailer.msg('from@example.com', 'to@example.com', 'Subject', 'Body')['Reply-To'] is None


def test_shell_reporter_pipes_report_to_stdin(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """The deprecated (urlwatch) 'shell' reporter pipes the report to its command's standard input.

    The command (a list, run without substitutions) gets the reported jobs in WEBCHANGES_CHANGED_JOBS_JSON. Until 3.39
    it crashed with KeyError.
    """
    from webchanges.storage import YamlConfigStorage

    out_file = tmp_path / 'out.json'
    script = (
        'import json, os, pathlib, sys; pathlib.Path(sys.argv[1]).write_text(json.dumps({"stdin": sys.stdin.read(), '
        '"jobs": json.loads(os.environ["WEBCHANGES_CHANGED_JOBS_JSON"])}), encoding="utf-8"); print("{jobs}")'
    )
    test_report = build_ntfy_report()
    cast('dict[str, Any]', test_report.config['report'])['shell'] = {
        **YamlConfigStorage.legacy_reporter_defaults('shell'),
        'enabled': True,
        'command': [sys.executable, '-c', script, str(out_file)],
        'ignore_stdout': False,
    }
    with caplog.at_level(logging.INFO, logger='webchanges.reporters._system'):
        test_report.finish_one('shell')

    result = json.loads(out_file.read_text(encoding='utf-8'))
    assert 'CHANGED: url job' in result['stdin']
    assert result['stdin'].endswith('\n')
    assert {job['name'] for job in result['jobs']} == {'shell job', 'url job'}
    assert 'Standard output from reporter shell: {jobs}' in caplog.text  # no substitution in the command


@pytest.mark.parametrize(('name', 'markdown'), [('slack', False), ('mattermost', True)])
def test_slack_and_mattermost_post_to_webhook(name: str, markdown: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """The deprecated (urlwatch) 'slack' and 'mattermost' reporters post to their webhook.

    Like the 'webhook' reporter, Mattermost with Markdown. Until 3.39 'slack' was dropped and 'mattermost' ignored.
    """
    import httpx2

    from webchanges.storage import YamlConfigStorage

    calls: list[dict[str, Any]] = []

    def fake_post(_self: object, url: str, **kwargs: Any) -> SimpleNamespace:
        calls.append({'url': url, **kwargs})
        return SimpleNamespace(status_code=200, text='ok', content=b'ok')

    monkeypatch.setattr(httpx2.Client, 'post', fake_post)
    test_report = build_ntfy_report()
    cast('dict[str, Any]', test_report.config['report'])[name] = {
        **YamlConfigStorage.legacy_reporter_defaults(name),
        'enabled': True,
        'webhook_url': 'https://example.com/hook',
    }
    test_report.finish_one(name)

    assert [call['url'] for call in calls] == ['https://example.com/hook']
    text = calls[0]['json']['text']
    assert ('**CHANGED: url job**' in text or '[url job](https://example.com/)' in text) is markdown
    assert 'url job' in text


class _FakeXmppClient:
    """Stands in for slixmpp.ClientXMPP: connect() fires the events listed in `events`, in order."""

    events: tuple[tuple[str, object], ...] = ()
    instances: list[_FakeXmppClient] = []

    def __init__(self, jid: str, password: str) -> None:
        self.jid, self.password = jid, password
        self.handlers: dict[str, Any] = {}
        self.sent: list[tuple[str, str, str]] = []
        self.disconnected = False
        _FakeXmppClient.instances.append(self)

    def add_event_handler(self, name: str, handler: Any) -> None:
        self.handlers[name] = handler

    def connect(self) -> None:
        import asyncio

        for name, data in self.events:
            asyncio.get_running_loop().call_soon(self.handlers[name], data)

    def send_message(self, mto: object, mbody: str, mtype: str) -> None:
        self.sent.append((str(mto), mbody, mtype))

    def cancel_connection_attempt(self) -> None:
        pass

    async def disconnect(self) -> None:
        self.disconnected = True


@pytest.mark.skipif(not slixmpp_is_installed, reason="'slixmpp' not installed")
@pytest.mark.parametrize(
    ('events', 'error'),
    [
        ((('connection_failed', 'TLS error'), ('session_start', None)), None),
        ((('failed_all_auth', None),), 'XMPP authentication of bot@example.com failed'),
        ((('connection_failed', 'TLS error'),), r'within 0\.1 seconds \(TLS error\)'),
    ],
    ids=['sent', 'auth-failed', 'timeout'],
)
def test_xmpp_send(events: tuple[tuple[str, object], ...], error: str | None, monkeypatch: pytest.MonkeyPatch) -> None:
    """The XMPP class sends every chunk over one session, and disconnects whether or not a session was established."""
    import asyncio

    import slixmpp

    from webchanges.reporters._chat import XMPP

    monkeypatch.setattr(slixmpp, 'ClientXMPP', _FakeXmppClient)
    monkeypatch.setattr(_FakeXmppClient, 'events', events)
    monkeypatch.setattr(_FakeXmppClient, 'instances', [])
    monkeypatch.setattr(XMPP, 'SESSION_TIMEOUT', 0.1)
    xmpp = XMPP('bot@example.com', 'me@example.com', insecure_password='secret')  # noqa: S106 possible hardcoded password

    if error is None:
        asyncio.run(xmpp.send(['part 1', 'part 2']))
    else:
        with pytest.raises(RuntimeError, match=error):
            asyncio.run(xmpp.send(['part 1']))

    (client,) = _FakeXmppClient.instances
    assert (client.jid, client.password) == ('bot@example.com', 'secret')
    expected_sent = [('me@example.com', 'part 1', 'chat'), ('me@example.com', 'part 2', 'chat')]
    assert client.sent == ([] if error else expected_sent)
    assert client.disconnected
