"""Differs."""

# The code below is subject to the license contained in the LICENSE.md file, which is part of the source code.

from __future__ import annotations

__lazy_modules__ = [
    'base64',
    'concurrent.futures',
    'datetime',
    'difflib',
    'html',
    'html2text',
    'importlib.util',
    'io',
    'itertools',
    'json',
    'math',
    'pathlib',
    'shlex',
    'subprocess',
    'tempfile',
    'time',
    'traceback',
    'urllib.parse',
    'warnings',
    'xml.parsers.expat',
    'yaml',
]

import base64
import difflib
import html
import importlib.util
import itertools
import logging
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.parse
import warnings
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, tzinfo
from io import BytesIO
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, NoReturn, TypedDict
from xml.parsers.expat import ExpatError

import html2text
import yaml

from webchanges._httpx import h2, httpx2
from webchanges.util import (
    SettingError,
    TrackSubClasses,
    linkify,
    mark_to_html,
    markdown_table_html,
    markdown_table_runs,
    markdown_table_to_html,
    missing_dependency,
)

if TYPE_CHECKING:
    from collections.abc import Iterator, Sequence

    from webchanges.jobs import JobBase


# Optional dependencies (deepdiff, xmltodict, Pillow, numpy) are imported inside the differs that use them, so that only
# the runs that need them pay for importing them (see missing_dependency() in webchanges/util.py).

import json

# https://stackoverflow.com/questions/39740632
if TYPE_CHECKING:
    from deepdiff.model import DiffLevel
    from PIL import Image

    from webchanges.handler import JobState
    from webchanges.storage import _ConfigDifferDefaults


logger = logging.getLogger(__name__)


class AiGoogleDirectives(TypedDict, total=False):
    """The directives of the ``ai_google`` differ."""

    model: str
    additions_only: str
    system_instructions: str
    prompt: str
    prompt_ud_context_lines: int
    timeout: int
    max_output_tokens: int | None
    media_resolution: Literal[
        'media_resolution_low', 'media_resolution_medium', 'media_resolution_high', 'media_resolution_ultra_high'
    ]
    thinking_level: Literal['low', 'medium', 'high']
    temperature: float | None
    top_p: float | None
    top_k: float | None
    thinking_budget: float | None
    tools: list[Any]
    diff: str | dict[str, Any] | None
    unified: dict[str, Any] | None  # deprecated: use diff


ReportKind = Literal['plain', 'markdown', 'html']

# Retry policy for transient Google Generative AI (Gemini) API responses (429 rate-limit, 503 unavailable).
AI_GOOGLE_MAX_TOTAL_WAIT = 244  # hard ceiling on the cumulative time spent waiting across all retries (seconds)
AI_GOOGLE_503_RETRY_WAIT = 45  # 503: fixed wait, since a 503 response carries no retryDelay (seconds)
AI_GOOGLE_429_RETRY_BUFFER = 1.0  # 429: added to the server-requested delay, which is truncated to whole seconds

_ADDITIONS_ONLY_DISABLE_SAFEGUARD = 'disable_safeguard'
_ADDITIONS_ONLY_DEFAULT_REMAINING = 0.25


def _ai_google_retry_delay(response: httpx2.Response) -> float | None:
    """Extract the retry delay (in seconds) requested by a Google AI 429 response.

    Prefers the structured ``error.details[].retryDelay`` (a ``google.rpc.RetryInfo`` entry, e.g. ``"15s"``);
    falls back to a ``retry in <n>s`` match in the error message text (e.g. ``"Please retry in 15.606408828s"``).

    Args:
        response: The httpx2 response with a 429 status.

    Returns:
        The requested delay in seconds, or ``None`` if no delay could be parsed.
    """
    try:
        result = response.json()
    except (json.JSONDecodeError, ValueError):
        result = None

    error = result.get('error', {}) if isinstance(result, dict) else {}

    # Structured RetryInfo, e.g. {'@type': '...google.rpc.RetryInfo', 'retryDelay': '15s'}.
    for detail in error.get('details', []) if isinstance(error, dict) else []:
        if isinstance(detail, dict) and str(detail.get('@type', '')).endswith('RetryInfo'):
            retry_delay = str(detail.get('retryDelay', '')).rstrip('s')
            try:
                delay = float(retry_delay)
                logger.debug('Parsed Google AI retryDelay %r as %ss', detail.get('retryDelay'), delay)
                return delay
            except ValueError:
                logger.debug('Could not parse Google AI retryDelay %r', detail.get('retryDelay'))

    # Fallback: parse the human-readable message, e.g. "... Please retry in 15.606408828s".
    message = error.get('message', '') if isinstance(error, dict) else ''
    text = message or response.text
    match = re.search(r'retry in ([\d.]+)\s*s', text)
    if match:
        try:
            delay = float(match.group(1))
            logger.debug('Parsed Google AI retry delay %ss from message text', delay)
            return delay
        except ValueError:  # pragma: no cover
            pass

    logger.debug('No Google AI retry delay found in the response')
    return None


def _ai_google_retry_wait(response: httpx2.Response) -> float | None:
    """Determine how long to wait before retrying a transient Google AI response.

    Args:
        response: The httpx2 response to evaluate.

    Returns:
        The number of seconds to wait before retrying (for a 429, the server-requested delay plus
        ``AI_GOOGLE_429_RETRY_BUFFER``), or ``None`` if the response is not retryable (i.e. not a 503, nor a 429 with
        a parseable retry delay).
    """
    if response.status_code == 429:
        delay = _ai_google_retry_delay(response)  # the server-requested delay, or None if not parseable
        if delay is not None:
            # RetryInfo truncates the delay to whole seconds (e.g. '59s' for 59.83s), so waiting exactly the parsed
            # delay can land just before the quota window reopens and draw another 429; pad past it.
            return delay + AI_GOOGLE_429_RETRY_BUFFER
        return None
    if response.status_code == 503:
        return AI_GOOGLE_503_RETRY_WAIT
    return None


def _ai_google_post_with_retry(
    http_client: httpx2.Client,
    url: str,
    *,
    job: JobBase,
    **kwargs: Any,
) -> httpx2.Response:
    """POST to a Google AI endpoint, retrying transient 429/503 responses with the server-requested delay.

    A 429 is retried using the delay the server asks for plus ``AI_GOOGLE_429_RETRY_BUFFER`` (the server truncates
    the delay to whole seconds); a 503 is retried after a fixed ``AI_GOOGLE_503_RETRY_WAIT``.
    Retries continue until a non-transient response is received or until the next wait would push the cumulative time
    spent sleeping past the ``AI_GOOGLE_MAX_TOTAL_WAIT`` ceiling. ``httpx2.HTTPError`` exceptions are not caught here
    and propagate to the caller.

    Args:
        http_client: The httpx2 client to use.
        url: The URL to POST to.
        job: The job (used for log context).
        **kwargs: Additional keyword arguments passed to ``http_client.post``.

    Returns:
        The final httpx2 response (the first success, or the last response once retrying stops). The number of retries
        made and the cumulative seconds slept are recorded in ``response.extensions`` under the keys
        ``'webchanges_retries'`` and ``'webchanges_total_wait'``, so that callers can report them; when retrying stops
        because the next wait would exceed the ceiling, the server-requested delay that caused it is recorded under
        ``'webchanges_requested_delay'``.
    """
    total_wait = 0.0
    retries = 0
    while True:
        response = http_client.post(url, **kwargs)
        response.extensions['webchanges_retries'] = retries
        response.extensions['webchanges_total_wait'] = total_wait
        logger.debug(
            'Job %s: Google AI POST to %s returned %s', job.index_number, response.url.host, response.status_code
        )
        wait = _ai_google_retry_wait(response)
        if wait is None:
            if response.status_code in (429, 503):
                logger.warning(
                    'Job %s: Google AI returned %s but no retry delay could be determined; not retrying',
                    job.index_number,
                    response.status_code,
                )
            break
        if total_wait + wait > AI_GOOGLE_MAX_TOTAL_WAIT:
            logger.warning(
                'Job %s: Google AI returned %s; the next retry would wait '
                '%.1fs, exceeding the %ss cumulative ceiling (already waited '
                '%.1fs); not retrying',
                job.index_number,
                response.status_code,
                wait,
                AI_GOOGLE_MAX_TOTAL_WAIT,
                total_wait,
            )
            response.extensions['webchanges_requested_delay'] = (
                wait - AI_GOOGLE_429_RETRY_BUFFER if response.status_code == 429 else wait
            )
            break
        total_wait += wait
        retries += 1
        logger.info(
            'Job %s: Google AI returned %s; retrying in %.1fs (cumulative wait %.1fs of %ss max)',
            job.index_number,
            response.status_code,
            wait,
            total_wait,
            AI_GOOGLE_MAX_TOTAL_WAIT,
        )
        time.sleep(wait)
    return response


def _resolve_additions_only(value: bool | float | str | None) -> tuple[bool, float | None]:
    """Resolve the ``additions_only`` directive value.

    Returns a tuple ``(filter_active, safeguard_remaining)``:
      * ``filter_active`` — whether additions-only filtering is on.
      * ``safeguard_remaining`` — the minimum fraction of the original content that must remain before deletions are
        shown anyway as a safeguard. ``None`` means the safeguard is disabled (deletions never shown even when
        filtering is active).

    Mappings:
      * ``True`` -> ``(True, 0.25)`` — legacy default.
      * ``False`` / ``None`` -> ``(False, None)`` — no filtering.
      * ``"disable_safeguard"`` -> ``(True, None)`` — filter on, safeguard off.
      * numeric in ``[0, 1]`` -> ``(True, value)``.
    """
    if value is None or value is False:
        return False, None
    if value is True:
        return True, _ADDITIONS_ONLY_DEFAULT_REMAINING
    if isinstance(value, str):
        if value == _ADDITIONS_ONLY_DISABLE_SAFEGUARD:
            return True, None
        raise SettingError(f'additions_only string value must be {_ADDITIONS_ONLY_DISABLE_SAFEGUARD!r}; got {value!r}')
    if isinstance(value, (int, float)):
        if not 0 <= value <= 1:
            raise SettingError(f'additions_only numeric value must be in [0, 1]; got {value!r}')
        return True, float(value)
    raise SettingError(
        f'additions_only must be a boolean, a number in [0, 1], or '
        f'{_ADDITIONS_ONLY_DISABLE_SAFEGUARD!r}; got {type(value).__name__}'
    )


class DifferBase(metaclass=TrackSubClasses):
    """The base class for differs.

    A differ generates a textual diff representation of data changes in the textual format requested, which can be
    either plain, markdown, or html.

    The diff text (before any filtering) is memoized to prevent unneeded resource wastage when running multiple
    reporters, or running reporters that require multiple formats, such as HTML smtp email (requires text in both html
    and plain formats).
    """

    __subclasses__: dict[str, TrackSubClasses] = {}
    __anonymous_subclasses__: list[TrackSubClasses] = []

    __kind__: str = ''

    __supported_directives__: dict[str, str] = {}  # this must be present, even if empty

    css_range_style = 'font-family:monospace;background-color:#fbfbfb;'  # range information ('@@' lines)
    css_added_style = 'background-color:#d1ffd1;color:#082b08;'
    css_deltd_style = 'background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through;'
    css_remvd_style = 'text-decoration:line-through;'

    def __init__(self, state: JobState) -> None:
        """:param state: the JobState."""
        self.job = state.job
        self.state = state

    @classmethod
    def differ_documentation(cls) -> str:
        """Generates simple differ documentation for use in the --features command line argument.

        :returns: A string to display.
        """
        result: list[str] = []
        for sc in TrackSubClasses.sorted_by_kind(cls):
            # default_directive = getattr(sc, '__default_directive__', None)
            result.extend((f'  * {sc.__kind__} - {sc.__doc__}',))
            if hasattr(sc, '__supported_directives__'):
                for key, doc in sc.__supported_directives__.items():
                    result.append(f'      {key} ... {doc}')
        result.append('\n[] ... Parameter can be supplied as unnamed value\n')
        return '\n'.join(result)

    @staticmethod
    def debugger_attached() -> bool:
        """Checks if the code is currently running within an external debugger (e.g. IDE).

        :returns: True if an external debugger is attached, False otherwise.
        """
        return sys.breakpointhook.__module__ != 'sys'

    @classmethod
    def normalize_differ(
        cls,
        differ_spec: dict[str, Any] | None,
        job_index_number: int | None = None,
        differ_defaults: _ConfigDifferDefaults | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Checks the differ_spec for its validity and applies default values.

        :param differ_spec: The differ as entered by the user; use "unified" if empty.
        :param job_index_number: The job index number.
        :returns: A validated differ_kind, directives tuple.
        """

        def directives_with_defaults(
            differ_spec: str, directives: dict[str, Any], differ_defaults: _ConfigDifferDefaults | None = None
        ) -> dict[str, Any]:
            """Obtain differ subdirectives that also contains defaults from the configuration.

            :param differ_spec: The differ as entered by the user; use "unified" if empty.
            :param directives: The differ directives as stated in the job.
            :param config: The configuration.
            :returns: directives inclusive of configuration defaults.
            """
            if differ_defaults is None:
                logger.info('No configuration object found to look for differ defaults')
                return directives

            differ_default = differ_defaults.get(differ_spec, {})
            if isinstance(differ_default, dict):
                # merge defaults from configuration (including dicts) into differ directives without overwriting them
                for key, value in differ_default.items():
                    if key in directives:
                        if directives[key] is None:  # for speed
                            directives[key] = value
                        elif isinstance(value, dict) and isinstance(
                            directives[key],
                            dict,
                        ):
                            for subkey, subvalue in value.items():
                                if key in directives and subkey not in directives[key]:
                                    directives[key][subkey] = subvalue
                        # elif isinstance(differ_default[key], list) and isinstance(directives[key], list):
                        #     directives[key] = list(set(directives[key] + differ_default[key]))
                    else:
                        directives[key] = value

            return directives

        differ_spec = differ_spec or {'name': 'unified'}
        directives = differ_spec.copy()
        differ_kind = directives.pop('name', '')
        if not differ_kind:
            if list(directives.keys()) == ['command']:
                differ_kind = 'command'
            else:
                raise SettingError(
                    f"Job {job_index_number}: Differ directive must have a 'name' sub-directive: {differ_spec}."
                )

        differcls: DifferBase | None = cls.__subclasses__.get(differ_kind, None)  # ty:ignore[invalid-assignment]
        if not differcls:
            raise SettingError(f'Job {job_index_number}: No differ named {differ_kind}.')

        directives = directives_with_defaults(differ_kind, directives, differ_defaults)

        if hasattr(differcls, '__supported_directives__'):
            provided_keys = set(directives.keys())
            allowed_keys = set(differcls.__supported_directives__.keys())
            unknown_keys = provided_keys.difference(allowed_keys)
            if unknown_keys and '<any>' not in allowed_keys:
                raise SettingError(
                    f'Job {job_index_number}: Differ {differ_kind} does not support sub-directive(s) '
                    f'{", ".join(unknown_keys)} (supported: {", ".join(sorted(allowed_keys))}).'
                )

        return differ_kind, differcls.normalize_directives(directives, job_index_number, differ_defaults)

    @classmethod
    def normalize_directives(
        cls,
        directives: dict[str, Any],
        job_index_number: int | None = None,
        differ_defaults: _ConfigDifferDefaults | None = None,
    ) -> dict[str, Any]:
        """Further normalize the differ's directives, which are already validated and inclusive of its defaults.

        Override in a differ whose directives need it, e.g. to apply the configuration defaults of a nested differ.

        :param directives: The differ directives.
        :param job_index_number: The job index number.
        :param differ_defaults: The differ defaults from the configuration.
        :returns: The normalized directives.
        """
        return directives

    @classmethod
    def process(
        cls,
        differ_kind: str,
        directives: dict[str, Any],
        job_state: JobState,
        report_kind: ReportKind = 'plain',
        tz: tzinfo | None = None,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
    ) -> dict[ReportKind, str]:
        """Process the differ.

        :param differ_kind: The name of the differ.
        :param directives: The directives.
        :param job_state: The JobState.
        :param report_kind: The report kind required.
        :param tz: The timezone of the report.
        :param _unfiltered_diff: Any previous diffs generated by the same filter, who can be used to generate a diff
           for a different report_kind.
        :returns: The output of the differ or an error message with traceback if it fails.
        """
        logger.info('Job %s: Applying differ %s, directives %s', job_state.job.index_number, differ_kind, directives)
        differcls: TrackSubClasses | None = cls.__subclasses__.get(differ_kind)
        if differcls:
            try:
                return differcls(job_state).differ(directives, report_kind, _unfiltered_diff, tz)
            except Exception as e:
                # Differ failed
                if cls.debugger_attached():
                    raise
                logger.info(
                    'Job %s: Differ %s with directives=%r encountered error %s',
                    job_state.job.index_number,
                    differ_kind,
                    directives,
                    e,
                )
                # Undo saving of new data since user won't see the diff
                job_state.delete_latest()

                job_state.exception = e
                job_state.traceback = job_state.job.format_error(e, traceback.format_exc())
                directives_text = (
                    ', '.join(f'{key}={value}' for key, value in directives.items()) if directives else 'None'
                )
                return {
                    'plain': (
                        f'Differ {differ_kind} with directive(s) {directives_text} encountered an '
                        f'error:\n\n{job_state.traceback}'
                    ),
                    'markdown': (
                        f'## Differ {differ_kind} with directive(s) {directives_text} '
                        f'encountered an error:\n```\n{job_state.traceback}\n```\n'
                    ),
                    'html': (
                        f'<span style="color:red;font-weight:bold">Differ {differ_kind} with directive(s) '
                        f'{html.escape(directives_text)} encountered an error:<br>\n<br>\n'
                        f'<span style="font-family:monospace;white-space:pre-wrap;">{html.escape(job_state.traceback)}'
                        f'</span></span>'
                    ),
                }
        else:
            return {}

    def differ(
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Generate a formatted diff representation of data changes.

        Creates a diff representation in one or more output formats (text, markdown, or HTML).
        At minimum, this function must return output in the format specified by 'report_kind'.
        As results are memoized for performance optimization, it can generate up to all three formats simultaneously.

        :param state: The JobState.

        :param directives: The directives.
        :param report_kind: The report_kind for which a diff must be generated (at a minimum).
        :param _unfiltered_diff: Any previous diffs generated by the same filter, who can be used to generate a diff
           for a different report_kind.
        :param tz: The timezone of the report.
        :returns: An empty dict if there is no change, otherwise a dict with report_kind as key and diff as value
           (as a minimum for the report_kind requested).
        :raises RuntimeError: If the external diff tool returns an error.
        """
        raise NotImplementedError

    @staticmethod
    def make_timestamp(
        timestamp: float,
        tz: tzinfo | None = None,
    ) -> str:
        """Format a timestamp as an RFC 5322 compliant datetime string.

        Converts a numeric timestamp to a formatted datetime string following the RFC 5322 (email) standard. When a
        timezone is provided, its full name, if known, is appended.

        :param timestamp: The timestamp.
        :param tz: The IANA timezone of the report.
        :returns: A datetime string in RFC 5322 (email) format or 'NEW' if timestamp is 0.
        """
        if timestamp:
            dt = datetime.fromtimestamp(timestamp).astimezone(tz=tz)
            # add timezone name if known
            cfws = f' ({dt.strftime("%Z")})' if dt.strftime('%Z') != dt.strftime('%z')[:3] else ''
            return dt.strftime('%a, %d %b %Y %H:%M:%S %z') + cfws
        return 'NEW'

    @staticmethod
    def html2text(data: str) -> str:
        """Converts html to text.

        :param data: the string in html format.
        :returns: the string in text format.
        """
        parser = html2text.HTML2Text()
        parser.unicode_snob = True
        parser.body_width = 0
        parser.ignore_images = True
        parser.single_line_break = True
        parser.wrap_links = False
        return '\n'.join(line.rstrip() for line in parser.handle(data).splitlines())

    def raise_import_error(
        self, package_name: str, error_message: ImportError | str, extra: str | None = None
    ) -> NoReturn:
        """Raise the standard ImportError for a package that the differ needs but cannot be imported.

        :param package_name: The name to install the package with (e.g. 'pillow', not 'PIL').
        :param error_message: The ImportError raised when importing the package (or its message).
        :param extra: The webchanges extra that installs the package, if any (e.g. 'deepdiff' for webchanges[deepdiff]).

        :raises: ImportError.
        """
        raise missing_dependency(
            error_message,
            package_name,
            used_by=f"the '{self.__kind__}' differ",
            extra=extra,
            location=self.job.get_indexed_location(),
        )


class UnifiedDiffer(DifferBase):
    """(Default) Generates a unified diff."""

    __kind__ = 'unified'

    __supported_directives__: dict[str, str] = {
        'context_lines': 'the number of context lines (default: 3)',
        'range_info': 'include range information lines (default: true)',
        'additions_only': 'keep only addition lines (default: false)',
        'deletions_only': 'keep only deletion lines (default: false)',
        'ignore_whitespace': 'ignore changes of whitespace only (default: false)',
    }

    @staticmethod
    def align_whitespace(old_lines: list[str], new_lines: list[str]) -> list[str]:
        """Replaces each old line that differs from its matching new line by whitespace only with that new line.

        Lines match if they are equal once runs of whitespace count as one space and leading and trailing whitespace is
        dropped. Diffing the result against the new lines reports real changes only, with context lines as in the new
        data, and without having to reimplement the formatting of ``difflib.unified_diff``.

        :param old_lines: The lines of the old data.
        :param new_lines: The lines of the new data.
        :returns: The aligned old lines.
        """

        def normalize(lines: list[str]) -> list[str]:
            return [' '.join(line.split()) for line in lines]

        old_normalized, new_normalized = normalize(old_lines), normalize(new_lines)
        if old_normalized == new_normalized:  # whitespace-only change: no need to run the matcher
            return new_lines
        aligned = old_lines.copy()
        for i, j, n in difflib.SequenceMatcher(None, old_normalized, new_normalized).get_matching_blocks():
            aligned[i : i + n] = new_lines[j : j + n]
        return aligned

    def unified_diff_to_html(self, diff: str) -> Iterator[str]:
        """Generates a colorized HTML table from unified diff, applying styles and processing based on job values.

        :param diff: the unified diff
        """

        def line_style(line: str, line_num: int, monospace_style: str) -> str:
            """Returns the style of a line of the diff.

            :param line: The line.
            :param line_num: The line number in the diff.
            :param monospace_style: Additional style string for monospace text.

            :returns: The style (can be empty).
            """
            if line_num == 0:
                style = 'font-family:monospace;color:darkred;'
            elif line_num == 1:
                style = 'font-family:monospace;color:darkgreen;'
            elif line[0] == '+':  # addition
                style = f'{monospace_style}{self.css_added_style}'
            elif line[0] == '-':  # deletion
                style = f'{monospace_style}{self.css_deltd_style}'
            elif line[0] == ' ':  # context line
                style = monospace_style
            elif line[0] == '@':  # range information
                style = self.css_range_style
            elif line[0] == '/':  # informational header added by additions_only or deletions_only filters
                style = 'background-color:lightyellow;'
            else:
                raise RuntimeError('Unified Diff does not comform to standard!')
            return style

        def process_line(line: str, line_num: int, is_markdown: bool, monospace_style: str) -> str:
            """Processes each line for HTML output, handling special cases and styles.

            :param line: The line to analyze.
            :param line_num: The line number in the document.
            :param monospace_style: Additional style string for monospace text.

            :returns: The line processed into an HTML table row string.
            """
            # The style= string (or empty string) to add to an HTML tag.
            style = line_style(line, line_num, monospace_style)
            style = f' style="{style}"' if style else ''

            if line_num > 1 and line[0] != '@':  # don't apply to headers or range information
                if is_markdown or line[0] == '/':  # our informational header
                    line = mark_to_html(line[1:], self.job.markdown_padded_tables, self.job.markdown_extras)
                elif 'html' in self.state.new_mime_type:
                    line = line[1:]
                else:
                    line = linkify(line[1:])
            return f'<tr><td{style}>{line}</td></tr>'

        table_style = ' style="border-collapse:collapse;"'
        # table_style = (
        #     ' style="border-collapse:collapse;font-family:monospace;white-space:pre-wrap;"'
        #     if self.job.monospace
        #     else ' style="border-collapse:collapse;"'
        # )
        yield f'<table{table_style}>'
        is_markdown = self.state.is_markdown()
        monospace_style = 'font-family:monospace;' if self.job.monospace else ''
        lines = diff.splitlines()
        tables: dict[int, tuple[int, int | None]] = {}
        if is_markdown and self.job.markdown_tables is not False:
            # Markdown tables in the added, deleted and context lines (not in the headers and range information)
            contents = [line[1:] if i > 1 and line and line[0] in '+- ' else '' for i, line in enumerate(lines)]
            tables = {run[0]: run[1:] for run in markdown_table_runs(contents)}
        i = 0
        while i < len(lines):
            if i in tables:  # a nested table, its rows styled as their diff lines
                stop, separator = tables[i]
                table = markdown_table_to_html(
                    [line[1:] for line in lines[i:stop]],
                    None if separator is None else separator - i,
                    self.job.markdown_extras,
                    [line_style(lines[j], j, monospace_style) for j in range(i, stop)],
                )
                yield f'<tr><td>{table}</td></tr>'
                i = stop
            else:
                yield process_line(lines[i], i, is_markdown, monospace_style)
                i += 1
        yield '</table>'

    def differ(
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Generate the unified diff."""
        additions_only_raw = directives.get('additions_only', self.job.additions_only)
        additions_only, additions_only_remaining = _resolve_additions_only(additions_only_raw)
        deletions_only = directives.get('deletions_only') or self.job.deletions_only
        out_diff: dict[ReportKind, str] = {}
        if report_kind == 'html' and _unfiltered_diff is not None and 'plain' in _unfiltered_diff:
            diff_text = _unfiltered_diff['plain']
        else:
            empty_return: dict[ReportKind, str] = {'plain': '', 'markdown': '', 'html': ''}
            contextlines = directives.get('context_lines', self.job.contextlines)
            if contextlines is None:
                contextlines = 0 if additions_only or deletions_only else 3
            old_lines = str(self.state.old_data).splitlines()
            new_lines = str(self.state.new_data).splitlines()
            if directives.get('ignore_whitespace'):
                old_lines = self.align_whitespace(old_lines, new_lines)
            diff = (
                list(
                    difflib.unified_diff(
                        old_lines,
                        new_lines,
                        '@',
                        '@',
                        self.make_timestamp(self.state.old_timestamp, tz),
                        self.make_timestamp(self.state.new_timestamp, tz),
                        contextlines,
                        lineterm='',
                    )
                )
                if old_lines != new_lines
                else []
            )
            if not diff:
                self.state.verb = 'changed,no_report'
                return empty_return
            # replace tabs in header lines
            diff[0] = diff[0].replace('\t', ' ')
            diff[1] = diff[1].replace('\t', ' ')

            if additions_only:
                new_to_old = len(self.state.new_data) / len(self.state.old_data) if len(self.state.old_data) else 1.0
                if additions_only_remaining is not None and new_to_old <= additions_only_remaining:
                    diff = [
                        *diff[:2],
                        '/**Comparison type: Additions only**',
                        f'/**Deletions are being shown as only {new_to_old:.0%} of the original content remains**',
                        *diff[2:],
                    ]
                else:
                    head = '---' + diff[0][3:]
                    diff = [line for line in diff if line.startswith(('+', '@'))]
                    diff = [
                        line1
                        for line1, line2 in zip(['', *diff], [*diff, ''], strict=False)
                        if not (line1.startswith('@') and line2.startswith('@'))
                    ][1:]
                    diff = diff[:-1] if diff[-1].startswith('@') else diff
                    if len(diff) == 1 or len([line for line in diff if line.removeprefix('+').rstrip()]) == 2:
                        self.state.verb = 'changed,no_report'
                        return empty_return
                    diff = [head, diff[0], '/**Comparison type: Additions only**', *diff[1:]]
            elif deletions_only:
                head = '--- @' + diff[1][3:]
                diff = [line for line in diff if line.startswith(('-', '@'))]
                diff = [
                    line1
                    for line1, line2 in zip(['', *diff], [*diff, ''], strict=False)
                    if not (line1.startswith('@') and line2.startswith('@'))
                ][1:]
                diff = diff[:-1] if diff[-1].startswith('@') else diff
                if len(diff) == 1 or len([line for line in diff if line.removeprefix('-').rstrip()]) == 2:
                    self.state.verb = 'changed,no_report'
                    return empty_return
                diff = [diff[0], head, '/**Comparison type: Deletions only**', *diff[1:]]

            # remove range info lines if needed
            if directives.get('range_info') is False or (
                directives.get('range_info') is None and additions_only and (len(diff) < 4 or diff[3][0] != '/')
            ):
                diff = [line for line in diff if not line.startswith('@@ ')]

            diff_text = '\n'.join(diff)

            out_diff.update(
                {
                    'plain': diff_text,
                    'markdown': diff_text,
                }
            )

        if report_kind == 'html':
            out_diff['html'] = '\n'.join(self.unified_diff_to_html(diff_text))

        return out_diff


class TableDiffer(DifferBase):
    """Generates a Python HTML table diff."""

    __kind__ = 'table'

    __supported_directives__: dict[str, str] = {
        'tabsize': 'tab stop spacing (default: 8)',
    }

    def differ(
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Generate the HTML table diff."""
        out_diff: dict[ReportKind, str] = {}
        if report_kind in {'plain', 'markdown'} and _unfiltered_diff is not None and 'html' in _unfiltered_diff:
            table = _unfiltered_diff['html']
        else:
            tabsize = int(directives.get('tabsize', 8))
            html_diff = difflib.HtmlDiff(tabsize=tabsize)
            table = html_diff.make_table(
                str(self.state.old_data).splitlines(keepends=True),
                str(self.state.new_data).splitlines(keepends=True),
                self.make_timestamp(self.state.old_timestamp, tz),
                self.make_timestamp(self.state.new_timestamp, tz),
                True,
                3,
            )
            # fix table formatting
            table = table.replace('<th ', '<th style="font-family:monospace" ')
            table = table.replace('<td ', '<td style="font-family:monospace" ')
            table = table.replace(' nowrap="nowrap"', '')
            # Python 3.15+ marks changed cells with this class, which has no style rule (not even in difflib's own
            # stylesheet, which isn't used here); remove it so the output is the same on every Python version.
            table = table.replace(' class="diff_changed"', '')
            table = table.replace('<a ', '<a style="font-family:monospace;color:inherit" ')
            table = table.replace('<span class="diff_add"', '<span style="color:green;background-color:lightgreen"')
            table = table.replace('<span class="diff_sub"', '<span style="color:red;background-color:lightred"')
            table = table.replace('<span class="diff_chg"', '<span style="color:orange;background-color:lightyellow"')
            out_diff['html'] = table

        if report_kind in {'plain', 'markdown'}:
            diff_text = self.html2text(table)
            out_diff.update(
                {
                    'plain': diff_text,
                    'markdown': diff_text,
                }
            )

        return out_diff


class CommandDiffer(DifferBase):
    """Runs an external command to generate the diff."""

    __kind__ = 'command'

    __supported_directives__: dict[str, str] = {
        'context_lines': 'the number of context lines if command starts with wdiff (default: 3)',
        'command': 'The command to execute',
        'is_html': 'Whether the output of the command is HTML',
    }

    def differ(
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Run the external command to generate the diff."""
        if self.job.monospace:
            head_html = '\n'.join(
                [
                    '<span style="font-family:monospace;white-space:pre-wrap;">',
                    # f"Using command differ: {directives['command']}",
                    f'<span style="color:darkred;">--- @ {self.make_timestamp(self.state.old_timestamp, tz)}</span>',
                    f'<span style="color:darkgreen;">+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}</span>',
                ]
            )
        else:
            head_html = '<br>\n'.join(
                [
                    '<span style="font-family:monospace;">',
                    # f"Using command differ: {directives['command']}",
                    f'<span style="color:darkred;">--- @ {self.make_timestamp(self.state.old_timestamp, tz)}</span>',
                    f'<span style="color:darkgreen;">+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}</span>',
                    '</span>',
                ]
            )

        out_diff: dict[ReportKind, str] = {}
        command = directives['command']
        if report_kind == 'html' and _unfiltered_diff is not None and 'plain' in _unfiltered_diff:
            diff_text = ''.join(_unfiltered_diff['plain'].splitlines(keepends=True)[2:])
        else:
            old_data = self.state.old_data
            new_data = self.state.new_data
            if self.state.is_markdown():
                # protect the link anchor from being split (won't work)
                markdown_links_re = re.compile(r'\[(.*?)][(](.*?)[)]')
                old_data = markdown_links_re.sub(
                    lambda x: f'[{urllib.parse.quote(x.group(1))}]({x.group(2)})', str(old_data)
                )
                new_data = markdown_links_re.sub(
                    lambda x: f'[{urllib.parse.quote(x.group(1))}]({x.group(2)})', str(new_data)
                )

            # External diff tool
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_path = Path(tmp_dir)
                old_file_path = tmp_path.joinpath('old_file')
                new_file_path = tmp_path.joinpath('new_file')
                if isinstance(old_data, str):
                    old_file_path.write_text(old_data)
                else:
                    old_file_path.write_bytes(old_data)
                if isinstance(new_data, str):
                    new_file_path.write_text(new_data)
                else:
                    new_file_path.write_bytes(new_data)
                cmdline = [*shlex.split(command), str(old_file_path), str(new_file_path)]
                proc = subprocess.run(cmdline, check=False, capture_output=True, text=True)  # noqa: S603 subprocess call
            if proc.stderr or proc.returncode > 1:
                raise RuntimeError(
                    f"Job {self.job.index_number}: External differ '{directives}' returned '{proc.stderr.strip()}' "
                    f'({self.job.get_location()})'
                ) from subprocess.CalledProcessError(proc.returncode, cmdline)
            if proc.returncode == 0:
                self.state.verb = 'changed,no_report'
                logger.info(
                    "Job %s: Command in differ 'command' returned 0 (no report) (%s)",
                    self.job.index_number,
                    self.job.get_location(),
                )
                return {'plain': '', 'markdown': '', 'html': ''}
            head_text = '\n'.join(
                [
                    # f"Using command differ: {directives['command']}",
                    f'\033[91m--- @ {self.make_timestamp(self.state.old_timestamp, tz)}\033[0m',
                    f'\033[92m+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}\033[0m',
                    '',
                ]
            )
            diff = proc.stdout
            if self.state.is_markdown():
                # undo the protection of the link anchor from being split
                diff = markdown_links_re.sub(lambda x: f'[{urllib.parse.unquote(x.group(1))}]({x.group(2)})', diff)
            if command.startswith('wdiff'):
                logger.warning(
                    "Job {self.job.index_number}: Using external wdiff; note that a 'wdiff' differ is now available "
                    'within webchanges'
                )
                if self.job.contextlines == 0:
                    # remove lines that don't have any changes
                    keeplines = [
                        line
                        for line in diff.splitlines(keepends=True)
                        if any(x in line for x in ('{+', '+}', '[-', '-]'))
                    ]
                    diff = ''.join(keeplines)

            if directives.get('is_html'):
                diff_text = self.html2text(diff)
                out_diff.update(
                    {
                        'plain': head_text + diff_text,
                        'markdown': head_text + diff_text,
                        'html': head_html + diff,
                    }
                )
            else:
                diff_text = diff
                out_diff.update(
                    {
                        'plain': head_text + diff_text,
                        'markdown': head_text + diff_text,
                    }
                )

        if report_kind == 'html' and 'html' not in out_diff:
            if command.startswith('wdiff'):
                # colorize output of wdiff
                out_diff['html'] = head_html + self.wdiff_to_html(diff_text)
            else:
                out_diff['html'] = head_html + html.escape(diff_text)

        if self.job.monospace and 'html' in out_diff:
            out_diff['html'] += '</span>'

        return out_diff

    def wdiff_to_html(self, diff: str) -> str:
        """Colorize output of wdiff.

        :param diff: The output of the wdiff command.
        :returns: The colorized HTML output.
        """
        html_diff = html.escape(diff)
        if self.state.is_markdown():
            # detect and fix multiline additions or deletions
            is_add = False
            is_del = False
            new_diff = []
            for line in html_diff.splitlines():
                if is_add:
                    line = '{+' + line
                    is_add = False
                elif is_del:
                    line = '[-' + line
                    is_del = False
                for match in re.findall(r'\[-|-]|{\+|\+}', line):
                    if match == '[-':
                        is_del = True
                    if match == '-]':
                        is_del = False
                    if match == '{+':
                        is_add = True
                    if match == '+}':
                        is_add = False
                if is_add:
                    line += '+}'
                elif is_del:
                    line += '-]'
                new_diff.append(line)
            html_diff = '<br>\n'.join(new_diff)

        # wdiff colorization (cannot be done with global CSS class as Gmail overrides it)
        html_diff = re.sub(
            r'\{\+(.*?)\+}',
            lambda x: f'<span style="{self.css_added_style}">{x.group(1)}</span>',
            html_diff,
            flags=re.DOTALL,
        )
        html_diff = re.sub(
            r'\[-(.*?)-]',
            lambda x: f'<span style="{self.css_deltd_style}">{x.group(1)}</span>',
            html_diff,
            flags=re.DOTALL,
        )
        if self.job.monospace:
            return f'<span style="font-family:monospace;white-space:pre-wrap">{html_diff}</span>'
        return html_diff


class DeepdiffDiffer(DifferBase):
    """Compares structured data (JSON, YAML or XML) and reports the changes."""

    __kind__ = 'deepdiff'

    __supported_directives__: dict[str, str] = {
        'data_type': "either 'json' (default), 'yaml', or 'xml'",
        'ignore_order': 'Whether to ignore the order in which the items have appeared (default: false)',
        'ignore_string_case': 'Whether to be case-sensitive or not when comparing strings (default: false)',
        'significant_digits': (
            'The number of digits AFTER the decimal point to be used in the comparison (default: no limit)'
        ),
        'compact': 'Whether to output a compact representation that also ignores changes of types (default: false)',
        'cutoff_distance_for_pairs': (
            'With ignore_order, two changed items are paired and compared in depth only if their deep distance (0 to '
            '1) is below this value; otherwise they are reported as one item removed plus one added (default: 1.0, '
            "i.e. always pair; the deepdiff library's own default is 0.3)"
        ),
        'cutoff_intersection_for_pairs': (
            'With ignore_order, pairing of changed items is attempted only if the intersection distance of the two '
            'iterables (0 = identical, 1 = nothing in common) is below this value; otherwise each changed item is '
            "reported in its entirety (default: 1.0, i.e. always attempt pairing; the deepdiff library's own default "
            'is 0.7)'
        ),
        'threshold_to_diff_deeper': (
            'The fraction (0 to 1) of keys two dictionaries must share for them to be compared key by key instead of '
            'being reported as one whole new value (default: 0, i.e. always compare key by key; the deepdiff '
            "library's own default is 0.33)"
        ),
    }

    def differ(  # noqa: C901 mccabe complexity too high
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Generate the report of the changes in the data."""
        try:
            from deepdiff import DeepDiff
        except ImportError as e:  # pragma: no cover
            self.raise_import_error('deepdiff', e, extra='deepdiff')

        span_added = f'<span style="{self.css_added_style}">'
        span_deltd = f'<span style="{self.css_deltd_style}">'
        span_remvd = f'<span style="{self.css_remvd_style}">'

        def _pretty_deepdiff(
            ddiff: DeepDiff,
            report_kind: ReportKind,
            compact: bool,
        ) -> str:
            """The pretty human-readable string of the diff, regardless of the view used to generate it.

            A customized version of deepdiff.serialization.SerializationMixin.pretty, edited to include the values
            deleted or added and an option for colorized HTML output.

            :param ddiff: The diff object.
            :param report_kind: The report kind.
            :param compact: Whether to return diff text in compact mode.
            """
            # Edited strings originally in deepdiff.serialization._get_pretty_form_text
            # See https://github.com/seperman/deepdiff/blob/master/deepdiff/serialization.py
            if compact:
                root = '⊤'  # noqa: RUF001 DOWN TACK
                if report_kind == 'html':
                    pretty_form_texts = {
                        'type_changes': (
                            f'{{diff_path}}: {span_deltd}{{val_t1}}</span> ⮕ {span_added}{{val_t2}}</span>'
                        ),
                        'values_changed': (
                            f'{{diff_path}}: {span_deltd}{{val_t1}}</span> ⮕ {span_added}{{val_t2}}</span>'
                        ),
                        'dictionary_item_added': f'{{diff_path}}: {span_added}{{val_t2}}</span>',
                        'dictionary_item_removed': f'{span_deltd}{{diff_path}}: {{val_t1}}</span>',
                        'iterable_item_added': f'{{diff_path}}: {span_added}{{val_t2}}</span>',
                        'iterable_item_removed': f'{span_deltd}{{diff_path}}: {{val_t1}}</span>',
                        'attribute_added': f'{{diff_path}}: {span_added}{{val_t2}}</span>',
                        'attribute_removed': f'{span_remvd}{{diff_path}}</span>: {span_deltd}{{val_t1}}</span>',
                        'set_item_added': f'⊤[{{val_t2}}]: {span_added}{{val_t1}}</span>',  # noqa: RUF001 DOWN TACK
                        'set_item_removed': (
                            f'{span_remvd}⊤[{{val_t1}}]</span>: {span_deltd}{{val_t2}}</span>'  # noqa: RUF001
                        ),
                        'repetition_change': (
                            f'{{diff_path}}: repetition change {span_deltd}{{val_t1}}</span> ⮕ '
                            f'{span_added}{{val_t2}}</span>'
                        ),
                    }
                else:
                    pretty_form_texts = {
                        'type_changes': '{diff_path}: {val_t1} → {val_t2}',
                        'values_changed': '{diff_path}: {val_t1} → {val_t2}',
                        'dictionary_item_added': '{diff_path}: new {val_t2}',
                        'dictionary_item_removed': '{diff_path}: removed {val_t1}',
                        'iterable_item_added': '{diff_path}: new {val_t2}',
                        'iterable_item_removed': '{diff_path}: removed {val_t1}',
                        'attribute_added': '{diff_path}: new {val_t2}',
                        'attribute_removed': '{diff_path}: removed {val_t1}',
                        'set_item_added': '⊤[{val_t2}]: new {val_t1}',  # noqa: RUF001 DOWN TACK
                        'set_item_removed': '⊤[{val_t1}]: removed {val_t2}',  # noqa: RUF001 DOWN TACK
                        'repetition_change': '{diff_path}: repetition change {val_t1} → {val_t2}',
                    }
            else:  # not compact
                root = 'root'
                if report_kind == 'html':
                    pretty_form_texts = {
                        'type_changes': (
                            'Type of {diff_path} changed from {type_t1} to {type_t2} and value changed '
                            f'from {span_deltd}{{val_t1}}</span> to {span_added}{{val_t2}}</span>.'
                        ),
                        'values_changed': (
                            f'Value of {{diff_path}} changed from {span_deltd}{{val_t1}}</span> to {span_added}'
                            '{val_t2}</span>.'
                        ),
                        'dictionary_item_added': (
                            f'Item {{diff_path}} added to dictionary as {span_added}{{val_t2}}</span>.'
                        ),
                        'dictionary_item_removed': (
                            f'Item {{diff_path}} removed from dictionary (was {span_deltd}{{val_t1}}</span>).'
                        ),
                        'iterable_item_added': (
                            f'Item {{diff_path}} added to iterable as {span_added}{{val_t2}}</span>.'
                        ),
                        'iterable_item_removed': (
                            f'Item {{diff_path}} removed from iterable (was {span_deltd}{{val_t1}}</span>).'
                        ),
                        'attribute_added': f'Attribute {{diff_path}} added as {span_added}{{val_t2}}</span>.',
                        'attribute_removed': f'Attribute {{diff_path}} removed (was {span_deltd}{{val_t1}}</span>).',
                        'set_item_added': f'Item root[{{val_t2}}] added to set as {span_added}{{val_t1}}</span>.',
                        'set_item_removed': (
                            f'Item root[{{val_t1}}] removed from set (was {span_deltd}{{val_t2}}</span>).'
                        ),
                        'repetition_change': (
                            f'Repetition change for item {{diff_path}} ({span_deltd}{{val_t2}}</span>).'
                        ),
                    }
                else:
                    pretty_form_texts = {
                        'type_changes': (
                            'Type of {diff_path} changed from {type_t1} to {type_t2} and value changed '
                            'from {val_t1} to {val_t2}.'
                        ),
                        'values_changed': 'Value of {diff_path} changed from {val_t1} to {val_t2}.',
                        'dictionary_item_added': 'Item {diff_path} added to dictionary as {val_t2}.',
                        'dictionary_item_removed': 'Item {diff_path} removed from dictionary (was {val_t1}).',
                        'iterable_item_added': 'Item {diff_path} added to iterable as {val_t2}.',
                        'iterable_item_removed': 'Item {diff_path} removed from iterable (was {val_t1}).',
                        'attribute_added': 'Attribute {diff_path} added as {val_t2}.',
                        'attribute_removed': 'Attribute {diff_path} removed (was {val_t1}).',
                        'set_item_added': 'Item root[{val_t2}] added to set as {val_t1}.',
                        'set_item_removed': 'Item root[{val_t1}] removed from set (was {val_t2}).',
                        'repetition_change': 'Repetition change for item {diff_path} ({val_t2}).',
                    }

            def _pretty_print_diff(ddiff: DiffLevel) -> str:
                """Customized deepdiff pretty_print_diff() that includes the values deleted or added."""

                def stringify_value(value: Any, value_type: str) -> str:  # noqa: ANN401 Dynamically typed expressions Any are disallowed
                    if value_type in {'str', 'int', 'float'}:
                        if compact:
                            return f"'{value}'"
                        return f'"{value}"'
                    if value_type in {'dict', 'list'}:
                        if compact:
                            value_string = yaml.safe_dump(
                                value,
                                default_flow_style=False,
                                width=999,
                                allow_unicode=True,
                                sort_keys=False,
                            )
                            value_list = value_string.splitlines(keepends=True)
                            if len(value_list) < 2:
                                return value_string
                            value_string = '\n    ' + '    '.join(value_list)
                            return value_string.rstrip()
                        return json.dumps(value, ensure_ascii=False, indent=2)
                    return str(value)

                def escape(text: str) -> str:
                    return html.escape(text, quote=False) if report_kind == 'html' else text

                type_t1 = type(ddiff.t1).__name__
                val_t1 = escape(stringify_value(ddiff.t1, type_t1))
                type_t2 = type(ddiff.t2).__name__
                val_t2 = escape(stringify_value(ddiff.t2, type_t2))

                diff_path = escape(str(ddiff.path(root=root)))
                return '• ' + pretty_form_texts.get(
                    ddiff.report_type or '',
                    '',
                ).format(
                    diff_path=diff_path,
                    type_t1=type_t1,
                    type_t2=type_t2,
                    val_t1=val_t1,
                    val_t2=val_t2,
                )

            def _pretty_print_diff_markdown_to_html(ddiff: DiffLevel) -> str:
                """Customized deepdiff pretty_print_diff() with the values deleted or added, and Markdown as HTML."""

                def stringify_value(value: Any, value_type: str) -> str:  # noqa: ANN401 Dynamically typed expressions Any are disallowed
                    extras = self.job.markdown_extras
                    if value_type in {'str', 'int', 'float'}:
                        return f"'{mark_to_html(str(value), extras=extras)}'"
                    if value_type in {'dict', 'list'}:
                        if compact:
                            value_string = yaml.safe_dump(
                                value,
                                default_flow_style=False,
                                width=999,
                                allow_unicode=True,
                                sort_keys=False,
                            )
                            value_list = value_string.splitlines(keepends=True)
                            if len(value_list) < 2:
                                return html.escape(value_string, quote=False)
                            value_string = mark_to_html('\n    ' + '    '.join(value_list), extras=extras)
                            return value_string.rstrip()
                        return mark_to_html(json.dumps(value, ensure_ascii=False, indent=2), extras=extras)
                    return mark_to_html(str(value), extras=extras)

                type_t1 = type(ddiff.t1).__name__
                val_t1 = stringify_value(ddiff.t1, type_t1)
                type_t2 = type(ddiff.t2).__name__
                val_t2 = stringify_value(ddiff.t2, type_t2)

                diff_path = html.escape(str(ddiff.path(root=root)), quote=False)
                return '• ' + pretty_form_texts.get(
                    ddiff.report_type or '',
                    '',
                ).format(
                    diff_path=diff_path,
                    type_t1=type_t1,
                    type_t2=type_t2,
                    val_t1=val_t1,
                    val_t2=val_t2,
                )

            result = (
                [
                    _pretty_print_diff_markdown_to_html(item_key)
                    for tree_item in ddiff.tree.values()
                    for item_key in tree_item
                ]
                if report_kind == 'html' and self.state.is_markdown()
                else [_pretty_print_diff(item_key) for tree_item in ddiff.tree.values() for item_key in tree_item]
            )

            return '\n'.join(result)

        def _serialize_method(
            mime_type: str | None, data_label: Literal['Old', 'New']
        ) -> Literal['json', 'yaml', 'xml', 'text'] | None:
            """Parses the data's media type (fka MIME type) to determine if it's a known serialization method.

            Uses data from https://www.iana.org/assignments/media-types/media-types.xhtml as well as various internet
            searches.

            :param mime_type: The media type (formerly known as MIME type) of the data.
            :param data_label: Either old or new, used for error reporting.

            :returns: Known serialization method or None.
            """
            if not mime_type:
                logger.info(
                    "Differ %s data_type for %s data defaulted to 'json' as media type is missing.",
                    self.__kind__,
                    data_label,
                )
                return 'json'

            media_type, subtype = mime_type.split('/', 1)
            subtype = subtype.removeprefix('x-')  # 'x-' is deprecated per RFC6648 and needs to be removed
            subtype = subtype.split('.')[-1]  # remove facet name; see RFC6838
            subtype, subtype_suffix = subtype.split('+', 1) if '+' in subtype else (subtype, None)

            if media_type not in ('text', 'application'):
                return None
            if {'yaml', 'yml'} & {subtype, subtype_suffix}:
                return 'yaml'
            if 'xml' in (subtype, subtype_suffix):
                return 'xml'
            if 'json' in (subtype, subtype_suffix):
                return 'json'
            if media_type == 'application':
                logger.info(
                    'Differ %s could not determine known serialization type of %s data from '
                    "media type %s; defaulting to 'json'.",
                    self.__kind__,
                    data_label,
                    mime_type,
                )
                return 'json'
            if not (media_type == 'text' and subtype == 'plain'):
                logger.info(
                    "Differ %s could not determine data type of %s data from media type %s; defaulting to 'text'.",
                    self.__kind__,
                    data_label,
                    mime_type,
                )
            return 'text'

        def deserialize_data(
            data: str | bytes,
            media_type: str | None,
            data_type: Literal['json', 'yaml', 'xml', 'text'] | None,
            data_label: Literal['Old', 'New'],
        ) -> tuple[Any, dict | None]:
            """Deserializes the stored data.

            :param data: The stored data.
            :param mime_type: The media type (formerly MIME type) of the data.
            :param data_type: The value of the data_type sub-parameter (overrides media type)
            :param data_label: Either old or new, used for error reporting

            :returns: The deserialized data, any errors
            """
            if not data:
                return data, None
            deserialize_method = data_type or _serialize_method(media_type, data_label)
            if deserialize_method == 'json':
                try:
                    return json.loads(data), None
                except json.JSONDecodeError as e:
                    self.state.exception = e
                    self.state.traceback = self.job.format_error(e, traceback.format_exc())
                    logger.error(
                        'Job %s: %s data is invalid JSON: %s (%s)',
                        self.job.index_number,
                        data_label,
                        e,
                        self.job.get_location(),
                    )
                    logger.info('Job %s: %r', self.job.index_number, data)
                    return None, {
                        'plain': f'Differ {self.__kind__} ERROR: {data_label} data is invalid JSON\n{e}',
                        'markdown': f'Differ {self.__kind__} **ERROR: {data_label} data is invalid JSON**\n{e}',
                        'html': (
                            f'Differ {self.__kind__} <b>ERROR: {data_label} data is invalid JSON</b>\n'
                            f'{html.escape(str(e))}'
                        ),
                    }
            if deserialize_method == 'yaml':
                try:
                    return yaml.safe_load(data), None
                except yaml.YAMLError as e:
                    self.state.exception = e
                    self.state.traceback = self.job.format_error(e, traceback.format_exc())
                    logger.error(
                        'Job %s: %s data is invalid YAML: %s (%s)',
                        self.job.index_number,
                        data_label,
                        e,
                        self.job.get_location(),
                    )
                    logger.info('Job %s: %r', self.job.index_number, data)
                    return None, {
                        'plain': f'Differ {self.__kind__} ERROR: {data_label} data is invalid YAML\n{e}',
                        'markdown': f'Differ {self.__kind__} **ERROR: {data_label} data is invalid YAML**\n{e}',
                        'html': (
                            f'Differ {self.__kind__} <b>ERROR: {data_label} data is invalid YAML</b>\n'
                            f'{html.escape(str(e))}'
                        ),
                    }
            if deserialize_method == 'xml':
                try:
                    import xmltodict
                except ImportError as e:  # pragma: no cover
                    self.raise_import_error('xmltodict', e, extra='deepdiff_xml')
                try:
                    return xmltodict.parse(data), None
                except ExpatError as e:
                    self.state.exception = e
                    self.state.traceback = self.job.format_error(e, traceback.format_exc())
                    logger.error(
                        'Job %s: %s data is invalid XML: %s (%s)',
                        self.job.index_number,
                        data_label,
                        e,
                        self.job.get_location(),
                    )
                    logger.info('Job %s: %r', self.job.index_number, data)
                    return None, {
                        'plain': f'Differ {self.__kind__} ERROR: {data_label} data is invalid XML\n{e}',
                        'markdown': f'Differ {self.__kind__} **ERROR: {data_label} data is invalid XML**\n{e}',
                        'html': (
                            f'Differ {self.__kind__} <b>ERROR: {data_label} data is invalid XML</b>\n'
                            f'{html.escape(str(e))}'
                        ),
                    }
            if deserialize_method == 'text':
                return data, None
            return None, {
                'plain': f'Differ {self.__kind__} ERROR: data_type {data_type} is not supported',
                'markdown': f'Differ {self.__kind__} **ERROR: data_type {data_type} is not supported**',
                'html': (
                    f'Differ {self.__kind__} <b>ERROR: data_type {html.escape(str(data_type))} is not supported</b>'
                ),
            }

        old_data, err = deserialize_data(
            self.state.old_data,
            self.state.old_mime_type,
            directives.get('data_type'),
            'Old',
        )
        if err:
            return err
        new_data, err = deserialize_data(
            self.state.new_data,
            self.state.new_mime_type,
            directives.get('data_type'),
            'New',
        )
        if err:
            return err
        ignore_order = bool(directives.get('ignore_order'))
        ignore_string_case = bool(directives.get('ignore_string_case'))
        significant_digits = directives.get('significant_digits')
        compact = bool(directives.get('compact'))
        # Unlike the deepdiff library's defaults, always pair changed items and compare them in depth: the two
        # snapshots being compared are near-identical by construction, so reporting the individual nested values that
        # changed (instead of dumping a whole changed dictionary or list item) is almost always what is wanted.
        cutoff_distance_for_pairs = directives.get('cutoff_distance_for_pairs', 1.0)
        cutoff_intersection_for_pairs = directives.get('cutoff_intersection_for_pairs', 1.0)
        threshold_to_diff_deeper = directives.get('threshold_to_diff_deeper', 0.0)
        logger.debug(
            'Job %s: Differ deepdiff using cutoff_distance_for_pairs=%s, cutoff_intersection_for_pairs=%s, '
            'threshold_to_diff_deeper=%s',
            self.job.index_number,
            cutoff_distance_for_pairs,
            cutoff_intersection_for_pairs,
            threshold_to_diff_deeper,
        )
        ddiff = DeepDiff(
            old_data,
            new_data,
            cache_purge_level=0,
            cache_size=500,
            cache_tuning_sample_size=500,
            cutoff_distance_for_pairs=cutoff_distance_for_pairs,
            cutoff_intersection_for_pairs=cutoff_intersection_for_pairs,
            default_timezone=tz,  # ty:ignore[invalid-argument-type]
            ignore_numeric_type_changes=True,
            ignore_order=ignore_order,
            ignore_string_case=ignore_string_case,
            ignore_string_type_changes=True,
            significant_digits=significant_digits,
            threshold_to_diff_deeper=threshold_to_diff_deeper,
            verbose_level=min(2, max(0, math.ceil(3 - logger.getEffectiveLevel() / 10))),
        )
        diff_text = _pretty_deepdiff(ddiff, report_kind, compact)
        if not diff_text:
            self.state.verb = 'changed,no_report'
            return {'plain': '', 'markdown': '', 'html': ''}

        self.job.set_to_monospace()
        if report_kind == 'html':
            html_diff = (
                f'<span style="font-family:monospace;white-space:pre-wrap;">'
                # f'Differ: {self.__kind__} for {data_type}\n'
                f'<span style="color:darkred;">--- @ {self.make_timestamp(self.state.old_timestamp, tz)}</span>\n'
                f'<span style="color:darkgreen;">+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}</span>\n'
                + diff_text.replace('][', ']<wbr>[')
                + '</span>'
            )
            return {'html': html_diff}
        text_diff = (
            # f'Differ: {self.__kind__} for {data_type}\n'
            f'--- @ {self.make_timestamp(self.state.old_timestamp, tz)}\n'
            f'+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}\n'
            f'{diff_text}'
        )
        return {'plain': text_diff, 'markdown': text_diff}


class ImageDiffer(DifferBase):
    """Compares two images providing an image outlining areas that have changed."""

    __kind__ = 'image'

    __supported_directives__: dict[str, str] = {
        'data_type': (
            "'url' (to retrieve an image), 'ascii85' (Ascii85 data), 'base64' (Base64 data) or 'filename' (the path "
            "to an image file) (default: 'url')"
        ),
        'mse_threshold': (
            'the minimum mean squared error (MSE) between two images to consider them changed, if numpy in installed '
            '(default: 2.5)'
        ),
        'ai_google': 'Generative AI summary of changes',
    }

    def differ(  # noqa: C901 mccabe complexity too high
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Generate the image highlighting the changes."""
        warnings.warn(
            f'Job {self.job.index_number}: Using differ {self.__kind__}, which is BETA, may have bugs, and may '
            f'change in the future. Please report any problems or suggestions at '
            f'https://github.com/mborsetti/webchanges/discussions.',
            RuntimeWarning,
            stacklevel=1,
        )
        try:
            from PIL import Image, ImageChops, ImageEnhance, ImageStat
        except ImportError as e:  # pragma: no cover
            self.raise_import_error('pillow', e, extra='imagediff')

        def load_image_from_web(url: str) -> Image.Image:
            """Fetches the image from an url with the first HTTP client available of httpx2 > requests > curl_cffi."""
            logger.debug('Retrieving image from %s', url)
            if httpx2 is not None:
                with httpx2.stream('GET', url, timeout=10) as response:
                    response.raise_for_status()
                    return Image.open(BytesIO(b''.join(response.iter_bytes())))
            if importlib.util.find_spec('requests') is not None:  # pragma: no cover
                import requests

                fallback_response = requests.get(url, timeout=10)
            else:  # pragma: no cover
                try:
                    from curl_cffi import requests as curl_cffi_requests
                except ImportError as e:
                    self.raise_import_error('httpx2', e)
                fallback_response = curl_cffi_requests.get(url, timeout=10)
            fallback_response.raise_for_status()  # pragma: no cover
            return Image.open(BytesIO(fallback_response.content))  # pragma: no cover

        def load_image_from_file(filename: str) -> Image.Image:
            """Load an image from a file."""
            logger.debug('Reading image from %s', filename)
            return Image.open(filename)

        def load_image_from_base64(base_64: str) -> Image.Image:
            """Load an image from an encoded bytes object."""
            logger.debug('Retrieving image from a base64 string')
            return Image.open(BytesIO(base64.b64decode(base_64)))

        def load_image_from_ascii85(ascii85: str) -> Image.Image:
            """Load an image from an encoded bytes object."""
            logger.debug('Retrieving image from an ascii85 string')
            return Image.open(BytesIO(base64.a85decode(ascii85)))

        def compute_diff_image(img1: Image.Image, img2: Image.Image) -> tuple[Image.Image, float | None]:
            """Compute the difference between two images."""
            # Compute the absolute value of the pixel-by-pixel difference between the two images.
            diff_image = ImageChops.difference(img1, img2)

            # Compute the mean squared error between the images (optional: needs numpy)
            try:
                import numpy as np
            except ImportError as e:  # pragma: no cover
                error = missing_dependency(
                    e, 'numpy', used_by='computing the mean squared error', location=self.job.get_indexed_location()
                )
                logger.debug('%s It is not reported.', error)
                mse_value = None
            else:
                diff_array = np.array(diff_image)
                mse_value = float(np.mean(np.square(diff_array)))

            # Create the diff image by overlaying this difference on a darkened greyscale background
            back_image = img1.convert('L')
            back_image_brightness = ImageStat.Stat(back_image).rms[0]
            back_image = ImageEnhance.Brightness(back_image).enhance(back_image_brightness / 225)

            # Convert the 'L' image to 'RGB' using a matrix that applies to yellow tint
            # The matrix has 12 elements: 4 for Red, 4 for Green, and 4 for Blue.
            # For yellow, we want Red and Green to copy the L values (1.0) and Blue to be zero.
            # The matrix is: [R, G, B, A] for each of the three output channels
            yellow_tint_matrix = (
                1.0,
                0.0,
                0.0,
                0.0,  # Red = 100% of the grayscale value
                1.0,
                0.0,
                0.0,
                0.0,  # Green = 100% of the grayscale value
                0.0,
                0.0,
                0.0,
                0.0,  # Blue = 0% of the grayscale value
            )

            # Apply the conversion
            diff_colored = diff_image.convert('RGB').convert('RGB', matrix=yellow_tint_matrix)

            final_img = ImageChops.add(back_image.convert('RGB'), diff_colored)
            final_img.format = img2.format

            return final_img, mse_value

        def ai_google(
            old_image: Image.Image,
            new_image: Image.Image,
            diff_image: Image.Image,
            directives: AiGoogleDirectives,
        ) -> tuple[str, str]:
            """Summarize changes in image using Generative AI (ALPHA).  Returns summary and model name."""
            logger.info('Job %s: Running ai_google for %s differ', self.job.index_number, self.__kind__)
            warnings.warn(
                f'Job {self.job.index_number}: Using differ {self.__kind__} with ai_google, which is ALPHA, '
                f'may have bugs, and may change in the future. Please report any problems or suggestions at '
                f'https://github.com/mborsetti/webchanges/discussions.',
                RuntimeWarning,
                stacklevel=1,
            )
            if httpx2 is None:  # pragma: no cover  # unlike jobs, the AI summaries have no requests/curl_cffi fallback
                raise missing_dependency(
                    "No module named 'httpx2'",
                    'httpx2',
                    used_by=f"the AI summary of the '{self.__kind__}' differ",
                    location=self.job.get_indexed_location(),
                )

            api_version = '1beta'
            gemini_api_key = os.environ.get('GEMINI_API_KEY', '').rstrip()
            if len(gemini_api_key) != 39:
                logger.error(
                    'Job %s: Environment variable GEMINI_API_KEY not found or is of the incorrect length %s (%s)',
                    self.job.index_number,
                    len(gemini_api_key),
                    self.job.get_location(),
                )
                return (
                    (
                        f'## ERROR in summarizing changes using Google AI:\n'
                        f'Environment variable GEMINI_API_KEY not found or is of the incorrect length '
                        f'{len(gemini_api_key)}.\n'
                    ),
                    '',
                )

            def _load_image(img_data: tuple[str, Image.Image]) -> dict[str, dict[str, str] | Exception | str]:
                """Upload an image to the Google AI Files API and return its file_data (or an error).

                The resumable-upload POSTs are made through ``_ai_google_post_with_retry``, so transient 429/503
                responses are retried automatically.
                """
                img_name, image = img_data
                # Convert image to bytes
                img_byte_arr = BytesIO()
                image.save(img_byte_arr, format=image.format)
                image_data = img_byte_arr.getvalue()
                mime_type = f'image/{image.format.lower()}'  # ty:ignore[missing-union-attribute]

                logger.info(
                    'Job %s: Loading %s (%s) to Google AI (%.0f kbytes)',
                    self.job.index_number,
                    img_name,
                    image.format,
                    len(image_data) / 1024,
                )

                # Initial resumable upload request
                headers = {
                    'X-Goog-Upload-Protocol': 'resumable',
                    'X-Goog-Upload-Command': 'start',
                    'X-Goog-Upload-Header-Content-Length': str(len(image_data)),
                    'X-Goog-Upload-Header-Content-Type': mime_type,
                    'Content-Type': 'application/json',
                }
                data = {'file': {'display_name': 'TEXT'}}

                with httpx2.Client(http2=h2 is not None, timeout=self.job.timeout) as http_client:
                    try:
                        response = _ai_google_post_with_retry(
                            http_client,
                            f'https://generativelanguage.googleapis.com/upload/v{api_version}/files?'
                            f'key={gemini_api_key}',
                            job=self.job,
                            headers=headers,
                            json=data,
                        )
                    except httpx2.HTTPError as e:
                        return {'error': e, 'img_name': img_name}
                    upload_url = response.headers['X-Goog-Upload-Url']

                    # Upload the image data
                    headers = {
                        'Content-Length': str(len(image_data)),
                        'X-Goog-Upload-Offset': '0',
                        'X-Goog-Upload-Command': 'upload, finalize',
                    }
                    try:
                        response = _ai_google_post_with_retry(
                            http_client, upload_url, job=self.job, headers=headers, content=image_data
                        )
                    except httpx2.HTTPError as e:
                        return {'error': e, 'img_name': img_name}

                # Extract file URI from response
                file_info = response.json()
                file_uri = file_info['file']['uri']
                logger.info('Job %s: %s loaded to %s', self.job.index_number, img_name.capitalize(), file_uri)

                return {
                    'file_data': {
                        'mime_type': mime_type,
                        'file_uri': file_uri,
                    }
                }

            # upload to Google
            additional_parts: list[dict[str, Any]] = []
            executor = ThreadPoolExecutor()
            for additional_part in executor.map(
                _load_image,
                (
                    ('old image', old_image),
                    ('new image', new_image),
                    # ('differences image', diff_image),
                ),
            ):
                if 'error' not in additional_part:
                    additional_parts.append(additional_part)
                else:
                    logger.error(
                        'Job %s: ai_google for %s HTTP Client error %s when loading %s to Google AI: %s',
                        self.job.index_number,
                        self.__kind__,
                        type(additional_part['error']),
                        additional_part['img_name'],
                        additional_part['error'],
                    )
                    return (
                        (
                            f'HTTP Client error {type(additional_part["error"])} when loading '
                            f'{additional_part["img_name"]} to Google AI: {additional_part["error"]}'
                        ),
                        '',
                    )

            system_instructions = (
                'You are a meticulous visual comparison agent. Your task is to analyze two images: an "old '
                'version" and a "new version". Your entire focus is on identifying and listing the concrete, '
                'factual differences between them.'
            )
            model_prompt = (
                '**Instructions:**\n'
                '\n'
                f'1.  **Identify Changes:** Directly compare the "new version" '
                f'{additional_parts[0]["file_data"]["file_uri"]} to the "old version" '
                f'{additional_parts[1]["file_data"]["file_uri"]} and identify all additions, removals, and alterations '
                'of visual elements.\n'
                '\n'
                '2.  **Filter for Significance:** From your initial list of changes, you must filter out any that '
                'are minor or cosmetic. A difference is only significant if it alters the core subject matter or '
                'the main message of the image.\n'
                '    *   **IGNORE:** Minor shifts in layout, small changes in color saturation or brightness, or '
                'other cosmetic adjustments that do not change what the image is depicting.\n'
                '    *   **FOCUS ON:** Tangible changes such as added objects, removed people, or altered text.\n'
                '\n'
                '3.  **Summarize the Differences:**\n'
                '    *   Present the significant differences as a bulleted list under the heading "Summary of '
                'Changes".\n'
                '    *   For each point, state the difference factually and concisely (e.g., "An apple was added '
                "to the table,\" \"The text on the sign was changed from 'Open' to 'Closed'\").\n"
                '    *   Only if a change directly and clearly alters the primary message or interpretation of the '
                'image, you may add a brief, one-sentence explanation of this shift. Do not speculate on deeper '
                'meanings.\n'
                '\n'
                '4.  **No Differences Found:** If you analyze both images and find no significant differences '
                'according to the criteria above, you must respond with only the phrase: "No significant '
                'differences were found between the two images." Do not attempt to find minor differences to report.\n'
                '\n'
                '5.  **Grounding:** Your entire analysis must be based solely on the visual information present in '
                'the two images. Do not make assumptions or introduce any external information.'
            )
            summary, model_version = AIGoogleDiffer._send_to_model(
                self.job,
                system_instructions,
                model_prompt,
                additional_parts=additional_parts,
                directives=directives,
            )

            return summary, model_version

        data_type = directives.get('data_type', 'url')
        mse_threshold = directives.get('mse_threshold', 2.5)
        if not isinstance(self.state.old_data, str):
            raise ValueError('old_data is not a string')
        if not isinstance(self.state.new_data, str):
            raise ValueError('new_data is not a string')
        if data_type == 'url':
            old_image = load_image_from_web(self.state.old_data)
            new_image = load_image_from_web(self.state.new_data)
            old_data = f' (<a href="{html.escape(self.state.old_data)}" target="_blank">Old image</a>)'
            new_data = f' (<a href="{html.escape(self.state.new_data)}" target="_blank">New image</a>)'
        elif data_type == 'ascii85':
            old_image = load_image_from_ascii85(self.state.old_data)
            new_image = load_image_from_ascii85(self.state.new_data)
            old_data = ''
            new_data = ''
        elif data_type == 'base64':
            old_image = load_image_from_base64(self.state.old_data)
            new_image = load_image_from_base64(self.state.new_data)
            old_data = ''
            new_data = ''
        else:  # 'filename'
            old_image = load_image_from_file(self.state.old_data)
            new_image = load_image_from_file(self.state.new_data)
            old_data = f' (<a href="file://{html.escape(self.state.old_data)}" target="_blank">Old image</a>)'
            new_data = f' (<a href="file://{html.escape(self.state.new_data)}" target="_blank">New image</a>)'

        # Check formats  TODO: is it needed? under which circumstances?
        # if new_image.format != old_image.format:
        #     logger.info(f'Image formats do not match: {old_image.format} vs {new_image.format}')
        # else:
        #     logger.debug(f'image format is {old_image.format}')

        # Convert the images to a base64 object for HTML (before shrinking etc.)
        output_stream = BytesIO()
        old_image.save(output_stream, format=old_image.format)
        encoded_old = b64encode(output_stream.getvalue()).decode()
        if data_type == 'url':
            encoded_new = ''
        else:
            output_stream = BytesIO()
            new_image.save(output_stream, format=new_image.format)
            encoded_new = b64encode(output_stream.getvalue()).decode()

        # If needed, shrink the larger image
        if new_image.size != old_image.size:
            if new_image.size > old_image.size:
                logger.debug('Job %s: Shrinking the new image', self.job.index_number)
                img_format = new_image.format
                new_image = new_image.resize(old_image.size, Image.Resampling.LANCZOS)
                new_image.format = img_format

            else:
                logger.debug('Job %s: Shrinking the old image', self.job.index_number)
                img_format = old_image.format
                old_image = old_image.resize(new_image.size, Image.Resampling.LANCZOS)
                old_image.format = img_format

        if old_image == new_image:
            logger.info('Job %s: New image is identical to the old one', self.job.index_number)
            self.state.verb = 'unchanged'
            return {'plain': '', 'markdown': '', 'html': ''}

        diff_image, mse_value = compute_diff_image(old_image, new_image)
        if mse_value:
            logger.debug('Job %s: MSE value %.2f', self.job.index_number, mse_value)

        if mse_value and mse_value < mse_threshold:
            logger.info(
                'Job %s: MSE value %.2f below the threshold of %s; considering changes not worthy of a report',
                self.job.index_number,
                mse_value,
                mse_threshold,
            )
            self.state.verb = 'changed,no_report'
            return {'plain': '', 'markdown': '', 'html': ''}

        # prepare AI summary
        summary = ''
        model_version = ''
        if 'ai_google' in directives:
            summary, model_version = ai_google(old_image, new_image, diff_image, directives.get('ai_google', {}))

        # Prepare HTML output
        htm = [
            (
                f'<span style="font-family:monospace">'
                # f'Differ: {self.__kind__} for {data_type}',
                f'<span style="color:darkred;">--- @ {self.make_timestamp(self.state.old_timestamp, tz)}{old_data}'
                '</span>'
            ),
            (
                f'<span style="color:darkgreen;">+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}{new_data}'
                '</span>'
            ),
            '</span>',
            'New image:',
        ]
        if data_type == 'url':
            htm.append(f'<img src="{html.escape(self.state.new_data)}" style="max-width: 100%; display: block;">')
        else:
            htm.append(
                f'<img src="data:image/{(new_image.format or "").lower()};base64,{encoded_new}" '
                'style="max-width: 100%; display: block;">'
            )
        # Convert the difference image to a base64 object
        output_stream = BytesIO()
        diff_image.save(output_stream, format=diff_image.format)
        encoded_diff = b64encode(output_stream.getvalue()).decode()
        htm.extend(
            [
                'Differences from old (in yellow):',
                (
                    f'<img src="data:image/{(diff_image.format or "").lower()};base64,{encoded_diff}" '
                    'style="max-width: 100%; display: block;">'
                ),
                'Old image:',
                (
                    f'<img src="data:image/{(old_image.format or "").lower()};base64,{encoded_old}" '
                    'style="max-width: 100%; display: block;">'
                ),
            ]
        )
        changed_text = 'The image has changed; please see an HTML report for the visualization.'
        if not summary:
            return {
                'plain': changed_text,
                'markdown': changed_text,
                'html': '<br>\n'.join(htm),
            }

        directives_for_str = {key: value for key, value in directives.items() if key != 'model'}
        if 'prompt' in directives_for_str:
            directives_for_str['prompt'] = '«custom»'
        directives_text = (
            (
                ' (ai_google directive(s): '
                + ', '.join(f'{key}={str(value).replace("\n", "\\n")}' for key, value in directives_for_str.items())
                + ')'
            )
            if directives_for_str
            else ''
        )
        footer = f"Summary by Google Generative AI's model {model_version}{directives_text}."
        return {
            'plain': (
                f'{summary}\n\n\nA visualization of differences is available in {__package__} HTML reports.'
                f'\n------------\n{footer}'
            ),
            'markdown': (
                f'{summary}\n\n\nA visualization of differences is available in {__package__} HTML reports.'
                f'\n* * *\n{footer}'
            ),
            'html': '<br>\n'.join(
                [
                    mark_to_html(summary, extras=self.job.markdown_extras, document=True)
                    .replace('<h2>', '<h3>')
                    .replace('</h2>', '</h3>'),
                    '',
                    *htm,
                    '-----',
                    f'<i><small>{footer}</small></i>',
                ]
            ),
        }


class AIGoogleDiffer(DifferBase):
    """(Default) Generates a summary using Google Generative AI (Gemini models).

    Calls Google Gemini APIs; documentation at https://ai.google.dev/api/rest and tutorial at
    https://ai.google.dev/tutorials/rest_quickstart

    """

    __kind__ = 'ai_google'

    __supported_directives__: dict[str, str] = {
        'model': ('model name from https://ai.google.dev/gemini-api/docs/models/gemini (default: gemini-2.0-flash)'),
        'system_instructions': (
            'Optional tone and style instructions for the model (default: see documentation at'
            'https://webchanges.readthedocs.io/en/stable/differs.html#ai-google-diff)'
        ),
        'prompt': 'a custom prompt - {unified_diff}, {unified_diff_new}, {old_text} and {new_text} will be replaced',
        'additions_only': 'summarizes only added lines (including as a result of a change)',
        'prompt_ud_context_lines': 'the number of context lines for {unified_diff} (default: 9999)',
        'timeout': 'the number of seconds before timing out the API call (default: 300)',
        'max_output_tokens': "the maximum number of tokens returned by the model (default: None, i.e. model's default)",
        'media_resolution': 'a control of the maximum number of tokens allocated per input image or video frame',
        'temperature': "the model's Temperature parameter (default: 0.0)",
        'thinking_budget': "only for Gemini 2.5: The model's thinking budget",
        'thinking_level': (
            "For Gemini 3, the maximum depth of the model's internal reasoning process before it produces a response"
        ),
        'top_p': "the model's TopP parameter (default: None, i.e. model's default",
        'top_k': "the model's TopK parameter (default: None, i.e. model's default",
        'tools': "data passed on to the API's 'tools' field (default: None)",
        'diff': 'the differ (a name, or a dict with name and sub-directives) generating the diff following the summary',
        'unified': "deprecated: use 'diff'",
    }
    __default_directive__ = 'model'

    # The differs that can generate the diff following the summary (ai_google itself would recurse; image needs images)
    DIFF_KINDS = ('unified', 'wdiff', 'table', 'deepdiff', 'command')

    @staticmethod
    def _send_to_model(
        job: JobBase,
        system_instructions: str,
        model_prompt: str,
        additional_parts: list[dict[str, Any]] | None = None,
        directives: AiGoogleDirectives | None = None,
    ) -> tuple[str, str]:
        """Creates the summary request to the model; returns the summary and the version of the actual model used.

        Transient API errors (HTTP 429 rate-limit and 503 service-unavailable) are retried automatically via
        ``_ai_google_post_with_retry`` (up to a cumulative ``AI_GOOGLE_MAX_TOTAL_WAIT`` seconds of waiting).
        """
        if httpx2 is None:  # pragma: no cover  # unlike jobs, the AI summaries have no requests/curl_cffi fallback
            raise missing_dependency(
                "No module named 'httpx2'",
                'httpx2',
                used_by="the 'ai_google' differ",
                location=job.get_indexed_location(),
            )
        api_version = '1beta'
        if directives is None:
            directives = {}
        model = directives.get('model', 'gemini-2.0-flash')
        timeout = directives.get('timeout', 300)
        max_output_tokens = directives.get('max_output_tokens')
        temperature = directives.get('temperature', 0.0)
        top_p = directives.get('top_p', 1.0 if temperature == 0.0 else None)
        top_k = directives.get('top_k')
        gemini_api_key = os.environ.get('GEMINI_API_KEY', '').rstrip()
        if len(gemini_api_key) != 39:
            logger.error(
                'Job %s: Environment variable GEMINI_API_KEY not found or is of the incorrect length %s (%s)',
                job.index_number,
                len(gemini_api_key),
                job.get_location(),
            )
            return (
                (
                    f'## ERROR in summarizing changes using Google AI:\n'
                    f'Environment variable GEMINI_API_KEY not found or is of the incorrect length '
                    f'{len(gemini_api_key)}.'
                ),
                '',
            )

        parts: list[dict[str, Any]] = [{'text': model_prompt}]
        if directives.get('media_resolution'):
            parts[0]['mediaResolution'] = {'level': directives['media_resolution']}
        if additional_parts:
            parts.extend(additional_parts)
        generation_config: dict[str, Any] = {
            'maxOutputTokens': max_output_tokens,
            'temperature': temperature,
            'topP': top_p,
            'topK': top_k,
        }
        if directives.get('thinking_level'):
            generation_config['thinkingConfig'] = {'thinkingLevel': directives['thinking_level']}
        elif directives.get('thinking_budget'):
            generation_config['thinkingConfig'] = {'thinkingBudget': directives['thinking_budget']}
        data: dict[str, Any] = {
            'system_instruction': {'parts': [{'text': system_instructions}]},
            'contents': [{'parts': parts}],
            'generationConfig': generation_config,
        }
        if directives.get('tools'):
            data['tools'] = directives['tools']
        logger.info('Job %s: Making the content generation request to Google AI model %s', job.index_number, model)
        model_version = model  # default
        with httpx2.Client(http2=h2 is not None) as http_client:
            try:
                r = _ai_google_post_with_retry(
                    http_client,
                    f'https://generativelanguage.googleapis.com/v{api_version}/models/{model}:generateContent?'
                    f'key={gemini_api_key}',
                    job=job,
                    json=data,
                    headers={'Content-Type': 'application/json'},
                    timeout=timeout,
                )
            except httpx2.HTTPError as e:
                summary = (
                    f'## ERROR in summarizing changes using Google AI:\n'
                    f'HTTP client error: {e} when requesting data from {e.request.url.host}'
                )
                return summary, model_version

        if r.is_success:
            result = r.json()
            candidate = result['candidates'][0]
            finish_reason = candidate['finishReason']
            model_version = result['modelVersion']
            logger.info('Job %s: AI generation finished by %s using %s', job.index_number, finish_reason, model_version)
            logger.debug(
                'Job %s: Used %d tokens, %d of which for the prompt.',
                job.index_number,
                result['usageMetadata']['totalTokenCount'],
                result['usageMetadata']['totalTokenCount'],
            )
            if 'content' in candidate:
                if 'parts' in candidate['content']:
                    summary: str = candidate['content']['parts'][0]['text'].rstrip()
                else:
                    summary = (
                        f'## ERROR in summarizing changes using Google AI:\n'
                        f'Model did not return any candidate output:\n'
                        f'finishReason={finish_reason}'
                        f'{json.dumps(result["usageMetadata"], ensure_ascii=True, indent=2)}'
                    )
            else:
                summary = (
                    f'## ERROR in summarizing changes using Google AI:\n'
                    f'Model did not return any candidate output:\n'
                    f'{json.dumps(result, ensure_ascii=True, indent=2)}'
                )

        elif r.status_code == 400:
            summary = (
                f'## ERROR in summarizing changes using Google AI:\n'
                f'Received error from {r.url.host}: '
                f'{r.json().get("error", {}).get("message") or ""}'
            )
        else:
            summary = (
                f'## ERROR in summarizing changes using Google AI:\n'
                f'Received error {r.status_code} {r.reason_phrase} from '
                f'{r.url.host}'
            )
            if r.content:
                # summary += f': {r.json().get("error", {}).get("message") or ""}'
                summary += f': `{r.content}`'
            if r.status_code in (429, 503):
                # Make it clear whether the transient error persisted through the automatic retries or was never
                # retried (e.g. the response carried no parseable retry delay).
                retries = r.extensions.get('webchanges_retries', 0)
                total_wait = r.extensions.get('webchanges_total_wait', 0.0)
                requested_delay = r.extensions.get('webchanges_requested_delay')
                if retries:
                    summary += (
                        f'\n\nStill failing after {retries} automatic '
                        f'{"retry" if retries == 1 else "retries"} and '
                        f'{f"{total_wait:.1f}".removesuffix(".0")} seconds of waiting '
                        f'(limit {AI_GOOGLE_MAX_TOTAL_WAIT} seconds).'
                    )
                elif requested_delay is not None:
                    summary += (
                        '\n\nNot retried automatically as the requested delay of '
                        f'{f"{requested_delay:.1f}".removesuffix(".0")} seconds exceeded the '
                        f'{AI_GOOGLE_MAX_TOTAL_WAIT}-second limit.'
                    )
                else:
                    summary += '\n\nNot retried automatically as the response carried no usable retry delay.'

        return summary, model_version

    @classmethod
    def diff_differ(
        cls,
        directives: AiGoogleDirectives | dict[str, Any],
        job_index_number: int | None = None,
        differ_defaults: _ConfigDifferDefaults | None = None,
    ) -> tuple[str, dict[str, Any]]:
        """Resolve the ``diff`` sub-directive (or the deprecated ``unified`` one) into the differ following the summary.

        :param directives: The directives of this differ.
        :param job_index_number: The job index number.
        :param differ_defaults: The differ defaults from the configuration, applied to the differ following the summary.
        :returns: The kind of that differ and its directives.
        :raises SettingError: If the differ is unknown, cannot be used here, or is given unsupported sub-directives.
        """
        diff_spec = directives.get('diff')
        if 'unified' in directives:
            warnings.warn(
                f"Job {job_index_number}: Differ '{cls.__kind__}' sub-directive 'unified' is deprecated; replace "
                f"'unified: {{...}}' with 'diff: {{name: unified, ...}}'",
                DeprecationWarning,
                stacklevel=1,
            )
            if diff_spec is None:
                diff_spec = {'name': 'unified', **(directives['unified'] or {})}
        if isinstance(diff_spec, str):
            diff_spec = {'name': diff_spec}
        diff_kind, diff_directives = DifferBase.normalize_differ(diff_spec, job_index_number, differ_defaults)
        if diff_kind not in cls.DIFF_KINDS:
            raise SettingError(
                f"Job {job_index_number}: Differ '{cls.__kind__}' sub-directive 'diff' cannot be '{diff_kind}' "
                f'(supported: {", ".join(cls.DIFF_KINDS)}).'
            )
        return diff_kind, diff_directives

    @classmethod
    def normalize_directives(
        cls,
        directives: dict[str, Any],
        job_index_number: int | None = None,
        differ_defaults: _ConfigDifferDefaults | None = None,
    ) -> dict[str, Any]:
        """Resolve the differ following the summary, inclusive of its configuration defaults, into ``diff``.

        Left as is if neither the job nor the configuration defaults set anything for it, so that the report's footer
        listing the directives is not cluttered with the default.

        :param directives: The differ directives.
        :param job_index_number: The job index number.
        :param differ_defaults: The differ defaults from the configuration.
        :returns: The directives, with ``diff`` (if any) as a dict with the differ's ``name`` and replacing ``unified``.
        """
        if 'diff' not in directives and 'unified' not in directives and not (differ_defaults or {}).get('unified'):
            return directives
        diff_kind, diff_directives = cls.diff_differ(directives, job_index_number, differ_defaults)
        directives = {key: value for key, value in directives.items() if key != 'unified'}
        directives['diff'] = {'name': diff_kind, **diff_directives}
        return directives

    def differ(
        self,
        directives: AiGoogleDirectives,
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:  # ty:ignore[incompatible-method-override]
        """Generate the AI summary of the changes."""
        logger.info('Job %s: Running the %s differ from hooks.py', self.job.index_number, self.__kind__)
        # warnings.warn(
        #     f'Job {self.job.index_number}: Using differ {self.__kind__}, which is BETA, may have bugs, and may '
        #     f'change in the future. Please report any problems or suggestions at '
        #     f'https://github.com/mborsetti/webchanges/discussions.',
        #     RuntimeWarning,
        #     stacklevel=1,
        # )

        def get_ai_summary(prompt: str, system_instructions: str) -> tuple[str, str]:
            """Generate AI summary from unified diff, or an error message, plus the model version."""
            gemini_api_key = os.environ.get('GEMINI_API_KEY', '').rstrip()
            if len(gemini_api_key) != 39:
                logger.error(
                    'Job %s: Environment variable GEMINI_API_KEY not found or is of the incorrect length %s (%s)',
                    self.job.index_number,
                    len(gemini_api_key),
                    self.job.get_location(),
                )
                return (
                    (
                        f'## ERROR in summarizing changes using Google AI:\n'
                        f'Environment variable GEMINI_API_KEY not found or is of the incorrect length '
                        f'{len(gemini_api_key)}.\n'
                    ),
                    '',
                )

            if '{unified_diff' in prompt:  # matches unified_diff or unified_diff_new
                default_context_lines = 9999 if '{unified_diff}' in prompt else 0  # none if only unified_diff_new
                context_lines = directives.get('prompt_ud_context_lines', default_context_lines)
                unified_diff = '\n'.join(
                    difflib.unified_diff(
                        str(self.state.old_data).splitlines(),
                        str(self.state.new_data).splitlines(),
                        # '@',
                        # '@',
                        # self.make_timestamp(self.state.old_timestamp, tz),
                        # self.make_timestamp(self.state.new_timestamp, tz),
                        n=context_lines,
                    )
                )
                if not unified_diff:
                    # no changes
                    return '', ''
            else:
                unified_diff = ''

            if '{unified_diff_new}' in prompt:
                unified_diff_new_lines = [line[1:] for line in unified_diff.splitlines() if line.startswith('+')]
                unified_diff_new = '\n'.join(unified_diff_new_lines)
            else:
                unified_diff_new = ''

            # check if data is different (same data is sent during testing)
            if '{old_text}' in prompt and '{new_text}' in prompt and self.state.old_data == self.state.new_data:
                return '', ''

            model_prompt = prompt.format(
                unified_diff=unified_diff,
                unified_diff_new=unified_diff_new,
                old_text=self.state.old_data,
                new_text=self.state.new_data,
            )

            summary, model_version = self._send_to_model(
                self.job,
                system_instructions,
                model_prompt,
                directives=directives,
            )

            return summary, model_version

        default_system_instructions = ''
        # The prompts are joined from one line per item, which reads better than one long string literal
        # ruff: disable[FLY002]
        if directives.get('additions_only') or self.job.additions_only:
            default_prompt = '\n'.join(
                (
                    (
                        'You are an expert analyst AI, specializing in the meticulous summarization of change '
                        'documents. Your task is to summarize the provided unified diff in a clear and concise manner '
                        'with 100% fidelity. Restrict your analysis and summary *only* to the diff provided. Do not '
                        'introduce any external information or assumptions.'
                    ),
                    '',
                    (
                        'Format your summary using Markdown. Use headings, bullet points, and other Markdown elements '
                        'where appropriate to create a well-structured and easily readable summary.'
                    ),
                    '',
                    '{unified_diff_new}',
                )
            )
        else:
            default_prompt = '\n'.join(
                (
                    (
                        'You are an expert analyst AI, specializing in the meticulous comparison of documents. Your '
                        'task is to identify and summarize only the substantive differences between two versions of a '
                        'text. Your audience is already familiar with the original document and needs a concise '
                        'summary of the most significant changes in meaning or information.'
                    ),
                    '',
                    '**Instructions:**',
                    '',
                    (
                        '1.  **Analyze the Texts:** Carefully review the document provided in the `<old_version>` and '
                        '`</old_version>` tags and the one in the `<new_version>` and `</new_version>` tags.'
                    ),
                    '',
                    (
                        '2.  **Identify Substantive Changes:** Compare the two versions to identify all substantive '
                        'changes. A "substantive change" is defined as any modification that alters the core meaning, '
                        'intent, instructions, or factual information presented in the text. This includes, but is not '
                        'limited to:'
                    ),
                    '*   Additions of new concepts, data, or requirements.',
                    '*   Deletions of existing information, arguments, or clauses.',
                    '*   Alterations to definitions, conclusions, instructions, or key takeaways.',
                    '',
                    (
                        '3.  **Exclude Non-Substantive Changes:** You must disregard any changes that are purely '
                        'cosmetic, typographical, or structural and do not alter the substantive meaning of the '
                        'document. Explicitly ignore the following:'
                    ),
                    '*   Changes in page numbers, section/chapter numbering, or paragraph numbering.',
                    '*   Corrections of spelling, punctuation, or grammatical errors.',
                    '*   Modifications in formatting, layout, or font.',
                    '*   Rewording or rephrasing that does not change the underlying meaning or intent.',
                    '',
                    (
                        '4.  **Summarize Material Differences:** Create a summary of the identified substantive '
                        'changes with 100% fidelity. For each change, provide:'
                    ),
                    (
                        '*   A clear heading identifying the relevant section (e.g., "Section 4: User Guidelines" or '
                        '"Chapter on Methodology").'
                    ),
                    (
                        '*   A concise description of the modification, explaining whether it is an addition, '
                        'deletion, or alteration.'
                    ),
                    (
                        '*   A brief analysis of how the change impacts the overall message or instructions, if not '
                        'immediately obvious.'
                    ),
                    '',
                    '5.  **Output Format:**',
                    '*   Use Markdown for clear and structured presentation (e.g., headings and bullet points).',
                    '*   If no substantive changes are found, state this clearly.',
                    '*   If the changes consist only of additions, summarize the new content.',
                    '',
                    (
                        '6.  **Scope Limitation:** Base your analysis strictly on the provided text excerpts. Do not '
                        'infer or introduce any external context or information.'
                    ),
                    '',
                    '<old_version>',
                    '{old_text}',
                    '</old_version>',
                    '',
                    '<new_version>',
                    '{new_text}',
                    '</new_version>',
                )
            )
        # ruff: enable[FLY002]

        system_instructions = directives.get('system_instructions', default_system_instructions)
        prompt = directives.get('prompt', default_prompt).replace('\\n', '\n')
        # before calling the model, so that errors cost nothing; normally already resolved by normalize_directives()
        diff_kind, diff_directives = self.diff_differ(directives, self.job.index_number)
        summary, model_version = get_ai_summary(prompt, system_instructions)
        if not summary:
            self.state.verb = 'changed,no_report'
            return {'plain': '', 'markdown': '', 'html': ''}
        directives_for_str = {key: value for key, value in directives.items() if key != 'model'}
        if 'prompt' in directives_for_str:
            directives_for_str['prompt'] = '«custom»'
        directives_text = (
            (
                ' (differ directive(s): '
                + ', '.join(f'{key}={str(value).replace("\n", "\\n")}' for key, value in directives_for_str.items())
                + ')'
            )
            if directives_for_str
            else ''
        )
        footer = (
            f"Summary by Google Generative AI's model {model_version}{directives_text}."
            if model_version or directives_text
            else ''
        )
        # each differ returns at least the report kind requested, and can reuse what it generated for another kind
        diff_report: dict[ReportKind, str] = {}
        for rep_kind in ('plain', 'markdown', 'html'):
            if rep_kind not in diff_report:
                diff_report.update(
                    DifferBase.process(diff_kind, diff_directives, self.state, rep_kind, tz, diff_report)
                )
        return {
            'plain': (f'{summary}\n\n{diff_report["plain"]}' + (f'\n------------\n{footer}' if footer else '')),
            'markdown': (f'{summary}\n\n{diff_report["markdown"]}' + (f'\n* * *\n{footer}' if footer else '')),
            'html': '\n'.join(
                [
                    mark_to_html(summary, extras=self.job.markdown_extras, document=True)
                    .replace('<h2>', '<h3>')
                    .replace('</h2>', '</h3>'),
                    '<br>',
                    '<br>',
                    diff_report['html'],
                ]
                + (['-----<br>', f'<i><small>{footer}</small></i>'] if footer else [])
            ),
        }


class WdiffDiffer(DifferBase):
    """Generates a word-by-word diff."""

    __kind__ = 'wdiff'

    __supported_directives__: dict[str, str] = {
        'context_lines': 'the number of context lines (default: 3)',
        'range_info': 'include range information lines (default: true)',
        'color': 'colorize text output (default: true)',
    }

    # The data is compared first line by line, then word by word within each block of changed lines (as with git diff
    # --word-diff): this is fast (difflib.SequenceMatcher is quadratic in the worst case, and comparing all the words of
    # a document at once took seconds) and keeps a word from being matched with a common one on a distant line.
    # Whitespace separates words and is not compared (as in GNU wdiff and git), so a change of whitespace only (e.g. a
    # blank line added) is not a change: the differ then returns nothing, with the verb 'changed,no_report', as the
    # unified differ does. The steps are diff_lines(), which compares each block of changed lines with diff_words(),
    # render_lines(), keep_context_lines() and, for Markdown, markdown_diff_to_html().
    _CJK = '぀-ヿ㐀-䶿一-鿿豈-﫿'  # Han and kana, which are written without spaces
    # A word is a Han or kana character; a run of other word characters, including inner '.', ',', ':', '/', '-' and
    # apostrophes (e.g. 2.50, 1,000, e-mail, don't); or any other character that is not whitespace (e.g. punctuation).
    _WORD = rf"[{_CJK}]|(?:(?![{_CJK}])\w)+(?:['’.,:/-](?:(?![{_CJK}])\w)+)*|[^\w\s]"
    WORD_RE = re.compile(_WORD)
    # The data may come from a hostile website, so the time these regexes take must grow linearly with its length: no
    # part of a word may be searched for up to the end of the text again and again, from each place it could start at.
    # In Markdown, links and images, code spans and emphasis markers are words too: a change marker inside a link or
    # a code span would break it. As in CommonMark, brackets in a link's text and parentheses in its URL are balanced
    # (here one level deep, e.g. a linked image) or escaped with a backslash (as html2text does in URLs).
    _MARKDOWN_LINK = r'!?\[(?:[^\[\]\\\n]|\\.|\[[^\[\]\n]*\])*+\]\((?:[^()\\\n]|\\.|\([^()\n]*\))*+\)'
    MARKDOWN_WORD_RE = re.compile(rf'{_MARKDOWN_LINK}|`[^`\n]+`|\*\*|__|~~|{_WORD}')
    # In HTML, tags, comments and character references are words too. Each regex is paired with the one to use where no
    # comment is closed; see find_html().
    _HTML_COMMENT = r'<!--.*?-->'
    _HTML_TAG = r'<[^<>]+>'
    _HTML_WORD = rf'{_HTML_TAG}|&#?\w+;|{_WORD}'
    HTML_WORD_RES = (re.compile(rf'{_HTML_COMMENT}|{_HTML_WORD}', re.DOTALL), re.compile(_HTML_WORD))
    HTML_TAG_RES = (re.compile(rf'{_HTML_COMMENT}|{_HTML_TAG}', re.DOTALL), re.compile(_HTML_TAG))
    # The time difflib.SequenceMatcher takes grows with the product of the lengths of the two sequences compared: with
    # hostile data it is tens of seconds at this number of items each, and about an hour at ten times as many.
    MAX_ITEMS = 20_000

    @staticmethod
    def find_html(regexes: tuple[re.Pattern[str], re.Pattern[str]], text: str) -> Iterator[re.Match[str]]:
        """Find the words or tags of HTML text, in a time that is linear with its length.

        Looking for the end of a comment that is not closed takes going through the rest of the text, so the text after
        the last ``-->`` is searched without looking for comments.

        :param regexes: HTML_WORD_RES or HTML_TAG_RES.
        :param text: The text.
        :returns: The matches.
        """
        closed = text.rfind('-->') + 3 if '-->' in text else 0
        return itertools.chain(regexes[0].finditer(text, 0, closed), regexes[1].finditer(text, closed))

    def tokenize(self, text: str, mime_type: str) -> tuple[str, list[str], list[str]]:
        """Split text into words, as Markdown, HTML or plain text according to its media type.

        :param text: The text.
        :param mime_type: Its media type.
        :returns: The whitespace before the first word, the words, and the whitespace following each word.
        """
        if 'markdown' in mime_type:
            matches = self.MARKDOWN_WORD_RE.finditer(text)
        elif 'html' in mime_type:
            matches = self.find_html(self.HTML_WORD_RES, text)
        else:
            matches = self.WORD_RE.finditer(text)
        lead = text
        words: list[str] = []
        gaps: list[str] = []
        end = 0
        for match in matches:
            if words:
                gaps.append(text[end : match.start()])
            else:
                lead = text[: match.start()]
            words.append(match[0])
            end = match.end()
        if words:
            gaps.append(text[end:])
        return lead, words, gaps

    @staticmethod
    def join_words(words: list[str], gaps: list[str], start: int, stop: int) -> str:
        """Join words[start:stop] with the whitespace between them."""
        return ''.join(words[k] + (gaps[k] if k < stop - 1 else '') for k in range(start, stop))

    @classmethod
    def get_opcodes(cls, a: list[str], b: list[str]) -> Sequence[tuple[str, int, int, int, int]]:
        """Compare two lists of lines or words, in a time that is limited however long they are.

        Lists too long to compare (see MAX_ITEMS) are compared without the items they have in common at their start
        and end; if what remains is still too long, it is reported as replaced.

        :param a: The old lines or words.
        :param b: The new lines or words.
        :returns: The opcodes, as those of difflib.SequenceMatcher.
        """
        if len(a) * len(b) <= cls.MAX_ITEMS**2:
            return difflib.SequenceMatcher(a=a, b=b).get_opcodes()
        shortest = min(len(a), len(b))
        start = next((k for k in range(shortest) if a[k] != b[k]), shortest)
        end = next((k for k in range(shortest - start) if a[-1 - k] != b[-1 - k]), shortest - start)
        if not start and not end:
            logger.info('wdiff: Not comparing %s old and %s new items as they are too many', len(a), len(b))
            return [('replace', 0, len(a), 0, len(b))]
        a_end, b_end = len(a) - end, len(b) - end
        opcodes = [('equal', 0, start, 0, start)] if start else []
        opcodes.extend(
            (tag, i1 + start, i2 + start, j1 + start, j2 + start)
            for tag, i1, i2, j1, j2 in cls.get_opcodes(a[start:a_end], b[start:b_end])
        )
        if end:
            opcodes.append(('equal', a_end, len(a), b_end, len(b)))
        return opcodes

    def semantic_cleanup(
        self, opcodes: Sequence[tuple[str, int, int, int, int]], a: list[str], b: list[str], b_gaps: list[str]
    ) -> list[tuple[str, int, int, int, int]]:
        """Merge into the changes around them the runs of unchanged words that are no longer than either of them.

        As diff-match-patch's diff_cleanupSemantic (but counting words), so that a rewritten phrase is reported as
        one change rather than as a patchwork of changes around its common words (e.g. 'the', 'of'). Runs at the
        start or end of a line (e.g. the '|' ending a table row) are kept, so that a change does not span lines, and
        HTML markup is never merged, nor counted in the length of a change.

        :param opcodes: The opcodes comparing the words a and b; see get_opcodes().
        :param a: The old words.
        :param b: The new words.
        :param b_gaps: The whitespace following each new word.
        :returns: The opcodes.
        """
        is_html = 'html' in self.state.new_mime_type

        def running_count(words: list[str]) -> list[int]:
            """Count the words that are not tags before each index."""
            return list(
                itertools.accumulate((not (is_html and self.HTML_TAG_RES[0].fullmatch(w)) for w in words), initial=0)
            )

        a_count, b_count = running_count(a), running_count(b)

        def length(op: tuple[str, int, int, int, int]) -> int:
            return max(a_count[op[2]] - a_count[op[1]], b_count[op[4]] - b_count[op[3]])

        ops = list(opcodes)
        k = 1
        while k < len(ops) - 1:
            tag, i1, i2, j1, j2 = ops[k]
            before, after = ops[k - 1], ops[k + 1]
            if (
                tag == 'equal'
                and j1  # an equal run between two changes never starts the text
                and '\n' not in b_gaps[j1 - 1] + b_gaps[j2 - 1]
                and a_count[i2] - a_count[i1] == i2 - i1  # it has no tags
                and i2 - i1 <= min(length(before), length(after))
            ):
                ops[k - 1 : k + 2] = [('replace', before[1], after[2], before[3], after[4])]
                k = max(k - 1, 1)  # the merged change may now absorb the run before it
            else:
                k += 1
        return ops

    def diff_words(self, old: str, new: str) -> list[tuple[str, str]]:
        """Compare the words of two texts.

        :param old: The old text.
        :param new: The new text.
        :returns: The new text with the deleted words inserted, as segments (kind, text) where kind is '=' (unchanged
           words and whitespace), '-' (deleted words) or '+' (added words). The whitespace is the new text's, except
           the one before deleted words.
        """
        a_lead, a, a_gaps = self.tokenize(old, self.state.old_mime_type)
        b_lead, b, b_gaps = self.tokenize(new, self.state.new_mime_type)
        segments = [('=', b_lead if b or not a else a_lead)]
        pending = ''  # the whitespace following the last word of the new text, not yet added
        opcodes = self.semantic_cleanup(self.get_opcodes(a, b), a, b, b_gaps)
        for tag, i1, i2, j1, j2 in opcodes:
            if tag in {'delete', 'replace'}:
                segments.extend((('=', a_gaps[i1 - 1] if i1 else ''), ('-', self.join_words(a, a_gaps, i1, i2))))
            if tag in {'equal', 'insert', 'replace'}:
                segments.append(('=', pending or (' ' if tag == 'replace' else '')))  # '[-a-] {+b+}'
                segments.append(('=' if tag == 'equal' else '+', self.join_words(b, b_gaps, j1, j2)))
                pending = b_gaps[j2 - 1]
        segments.append(('=', pending if b else a_gaps[-1] if a else ''))
        return [segment for segment in segments if segment[1]]

    def diff_lines(self, old: str, new: str) -> list[tuple[str, str]]:
        """Compare two texts line by line, then word by word within each block of changed lines.

        :param old: The old text.
        :param new: The new text.
        :returns: The segments (kind, text) of the diff; see diff_words().
        """
        old_lines = old.splitlines(keepends=True)
        new_lines = new.splitlines(keepends=True)
        segments: list[tuple[str, str]] = []
        for tag, i1, i2, j1, j2 in self.get_opcodes(old_lines, new_lines):
            if tag == 'equal':
                segments.append(('=', ''.join(new_lines[j1:j2])))
            else:
                segments.extend(self.diff_words(''.join(old_lines[i1:i2]), ''.join(new_lines[j1:j2])))
        return segments

    def render_lines(
        self, segments: list[tuple[str, str]], text_markers: dict[str, tuple[str, str]], html_markers: dict[str, str]
    ) -> list[tuple[str, str, bool]]:
        """Render the segments of the diff as lines of text and HTML.

        Changed words are put between markers on each line they span, the whitespace around them staying outside.
        With HTML data, the HTML has the markup of the new data: deleted tags are dropped and added ones kept as they
        are, the markers going around text only (in the text, tags are marked as words). Data that is neither HTML nor
        Markdown is escaped in the HTML.

        :param segments: The segments (kind, text); see diff_words().
        :param text_markers: The text markers (start, end) of the '-' and '+' kinds.
        :param html_markers: The HTML opening tags of the '-' and '+' kinds (closed by </span>).
        :returns: For each line, its text, its HTML and whether it has changes.
        """
        mime_type = self.state.new_mime_type
        is_html = 'html' in mime_type
        escape = (lambda s: s) if is_html or 'markdown' in mime_type else html.escape

        def mark_text(kind: str, text: str) -> str:
            stripped = text.strip()
            return text.replace(stripped, f'{html_markers[kind]}{stripped}</span>', 1) if stripped else text

        def change_html(kind: str, words: str) -> str:
            if not is_html:
                return f'{html_markers[kind]}{escape(words)}</span>'
            parts = []
            end = 0
            for tag in self.find_html(self.HTML_TAG_RES, words):
                parts.append(mark_text(kind, words[end : tag.start()]))
                if kind == '+':  # the markup of the new data
                    parts.append(tag[0])
                end = tag.end()
            parts.append(mark_text(kind, words[end:]))
            return ''.join(parts)

        lines: list[list[tuple[str, str]]] = [[]]
        for kind, text in segments:
            for k, piece in enumerate(text.split('\n')):
                if k:
                    lines.append([])
                if piece:
                    lines[-1].append((kind, piece))
        if not lines[-1]:  # the text ended with a newline
            lines.pop()
        rendered = []
        for line in lines:
            texts, htmls, changed = [], [], False
            nothing_deleted = False  # a deletion of markup only, so no space is needed before what follows
            for kind, piece in line:
                stripped = piece.strip()
                if kind == '=' or not stripped:
                    texts.append(piece)
                    if not (nothing_deleted and not stripped):
                        htmls.append(escape(piece))
                    nothing_deleted = False
                    continue
                changed = True
                start = piece.index(stripped)
                before, after = piece[:start], piece[start + len(stripped) :]
                texts.append(f'{before}{text_markers[kind][0]}{stripped}{text_markers[kind][1]}{after}')
                change = change_html(kind, stripped)
                htmls.append(f'{before}{change}{after}')
                nothing_deleted = kind == '-' and not change.strip()
            rendered.append((''.join(texts), ''.join(htmls), changed))
        return rendered

    @classmethod
    def keep_context_lines(
        cls, lines: list[tuple[str, str, bool]], contextlines: int, range_info: bool
    ) -> tuple[str, str]:
        """Keep only the lines with changes and the context lines around them.

        :param lines: For each line of the diff, its text, its HTML and whether it has changes.
        :param contextlines: The number of context lines around each changed line.
        :param range_info: Whether to mark each range of lines skipped with an ``@@ first...last @@`` line. The numbers
           are those of the lines of the diff, i.e. of the new data with the deleted lines added.
        :returns: The text and HTML diffs.
        """
        lines_to_keep: set[int] = set()
        for i, (_, _, changed) in enumerate(lines):
            if changed:
                lines_to_keep.update(range(i - contextlines, i + contextlines + 1))
        diff_text = []
        diff_html = []

        def skipped(first: int, last: int) -> None:
            if range_info:
                diff_text.append(f'@@ {first}...{last} @@')
                diff_html.append(f'<span style="{cls.css_range_style}">@@ {first}...{last} @@</span>')

        skip_start = None  # the index of the first line of the range being skipped
        for i, (line_text, line_html, _) in enumerate(lines):
            if i in lines_to_keep:
                if skip_start is not None:
                    skipped(skip_start + 1, i)
                    skip_start = None
                diff_text.append(line_text)
                diff_html.append(line_html)
            elif skip_start is None:
                skip_start = i
        if skip_start is not None:
            skipped(skip_start + 1, len(lines))
        return '\n'.join(diff_text), '\n'.join(diff_html)

    def markdown_diff_to_html(self, lines: list[str], html_add: str, html_rem: str) -> str:
        """Convert the lines of the HTML diff of Markdown data to HTML, line by line.

        Unless the job's markdown_tables is false, the rows of Markdown tables are rendered as HTML tables (see
        markdown_table_cells()).

        :param lines: The lines: Markdown with the changes marked by spans starting with html_add and html_rem.
        :param html_add: The opening tag of the span marking an addition.
        :param html_rem: The opening tag of the span marking a deletion.
        :returns: The HTML, newline-separated (a table is on one line).
        """
        tables: dict[int, tuple[int, int | None]] = {}
        if self.job.markdown_tables is not False:
            markers_re = re.compile(f'{re.escape(html_add)}|{re.escape(html_rem)}|</span>')
            tables = {run[0]: run[1:] for run in markdown_table_runs([markers_re.sub('', line) for line in lines])}
        html_lines = []
        i = 0
        while i < len(lines):
            if i in tables:
                stop, separator = tables[i]
                html_lines.append(
                    markdown_table_html(
                        (
                            [
                                mark_to_html(cell, extras=self.job.markdown_extras)
                                for cell in self.markdown_table_cells(lines[j], html_add, html_rem)
                            ],
                            separator is not None and j < separator,
                            '',
                        )
                        for j in range(i, stop)
                        if j != separator
                    )
                )
                i = stop
            else:
                html_lines.append(mark_to_html(lines[i], self.job.markdown_padded_tables, self.job.markdown_extras))
                i += 1
        return '\n'.join(html_lines)

    @staticmethod
    def markdown_table_cells(line: str, html_add: str, html_rem: str) -> list[str]:
        """Split a row of a Markdown table marked up with change spans into its cells.

        A change can span cell boundaries (e.g. a whole row added), so a span open at a ``|`` is closed in its cell
        and reopened in the next one.

        :param line: The row, e.g. ``| a | <span …>b</span> |``.
        :param html_add: The opening tag of the span marking an addition.
        :param html_rem: The opening tag of the span marking a deletion.
        :returns: The cells' Markdown, stripped of whitespace and of empty change spans.
        """
        parts = re.split(rf'({re.escape(html_add)}|{re.escape(html_rem)}|</span>|(?<!\\)\|)', line)
        cells: list[list[str]] = [[]]
        open_span = ''
        for part in parts:
            if part in {html_add, html_rem}:
                open_span = part
            elif part == '</span>':
                open_span = ''
            elif part == '|':
                if open_span:
                    cells[-1].append('</span>')
                cells.append([open_span] if open_span else [])
                continue
            cells[-1].append(part)
        opening = f'{re.escape(html_add)}|{re.escape(html_rem)}'
        texts = []
        for cell in cells:
            text = re.sub(rf'({opening})\s+', r'\1', ''.join(cell))  # whitespace in a span's ends
            text = re.sub(r'\s+</span>', '</span>', text)
            texts.append(re.sub(rf'(?:{opening})</span>', '', text).strip())  # empty spans
        plain = re.sub(rf'{re.escape(html_add)}|{re.escape(html_rem)}|</span>', '', line).strip()
        if plain.startswith('|') and texts and not texts[0]:  # the cell before the row's leading '|'
            texts.pop(0)
        if plain.endswith('|') and not plain.endswith('\\|') and texts and not texts[-1]:
            texts.pop()
        return texts

    def differ(
        self,
        directives: dict[str, Any],
        report_kind: ReportKind,
        _unfiltered_diff: dict[ReportKind, str] | None = None,
        tz: tzinfo | None = None,
    ) -> dict[ReportKind, str]:
        """Generate the word-by-word diff."""
        if not isinstance(self.state.old_data, str):
            raise ValueError("The differ 'wdiff' accepts strings only as input")
        if not isinstance(self.state.new_data, str):
            raise ValueError

        if directives.get('color', True):
            text_markers = {'-': ('\033[91m', '\033[0m'), '+': ('\033[92m', '\033[0m')}
        else:
            text_markers = {'-': ('[-', '-]'), '+': ('{+', '+}')}
        html_rem = f'<span style="{self.css_deltd_style}">'
        html_add = f'<span style="{self.css_added_style}">'

        lines = self.render_lines(
            self.diff_lines(self.state.old_data, self.state.new_data), text_markers, {'-': html_rem, '+': html_add}
        )
        if not any(changed for _, _, changed in lines):  # only whitespace changed
            self.state.verb = 'changed,no_report'
            return {'plain': '', 'markdown': '', 'html': ''}

        head_text = '\n'.join(
            [
                f'\033[91m--- @ {self.make_timestamp(self.state.old_timestamp, tz)}\033[0m',
                f'\033[92m+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}\033[0m',
                '',
            ]
        )
        head_html = '<br>\n'.join(
            [
                (
                    '<span style="font-family:monospace;">'
                    f'<span style="color:darkred;">--- @ {self.make_timestamp(self.state.old_timestamp, tz)}</span>'
                ),
                (
                    f'<span style="color:darkgreen;">+++ @ {self.make_timestamp(self.state.new_timestamp, tz)}</span>'
                    f'</span>'
                ),
                '',
            ]
        )

        contextlines = directives.get('context_lines', self.job.contextlines)
        if contextlines is None:
            contextlines = 3
        diff_text, diff_html = self.keep_context_lines(lines, contextlines, directives.get('range_info', True))

        if self.state.is_markdown():
            # Line by line, as the unified differ does: in Markdown from the html2text filter (single_line_break) each
            # line is a block of its own, and mark_to_html() handles list items, indentation, '* * *' and headings
            # only at the start of the text it is given
            diff_html = self.markdown_diff_to_html(diff_html.splitlines(), html_add, html_rem)

        if self.job.monospace:
            diff_html = f'<span style="font-family:monospace;white-space:pre-wrap">{diff_html}</span>'
        else:
            diff_html = diff_html.replace('\n', '<br>\n').replace('</table><br>\n', '</table>\n')  # tables are blocks

        return {
            'plain': head_text + diff_text,
            'markdown': head_text + diff_text,
            'html': head_html + diff_html,
        }
