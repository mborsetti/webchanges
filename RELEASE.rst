Reminder
````````
Older Python versions are supported for 3 years after being obsoleted by a new major release. As Python 3.13 was
released on 7 October 2024, the codebase will be streamlined by removing support for Python 3.12 on or after 7
October 2027.

⚠ Breaking Changes
``````````````````
* The ``markdown_extras`` (https://webchanges.readthedocs.io/en/stable/jobs.html#markdown-extras) job directive now
  supports only ``middle-word-em`` and ``smarty-pants``. The other options it accepted were specific to the
  ``markdown2`` library, which has been replaced (see below); they are ignored, with a warning. ``strike`` and
  ``target-blank-links`` can be removed, as they are always on.

⚠ Upgrade Notes
```````````````
* HTML reports: Markdown data can look slightly different, as it is now converted following the CommonMark
  (https://commonmark.org/) standard. For example, ``#text`` without a space is no longer a heading, and some emphasis
  markers next to punctuation (e.g. in ``_int_ _|__None_``) are paired differently. Only the report changes, not the
  data that is saved and compared, so this does not trigger notifications by itself.
* HTML reports: HTML tags in data that is neither HTML nor Markdown (e.g. plain text, JSON or the output of a command)
  are now always shown as text. Before, the ``unified`` and ``deepdiff`` differs, and the report of a new job with
  ``monospace: true``, rendered them. If a command outputs HTML that you want to see as such, set ``is_markdown``
  (https://webchanges.readthedocs.io/en/stable/jobs.html#is-markdown) to true.
* HTML reports: Scripts, frames, plugins and forms in the data no longer work (see Security below).

Added
`````
* Browser jobs: The new ``executable_path`` (https://webchanges.readthedocs.io/en/stable/jobs.html#executable-path)
  directive launches the browser executable at the given path instead of the one selected by ``use_browser``, for
  example a Chromium installed with the operating system. Legacy jobs that have it also work, for backward
  compatibility.
* Browser jobs: Documented the ``WEBCHANGES_BROWSER_PATH`` environment variable, which sets the browser executable for
  every browser job; a job's ``executable_path`` takes precedence over it. A leading ``~`` in either is now expanded to
  the home directory.
* Reports: The new sub-directive ``report_new`` of the ``text``, ``html`` and ``markdown`` reports
  (https://webchanges.readthedocs.io/en/stable/reports.html#reports), when set to false, leaves out the content of new
  jobs.
* Jobs: The directive ``comment`` is accepted as ``note`` (https://webchanges.readthedocs.io/en/stable/jobs.html#note),
  for backward compatibility.

Changed
```````
* Browser jobs: ``connect_over_cdp: true`` now attaches to the Google Chrome you have open, whatever port it uses, if
  you have turned on remote debugging in it at ``chrome://inspect/#remote-debugging``. If Chrome is not open, or remote
  debugging is off, the job fails with an error; no browser is started. Before, it attached to a browser on port 58489:
  to still do that, set the directive to ``ws://127.0.0.1:58489/devtools/browser``. See
  https://webchanges.readthedocs.io/en/stable/jobs.html#connect-over-cdp.
* Reports: Markdown is now converted to HTML with markdown-it-py (https://github.com/executablebooks/markdown-it-py)
  instead of ``markdown2``. ``markdown2`` can take minutes on a line made to be slow to convert (see Security below) and
  has no released fix; ``markdown-it-py`` takes a time that is linear with the length of the line, is about four times
  faster on ordinary lines, follows the CommonMark standard, and is much more widely used. It is installed automatically
  when upgrading.

Removed
```````
* The ``ai_google`` differ and the AI summary of the ``image`` differ no longer read the API key from the environment
  variable ``GOOGLE_AI_API_KEY``, deprecated since version 3.31.0 (30 July 2025, 17 months ago); set ``GEMINI_API_KEY``
  instead.

Fixed
`````
* ``wdiff`` differ: Much faster when a large block of lines changes. Markdown links whose URL has parentheses and linked
  images are now kept whole.
* ``unified`` differ: Links in HTML data are no longer garbled in HTML reports.
* Legacy configuration files with all of their default settings are no longer rejected, nor is
  ``diff: unified-unescaped``. The old names of directives, such as ``filter``, are now accepted also in
  ``job_defaults``. See https://webchanges.readthedocs.io/en/stable/upgrading.html#upgrading-changes.
* Jobs with both of the deprecated ``http_proxy`` and ``https_proxy`` directives now use the one matching the scheme of
  the URL, instead of always ``https_proxy`` (see https://webchanges.readthedocs.io/en/stable/jobs.html#proxy).
* A ``proxy`` that is empty is now the same as one that is not set, instead of making the job fail.
* Browser jobs: ``connect_over_cdp`` no longer fails with versions of Playwright older than 1.58.
* Markdown reports (e.g. the ``telegram`` reporter): The ``note`` of a job is now shown under its header, as in the
  other reports.

Security
````````
* HTML reports: A monitored website could run scripts in a report opened in a browser (e.g. with the ``browser``
  reporter), or redirect it to another page, by including HTML in its data or in the page title used as the job's name.
  Reports now have a Content Security Policy (https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CSP) that stops
  scripts, frames, plugins and forms, ``<meta>`` tags in the data are shown as text, and data that isn't HTML is always
  escaped. In reStructuredText data, the directives that include files or raw HTML are ignored. See
  https://webchanges.readthedocs.io/en/stable/reports.html#html.
* HTML reports, with any differ: A monitored website could stall a run by serving a page whose Markdown (e.g. from the
  ``html2text`` filter) has a line with many links or brackets that are not closed, due to the time the ``markdown2``
  library takes to convert it (its issue 750: https://github.com/trentm/python-markdown2/issues/750). The library has
  been replaced.
* HTML reports, ``unified`` differ: A monitored website could stall a run by serving text with a very long line of words
  joined by hyphens, due to the time taken to look for links in it. This time is now linear with its length.
* ``wdiff`` differ: A monitored website could stall a run by serving data made to be slow to compare, such as HTML with
  many comments that are not closed (GHSA-r48x-85qj-qfrr; versions 3.40.0 and 3.40.1). The time to split data into words
  now grows linearly with its length, and a block of changed lines with more than about 20,000 words is reported as
  replaced (see https://webchanges.readthedocs.io/en/stable/differs.html#wdiff-diff). Reported by Siwen Jin, Jiahao
  Zeng, Yanwei Sun and Zifeng Kang.

Internals
`````````
* Updated the vendored fallback copies of ``typeguard`` from v4.6.1 to v4.8.0 (checks the contents of more types, such
  as ``Counter`` and ``ValuesView``, and type aliases with parameters), of ``httpx2``'s ``Headers`` class from v2.16.2
  to v2.18.4 (the error for a value that cannot be encoded names its header) and of ``packaging``'s ``Version`` class
  from v26.3 to v26.4 (no change in what webchanges uses).
