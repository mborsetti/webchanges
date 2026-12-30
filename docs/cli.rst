.. _command_line:

======================
Command line arguments
======================


Overview
--------

.. code-block to column ~103 only; beyond has horizontal scroll bar
   1234567890123456789012345678901234567890123456789012345678901234567890123456789012345678901234567890123

.. literalinclude:: cli_help.txt
   :language: text


.. _job_subset:

Select subset of jobs
---------------------
Add job index number(s) (a "joblist") to the command line to run a subset of jobs; for example, ``webchanges 2 3 9``
will only run jobs #2, #3, and #9, and ``webchanges -1`` will only run the last job. Find the index numbering of your
jobs by running ``webchanges --list``.

Wherever a command line argument takes a job, you can also select it by its ``name``, its URL (or
``user_visible_url``) or its command, e.g. ``webchanges --test "Example news"``. If more than one job matches, the
error message lists them; select the one you want by its index number instead. A job selected more than once in a
joblist runs only once.

.. versionadded:: 3.6

.. versionchanged:: 3.8
   Accepts negative indices.

.. versionchanged:: 3.39
   Jobs can be selected by their ``name``; a query matching more than one job is an error.


.. _tags_cli:

Select subset of jobs by tag
----------------------------
Use ``--tags`` to run only the jobs having any of the tags listed in their :ref:`tags <tags>` job directive; for
example, ``webchanges --tags personal`` will only run the jobs tagged ``personal``. The argument takes a
comma-separated list of tags and can be repeated, so ``webchanges --tags personal,team`` and ``webchanges --tags
personal --tags team`` are equivalent and both run the jobs tagged ``personal`` **or** ``team``.

Jobs without a ``tags`` directive are never selected by ``--tags``. When combined with a joblist, both restrictions
apply.

.. versionadded:: 3.38


.. _cli_jobs:

Custom job file specification
-----------------------------

By default, the job file is named ``jobs.yaml`` and is located in the following directory:

* Linux: ``~/.config/webchanges``
* macOS: ``~/Library/Application Support/webchanges``
* Windows: ``%USERPROFILE%\Documents\webchanges`` (the webchanges folder within your Documents folder)

Use the ``--jobs`` command line argument to specify a file with a different name or location, a `glob pattern
<https://en.wikipedia.org/wiki/Glob_(programming)>`__ for multiple files, or a directory for all the ``*.yaml`` files in
its tree (the contents of the files found will be combined). To avoid typing it at every run, use the ``jobs``
directive in the configuration file instead (see :ref:`here <config_jobs>`); ``--jobs`` overrides it.

- If you specify a file name without a directory, :program:`webchanges` searches:
  1. The current directory
  2. The default directory (if not found in the current directory)

- If you specify a file name without a suffix and the file is not found, :program:`webchanges` will attempt to load a
  file with the ``.yaml`` suffix.
- If you specify a file name that does not start with ``jobs``, :program:`webchanges` will attempt to load a file with a
  ``jobs-`` prefix (and one with both a ``jobs-`` prefix and a ``.yaml`` suffix).

  Example: ``--jobs test`` is equivalent to ``--jobs test`` or ``--jobs test.yaml`` or ``--jobs jobs-test`` or
  ``--jobs jobs-test.yaml`` and the first matching file will be loaded.

Multiple job files
^^^^^^^^^^^^^^^^^^

To load multiple job files in a single run, glob patterns and directories are supported, as well as repeating the
``--jobs`` argument:

``webchanges --jobs file1.yaml --jobs file2.yaml --jobs morningrun/*.yaml --jobs eveningrun``

A glob pattern can include ``**`` to match any number of subdirectories (e.g. ``--jobs "jobs/**/*.yaml"``), and a
directory (``eveningrun`` above) stands for all the ``*.yaml`` files in it and in its subdirectories.

The contents of all specified files will be combined by appending them in the order the arguments are given, with the
files matching the same glob pattern or directory in alphabetical order.

The same applies to the ``--hooks`` argument, where a directory stands for all the ``*.py`` files in its tree.

The command line arguments that rewrite the jobs file (``--enable``, ``--disable``, ``--add``, ``--delete`` and
``--change-location``) cannot be
used with multiple jobs files: select the file to modify with ``--jobs`` (which overrides the configuration file's
``jobs`` directive), e.g. ``webchanges --jobs jobs/news.yaml --delete 3``.


.. versionchanged:: 3.25
   Added ability to repeat the argument multiple times.

.. versionchanged:: 3.38
   Added directories; files are combined in a consistent order (it could previously change from run to run).


.. _smart-file-specification:

Smart file specification
========================

The command-line arguments ``--jobs``, ``--config``, and ``--hooks`` feature a "smart file specification" capability.
This allows you to provide a shorthand name for your files, and  :program:`webchanges` will automatically search for
several variations of that name.

The search process is as follows:

*   **For** ``--jobs <name>``:
    #. ``<name>``
    #. ``<name>.yaml``
    #. ``jobs-<name>``
    #. ``jobs-<name>.yaml``

    *Example:* ``--jobs myjobs`` will look for ``myjobs``, then ``myjobs.yaml``, ``jobs-myjobs``, and finally
    ``jobs-myjobs.yaml``.

*   **For** ``--config <name>``:
    #. ``<name>``
    #. ``<name>.yaml``
    #. ``config-<name>``
    #. ``config-<name>.yaml``

    *Example:* ``--config myconfig`` will look for ``myconfig``, then ``myconfig.yaml``, ``config-myconfig``, and
    finally ``config-myconfig.yaml``.

*   **For** ``--hooks <name>``:
    #. ``<name>``
    #. ``<name>.py``
    #. ``hooks-<name>``
    #. ``hooks-<name>.py``

    *Example:* ``--hooks myhooks`` will look for ``myhooks``, then ``myhooks.py``, ``hooks-myhooks``, and
    finally ``hooks-myhooks.py``.

This also applies to the ``jobs`` and ``hooks`` directives of the configuration file (see :ref:`here <config_jobs>`).

.. versionchanged::  3.31
   Added prefix and expanded from ``--jobs`` to also include ``--config`` and ``--hooks``.


.. _list:

List jobs and their index number
--------------------------------
You can list all the jobs in a jobs file by using the command line argument ``--list``. You can filter this list by
following this argument with a `Python regular expression
<https://docs.python.org/3/library/re.html#regular-expression-syntax>`__. For example ``--list blue`` will list only
jobs that have the word 'blue' in their listing name (but not 'BLUE'), while ``--list (?i)blue`` will do the same but
in a `case-insensitive manner <https://docs.python.org/3/library/re.html#re.I>`__.

.. versionchanged:: 3.25
   Added ability to filter list using a RegEx.


.. _enable_disable:

Enable or disable a job
-----------------------
You can disable a job, so that it is no longer run but stays in the jobs file, with the command line argument
``--disable`` followed by the job's index number (as per ``--list``), name, or URL/command; ``--enable`` undoes it. For
example:

.. code-block:: bash

   webchanges --disable 3
   webchanges --enable "Weather forecast"

These set the job's :ref:`enabled` directive: ``--disable`` sets ``enabled: false``, and ``--enable`` removes the
directive (or sets ``enabled: true`` if :ref:`job_defaults <job_defaults>` would otherwise keep the job disabled).

.. warning::

   To do so, :program:`webchanges` **rewrites the whole jobs file from the jobs it has loaded, so every remark
   (comment) in the file is lost**, and so is its formatting: directives are written in a standard order and layout,
   and deprecated ones with their current names. This cannot be undone. When run from a terminal, you are asked to
   confirm first.

   To keep your remarks, edit the ``enabled`` directive yourself instead, e.g. with ``webchanges --edit-jobs``.

Nothing is rewritten if the job already is enabled (or disabled). These arguments cannot be used with multiple jobs
files (see :ref:`here <cli_jobs>`).

.. versionadded:: 3.39
   For backward compatibility.


.. _error:

Show errors and no-data jobs
----------------------------
You can run all jobs and see those that result in an error or who, after filtering, return no data, by running
:program:`webchanges` with the ``--error`` command line argument. This can help with detecting jobs that may no longer
be monitoring resources as expected. No snapshots are saved from this run.

To restrict the check to a subset of jobs, append a "joblist" of job index numbers (as per ``--list``) and/or
URLs/commands to the command line; for example, ``webchanges --errors 2 5 9`` will check only jobs 2, 5 and 9.
Without a joblist, all enabled jobs are checked.

.. warning::
   Do not use this argument to test newly modified jobs since it does `conditional requests
   <https://developer.mozilla.org/en-US/docs/Web/HTTP/Conditional_requests>`__ on websites, and those reporting
   no changes since the time :program:`webchanges` saved a snapshot are skipped. Use ``--test`` instead. To remove a
   blank snapshot use ``--delete-snapshot``; to see the saved snapshots use ``--dump-history``.

By default, the output will go to :ref:`stdout`, but you can add any :ref:`reporter <reporters>` name to the command
line argument to have the output use that reporter. For example, to be notified by email of any errors, run the
following:

.. code-block:: bash

   webchanges --error email

Please note that since no reporting is involved, ``--error`` runs faster than a regular run and this has been known to
cause DNS errors (e.g. ``[Errno-3] Try again``) when using a slow resolver (see `here
<https://github.com/mborsetti/webchanges/issues/88>`__). To reduce this (and other) errors,  ``--max_workers`` is
defaulted to 1 (no parallel job execution).

.. versionchanged:: 3.17
   Send output to any reporter.

.. versionchanged:: 3.18
   Use conditional requests to improve speed.

.. versionchanged:: 3.31
   Default ``--max-workers`` to 1 to reduce spurious errors.

.. versionchanged:: 3.36
   Honor a "joblist" of positional ``JOB(S)`` arguments to restrict the check to a subset of jobs.



.. _test:

Test run a job or check config and job files for errors
-------------------------------------------------------
You can test a job and its filter by using the command line argument ``--test`` followed by the job index number
(from ``--list``) or its URL/command; :program:`webchanges` will display the filtered output. This allows to easily
test changes in filters. Use a negative index number to select a job from the bottom of your job list (i.e. -1 is the
last job, -2 is the second to last job, etc.).

Combine ``--test`` with ``--verbose`` to get more information, for example the text returned from a website with a 4xx
(client error) status code, or, if using ``use_browser: true``, save to a temporary folder in case of failure a
screenshot, a full page image, and the HTML contents of the page (see log for filenames):

.. code-block:: bash

   webchanges --verbose --test 1

The output of the test can be redirected to any reporter by combining it with --test-reporter:

.. code-block:: bash

   webchanges --verbose --test 1 --test-reporter browser

Please note that ``max_tries`` will be ignored by ``--test``.

To only check the config, job and hooks files for errors, use ``--test`` without specifying a JOB:

.. code-block:: bash

   webchanges --test


.. versionchanged:: 3.8
   Accepts negative indices.

.. versionchanged:: 3.10.2
   JOB no longer required (will only check the config and job files for errors).

.. versionchanged:: 3.11
   When JOB is not specified, the hooks file is also checked for syntax errors (in addition to the config and jobs
   files).

.. versionchanged:: 3.14
   Saves the screenshot, full page image and HTML contents when a ``url`` job with ``use_browser: true`` fails
   while running in verbose mode.

.. versionchanged:: 3.27
   Uses built-in repoters for output, and can be combined with ``--test-reporter``.


.. _test-differ:

Show diff from saved snapshots
------------------------------
You can use the command line argument ``--test-differ`` followed by the job index number (from ``--list``) or its
URL/command will display diffs and apply the :ref:`diff filters <diff_filters>` currently defined from all snapshots
that have been saved; obviously a minimum of 2 saved snapshots are required. This allows you to test the effect of a
diff filter and/or retrieve historical diffs (changes). Use a negative index number to select a job from the bottom
of your job list (i.e. -1 is the last job, -2 is the second to last job, etc.)

You can test how the diff looks like with a reporter by combining this with ``--test-reporter``. For example, to see
how diffs from job 1 look like in HTML if running on a machine with a web browser, run this::

   webchanges --test-differ 1 --test-reporter browser


Optionally, you can specify the maximum number of comparisons (diffs) to run, instead of producing diffs for all
the snapshots that have been saved::

   webchanges --test-differ 1 2 --test-reporter browser  # run differ for job 1 a maximum of 2 times


..tip
   To see changes in invisible characters, pipe the output to utilities that make characters visible. Here is an
   example for Linux::

      webchanges --test-differ 1 | cat -A | sed 's/ /·/g'


.. versionchanged:: 3.3
   Will now display all saved snapshots instead of only the latest 10.

.. versionchanged:: 3.8
   Accepts negative indices.

.. versionchanged:: 3.9
   Can be used in combination with ``--test-reporter``.

.. versionchanged:: 3.22
   Added the maximum number of comparisons to perform (optional).


.. _test-reporter:

Test a reporter
---------------
You can test a reporter by using the command line argument ``--test-reporter`` followed by the
:ref:`reporter <reporters>` name; :program:`webchanges` will create a dummy report and send it through the selected
reporter. This will help in debugging issues, especially when used in conjunction with ``-vv`` or ``-vvv``::

   webchanges -vv --test-reporter telegram

When ``--test-reporter`` is followed by one or more job indexes (a positional joblist) it instead overrides the
configured reporters for that run: the listed jobs are fetched, filtered, and diffed against the snapshot database,
and the resulting report is sent to the named reporter only — no other reporter (e.g. ``email``) fires. The snapshot
database is **not** written to (read-only), so this is safe to use to preview what a reporter would emit::

   webchanges --test-reporter stdout 1      # run job 1 and route its report to stdout only
   webchanges --test-reporter telegram 1 3  # run jobs 1 and 3 and route to telegram only

.. versionchanged:: 3.9
   Can be used in combination with ``--test-differ`` to redirect the output of the diff to a reporter.

.. versionchanged:: 3.36
   When combined with a positional joblist, ``--test-reporter`` runs those jobs (read-only; no snapshots saved)
   and routes the report to the named reporter only, overriding the reporters enabled in the configuration.


.. _footnote:

Add a footnote to your reports
------------------------------
You can use the command line argument ``--footnote`` to add a footnote to the reports::

   webchanges --footnote "This report was made by me."

.. versionadded:: 3.13


.. _clean-database:

Compact the database
--------------------
You can compact the snapshots database by running :program:`webchanges` with either the ``--gc-database`` ('garbage
collect') or ``--clean-database`` command line argument.

Running with ``--gc-database`` will purge all snapshots of jobs that are no longer in the jobs file **and**, for those
in the jobs file, older changed snapshots other than the most recent one for each job. It will also rebuild (and
therefore defragment) the database using SQLite's `VACUUM <https://www.sqlite.org/lang_vacuum.html#how_vacuum_works>`__
command. You can indicate a RETAIN_LIMIT for the number of older changed snapshots to retain (default: 1, the
latest).

.. tip:: If you use multiple jobs files, use ``--gc-database`` in conjunction with a glob ``--jobs`` command, e.g.
   ``webchanges --jobs "jobs*.yaml" --gc-database``. To ensure that the glob is correct, run e.g. ``webchanges --jobs
   "jobs*.yaml" --list``.

Running with ``--clean-database`` will remove all older snapshots keeping the most recent RETAIN_LIMIT ones for
each job (whether it is still present in the jobs file or not) and rebuild (and therefore defragment) the database
using SQLite's `VACUUM <https://www.sqlite.org/lang_vacuum.html#how_vacuum_works>`__ command.

.. versionchanged:: 3.11
   Renamed from ``--gc-cache`` and ``--clean-cache``.

.. versionchanged:: 3.13
   Added RETAIN_LIMIT.


.. _rollback-database:

Rollback the database
---------------------
You can rollback the snapshots database to an earlier time by running :program:`webchanges` with the
``--rollback-database`` command line argument followed by either an `ISO-8601 <https://en.wikipedia
.org/wiki/ISO_8601>`__ formatted date or a `Unix timestamp <https://en.wikipedia.org/wiki/Unix_time>`__ indicating the
point in time you want to go back to. If you have the Python library `dateutil
<https://github.com/dateutil/dateutil>`__ installed in the system (not a dependency of :program:`webchanges`), then
you can use any string recognized by ``dateutil.parser``, including date only, time only, date and time, etc.
See examples `here <https://dateutil.readthedocs.io/en/stable/examples.html#parse-examples>`__.

Useful when you missed notifications or they got lost: rollback the database to the time of the last good report,
then run :program:`webchanges` again to get a new report with the differences since that time.

You can find multiple sites that calculate Unix time for you, such as `www.unixtimestamp.com
<https://www.unixtimestamp.com/>`__

.. warning::
  All snapshots captured after the timestamp are **permanently** deleted. This deletion is **irreversible.** Do
  back up the database file before doing a rollback in case of a mistake (or fat-finger).

This feature does not work with database engines ``redis``, ``textfiles`` or ``minidb``.

.. versionadded:: 3.2

.. versionchanged:: 3.11
   Renamed from ``--rollback-cache``.

.. versionchanged:: 3.24
   Recognizes ISO-8601 formats and defaults to using ``dateutil.parser`` if found installed.


.. _prepare-jobs:

Save snapshot for newly added job
---------------------------------
To run only newly added jobs to capture and save their initial snapshot, run with ``--prepare-jobs``. Can be combined
with a "joblist" on the command line, in which case it will add these new jobs to the joblist provided.  The following
will run jobs #10 and #12 plus any jobs that have never been run before (i.e. no starting snapshot has ever been
captured)::

   webchanges --prepare-jobs 10 12

.. versionadded:: 3.27

.. versionchanged:: 3.28
   Added ability to combine with joblist.



.. _delete-snapshot:

Delete the latest saved snapshot
--------------------------------
You can delete the latest saved snapshot of a job by running :program:`webchanges` with the ``--delete-snapshot``
command line argument followed by the job index number (from ``--list``) or its URL/command. This is extremely
useful when a website is redesigned and your filters behave in unexpected ways (for example, by capturing nothing):

* Update your filters to once again capture the content you're monitoring, testing the job by running
  :program:`webchanges` with the ``--test`` command line argument (see :ref:`here <test>`);
* Delete the latest job's snapshot using ``--delete-snapshot``;
* Run :program:`webchanges` again; this time the diff report will contain useful information on whether any content has
  changed.

This feature does not work with database engines ``textfiles`` and ``minidb``.

.. versionadded:: 3.5

.. versionchanged:: 3.8
   Also works with ``redis`` database engine.


.. _change-location:

Updating a URL and keeping past history
---------------------------------------
Job history is stored based on the value of the ``url`` or ``command`` parameter, so updating a job's URL in the
configuration file ``urls.yaml`` will create a new job with no history. Retain history by using
``--change-location``, before modifying the jobs file (i.e. while the job is still listed with the old URL or command):

.. code-block:: bash

    webchanges --change-location https://example.org#old https://example.org#new
    # or
    webchanges --change-location old_command new_command

When using multiple jobs files, select the one containing the job with ``--jobs`` (see :ref:`here <cli_jobs>`).

.. versionadded:: 3.13


.. _database-engine:

Database engine
---------------
``--database-engine`` will override the value in the configuration file (see :ref:`database_engine`).

.. versionadded:: 3.2


.. _max-snapshots:

Maximum number of snapshots to save
-----------------------------------
``--max-snapshots`` will override the value in the configuration file (see :ref:`database_max_snapshots`).

.. versionadded:: 3.3
   For default ``sqlite3`` database engine only.


.. todo::
    This part of documentation needs your help!
    Please consider :ref:`contributing <contributing>` a pull request to update this.

.. _log_file:

Log -v/--verbose output to file
-------------------------------
Use ``--log-file`` to send the log output from ``-v``, ``-vv``, or ``-vvv`` to a file:

.. code-block:: bash

    webchanges -vv --log-file webchanges.log

If no verbosity is specified, ``--log-file`` implies ``-v``; a ``-vv`` or ``-vvv`` given explicitly is honored as is
(the verbosity is never lowered).

.. versionadded:: 3.27


.. _environment_variables_reference:

Environment variables
---------------------
:program:`webchanges` reads the environment variables below; where a directive or a configuration setting does the
same thing, it takes precedence over the variable.

.. list-table::
   :header-rows: 1
   :widths: 22 48 30

   * - Variable
     - Effect
     - Precedence
   * - ``HTTPS_PROXY``, ``HTTP_PROXY``
     - The proxy server for the jobs whose ``url`` starts with ``https://`` or ``http://`` respectively, browser jobs
       included. Only the upper-case names are read.
     - The job's :ref:`proxy` directive.
   * - ``GEMINI_API_KEY``
     - The Google AI Studio API key of the :ref:`ai_google <ai_google_diff>` differ and of the AI summary of the
       :ref:`image <image_diff>` differ.
     - None.
   * - ``TELEGRAM_BOT_TOKEN``
     - The bot token of the :ref:`telegram` reporter.
     - The reporter's ``bot_token`` setting, unless it is empty or ``null``.
   * - ``WEBCHANGES_BROWSER_PATH``
     - The browser executable that every browser job launches.
     - The job's :ref:`executable_path` directive.
   * - ``WEBCHANGES_BROWSER_CDP_CACHE``
     - ``0`` stops :ref:`connect_over_cdp` jobs from reusing a cached connection, so that each job opens and closes
       its own.
     - None.
   * - ``CHROME_USER_DATA_DIR``, ``CHROME_CONFIG_HOME``, ``XDG_CONFIG_HOME``
     - On Linux, where ``connect_over_cdp: true`` looks for the running Chrome's user data directory, as Chrome does.
     - In the order listed.
   * - ``EDITOR``, ``VISUAL``
     - The editor (a command, with any arguments) opened by ``--edit-jobs``, ``--edit-config`` and ``--edit-hooks``.
       Without either, Windows opens Notepad and other systems exit with an error.
     - ``EDITOR`` over ``VISUAL``.
   * - ``COLUMNS``
     - The width, in characters, to which ``--help`` wraps its text. Defaults to 79.
     - None.

Your jobs and configuration files can also insert the value of any environment variable with the ``!env`` tag; see
:ref:`environment_variables`.

:program:`webchanges` sets environment variables for the commands it runs: the job's details for the :ref:`execute`
and ``shellpipe`` filters, and the report's for the :ref:`run_command` reporter (both listed in their sections). With
``-vv`` or ``-vvv`` it sets ``DEBUG``, replacing any value you gave it, to turn on Playwright's API logging, and
removes it when the run ends.

Variables read by the installed packages
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
Two of the packages that ``pip install webchanges`` installs read environment variables of their own.

`platformdirs <https://pypi.org/project/platformdirs/>`__ finds the default directory of the jobs, configuration and
hooks files (see :ref:`cli_jobs`) and of the snapshot database. Its `documentation
<https://platformdirs.readthedocs.io/en/latest/explanation.html>`__ lists the variables that change them:

* Linux and macOS: ``XDG_CONFIG_HOME`` for the files and ``XDG_DATA_HOME`` for the database.
* Windows: ``WIN_PD_OVERRIDE_PERSONAL`` for the Documents folder, which holds the files, and
  ``WIN_PD_OVERRIDE_LOCAL_APPDATA`` for the database.

The ``--jobs``, ``--config``, ``--hooks`` and ``--database`` command line options take precedence.

`httpx2 <https://pypi.org/project/httpx2/>`__, the default HTTP client, reads the variables `documented for httpx
<https://www.python-httpx.org/environment_variables/>`__, the package it is forked from:

* ``HTTP_PROXY``, ``HTTPS_PROXY``, ``ALL_PROXY`` and ``NO_PROXY``, in upper or lower case, and on Windows and macOS
  the system's proxy settings. They apply only when :program:`webchanges` passes no proxy, that is when neither the
  job's :ref:`proxy` directive nor ``HTTPS_PROXY`` / ``HTTP_PROXY`` (in the table above) gives one. A proxy that
  :program:`webchanges` passes is used for every host, as ``NO_PROXY`` is not applied to it.
* ``SSL_CERT_FILE`` and ``SSL_CERT_DIR``: the certificate authorities to verify the server's TLS certificate with,
  instead of the operating system's. They have no effect with :ref:`ssl_no_verify`.

The packages installed with an optional extra (see :ref:`dependencies`) read their own environment variables, for
example Playwright's ``PLAYWRIGHT_BROWSERS_PATH``; see their documentation.
