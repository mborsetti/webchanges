"""YAML file storage (config and jobs)."""

# The code below is subject to the license contained in the LICENSE.md file, which is part of the source code.

from __future__ import annotations

__lazy_modules__ = [
    'collections',
    'copy',
    'datetime',
    'inspect',
    'io',
    'types',
    'warnings',
    'yaml',
    'yaml.constructor',
    'yaml.scanner',
]

import copy
import inspect
import io
import logging
import sys
import warnings
from collections import defaultdict
from datetime import UTC, datetime
from types import NoneType
from typing import TYPE_CHECKING, Any, TextIO, cast

import yaml
import yaml.constructor
import yaml.scanner

from webchanges import __docs_url__, __project_name__, __version__
from webchanges._httpx import Headers
from webchanges.jobs import JobBase
from webchanges.jobs._base import cookies_from_dict, headers_from_dict
from webchanges.reporters import ReporterBase, reporter_configs
from webchanges.storage._base import BaseYamlFileStorage, JobsBaseFileStorage
from webchanges.storage._config import DEFAULT_CONFIG, _Config, validate_config

try:
    from typeguard import TypeCheckError  # ty:ignore[import-not-found]
except ImportError:
    from webchanges._vendored.typeguard import TypeCheckError


if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

logger = logging.getLogger(__name__)

# The legacy (urlwatch) 'job_defaults' keys, which read like job directives, mapped to the job-kind names that replace
# them.
LEGACY_JOB_DEFAULTS_KEYS = {
    'all': 'all_jobs',
    'url': 'url_jobs',
    'browser': 'browser_jobs',
    'command': 'command_jobs',
    'shell': 'command_jobs',
}

# The urlwatch reporters that webchanges replaced, mapped to their replacement. They still run, with the defaults of
# YamlConfigStorage.legacy_reporter_defaults(): 'slack' and 'mattermost' as a 'webhook' (the latter with Markdown),
# and 'shell' piping the report to its command like urlwatch does.
LEGACY_REPORTERS = {
    'slack': 'webhook',
    'mattermost': "webhook (with 'markdown: true')",
    'shell': 'run_command',
}


class YamlConfigStorage(BaseYamlFileStorage):
    """Class for configuration file (is a YAML textual file)."""

    # Empty until load() or write_default_config() populates it; pre-load readers guard with .get().
    config: _Config = cast('_Config', {})

    @staticmethod
    def dict_deep_difference(d1: _Config, d2: _Config, ignore_underline_keys: bool = False) -> dict[str, Any]:
        """Recursively find elements in the first dict that are not in the second.

        :param d1: The first dict.
        :param d2: The second dict.
        :param ignore_underline_keys: If true, keys starting with _ are ignored (treated as remarks)
        :return: A dict with all the elements on the first dict that are not in the second.
        """

        def _sub_dict_deep_difference(d1_: dict[str, Any], d2_: dict[str, Any]) -> dict[str, Any]:
            """Recursive sub-function to find elements in the first dict that are not in the second.

            :param d1_: The first dict.
            :param d2_: The second dict.
            :return: A dict with elements on the first dict that are not in the second.
            """
            for key, value in d1_.copy().items():
                if ignore_underline_keys and key.startswith('_'):
                    d1_.pop(key, None)
                elif isinstance(value, dict) and isinstance(d2_.get(key), dict):
                    _sub_dict_deep_difference(value, d2_[key])
                    if not len(value):
                        d1_.pop(key)
                elif key in d2_:
                    d1_.pop(key)
            return d1_

        # The helper works on plain dicts (the result is a partial diff, not a valid _Config); the deepcopy makes
        # popping required TypedDict keys safe.
        d1_copy = cast('dict[str, Any]', copy.deepcopy(d1))
        return _sub_dict_deep_difference(d1_copy, cast('dict[str, Any]', d2))

    @staticmethod
    def dict_deep_merge(source: _Config, destination: _Config) -> _Config:
        """Recursively deep merges source dict into destination dict.

        :param source: The first dict.
        :param destination: The second dict.
        :return: The deep merged dict.
        """
        # https://stackoverflow.com/a/20666342

        def _sub_dict_deep_merge(source_: dict[str, Any], destination_: dict[str, Any]) -> dict[str, Any]:
            """Recursive sub-function to merges source_ dict into destination_ dict.

            :param source_: The first dict.
            :param destination_: The second dict.
            :return: The merged dict.
            """
            for key, value in source_.items():
                if isinstance(value, dict):
                    # get node or create one
                    node = destination_.setdefault(key, {})
                    _sub_dict_deep_merge(value, node)
                else:
                    destination_[key] = value

            return destination_

        # The helper works on plain dicts (source may be a partial diff, not a valid _Config); the deepcopy makes
        # writing arbitrary TypedDict keys safe.
        destination_copy = cast('dict[str, Any]', copy.deepcopy(destination))
        return cast('_Config', _sub_dict_deep_merge(cast('dict[str, Any]', source), destination_copy))

    @staticmethod
    def legacy_reporter_defaults(name: str) -> dict[str, Any]:
        """Returns the default sub-directives of one of the LEGACY_REPORTERS.

        :param name: The name of the reporter.
        :returns: Its default sub-directives.
        """
        if name == 'shell':
            return {'enabled': False, 'command': '', 'ignore_stdout': True, 'ignore_stderr': False}
        defaults = cast('dict[str, Any]', copy.deepcopy(DEFAULT_CONFIG['report']['webhook']))
        if name == 'mattermost':
            defaults['markdown'] = True
        return defaults

    def replace_legacy_directives(self, config: _Config) -> None:
        """Replace the directives of the reports and reporters that have another name, or no effect, in webchanges.

        The configuration file that urlwatch creates has all of its directives, each with its default value, so these
        are found even in the files of those who don't use them.

        :param config: The configuration, modified in place.
        """
        report = cast('dict[str, Any]', config.get('report') or {})
        for email_config in reporter_configs(report, 'email'):
            smtp_config = email_config.get('smtp', {})
            if 'utf-8' in smtp_config:
                smtp_config['utf_8'] = smtp_config.pop('utf-8')
        for gotify_config in reporter_configs(report, 'gotify'):
            if isinstance(gotify_config, dict) and 'title' in gotify_config:
                title = gotify_config.pop('title')
                if title is not None:  # null is urlwatch's default, for no title
                    gotify_config.setdefault('subject', title)
        for telegram_config in reporter_configs(report, 'telegram'):
            if isinstance(telegram_config, dict) and telegram_config.pop('monospace', False):
                logger.warning(
                    "Directive 'monospace' of reporter 'telegram' in the configuration file %s (from urlwatch) has no "
                    'effect, as reports are sent in Markdown',
                    self.filename,
                )
        html_config = report.get('html')
        if isinstance(html_config, dict) and html_config.get('diff') == 'unified-unescaped':
            logger.info("Using 'diff: unified-unescaped' of report 'html' (from urlwatch) as 'unified'")
            html_config['diff'] = 'unified'

    def fill_legacy_reporters(self, config: _Config) -> None:
        """Fill in the defaults of the urlwatch reporters (LEGACY_REPORTERS) found; warn about those enabled.

        They are not in DEFAULT_CONFIG, so that they are not written into new configuration files.

        :param config: The configuration; the reporters' configurations are replaced in place.
        """
        report = cast('dict[str, Any]', config.get('report', {}))
        for name, replacement in LEGACY_REPORTERS.items():
            if name not in report:
                continue
            defaults = self.legacy_reporter_defaults(name)
            cfgs = report[name]
            filled = [
                self.dict_deep_merge(cast('_Config', cfg or {}), cast('_Config', defaults))
                for cfg in (cfgs if isinstance(cfgs, list) else [cfgs])
            ]
            report[name] = filled if isinstance(cfgs, list) else filled[0]
            if any(cast('dict[str, Any]', cfg).get('enabled') for cfg in filled):
                logger.warning(
                    "Reporter '%s' of the configuration file %s is deprecated (it comes from urlwatch); replace it "
                    "with '%s'",
                    name,
                    self.filename,
                    replacement,
                )

    def normalize_reporter_lists(self, config: _Config) -> None:
        """Fill in the default sub-directives of each configuration of a reporter configured as a list.

        A single configuration gets its defaults from the deep merge with DEFAULT_CONFIG done in :py:func:`load`, which
        cannot reach inside a list.

        :param config: The configuration; the reporters configured with a list are replaced in place.
        :raises ValueError: If an entry of a reporter's list of configurations is not a set of directives.
        """
        # Plain-dict views: the values written are lists, which the _ConfigReport TypedDict allows but whose keys are
        # not statically known here.
        report = cast('dict[str, Any]', config.get('report', {}))
        default_report = cast('dict[str, Any]', DEFAULT_CONFIG['report'])
        for name, cfgs in report.items():
            if not isinstance(cfgs, list):
                continue
            defaults = default_report.get(name, {})
            normalized = []
            for i, cfg in enumerate(cfgs):
                if not isinstance(cfg, dict):
                    raise ValueError(
                        f"Reporter '{name}' is configured with a list, but entry {i + 1} of that list is a "
                        f'{type(cfg).__name__} instead of a set of directives, in the configuration file '
                        f'{self.filename}.'
                    )
                normalized.append(self.dict_deep_merge(cast('_Config', cfg), cast('_Config', defaults)))
            report[name] = normalized
            logger.info('Reporter %s is configured %d times', name, len(normalized))

    def check_for_unrecognized_keys(self, config: _Config) -> None:
        """Raise ValueError if config has keys not in DEFAULT_CONFIG (e.g. typos); clean up deprecated keys.

        :param config: The configuration.
        :raises ValueError: If the configuration has keys not in DEFAULT_CONFIG (bad keys, e.g. typos)
        """
        # Scratch copy of the config, mutated off-schema (None placeholders, hook kinds popped) to diff against
        # DEFAULT_CONFIG, so typed as a plain dict.
        config_for_extras = cast('dict[str, Any]', copy.deepcopy(config))
        if 'job_defaults' in config_for_extras:
            # Create missing 'job_defaults' keys from DEFAULT_CONFIG
            for key in DEFAULT_CONFIG['job_defaults']:
                if 'job_defaults' not in config_for_extras:
                    config_for_extras['job_defaults'] = {}
                config_for_extras['job_defaults'][key] = None
            for key in DEFAULT_CONFIG['differ_defaults']:
                if 'differ_defaults' not in config_for_extras:
                    config_for_extras['differ_defaults'] = {}
                config_for_extras['differ_defaults'][key] = None
        if 'hooks' in sys.modules:
            # Remove extra keys in config used in hooks (they are not in DEFAULT_CONFIG)
            for _, obj in inspect.getmembers(
                sys.modules['hooks'], lambda x: inspect.isclass(x) and x.__module__ == 'hooks'
            ):
                if issubclass(obj, JobBase):
                    if (
                        obj.__kind__ not in DEFAULT_CONFIG['job_defaults']
                        or obj.__kind__ not in DEFAULT_CONFIG['job_defaults']
                    ):
                        config_for_extras['job_defaults'].pop(obj.__kind__, None)
                elif issubclass(obj, ReporterBase) and obj.__kind__ not in DEFAULT_CONFIG['report']:
                    config_for_extras['report'].pop(obj.__kind__, None)
        for name in LEGACY_REPORTERS:
            # Not in DEFAULT_CONFIG (see fill_legacy_reporters), so not diffed against it.
            config_for_extras.get('report', {}).pop(name, None)
        for name, reporter_config in config_for_extras.get('report', {}).items():
            if isinstance(reporter_config, list):
                # A reporter configured multiple times: collapse its configurations into one so that an unrecognized
                # directive in any of them is still caught by the diff against DEFAULT_CONFIG below.
                reporter_config = {k: v for cfg in reporter_config if isinstance(cfg, dict) for k, v in cfg.items()}
                config_for_extras['report'][name] = reporter_config
            if isinstance(reporter_config, dict):
                # 'tags' is accepted by every reporter but, having no default, is not in DEFAULT_CONFIG.
                reporter_config.pop('tags', None)
        extras = self.dict_deep_difference(
            cast('_Config', config_for_extras), DEFAULT_CONFIG, ignore_underline_keys=True
        )
        if not extras.get('report'):
            extras.pop('report', None)
        if extras:
            warnings.warn(
                f'Found unrecognized directive(s) in the configuration file {self.filename}:\n'
                f'{yaml.safe_dump(extras)}Check for typos or the hooks.py file (if any); documentation is at '
                f'{__docs_url__}\n',
                RuntimeWarning,
                stacklevel=1,
            )

    @staticmethod
    def replace_none_keys(config: _Config) -> None:
        """Fixes None keys in loaded config that should be empty dicts instead."""
        if 'job_defaults' not in config:
            # deepcopy so that later mutations of the loaded config cannot corrupt the shared DEFAULT_CONFIG
            config['job_defaults'] = copy.deepcopy(DEFAULT_CONFIG['job_defaults'])
        else:
            # The legacy keys are not in the _ConfigJobDefaults TypedDict, so rename them on a plain-dict view
            job_defaults = cast('dict[str, Any]', config['job_defaults'])
            for legacy_key, key in LEGACY_JOB_DEFAULTS_KEYS.items():
                if legacy_key in job_defaults:
                    if key in job_defaults:
                        raise ValueError(
                            f"Found both '{legacy_key}' and '{key}' in job_defaults in config, a duplicate. Please "
                            f"rename '{legacy_key}' to '{key}', merging the two."
                        )
                    logger.info("Using legacy key '%s' in job_defaults in config as '%s'", legacy_key, key)
                    job_defaults[key] = job_defaults.pop(legacy_key)
            for key in ('all_jobs', 'url_jobs', 'browser_jobs', 'command_jobs'):
                if key not in config['job_defaults'] or config['job_defaults'][key] is None:
                    config['job_defaults'][key] = {}

    def load(self, *args: Any) -> None:
        """Load configuration file from self.filename into self.config, adding missing keys from DEFAULT_CONFIG.

        :param args: None used.
        """
        logger.debug('Loading configuration from %s', self.filename)
        config: _Config | None = self.parse(self.filename)

        if config:
            self.replace_none_keys(config)

            self.replace_legacy_directives(config)
            self.fill_legacy_reporters(config)
            self.normalize_reporter_lists(config)
            self.check_for_unrecognized_keys(config)

            # If config is missing keys in DEFAULT_CONFIG, log the missing keys and deep merge DEFAULT_CONFIG
            missing = self.dict_deep_difference(DEFAULT_CONFIG, config, ignore_underline_keys=True)
            if missing:
                logger.info(
                    'The configuration file %s is missing directive(s); using default value for those. '
                    'Run with -vv or -vvv for more detalis.',
                    self.filename,
                )
                logger.debug(
                    'The following default values are being used:\n'
                    '%s'
                    'See documentation at %sen/stable/configuration.html',
                    yaml.safe_dump(missing),
                    __docs_url__,
                )
                config = self.dict_deep_merge(config or {}, DEFAULT_CONFIG)

            # check for correct type
            try:
                config_no_remarks = self.remove_remark_keys(config)
                validate_config(config_no_remarks)
            except TypeCheckError as exc:
                raise ValueError(f'Found invalid data in configuration file {self.filename} entry:\n{exc}') from None

            # format headers and cookies (a null one is kept as removed, so that it stops the less specific defaults
            # from supplying it)
            for job_defaults_type in ('all_jobs', 'url_jobs', 'browser_jobs'):
                if 'headers' in config['job_defaults'][job_defaults_type]:
                    config['job_defaults'][job_defaults_type]['headers'] = headers_from_dict(
                        config['job_defaults'][job_defaults_type]['headers']
                    )
                if 'cookies' in config['job_defaults'][job_defaults_type]:
                    config['job_defaults'][job_defaults_type]['cookies'] = cookies_from_dict(
                        config['job_defaults'][job_defaults_type]['cookies']
                    )

            # check the job directives of job_defaults (cookies being now strings), so that the jobs, checked when
            # loaded, need no checking once with_defaults() has applied the defaults to them
            try:
                JobBase.validate_job_defaults(cast('dict[str, Any]', config['job_defaults']))
            except ValueError as exc:
                raise ValueError(f'{exc}\n(in configuration file {self.filename})') from None
            logger.info('Loaded configuration from %s', self.filename)

        else:
            logger.warning('No directives found in the configuration file %s; using default directives.', self.filename)
            # deepcopy so that later mutations of the loaded config cannot corrupt the shared DEFAULT_CONFIG
            config = copy.deepcopy(DEFAULT_CONFIG)

        self.config = config

    def save(self, *args: Any, **kwargs: Any) -> None:
        """Save self.config into self.filename using YAML.

        :param args: None used.
        :param kwargs: None used.
        """
        with self.filename.open('w') as fp:
            fp.write(
                f'# {__project_name__} configuration file. See {__docs_url__}en/stable/configuration.html\n'
                f'# Originally written on {datetime.now(UTC).replace(microsecond=0).isoformat()}Z by version'
                f' {__version__}.\n'
                f'\n'
                f'# yaml-language-server: $schema=config.schema.json\n'
            )
            yaml.safe_dump(self.config, fp, width=120, allow_unicode=True, sort_keys=False)

    @classmethod
    def write_default_config(cls, filename: Path) -> None:
        """Write default configuration to file.

        :param filename: The filename.
        """
        config_storage = cls(filename)
        # deepcopy so that later mutations through the instance cannot corrupt the shared DEFAULT_CONFIG
        config_storage.config = copy.deepcopy(DEFAULT_CONFIG)
        config_storage.save()


class YamlJobsStorage(BaseYamlFileStorage, JobsBaseFileStorage):
    """Class for jobs file (is a YAML textual file)."""

    @classmethod
    def _parse(cls, fp: TextIO, filenames: list[Path]) -> list[JobBase]:
        """Parse the contents of a jobs YAML file.

        :param fp: The text stream to parse.
        :return: A list of JobBase objects.
        :raise yaml.YAMLError: If a YAML error is found in the file.
        :raise ValueError: If a duplicate URL/command is found in the list.
        """

        def job_files_for_error() -> list[str]:
            """:return: A list of line containing the names of the job files."""
            if len(filenames) > 1:
                jobs_files = ['in the concatenation of the jobs files:'] + [f'• {file},' for file in filenames]
            elif len(filenames) == 1:
                jobs_files = [f'in jobs file {filenames[0]}.']
            else:
                jobs_files = []
            return jobs_files

        jobs = []
        jobs_by_guid = defaultdict(list)
        try:
            for i, job_data in enumerate(job for job in yaml.safe_load_all(fp) if job):
                if not isinstance(job_data, dict):
                    raise ValueError(
                        '\n   '.join(
                            (
                                (
                                    f'Found invalid job data in entry {i + 1} (consisting of the '
                                    f'{type(job_data).__name__} {job_data})'
                                ),
                                *job_files_for_error(),
                            )
                        )
                    )
                job_data['index_number'] = i + 1
                job = JobBase.unserialize(job_data, filenames)
                # TODO: Implement 100% validation and remove it from jobs.py
                # TODO: Try using pydantic to do this.
                if not isinstance(job.data, (NoneType, str, dict, list)):
                    raise ValueError(
                        '\n   '.join(
                            (
                                (
                                    f"The 'data' key needs to contain a string, a dictionary or a list; found a "
                                    f'{type(job.data).__name__}'
                                ),
                                f'in {job.get_indexed_location()}',
                                *job_files_for_error(),
                            )
                        )
                    )
                if not isinstance(job.filters, (NoneType, list)):
                    if isinstance(job.filters, str):  # Backwards compatibility
                        warnings.warn(
                            '\n   '.join(
                                (
                                    f"The 'filters' key should contain a list; found a {type(job.filters).__name__}",
                                    f'in {job.get_indexed_location()}',
                                    *job_files_for_error(),
                                )
                            ),
                            RuntimeWarning,
                            stacklevel=1,
                        )
                        job.filters = [job.filters]
                    else:
                        raise ValueError(
                            '\n   '.join(
                                (
                                    f"The 'filters' key needs to contain a list; found a {type(job.filters).__name__} ",
                                    f'in {job.get_indexed_location()}',
                                    *job_files_for_error(),
                                )
                            )
                        )
                if not isinstance(job.headers, (NoneType, dict, Headers)):
                    raise ValueError(
                        '\n   '.join(
                            (
                                (
                                    f"The 'headers' key needs to contain a dictionary; found a "
                                    f'{type(job.headers).__name__}'
                                ),
                                f'in {job.get_indexed_location()})',
                                *job_files_for_error(),
                            )
                        )
                    )
                if not isinstance(job.cookies, (NoneType, dict)):
                    raise ValueError(
                        '\n   '.join(
                            (
                                (
                                    f"The 'cookies' key needs to contain a dictionary; found a "
                                    f'{type(job.headers).__name__}'
                                ),
                                f'in {job.get_indexed_location()})',
                                *job_files_for_error(),
                            )
                        )
                    )
                if not isinstance(job.switches, (NoneType, str, list)):
                    raise ValueError(
                        '\n   '.join(
                            (
                                (
                                    f"The 'switches' key needs to contain a string or a list; found a "
                                    f'{type(job.switches).__name__}'
                                ),
                                f'in {job.get_indexed_location()}',
                                *job_files_for_error(),
                            )
                        )
                    )
                # We add GUID here to speed things up and to allow hooks to programmatically change job.url and/or
                # job.user_visible_url
                jobs.append(job)
                jobs_by_guid[job.guid].append(job)
        except yaml.scanner.ScannerError as e:
            raise ValueError(
                '\n   '.join(
                    (
                        (
                            f'YAML parser {e.args[2].replace("here", "")} in line {e.args[3].line + 1}, column'
                            f' {e.args[3].column + 1}'
                        ),
                        *job_files_for_error(),
                    )
                )
            ) from None
        except yaml.constructor.ConstructorError as e:
            location = (
                f' in line {e.problem_mark.line + 1}, column {e.problem_mark.column + 1}' if e.problem_mark else ''
            )
            raise ValueError(
                '\n   '.join(
                    (
                        f'YAML error: {e.problem}{location}',
                        *job_files_for_error(),
                    )
                )
            ) from None

        conflicting_jobs = [guid_jobs[0].get_location() for _, guid_jobs in jobs_by_guid.items() if len(guid_jobs) != 1]
        if conflicting_jobs:
            raise ValueError(
                '\n   '.join(
                    ['Each job must have a unique URL/command (for URLs, append #1, #2, etc. to make them unique):']
                    + [f'• {job}' for job in conflicting_jobs]
                    + ['']
                    + job_files_for_error()
                )
            ) from None

        return jobs

    @classmethod
    def parse(cls, filename: Path) -> list[JobBase]:
        """Parse the contents of a jobs YAML file and return a list of jobs.

        :param filename: The filename Path.
        :return: A list of JobBase objects.
        """
        if filename is not None and filename.is_file():
            with filename.open() as fp:
                return cls._parse(fp, [filename])
        return []

    def load(self, *args: Any) -> list[JobBase]:
        """Parse the contents of the jobs YAML file(s) and return a list of jobs.

        :return: A list of JobBase objects.
        """
        if len(self.filename) == 1:
            with self.filename[0].open() as f:
                return self._parse(f, self.filename)
        else:
            fp = io.StringIO('\n---\n'.join(f.read_text(encoding='utf-8-sig') for f in self.filename if f.is_file()))
            return self._parse(fp, self.filename)

    def save(self, jobs: Iterable[JobBase]) -> None:
        """Save jobs to the job YAML file.

        :param jobs: An iterable of JobBase objects to be written.
        """
        print(f'Saving updated list to {self.filename[0]}.')

        with self.filename[0].open('w') as fp:
            for i, job in enumerate(jobs):
                if i:
                    fp.write('---\n')
                fp.write('# yaml-language-server: $schema=jobs.schema.json\n')
                yaml.safe_dump(job.serialize(), fp, width=120, allow_unicode=True, sort_keys=False)
