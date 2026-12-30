=========
Changelog
=========

This changelog mostly follows '`keep a changelog <https://keepachangelog.com/en/1.1.0/>`__'. Release numbering mostly
follows the logic of `Semantic Versioning <https://semver.org/spec/v2.0.0.html#semantic-versioning-200>`__
(``<major>.<minor>.<patch>``) and the syntax of Python's `Packaging
<https://packaging.python.org/en/latest/discussions/versioning/>`__. Release date is UTC. Major backward incompatible
(breaking) changes will be introduced in major versions with advance notice in the Deprecations section. Documentation
updates are ongoing and mostly unlisted here.

**Development**

The unreleased versions can be installed as follows (`git
<https://git-scm.com/book/en/v2/Getting-Started-Installing-Git>`__ needs to be installed):

.. code-block:: bash

   uv pip install git+https://github.com/mborsetti/webchanges.git@unreleased

Unreleased documentation is `here <https://webchanges.readthedocs.io/en/unreleased/>`__.

`Contributions <https://github.com/mborsetti/webchanges/blob/main/CONTRIBUTING.rst>`__ are always welcomed, and you
can check out the `wish list <https://github.com/mborsetti/webchanges/blob/main/WISHLIST.md>`__ for inspiration.

.. Categories used (in order):
   ⚠ Breaking Changes, for changes that break existing functionality. [minor revision or, if to API, major revision]
   ⚠ Upgrade Notes, for what users will notice once after upgrading. [no revision]
   Added, for new features. [triggers a minor revision]
   Changed, for changes in existing functionality. [triggers a minor revision or, if to API, major revision]
   Deprecated, for soon-to-be removed features.
   Removed, for now removed features. [if to API, triggers a major revision]
   Fixed, for any bug fixes. [triggers a minor patch]
   Security, in case of vulnerabilities. [triggers a minor patch]
   Internals impacting hooks.py, for changes that affect developers only. [triggers a minor patch]
   Internals, for changes that don't affect users. [triggers a minor patch]


Version 3.41.0rc0
-------------------
Unreleased

⚠ Breaking Changes
``````````````````
* The :ref:`markdown_extras` job directive now supports only ``middle-word-em`` and ``smarty-pants``. The other options
  it accepted were specific to the ``markdown2`` library, which has been replaced (see below); they are ignored, with a
  warning. ``strike`` and ``target-blank-links`` can be removed, as they are always on.

⚠ Upgrade Notes
```````````````
* HTML reports: Markdown data can look slightly different, as it is now converted following the `CommonMark
  <https://commonmark.org/>`__ standard. For example, ``#text`` without a space is no longer a heading, and some
  emphasis markers next to punctuation (e.g. in ``_int_ _|__None_``) are paired differently. Only the report changes,
  not the data that is saved and compared, so this does not trigger notifications by itself.
* HTML reports: HTML tags in data that is neither HTML nor Markdown (e.g. plain text, JSON or the output of a command)
  are now always shown as text. Before, the ``unified`` and ``deepdiff`` differs, and the report of a new job with
  ``monospace: true``, rendered them. If a command outputs HTML that you want to see as such, set :ref:`is_markdown` to
  true.
* HTML reports: Scripts, frames, plugins and forms in the data no longer work (see Security below).

Added
`````
* Browser jobs: The new :ref:`executable_path` directive launches the browser executable at the given path instead of
  the one selected by ``use_browser``, for example a Chromium installed with the operating system. Legacy jobs that
  have it also work, for backward compatibility.
* Browser jobs: Documented the ``WEBCHANGES_BROWSER_PATH`` environment variable, which sets the browser executable for
  every browser job; a job's ``executable_path`` takes precedence over it. A leading ``~`` in either is now expanded
  to the home directory.
* Reports: The new sub-directive ``report_new`` of the ``text``, ``html`` and ``markdown`` :ref:`reports <reports>`,
  when set to false, leaves out the content of new jobs.
* Jobs: The directive ``comment`` is accepted as :ref:`note`, for backward compatibility.

Changed
```````
* Browser jobs: ``connect_over_cdp: true`` now attaches to the Google Chrome you have open, whatever port it uses, if
  you have turned on remote debugging in it at ``chrome://inspect/#remote-debugging``. If Chrome is not open, or remote
  debugging is off, the job fails with an error; no browser is started. Before, it attached to a browser on port 58489:
  to still do that, set the directive to ``ws://127.0.0.1:58489/devtools/browser``. See :ref:`connect_over_cdp`.
* Reports: Markdown is now converted to HTML with `markdown-it-py
  <https://github.com/executablebooks/markdown-it-py>`__ instead of ``markdown2``. ``markdown2`` can take minutes on a
  line made to be slow to convert (see Security below) and has no released fix; ``markdown-it-py`` takes a time that is
  linear with the length of the line, is about four times faster on ordinary lines, follows the CommonMark standard, and
  is much more widely used. It is installed automatically when upgrading.

Removed
```````
* The ``ai_google`` differ and the AI summary of the ``image`` differ no longer read the API key from the
  environment variable ``GOOGLE_AI_API_KEY``, deprecated since version 3.31.0 (30 July 2025, 17 months ago); set
  ``GEMINI_API_KEY`` instead.

Fixed
`````
* ``wdiff`` differ: Much faster when a large block of lines changes. Markdown links whose URL has parentheses and
  linked images are now kept whole.
* ``unified`` differ: Links in HTML data are no longer garbled in HTML reports.
* Legacy configuration files with all of their default settings are no longer rejected, nor is
  ``diff: unified-unescaped``. The old names of directives, such as ``filter``, are now accepted also in
  ``job_defaults``. See :ref:`upgrading_changes`.
* Jobs with both of the deprecated ``http_proxy`` and ``https_proxy`` directives now use the one matching the scheme of
  the URL, instead of always ``https_proxy`` (see :ref:`proxy`).
* A :ref:`proxy` that is empty is now the same as one that is not set, instead of making the job fail.
* Browser jobs: ``connect_over_cdp`` no longer fails with versions of Playwright older than 1.58.
* Markdown reports (e.g. the ``telegram`` reporter): The :ref:`note` of a job is now shown under its header, as in the
  other reports.

Security
````````
* HTML reports: A monitored website could run scripts in a report opened in a browser (e.g. with the ``browser``
  reporter), or redirect it to another page, by including HTML in its data or in the page title used as the job's name.
  Reports now have a `Content Security Policy <https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CSP>`__ that
  stops scripts, frames, plugins and forms, ``<meta>`` tags in the data are shown as text, and data that isn't HTML is
  always escaped. In reStructuredText data, the directives that include files or raw HTML are ignored. See :ref:`html`.
* HTML reports, with any differ: A monitored website could stall a run by serving a page whose Markdown (e.g. from the
  ``html2text`` filter) has a line with many links or brackets that are not closed, due to the time the ``markdown2``
  library takes to convert it (its `issue 750 <https://github.com/trentm/python-markdown2/issues/750>`__). The library
  has been replaced.
* HTML reports, ``unified`` differ: A monitored website could stall a run by serving text with a very long line of
  words joined by hyphens, due to the time taken to look for links in it. This time is now linear with its length.
* ``wdiff`` differ: A monitored website could stall a run by serving data made to be slow to compare, such as HTML with
  many comments that are not closed (GHSA-r48x-85qj-qfrr; versions 3.40.0 and 3.40.1). The time to split data into words
  now grows linearly with its length, and a block of changed lines with more than about 20,000 words is reported as
  replaced (see :ref:`wdiff_diff`). Reported by Siwen Jin, Jiahao Zeng, Yanwei Sun and Zifeng Kang.

Internals
`````````
* Updated the vendored fallback copies of ``typeguard`` from v4.6.1 to v4.8.0 (checks the contents of more types, such
  as ``Counter`` and ``ValuesView``, and type aliases with parameters), of ``httpx2``'s ``Headers`` class from v2.16.2
  to v2.18.4 (the error for a value that cannot be encoded names its header) and of ``packaging``'s ``Version`` class
  from v26.3 to v26.4 (no change in what webchanges uses).


Version 3.40.1
-------------------
2026-11-23

Removed
```````
* Installation on Windows with Python 3.15: The extra step of setting ``PYYAML_FORCE_LIBYAML=0`` is no longer needed,
  as PyYAML now publishes ready-made packages for Python 3.15.
* ``deepdiff`` and ``deepdiff_xml`` extras: No longer limited to ``deepdiff`` < 9.1 on Python 3.15, as the ``cachebox``
  package that newer versions require now installs there.

Internals
`````````
* Updated the vendored fallback copies of ``typeguard`` from v4.6.0 to v4.6.1 (``ReadOnly`` items of a ``TypedDict``
  are now type-checked) and of ``httpx2``'s ``Headers`` class from v2.16.0 to v2.16.2 (type annotations only).


Version 3.40.0
-------------------
2026-11-15

⚠ Upgrade Notes
```````````````
* HTML reports: Markdown tables are now shown as tables whenever they can be reconstructed; ``markdown_tables: false``
  restores the previous look (see :ref:`markdown_tables`).
* ``job_defaults``: A misspelled directive or a wrong value now stops the run with an error naming it.
* ``html2text`` filter: A misspelled sub-directive (e.g. ``pad_table``) or a method given as one (e.g.
  ``strip_tags: true``) now fails the job instead of being ignored.
* HTTPS: ``httpx2``, the new default HTTP client, checks certificates against the operating system's store instead of
  ``certifi``'s; on a certificate error, set ``SSL_CERT_FILE``.
* ``wdiff`` differ: Whitespace-only changes are no longer reported.
* ``http_client: curl_cffi``: Now correctly sends the impersonated browser's ``User-Agent``; some sites may report one
  change.

Added
`````
* ``unified`` differ: New ``ignore_whitespace`` sub-directive, to not report changes of whitespace only, such as one
  space becoming two. See :ref:`ignore_whitespace`. Recommended as a default in ``config.yaml`` if you use an HTML
  reporter, as HTML does not show consecutive spaces.
* Sample Dockerfile (``docker/Dockerfile``, ``compose.yaml``), tested in CI. See :ref:`docker_sample`.
* ``ai_google`` differ: ``diff`` sub-directive, choosing the differ of the diff shown after the summary (default
  ``unified``). See :ref:`ai_google_diff`.

Changed
```````
* Default HTTP client: `httpx2 <https://github.com/pydantic/httpx2>`__, the maintained successor of ``httpx``, then
  ``httpx``, ``requests`` and ``curl_cffi``; ``http_client: httpx`` is an alias of ``httpx2``.
* HTML reports: Markdown tables are rendered as tables, also in ``unified`` and ``wdiff`` diffs. See
  :ref:`markdown_tables`.
* ``wdiff`` differ: Works as ``git diff --word-diff``: 550 times faster on a 75 KB page, no matches across distant
  lines, a rewritten phrase shown as one change. See :ref:`wdiff_diff`.
* Configuration and jobs file errors, and wrong filter, differ or reporter settings, are shown without a traceback.
* Wrong job directive values, also a ``headers`` that is not a mapping, are reported when the jobs file is loaded.
* ``xmpp`` reporter: Works again, with ``slixmpp`` instead of the dead ``aioxmpp``; one connection per report.
* HTML reports: Images in Markdown content are at most 600 pixels wide.

Deprecated
``````````
* ``ai_google`` differ: ``unified`` sub-directive, replaced by ``diff: {name: unified, ...}``. Still works, with a
  warning.

Fixed
`````
* Browser jobs with ``data``: Missing ``Content-Type``, and strings were percent-encoded.
* Browser jobs with ``cookies``: Now set for the hosts of ``url`` and ``initialization_url`` only, and are also set
  with ``connect_over_cdp`` (were ignored). See :ref:`cookies`.
* Installation: The JSON Schemas used by editors were not copied next to ``config.yaml`` and ``jobs.yaml``.
* Markdown reporters (``telegram``, ``matrix``, ``gotify``, ``github_issue``; ``webhook``/``discord`` with
  ``markdown: true``): A new job's first report and ``--test`` showed a diff against nothing, and diff headers were
  garbled.
* ``http_client: curl_cffi``: Sent webchanges' own ``User-Agent`` (contradicting its TLS fingerprint), and no
  ``cookies`` to ``url`` after an ``initialization_url`` on another host.
* Browser jobs: Network errors (e.g. ``net::ERR_TIMED_OUT``) were not recognized, so ``ignore_timeout_errors`` and
  ``ignore_too_many_redirects`` had no effect; they are now reported by name.
* ``initialization_url``: A landing URL with several ``;`` parameters failed with "did not find key".
* Browser jobs: ``wait_until: networkidle0`` or ``networkidle2`` failed validation; they work again, with a warning.
* Browser jobs: ``initialization_js`` failed with a dict ``wait_for_url``.
* ``browser`` reporter: Not written in UTF-8, garbling characters such as ``€`` on Windows in Python <3.15.
* Bundled JSON Schemas: False errors (e.g. files missing directives, ``_`` remarks, ``wdiff``'s ``color``) and missed
  typos (sub-directives of sections, reporters and ``html2text``).
* ``wdiff`` differ: Long data showed only ``@@`` with ``color: false``; HTML reports garbled Markdown lists and
  headings.
* Minor: ``github_issue``'s numeric ``milestone`` failed validation; ``--features`` descriptions; clearer errors
  for ``ai_google`` retries and an invalid ``re`` of ``keep_lines_containing`` / ``delete_lines_containing``.

Internals impacting hooks.py
````````````````````````````
* Import ``httpx2`` instead of ``httpx`` (same API); the two packages' classes don't mix.
* Wrong settings raise ``webchanges.util.SettingError`` (a ``ValueError``), which custom filters, differs and
  reporters can raise too; catch ``ValueError`` instead of ``TypeError``, ``RuntimeError`` or ``re.error``.
* ``UrlJobBase.get_headers()`` no longer adds a ``Cookie`` header (no ``include_cookies``): use ``get_cookies()``.
* A duplicate ``job_defaults`` key raises ``ValueError`` (was ``KeyError``).

Internals
`````````
* The vendored fallback ``Headers`` class is now ``httpx2`` v2.16.0's (was ``httpx`` v0.28.1's).


Version 3.39.0
-------------------
2026-10-26

Added
`````
* Command line arguments that take a job (a joblist, ``--test``, ``--test-differ``, ``--dump-history``,
  ``--delete``, ``--delete-snapshot``, ``--change-location`` etc.) also select it by its ``name``. See :ref:`here
  <job_subset>`.
* New ``ignore_incomplete_reads`` job directive for ``url`` jobs: ignores the error raised when the server closes the
  connection before sending the complete response. See :ref:`here <ignore_incomplete_reads>`.
* New ``reply_to`` sub-directive of the ``email`` reporter, setting the ``Reply-To`` header of the email.
* New ``--enable`` and ``--disable`` command line arguments, which set a job's ``enabled`` directive.
  They rewrite the jobs file, so all its remarks are lost. See :ref:`here <enable_disable>`.
* New ``stderr`` directive for ``command`` jobs: ``ignore`` (the default), ``forward``,
  ``fail`` and ``stdout`` to handle the command's standard error output. See :ref:`here <stderr>`.
* New ``treat_new_as_changed`` job directive (for backward compatibility): reports a new job as changed, with its
  content shown as a diff from empty content, so that its differ and ``diff_filters`` apply from the first run. See
  :ref:`here <treat_new_as_changed>`.
* Better backward compatibility: the legacy ``useragent``, ``browser`` and ``wait_for`` directives of ``navigate``
  jobs are translated into a ``User-Agent`` header, ``use_browser`` and ``wait_for_selector`` (``wait_for`` used to
  fail the job), and the legacy ``mattermost`` reporter runs as a ``webhook`` one with Markdown; all print a
  deprecation warning. See :ref:`here <upgrading>`.

Changed
```````
* A job selected by URL/command (or name) that matches more than one job is now an error listing the jobs matched,
  instead of silently selecting the first one; select the job by its index number instead.
* The ``html2text`` filter's ``lynx`` method (for backward compatibility) no longer fails the job: it runs the default
  method instead (ignoring ``lynx``'s options) and prints a deprecation warning.

Fixed
`````
* A job selected more than once in a joblist (e.g. a new job selected with ``--prepare-jobs``, which also adds the new
  jobs) ran more than once.
* The debug log reported a negative number of disabled jobs.
* The ``ntfy`` reporter published only the first job of a report, raising ``RuntimeError: Cannot reopen a client
  instance, once it has been closed.`` on the second one (or a ``NameError`` if ``httpx`` is not installed). A failed
  publication no longer prevents the other jobs from being published.
* The ``ntfy`` reporter no longer adds an "Open URL" action to the messages of ``command`` jobs.
* With the same ``RuntimeError``, the ``ifttt`` reporter sent only the first job of a report, and the ``webhook`` (as
  well as the deprecated ``slack`` and ``mattermost``) and ``discord`` reporters only the first part of a report too
  long for one message.
* On the first run, legacy jobs, configuration and hooks files are now also found and copied from the legacy
  platform-specific configuration directory (e.g. ``~/.config/urlwatch`` on Linux), and not only from
  ``~/.urlwatch``.
* The deprecated ``shell`` reporter (for backward compatibility) crashed with ``KeyError: 'max_message_length'``; it now
  pipes the report to its command's standard input.
* The deprecated ``slack`` reporter (for backward compatibility) was silently ignored; it now runs as a ``webhook``
  reporter.
* The ``run_command`` reporter did not set the documented ``WEBCHANGES_CHANGED_JOBS_JSON`` environment variable; it
  now holds the directives of the jobs reported on.
* The subject (or title) of a report with a single change read "1 changes" instead of "1 change".
* Jobs with the deprecated ``navigate`` directive failed when run with "Directive 'navigate' is deprecated with
  Playwright", although the directive was translated into ``url`` and ``use_browser: true``.
* Rewriting the jobs file (with ``--add``, ``--delete`` or ``--change-location``) dropped the directives set to false
  or 0, such as ``enabled: false`` or ``contextlines: 0``.
* ``--delete`` and ``--change-location`` crashed with ``EOFError`` at their confirmation prompt when no input was
  available (e.g. ``--change-location`` run by ``cron``, or standard input redirected from the null device, which
  Windows reports as a terminal); they now leave the jobs file unmodified.


Version 3.38.0
-------------------
2026-10-25

⚠ Breaking Changes
``````````````````
* Removed support for Python 3.11. Reminder: older Python versions are supported for 3 years after being obsoleted by
  a new major release; as Python 3.13 was released on 7 October 2024, support for Python 3.12 will be removed on or
  after 7 October 2027.
* Retired the ``empty_as_transient`` job directive, introduced in version 3.37.0, in favor of the new and more
  extensive ``empty_as_error`` which is more descriptive (see below). See :ref:`here <empty_as_error>`.

Added
`````
* Support for Python 3.15, including its free-threaded build 3.15t (some optional dependencies may not support either
  yet; the ``deepdiff`` extras install ``deepdiff`` 8.x there). On Windows, installing on Python 3.15 requires an extra
  step; see :ref:`here <install_windows>`.
* New ``empty_as_error`` job directive: treats an empty response or output, or one that the filters leave empty, as a
  transient error, so that a flaky site or command no longer reports its content disappearing and then reappearing.
  Suggested by `Marcos Alano <https://github.com/mhalano>`__ in `#169
  <https://github.com/mborsetti/webchanges/issues/169>`__ and `#195
  <https://github.com/mborsetti/webchanges/issues/195>`__. See :ref:`here <empty_as_error>`.
* New ``tags`` job directive and ``--tags`` command line argument: group jobs, and run only those having any of the
  tags listed (e.g. ``webchanges --tags personal,team``). See :ref:`here <tags>` and :ref:`here <tags_cli>`.
* A reporter can now be configured more than once and, with the new ``tags`` reporter directive, be restricted to the
  jobs having certain tags, e.g. to send different jobs to different email addresses. See :ref:`here
  <multiple_reporters>` and :ref:`here <reporter_tags>`.
* New ``!env`` YAML tag: inserts environment variables (``${VAR}`` or ``${VAR:-default}``) into any string value of
  the jobs and configuration files, e.g. to keep secrets out of them. Suggested by `Marcos Alano
  <https://github.com/mhalano>`__ in `#99 <https://github.com/mborsetti/webchanges/issues/99>`__. See :ref:`here
  <environment_variables>`.
* New ``jobs`` and ``hooks`` configuration directives: set the jobs and hooks files to use instead of the default ones,
  so that ``--jobs`` and ``--hooks`` no longer need to be typed at every run. Requested by `drws
  <https://github.com/drws>`__ in `#174 <https://github.com/mborsetti/webchanges/issues/174>`__. See :ref:`here
  <config_jobs>`.
* The ``--jobs`` and ``--hooks`` command line arguments now also accept a directory, standing for all the ``*.yaml``
  or ``*.py`` files in its tree. See :ref:`here <cli_jobs>`.
* New ``xmltojson`` and ``xmltoyaml`` filters: convert XML (e.g. an API response or a feed) to JSON or YAML, so that
  changes are reported as readable keys and values. See :ref:`here <xmltojson>` and :ref:`here <xmltoyaml>`.
* New ``markdown_extras`` job directive: sets the extras of the ``markdown2`` library used to render Markdown as HTML
  in reports. See :ref:`here <markdown_extras>`.
* The ``html2text`` filter now decodes HTML returned inside a JSON string, so that its Unicode escape sequences are no
  longer reported verbatim. See :ref:`here <html2text>`.
* New ``hook_data`` job directive: passes any data from a job to the custom Classes in ``hooks.py`` that it uses, so
  that one Class can serve many jobs. See :ref:`here <hook_data>`.
* New ``compact`` sub-directive of the ``format-json`` filter: removes all unnecessary whitespace. See :ref:`here
  <format-json>`.

Changed
```````
* Markdown emphasis markers within a word are no longer rendered as emphasis in HTML reports: ``snake_case_name`` is
  now shown as written. To reinstate it, use the new ``markdown_extras`` job directive with ``middle-word-em: true``.
  See :ref:`here <markdown_extras>`.
* The error reported when an optional package cannot be imported is now the same everywhere: it names what needs the
  package and the command to install it (e.g. ``uv pip install --upgrade webchanges[pdf2text]``). The ``email`` and
  ``xmpp`` reporters now report a missing ``keyring`` package as such, instead of as a missing password. See
  :ref:`here <optional_packages>`.
* The ``jq`` filter is now also available on Windows. See :ref:`here <jq>`.
* On Windows, the ``stdout`` reporter now displays colors natively, and ``colorama`` is no longer a requirement.
* ``css`` and ``xpath`` filters: ``selector`` and ``path`` respectively are no longer required when ``exclude`` is
  specified, which then removes elements from the whole document. See :ref:`here <css>` and :ref:`here <xpath>`.
* ``ai_google`` differ: the summary of a transient API error (HTTP 429 or 503) that persists now states how many
  retries were made and for how long. See :ref:`here <ai_google_diff>`.
* The sub-directives of ``job_defaults`` in the configuration file are renamed after the job kind they apply to, so
  that they can no longer be mistaken for the job directives of the same name: ``all_jobs``, ``url_jobs``,
  ``browser_jobs`` and ``command_jobs``. The previous ``all``, ``url``, ``browser`` and ``command`` (and the older
  ``shell``) continue to work unchanged. Suggested by `drws <https://github.com/drws>`__ in `#173
  <https://github.com/mborsetti/webchanges/issues/173>`__. See :ref:`here <job_defaults>`.
* A header or cookie set to null (no value) in the ``headers`` or ``cookies`` directive of a job, or of ``url_jobs`` or
  ``browser_jobs`` in ``job_defaults``, now removes the one of the same name set in ``job_defaults``, which is then not
  sent; previously, it was sent with the value ``None``. See :ref:`here <headers>` and :ref:`here <cookies>`.

Deprecated
``````````
* The ``remove-duplicate-lines`` filter, inherited from :program:`urlwatch`: use ``remove_repeated`` with
  ``adjacent: false``, which does the same. See :ref:`here <remove_repeated>`.
* The ``title`` sub-directive of the ``gotify`` reporter: use ``subject`` (see Fixed, below). See :ref:`here
  <gotify>`.

Fixed
`````
* The ``retries`` job directive, introduced in version 3.13, had no effect. It now retries connection errors, timeouts
  and transient HTTP errors, waiting as requested by the server or with an exponential backoff. Reported by `101Dude
  <https://github.com/101Dude>`__ in `#196 <https://github.com/mborsetti/webchanges/issues/196>`__. See :ref:`here
  <retries>`.
* The ``ignore_dh_key_too_small`` job directive made every HTTPS request fail with ``http_client: httpx`` (the
  default), and had no effect with ``http_client: requests`` and version 2 of ``urllib3``. See :ref:`here
  <ignore_dh_key_too_small>`.
* On Linux and macOS, :program:`webchanges` could be killed without reporting any error (exit code 141) when a server
  closed the connection, e.g. while sending an ``email`` report.
* An HTTP 304 (Not Modified) response received in the run following a failed one overwrote the snapshot with empty
  data, causing a spurious change report at the next run (only servers replying 304 to unconditional requests were
  affected).
* ``--rollback-database`` deleted the snapshots before asking for confirmation, regardless of the answer, and displayed
  a wrong count; it also rejected Unix timestamps with a fractional part. See :ref:`here <rollback-database>`.
* With multiple jobs files, ``--add``, ``--delete`` and ``--change-location`` saved all the jobs into the first file,
  duplicating those of the other files. They now ask to select a single file with ``--jobs``. See :ref:`here
  <cli_jobs>`.
* A ``headers`` directive set in ``job_defaults`` for one job kind leaked into jobs of other kinds. See :ref:`here
  <job_defaults>`.
* With multiple jobs files, the order in which they were combined, and with it the jobs' index numbers, could change
  from run to run. See :ref:`here <cli_jobs>`.
* The ``email`` reporter (``smtp`` method) and ``--smtp-login`` waited forever for an unresponsive server (they now
  time out after 60 seconds), and could fail with ``STARTTLS extension not supported by server`` when the computer's
  own hostname was slow to look up. See :ref:`here <smtp>`.
* ``use_browser: true`` jobs: a proxy without credentials was sent with the username and password ``None``, and one
  without a port was ignored; credentials are now also percent-decoded. See :ref:`here <proxy>`.
* Without ``httpx`` installed, ``http_client: httpx``, the ``image`` differ and the AI summaries failed with an obscure
  ``AttributeError``: the ``image`` differ now falls back to ``requests`` or ``curl_cffi``, and the others report that
  they require ``httpx``. See :ref:`here <http_client>`.
* Reports of transient HTTP errors in ``url`` jobs (without ``use_browser: true``) and ``command`` jobs contained a
  full Python traceback instead of just the error message.
* ``use_browser: true`` jobs: ``ignore_http_error_codes`` did not suppress transient HTTP errors (status codes 429,
  500, 502, 503, 504 and the synthetic 999). See :ref:`here <ignore_http_error_codes>`.
* A job with both the ``url`` and ``command`` directives, which are mutually exclusive, is now rejected instead of
  being run as a ``command`` job.
* The ``remove_repeated`` filter with ``adjacent: true`` (the default) removed a line contained within the preceding
  one when it had also appeared earlier. See :ref:`here <remove_repeated>`.
* The ``gotify`` reporter flagged its documented ``subject`` sub-directive as unrecognized, while ignoring the
  ``title`` one in the default configuration. See :ref:`here <gotify>`.
* The bundled JSON Schemas, used by editors to validate and autocomplete the jobs and configuration files, flagged
  valid files as invalid (e.g. filters without sub-directives or with their default sub-directive given directly,
  some job directives, and reporters missing a sub-directive) and offered job directives that do not exist.
* The ``xmpp`` reporter raised an ``AttributeError`` when the ``keyring`` package is not installed and no
  ``insecure_password`` is set. See :ref:`here <xmpp>`.
* ``--detailed-versions`` crashed when Playwright is installed but ``psutil`` is not.
* The deprecation warning of the ``striplines`` filter named it ``strip_each_line``.
* With ``max_tries``, the first error reported was flagged as a repeated one, so that with ``suppress_repeated_errors:
  true`` it was never reported (yet its end was). See :ref:`here <max_tries>`.
* A job whose first run(s) failed was reported as changed (from no data) instead of new when it first succeeded.
* The ``telegram`` reporter mangled code blocks (e.g. the traceback of a differ error), could send a code block split
  across messages in a message longer than Telegram's maximum, and merged a line too long for one message with the
  following one. See :ref:`here <telegram>`.

Internals impacting hooks.py
````````````````````````````
* ``FilterBase.raise_import_error()``, ``DifferBase.raise_import_error()`` and ``ReporterBase.raise_import_error()``
  now also accept the ``ImportError`` itself and an optional ``extra`` argument (the extra that installs the package),
  and raise the standard error described above; the new ``webchanges.util.missing_dependency()`` returns it for other
  code.
* Removed the unused ``webchanges.util.lazy_import()`` and ``webchanges.util.import_optional_dependency()``: import
  the package inside the function that needs it, with ``missing_dependency()`` for its ``ImportError``.

Internals
`````````
* Faster start-up: optional packages are imported only by the code that uses them (importing a run's modules went
  from about 1.5 s to 0.45 s on Python 3.14), and on Python 3.15 the modules declare ``__lazy_modules__`` (`PEP 810
  <https://peps.python.org/pep-0810/>`__) to defer their other imports until first needed.
* CI: restored the CodeQL analysis step, mistakenly removed in version 3.34.2, and made the Redis storage tests
  actually run; the workflow token is now read-only except in the deploy job, and test jobs time out after 30 minutes.
* Testing: Python 3.15 and 3.15t replace 3.11 and 3.14t in the CI test matrix (and 3.15 replaces 3.11 in ``tox``), a
  failing CI test job no longer cancels the others, and ``jq`` is also tested on Windows and free-threaded Python.
* Testing: a new test checks that the code, the bundled JSON Schemas and the documentation agree on the filters, job
  directives and configuration directives.
* Testing: new tests of the classification of each run (new, changed, error, etc.) over consecutive runs, of the
  ``httpx``, ``requests`` and ``curl_cffi`` HTTP clients giving the same results, and of the ``telegram`` reporter's
  escaping and splitting into messages.
* CI: before publishing, the deploy job checks that the release tag matches ``__version__`` and the top section of
  ``CHANGELOG.rst``, which must be dated.
* CI: the test suite no longer runs twice for a release push (branch and tag) or for a pull request's branch (push and
  pull request).
* CI: removed the unconfigured ClusterFuzzLite workflow, which failed on every pull request.
* tox: the ``pre-commit`` environment runs ``pre-commit autoupdate`` before the hooks.
* Updated the vendored copy of ``packaging`` from v26.2 to v26.3.
* Code modernized for Python 3.12 and newer (PEP 695 syntax), and the optional-import fallbacks hidden from the type
  checker for a clean ``ty`` run.


Version 3.37.0
-------------------
2026-08-02

Added
`````
* New ``connect_over_cdp`` job directive for browser (``use_browser: true``) jobs: attach to an already-running
  Chromium browser over the Chrome DevTools Protocol instead of using Playwright to launch a new browser instance
  (``true`` attaches to the default endpoint ``ws://127.0.0.1:58489/devtools/browser``; a ``ws://`` URL string attaches
  to that endpoint). Allows the monitoring of websites that block other forms of access except for a "real" user's own
  browser. Can be used with a Chrome browser you launched yourself with ``--remote-debugging-port``, to attach to a
  remote browser, or to share a logged-in session across jobs. All such jobs run on a single dedicated worker thread, so
  each unique endpoint requires manual browser authorization only once per run, and the connection is cached for the
  lifetime of the run (set the environment variable ``WEBCHANGES_BROWSER_CDP_CACHE=0`` to disable caching). See
  :ref:`here <connect_over_cdp>`.
* New ``between`` filter: extracts the block of lines sitting between a line matching the ``start`` regular
  expression and one matching the ``end`` regular expression (the two delimiting lines themselves are discarded;
  omitting ``start`` extracts from the first line, omitting ``end`` to the last). Useful for clipping a section out
  of log files, server-status pages, or any text delimited by recognizable markers. See :ref:`here <between>`.
* ``deepdiff`` differ: new ``cutoff_distance_for_pairs``, ``cutoff_intersection_for_pairs`` and
  ``threshold_to_diff_deeper`` sub-directives to tune when DeepDiff pairs up changed items (or dictionaries) and
  compares them in depth rather than reporting the whole object as replaced. See :ref:`here <deepdiff_diff>`.
* New ``same_site_delay`` job directive for ``url`` and browser (``use_browser: true``) jobs: when an earlier job in
  the list already targets the same site (network location), the job waits this many seconds before retrieving its
  URL, staggering requests that could otherwise hit the same site at the same instant and risk being rate-limited or
  blocked. The first job for a given site is never delayed, and jobs without the directive are never delayed. It can
  be set on an individual job or, for all jobs, through ``job_defaults``. See :ref:`here <same_site_delay>`.
* ``ai_google`` differ: transient Google AI API errors are now retried automatically instead of immediately failing
  the summary: an HTTP 429 (rate limit) is retried one second after the delay requested by the server (the extra
  second covers the server truncating its requested delay to whole seconds), and an HTTP 503 (service unavailable)
  after a fixed 45 seconds, until the cumulative time spent waiting would exceed 244 seconds.
* ``command`` jobs: when :program:`webchanges` is run verbosely (``-v``, ``-vv`` or ``-vvv``), the matching verbosity
  flag is now passed on to any Python interpreter invoked by the command, so that the script's own logging shows up
  alongside that of :program:`webchanges` (e.g. when running ``webchanges -vv``, a job with ``command: python
  summarize.py`` is run as ``python summarize.py -vv``). The flag is added at the end of the invocation, where the
  script being run will see it, and a verbosity flag you wrote yourself is never removed or lowered. Note that a
  Python script which does not accept a ``-v`` argument may now fail when :program:`webchanges` is run verbosely
  (including with ``--log-file``, which implies ``-v``). See :ref:`here <python_command_verbosity>`.
* New ``version_check`` configuration setting: set its ``enabled`` sub-directive to ``false`` in ``config.yaml`` to
  disable the check against PyPi for a newer release of :program:`webchanges` whose result appears in report footers
  (e.g. for air-gapped machines or installations managed by a package manager). The ``--check-new`` command line
  argument always queries PyPi, regardless of this setting. See :ref:`here <config_version_check>`.

Changed
```````
* ``deepdiff`` differ: now always reports the individual nested values that changed instead of, in certain
  circumstances, dumping the entire before-and-after contents of a changed dictionary or list item (e.g. a ~750-line
  report for what was in essence a 3-line change). This is achieved by defaulting the deepdiff library's pairing and
  recursion thresholds (see the new sub-directives above) to always compare changed objects in depth, which is almost
  always what is wanted given that the two snapshots being compared come from the same source and are near-identical;
  the library's own, less thorough, defaults can be restored via the new sub-directives should runs with very large
  changed lists become too slow.
* ``command`` jobs: the command's standard input is now connected to the null device, so a command that unexpectedly
  prompts for input (e.g. Python's ``input()``) reads end-of-file and exits with a reported error instead of hanging
  the run forever waiting for keyboard input that will never arrive.
* ``wdiff`` differ: when diffing Markdown text, bold (``**``) and strikethrough (``~~``) markers are now tokenized
  separately, so a change to a word inside an emphasized phrase no longer reports the unchanged markers as part of
  the change (e.g. ``**one flower**`` becoming ``**two flowers**`` is now reported as
  ``**[-one-] {+two+} [-flower-] {+flowers+}**``).
* The check for a newer release of :program:`webchanges` on PyPi (whose result appears in report footers and in the
  output of ``--check-new``) has been reworked: the answer is now cached on disk for 24 hours, so repeated runs no
  longer query PyPi every time (``--check-new`` still always queries); the most recent answer is reused when PyPi is
  unreachable; the query is now made with the Python standard library and therefore also works when ``httpx`` is not
  installed.
* ``--delete-snapshot``: the snapshot listing shown before confirming deletion now includes the size of each snapshot.

Deprecated
``````````
* The ``empty-diff`` configuration setting (under ``display``) is now formally deprecated: a deprecation warning is
  issued at startup when it is set to ``true``. It has long been superseded by the ``additions_only`` job directive.

Fixed
`````
* ``suppress_repeated_errors`` job directive: a job failing repeatedly with the same error was reported on every run
  instead of only the first time, as the check was unreachable code (regression introduced in version 3.34.0).
  Reported by `Manu <https://github.com/m3nu>`__ in `#189 <https://github.com/mborsetti/webchanges/issues/189>`__.
* ``suppress_error_ended`` job directive: it was never consulted (since its introduction in version 3.34.0), so the
  "error ended" notification was sent even when the directive was set to ``true``.
* ``--test``: the report of a job that ends in an error now contains the full error detail (e.g. for a ``command``
  job, the failed subprocess's stderr, or a traceback); it previously showed only the exception's one-line message
  (e.g. ``Command '...' returned non-zero exit status 1.``).

Internals impacting hooks.py
````````````````````````````
* ``JobBase.unserialize()`` no longer modifies the dict it is given: the backwards-compatibility migrations it
  applies (e.g. rewriting ``kind: shell`` to ``kind: command``, converting ``diff_tool`` to ``differ`` etc.) now
  operate on a copy and no longer corrupt the original.

Internals
`````````
* Updated vendored ``typeguard`` (used as a fallback for type-checking job directives and configuration keys when the
  optional ``typeguard`` dependency is unavailable) from v4.5.1 to v4.6.0.
* The configuration loaded from an empty configuration file (or one without ``job_defaults``) was the shared default
  configuration object itself rather than a copy of it, so a later modification of the loaded configuration (e.g.
  from ``hooks.py``) would silently corrupt the defaults for the rest of the run. The defaults are now deep-copied.


Version 3.36.1
-------------------
2026-04-27

Fixed
`````
* Configuration loading no longer fails with ``NameError: name '_ConfigDisplay' is not defined`` (or similar) when
  an obsolete version of ``typeguard`` (<4.5) is found installed.
* ``--edit-jobs``, ``--edit-config``, ``--edit-hooks``, and ``--detailed-versions`` now run without loading the
  configuration, jobs, and hooks files, so a malformed file no longer prevents launching the editor or the version
  listing from being shown.
* Improved output of ``--detailed-versions``, especially when ``packaging`` is available.

Internals
`````````
* GitHub Release notes are now published in Markdown (``RELEASE.md``), auto-generated from ``RELEASE.rst`` by a
  pre-commit hook.
* Updated vendored ``packaging.version`` (used as a fallback when the optional ``packaging`` dependency is unavailable)
  from v24.2 to v26.2.


Version 3.36.0
-------------------
2026-04-26

Added
`````
* Values of job directives and configuration keys are now type-checked when starting **webchanges**. If a value is of
  the wrong type (e.g. a string where a boolean is expected), this will be shown at launch with a clear error instead
  of failing later during execution.
* New JSON Schemas for ``config.yaml`` and ``jobs.yaml`` are deployed next to those files, so editors that consume
  schemas from the same directory can offer autocompletion and validation. ``config.schema.json`` is written next to
  ``--config``, and ``jobs.schema.json`` next to the first ``--jobs`` file.

  - Note that while some editors automatically use them, others (e.g. VS Code) require the line
    ``# yaml-language-server: $schema=config.schema.json`` to be inserted at the top of a config file, and the line
    ``# yaml-language-server: $schema=jobs.schema.json`` at the top of a jobs file and repeated after every ``---``
    separator (i.e. each individual job entry starts with it).

* ``--test-reporter <name>`` combined with a positional joblist now overrides the configured reporters: the listed
  jobs are fetched, filtered, and diffed against the snapshot database, and the resulting report is sent to the
  named reporter only (other reporters do not fire). Snapshots are not saved (read-only). Without a joblist,
  ``--test-reporter`` continues to send a dummy report to the named reporter as before.

Changed
```````
* The ``additions_only`` job directive now accepts a numeric ratio in ``[0, 1]`` (interpreted as the **minimum
  fraction of the original content that must remain** before the deletion-safeguard warning is triggered) in addition
  to a boolean. ``true`` remains equivalent to ``0.25`` (the historical default — warn when 25% or less of the
  original content remains, i.e. 75% or more has been removed). The directive also accepts the string
  ``"disable_safeguard"`` to keep additions-only filtering active while never showing deletions, even on a full
  wipe. ``false`` continues to disable additions-only filtering entirely. The diff safeguard message has been
  rephrased and now reports the actual remaining percentage (e.g. "only 45% of the original content remains").
* ``webchanges --list --verbose`` will now also display the internal ``guid`` value.
* ``webchanges --errors`` now honors a "joblist" of positional ``JOB(S)`` arguments (job index numbers and/or
  URLs/commands), restricting the error check to those jobs only. Without a joblist, all enabled jobs are checked
  as before.
* New ``-vvv`` (verbose level 3) command line argument to set the log level to Python's ``NOTSET`` for maximum
  verbosity.

Internals
`````````
* Fixed packaging so that the ``webchanges(1)`` man page is actually generated and installed.
* Improved testing and code coverage (work in progress).


Version 3.35.0
-------------------
2026-04-25

Added
`````
* New ``curl_cffi`` option for the ``http_client`` job directive, using the `curl_cffi
  <https://github.com/lexiforest/curl_cffi>`__ library to wrap libcurl-impersonate. This replays real browser TLS
  fingerprints (Chrome, Firefox, Safari, Edge) at the wire level, enabling retrieval of pages behind Cloudflare,
  Akamai, and similar bot-walls that fingerprint the TLS handshake (JA3) or HTTP/2 ``SETTINGS`` frame, without
  needing a full headless browser job.
* New ``impersonate`` job directive controlling the browser TLS fingerprint used by the ``curl_cffi`` HTTP client
  (e.g. ``chrome``, ``chrome124``, ``safari17_0``, ``firefox133``). Defaults to ``chrome``. Ignored by the
  ``httpx`` and ``requests`` backends.
* New ``fingerprints`` job directive for advanced low-level TLS/HTTP fingerprint overrides with the ``curl_cffi``
  HTTP client. Accepts a mapping with optional ``ja3``, ``akamai``, and ``extra_fp`` keys, forwarded verbatim to
  ``curl_cffi``. See the `curl_cffi customization documentation
  <https://curl-cffi.readthedocs.io/en/latest/impersonate/customize.html>`__ for details. Ignored by the ``httpx``
  and ``requests`` backends.
* New ``http_version`` job directive to pin the HTTP protocol version (``v1``, ``v2``, ``v2tls``,
  ``v2_prior_knowledge``, ``v3``, ``v3only``) when using the ``httpx`` or ``curl_cffi`` HTTP clients. ``httpx``
  supports ``v1`` and ``v2`` (the latter requires the ``h2`` package); ``curl_cffi`` supports all values.
* New HTTP client selection logic. While **webchanges** installs ``httpx``, the program will work in in environments
  where ``httpx``  has been uninstalled by falling back to ``requests`` or ``curl_cffi``, enabling custom lightweight
  installs.
* The ``initialization_url`` job directive now works for all ``url`` jobs (not only those with
  ``use_browser: true``). A ``GET`` request is made to the initialization URL within the same session; cookies
  received are automatically carried over to the main request.
* The ``use_browser`` job directive now accepts a browser name string in addition to a boolean. Supported values
  any value starting with ``chrome`` or ``msedge`` (e.g. ``chrome``, ``chrome-beta``,  ``msedge-dev``), ``firefox``, or
  ``webkit``, or. ``true`` continues to mean the ``chrome`` channel.
* A (fairly good) AI-generated high-level architectural overview of **webchanges** is available on `DeepWiki
  <https://deepwiki.com/mborsetti/webchanges>`__.

Internals
`````````
* The ``requests`` and ``curl_cffi`` HTTP client backends now use session objects (``requests.Session`` and
  ``curl_cffi.requests.Session``) for connection reuse and automatic cookie persistence across initialization and
  main requests.

Fixed
`````
* A report will now be created for jobs initialized with ``--prepare-jobs`` when  ``display``  > ``new`` configuration
  has a ``true`` value.


Version 3.34.2
-------------------
2026-03-21

Fixed
`````
* Files missing in PyPi installation.

Version 3.34.1
-------------------
2026-03-13

⚠ Breaking Changes
```````````````````
* Newly added ``utf-8`` sub-directive of ``smtp`` ``email`` reporter is now called ``utf_8`` (with an underscore) due to
  Python TypedDict class limitation, but will have backward-compatibility for at least 12 months.

Changed
```````
* ``telegram`` reporter will now look for the environment variable ``TELEGRAM_BOT_TOKEN`` if no token is defined in the
  configuration (i.e. ``bot_token`` is missing or has a ``null`` value).

Fixed
`````
* Regression: Rejecting ``ignore_cached`` job directive  (reported by `Marcos Alano <https://github.com/mhalano>`__
  in issue `#153 <https://github.com/mborsetti/webchanges/issues/153>`__).
* Rejecting ``http_credentials`` job directive in certain circumstances with URL jobs with ``browser: true``.

Internals impacting ``hooks.py``
````````````````````````````````
* Broken up huge files into smaller, more manageable ones. If you are importing from **webchanges**, the location of
  certain classes may have changed.

Internals
`````````
* Increased amount of free memory required before running URL jobs with ``use_browser: true`` (i.e. Playwright)
  in parallel to 800 MiB.


Version 3.34.0
-------------------
2026-02-10

Added
``````
* New reporter ``github_issue`` creates a GitHub issue for changes detected.

  - Kindly contributed by `Dmitry Vasiliev <https://github.com/swimmwatch>`__ in `#105
    <https://github.com/mborsetti/webchanges/issues/105>`__.
  - Implemented as a GitHub Action ``webchanges-action`` available `here
    <https://github.com/swimmwatch/webchanges-action>`__.

* The ``wdiff`` filter now handles ``html`` text.
* New ``suppress_error_ended`` and ``suppress_errors``` Job sub-directives to control error notifications job-by-job.

  - Suggested by `Marcos Alano <https://github.com/mhalano>`__ in `#101
    <https://github.com/mborsetti/webchanges/issues/101>`__.

* New ``ntfy`` reporter to support `ntfy <https://ntfy.sh>`__ (pronounced _notify_), an open-source fee simple
  HTTP-based `pub-sub <https://en.wikipedia.org/wiki/Publish%E2%80%93subscribe_pattern>`__ notification service (also
  for upstream compatibility).
* Filters ``execute`` and ``shellpipe`` now have an ``escape_characters`` sub-directive to automatically escape Windows
  command caracters (e.g. ``%`` becomes ``%%``, ``!`` becomes ``^!``, etc.).

Fixed
`````
* All databases, keep-alive connections, and underlying SSL sockets are now closed correctly before exit. Fixes the
  ``ResourceWarning: unclosed database`` and ``ResourceWarning: <ssl.SSLSocket>`` messages when run with environment
  variable ``PYTHONWARNINGS=all``.


Version 3.33.0
-------------------
2026-01-31

Added
`````
* ``ai_google`` differ has new ``thinking_level`` and ``media_resolution`` sub-directives.
* ``command`` differ has a new ``context_lines`` sub-directive for commands starting with wdiff for backwards
  compatibility (but use the built-in ``wdiff`` differ instead).
* Jobs now have ``suppress_error_ended`` and ``suppress_errors`` sub-directives to control error reporting.

Changed
```````
* ``ai_google`` differ is no longer considered BETA.
* Improved logging for the ``evaluate`` directive in URL Jobs with ``browser: true``.
* ``--dump-history JOB`` command line argument will now match any job, even one that is not in the ``--jobs`` file.

Fixed
`````
* Regression: ``http_ignore_error_codes`` not being applied to ``TransientHTTPError`` Exceptions such as '429 Too Many
  Requests' (issue `#119 <https://github.com/mborsetti/webchanges/issues/119>`__).
* ``http_credentials`` directive not being applied to URL jobs with ``browser: true`` and ``user_data_dir``.
* When running with command line argument ``-vv``, browser pages will open with DevTools open.
* Problem parsing Playwright exceptions in BrowserJob class retrieve method  (issue #`141
  <https://github.com/mborsetti/webchanges/issues/141>`__)..

Internals for ``hooks.py``
``````````````````````````
* The BrowserJob class' ``retrieve`` method has been modularized, and exposes ``response_handler`` (a callable which
  replaces the built-in page.goto() directive), ``content_handler`` (a callable which replaces the built-in content
  extractor from the Page),  and ``return_data`` (a callable which replaces all of the built-in functionality after
  the browser is launched).`

Internals
`````````
* Code type checking is now performed using ``ty`` instead of ``mypy``.
* Improved logging and the saving of snapshots when a browsing error is encountered for URL jobs with ``browser: true``.
* Use ``uv`` to build PyPi distributable.


Version 3.32.0
-------------------
2025-11-16

⚠ Breaking Changes
```````````````````
* Removed support for Python 3.10. As a reminder, older Python versions are supported for 3 years after being obsoleted
  by a new major release.

Added
`````
* Support for Python 3.14t (free-threaded, GIL-free). Please note that while **webchanges** now supports free-threaded
  Python, certain optional dependencies do not (currently, these are ``playwright`` and ``jq``).

Fixed
`````
* Fixed regression in error handling leading to interpreting errors as empty responses causing diffs to be be sent out.
  Reported in #`104 <https://github.com/mborsetti/webchanges/issues/104>`__.

Internals
`````````
* Implemented testing for Windows (in addition to Linux and macOS).
* Implemented testing for Python 3.14t (free threading / GIL-free).
* Additional code security improvements.
* Removed Gemini Github Actions workflows (beta trial).
* In URL jobs, the ``TransientHTTPError`` Exception will be raised when a transient HTTP error is detected, paving the
  way for a new ``ignore_transient_error`` directive (not yet implemented) requested in #`119
  <https://github.com/mborsetti/webchanges/issues/119>`__.

  The following HTTP response codes are considered to be transient errors:

    - 429 Too Many Requests
    - 500 Internal Server Error
    - 502 Bad Gateway
    - 503 Service Unavailable
    - 504 Gateway Timeout

  For jobs with ``browser: true``, browser errors starting with ``net::`` and corresponding to the range 100-199
  (Connection related errors) are also considered to be transient (full list at
  https://source.chromium.org/chromium/chromium/src/+/main:net/base/net_error_list.h).


Version 3.31.4
------------------
2025-10-25

Reminder
````````
Older Python versions are supported for 3 years after being obsoleted by a new major release. As Python 3.10 was
released on 24 October 2022, the codebase will be streamlined by removing support for Python 3.10 on or after 24
October 2025.

Added
`````
* Support for Python 3.14.

Fixed
`````
* Fixed ``deepdiff`` differ to handle text strings correctly (e.g. when an API typically returning JSON starts
  returning an error in HTML).

Internals (impacting hooks.py)
``````````````````````````````
* In the ``Differ`` Class' ``process`` method, the ``report_kind``'s value ``text`` has been renamed ``plain`` for
  clarity and to align with IANA's media type nomenclature for different types of text.

Internals (other)
`````````````````
* Implemented testing for Python 3.14.
* Implemented OpenSSF Scorecard and improved code security.
* Enabled additional ``ruff check`` linters and improved code quality.


Version 3.31.3
------------------
2025-09-24

Reminder
````````
Older Python versions are supported for 3 years after being obsoleted by a new major release. As Python 3.10 was
released on 24 October 2022, the codebase will be streamlined by removing support for Python 3.10 on or after 24
October 2025.

Fixed
`````
* Certain job Exceptions would fail with a yaml Exception.

Internals
`````````
* Removed non-unique elements in pyproject.toml's classifiers,
* Updated run-gemini-cli to fix GitHub error.
* Fixed pre-commit.ci failing checks on new PRs.


Version 3.31.2
------------------
2025-09-16

Reminder
````````
Older Python versions are supported for 3 years after being obsoleted by a new major release. As Python 3.10 was
released on 24 October 2022, the codebase will be streamlined by removing support for Python 3.10 on or after 24
October 2025.

Fixed
`````
* Fixed UnboundLocalError when using new ``utf-8`` sub-directive within the ``smtp`` emailer (``email`` report).
  Reported in #`110 <https://github.com/mborsetti/webchanges/issues/110>`__.

Internals
`````````
* Removed workaround for Python 3.9, which is no longer supported.


Version 3.31.1
------------------
2025-09-14

Reminder
````````
Older Python versions are supported for 3 years after being obsoleted by a new major release. As Python 3.10 was
released on 24 October 2022, the codebase will be streamlined by removing support for Python 3.10 on or after 24
October 2025.

Added
`````
* Documented the ``deepdiff`` differ for side-effects when using ``ignore_order: true``.
* Added the ``utf-8`` configuration sub-directive within the ``smtp`` emailer (``email`` report) to enable turning off
  RFC 6531 Internationalized Email, aka SMTPUTF8 service extension, for backward compatibility with old SMTP servers.
  Requested in #`108 <https://github.com/mborsetti/webchanges/issues/108>`__.

Fixed
`````
* Fixed regresion: getting messages with deletion when the content still seems to be there. Reported in #`104
  <https://github.com/mborsetti/webchanges/issues/104>`__.
* Fixed handling of Playwright exceptions for ``browser: true`` jobs. Reported in #`106
  <https://github.com/mborsetti/webchanges/issues/106>`__.
* Fixed ``--detailed-versions`` CLI, which raised an Exception if playwright was installed but no Chromium browser was
  available.
* Fixed ``monospace: true`` in HTML reports, which was overly applied to include Comparison Type banners.
* Fixed ``deepdiff`` differ, which would not convert Markdown to HTML when needed.
* Fixed url jobs with ``no_redirects: true``, who would not report the redirect response correctly.
* Fixed ``--delete-snapshot`` CLI, which would not display the snapshot time in the timezone set for reports (if one is
  set).
* Fixed ``xpath`` filter, which would throw an Exception with an XPath ``concat()`` string function.
* Fixed default port for SMTP email to ``port: 587``, as is the correct one given the default ``starttls: true``.

Internals
`````````
* Code is now formated with ``ruff format`` instead of ``black``.
* Code is now linted with ``ruff check`` instead of ``isort`` and ``flake8`` (and its extensions).
* Packages in test environments are now installed with ``uv``.
* Experimenting with `Gemini CLI GitHub Action <https://github.com/google-github-actions/run-gemini-cli/>`__ to triage
  issues and perform pull request reviews (thanks to Google's generous free-of-charge quotas).
* Starting to implement lazy loading of packages and modules to improve startup time to execute simple command line
  arguments.


Version 3.31.0
------------------
2025-07-30

⚠ Breaking Changes
```````````````````
* Differ ``ai_google`` (BETA) now expects the API key to be in the environment variable named ``GEMINI_API_KEY`` to
  maintain consistency with the new API documentation from Google and is interoperable with Gemini CLI. The deprecated
  ``GOOGLE_AI_API_KEY`` will be read until the end of 2025.

Added
`````
* Directive ``wait_for_selector`` of URL jobs with ``browser: true`` (Playwright) can now be a list, enabling waiting
  for multiple selectors in the order given.
* Differ ``deepdiff`` has a new sub-directive ``compact`` which produces a much less wordy report in YAML and ignores
  changes of data type (e.g. "type changed from NoneType to str").
* The command-line arguments ``--jobs``, ``--config``, and ``--hooks`` feature a "smart file specification" capability.
  This allows you to provide a shorthand name for your files, and  **webchanges** will automatically search for several
  variations of that name.

Changed
```````
* Differ ``deepdiff``'s report has been improved by indenting multi-line value changes.
* Command line ``--test-job``: Improved display by adding to the report the media type (fka MIME type), ETag (when
  present) and GUID (internal identifier).
* HTML reports now treat the job directive ``note`` as Markdown.

Deprecated
``````````
* Environment variable ``GOOGLE_AI_API_KEY`` for the API key used by differ ``ai_google`` (BETA) is deprecated; use
  ``GEMINI_API_KEY`` instead.

Fixed
`````
* Job directive ``ignore_connection_errors``: Did not work as expected with the default ``httpx`` HTML client library
  (#`100 <https://github.com/mborsetti/webchanges/issues/100>`__.).
* Command line argument ``--error``: Was reporting jobs with sites returning HTTP response code 304 Not Modified as if
  they returned no data (#`102 <https://github.com/mborsetti/webchanges/issues/102>`__).
* Command line argument ``--database``: If filename was not not present in the current directory, it was not searched in
  the default database directory.
* Command line argument ``--test-job``:

  - Output is no longer colorized as if it were a diff.
  - When used in conjunction with ``--test-reporter browser`` or any other HTML reporter and the job has
    ``monospace: true``, the output now uses a monospaced font.
* Configuration ``differ_defaults``: Was not being applied correctly in certain circumstances.
* Differ ``ai_google`` (BETA): Improved reporting of upstream API errors.
* Differ ``images`` (BETA):

  - Report now includes the old image;
  - Minor fixes to the ``ai_google`` summary (ALPHA), including proper application of defaults from the config file
    and the inclusion in the footnote of the actual generative AI model used (vs. the one specified).

Internals / hooks.py
````````````````````
* GUID is now assigned to the job when it's loaded, enabling for a hook to programmatically change ``job.url``,
  ``job.user_visible_url`` and/or ``job.command`` without causing processing errors downstream.
* Jobs with a directive ``kind`` belonging to a Class defined in hooks.py, and which inherits from UrlJob, BrowserJob or
  ShellJob, were not initialized with the default configurations for the parent class (fixed).
* Updated vendored code providing httpx.Headers (when httpx is not installed) to mirror version 0.28.1.
* Updated vendored code providing packaging.versions (when packaging is not installed) to mirror version 24.2.
* Minor code fixes resulting from newly using Pyright / Pylance in the IDE.


Version 3.30.0
------------------
2025-03-29

Added
`````
* README links to a new Docker implementation which includes the Chrome browser. Generously offered by and maintained
  by `Jeff Hedlund <https://github.com/jhedlund>`__ as per `#96 <https://github.com/mborsetti/webchanges/issues/96>`__.
* New filter ``jsontoyaml`` to convert JSON to YAML, which is generally more readable in a report for humans.
* New ``yaml`` data type for the ``deepdiff`` differ (in addition to ``json`` and ``xml``).

Changed
```````
* The ``deepdiff`` differ will now try to derive the ``data-type`` (when it is not specified) from the data's media
  type (fka MIME type) before defaulting to ``json``.

Fixed
`````
* Fixed confusing warning when no default hooks.py file exists. Thanks to `Marcos Alano <https://github.com/mhalano>`__
  for reporting in `#97 <https://github.com/mborsetti/webchanges/issues/97>`__.
* The ``format-json`` filter now uses JSON text instead of plain text to report errors caused by it not receiving
  valid JSON data, to be compatible with downstream filters or differs.
* Fixed the differ ``ai_google`` (BETA), which under certain circumstances was omitting the footnote with the version
  of the GenAI model used.


Version 3.29.0
------------------
2025-03-23

⚠ Breaking Changes
``````````````````
* The differ ``command`` now requires that the ``name: command`` sub-directive of ``differ`` be specified.

Changed
```````
* The differ ``command`` now has a sub-directive ``is_html`` to indicate when output is in HTML format. Thanks to `Jeff
  Hedlund <https://github.com/jhedlund>`__ for requesting this enhancement in
  `#95 <https://github.com/mborsetti/webchanges/issues/95>`__.
* Added a tip in the documentation on how to `add bullet points
  <https://webchanges.readthedocs.io/en/stable/advanced.html#bullet-points>`__ to improve the legibility of HTML
  reports.

Fixed
`````
* Fixed reporting of errors arising from filters or reporters.
* Fixed reporting of repeated errors (i.e. when the same error occurs multiple times).
* Fixed header and colorization of the differ ``command``.


Version 3.28.2
------------------
2025-03-11

Changed
```````
* The filter ``format-json`` will no longer raise an error when it is not fed JSON data, but, to facilitate
  troubleshooting, it will report the JSONDecodeError details and the full string causing the error.
* Documentation for the ``css`` and ``xml`` filters has been split into two separate entries for ease of reference.
* Minor word editing of error messages to improve clarity.
* Various updates to the differ ``ai_google`` (BETA):

  - ``top_p`` is set to 1.0 if ``temperature`` is 0.0 (its default value) to eliminate randomness in results.
  - Wordsmitting of the default system prompt leading to small improvements.
  - The footnote now shows the model actually used vs. the one specified in the ``model`` sub-directive, useful when
    omitting the version when using an experimental version (e.g. specifying ``gemini-2.0-pro-exp`` instead of
    ``gemini-2.0-pro-exp-02-05``).

Internals
`````````
* Tested the ``image`` differ's ``ai_google`` directive (ALPHA, undocumented), which uses GenAI to summarize
  differences between two images, with the new ``gemini-2.0-pro-exp-02-05`` `experimental
  <https://ai.google.dev/gemini-api/docs/models/experimental-models#available-models>`__ and improved default system
  prompt. While the new model shows improvements by producing a plausible-sounding summary instead of gibberish, the
  summary is highly inaccurate and therefore unusable. Development paused again until model accuracy improves.



Version 3.28.1
------------------
2025-02-11

Changed
```````
* Differ ``ai_google`` (BETA) now defaults to using the newer ``gemini-2.0-flash`` GenAI model, as it performs better.
  Please note that this model "only" handles 1,048,576 input tokens: if you require the full 2M tokens, manually revert
  to using the ``gemini-1.5-pro`` model or try the newer ``gemini-2.0-pro-exp-02-05`` `experimental
  <https://ai.google.dev/gemini-api/docs/models/experimental-models#available-models>`__ one.

Fixed
`````
* Fixed bug introduced in 3.28.0 causing an execution error when loading a configuration file that does not contain
  the new directive ``differ_defaults``. Thanks `yubiuser <https://github.com/yubiuser>`__ for
  reporting this in `issue #93 <https://github.com/mborsetti/webchanges/issues/93>`__.

Internals
`````````
* When running with ``-verbose``, no longer logs an INFO message for the internal exception raised when receiving a
  an HTTP 304 status code "Not Modified".



Version 3.28.0
------------------
2025-02-11

Added
`````
* Added support for setting default differ directives in config.yaml. This is particularly useful for the ``ai_google``
  differ to specify a default GenAI model.
* Added automatic installation of the `zstandard <https://github.com/indygreg/python-zstandard>`__ library to support
  zstd (`RFC 8878 <https://datatracker.ietf.org/doc/html/rfc8878>`__) compression in ``url`` jobs using the default
  HTTPX HTTP client.

Changed
```````
* Renamed job directives ``filter`` and ``diff_filter`` to ``filters`` and ``diff_filters`` (plural nouns) to better
  reflect their list nature. The singular forms remain backward-compatible.
* Consolidated HTTP proxy configuration into a single ``proxy`` directive, replacing the separate ``http_proxy`` and
  ``https_proxy`` directives while maintaining backward compatibility.
* Improved maximum parallel executions of ``use_browser: true`` to ensuring each Chrome instance has at least 400 MB
  of available memory (or the maximum available, if lower).

Fixed
`````
* Fixed handling of "Error Ended" reports to only send them with ``suppress_repeated_errors: true``.
* Fixed error message when using job directive ``http_client: requests`` without the `requests
  <https://pypi.org/project/requests/>`__ library installed. Thanks `yubiuser <https://github.com/yubiuser>`__ for
  reporting this in `issue #90 <https://github.com/mborsetti/webchanges/issues/90>`__.
* Improved and standardized the ogic and documentation for the use of environment variables ``HTTPS_PROXY`` and
  ``HTTP_PROXY`` in proxy settings.
* Modified ``--prepare-jobs`` command line argument to append never run jobs to command line jobs (``joblist``), if
  present, rather than replacing them.

Internals
`````````
* Replaced JobBase attributes ``http_proxy`` and ``https_proxy`` with a unified ``proxy`` attribute.
* Updated JobBase attributes from singular ``filter`` and ``diff_filter`` to plural ``filters`` and ``diff_filters``.
* Removed unused JobBase attribute ``chromium_revision`` (deprecated since Pypetteer removal on 2022-05-02).



Version 3.27.0
------------------
2025-02-03

Added
`````
* Python 3.13: **webchanges** is now fully tested on Python 3.13 before releasing. However, ``orderedset``, a dependency
  of the `aioxmpp <https://pypi.org/project/aioxmpp/>`__ library required by the ``xmpp`` reporter will not install in
  Python 3.13 (at least on Windows) and this reporter is therefore not included in the tests. It appears that the
  development of this `library <https://codeberg.org/jssfr/aioxmpp>`__ has been halted.

  - Python 3.13t (free-threaded, GIL-free) remains unsupported due to the lack of free-threaded wheels for dependencies
    such as ``cryptography``, ``msgpack``, ``lxml``, and the optional ``jq``.
* New job directive ``suppress_repeated_errors`` to notify an error condition only the first time it is encountered. No
  more notifications will be sent unless the error resolves or a different error occurs. This enhancement was
  requested by `toxin-x <https://github.com/toxin-x>`__ in issue `#86
  <https://github.com/mborsetti/webchanges/issues/86>`__.
* New command line argument ``--log-file`` to write the log to a file. Suggested by `yubiuser
  <https://github.com/yubiuser>`__ in `issue #88 <https://github.com/mborsetti/webchanges/issues/88>`__.
* ``pypdf`` filter has a new ``extraction_mode`` optional sub-directive to enable experimental layout text extraction
  mode functionality.
* New command-line option ``--prepare-jobs`` to run only newly added jobs (to capture and save their initial snapshot).

Fixed
`````
* Fixed command line argument ``--errors`` to use the same exact logic as the one used when running *webchanges*.
  Reported by `yubiuser <https://github.com/yubiuser>`__ in `issue #88
  <https://github.com/mborsetti/webchanges/issues/88>`__.
* Fixed incorrect reporting of job error when caused by an HTTP response status code that is not `IANA-registered
  <https://docs.python.org/3/library/http.html#http-status-codes>`__.

Changed
```````
* Command line ``--test`` can now be combined with ``--test-reporter`` to have the output sent to a different reporter.
* Improved error reporting, including reporting error message in ``--test`` and adding proxy information if the error
  is a network error and the job has a proxy and.
* Updated the default model instructions for the ``ai_google`` (BETA) differ to improve quality of summary.

Internals
`````````
* Now storing error information in snapshot database.
* Added ``ai_google`` directive to the ``image`` differ to test Generative AI summarization of changes between two
  images, but in testing the results are unusable. This feature is in ALPHA and undocumented, and will not be
  developed further until the models improve to the point where the summary becomes useful.



Version 3.26.0
------------------
2024-10-13

Added
`````
* Python 3.13 Support: **webchanges** now supports Python 3.13, but complete testing is pending due to dependencies
  such as ``lxml`` not having yet published installation packages ("wheels") for 3.13.
* Glob Pattern Support for Hooks Files: The ``--hooks`` command-line argument now accepts glob patterns for flexible
  hook file selection.
* Multiple Hook Specifications: Specify multiple hook files or glob patterns by repeating the ``--hooks`` argument.
* Enhanced Version Information: ``--detailed-versions`` now displays the system's default value for
  ``--max-threads``.
* Optional ``zstd`` Compression: URL jobs without ``browser: true`` can now utilize ``zstd`` compression for
  improved efficiency (requires ``pip install -U webchanges[zstd]``).
* ``ai_google`` Differ Enhancements (BETA):

  * New ``additions_only`` Sub-directive: When set to true, generates AI-powered summaries of only the added text. This
    is particularly helpful for monitoring pages with regularly added content (e.g., press releases).
  * New ``unified_diff_new`` Field: Added to the ``prompt`` directive.

Changed
```````
* Relaxed Security for job and hook Files: The ownership requirement for files containing ``command`` jobs,
  ``shellpipe`` filters, or hook files has been expanded to include root ownership, in addition to the current user.
* ``ai_google`` Differ Refinements (BETA):

  *  Renamed Prompt Fields (⚠ BETA breaking change):  For clarity, ``old_data`` and ``new_data`` fields in the
     ``prompt`` directive have been renamed to ``old_text`` and ``new_text``, respectively.
  *  Improved Output Quality: Significantly enhanced output quality by revising the default values for
     ``system_instructions`` and ``prompt``.
  *  Updated documentation.

Fixed
`````
* Markdown Handling: Improved handling of links with empty text in the Markdown to HTML converter.
* ``image`` Differ Formatting: Fixed HTML formatting issues within the ``image`` differ.

Removed
```````
* Python 3.9 Support: Support for Python 3.9 has been dropped. As a reminder, older Python versions are supported for 3
  years after being superseded by a new major release (i.e. approximately 4 years after their initial release).



Version 3.25.0
------------------
2024-08-15

Added
`````
* Multiple job files or glob patterns can now be specified by repeating the ``--jobs`` argument.
* Job list filtering using `Python regular expression
  <https://docs.python.org/3/library/re.html#regular-expression-syntax>`__. Example: ``webchanges --list blue`` lists
  jobs with 'blue' in their name (case-sensitive, so not 'Blue'), while ``webchanges --list (?i)blue`` is
  `case-insensitive <https://docs.python.org/3/library/re.html#re.I>`__.
* New URL job directive ``params`` for specifying URL parameters (query strings), e.g. as a dictionary.
* New ``gotify`` reporter.
* Improved messaging at startup when a legacy database that requires conversion is found.

Changed
```````
* Updated ``ai_google`` differ to reflect Gemini 1.5 Pro's 2M token context window.

Fixed
`````
* Corrected the automated handling in differs and reporters of data with a 'text/markdown' media type (fka MIME type).
* Multiple ``wdiff`` differ fixes and improvements:
  - Fixed body font issues;
  - Removed spurious ``^\n`` insertions;
  - Corrected ``range_info`` lines;
  - Added word break opportunities (``<wbr>``) in HTML output for better browser handling of long lines.
* ``deepdiff`` differ now breaks a list into its individual elements.
* Improved URL matching for jobs by normalizing %xx escapes and plus signs (e.g. ``https://www.example.org/El Niño``
  will now match ``https://www.example.org/El+Ni%C3%B1o`` and vice versa).
* Improved the text-to-HTML URL parser to accurately extract URLs with multiple parameters.

Internals
`````````
* Replaced ``requests.structures.CaseInsensitiveDict`` with ``httpx.Headers`` as the Class holding headers.
* The ``Job.headers`` attribute is now initialized with an empty ``httpx.Headers`` object instead of None.



Version 3.24.1
------------------
2024-06-14

Added
`````
* Command line argument ``--rollback-database`` now accepts dates in ISO-8601 format in addition to Unix timestamps.
  If the library dateutil (not a dependency of **webchanges**) is found installed, then it will also accept any
  string recognized by ``dateutil.parser`` such as date only, time only, date and time, etc. (suggested
  by `Markus Weimar <https://github.com/Markus00000>`__ in issue `#78
  <https://github.com/mborsetti/webchanges/issues/78>`__).
* ``ai-google`` differ (BETA) now supports calls to the Gemini 1.5 Pro with 2M tokens model (early access required).


Version 3.24.0
------------------
2024-06-06

Added
`````
* New ``wdiff`` differ to perform word-by-word comparisons. Replaces the dependency on an outside executable and
  allows for much better formatting and integration.
* New ``system_instructions`` directive added to the ``ai-google`` differ (BETA).
* Added to the documentation examples on how to use the ``re.findall`` filter to extract only the first or last line
  (suggested by `Marcos Alano <https://github.com/malano>`__ in issue `#81
  <https://github.com/mborsetti/webchanges/issues/81>`__).

Changed
```````
* Updated the documentation for the ``ai-google`` differ (BETA), mostly to reflect billing changes by Google, which is
  still free for most.

Fixed
`````
* Fixed a data type check in preventing ``URL`` jobs' ``data`` (for POSTs etc.) to be a list.


Version 3.23.1
------------------
2024-05-22

Changed
```````
* Updated the ``ai-google`` differ (BETA)'s default model to  ``gemini-1.5-flash-latest`` due to changes in the Google
  API, and its default prompt to ``Identify and summarize the changes between the old and new
  documents:\n\n<old>\n{old_data}\n</old>\n\n``, due to the old prompt not generating the expected output.  Updated
  the documentation.


Version 3.23.0
------------------
2024-05-15

Changed
```````
* The ``ai-google`` (BETA) differ now defaults to using the new ``gemini-1.5-flash`` model (see documentation `here
  <https://ai.google.dev/gemini-api/docs/models/gemini#gemini-1.5-flash-expandable>`__), as it still supports
  1M tokens, "excels at summarization" (per `here <https://blog
  .google/technology/ai/google-gemini-update-flash-ai-assistant-io-2024/#gemini-model-updates:~:text=1
  .5%20flash%20excels%20at%20summarization%2C>`__), allows for a higher number of requests per minute (in the
  free version, 15 vs. 2 of ``gemini-1.5-pro``), is faster, and, if you're paying for it, cheaper. To continue to
  use ``gemini-1.5-pro``, which may produce more "complex" results, specify it in the job's ``differ`` directive.

Fixed
`````
* Fixed header of ``deepdiff`` and ``image`` (BETA) differs to be more consistent with the default ``unified`` differ.
* Fixed the way images are handled in the email reporter so that they now display correctly in clients such as Gmail.

Internals
`````````
* Command line argument ``--test-differs`` now processes the new ``mime_type`` attribute correctly (``mime_type`` is
  an internal work in progress attribute to facilitate future automation of filtering, diffing, and reporting).


Version 3.22
------------------
2024-04-25

⚠ Breaking Changes
```````````````````
* Developers integrating custom Python code (hooks.py) should refer to the "Internals" section below for important
  changes.

Changed
```````
* Snapshot database

  - Moved the snapshot database from the "user_cache" directory (typically not backed up) to the "user_data" directory.
    The new paths are (typically):

    - Linux: ``~/.local/share/webchanges`` or ``$XDG_DATA_HOME/webchanges``
    - macOS: ``~/Library/Application Support/webchanges``
    - Windows: ``%LOCALAPPDATA%\webchanges\webchanges``

  - Renamed the file from ``cache.db`` to ``snapshots.db`` to more clearly denote its contents.
  - Introduced a new command line option ``--database`` to specify the filename for the snapshot database, replacing
    the previous ``--cache`` option (which is deprecated but still supported).
  - Many thanks to `Markus Weimar <https://github.com/Markus00000>`__ for pointing this problem out in issue `#75
    <https://github.com/mborsetti/webchanges/issues/75>`__.

* Modified the command line argument ``--test-differ`` to accept a second parameter, specifying the maximum number of
  diffs to generate.
* Updated the command line argument ``--dump-history`` to display the ``mime_type`` attribute when present.
* Enhanced differs functionality:

  - Standardized headers for ``deepdiff`` and ``imagediff`` (BETA) to align more closely with those of ``unified``.
  - Improved the ``google_ai`` differ (BETA):

    - Enhanced error handling: now, the differ will continue operation and report errors rather than failing outright
      when Google API errors occur.
    - Improved the default prompt to ``Analyze this unified diff and create a summary listing only the
      changes:\n\n{unified_diff}`` for improved results.

Fixed
`````
* Fixed an AttributeError Exception when the fallback HTTP client package ``requests`` is not installed, as reported
  by `yubiuser <https://github.com/yubiuser>`__ in `issue #76 <https://github.com/mborsetti/webchanges/issues/76>`__.
* Addressed a ValueError in the ``--test-differ`` command, a regression reported by `Markus Weimar
  <https://github.com/Markus00000>`__ in `issue #79 <https://github.com/mborsetti/webchanges/issues/79>`__.
* To prevent overlooking changes, webchanges now refrains from saving a new snapshot if a differ operation fails
  with an Exception.

Internals
`````````
* New ``mime_type`` attribute: we are now capturing and storing the data's media type (fka MIME type) alongside data in
  the snapshot database to facilitate future automation of filtering, diffing, and reporting. Developers using custom
  Python code will need to update their filter and retrieval methods in classes inheriting from FilterBase and
  JobBase, respectively, to accommodate the ``mime_type`` attribute. Detailed updates are available in the `hooks
  documentation <https://webchanges.readthedocs.io/en/stable/hooks.html#:~:text=Changed%20in%20version%203.22>`__.
* Updated terminology: References to ``cache`` in object names have been replaced with ``ssdb`` (snapshot database).
* Introduced a new NamedTuple, ``Snapshot``, to streamline the process of retrieving and saving data to the database.


Version 3.21
------------------
2024-04-16

Added
`````
* **Job selectable differs**: The differ, i.e. the method by which changes are detected and summarized, can now be
  selected job by job. Also gone is the restriction to have only unified diffs, HTML table diff, or calling an outside
  executable, as differs have become modular.

  - Python programmers can write their own custom differs using the ``hooks.py`` file.
  - Backward-compatibility is preserved, so your current jobs will continue to work.
* **New differs**:

  - ``difflib`` to report element-by-element changes in JSON or XML structured data.
  - ``imagediff`` (BETA) to report an image showing changes in an **image** being tracked.
  - ``ai_google`` (BETA) to use a **Generative AI provide a summary of changes** (free API key required). We use
    Google's Gemini Pro 1.5 since it is the first model that can ingest 1M tokens, allowing to analyze changes in
    long documents (up to 350,000 words, or about 700 pages single-spaced) such as terms and conditions, privacy
    policies, etc. where summarization adds the most value and which other models can't handle. The differ can call
    the Gen AI model to summarize a unified diff or to find and summarize the differences itself. Also supported is
    Gemini 1.0, but it can handle a lower number of tokens.

Changed
```````
* Filter ``absolute_links`` now converts URLs of the ``action``, ``href`` and ``src`` attributes in any HTML tag, as
  well as the ``data`` attribute of the ``<object>`` tag; it previously converted only the ``href`` attribute of
  ``<a>`` tags.
* Updated explanatory text and error messages for increased clarity.
* You can now select jobs to run by using its url/command instead of its number, e.g. ``webchanges https://test.com`` is
  just as valid as ``webchanges 1``.

Deprecated
----------
* Job directive ``diff_tool``. Replaced with the ``command`` differ (see `here
  <https://webchanges.readthedocs.io/en/stable/differs.html#command_diff>`__.

Fixed
`````
* ``webchanges --errors`` will no longer check jobs who have ``disabled: true`` (thanks to `yubiuser
  <https://github.com/yubiuser>`__ for reporting this in issue `# 73
  <https://github.com/mborsetti/webchanges/issues/73>`__).
* Markdown links with no text were not clickable when converted to HTML; conversion now adds a 'Link without text'
  label.

Internals
`````````
* Improved speed of creating a unified diff for an HTML report.
* Reduced excessive logging from ``httpx``'s sub-modules ``hpack`` and ``httpcore`` when running with ``-vv``.


Version 3.20.2
------------------
2024-03-16

Fixed
`````
* Parsing the ``to`` address for the ``sendmail`` ``email`` reporter.

Version 3.20.1
------------------
2024-03-16

Fixed
`````
* Regression introduced in supporting sending to multiple "to" addresses.


Version 3.20
------------------
2024-03-15

Added
`````
* ``re.findall`` filter to extract, delete or replace non-overlapping text using Python ``re.findall``.

Changed
```````
* ``--test-reporter`` now allows testing of reporters that are not enabled; if a reporter is not enabled, a warning
  will be issued. This simplifies testing.
* ``email`` reporter (both SMTP and sendmail) supports sending to multiple "to" addresses.

Fixed
`````
* Reports from jobs with ``monospace: true`` were not being rendered correctly in Gmail.


Version 3.19.1
------------------
2024-03-07

Fixed
`````
* Added the ``Date`` header field to SMTP email messages to ensure the timestamp is present even when it is not added
  by the server upon receipt. Contributed by `Dominik <https://github.com/DL6ER>`__ in `#71
  <https://github.com/mborsetti/webchanges/pull/71>`__.


Version 3.19
------------------
2024-02-28

Fixed
`````
* Under certain circumstances, certain default jobs directives declared in the configuration file would not be applied
  to jobs.
* Fixed automatic fallback to ``requests`` when the **required** HTTP client package ``httpx`` is missing.

Added
`````
* ``block_elements`` directive for jobs with ``use_browser: true`` is supported again and can be used to improve
  speed by preventing binary and media content loading, while providing all elements required dynamic web page load
  (see the advanced section of the documentation for a suggestion of elements to block). This was available under
  Pypetteer and has been reintroduced for Playwright.
* ``init_script`` directive for jobs with ``use_browser: true`` to execute a JavaScript in Chrome after launching it
  and before navigating to ``url``. This can be useful to e.g. unset certain default Chrome ``navigator`` properties
  by calling a JavaScript function to do so.


Version 3.18.1
------------------
2024-02-20

Fixed
`````
* Fixed regression whereby configuration key ``empty-diff`` was inadvertently renamed ``empty_diff``.


Version 3.18
------------------
2024-02-19

Fixed
`````
* Fixed incorrect handling of HTTP client libraries when ``httpx`` is not installed (should graciously fallback to
  ``requests``).  Reported by `drws <https://github.com/drws>`__ as an add-on to `issuse #66
  <https://github.com/mborsetti/webchanges/issues/66>`__.

Added
`````
* Job directive ``enabled`` to allow disabling of a job without removing or commenting it in the jobs file (contributed
  by `James Hewitt <https://github.com/Jamstah>`__ `upstream <https://github.com/thp/urlwatch/pull/785>`__).
* ``webhook`` reporter has a new ``rich_text`` config option for preformatted rich text for Slack (contributed
  by `K̶e̶v̶i̶n̶ <https://github.com/vimagick>`__ `upstream <https://github.com/thp/urlwatch/pull/780>`__).

Changed
```````
* Command line argument ``--errors`` now uses conditional requests to improve speed. Do not use to test newly modified
  jobs since websites reporting no changes from the last snapshot stored by **webchanges** are skipped; use
  ``--test`` instead.
* If the ``simplejson`` library is installed, it will be used instead of the built-in ``json`` module (see
  https://stackoverflow.com/questions/712791).


Version 3.17.2
------------------
2023-12-11

Fixed
`````
* Exception in error handling when ``requests`` is not installed (reported by
  `yubiuser <https://github.com/yubiuser>`__ in `#66 <https://github.com/mborsetti/webchanges/issues/66>`__).


Version 3.17.1
------------------
2023-12-10

Fixed
`````
* Removed dependency on ``requests`` library inadvertently left behind (reported by
  `yubiuser <https://github.com/yubiuser>`__ in `#65 <https://github.com/mborsetti/webchanges/issues/65>`__).


Version 3.17
------------------
2023-12-10

Added
`````
* You can now specify a reporter name after the command line argument ``--errors`` to send the output to the reporter
  specified. For example, to be notified by email of any jobs that result in an error or who, after filtering,
  return no data (indicating they may no longer be monitoring resources as expected), run ``webchanges --errors
  email`` (requested by `yubiuser <https://github.com/yubiuser>`__ in `#63
  <https://github.com/mborsetti/webchanges/issues/63>`__).
* You can now suppress the ``footer`` in an ``html`` report using the new ``footer: false`` sub-directive in
  ``config.yaml`` (same as the one already existing with ``text`` and ``markdown``).

Internals
`````````
* Fixed a regression on the default ``User-Agent`` header for ``url`` jobs with the ``use_browser: true`` directive.


Version 3.16
------------------
2023-12-07

Added
`````
* The HTTP/2 network protocol (the same used by major browsers) is now used in ``url`` jobs. This allows the
  monitoring of certain websites who block requests made with older protocols like HTTP/1.1. This is implemented by
  using the ``HTTPX`` and ``h2`` HTTP client libraries instead of the ``requests`` one used previously.

  Notes:

  - Handling of data served by sites whose encoding is misconfigured is done slightly differently by ``HTTPX``, and if
    you newly encounter instances where extended characters are rendered as ``�`` try adding ``encoding:
    ISO-8859-1`` to that job.
  - To revert to the use of the ``requests`` HTTP client library, use the new job sub-directive ``http_client:
    requests`` (in individual jobs or in the configuration file for all ``url`` jobs) and install ``requests`` by
    running ``pip install --upgrade webchanges[requests]``.
  - If the system is misconfigured and the ``HTTPX`` HTTP client library is not found, an attempt to use the
    ``requests`` one will be made. This behaviour is transitional and will be removed in the future.
  - HTTP/2 is theoretically faster than HTTP/1.1 and preliminary testing confirmed this.

* New ``pypdf`` filter to convert pdf to text **without having to separately install OS dependencies**. If you're
  using ``pdf2text`` (and its OS dependencies), I suggest you switch to ``pypdf`` as it's much faster; however do note
  that the ``raw`` and ``physical`` sub-directives are not supported. Install the required library by running ``pip
  install --upgrade webchanges[pypdf]``.
* New ``absolute_links`` filter to convert relative links in HTML ``<a>`` tags to absolute ones. This filter is not
  needed if you are already using the ``beautify`` or ``html2text`` filters (requested by by `Paweł Szubert
  <https://github.com/pawelpbm>`__ in `#62 <https://github.com/mborsetti/webchanges/issues/62>`__).
* New ``{jobs_files}`` substitution for the ``subject`` of the ``email`` reporter. This will be replaced by the
  name of the jobs file(s) different than the default ``jobs.yaml`` in parentheses, with a prefix of ``jobs-`` in the
  name removed. To use, replace the ``subject`` line for your reporter(s) in ``config.yaml`` with e.g. ``[webchanges]
  {count} changes{jobs_files}: {jobs}``.
* ``html`` reports now have a configurable ``title`` to set the HTML document title, defaulting to
  ``[webchanges] {count} changes{jobs_files}: {jobs}``.
* Added reference to a Docker implementation to the documentation (requested by by `yubiuser
  <https://github.com/yubiuser>`__ in `#64 <https://github.com/mborsetti/webchanges/issues/64>`__).

Changed
```````
* ``url`` jobs will use the ``HTTPX`` library instead of ``requests`` if it's installed since it uses the HTTP/2 network
  protocol (when the ``h2`` library is also installed) as browsers do. To revert to the use of ``requests`` even if
  ``HTTPX`` is installed on the system, add ``http_client: requests`` to the relevant jobs or make it a default by
  editing the configuration file to add the sub-directive ``http_client: requests`` for ``url`` jobs under
  ``job_defaults``.
* The ``beautify`` filter converts relative links to absolute ones; use the new ``absolute_links: false``
  sub-directive to disable.

Internals
`````````
* Removed transitional support for the ``beautifulsoup<4.11`` library (i.e. older than 7 April 2022) for the
  ``beautify`` filter.
* Removed dependency on the ``requests`` library and its own dependency on the ``urllib3`` library.
* Code cleanup, including removing support for Python 3.8.



Version 3.15
------------------
2023-10-25

Added
`````
* Support for Python 3.12.
* ``data_as_json`` job directive for ``url`` jobs to indicate that ``data`` entered as a dict should be
  serialized as JSON instead of urlencoded and, if missing, the header ``Content-Type`` set to ``application/json``
  instead of ``application/x-www-form-urlencoded``.

Changed
```````
* Improved error handling and documentation on the need of an external install when using ``parser: html5lib`` with the
  ``bs4`` method of the ``html2text`` filter and added ``html5lib`` as an optional dependency keyword (thanks to
  `101Dude <https://github.com/101Dude>`__'s report in `59 <https://github.com/mborsetti/webchanges/issues/59>`__).

Removed
```````
* Support for Python 3.8. A reminder that older Python versions are supported for 3 years after being obsoleted by a
  new major release (i.e. about 4 years since their original release).

Internals
`````````
* Upgraded build environment to use the ``build`` frontend and ``pyproject.toml``, eliminating ``setup.py``.
* Migrated to ``pyproject.toml`` the configuration of all tools who support it.
* Increased the default ``timeout`` for ``url`` jobs with ``use_browser: true`` (i.e. using Playwright) to 120 seconds.


Version 3.14
------------------
2023-09-01

Added
`````
* When running in verbose (``-v``) mode, if a ``url`` job with ``use_browser: true`` fails with a Playwright error,
  capture and save in the temporary folder a screenshot, a full page image, and the HTML contents of the page at the
  moment of the error (see logs for filenames).


Version 3.13
------------------
2023-08-28

Added
`````
* Reports have a new ``separate`` configuration option to split reports into one-per-job.
* ``url`` jobs without ``use_browser`` have a new ``retries`` directive to specify the  number of times to retry a
  job that errors before giving up. Using ``retries: 1`` or higher will often solve the ``('Connection aborted.',
  ConnectionResetError(104, 'Connection reset by peer'))`` error received from a misconfigured server at the first
  connection.
* ``remove_duplicates`` filter has a new ``adjacent`` sub-directive to de-duplicate non-adjacent lines or items.
* ``css`` and ``xpath`` have a new ``sort`` subfilter to sort matched elements lexicographically.
* Command line arguments:

  * New ``--footnote`` to add a custom footnote to reports.
  * New ``--change-location`` to keep job history when the ``url`` or ``command`` changes.
  * ``--gc-database`` and ``--clean-database`` now have optional argument ``RETAIN-LIMIT`` to allow increasing
    the number of retained snapshots from the default of 1.
  * New ``--detailed-versions`` to display detailed version and system information, inclusive of the versions of
    dependencies and, in certain Linux distributions (e.g. Debian), of system libraries. It also reports available
    memory and disk space.

Changed
```````
* ``command`` jobs now have improved error reporting which includes the error text from the failed command.
* ``--rollback-database`` now confirms the date (in ISO-8601 format) to roll back the database to and, if
  **webchanges** is being run in interactive mode, the user will be asked for positive confirmation before proceeding
  with the un-reversible deletion.

Internals
`````````
* Added `bandit <https://github.com/PyCQA/bandit>`__ testing to improve the security of code.
* ``headers`` are now turned into strings before being passed to Playwright (addresses the error
  ``playwright._impl._api_types.Error: extraHTTPHeaders[13].value: expected string, got number``).
* Exclude tests from being recognized as package during build (contributed by `Max
  <https://github.com/aragon999>`__ in `#54 <https://github.com/mborsetti/webchanges/pull/54>`__).
* Refactored and cleaned up some tests.
* Initial testing with Python 3.12.0-rc1, but a reported bug in ``typing.TypeVar`` prevents the ``pyee`` dependency
  of ``playwright`` from loading, causing a failure. Awaiting for fix in Python 3.12.0-rc2 to retry.


Version 3.12
------------------
2022-11-19

Added
`````
* Support for Python 3.11. Please note that the ``lxml`` dependency may fail to install on Windows due to
  `this <https://bugs.launchpad.net/lxml/+bug/1977998>`__ bug and that therefore for now **webchanges** can only be
  run in Python 3.10 on Windows.  [Update: ``lxml wheels`` for Python 3.11 on Windows are available as of 2022-12-13].

Removed
```````
* Support for Python 3.7. As a reminder, older Python versions are supported for 3 years after being obsoleted by a new
  major release; support for Python 3.8 will be removed on or about 5 October 2023.

Fixed
`````
* Job sorting for reports is now case-insensitive.
* Documentation on how to anonymously monitor GitHub releases (due to changes in GitHub) (contributed by `Luis Aranguren
  <https://github.com/mercurytoxic>`__ `upstream <https://github.com/thp/urlwatch/issues/723>`__).
* Handling of ``method`` subfilter for filter ``html2text`` (reported by `kongomondo <https://github.com/kongomondo>`__
  `upstream <https://github.com/thp/urlwatch/issues/588>`__).

Internals
`````````
* Jobs base class now has a ``__is_browser__`` attribute, which can be used with custom hooks to identify jobs that run
  a browser so they can be executed in the correct parallel processing queue.
* Fixed static typing to conform to the latest mypy checks.
* Extended type checking to testing scripts.


Version 3.11
------------------
2022-09-22

Notice
------
Support for Python 3.7 will be removed on or about 22 October 2022 as older Python versions are supported for 3
years after being obsoleted by a new major release.

Added
`````
* The new ``no_conditional_request`` directive for ``url`` jobs turns off conditional requests for those extremely rare
  websites that don't handle it (e.g. Google Flights).
* Selecting the database engine and the maximum number of changed snapshots saved is now set through the configuration
  file, and the command line arguments ``--database-engine`` and ``--max-snapshots`` are used to override such
  settings. See documentation for more information. Suggested by `jprokos <https://github.com/jprokos>`__ in `#43
  <https://github.com/mborsetti/webchanges/issues/43>`__.
* New configuration setting ``empty-diff`` within the ``display`` configuration for backwards compatibility only:
  use the ``additions_only`` job directive instead to achieve the same result. Reported by
  `bbeevvoo <https://github.com/bbeevvoo>`__ in `#47 <https://github.com/mborsetti/webchanges/issues/47>`__.
* Aliased the command line arguments ``--gc-cache`` with ``--gc-database``, ``--clean-cache`` with ``--clean-database``
  and ``--rollback-cache`` with ``--rollback-database`` for clarity.
* The configuration file (e.g. ``conf.yaml``) can now contain keys starting with a ``_`` (underscore) for remarks (they
  are ignored).

Changed
```````
* Reports are now sorted alphabetically and therefore you can use the ``name`` directive to affect the order by which
  your jobs are displayed in reports.
* Implemented measures for ``url`` jobs using ``browser: true`` to avoid being detected: **webchanges** now passes all
  the headless Chrome detection tests `here
  <https://intoli.com/blog/not-possible-to-block-chrome-headless/chrome-headless-test.html>`__.
  Brought to attention by `amammad <https://github.com/amammad>`__ in `#45
  <https://github.com/mborsetti/webchanges/issues/45>`__.
* Running ``webchanges --test`` (without specifying a JOB) will now check the hooks file (if any) for syntax errors in
  addition to the config and jobs file. Error reporting has also been improved.
* No longer showing the the text returned by the server when a 404 - Not Found error HTTP status code is returned by for
  all ``url`` jobs (previously only for jobs with ``use_browser: true``).

Fixed
`````
* Bug in command line arguments ``--config`` and ``--hooks``. Contributed by
  `Klaus Sperner <https://github.com/klaus-tux>`__ in PR `#46 <https://github.com/mborsetti/webchanges/pull/46>`__.
* Job directive ``compared_versions`` now works as documented and testing has been added to the test suite. Reported by
  `jprokos <https://github.com/jprokos>`__ in `#43 <https://github.com/mborsetti/webchanges/issues/43>`__.
* The output of command line argument ``--test-differ`` now takes into consideration ``compared_versions``.
* Markdown containing code in a link text now converts correctly in HTML reports.

Internals
`````````
* The job ``kind`` of ``shell`` has been renamed ``command`` to better reflect what it does and the way it's described
  in the documentation, but ``shell`` is still recognized for backward compatibility.
* Readthedocs build upgraded to Python 3.10



Version 3.10.3
------------------
2022-07-22

Added
`````
* ``url`` jobs with ``use_browser: true`` that receive an error HTTP status code from the server will now include the
  text returned by the server in the error message (e.g. "Rate exceeded.", "upstream request timeout", etc.), except if
  HTTP status code 404 - Not Found is received.

Changed
```````
* The command line argument ``--jobs`` used to specify a jobs file now accepts a `glob pattern
  <https://en.wikipedia.org/wiki/Glob_(programming)>`__, e.g. wildcards, to specify multiple files. If more than one
  file matches the pattern, their contents will be concatenated before a job list is built. Useful e.g. if you have
  multiple jobs files that run on different schedules and you want to clean the snapshot database of URLs/commands no
  longer monitored ("garbage collect") using ``--gc-cache`` (e.g. ``webchanges --jobs *.yaml --gc-cache``).
* The command line argument ``--list`` will now list the full path of the jobs file(s).
* Traceback information for Python Exceptions is suppressed by default. Use the command line argument ``--verbose``
  (or ``-v``) to display it.

Fixed
`````
* Fixed ``Unicode strings with encoding declaration are not supported.`` error in the ``xpath`` filter using
  ``method: xml`` under certain conditions (MacOS only). Reported by `jprokos <https://github.com/jprokos>`__ in `#42
  <https://github.com/mborsetti/webchanges/issues/42>`__.

Internals
`````````
* The source distribution is now available on PyPI to support certain packagers like ``fpm``.
* Improved handling and reporting of Playwright browser errors (for ``url`` jobs with ``use_browser: true``).



Version 3.10.2
------------------
2022-06-22

⚠ Breaking Changes
``````````````````
* Due to a fix to the ``html2text`` filter (see below), the first time you run this new version **you may get a change
  report with deletions and additions of lines that look identical. This will happen one time only** and will prevent
  future such change reports.

Added
`````
* You can now run the command line argument ``--test`` without specifying a JOB; this will check the config
  (default: ``config.yaml``) and job (default: ``job.yaml``) files for syntax errors.
* New job directive ``compared_versions`` allows change detection to be made against multiple saved snapshots;
  useful for monitoring websites that change between a set of states (e.g. they are running A/B testing).
* New command line argument ``--check-new`` to check if a new version of **webchanges** is available.
* Error messages for ``url`` jobs failing with HTTP reason codes of 400 and higher now include any text returned by the
  website (e.g. "Rate exceeded.", "upstream request timeout", etc.). Not implemented in jobs with ``use_browser: true``
  due to limitations in Playwright.

Changed
```````
* On Linux and macOS systems, for security reasons we now check that the hooks file **and** the directory it is located
  in are **owned** and **writeable** by **only** the user who is running the job (and not by its group or by other
  users), identical to what we do with the jobs file if any job uses the ``shellpipe`` filter. An
  explanatory ImportWarning message will be issued if the permissions are not correct and the import of the hooks module
  is skipped.
* The command line argument ``-v`` or ``--verbose`` now shows reduced verbosity logging output while ``-vv`` (or
  ``--verbose --verbose``) shows full verbosity.

Fixed
`````
* The ``html2text`` filter is no longer retaining any spaces found in the HTML after *the end of the text* on a line,
  which are not displayed in HTML and therefore a bug in the conversion library used. This was causing a change report
  to be issued whenever the number of such invisible spaces changed.
* The ``cookies`` directive was not adding cookies correctly to the header for jobs with ``browser: true``.
* The ``wait_for_timeout`` job directive was not accepting integers (only floats). Reported by `Markus Weimar
  <https://github.com/Markus00000>`__ in `#39 <https://github.com/mborsetti/webchanges/issues/39>`__.
* Improved the usefulness of the message of FileNotFoundError exceptions in filters ``execute`` and  ``shellpipe``
  and in reporter ``run_command``.
* Fixed an issue in the legacy parser used by the ``xpath`` filter which under specific conditions caused more html
  than expected to be returned.
* Fixed how we determine if a new version has been released (due to an API change by PyPI).
* When adding custom JobBase classes through the hooks file, their configuration file entries are no longer causing
  warnings to be issued as unrecognized directives.

Internals
`````````
* Changed bootstrapping logic so that when using ``-vv`` the logs will include messages relating to the registration of
  the various classes.
* Improved execution speed of certain informational command line arguments.
* Updated the vendored version of ``packaging.version.parse()`` to 21.3, released on 2021-11-27.
* Changed the import logic for the ``packaging.version.parse()`` function so that if ``packaging`` is found to be
  installed, it will be imported from there instead of from the vendored module.
* ``urllib3`` is now an explicit dependency due to the refactoring of the ``requests`` package (we previously used
  ``requests.packages.urllib3``). Has no effect since ``urllib3`` is already being installed as a dependency of
  ``requests``.
* Added ``py.typed`` marker file to implement `PEP 561 <https://peps.python.org/pep-0561/>`__.



Version 3.10.1
------------------
2022-05-03

Fixed
`````
* ``KeyError: 'indent'`` error when using ``beautify`` filter. Reported by `César de Tassis Filho
  <https://github.com/CTassisF>`__ in `#37 <https://github.com/mborsetti/webchanges/issues/37>`__.



Version 3.10
------------------
2022-05-02

⚠ Breaking Changes
``````````````````

Pyppeteer has been replaced with Playwright
:::::::::::::::::::::::::::::::::::::::::::
This change only affects jobs that ``use_browser: true`` (i.e. those running on a browser to run JavaScript). If none
of your jobs have ``use_browser: true``, there's nothing new here (and nothing to do).

Must do
:::::::
If *any* of your jobs have ``use_browser: true``, you **MUST**:

1) Install the new dependencies:

.. code-block:: bash

   pip install --upgrade webchanges[use_browser]

2) (Optional) ensure you have an up-to-date Google Chrome browser:

.. code-block:: bash

   webchanges --install-chrome

Additionally, if any of your ``use_browser: true`` jobs use the ``wait_for`` directive, it needs to be replaced with
one of:

* ``wait_for_function`` if you were specifying a JavaScript function (see
  `here <https://playwright.dev/python/docs/api/class-frame/#frame-wait-for-function>`__ for full function details).
* ``wait_for_selector`` if you were specifying a selector string or xpath string (see `here
  <https://playwright.dev/python/docs/api/class-frame/#frame-wait-for-selector>`__ for full function details), or
* ``wait_for_timeout`` if you were specifying a timeout; however, this function should only be used for debugging
  because it "is going to be flaky", so use one of the other two ``wait_for`` if you can.; full details `here
  <https://playwright.dev/python/docs/api/class-frame#frame-wait-for-timeout>`__.

Optionally, the values of ``wait_for_function`` and ``wait_for_selector`` can now be dicts to take full advantage of all
the features offered by those functions in Playwright (see documentation links above).

If you are using the ``wait_for_navigation`` directive, it is now called ``wait_for_url`` and offers both glob pattern
and regex matching; ``wait_for_navigation`` will act as an alias for now but but a deprecation warning will be issued.

If you are using the ``chromium_revision`` or ``_beta_use_playwright`` directives in your configuration file, you
should delete them to prevent future errors (for now only a deprecation warning is issued).

Finally, if you are  using the experimental ``block_elements`` sub-directive, it is not (yet?) implemented in Playwright
and is simply ignored.

Improvements
::::::::::::
``wait_until`` has additional functionality, and now takes one of:

* ``load`` (default): Consider operation to be finished when the ``load`` event is fired.
* ``domcontentloaded``: Consider operation to be finished when the ``DOMContentLoaded`` event is fired.
* ``networkidle`` (old ``networkidle0`` and ``networkidle2`` map into this): Consider operation to be finished when
  there are no network connections  for at least 500 ms.
* ``commit`` (new): Consider operation to be finished when network response is received and the document started
  loading.

New directives
::::::::::::::
The following directives are new to the Playwright implementation:

* ``referer``: Referer header value (a string). If provided, it will take preference over the referer header value set
  by the ``headers`` sub-directive.
* ``initialization_url``: A url to navigate to before the ``url`` (e.g. a home page where some state gets set).
* ``initialization_js``: Only used in conjunction with ``initialization_url``, a JavaScript to execute after
  loading ``initialization_url`` and before navigating to the ``url`` (e.g. to emulate a log in).  Advanced usage
* ``ignore_default_args`` directive for ``url`` jobs with ``use_browser: true`` (using Chrome) to control how Playwright
  launches Chrome.

In addition, the new ``--no-headless`` command line argument will run the Chrome browser in "headed" mode, i.e.
displaying the website as it loads it, to facilitate with debugging and testing (e.g. ``webchanges --test 1
--no-headless --test-reporter email``).

See more details of the new directives in the updated documentation.


Freeing space by removing Pyppeteer
:::::::::::::::::::::::::::::::::::
You can free up disk space if no other packages use Pyppeteer by, in order:

1) Removing the downloaded Chromium images by deleting the entire *directory* (and its sub-directories) shown by
   running:

.. code-block:: bash

   python -c "import pathlib; from pyppeteer.chromium_downloader import DOWNLOADS_FOLDER; print(pathlib.Path(DOWNLOADS_FOLDER).parent)"

2) Uninstalling the Pyppeteer package by running:

.. code-block:: bash

   pip uninstall pyppeteer


Rationale
:::::::::
The implementation of ``use_browser: true`` jobs (i.e. those running on a browser to run JavaScript) using Pyppeteer
and the Chromium browser it uses has been very problematic, as the library:

* is in alpha,
* is very slow,
* defaults to years-old obsolete versions of Chromium,
* can be insecure (e.g. found that TLS certificates were disabled for downloading browsers!),
* creates conflicts with imports (e.g. requires obsolete version of websockets),
* is poorly documented,
* is poorly maintained,
* may require OS-specific dependencies that need to be separately installed,
* does not work with Arm-based processors,
* is prone to crashing,
* and outright freezes withe the current version of Python (3.10)!

Pyppeteer's `open issues <https://github.com/pyppeteer/pyppeteer/issues>`__ now exceed 130 and are growing almost daily.

`Playwright <https://playwright.dev/python/>`__ has none of the issues above, the core dev team apparently is the same
who wrote Puppeteer (of which Pyppeteer is a port to Python), and is supported by the deep pockets of Microsoft. The
Python version is officially supported and up-to-date, and (in our configuration) uses the latest stable version of
Google Chrome out of the box without the contortions of manually having to pick and set revisions.

Playwright has been in beta testing within **webchanges** for months and has been performing very well (significantly
more so than Pyppeteer).


Documentation
-------------
* Major updates on anything that has to do with ``use_browser``.
* Fixed two examples of the ``email`` reporter. Reported by `jprokos  <https://github.com/jprokos>`__ in
  `#34 <https://github.com/mborsetti/webchanges/issues/34>`__.


Advanced
--------
* If you subclassed JobBase in your ``hooks.py`` file, and are defining a ``retrieve`` method, please note that the
  number of arguments has been increased to 3 as follows:

.. code-block:: python

   def retrieve(self, job_state: JobState, headless: bool = True) -> tuple[str | bytes, str]:
        """Runs job to retrieve the data, and returns data and ETag.

        :param job_state: The JobState object, to keep track of the state of the retrieval.
        :param headless: For browser-based jobs, whether headless mode should be used.
        :returns: The data retrieved and the ETag.
        """


Version 3.9.2
------------------
2022-04-13

⚠ Last release using Pyppeteer
```````````````````````````````
* This is the last release using Pyppeteer for jobs with ``use_browser: true``, which will be replaced by Playwright
  in release 9.10, forthcoming hopefully in a few weeks. See above for more information on how to prepare -- and start
  using Playwright now!

Added
`````
* New ``ignore_dh_key_too_small`` directive for ``url`` jobs to overcome the ``ssl.SSLError: [SSL: DH_KEY_TOO_SMALL] dh
  key too small (_ssl.c:1129)`` error.
* New ``indent`` sub-directive for the ``beautify`` filter (requires BeautifulSoup version 4.11.0 or later).
* New ``--dump-history JOB`` command line argument to print all saved snapshot history for a job.
* Playwright only: new``--no-headless`` command line argument to help with debugging and testing (e.g. run
  ``webchanges --test 1 --no-headless``).  Not available for Pyppeteer.
* Extracted Discord reporting from ``webhooks`` into its own ``discord`` reporter to fix it not working and to
  add embedding functionality as well as color (contributed by `Michał Ciołek  <https://github.com/michalciolek>`__
  `upstream <https://github.com/thp/urlwatch/issues/683>`__. Reported by `jprokos <https://github.com/jprokos>`__` in
  `#33 <https://github.com/mborsetti/webchanges/issues/33>`__.)

Fixed
`````
* We are no longer rewriting to disk the entire database at every run. Now it's only rewritten if there are changes
  (and minimally) and, obviously, when running with the ``--gc-cache`` or ``--clean-cache`` command line argument.
  Reported by `JsBergbau <https://github.com/JsBergbau>`__ `upstream <https://github.com/thp/urlwatch/issues/690>`__.
  Also updated documentation suggesting to run ``--clean-cache`` or ``--gc-cache`` periodically.
* A ValueError is no longer raised if an unknown directive is found in the configuration file, but a Warning is
  issued instead. Reported by `c0deing <https://github.com/c0deing>`__ in `#26
  <https://github.com/mborsetti/webchanges/issues/26>`__.
* The ``kind`` job directive (used for custom job classes in ``hooks.py``) was undocumented and not fully functioning.
* For jobs with ``use_browser: true`` and a ``switch`` directive containing ``--window-size``, turn off Playwright's
  default fixed viewport (of 1280x720) as it overrides ``--window-size``.
* Email headers ("From:", "To:", etc.) now have title case per RFC 2076. Reported by `fdelapena
  <https://github.com/fdelapena>`__ in `#29 <https://github.com/mborsetti/webchanges/issues/29>`__.

Documentation
-------------
* Added warnings for Windows users to run Python in UTF-8 mode. Reported by `Knut Wannheden
  <https://github.com/knutwannheden>`__ in `#25 <https://github.com/mborsetti/webchanges/issues/25>`__.
* Added suggestion to run ``--clean-cache`` or ``--gc-cache`` periodically to compact the database file.
* Continued improvements.

Internals
`````````
* Updated licensing file to `GitHub naming standards
  <https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/adding-a-license-to-a-repository>`__
  and updated its contents to more clearly state that this software redistributes source code of release 2.21 dated 30
  July 2020 of urlwatch (https://github.com/thp/urlwatch/tree/346b25914b0418342ffe2fb0529bed702fddc01f) retaining its
  license, which is distributed as part of the source code.
* Pyppeteer has been removed from the test suite.
* Deprecated ``webchanges.jobs.ShellError`` exception in favor of Python's native ``subprocess.SubprocessError`` one and
  its subclasses.

Version 3.9.1
------------------
2022-01-27

Fixed
`````
* Config file directives checker would incorrect reject reports added through ``hooks.py``. Reported by `Knut Wannheden
  <https://github.com/knutwannheden>`__ in `#24 <https://github.com/mborsetti/webchanges/issues/24>`__.


Version 3.9
------------------
2022-01-26

Changed
```````
* The method ``bs4`` of filter ``html2text`` has a new ``strip`` sub-directive which is passed to BeautifulSoup, and
  its default value has changed to false to conform to BeautifulSoup's default. This gives better output in most
  cases. To restore the previous non-standard behavior, add the ``strip: true`` sub-directive to the ``html2text``
  filter of jobs.
* Pyppeteer (used for ``url`` jobs with ``use_browser: true``) is now crashing during certain tests with Python 3.7.
  There will be no new development to fix this as the use of Pyppeteer will soon be deprecated in favor of Playwright.
  See above to start using Playwright now (highly suggested).

Added
`````
* The method ``bs4`` of filter ``html2text`` now accepts the sub-directives ``separator`` and ``strip``.
* When using the command line argument ``--test-diff``, the output can now be sent to a specific reporter by also
  specifying the ``--test-reporter`` argument. For example, if running on a machine with a web browser, you can see
  the HTML version of the last diff(s) from job 1 with ``webchanges --test-diff 1 --test-reporter browser`` on your
  local browser.
* New filter ``remove-duplicate-lines``. Contributed by `Michael Sverdlin <https://github.com/sveder>`__ upstream `here
  <https://github.com/thp/urlwatch/pull/653>`__ (with modifications).
* New filter ``csv2text``. Contributed by `Michael Sverdlin <https://github.com/sveder>`__ upstream `here
  <https://github.com/thp/urlwatch/pull/658>`__ (with modifications).
* The ``html`` report type has a new job directive ``monospace`` which sets the output to use a monospace font.
  This can be useful e.g. for tabular text extracted by the ``pdf2text`` filter.
* The ``command_run`` report type has a new environment variable ``WEBCHANGES_CHANGED_JOBS_JSON``.
* Opt-in to use Playwright for jobs with ``use_browser: true`` instead of pyppeteer (see above).

Fixed
`````
* During conversion of Markdown to HTML,
  * Code blocks were not rendered without wrapping and in monospace font;
  * Spaces immediately after ````` (code block opening) were being dropped.
* The ``email`` reporter's ``sendmail`` sub-directive was not passing the ``from`` sub-directive (when specified) to
  the ``sendmail`` executable as an ``-f`` command line argument. Contributed by
  `Jonas Witschel <https://github.com/diabonas>`__ upstream `here <https://github.com/thp/urlwatch/pull/671>`__ (with
  modifications).
* HTML characters were not being unescaped when the job name is determined from the <title> tag of the data monitored
  (if present).
* Command line argument ``--test-diff`` was only showing the last diff instead of all saved ones.
* The ``command_run`` report type was not setting variables ``count`` and ``jobs`` (always 0). Contributed by
  `Brian Rak <https://github.com/devicenull>`__ in `#23 <https://github.com/mborsetti/webchanges/issues/23>`__.

Documentation
-------------
* Updated the "recipe" for monitoring Facebook public posts.
* Improved documentation for filter ``pdf2text``.

Internals
`````````
* Support for Python 3.10 (except for ``url`` jobs with ``use_browser`` using Pyppeteer since it does not yet support
  it; use Playwright instead).
* Improved speed of detection and handling of lines starting with spaces during conversion of Markdown to HTML.
* Logging (``--verbose``) now shows thread IDs to help with debugging.

Known issues
````````````
* Pyppeteer (used for ``url`` jobs with ``use_browser: true``) is now crashing during certain tests with Python 3.7.
  There will be no new development to fix this as the use of Pyppeteer will soon be deprecated in favor of Playwright.
  See above to start using Playwright now (highly suggested).


Version 3.8.3
------------------
2021-08-29

Fixed
`````
* Fixed incorrect handling of timeout when checking if new version has been released.

Internals
`````````
* DictType hints for configuration.


Version 3.8.2
------------------
2021-08-19

⚠ Breaking Changes (dependencies)
`````````````````````````````````
* Filter ``pdf2text``'s dependency Python package `pdftotext <https://github.com/jalan/pdftotext>`__ in its latest
  version 2.2.0 has changed the way it displays text to no longer try to emulate formatting (columns etc.). This is
  generally a welcome improvement as changes in formatting no longer trigger change reports, but if you want to
  return to the previous layout we have added a ``physical`` sub-directive which you need to set to ``true`` on the
  jobs affected. **Note that otherwise all your** ``pdf2text`` **jobs will report changes (in formatting) the first
  time they are run after the pdftotext Python package is updated**.

Changed
```````
* Updated default Chromium executables to revisions equivalent to Chromium 92.0.4515.131 (latest stable release); this
  fixes unsupported browser error thrown by certain websites. Use ``webchanges --chromium-directory`` to locate where
  older revision were downloaded to delete them manually.

Added
`````
* Filter ``pdf2text`` now supports the ``raw`` and ``physical`` sub-directives, which are passed to the underlying
  Python package `pdftotext <https://github.com/jalan/pdftotext>`__ (version 2.2.0 or higher).
* New ``--chromium-directory`` command line displays the directory where the downloaded Chromium executables are
  located to facilitate the deletion of older revisions.
* Footer now indicates if the run was made with a jobs file whose stem name is not the default 'jobs', to ease
  identification when running *webchanges* with a variety of jobs files.

Fixed
`````
* Fixed legacy code handling ``--edit-config`` command line argument to allow editing of a configuration file
  with YAML syntax errors (`#15 <https://github.com/mborsetti/webchanges/issues/15>`__ by
  `Markus Weimar <https://github.com/Markus00000>`__).
* Telegram reporter documentation was missing instructions on how to notify channels (`#16
  <https://github.com/mborsetti/webchanges/issues/16>`__ by `Sean Tauber <https://github.com/buzzeddesign>`__).

Internals
`````````
* Type hints are checked during pre-commit by `mypy <http://www.mypy-lang.org/>`__.
* Imports are rearranged during pre-commit by `isort <https://pycqa.github.io/isort/>`__.
* Now testing all database engines, including redis, and more, adding 4 percentage points of code coverage to 81%.
* The name of a FilterBase subclass is always its __kind__ + Filter (e.g. the class for ``element-by-id`` filter is
  named ElementByIDFilter and not GetElementByID)


Version 3.8.1
------------------
2021-08-03

Fixed
`````
* Files in the new _vendored directory are now installed correctly.


Version 3.8
------------------
2021-07-31

Added
`````
* ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) now recognize ``data`` and ``method`` directives,
  enabling e.g. to make a ``POST`` HTTP request using a browser with JavaScript support.
* New ``tz`` key for  ``report`` in the configuration sets the timezone for the diff in reports (useful if running
  e.g. on a cloud server in a different timezone). See `documentation
  <https://webchanges.readthedocs.io/en/stable/reporters.html#tz>`__.
* New ``run_command`` reporter to execute a command and pass the report text as its input. Suggested by `Marcos Alano
  <https://github.com/mhalano>`__ upstream `here <https://github.com/thp/urlwatch/issues/650>`__.
* New ``remove_repeated`` filter to remove repeated lines (similar to Unix's ``uniq``). Suggested by `Michael
  Sverdlin <https://github.com/Sveder>`__ upstream `here <https://github.com/thp/urlwatch/pull/653>`__.
* The ``user_visible_url`` job directive now applies to all type of jobs, including ``command`` ones. Suggested by
  `kongomongo <https://github.com/kongomongo>`__ upstream `here <https://github.com/thp/urlwatch/issue/608>`__.
* The ``--delete-snapshot`` command line argument now works with Redis database engine (``--database-engine redis``).
  Contributed by `Scott MacVicar <https://github.com/scottmac>`__ with pull request
  #`13 <https://github.com/mborsetti/webchanges/pull/13>`__.
* The ``execute`` filter (and ``shellpipe``) sets more environment variables to allow for more flexibility; see improved
  `documentation <https://webchanges.readthedocs.io/en/stable/filters.html#execute>`__ (including more examples).
* Negative job indices are allowed; for example, run ``webchanges -1`` to only run the last job of your jobs list, or
  ``webchanges --test -2`` to test the second to last job of your jobs list.
* Configuration file is now checked for invalid directives (e.g. typos) when program is run.
* Whenever a HTTP client error (4xx) response is received, in ``--verbose`` mode the content of the response is
  displayed with the error.
* If a newer version of **webchanges** has been released to PyPI, an advisory notice is printed to stdout and
  added to the report footer (if footer is enabled).

Fixed
`````
* The ``html2text`` filter's method ``strip_tags`` was returning HTML character references (e.g. &gt;, &#62;, &#x3e;)
  instead of the corresponding Unicode characters.
* Fixed a rare case when html report would not correctly reconstruct a clickable link from Markdown for items inside
  elements in a list.
* When using the ``--edit`` or ``--edit-config`` command line arguments to edit jobs or configuration files, symbolic
  links are no longer overwritten. Reported by `snowman <https://github.com/snowman>`__ upstream
  `here <https://github.com/thp/urlwatch/issues/604>`__.

Internals
`````````
* ``--verbose`` command line argument will now list configuration keys 'missing' from the file, keys for which default
  values have been used.
* ``tox`` testing can now be run in parallel using ``tox --parallel``.
* Additional testing, adding 3 percentage points of coverage to 78%.
* bump2version now follows `PEP440 <https://www.python.org/dev/peps/pep-0440/>`__ and has new documentation in
  the file ``.bumpversion.txt`` (cannot document ``.bumpversion.cfg`` as remarks get deleted at every version bump).
* Added a vendored version of packaging.version.parse() from `Packaging <https://www.pypi.com/project/packaging/>`__
  20.9, released on 2021-02-20, used to check if the version in PyPI is higher than the current one.
* Migrated from unmaintained Python package AppDirs to its friendly fork `platformdirs
  <https://github.com/platformdirs/platformdirs>`__, which is maintained and offers more functionality. Unless used
  by another package, you can uninstall appdirs with ``pip uninstall appdirs``.


Version 3.7
------------------
2021-06-27

⚠ Breaking Changes
``````````````````
* Removed Python 3.6 support to simplify code. Older Python versions are supported for 3 years after being obsoleted by
  a new major release; as Python 3.7 was released on 27 June 2018, the last date of Python 3.6 support was 26 June 2021

Changed
```````
* Improved ``telegram`` reporter now uses MarkdownV2 and preserves most formatting of HTML sites processed by the
  ``html2text`` filter, e.g. clickable links, bolding, underlining, italics and strikethrough

Added
`````
* New filter ``execute`` to filter the data using an executable without invoking the shell (as ``shellpipe`` does)
  and therefore exposing to additional security risks
* New sub-directive ``silent`` for ``telegram`` reporter to receive a notification with no sound (true/false) (default:
  false)
* Github Issues templates for bug reports and feature requests

Fixed
`````
* Job ``headers`` stored in the configuration file (``config.yaml``) are now merged correctly and case-insensitively
  with those present in the job (in ``jobs.yaml``). A header in the job replaces a header by the same name if already
  present in the configuration file, otherwise is added to the ones present in the configuration file.
* Fixed ``TypeError: expected string or bytes-like object`` error in cookiejar (called by requests module) caused by
  some ``cookies`` being read from the jobs YAML file in other formats

Internals
`````````
* Strengthened security with `bandit <https://pypi.org/project/bandit/>`__ to catch common security issues
* Standardized code formatting with `black <https://pypi.org/project/black/>`__
* Improved pre-commit speed by using local libraries when practical
* More improvements to type hinting (moving towards testing with `mypy <https://pypi.org/project/mypy/>`__)
* Removed module jobs_browser.py (needed only for Python 3.6)


Version 3.6.1
------------------
2021-05-28

Reminder
--------
Older Python versions are supported for 3 years after being obsoleted by a new major release. As Python 3.7 was
released on 27 June 2018, the codebase will be streamlined by removing support for Python 3.6 on or after 27 June 2021.

Added
`````
* Clearer results messages for ``--delete-snapshot`` command line argument

Fixed
`````
* First run would fail when creating new ``config.yaml`` file. Thanks to `David <https://github.com/notDavid>`__ in
  issue `#10 <https://github.com/mborsetti/webchanges/issues/10>`__.
* Use same run duration precision in all reports


Version 3.6
------------------
2021-05-14

Added
`````
* Run a subset of jobs by adding their index number(s) as command line arguments. For example, run ``webchanges 2 3`` to
  only run jobs #2 and #3 of your jobs list. Run ``webchanges --list`` to find the job numbers. Suggested by `Dan Brown
  <https://github.com/dbro>`__ upstream `here <https://github.com/thp/urlwatch/pull/641>`__. API is experimental and
  may change in the near future.
* Support for ``ftp://`` URLs to download a file from an ftp server

Fixed
`````
* Sequential job numbering (skip numbering empty jobs). Suggested by `Markus Weimar
  <https://github.com/Markus00000>`__ in issue `#9 <https://github.com/mborsetti/webchanges/issues/9>`__.
* Readthedocs.io failed to build autodoc API documentation
* Error processing jobs with URL/URIs starting with ``file:///``

Internals
`````````
* Improvements of errors and DeprecationWarnings during the processing of job directives and their inclusion in tests
* Additional testing adding 3 percentage points of coverage to 75%
* Temporary database being written during run is now in memory-first (handled by SQLite3) (speed improvement)
* Updated algorithm that assigns a job to a subclass based on directives found
* Migrated to using the `pathlib <https://docs.python.org/3/library/pathlib.html>`__ standard library


Version 3.5.1
------------------
2021-05-06

Fixed
`````
* Crash in ``RuntimeError: dictionary changed size during iteration`` with custom headers; updated testing scenarios
* Autodoc not building API documentation


Version 3.5
------------------
2021-05-04

Added
`````
* New sub-directives to the ``strip`` filter:

  * ``chars``: Set of characters to be removed (default: whitespace)
  * ``side``: One-sided removal, either ``left`` (leading characters) or ``right`` (trailing characters)
  * ``splitlines``: Whether to apply the filter on each line of text (true/false) (default: ``false``, i.e. apply to
    the entire data)
* ``--delete-snapshot`` command line argument: Removes the latest saved snapshot of a job from the database; useful
  if a change in a website (e.g. layout) requires modifying filters as invalid snapshot can be deleted and
  **webchanges** rerun to create a truthful diff
* ``--log-level`` command line argument to control the amount of logging displayed by the ``-v`` argument
* ``ignore_connection_errors``, ``ignore_timeout_errors``, ``ignore_too_many_redirects`` and ``ignore_http_error_codes``
  directives now work with ``url`` jobs having ``use_browser: true`` (i.e. using *Pyppeteer* when running in Python
  3.7 or higher

Changed
```````
* Diff-filter ``additions_only`` will no longer report additions that consist exclusively of added empty lines
  (issue `#6 <https://github.com/mborsetti/webchanges/issues/6>`__, contributed by `Fedora7
  <https://github.com/Fedora7>`__)
* Diff-filter ``deletions_only`` will no longer report deletions that consist exclusively of deleted empty lines
* The job's index number is included in error messages for clarity
* ``--smtp-password`` now checks that the credentials work with the SMTP server (i.e. logs in)

Fixed
`````
* First run after install was not creating new files correctly (inherited from *urlwatch*); now **webchanges** creates
  the default directory, config and/or jobs files if not found when running (issue `#8
  <https://github.com/mborsetti/webchanges/issues/8>`__, contributed  by `rtfgvb01 <https://github.com/rtfgvb01>`__)
* ``test-diff`` command line argument was showing historical diffs in wrong order; now showing most recent first
* An error is now raised when a ``url`` job with ``use_browser: true`` returns no data due to an HTTP error (e.g.
  proxy_authentication_required)
* Jobs were included in email subject line even if there was nothing to report after filtering with ``additions_only``
  or ``deletions_only``
* ``hexdump`` filter now correctly formats lines with less than 16 bytes
* ``sha1sum`` and ``hexdump`` filters now accept data that is bytes (not just text)
* An error is now raised when a legacy ``minidb`` database is found but cannot be converted because the ``minidb``
  package is not installed
* Removed extra unneeded file from being installed
* Wrong ETag was being captured when a URL redirection took place

Internals
`````````
* ``url`` jobs using ``use_browser: true`` (i.e. using *Pyppeteer*) now capture and save the ETag
* Snapshot timestamps are more accurate (reflect when the job was launched)
* Each job now has a run-specific unique index_number, which is assigned sequentially when loading jobs, to use in
  errors and logs for clarity
* Improvements in the function chunking text into numbered lines, which used by certain reporters (e.g. Telegram)
* More tests, increasing code coverage by an additional 7 percentage points to 72% (although keyring testing had to be
  dropped due to issues with GitHub Actions)
* Additional cleanup of code and documentation

Known issues
````````````
* ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) will at times display the below error message in
  stdout (terminal console). This does not affect **webchanges** as all data is downloaded, and hopefully it will be
  fixed in the future (see `Pyppeteer issue #225 <https://github.com/pyppeteer/pyppeteer/issues/225>`__):

  ``future: <Future finished exception=NetworkError('Protocol error Target.sendMessageToTarget: Target closed.')>``
  ``pyppeteer.errors.NetworkError: Protocol error Target.sendMessageToTarget: Target closed.``
  ``Future exception was never retrieved``


Version 3.4.1
------------------
2021-04-17

Internals
`````````
* Temporary database (``sqlite3`` database engine) is copied to permanent one exclusively using SQL code instead of
  partially using a Python loop

Known issues
````````````
* ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) will at times display the below error message in
  stdout (terminal console). This does not affect **webchanges** as all data is downloaded, and hopefully it will be
  fixed in the future (see `Pyppeteer issue #225 <https://github.com/pyppeteer/pyppeteer/issues/225>`__):

  ``future: <Future finished exception=NetworkError('Protocol error Target.sendMessageToTarget: Target closed.')>``
  ``pyppeteer.errors.NetworkError: Protocol error Target.sendMessageToTarget: Target closed.``
  ``Future exception was never retrieved``


Version 3.4
------------------
2021-04-12

⚠ Breaking Changes
``````````````````
* Fixed the database from growing unbounded to infinity. Fix only works when running in Python 3.7 or higher and using
  the new, default, ``sqlite3`` database engine. In this scenario only the latest 4 snapshots are kept, and older ones
  are purged after every run; the number is selectable with the new ``--max-snapshots`` command line argument. To keep
  the existing grow-to-infinity behavior, run **webchanges** with ``--max-snapshots 0``.

Added
`````
* ``--max-snapshots`` command line argument sets the number of snapshots to keep stored in the database; defaults to
  4. If set to 0 an unlimited number of snapshots will be kept. Only applies to Python 3.7 or higher and only works if
  the default ``sqlite3`` database is being used.
* ``no_redirects`` job directive (for ``url`` jobs) to disable GET/OPTIONS/POST/PUT/PATCH/DELETE/HEAD redirection
  (true/false). Suggested by `snowman <https://github.com/snowman>`__ upstream `here
  <https://github.com/thp/urlwatch/issues/635>`__.
* Reporter ``prowl`` for the `Prowl <https://prowlapp.com>`__ push notification client for iOS (only). Contributed
  by `nitz <https://github.com/nitz>`__ upstream in PR `633 <https://github.com/thp/urlwatch/pull/633>`__.
* Filter ``jq`` to parse, transform, and extract ASCII JSON data. Contributed by `robgmills
  <https://github.com/robgmills>`__ upstream in PR `626 <https://github.com/thp/urlwatch/pull/626>`__.
* Filter ``pretty-xml`` as an alternative to ``format-xml`` (backwards-compatible with *urlwatch* 2.28)
* Alert user when the jobs file contains unrecognized directives (e.g. typo)

Changed
```````
* Job name is truncated to 60 characters when derived from the title of a page (no directive ``name`` is found in a
  ``url`` job)
* ``--test-diff`` command line argument displays all saved snapshots (no longer limited to 10)

Fixed
`````
* Diff (change) data is no longer lost if **webchanges** is interrupted mid-execution or encounters an error in
  reporting: the permanent database is updated only at the very end (after reports are dispatched)
* ``use_browser: false`` was not being interpreted correctly
* Jobs file (e.g. ``jobs.yaml``) is now loaded only once per run

Internals
`````````
* Database ``sqlite3`` engine now saves new snapshots to a temporary database, which is copied over to the permanent one
  at execution end (i.e. database.close())
* Upgraded SMTP email message internals to use Python's `email.message.EmailMessage
  <https://docs.python.org/3/library/email.message.html#email.message.EmailMessage>`__ instead of ``email.mime``
  (obsolete)
* Pre-commit documentation linting using ``doc8``
* Added logging to ``sqlite3`` database engine
* Additional testing increasing overall code coverage by an additional 4 percentage points to 65%
* Renamed legacy module browser.py to jobs_browser.py for clarity
* Renamed class JobsYaml to YamlJobsStorage for consistency and clarity

Known issues
````````````
* ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) will at times display the below error message in
  stdout (terminal console). This does not affect **webchanges** as all data is downloaded, and hopefully it will be
  fixed in the future (see `Pyppeteer issue #225 <https://github.com/pyppeteer/pyppeteer/issues/225>`__):

  ``future: <Future finished exception=NetworkError('Protocol error Target.sendMessageToTarget: Target closed.')>``
  ``pyppeteer.errors.NetworkError: Protocol error Target.sendMessageToTarget: Target closed.``
  ``Future exception was never retrieved``


Version 3.2.6
------------------
2021-03-21

Changed
```````
* Tweaked colors (esp. green) of HTML reporter to work with Dark Mode
* Restored API documentation using Sphinx's autodoc (removed in 3.2.4 as it was not building correctly)

Internals
`````````
* Replaced custom atomic_rename function with built-in `os.replace()
  <https://docs.python.org/3/library/os.html#os.replace>`__ (new in Python 3.3) that does the same thing
* Added type hinting to the entire code
* Added new tests, increasing coverage to 61%
* GitHub Actions CI now runs faster as it's set to cache required packages from prior runs

Known issues
````````````
* Discovered that upstream (legacy) *urlwatch* 2.22 code has the database growing to infinity; run ``webchanges
  --clean-cache`` periodically to discard old snapshots until this is addressed in a future release
* ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) will at times display the below error message in
  stdout (terminal console). This does not affect **webchanges** as all data is downloaded, and hopefully it will be
  fixed in the future (see `Pyppeteer issue #225 <https://github.com/pyppeteer/pyppeteer/issues/225>`__):

  ``future: <Future finished exception=NetworkError('Protocol error Target.sendMessageToTarget: Target closed.')>``
  ``pyppeteer.errors.NetworkError: Protocol error Target.sendMessageToTarget: Target closed.``
  ``Future exception was never retrieved``


Version 3.2
------------------
2021-03-08

Added
`````
* Job directive ``note``: adds a freetext note appearing in the report after the job header
* Job directive ``wait_for_navigation`` for ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*): wait for
  navigation to reach a URL starting with the specified one before extracting content. Useful when the URL redirects
  elsewhere before displaying content you're interested in and *Pyppeteer* would capture the intermediate page.
* command line argument ``--rollback-cache TIMESTAMP``: rollback the snapshot database to a previous time, useful when
  you miss notifications; see `here <https://webchanges.readthedocs.io/en/stable/cli.html#rollback-cache>`__. Does not
  work with database engine ``minidb`` or ``textfiles``.
* command line argument ``--cache-engine ENGINE``: specify ``minidb`` to continue using the database structure used
  in prior versions and *urlwatch* 2. New default ``sqlite3`` creates a smaller database due to data compression with
  `msgpack <https://msgpack.org/index.html>`__ and offers additional features; migration from old minidb database is
  done automatically and the old database preserved for manual deletion.
* Job directive ``block_elements`` for ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) (⚠ ignored in
  Python < 3.7) (experimental feature): specify `resource types
  <https://developer.mozilla.org/en-US/docs/Mozilla/Add-ons/WebExtensions/API/webRequest/ResourceType>`__ (elements) to
  skip requesting (downloading) in order to speed up retrieval of the content; only resource types `supported by
  Chromium <https://developer.chrome.com/docs/extensions/reference/webRequest/#type-ResourceType>`__ are allowed
  (typical list includes ``stylesheet``, ``font``, ``image``, and ``media``). ⚠ On certain sites it seems to totally
  freeze execution; test before use.

Changed
```````
* A new, more efficient indexed database is used and only the most recent saved snapshot is migrated the first time you
  run this version. This has no effect on the ordinary use of the program other than reducing the number of historical
  results from ``--test-diffs`` util more snapshots are captured. To continue using the legacy database format, launch
  with ``database-engine minidb`` and ensure that the package ``minidb`` is installed.
* If any jobs have ``use_browser: true`` (i.e. are using *Pyppeteer*), the maximum number of concurrent threads is set
  to the number of available CPUs instead of the `default
  <https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.ThreadPoolExecutor>`__ to avoid
  instability due to *Pyppeteer*'s high usage of CPU
* Default configuration now specifies the use of Chromium revisions equivalent to Chrome 89.0.4389.72
  for ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) to increase stability. Note: if you already have
  a configuration file and want to upgrade to this version, see `here
  <https://webchanges.readthedocs.io/en/stable/advanced.html#using-a-chromium-revision-matching-a-google-chrome-chromium-release>`__.
  The Chromium revisions used now are 'linux': 843831, 'win64': 843846, 'win32': 843832, and 'mac': 843846.
* Temporarily removed code autodoc from the documentation as it was not building correctly

Fixed
`````
* Specifying ``chromium_revision`` had no effect (bug introduced in version 3.1.0)
* Improved the text of the error message when ``jobs.yaml`` has a mistake in the job parameters

Internals
`````````
* Removed dependency on ``minidb`` package and are now directly using Python's built-in ``sqlite3``, allowing for better
  control and increased functionality
* Database is now smaller due to data compression with `msgpack <https://msgpack.org/index.html>`__
* Migration from an old schema database is automatic and the last snapshot for each job will be migrated to the new one,
  preserving the old database file for manual deletion
* No longer backing up database to \*.bak now that it can be rolled back
* New command line argument ``--database-engine`` allows selecting engine and accepts ``sqlite3`` (default),
  ``minidb`` (legacy compatibility, requires package by the same name) and ``textfiles`` (creates a text file of the
  latest snapshot for each job)
* When running in Python 3.7 or higher, jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) are a bit more reliable
  as they are now launched using ``asyncio.run()``, and therefore Python takes care of managing the asyncio event loop,
  finalizing asynchronous generators, and closing the threadpool, tasks that previously were handled by custom code
* 11 percentage point increase in code testing coverage, now also testing jobs that retrieve content from the internet
  and (for Python 3.7 and up) use *Pyppeteer*

Known issues
````````````
* ``url`` jobs with ``use_browser: true`` (i.e. using *Pyppeteer*) will at times display the below error message in
  stdout (terminal console). This does not affect **webchanges** as all data is downloaded, and hopefully it will be
  fixed in the future (see `Pyppeteer issue #225 <https://github.com/pyppeteer/pyppeteer/issues/225>`__):

  ``future: <Future finished exception=NetworkError('Protocol error Target.sendMessageToTarget: Target closed.')>``
  ``pyppeteer.errors.NetworkError: Protocol error Target.sendMessageToTarget: Target closed.``
  ``Future exception was never retrieved``


Version 3.1.1
------------------
2021-02-08

Fixed
`````
* Documentation was failing to build at https://webchanges.readthedocs.io/


Version 3.1
------------------
2021-02-07

Added
`````
* Can specify different values of ``chromium_revision`` (used in jobs with ``use_browser" true``, i.e. using
  *Pyppeteer*) based on OS by specifying keys ``linux``, ``mac``, ``win32`` and/or ``win64``
* If ``shellpipe`` filter returns an error it now shows the error text
* Show deprecation warning if running on the lowest Python version supported (mentioning the 3 years support from the
  release date of the next major version)

Fixed
`````
* ``telegram`` reporter's ``chat_id`` can be numeric (fixes # `610 <https://github.com/thp/urlwatch/issues/610>`__
  upstream by `ramelito <https://github.com/ramelito>`__)

Internals
`````````
* First PyPI release with new continuous integration (CI) and continuous delivery (CD) pipeline based on `bump2version
  <https://pypi.org/project/bump2version/>`__, git tags, and `GitHub Actions <https://docs.github.com/en/actions>`__
* Moved continuous integration (CI) testing from Travis to `GitHub Actions <https://docs.github.com/en/actions>`__
* Moved linting (flake8) and documentation build testing from pytest to the `pre-commit
  <https://pre-commit.com>`__ framework
* Added automated pre-commit local testing using `tox <https://tox.readthedocs.io/en/latest/>`__
* Added continuous integration (CI) testing on macOS platform


Version 3.0.3
------------------
2020-12-21

⚠ Breaking Changes
``````````````````
* Compatibility with *urlwatch* 2.22, including the ⚠ breaking change of removing the ability to write custom filters
  that do not take a subfilter as argument (see `here
  <https://urlwatch.readthedocs.io/en/latest/deprecated.html#filters-without-subfilters-since-2-22>`__ upstream)
* Inadvertently released as a PATCH instead of a MAJOR release as it should have been under `Semantic Versioning
  <https://semver.org/spec/v2.0.0.html#semantic-versioning-200>`__ rules given the incompatible API change upstream (see
  discussion `here <https://github.com/thp/urlwatch/pull/600#issuecomment-754525630>`__ upstream)

Added
`````
* New job sub-directive ``user_visible_url`` to replace the URL in reports, useful e.g. if the watched URL is a REST
  API endpoint but you want to link to the webpage instead (# `590 <https://github.com/thp/urlwatch/pull/590>`__
  upstream by `huxiba <https://github.com/huxiba>`__)

Changed
```````
* The Markdown reporter now supports limiting the report length via the ``max_length`` parameter of the ``submit``
  method. The length limiting logic is smart in the sense that it will try trimming the details first, followed by
  omitting them completely, followed by omitting the summary. If a part of the report is omitted, a note about this is
  added to the report. (# `572 <https://github.com/thp/urlwatch/issues/572>`__ upstream by `Denis Kasak
  <https://github.com/dkasak>`__)

Fixed
`````
* Make imports thread-safe. This might increase startup times a bit, as dependencies are imported on boot instead of
  when first used, but importing in Python is not (yet) thread-safe, so we cannot import new modules from the parallel
  worker threads reliably (# `559 <https://github.com/thp/urlwatch/issues/559>`__ upstream by `Scott MacVicar
  <https://github.com/scottmac>`__)
* Write Unicode-compatible YAML files

Internals
`````````
* Upgraded to use of `subprocess.run <https://docs.python.org/3/library/subprocess.html#subprocess.run>`__


Version 3.0.2
------------------
2020-12-06

Fixed
`````
* Logic error in reading ``EDITOR`` environment variable (# `1 <https://github.com/mborsetti/webchanges/issues/1>`__
  contributed by `MazdaFunSun <https://github.com/mazdafunsunn>`__)


Version 3.0.1
------------------
2020-12-05

Added
`````
* New ``format-json`` sub-directive ``sort_keys`` sets whether JSON dictionaries should be sorted (defaults to false)
* New ``markdown`` directive for ``webhook`` reporter for services such as Mattermost, which expects
  Markdown-formatted text
* Code autodoc, highlighting just how badly the code needs documentation!
* Output from ``diff_tool: wdiff`` is colorized in html reports
* Reports now show date/time of diffs when using an external ``diff_tool``

Changed and deprecated
``````````````````````
* Reporter ``slack`` has been renamed to ``webhook`` as it works with any webhook-enabled service such as Discord.
  Updated documentation with Discord example. The name ``slack``, while deprecated and in line to be removed in a future
  release, is still recognized.
* Improvements in report colorization code

Fixed
`````
* Fixed ``format-json`` filter from unexpectedly reordering contents of dictionaries
* Fixed documentation for ``additions_only`` and ``deletions_only`` to specify that value of true is required
* No longer creating a config directory if command line contains both ``--config`` and ``--urls``. Allow running on
  read-only systems (e.g. using redis or a database cache residing on a writeable volume)
* Deprecation warnings now use the ``DeprecationWarning`` category, which is always printed
* All filters take a subfilter (# `600 <https://github.com/thp/urlwatch/pull/600>`__ upstream by `Martin Monperrus
  <https://github.com/monperrus>`__)


Version 3.0
------------------
2020-11-12

Milestone
`````````
Initial release of **webchanges**, based on reworking of code from *urlwatch* 2.21 dated 30 July 2020.

Added
`````
Relative to *urlwatch* 2.21:

* If no job ``name`` is provided, the title of an HTML page will be used for a job name in reports
* The Python ``html2text`` package (used by the ``html2text`` filter, previously known as ``pyhtml2text``) is now
  initialized with the following purpose-optimized non-default `options
  <https://github.com/Alir3z4/html2text/blob/master/docs/usage.md#available-options>`__: unicode_snob = True,
  body_width = 0, single_line_break = True, and ignore_images = True
* The output from ``html2text`` filter is reconstructed into HTML (for html reports), preserving basic formatting
  such as bolding, italics, underlining, list bullets, etc. as well as, most importantly, rebuilding clickable links
* HTML formatting uses color (green or red) and strikethrough to mark added and deleted lines
* HTML formatting is radically more legible and useful, including long lines wrapping around
* HTML reports are now rendered correctly by email clients who override stylesheets (e.g. Gmail)
* Filter ``format-xml`` reformats (pretty-prints) XML
* ``webchanges --errors`` will run all jobs and list all errors and empty responses (after filtering)
* Browser jobs now recognize ``cookies``, ``headers``, ``http_proxy``, ``https_proxy``, and ``timeout`` sub-directives
* The revision number of Chromium browser to use can be selected with ``chromium_revision``
* Can set the user directory for the Chromium browser with ``user_data_dir``
* Chromium can be directed to ignore HTTPs errors with ``ignore_https_errors``
* Chromium can be directed as to when to consider a page loaded with ``wait_until``
* Additional command line arguments can be passed to Chromium with ``switches``
* New ``browser`` reporter to display HTML-formatted report on a local browser
  when monitoring only new content)
* New ``additions_only`` directive to report only added lines (useful when monitoring only new content)
* New ``deletions_only`` directive to report only deleted lines
* New ``contextlines`` directive to set the number of context lines in the unified diff
* Support for Python Version 3.9
* Backward compatibility with *urlwatch* 2.21 (except running on Python 3.5 or using ``lynx``, which is replaced by
  the built-in ``html2text`` filter)

Changed and deprecated
``````````````````````
Relative to *urlwatch* 2.21:

* Navigation by full browser is now accomplished by specifying the ``url`` and adding the ``use_browser: true``
  directive. The ``navigate`` directive has been deprecated for clarity and will trigger a warning; it will be
  removed in a future release
* The name of the default program configuration file has been changed to ``config.yaml``; if at program launch
  ``urlwatch.yaml`` is found and no ``config.yaml`` exists, it is copied over for backward-compatibility.
* In Windows, the location of config files has been moved to ``%USERPROFILE%\Documents\webchanges``
  where they can be more easily edited (they are indexed there) and backed up
* The ``html2text`` filter defaults to using the Python ``html2text`` package (with optimized defaults) instead of
  ``re``
* ``keyring`` Python package is no longer installed by default
* ``html2text`` and ``markdown2`` Python packages are installed by default
* Installation of Python packages required by a feature is now made easier with pip extras (e.g. ``pip install -U
  webchanges[ocr,pdf2text]``)
* The name of the default job's configuration file has been changed to ``jobs.yaml``; if at program launch ``urls.yaml``
  is found and no ``jobs.yaml`` exists, it is copied over for backward-compatibility
* The ``html2text`` filter's ``re`` method has been renamed ``strip_tags``, which is deprecated and will trigger a
  warning
* The ``grep`` filter has been renamed ``keep_lines_containing``, which is deprecated and will trigger a warning; it
  will be removed in a future release
* The ``grepi`` filter has been renamed ``delete_lines_containing``, which is deprecated and will trigger a warning; it
  will be removed in a future release
* Both the ``keep_lines_containing`` and ``delete_lines_containing`` accept ``text`` (default) in addition to ``re``
  (regular expressions)
* ``--test`` command line argument is used to test a job (formerly ``--test-filter``, deprecated and will be removed in
  a future release)
* ``--test-diff`` command line argument is used to test a jobs' diff (formerly ``--test-diff-filter``, deprecated and
  will be removed in a future release)
* ``-V`` command line argument added as an alias to ``--version``
* If a filename for ``--jobs``, ``--config`` or ``--hooks`` is supplied without a path and the file is not present in
  the current directory, **webchanges** now looks for it in the default configuration directory
* If a filename for ``--jobs`` or ``--config`` is supplied without a '.yaml' suffix, **webchanges** now looks for one
  with such a suffix
* In Windows, ``--edit`` defaults to using built-in notepad.exe if %EDITOR% or %VISUAL% are not set
* When using ``--job`` command line argument, if there's no file by that name in the specified directory will look in
  the default one before giving up.
* The use of the ``kind`` directive in ``jobs.yaml`` configuration files has been deprecated (but is, for now, still
  used internally); it will be removed in a future release
* The ``slack`` webhook reporter allows the setting of maximum report length (for, e.g., usage with Discord) using the
  ``max_message_length`` sub-directive
* Legacy ``lib/hooks.py`` file is no longer supported; ``hooks.py`` needs to be in the same directory as the
  configuration files.
* The database (cache) file is backed up at every run to \*.bak
* The mix of default and optional dependencies has been updated (see documentation) to enable "Just works"
* Dependencies are now specified as PyPI `extras
  <https://stackoverflow.com/questions/52474931/what-is-extra-in-pypi-dependency>`__ to simplify their installation
* Changed timing from `datetime <https://docs.python.org/3/library/datetime.html>`__ to `timeit.default_timer
  <https://docs.python.org/3/library/timeit.html#timeit.default_timer>`__
* Upgraded concurrent execution loop to `concurrent.futures.ThreadPoolExecutor.map
  <https://docs.python.org/3/library/concurrent.futures.html#concurrent.futures.Executor.map>`__
* Reports' elapsed time now always has at least 2 significant digits
* Expanded (only slightly) testing
* Using flake8 to check PEP-8 compliance and more
* Using coverage to check unit testing coverage
* Upgraded Travis CI to Python Version 3.9 from Version 3.9-dev and cleaned up pip installs

Removed
```````
Relative to *urlwatch* 2.21:

* The ``html2text`` filter's ``lynx`` method is no longer supported; use ``html2text`` instead
* Python 3.5 (obsoleted by 3.6 on December 23, 2016) is no longer supported

Fixed
`````
Relative to *urlwatch* 2.21:

* The ``html2text`` filter's ``html2text`` method defaults to Unicode handling
* HTML href links ending with spaces are no longer broken by ``xpath`` replacing spaces with ``%20``
* Initial config file no longer has directives sorted alphabetically, but are saved logically (e.g. 'enabled' is always
  the first sub-directive)
* The presence of the ``data`` directive in a job would force the method to POST preventing PUTs

Security
````````
Relative to *urlwatch* 2.21:

* None

Documentation changes
`````````````````````
Relative to *urlwatch* 2.21:

* Complete rewrite of the documentation

Known bugs
``````````
* None
