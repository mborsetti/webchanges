"""Test storage.

To test Redis, set an environment variable REDIS_URI with the URI to the Redis server.  E.g.:
$ export REDIS_URI=redis://localhost:6379
or if using https://cloud.redis.io/#/databases
$ export REDIS_URI=redis://default:password@redis-1234.c123.us-west1-1.gce.redns.redis-cloud.com:12345
"""

from __future__ import annotations

import atexit
import copy
import importlib.util
import logging
import os
import re
import shutil
import sys
import tempfile
import time
import warnings
from abc import ABC
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
import yaml

from tests.conftest import prepare_storage_test
from webchanges import __docs_url__
from webchanges.handler import JobState, Snapshot
from webchanges.jobs import BrowserJob, JobBase, UrlJob
from webchanges.storage import (
    DEFAULT_CONFIG,
    BaseTextualFileStorage,
    SsdbDirStorage,
    SsdbRedisStorage,
    SsdbSQLite3Storage,
    SsdbStorage,
    YamlConfigStorage,
    YamlJobsStorage,
)
from webchanges.util import import_module_from_source

minidb_is_installed = importlib.util.find_spec('minidb') is not None
minidb_required = pytest.mark.skipif(not minidb_is_installed, reason="requires 'minidb' package to be installed")

# A real on-disk dir is needed at import time because ``DATABASE_ENGINES`` (used by ``@pytest.mark.parametrize``)
# constructs ``SsdbDirStorage`` against a path. ``atexit`` cleans it up at session end so it doesn't leak.
_storage_tmp = Path(tempfile.mkdtemp(prefix='wc-storage-tests-'))
atexit.register(shutil.rmtree, str(_storage_tmp), True)
tmp_path = _storage_tmp  # back-compat alias for ``test_migrate_urlwatch_legacy_db`` below

here = Path(__file__).parent
data_path = here.joinpath('data')
config_file = data_path.joinpath('config.yaml')


DATABASE_ENGINES: tuple[SsdbStorage, ...] = (
    SsdbDirStorage(_storage_tmp),
    SsdbSQLite3Storage(':memory:'),  # ty:ignore[invalid-argument-type]
)

if os.getenv('REDIS_URI') and importlib.util.find_spec('redis') is not None:
    DATABASE_ENGINES += (SsdbRedisStorage(os.getenv('REDIS_URI', '')),)

if importlib.util.find_spec('minidb') is not None:
    from webchanges.storage_minidb import SsdbMiniDBStorage

    DATABASE_ENGINES += (SsdbMiniDBStorage(':memory:'),)
else:
    SsdbMiniDBStorage = type(None)


def test_all_database_engines() -> None:
    if not os.getenv('REDIS_URI') or importlib.util.find_spec('redis') is None:
        pytest.mark.skip(
            'Cannot test the SsdbRedisStorage class. The REDIS_URI environment variable is not set or '
            "the 'redis' package is not installed"
        )
    if importlib.util.find_spec('minidb') is None:
        pytest.mark.skip("Cannot test the SsdbMiniDBStorage class. The 'minidb' package is not installed")


def test_check_for_unrecognized_keys() -> None:
    """Test if config has keys not in DEFAULT_CONFIG (i.e. typos)."""
    config_storage = YamlConfigStorage(config_file)
    config = config_storage.parse(config_file)
    config['this_is_a_typo'] = True
    with pytest.warns(RuntimeWarning) as pytest_wrapped_e:
        config_storage.check_for_unrecognized_keys(config)
    if isinstance(pytest_wrapped_e.list[0].message, Warning):
        message = pytest_wrapped_e.list[0].message.args[0]
    else:
        message = pytest_wrapped_e.list[0].message
    assert message == (
        f'Found unrecognized directive(s) in the configuration file {config_file}:\n'
        f'this_is_a_typo: true\nCheck for typos or the hooks.py file (if any); documentation is at {__docs_url__}\n'
    )


def test_check_for_unrecognized_keys_hooks() -> None:
    """Test config with keys that are in hooks."""
    config_storage = YamlConfigStorage(config_file)
    config = config_storage.parse(config_file)
    config['report']['made_up_key'] = True
    with pytest.warns(RuntimeWarning) as pytest_wrapped_e:
        config_storage.check_for_unrecognized_keys(config)
    if isinstance(pytest_wrapped_e.list[0].message, Warning):
        message = pytest_wrapped_e.list[0].message.args[0]
    else:
        message = pytest_wrapped_e.list[0].message
    assert message == (
        f'Found unrecognized directive(s) in the configuration file {config_file}:\nreport:\n  made_up_key: true\n'
        f'Check for typos or the hooks.py file (if any); documentation is at {__docs_url__}\n'
    )
    import_module_from_source('hooks', data_path.joinpath('hooks_example.py'))
    config['report']['custom_file'] = {'enabled': False}  # reporter kind defined in hooks_example.py
    with pytest.warns(RuntimeWarning) as hooks_warning:
        config_storage.check_for_unrecognized_keys(config)
    # 'made_up_key' is still unrecognized, but the reporter kind from hooks must not be flagged
    assert 'made_up_key' in str(hooks_warning.list[0].message)
    assert 'custom_file' not in str(hooks_warning.list[0].message)


def test_empty_config_file() -> None:
    """Test if config is empyty and DEFAULT_CONFIG is used."""
    config_storage = YamlConfigStorage('')
    config_storage.load()
    assert config_storage.config['report'] == DEFAULT_CONFIG['report']


def test_config_is_not_default_config_object() -> None:
    """The loaded config must be a copy: mutating it must not corrupt the shared DEFAULT_CONFIG."""
    config_storage = YamlConfigStorage('')
    config_storage.load()  # empty file, so the config is built from DEFAULT_CONFIG
    assert config_storage.config == DEFAULT_CONFIG
    config_storage.config['report']['tz'] = 'THIS_MUST_NOT_LEAK'
    assert DEFAULT_CONFIG['report']['tz'] != 'THIS_MUST_NOT_LEAK'
    assert config_storage.config['job_defaults'] is not DEFAULT_CONFIG['job_defaults']


def test_jobs_parse() -> None:
    """Test if a job is a shell job."""
    jobs_file = data_path.joinpath('jobs-time.yaml')
    jobs_storage = YamlJobsStorage([jobs_file])
    jobs = jobs_storage.parse(jobs_file)
    assert len(jobs) == 1
    assert jobs[0].command == 'perl -MTime::HiRes -e \'printf "%f\n",Time::HiRes::time()\''


def test_yaml_env_tag(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test the !env tag substituting ${VAR} references (also multiple ones in the same scalar) in a jobs file."""
    monkeypatch.setenv('WEBCHANGES_TEST_SERIES', '570')
    jobs_file = tmp_path.joinpath('jobs-env.yaml')
    jobs_file.write_text(
        "name: !env 'NVIDIA ${WEBCHANGES_TEST_SERIES} series (${WEBCHANGES_TEST_SERIES})'\n"
        "url: !env 'https://www.example.com/${WEBCHANGES_TEST_SERIES}/#1'\n"
    )
    jobs = YamlJobsStorage([jobs_file]).parse(jobs_file)
    assert len(jobs) == 1
    assert jobs[0].name == 'NVIDIA 570 series (570)'
    assert jobs[0].url == 'https://www.example.com/570/#1'


def test_yaml_env_tag_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test the !env tag's ${VAR:-default} fallback, and that a set variable takes priority over its default."""
    monkeypatch.delenv('WEBCHANGES_TEST_UNSET', raising=False)
    monkeypatch.setenv('WEBCHANGES_TEST_SET', 'from-env')
    jobs_file = tmp_path.joinpath('jobs-env-default.yaml')
    jobs_file.write_text(
        "name: !env '${WEBCHANGES_TEST_UNSET:-fallback} and ${WEBCHANGES_TEST_SET:-unused}'\n"
        'url: https://www.example.com/\n'
    )
    jobs = YamlJobsStorage([jobs_file]).parse(jobs_file)
    assert jobs[0].name == 'fallback and from-env'


def test_yaml_env_tag_no_reference(tmp_path: Path) -> None:
    """Test that a !env scalar containing no ${VAR} reference is returned unchanged."""
    jobs_file = tmp_path.joinpath('jobs-env-noref.yaml')
    jobs_file.write_text("name: !env 'no reference here'\nurl: https://www.example.com/\n")
    jobs = YamlJobsStorage([jobs_file]).parse(jobs_file)
    assert jobs[0].name == 'no reference here'


def test_yaml_env_tag_unset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test that a !env reference to an unset variable without a default raises a ValueError naming it."""
    monkeypatch.delenv('WEBCHANGES_TEST_UNSET', raising=False)
    jobs_file = tmp_path.joinpath('jobs-env-unset.yaml')
    jobs_file.write_text("url: !env 'https://www.example.com/${WEBCHANGES_TEST_UNSET}/'\n")
    with pytest.raises(ValueError) as pytest_wrapped_e:
        YamlJobsStorage([jobs_file]).parse(jobs_file)
    message = str(pytest_wrapped_e.value)
    assert "environment variable 'WEBCHANGES_TEST_UNSET' is not set and no default is given" in message
    assert 'in line 1' in message


def test_yaml_env_tag_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Test the !env tag in a configuration file (e.g. to keep secrets out of it)."""
    monkeypatch.setenv('WEBCHANGES_TEST_TOKEN', 'secret-token')
    cfg = tmp_path.joinpath('config-env.yaml')
    cfg.write_text("report:\n  telegram:\n    bot_token: !env '${WEBCHANGES_TEST_TOKEN}'\n")
    config = YamlConfigStorage(cfg).parse(cfg)
    assert config['report']['telegram']['bot_token'] == 'secret-token'  # noqa: S105 possible hardcoded password


def test_check_for_shell_job() -> None:
    """Test if a job is a shell job."""
    jobs_file = data_path.joinpath('jobs-is_shell_job.yaml')
    # TODO: The below generates PermissionError: [Errno 1] Operation not permitted when run by GitHub Actions in macOS
    # if sys.platform != 'win32':
    #     os.chown(jobs_file, 65534, 65534)
    jobs_storage = YamlJobsStorage([jobs_file])
    jobs_storage.load_secure()
    # jobs = jobs_storage.load_secure()
    # if sys.platform != 'win32':
    #     assert len(jobs) == 1


@pytest.mark.parametrize(
    ('name', 'legacy_config', 'expected'),
    [
        ('slack', {'enabled': True, 'webhook_url': 'https://example.com/hook'}, {'markdown': False}),
        ('mattermost', {'enabled': True, 'webhook_url': 'https://example.com/hook'}, {'markdown': True}),
        ('shell', {'enabled': True, 'command': ['cat']}, {'ignore_stdout': True, 'ignore_stderr': False}),
    ],
)
def test_legacy_urlwatch_reporters(
    name: str,
    legacy_config: dict[str, Any],
    expected: dict[str, Any],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The urlwatch reporters webchanges replaced are kept and filled with their defaults.

    With a deprecation warning but no 'unrecognized' one. Until 3.39 'slack' was dropped and the others flagged as
    unrecognized.
    """
    config_path = _write_config(tmp_path, {'report': {name: legacy_config}})
    config_storage = YamlConfigStorage(config_path)
    with warnings.catch_warnings():
        warnings.simplefilter('error', RuntimeWarning)  # 'Found unrecognized directive(s)' is a RuntimeWarning
        with caplog.at_level(logging.WARNING, logger='webchanges.storage._yaml'):
            config_storage.load()
    reporter_config = cast('dict[str, Any]', config_storage.config['report'])[name]
    assert reporter_config == {**YamlConfigStorage.legacy_reporter_defaults(name), **legacy_config, **expected}
    assert f"Reporter '{name}' of the configuration file" in caplog.text


@pytest.mark.parametrize('file', sorted(data_path.glob('urlwatch-*.yaml')), ids=lambda f: f.stem)
def test_urlwatch_config_file(file: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """The configuration file that urlwatch creates is loaded, with nothing in it unrecognized."""
    config_path = tmp_path / 'config.yaml'
    config_path.write_bytes(file.read_bytes())
    config_storage = YamlConfigStorage(config_path)
    with warnings.catch_warnings():
        warnings.simplefilter('error', RuntimeWarning)  # 'Found unrecognized directive(s)' is a RuntimeWarning
        with caplog.at_level(logging.WARNING, logger='webchanges.storage._yaml'):
            config_storage.load()
    report = config_storage.config['report']
    assert cast('dict[str, Any]', report['gotify'])['subject'] == ''
    assert 'monospace' not in report['telegram']
    # the content of new jobs is not reported by urlwatch 2.30 unless requested, and never was before
    assert report['html']['report_new'] is (file.stem != 'urlwatch-2.30')
    assert not caplog.records


def test_urlwatch_directives_replaced(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Values that urlwatch accepts are used as their equivalent, or flagged if they have none."""
    overrides = {
        'report': {
            'html': {'diff': 'unified-unescaped'},
            'gotify': [{'title': 'a title'}, {'title': None}],
            'telegram': {'monospace': True},
        }
    }
    config_storage = YamlConfigStorage(_write_config(tmp_path, overrides))
    with caplog.at_level(logging.WARNING, logger='webchanges.storage._yaml'):
        config_storage.load()
    report = config_storage.config['report']
    assert report['html']['diff'] == 'unified'
    assert [config['subject'] for config in cast('list[dict[str, Any]]', report['gotify'])] == ['a title', '']
    assert "Directive 'monospace' of reporter 'telegram'" in caplog.text


def _write_config(tmp_path: Path, overrides: dict) -> Path:
    """Deep-merge overrides onto the test config.yaml baseline and write to tmp_path/config.yaml."""
    base = YamlConfigStorage(config_file).parse(config_file)
    merged = YamlConfigStorage.dict_deep_merge(overrides, copy.deepcopy(base))  # ty:ignore[invalid-argument-type]
    out = tmp_path / 'config.yaml'
    out.write_text(yaml.safe_dump(merged), encoding='utf-8')
    return out


_TYPE_ERROR_MATCH = r'^Found invalid data in configuration file .* entry:\n'


def test_load_valid_config_passes_type_check(tmp_path: Path) -> None:
    """A valid config.yaml loads without raising."""
    cfg = _write_config(tmp_path, {})
    YamlConfigStorage(cfg).load()


def test_load_invalid_bool_raises_value_error(tmp_path: Path) -> None:
    """A non-bool where bool is expected raises ValueError."""
    cfg = _write_config(tmp_path, {'display': {'new': 'yes'}})
    with pytest.raises(ValueError, match=_TYPE_ERROR_MATCH):
        YamlConfigStorage(cfg).load()


def test_load_invalid_literal_raises_value_error(tmp_path: Path) -> None:
    """A value outside an allowed Literal raises ValueError."""
    cfg = _write_config(tmp_path, {'database': {'engine': 'postgres'}})
    with pytest.raises(ValueError, match=_TYPE_ERROR_MATCH):
        YamlConfigStorage(cfg).load()


def test_load_invalid_int_raises_value_error(tmp_path: Path) -> None:
    """A non-int where int is expected raises ValueError."""
    cfg = _write_config(tmp_path, {'report': {'text': {'line_length': 'wide'}}})
    with pytest.raises(ValueError, match=_TYPE_ERROR_MATCH):
        YamlConfigStorage(cfg).load()


def test_load_invalid_nested_dict_raises_value_error(tmp_path: Path) -> None:
    """A scalar where a nested TypedDict is expected raises ValueError."""
    base = YamlConfigStorage(config_file).parse(config_file)
    merged = copy.deepcopy(base)
    merged['report']['email']['smtp'] = 'localhost'
    out = tmp_path / 'config.yaml'
    out.write_text(yaml.safe_dump(merged), encoding='utf-8')
    with pytest.raises(ValueError, match=_TYPE_ERROR_MATCH):
        YamlConfigStorage(out).load()


def test_remove_remark_keys_strips_underscore_keys() -> None:
    """remove_remark_keys recursively drops keys starting with '_'."""
    storage = YamlConfigStorage(config_file)
    nested = {
        '_note': 'top level remark',
        'kept': 1,
        'inner': {
            '_note': 'inner remark',
            'also_kept': [1, 2, 3],
            'deeper': {'_skip': True, 'real': 'value'},
        },
    }
    cleaned = storage.remove_remark_keys(nested)
    assert cleaned == {'kept': 1, 'inner': {'also_kept': [1, 2, 3], 'deeper': {'real': 'value'}}}


def test_load_remark_keys_do_not_break_type_check(tmp_path: Path) -> None:
    """User-added '_'-prefixed remark keys must not trigger a type-check failure."""
    cfg = _write_config(tmp_path, {'job_defaults': {'all_jobs': {'_note': 'a remark'}}})
    YamlConfigStorage(cfg).load()


def _write_config_job_defaults(tmp_path: Path, job_defaults: dict) -> Path:
    """Write the test config.yaml baseline to tmp_path/config.yaml with its job_defaults replaced by job_defaults."""
    base = YamlConfigStorage(config_file).parse(config_file)
    base['job_defaults'] = job_defaults
    out = tmp_path / 'config.yaml'
    out.write_text(yaml.safe_dump(base), encoding='utf-8')
    return out


@pytest.mark.parametrize(
    ('job_defaults', 'message'),
    [
        (
            {'browser_jobs': {'wait_for_timeout': True}},
            "Error in directive 'wait_for_timeout' of job_defaults 'browser_jobs': must be a number of seconds",
        ),
        ({'all_jobs': {'block_elements': 'image'}}, "Error in directive 'block_elements' of job_defaults 'all_jobs':"),
        ({'url_jobs': {'timeout': 'soon'}}, "Error in directive 'timeout' of job_defaults 'url_jobs':"),
    ],
    ids=['value', 'type-in-all_jobs', 'type-in-url_jobs'],
)
def test_load_invalid_job_defaults(tmp_path: Path, job_defaults: dict, message: str) -> None:
    """The job directives of job_defaults are checked when the configuration is loaded, as the jobs' are."""
    cfg = _write_config_job_defaults(tmp_path, job_defaults)
    with pytest.raises(ValueError, match=re.escape(message)):
        YamlConfigStorage(cfg).load()


@pytest.mark.parametrize(
    ('job_defaults', 'message'),
    [
        ({'url_jobs': {'timout': 30}}, "Directive 'timout' of job_defaults 'url_jobs' is unrecognized"),
        ({'all_jobs': {'timout': 30}}, "Directive 'timout' of job_defaults 'all_jobs' is unrecognized"),
        # a browser job directive, which url jobs do not have
        ({'url_jobs': {'wait_for_timeout': 2}}, "Directive 'wait_for_timeout' of job_defaults 'url_jobs' is unrecog"),
        ({'browser_jobs': {'use_browser': 'firefox'}}, "'use_browser' of job_defaults 'browser_jobs' cannot be set in"),
    ],
    ids=['typo', 'typo-in-all_jobs', 'other-kind', 'required'],
)
def test_load_unrecognized_job_defaults(tmp_path: Path, job_defaults: dict, message: str) -> None:
    """A directive that job_defaults cannot apply is reported, with the configuration file, instead of ignored."""
    cfg = _write_config_job_defaults(tmp_path, job_defaults)
    with pytest.raises(ValueError, match=re.escape(message)) as exc_info:
        YamlConfigStorage(cfg).load()
    assert str(cfg) in str(exc_info.value)


def test_load_job_defaults_of_hooks_job_kind(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A directive of a job kind defined in hooks.py is recognized in all_jobs, and in its base kind's section."""
    monkeypatch.setattr(JobBase, '__subclasses__', dict(JobBase.__subclasses__))  # registration is undone afterwards

    class HooksUrlJob(UrlJob):
        __kind__ = 'hooks_test_url'
        __optional__ = ('my_directive',)

    cfg = _write_config_job_defaults(
        tmp_path, {'all_jobs': {'my_directive': 1, '_note': 'a remark'}, 'url_jobs': {'my_directive': 2}}
    )
    YamlConfigStorage(cfg).load()
    cfg = _write_config_job_defaults(tmp_path, {'command_jobs': {'my_directive': 3}})
    with pytest.raises(ValueError, match="Directive 'my_directive' of job_defaults 'command_jobs' is unrecognized"):
        YamlConfigStorage(cfg).load()


def test_load_valid_job_defaults(tmp_path: Path) -> None:
    """In all_jobs, a directive is checked only against the kinds of jobs having it."""
    cfg = _write_config_job_defaults(
        tmp_path,
        {
            'all_jobs': {'timeout': 30, 'block_elements': ['image'], 'cookies': {'consent': 1}},
            'browser_jobs': {'wait_for_timeout': 1.5},
            'command_jobs': {'stderr': 'forward'},
        },
    )
    YamlConfigStorage(cfg).load()


def test_load_legacy_job_defaults_keys(tmp_path: Path) -> None:
    """The legacy (urlwatch) job_defaults keys are renamed to the job-kind ones, without warnings."""
    cfg = _write_config_job_defaults(
        tmp_path,
        {
            'all': {'timeout': 10},
            'url': {'headers': {'User-Agent': 'url'}},
            'browser': {'headers': {'User-Agent': 'browser'}},
            'shell': {'max_tries': 2},
        },
    )
    config_storage = YamlConfigStorage(cfg)
    with warnings.catch_warnings():
        warnings.simplefilter('error')
        config_storage.load()
    job_defaults = config_storage.config['job_defaults']
    assert set(job_defaults) - {'_note'} == {'all_jobs', 'url_jobs', 'browser_jobs', 'command_jobs'}
    assert job_defaults['all_jobs']['timeout'] == 10
    assert job_defaults['url_jobs']['headers']['User-Agent'] == 'url'
    assert job_defaults['browser_jobs']['headers']['User-Agent'] == 'browser'
    assert job_defaults['command_jobs']['max_tries'] == 2
    job = JobBase.unserialize({'url': 'https://www.example.com'}).with_defaults(config_storage.config)
    assert job.headers['User-Agent'] == 'url'
    assert job.timeout == 10


def test_load_job_defaults_null_header_removes_all_jobs_one(tmp_path: Path) -> None:
    """A header set to null in url_jobs stops the all_jobs one from being sent by url jobs, but not by browser jobs."""
    cfg = _write_config_job_defaults(
        tmp_path,
        {'all_jobs': {'headers': {'DNT': 1, 'Accept-Language': 'en-US'}}, 'url_jobs': {'headers': {'DNT': None}}},
    )
    config_storage = YamlConfigStorage(cfg)
    config_storage.load()
    job_state = cast('JobState', SimpleNamespace(tries=0, old_etag='', old_timestamp=None))
    url_job = cast(
        'UrlJob', JobBase.unserialize({'url': 'https://www.example.com'}).with_defaults(config_storage.config)
    )
    assert dict(url_job.get_headers(job_state, user_agent=None)) == {'accept-language': 'en-US'}
    browser_job = JobBase.unserialize({'url': 'https://www.example.com', 'use_browser': True})
    browser_job = cast('BrowserJob', browser_job.with_defaults(config_storage.config))
    assert dict(browser_job.get_headers(job_state, user_agent=None)) == {'dnt': '1', 'accept-language': 'en-US'}


def test_load_job_defaults_null_cookie_removes_all_jobs_one(tmp_path: Path) -> None:
    """A cookie set to null in url_jobs stops the all_jobs one from being sent by url jobs, but not by browser jobs."""
    cfg = _write_config_job_defaults(
        tmp_path,
        {'all_jobs': {'cookies': {'consent': 1, 'session': 'abc'}}, 'url_jobs': {'cookies': {'session': None}}},
    )
    config_storage = YamlConfigStorage(cfg)
    config_storage.load()
    url_job = cast(
        'UrlJob', JobBase.unserialize({'url': 'https://www.example.com'}).with_defaults(config_storage.config)
    )
    assert url_job.get_cookies() == {'consent': '1'}
    browser_job = JobBase.unserialize({'url': 'https://www.example.com', 'use_browser': True})
    browser_job = cast('BrowserJob', browser_job.with_defaults(config_storage.config))
    assert browser_job.get_cookies() == {'consent': '1', 'session': 'abc'}


def test_load_legacy_and_new_job_defaults_key(tmp_path: Path) -> None:
    """A legacy job_defaults key alongside the job-kind one that replaces it is a duplicate."""
    cfg = _write_config_job_defaults(tmp_path, {'url': {'timeout': 10}, 'url_jobs': {'timeout': 20}})
    with pytest.raises(ValueError, match="Found both 'url' and 'url_jobs'"):
        YamlConfigStorage(cfg).load()


def test_load_reporter_configured_multiple_times(tmp_path: Path) -> None:
    """A reporter configured with a list of configurations loads, and each entry is filled in with the defaults."""
    cfg = _write_config(
        tmp_path,
        {
            'report': {
                'telegram': [
                    {'enabled': True, 'bot_token': 'token', 'chat_id': '111', 'tags': ['personal']},
                    {'enabled': True, 'bot_token': 'token', 'chat_id': '222', 'tags': 'team'},
                ]
            }
        },
    )
    config = YamlConfigStorage(cfg)
    config.load()
    telegram = config.config['report']['telegram']
    assert isinstance(telegram, list)
    assert [c['chat_id'] for c in telegram] == ['111', '222']
    assert [c['tags'] for c in telegram] == [['personal'], 'team']
    # 'silent' is set in neither entry, so both get it from DEFAULT_CONFIG
    assert [c['silent'] for c in telegram] == [False, False]


def test_load_reporter_configured_multiple_times_with_bad_entry(tmp_path: Path) -> None:
    """An entry of a reporter's list of configurations that is not a set of directives raises ValueError."""
    cfg = _write_config(tmp_path, {'report': {'telegram': [{'enabled': True}, 'oops']}})
    with pytest.raises(ValueError, match=r"^Reporter 'telegram' is configured with a list, but entry 2 of that list"):
        YamlConfigStorage(cfg).load()


def test_load_reporter_configured_multiple_times_with_unrecognized_directive(tmp_path: Path) -> None:
    """An unrecognized directive in any entry of a reporter's list of configurations is still reported."""
    cfg = _write_config(tmp_path, {'report': {'telegram': [{'enabled': True}, {'chat_ids': '222'}]}})
    with pytest.warns(RuntimeWarning, match='chat_ids'):
        YamlConfigStorage(cfg).load()


def test_load_gotify_subject_and_deprecated_title(tmp_path: Path) -> None:
    """The gotify reporter's 'subject' is recognized, and the deprecated 'title' is loaded as 'subject'."""
    cfg = _write_config(tmp_path, {'report': {'gotify': [{'subject': 'one'}, {'title': 'two'}]}})
    config = YamlConfigStorage(cfg)
    with warnings.catch_warnings():
        warnings.simplefilter('error', RuntimeWarning)
        config.load()
    gotify = config.config['report']['gotify']
    assert isinstance(gotify, list)
    assert [c['subject'] for c in gotify] == ['one', 'two']
    assert all('title' not in c for c in gotify)


def test_load_reporter_tags_are_not_unrecognized(tmp_path: Path) -> None:
    """The 'tags' reporter directive, which has no default, is not flagged as unrecognized."""
    cfg = _write_config(tmp_path, {'report': {'telegram': {'tags': ['personal']}}})
    with warnings.catch_warnings():
        warnings.simplefilter('error', RuntimeWarning)
        YamlConfigStorage(cfg).load()


# @py37_required
# SsdbSQLite3Storage.keep_latest() requires Python 3.7 to work (returns 0 otherwise).
@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_keep_latest(database_engine: SsdbStorage) -> None:
    if not hasattr(database_engine, 'keep_latest'):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} has no keep_latest method')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0003)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2
        timestamps = list(history.values())
        # returned in reverse order
        assert timestamps[1] < timestamps[0]

        # check that history matches load
        snapshot = ssdb_storage.load(guid)
        assert snapshot.data == next(iter(history.keys()))
        assert snapshot.timestamp == next(iter(history.values()))

        # only keep last one
        if isinstance(ssdb_storage, SsdbSQLite3Storage):
            ssdb_storage.keep_latest(1)
            history = ssdb_storage.get_history_data(guid)
            assert len(history) == 1
            timestamp = next(iter(history.values()))
            # is it the most recent?
            assert timestamp == timestamps[0]


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_clean(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2
        timestamps = list(history.values())
        # returned in reverse order
        if not isinstance(database_engine, SsdbMiniDBStorage):  # rounds to the closest second
            assert timestamps[1] < timestamps[0]

        # check that history matches load
        snapshot = ssdb_storage.load(guid)
        assert snapshot.data == next(iter(history.keys()))
        assert snapshot.timestamp == next(iter(history.values()))

        ssdb_storage.clean(guid, 1)
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 1
        timestamp = next(iter(history.values()))
        # is it the most recent?
        assert timestamp == timestamps[0]


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_gc(database_engine: SsdbStorage) -> None:
    urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

    # run once
    urlwatcher.run_jobs()
    if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
        ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

    ssdb_storage.gc([])
    guid = urlwatcher.jobs[0].get_guid()
    history = ssdb_storage.get_history_data(guid)
    assert history == {}


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_gc_delete_1_of_2(database_engine: SsdbStorage) -> None:
    urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

    # add second job
    new_job = copy.deepcopy(urlwatcher.jobs[0])
    new_job.set_base_location(new_job.get_location() + ' #')
    urlwatcher.jobs.append(new_job)

    # run twice
    for _ in range(3):
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
    if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
        ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

    guid = urlwatcher.jobs[0].get_guid()
    ssdb_storage.gc([guid])
    history = ssdb_storage.get_history_data(guid)
    assert len(history) == 1

    guid_2 = urlwatcher.jobs[1].get_guid()
    history = ssdb_storage.get_history_data(guid_2)
    assert history == {}


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_gc_delete_2_of_4(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    if isinstance(database_engine, SsdbRedisStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} does not support this')
    if isinstance(database_engine, SsdbMiniDBStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} not implemented')

    urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

    # add second job
    new_job = copy.deepcopy(urlwatcher.jobs[0])
    new_job.set_base_location(new_job.get_location() + ' #')
    urlwatcher.jobs.append(new_job)

    # run four times
    for _ in range(5):
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
    if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
        ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

    guid = urlwatcher.jobs[0].get_guid()
    ssdb_storage.gc([guid], 2)
    history = ssdb_storage.get_history_data(guid)
    assert len(history) == 2

    guid_2 = urlwatcher.jobs[1].get_guid()
    history = ssdb_storage.get_history_data(guid_2)
    assert history == {}


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_clean_ssdb(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run five times
        for _ in range(5):
            if isinstance(database_engine, SsdbSQLite3Storage):
                time.sleep(0.0001)
            urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 5
        timestamps = list(history.values())
        # returned in reverse order
        if not isinstance(database_engine, SsdbMiniDBStorage):  # rounds to the closest second
            assert timestamps[1] < timestamps[0]

        # clean ssdb, leaving 3
        if isinstance(database_engine, (SsdbSQLite3Storage, SsdbMiniDBStorage)):
            ssdb_storage.clean_ssdb([guid], 3)
            history = ssdb_storage.get_history_data(guid)
            assert len(history) == 3
        else:
            with pytest.raises(NotImplementedError):
                ssdb_storage.clean_ssdb([guid], 3)

        # clean ssdb, leaving 1
        ssdb_storage.clean_ssdb([guid])
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 1

        timestamp = next(iter(history.values()))
        # is it the most recent?
        assert timestamp == timestamps[0]


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_clean_and_delete(database_engine: SsdbStorage) -> None:
    urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

    # run once
    urlwatcher.run_jobs()
    if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
        ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

    # clean guid
    guid = urlwatcher.jobs[0].get_guid()
    deleted = ssdb_storage.clean(guid)
    assert deleted == 0
    history = ssdb_storage.get_history_data(guid)
    assert len(history) == 1

    # delete guid
    ssdb_storage.delete(guid)
    history = ssdb_storage.get_history_data(guid)
    assert len(history) == 0

    # clean too much
    try:
        ssdb_storage.clean(guid, 10)
    except NotImplementedError:
        pass


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_clean_all(database_engine: SsdbStorage) -> None:
    if not hasattr(database_engine, 'clean_all'):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} has no clean_all method')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2
        timestamps = list(history.values())
        # returned in reverse order
        if not isinstance(database_engine, SsdbMiniDBStorage):  # rounds to the closest second
            assert timestamps[1] <= timestamps[0]

        # clean all
        if isinstance(ssdb_storage, SsdbSQLite3Storage):
            ssdb_storage.clean_all()
            history = ssdb_storage.get_history_data(guid)
            assert len(history) == 1
            timestamp = next(iter(history.values()))
            # is it the most recent?
            assert timestamp == timestamps[0]


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_clean_ssdb_no_clean_all(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2
        timestamps = list(history.values())
        # returned in reverse order
        if not isinstance(database_engine, SsdbMiniDBStorage):  # rounds to the closest second
            assert timestamps[1] < timestamps[0]

        # clean ssdb without using clean_all
        # delattr(SsdbSQLite3Storage, 'clean_all')
        ssdb_storage.clean_ssdb([guid])
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 1
        timestamp = next(iter(history.values()))
        # is it the most recent?
        assert timestamp == timestamps[0]


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_delete_latest(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2

        # rollback
        try:
            num_del = ssdb_storage.delete_latest(guid)
        except NotImplementedError:
            pytest.skip(f'database_engine {database_engine.__class__.__name__} does not implement delete_latest')

        assert num_del == 1
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 1


def test_delete_latest_temporary_sqlite3(ssdb_storage: SsdbSQLite3Storage) -> None:
    """delete_latest(temporary=True) deletes this run's latest snapshot and returns how many it deleted.

    That snapshot is not yet in the permanent database; the count is from the temporary one.
    """
    for timestamp, data in ((1.0, 'old'), (2.0, 'new')):
        ssdb_storage.save(guid='guid', snapshot=Snapshot(data, timestamp, 0, '', 'text/plain', {}))
    assert ssdb_storage.delete_latest('guid', temporary=True) == 1
    ssdb_storage._copy_temp_to_permanent(delete=True)
    assert [s.data for s in ssdb_storage.get_history_snapshots('guid')] == ['old']


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_rollback_ssdb(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        run_time = time.time()

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2

        # rollback
        try:
            num_del = ssdb_storage.rollback(run_time)
        except NotImplementedError:
            pytest.skip(f'database_engine {database_engine.__class__.__name__} does not implement rollback')

        assert num_del == 1
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 1


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_restore_and_backup(database_engine: SsdbStorage) -> None:
    _, ssdb_storage, _ = prepare_storage_test(database_engine)

    mime_type = 'text/plain' if isinstance(database_engine, (SsdbSQLite3Storage, SsdbRedisStorage)) else ''

    ssdb_storage.restore((('myguid', 'mydata', 1618105974, 0, '', mime_type, {}),))
    if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
        ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

    entry = ssdb_storage.load('myguid')
    assert entry == Snapshot('mydata', 1618105974, 0, '', mime_type, {})

    entries = ssdb_storage.backup()
    backup_entry = entries.__next__()
    assert backup_entry == ('myguid', 'mydata', 1618105974, 0, '', mime_type, {})


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_get_empty_history_and_no_max_snapshots(database_engine: SsdbStorage) -> None:
    urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine, {'max_snapshots': 0})

    # run once
    urlwatcher.run_jobs()
    if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
        ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

    # get rich_history
    guid = urlwatcher.jobs[0].get_guid()
    rich_history = ssdb_storage.get_history_snapshots(guid)
    assert len(rich_history) == 1

    # get history with zero count
    history = ssdb_storage.get_history_data(guid, count=0)
    assert history == {}

    # get rich_history with zero count
    rich_history = ssdb_storage.get_history_snapshots(guid, count=0)
    assert rich_history == []


@pytest.mark.parametrize(
    'database_engine',
    DATABASE_ENGINES,
    ids=(type(v).__name__ for v in DATABASE_ENGINES),
)
def test_clean_and_history_data(database_engine: SsdbStorage) -> None:
    if isinstance(database_engine, SsdbDirStorage):
        pytest.skip(f'database_engine {database_engine.__class__.__name__} can only save one snapshot at a time')
    else:
        urlwatcher, ssdb_storage, _ = prepare_storage_test(database_engine)

        # run once
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]

        # run twice
        if isinstance(database_engine, SsdbSQLite3Storage):
            time.sleep(0.0001)
        urlwatcher.run_jobs()
        if hasattr(ssdb_storage, '_copy_temp_to_permanent'):
            ssdb_storage._copy_temp_to_permanent(delete=True)  # ty:ignore[not-callable]
        guid = urlwatcher.jobs[0].get_guid()
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 2

        # clean
        ssdb_storage.clean(guid)
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 1

        # get history with zero count
        history = ssdb_storage.get_history_data(guid, count=0)
        assert history == {}

        # delete
        ssdb_storage.delete(guid)
        history = ssdb_storage.get_history_data(guid)
        assert len(history) == 0


def test_migrate_urlwatch_legacy_db(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    orig_ssdb_file = data_path.joinpath('cache-urlwatch_legacy.db')
    temp_ssdb_file = tmp_path.joinpath(f'cache-urlwatch_legacy-temp_{sys.version_info.minor}.db')
    shutil.copyfile(orig_ssdb_file, temp_ssdb_file)
    if minidb_is_installed:
        ssdb_storage = SsdbSQLite3Storage(temp_ssdb_file)
        try:
            entries = ssdb_storage.backup()
            entry = entries.__next__()
            assert entry == ('547d652722e59e8894741a6382d973a89c8a7557', ' 9:52:54.74\n', 1618105974.0, 0, None, '', {})
        finally:
            ssdb_storage.close()
            temp_ssdb_file.unlink()
            minidb_temp_ssdb_file = temp_ssdb_file.with_stem(temp_ssdb_file.stem + '_minidb')
            minidb_temp_ssdb_file.unlink()
    else:
        with pytest.raises(SystemExit) as pytest_wrapped_e:
            SsdbSQLite3Storage(temp_ssdb_file)
        assert pytest_wrapped_e.value.code == 1
        message = capsys.readouterr().out
        assert message.splitlines() == (
            [
                'You have an old snapshot database format that needs to be converted to a current one.',
                "Please install the Python package 'minidb' for this one-time conversion and rerun webchanges.",
                'Use e.g. `pip install -U minidb`.',
                '',
                "After the conversion, you can uninstall 'minidb' with e.g. `pip uninstall minidb`.",
            ]
        )


def test_max_snapshots() -> None:
    ssdb_file = ':memory:'
    ssdb_storage = SsdbSQLite3Storage(ssdb_file)  # ty:ignore[invalid-argument-type]
    ssdb_storage.max_snapshots = 0
    ssdb_storage.close()


def test_abstractmethods() -> None:
    BaseTextualFileStorage.__abstractmethods__ = frozenset()

    @dataclass
    class DummyBaseTextualFileStorage(BaseTextualFileStorage, ABC):
        filename: Path

    filename = Path('test')
    d = DummyBaseTextualFileStorage(filename)  # ty:ignore[abstract-class-instantiation]
    assert d.load() is None
    assert d.save() is None
    assert d.parse(Path()) is None

    SsdbStorage.__abstractmethods__ = frozenset()

    @dataclass
    class DummySsdbStorage(SsdbStorage, ABC):
        filename: Path

    filename = Path('test')
    dummy_ssdb = DummySsdbStorage(filename)  # ty:ignore[abstract-class-instantiation]
    assert dummy_ssdb.close() is None
    assert dummy_ssdb.get_guids() is None
    assert dummy_ssdb.load('guid') is None
    assert dummy_ssdb.get_history_data('guid') is None
    assert (
        dummy_ssdb.save(
            guid='guid',
            snapshot=Snapshot(
                data='data',
                timestamp=0,
                tries=0,
                etag='etag',
                mime_type='text/plain',
                error_data={},
            ),
        )
        is None
    )
    assert dummy_ssdb.delete('guid') is None
    assert dummy_ssdb.delete_latest('guid') is None
    assert dummy_ssdb.clean('guid') is None
    assert dummy_ssdb.rollback(0) is None
