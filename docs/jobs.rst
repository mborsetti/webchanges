.. _jobs:

****
Jobs
****


Overview
========
Each job contains the pointer to the source of the data to be monitored (:ref:`URL <url>` or :ref:`command <command>`)
and related directives, plus eventual directives on transformations (:ref:`filters <filters>`) to apply to the data
(and/or diff) once retrieved.

The list of jobs is contained by default in the jobs file ``jobs.yaml``, a :ref:`YAML <yaml_syntax>` text file editable
with the command ``webchanges --edit-jobs`` or using any text editor.

.. versionchanged:: 3.36
   A JSON Schema ``jobs.schema.json`` is now installed in the same directory as ``--jobs`` to enable editors to provide
   autocompletion and validation.

.. _job_type_checking:

**Type checking**

When :program:`webchanges` starts, the value of each directive of each job is checked against the type of value the
directive takes (e.g. ``true`` or ``false`` for :ref:`suppress_errors`), so that a wrong value stops the run at once
with an error naming the job and the directive, rather than causing a failure (or being misread) later on. For
example, this job:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   suppress_errors: "true"  # INCORRECT: within quotes, true is a string and not a boolean

stops :program:`webchanges` (with exit code 1) with this error, followed by the job as it was read (run with ``-v``
to also show the Python traceback):

.. code-block:: text

   Error in directive 'suppress_errors' of job 1:
   str did not match any element in the union:
     bool: is not an instance of bool
     NoneType: is not an instance of NoneType

Here ``NoneType`` refers to leaving the directive out. An editor that uses ``jobs.schema.json`` (see above) flags most
such errors as you type. The check is made with the `typeguard <https://pypi.org/project/typeguard/>`__ package if it
is installed, and otherwise with a copy of it bundled with :program:`webchanges`.

.. versionadded:: 3.36
   Type checking of the values of job directives.

**YAML tips**

The YAML syntax has lots of idiosyncrasies that make it finicky, and new users often have issues with it. Below are
some tips and things to look for when using YAML, but please also see a more comprehensive introduction to
YAML :ref:`here <yaml_syntax>`.

* Indentation: All indentation must be done with spaces (2 spaces is suggested); tabs are not recognized/allowed.
  Indentation is mandatory and needs to be consistent throughout the file.
* Nesting: The indentation logic sometimes changes when nesting dictionaries.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   filters:
     - html2text:           # a list item; notice 2 spaces before the '-'
         pad_tables: true   # a directory item; notice 6 spaces before the name


* There must be a space after the ``:`` between the key name and its value. The lack of such space is often the
  reason behind "Unknown filter kind" errors with no arguments.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   filters:
     - re.sub: text  # This is correct

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   filters:
     - re.sub:text  # This is INCORRECT; space is required

* Escaping special characters: Certain characters at the beginning of the line such as a ``-``, a ``:`` followed by a
  space, a space followed by ``#``, the ``%`` sign (anywhere), all sort of brackets, and more are all considered special
  characters by YAML. Strings containing these characters or sequences need to be enclosed in quotes:

.. code-block:: yaml

   name: This is a human-readable name/label of the job  # and this is a remark
   name: "This one has a: colon followed by a space and a space followed by a # hash mark"
   name: "I must escape \"double\" quotes within a double quoted string"

* You can learn more about quoting special characters `here <https://www.yaml.info/learn/quote.html#flow>`__ (the
  library we use supports YAML 1.1, and our examples use "flow scalars"). URLs and XPaths are always safe and don't
  need to be enclosed in quotes.
* Environment variables: the value of any environment variable can be inserted anywhere within a directive's string
  value by tagging the value with ``!env`` and referencing the variable as ``${VAR}``; see
  :ref:`environment_variables`.

For additional information on YAML, see the :ref:`yaml_syntax` page and the references at the bottom of that page.

**Multiple jobs**

Multiple jobs are separated by a line containing three hyphens, i.e. ``---``.

**Naming a job**

While optional, it is recommended that each job starts with a ``name`` entry. If omitted and the data monitored is
HTML or XML, :program:`webchanges` will automatically use the first 60 characters of the document's title (if
present) as the job's name.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: This is a human-readable name/label of the job
   url: https://example.org/

**Initializing newly added jobs**

After adding new jobs, you can run :program:`webchanges` with ``--prepare-jobs`` to take and save a snapshot for
these new jobs without running all your existing jobs.


.. _url:

URL
===
This is the main job type. It retrieves a document from a web server (``https://`` or ``http://``), an ftp server
(``ftp://``), or a local file (``file://``).

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: Example homepage
   url: https://www.example.org/
   ---
   # yaml-language-server: $schema=jobs.schema.json
   name: Example page 2
   url: https://www.example.org/page2
   ---
   # yaml-language-server: $schema=jobs.schema.json
   name: Example a local file
   url: file://syslog
   ---
   # yaml-language-server: $schema=jobs.schema.json
   name: Example of an FTP file (username anonymous if not specified)
   url: ftp://username:password@ftp.example.com/file.txt


.. caution:: Due to a legacy architectural choice, URLs must be **unique** to each job. If for some reason you want to
   monitor the same resource multiple times, make each job's URL unique by e.g. adding # at the end of the link
   followed by a unique remark (the # and everything after is typically discarded by a web server, but captured by
   :program:`webchanges`):

   .. code-block:: yaml

      # yaml-language-server: $schema=jobs.schema.json
      name: Example homepage
      url: https://example.org/
      ---
      # yaml-language-server: $schema=jobs.schema.json
      name: Example homepage -- again!
      url: https://example.org/#2

   If you specify :ref:`user_visible_url`, then the value of this directive is the one used for this restriction.

Internally, this type of job has the attribute ``kind: url``.


.. versionchanged:: 3.6
   Added support for ``ftp://`` URIs.


.. _use_browser:

JavaScript rendering (``use_browser: true``)
--------------------------------------------
If you're monitoring a website that requires for its content to be rendered with JavaScript in order to monitor the data
you are interested in, add the directive ``use_browser: true`` to the job:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: A page with JavaScript
   url: https://example.org/
   use_browser: true

.. warning::
   As this job type renders the page in a headless Google Chrome instance, it requires more resources and time than a
   simple ``url`` job. Only use when you can't find alternate ways to get to the data you want to monitor (e.g. by
   monitoring an API being called by the page, see tip below).

.. _rest_api:

.. tip:: In many instances you can get the data you want to monitor directly from a REST API (URL) called by the site
   during its page loading. Use browser developer tools (e.g., `Chrome DevTools
   <https://developers.google.com/web/tools/chrome-devtools>`__ - Ctrl+Shift+I) to inspect network activity (use the
   its `network activity inspection tab <https://developer.chrome.com/docs/devtools/network/>`__. If you find
   relevant API calls, extract the URL, method, and data to monitor it in a ``url`` job without the need to
   specify ``use_browser: true``.

.. attention::
   Due to browser limitations, ``use_browser: true`` cannot be used to capture a pdf file (e.g.
   https://www.example.com/prices.pdf). For a technical discussion, see `here
   <https://github.com/microsoft/playwright/issues/7822>`__.

.. important::
   * The optional `Playwright <https://playwright.dev/python/>`__ Python package must be installed; run
     ``pip install webchanges[use_browser]`` to install it.
   * The first time you run a job with ``use_browser:true``, if the latest version of Google Chrome is not found,
     :program:`Playwright` will download it (~350 MiB). This it could take some time (and bandwidth). You can
     pre-install the latest version of Chrome at any time by running ``webchanges --install-chrome``.

When using ``use_browser: true``, you do not need to set any headers in the configuration file or job unless the site
your monitoring has special requirements.

While we implement measures to minimize website detection of headless Chrome, passing basic detection tests `here
<https://intoli.com/blog/not-possible-to-block-chrome-headless/chrome-headless-test.html>`__, some sites use advanced
anti-automation methods such as rate limiting, session initialization (see :ref:`initialization_url` and
:ref:`initialization_js` for handling), CAPTCHAs, browser fingerprinting, etc. that might block your monitoring.

.. tip:: Please see the :ref:`no_conditional_request` directive if you need to turn off the use of :ref:`conditional
   requests <conditional_requests>` for those extremely rare websites that don't handle it (e.g. Google Flights).

.. tip:: If a job fails, you can run in verbose (``-v``) mode to save in the temporary folder a screenshot, a full
   page image, and the HTML contents at the moment of failure (see log for filenames) to aid in debugging.  If you have
   a screen, you can run in ``--no-headless`` and very verbose (``vv``), and the browser will open with `Chrome DevTools
   <https://developer.chrome.com/docs/devtools>`__ enabled.

Internally, this type of job has the attribute ``kind: browser``.


.. versionchanged:: 3.0
   JavaScript rendering is done using the ``use_browser: true`` directive instead of replacing the ``url`` directive
   with ``navigate``, which is now deprecated.

.. versionchanged:: 3.10
   Using Playwright and Google Chrome instead of Pyppeteer and Chromium.

.. versionchanged:: 3.11
   Implemented measures to reduce the chance of detection.

.. versionchanged:: 3.14
   Saves the screenshot, full page image and HTML contents to the temp folder when a job fails while running in verbose
   mode.



Required directives
-------------------

.. _ulr:

url
^^^
The URI of the resource to monitor. The application layer protocols ``https://``, ``http://``, ``ftp://`` and
``file://`` are supported.



Optional directives for ``url`` jobs
------------------------------------
The following optional directives are available for all ``url`` jobs:

.. _use_browser_directive:

use_browser
^^^^^^^^^^^
Whether (and which) web browser to use to fetch the page. Defaults to ``false``.

Accepted values:

* ``false`` (default) — fetch the page with an HTTP client; no browser is launched.
* ``true`` — launch Playwright's Chromium using the ``chrome`` channel (equivalent to ``chrome``).
* A browser name string — one of:

  * ``chrome``, ``chrome-beta``, ``chrome-dev``, ``chrome-canary`` (or any value starting with ``chrome``) —
    Chromium browser type launched with that channel.
  * ``msedge``, ``msedge-beta``, ``msedge-dev``, ``msedge-canary`` (or any value starting with ``msedge``) —
    Chromium browser type launched with that channel.
  * ``firefox`` — Playwright's Firefox browser.
  * ``webkit`` — Playwright's WebKit browser.

When truthy, the URL is rendered via the chosen JavaScript-enabled web browser and the HTML is extracted after
rendering (see :ref:`above <use_browser>` for important information).

.. versionchanged:: 3.35
   ``use_browser`` now accepts a browser name string in addition to a boolean.


.. _cookies:

cookies
^^^^^^^
Cookies to send with the request (a dict).

They are sent to the hosts of ``url`` and :ref:`initialization_url`. When ``url`` redirects to another host (e.g. from
``example.com`` to ``www.example.com``), the ``httpx2`` and ``requests`` HTTP clients send them there too, but the
``curl_cffi`` one (see :ref:`http_client`) and browser jobs do not.

Browser jobs (``use_browser: true``) set them in the browser for the hosts of ``url`` and ``initialization_url`` only,
so they are not sent to other sites the page loads resources from. With :ref:`user_data_dir`, they replace the
profile's saved cookies of the same name, which are then lost. With :ref:`connect_over_cdp`, they are set in the running
browser, replacing its cookies of the same name.

The cookies found in a job are merged one cookie at a time with the default ones set in ``job_defaults`` in
``config.yaml``: a cookie in the job replaces only the default cookie of the same name, and all the other default
cookies are still sent. To stop a default cookie from being sent, set it to null (no value) in the job:

.. code-block:: yaml

   url: https://example.com/
   cookies:
     session_id:  # removes the session_id cookie set in job_defaults in config.yaml

See :ref:`here <job_defaults>` for how the defaults set for all jobs and for a job kind are combined.

.. versionchanged:: 3.0
   Works for all ``url`` jobs, including those with ``use_browser: true``.

.. versionchanged:: 3.38
   A cookie set to null removes the default one; previously, it was sent with the value ``None``.

.. versionchanged:: 3.40
   Browser jobs no longer send the cookies to other sites the page loads resources from, and those with
   ``connect_over_cdp`` no longer ignore them.


.. _data:

data
^^^^
The request payload to send with an `HTTP request method <https://developer.mozilla.org/en-US/docs/Web/HTTP/Methods>`__
like ``POST`` (a dict or string).

If the data is a dict, it will be sent `urlencoded <https://en.wikipedia.org/wiki/URL_encoding>`__ unless the
directive ``data_as_json: true`` is also present, in which case it will be serialized as `JSON
<https://en.wikipedia.org/wiki/JSON>`__ before being sent.

When this directive is specified:

* If no ``method`` directive is specified, it is set to ``POST``.
* The data is sent as the body of the request, never as query parameters (use :ref:`params` for these), even with
  ``method: GET``: most servers ignore the body of a ``GET`` request, and browser jobs do not send it.
* If no `Content-type
  <https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Content-Type>`__ ``header`` is specified, such header is
  set to ``application/x-www-form-urlencoded`` unless the ``data_as_json: true`` directive is present, in which case
  it is set to ``application/json``.

Examples:

For a POST, specifying a dictionary:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   data:
       Element1: Data
       Element2: OtherData

For a POST, specifying a dictionary to be JSON-encoded:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   data:
       Element1: Data
       Element2: OtherData
   data_as_json: true

For a PUT request method with a string :

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   method: PUT
   data: 'Special format data {"Element1": "Data", "Element2": "OtherData"}'

.. versionchanged:: 3.8
   Works for all ``url`` jobs, including those with ``use_browser: true``.

.. versionchanged:: 3.15
   Added ``data_as_json: true``.


.. _data_as_json:

data_as_json
^^^^^^^^^^^^
Specified that the data in ``data`` is to be sent in `JSON <https://en.wikipedia.org/wiki/JSON>`__ format (true/false).
Defaults to false.

If true, the ``data`` will be serialized into JSON before being sent (unless it is text, which is sent as it is and
therefore has to be JSON already), and if no `Content-type
<https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Content-Type>`__ ``header`` is specified, such header is
set to ``application/json``.

See example within the directive ':ref:`data`'.

.. versionadded:: 3.15


.. _encoding:

encoding
^^^^^^^^
Override the character encoding from the server or determined programmatically by the HTTP client library (a string).

See more :ref:`here <overriding_content_encoding>`.


.. _headers:

headers
^^^^^^^
Headers to send along with the request (a dict). Ignored by browser jobs with :ref:`connect_over_cdp`.

The headers found in a job are merged one header at a time, case-insensitively, with the default ones (including those
set in ``job_defaults`` in ``config.yaml``): a header in the job replaces only the default header of the same name, and
all the other default headers are still sent. To stop a default header from being sent, set it to null (no value)
in the job:

.. code-block:: yaml

   url: https://example.com/
   headers:
     Referer:  # removes the Referer header set in job_defaults in config.yaml

See :ref:`here <job_defaults>` for how the defaults set for all jobs and for a job kind are combined.

.. versionchanged:: 3.38
   A header set to null removes the default one; previously, it was sent with the value ``None``.

See examples :ref:`here <default_headers>`.

Jobs without ``use_browser: true``
**********************************
The default headers are:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   accept: '*/*'
   accept-encoding:  # depends on libraries installed; at a minimum 'gzip, deflate'
   connection: 'keep-alive'
   user-agent: 'webchanges/<version> (+https://pypi.org/project/webchanges/)'

With ``http_client: curl_cffi``, the default headers, ``user-agent`` included, are instead those of the browser being
impersonated (see :ref:`impersonate <impersonate>`).


Jobs with ``use_browser: true``
*******************************
The default headers are set by the browser.

Note that if the :ref:`referer <referer>` directive is specified, its contents will replace the content of the `Referer
<https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Referer>`__ header.


.. versionchanged:: 3.0
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _ignore_cached:

ignore_cached
^^^^^^^^^^^^^
Do not use cache control values (ETag/Last-Modified) (true/false). Defaults to false.

Also see :ref:`no_conditional_request`.

.. versionchanged:: 3.10
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _ignore_connection_errors:

ignore_connection_errors
^^^^^^^^^^^^^^^^^^^^^^^^
Ignore (temporary) connection errors (true/false). Defaults to false.

See more :ref:`here <ignoring_http_connection_errors>`.

.. versionchanged:: 3.5
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _ignore_http_error_codes:

ignore_http_error_codes
^^^^^^^^^^^^^^^^^^^^^^^
Ignore error if a specified `HTTP response status code <https://developer.mozilla.org/en-US/docs/Web/HTTP/Status>`__ is
received (an integer, string, or list).

Also accepts ``3xx``, ``4xx``, and ``5xx`` as values to denote an entire class of response status codes. For example,
``4xx`` will suppress any error from 400 to 499 inclusive, i.e. all client error response status codes.

See more :ref:`here <ignoring_http_connection_errors>`.

.. versionchanged:: 3.5
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _ignore_timeout_errors:

ignore_timeout_errors
^^^^^^^^^^^^^^^^^^^^^
Ignore error if caused by a timeout (true/false). Defaults to false.

See more :ref:`here <ignoring_http_connection_errors>`.

.. versionchanged:: 3.5
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _ignore_too_many_redirects:

ignore_too_many_redirects
^^^^^^^^^^^^^^^^^^^^^^^^^
Ignore error if caused by a redirect loop (true/false). Defaults to false.

See more :ref:`here <ignoring_http_connection_errors>`.

.. versionchanged:: 3.5
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _initialization_url:

initialization_url
^^^^^^^^^^^^^^^^^^
The HTTP client or browser will navigate to ``initialization_url`` before navigating to ``url`` (a string).

This is useful for monitoring subpages on websites that rely on a state established when first landing on their
"home" page (e.g. session cookies set by the landing page). With HTTP client backends (``httpx2``, ``requests``,
``curl_cffi``), a ``GET`` request is made to ``initialization_url`` within the same session; cookies received are
automatically carried over to the main request. For browser jobs (``use_browser: true``), Chrome first navigates to
``initialization_url`` before navigating to ``url``.

If the ``initialization_url`` response redirects to a URL containing ``;``-separated parameters, those parameters can
be substituted into the main ``url`` using Python's ``str.format()`` syntax. For example, if ``initialization_url``
redirects to ``https://example.com/landing;token=abc123``, the main URL string
``https://example.com/data?token={token}`` gets converted to ``https://example.com/data?token=abc123``.

For ``use_browser: true`` jobs, see :ref:`initialization_js` to inject a JavaScript after navigating to
``initialization_url`` but before navigating to ``url``.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/dashboard
   initialization_url: https://example.com/

.. versionadded:: 3.10

.. versionchanged:: 3.35
   Now works for all ``url`` jobs, not only those with ``use_browser: true``.


.. _method:

method
^^^^^^
`HTTP request method <https://developer.mozilla.org/en-US/docs/Web/HTTP/Methods>`__ to use (a string).

Must be one of ``GET``, ``OPTIONS``, ``HEAD``, ``POST``, ``PUT``, ``PATCH``, or ``DELETE``. Defaults to ``GET``
unless the ``data`` directive, below, is set when it defaults to ``POST``.

.. error:: Setting a method other than ``GET`` with ``use_browser: true`` may result in any 3xx redirections received by
   the website to be ignored and the job hanging until it times out. This is due to bug `#937719
   <https://bugs.chromium.org/p/chromium/issues/detail?id=937719>`__ in Chromium. Please take the time to add a star to
   the bug report so it will be prioritized for a faster fix.

.. versionchanged:: 3.8
   Works for all ``url`` jobs, including those with ``use_browser: true``.


.. _proxy:

proxy
^^^^^
Proxy server to use for HTTP requests (a string). If unspecified, empty or null, the system environment variable
``HTTPS_PROXY`` or ``HTTP_PROXY`` (based on the url's scheme), if defined, will be used. Can be one of ``https://``,
``http://`` or ``socks5://`` protocols.

E.g. ``https://username:password@proxy.com:8080``.

.. versionchanged:: 3.0
   Works for all ``url`` jobs, including those with ``use_browser: true``.

.. versionchanged:: 3.28
   Replaces two separate directives, ``http_proxy`` and ``https_proxy``, which are still recognized.

.. versionchanged:: 3.41
   If both ``http_proxy`` and ``https_proxy`` are set, the one matching the url's scheme is used, instead of always
   ``https_proxy``.


.. _no_conditional_request:

no_conditional_request
^^^^^^^^^^^^^^^^^^^^^^^^
Disable conditional requests (true/false). Defaults to false.

In rare cases where a web server does not correctly handle conditional requests (e.g., Google Flights), you can disable
this feature by setting ``no_conditional_request: true``. This prevents :program:`webchanges` from sending the
``If-Modified-Since`` and ``If-None-Match`` headers.

Please see :ref:`here  <conditional_requests>` to learn more about how :program:`webchanges` uses conditional requests
to improve performance and reduce bandwidth usage.


.. _same_site_delay:

same_site_delay
^^^^^^^^^^^^^^^
Number of seconds to wait before retrieving the URL when an earlier job in the jobs list already targets the same site
— i.e. the same network location, such as ``www.example.com`` (a number). Defaults to no delay. The first (or only)
job for a given site is never delayed.

Because :program:`webchanges` runs jobs in parallel, several jobs pointing at the same site can fire at the exact same
instant, which some servers treat as abuse and respond to by rate-limiting or blocking you. Setting ``same_site_delay``
staggers them: the first job to a site fetches immediately, and each later job to that *same* site waits the configured
number of seconds before fetching. Jobs whose site is used only once are unaffected.

Setting it once through the ``job_defaults`` configuration (see :ref:`job_defaults`) applies it to every job, which is
the easiest way to protect all your sites at once.

.. versionadded:: 3.37

.. versionchanged:: 3.37
   Makes configurable, and off by default, the previously automatic (random 0.1 to 1.0 second) delaying of jobs
   sharing a network location.


.. _timeout:

timeout
^^^^^^^
Override the default timeout, in seconds (a number). The default is 60 seconds for ``url`` jobs unless they have the
directive ```use_browser: true``, in which case it's 90 seconds. If set to 0, timeout is disabled.

See example :ref:`here <timeout>`.

.. versionchanged:: 3.0
   Works for all ``url`` jobs, including those with ``use_browser: true``.



Optional directives for ``url`` jobs without ``use_browser: true``
------------------------------------------------------------------
The following directives are available only for ``url`` jobs without ``use_browser: true``:


.. _http_client:

http_client
^^^^^^^^^^^
The Python HTTP client library to be used. One of `HTTPX2 <https://github.com/pydantic/httpx2>`__ (default),
`requests <https://requests.readthedocs.io/en/latest/>`__, or
`curl_cffi <https://github.com/lexiforest/curl_cffi>`__.

We use ``HTTPX2`` by default as some web servers will refuse a connection or serve an error if a connection is attempted using an
earlier version than the newer HTTP/2 network protocol. Use ``http_client: requests`` to use the ``requests``
library used by default in releases prior to 3.16 (but it only supports up to HTTP/1.1 protocol).

Use ``http_client: curl_cffi`` for sites guarded by Cloudflare, Akamai, or similar bot-walls that fingerprint the
TLS handshake (JA3) or the HTTP/2 ``SETTINGS`` frame. ``curl_cffi`` wraps libcurl-impersonate, which replays real
browser TLS fingerprints (Chrome, Firefox, Safari, Edge) at the wire level. The impersonated browser is controlled by
the :ref:`impersonate <impersonate>` directive (default ``chrome``). This is much lighter than running a full
headless browser job (``use_browser: true``). As a browser does, ``curl_cffi`` sends the :ref:`cookies` only to the
hosts of ``url`` and ``initialization_url``, not to another host that ``url`` redirects to.

If none of ``httpx2`` (or ``httpx`` as temporary backup) and ``requests`` is installed, ``curl_cffi`` is used as a last-resort fallback when
``http_client`` is unset.

Required packages
*****************
To use ``http_client: requests``, you need to have the ``requests`` library installed on your system. If it's not
installed, you can install this :ref:`additional Python package <optional_packages>` as follows:

.. code-block:: bash

   uv pip install --upgrade webchanges[requests]

To use ``http_client: curl_cffi``, you need to have the ``curl_cffi`` library installed on your system:

.. code-block:: bash

   uv pip install --upgrade webchanges[curl_cffi]

.. versionadded:: 3.16

.. versionchanged:: 3.35
   Added ``curl_cffi`` as a third HTTP client option for browser TLS impersonation.


.. _http_version:

http_version
^^^^^^^^^^^^
Pins the HTTP protocol version used for the request. One of:

* ``v1`` — HTTP/1.1.
* ``v2`` — HTTP/2. For ``http_client: httpx2`` this requires the ``h2`` package (``pip install h2``); for
  ``http_client: curl_cffi`` it is supported out of the box.
* ``v2tls`` — HTTP/2 over TLS, HTTP/1.1 over cleartext (curl_cffi only).
* ``v2_prior_knowledge`` — HTTP/2 with prior-knowledge upgrade; no HTTP/1.1 fallback (curl_cffi only).
* ``v3`` — HTTP/3 (QUIC) with fallback to earlier versions (curl_cffi only).
* ``v3only`` — HTTP/3 only, no fallback (curl_cffi only).

If unset, each backend keeps its default behavior: ``httpx2`` negotiates HTTP/2 if ``h2`` is installed else HTTP/1.1;
``curl_cffi`` uses the version dictated by its libcurl build and the active impersonation profile.

The ``requests`` backend is HTTP/1.1 only and does not accept this directive; setting ``http_version`` together with
``http_client: requests`` raises an error.

Example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   http_client: curl_cffi
   http_version: v3

.. versionadded:: 3.35


.. _ignore_dh_key_too_small:

ignore_dh_key_too_small
^^^^^^^^^^^^^^^^^^^^^^^
Enable insecure workaround for servers using a weak (smaller than 2048-bit) Diffie-Hellman (true/false). Defaults to
false.

A weak key can allow a man-in-the-middle attack with through the `Logjam Attack <https://weakdh.org/>`__ against the TLS
protocol and therefore generates an error. This workaround attempts the use of a potentially weaker cipher, one that
doesn't rely on a DH key and therefore doesn't trigger the error.

Set it as a last resort if you're getting a ``ssl.SSLError: [SSL: DH_KEY_TOO_SMALL] dh key too small (_ssl.c:1129)``
error and can't get the anyone to fix the security vulnerability on the server.

It works by lowering the OpenSSL security level to 1 for the job's connections, which accepts a 1024-bit
Diffie-Hellman key; certificates are still verified (unless :ref:`ssl_no_verify` is set).

This directive is supported by the ``httpx2`` (default) and ``requests`` HTTP clients, but not by ``http_client:
curl_cffi``.

.. versionadded:: 3.9.2

.. versionchanged:: 3.38
   Fixed: with ``http_client: httpx2`` it made every HTTPS request fail with a certificate verification error, and with
   ``http_client: requests`` it had no effect with version 2.x of the ``urllib3`` library.


.. _ignore_incomplete_reads:

ignore_incomplete_reads
^^^^^^^^^^^^^^^^^^^^^^^
Ignore error if the server closes the connection before sending the complete response (true/false). Defaults to false.

The error is ``httpx2.RemoteProtocolError`` with ``http_client: httpx2`` (e.g. ``peer closed connection without sending
complete message body: incomplete chunked read``), ``requests.exceptions.ChunkedEncodingError`` with ``http_client:
requests``, and ``ChunkedEncodingError`` or ``IncompleteRead`` with ``http_client: curl_cffi``.

Not supported by jobs with ``use_browser: true``.

See more :ref:`here <ignoring_http_connection_errors>`.

.. versionadded:: 3.39


.. _impersonate:

impersonate
^^^^^^^^^^^
The browser TLS fingerprint to impersonate when using ``http_client: curl_cffi``. Defaults to ``chrome``. Ignored
when any other ``http_client`` is selected.

Accepts any browser target string supported by ``curl_cffi``, such as ``chrome``, ``chrome124``, ``safari17_0``,
``firefox133``, or ``edge99``. See the `curl_cffi documentation
<https://curl-cffi.readthedocs.io/en/latest/impersonate/targets.html>`__ for the full list of available profiles.

The impersonated browser's ``User-Agent`` header is sent (it must match the TLS fingerprint and the ``sec-ch-ua``
client hints for the impersonation to be credible), unless the job sets its own in ``headers``.

Example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   http_client: curl_cffi
   impersonate: safari17_0

.. versionadded:: 3.35

.. versionchanged:: 3.40
   The impersonated browser's ``User-Agent`` is sent instead of :program:`webchanges`' own.


.. _fingerprints:

fingerprints
^^^^^^^^^^^^
Advanced low-level TLS/HTTP fingerprint overrides for ``http_client: curl_cffi``. Ignored (with a warning) when any
other ``http_client`` is selected. Takes a mapping with any combination of the following optional keys:

* ``ja3`` — JA3 TLS fingerprint string.
* ``akamai`` — Akamai HTTP/2 fingerprint string.
* ``extra_fp`` — mapping of additional fingerprint overrides (e.g. ``tls_min_version``, ``tls_grease``,
  ``http2_stream_weight``).

Unknown keys raise a configuration error. See the `curl_cffi customization documentation
<https://curl-cffi.readthedocs.io/en/latest/impersonate/customize.html>`__ for the full list of supported values and
their meaning; webchanges forwards each recognized entry verbatim to ``curl_cffi.requests.Session``.

Example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   http_client: curl_cffi
   impersonate: chrome124
   fingerprints:
     ja3: 771,4865-4866-4867-49195-49199-49196-49200-52393-52392-49171-49172-156-157-47-53,0-23-65281-10-11-35-16-5-13-18-51-45-43-27-17513,29-23-24,0
     extra_fp:
       tls_grease: true

.. versionadded:: 3.35


.. _no_redirects:

no_redirects
^^^^^^^^^^^^
Disables GET, OPTIONS, POST, PUT, PATCH, DELETE, HEAD redirection (true/false). Defaults to false (i.e. redirection
is enabled) for all methods except HEAD. Redirection takes place whenever an HTTP status code of 301, 302, 303, 307 or
308 is returned.

For ``http_client: requests``, see more information `here
<https://requests.readthedocs.io/en/latest/user/quickstart/#redirection-and-history>`__; other HTTP clients follow a
similar logic.

Example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://donneespubliques.meteofrance.fr/donnees_libres/bulletins/BCM/203001.pdf
   no_redirects: true
   filters:
     - html2text:

Returns (HTML report version):

.. raw:: html

   <embed>
   <div class="output-box">
   Redirect <strong>302 Found</strong> to <a style="font-family:inherit" rel="noopener" target="_blank" href="https://donneespubliques.meteofrance.fr/?fond=donnee_indisponible">https://donneespubliques.meteofrance.fr/?fond=donnee_indisponible</a>:<br>
   <br>
   <strong>Found</strong><br>
   The document has moved <a style="font-family:inherit" rel="noopener" target="_blank" href="https://donneespubliques.meteofrance.fr/?fond=donnee_indisponible">here</a>.<br>
   --------------------------------------------------------------------------------<br>
   Apache/2.2.15 (CentOS) Server at donneespubliques.meteofrance.fr Port 80
   </div>
   </embed>

.. versionadded:: 3.2.7


.. _params:

params
^^^^^^
For parameter of a GET or HEAD request.

Example (equivalent to the URL https://example.com/?Element1=Data&Element2=OtherData):

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   params:
       Element1: Data
       Element2: OtherData

.. versionadded:: 3.25


.. _retries:

retries
^^^^^^^
Number of times to retry the request when it fails with an error that a new attempt could overcome, before reporting
the error (a number). Defaults to 0 (no retry).

The errors retried are:

* connection errors, such as the ``('Connection aborted.', ConnectionResetError(104, 'Connection reset by peer'))``
  received when attempting to connect to a misconfigured server, which setting ``retries: 1`` will often solve;
* timeouts (see :ref:`timeout`);
* the transient HTTP response status codes 429 (Too Many Requests), 500 (Internal Server Error), 502 (Bad Gateway),
  503 (Service Unavailable) and 504 (Gateway Timeout).

Other errors, such as a 404 (Not Found), are reported at once, as retrying cannot fix them.

Between attempts, :program:`webchanges` waits for the time requested by the server in the ``Retry-After`` header of a
429 or 503 response, up to 60 seconds, or else for 1 second after the first failed attempt, 2 seconds after the second,
4 after the third, and so on, up to 30 seconds. The retries are made within the same run; to instead be notified of an
error only after it has persisted across several runs, use :ref:`max_tries`.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://www.example.com/
   retries: 1
   filters:
     - html2text:

.. versionadded:: 3.13

.. versionchanged:: 3.38
   The directive, which had no effect, is now implemented, as described above.


.. _ssl_no_verify:

ssl_no_verify
^^^^^^^^^^^^^
Do not verify SSL certificates (true/false).

See more :ref:`here <ignoring_tls_ssl_errors>`.



Optional directives for ``url`` jobs with ``use_browser: true``
---------------------------------------------------------------
The following directives are available only for ``url`` jobs with ``use_browser: true`` (i.e. using :program:`Chrome`):

.. _block_elements:

block_elements
^^^^^^^^^^^^^^
Do not load specified resource types requested by page loading (a list).

Used to speed up loading (typical elements to skip  include ``stylesheet``, ``font``, ``image``, ``media``, and
``other``).

.. code-block:: yaml
   :class: strike

   # yaml-language-server: $schema=jobs.schema.json
   name: This is a Javascript site
   note: It's just a test
   url: https://www.example.com
   use_browser: true
   block_elements:
     - stylesheet
     - font
     - image
     - media
     - other

Supported `resources <https://playwright.dev/docs/api/class-request#request-resource-type>`__ are ``document``,
``stylesheet``, ``image``, ``media``, ``font``, ``script``, ``texttrack``, ``xhr``, ``fetch``, ``eventsource``,
``websocket``, ``manifest``, and ``other``.

.. versionadded:: 3.19


.. _connect_over_cdp:

connect_over_cdp
^^^^^^^^^^^^^^^^
Attach to an already-running Chromium browser via the Chrome DevTools Protocol (CDP) instead of launching a new
browser instance (boolean or string).

Accepted values:

* ``true`` — Attach to the Google Chrome you have open, whatever port it uses. Turn on remote debugging once at
  ``chrome://inspect/#remote-debugging``. If Chrome is not open, or remote debugging is off, the job fails with an
  error; no browser is started. (The port is read from the ``DevToolsActivePort`` file that Chrome writes to its
  default user data directory.)
* A WebSocket URL string (e.g. ``ws://127.0.0.1:9222``) — Attach to a specific CDP endpoint.

Use this to reuse a browser you've launched yourself (with ``--remote-debugging-port``), to attach to a remote
browser, or to share a logged-in session across jobs. See :ref:`connect_over_cdp_walkthrough` for a worked example.

All jobs with ``connect_over_cdp`` set are run on a single dedicated worker thread, so each unique CDP URL only
requires manual browser authorization **once per run**, regardless of how many jobs reference it or the order
they appear in the jobs file. Non-CDP browser jobs continue to run concurrently on the regular browser-job pool.

By default the connected browser is also cached for the lifetime of the process, so subsequent runs in the same
process (e.g. ``--test`` cycles) reuse the connection. Set the environment variable
``WEBCHANGES_BROWSER_CDP_CACHE=0`` to disable caching (a new connection is opened and closed for every job).

.. note::

   As the browser is already running, the job's directives that set up a browser or its context are ignored and
   never applied: :ref:`headers` (including ``User-Agent``, as well as those from ``job_defaults``),
   :ref:`http_credentials`, :ref:`proxy`, :ref:`ignore_https_errors`, :ref:`switches`, :ref:`ignore_default_args`,
   :ref:`user_data_dir`, :ref:`executable_path` and :ref:`init_script`. The page is loaded with the browser's own
   headers and settings (e.g. those of its logged-in profile); set them when launching it, e.g. with its
   ``--user-agent`` or ``--proxy-server`` command line switches. The directives acting on the page itself (e.g.
   :ref:`referer`, :ref:`wait_for_selector`, :ref:`block_elements` or :ref:`evaluate`) work as usual. :ref:`cookies`
   are set in the running browser, replacing its cookies of the same name.

.. versionadded:: 3.37

.. versionchanged:: 3.41
   ``true`` reads the port from Chrome's ``DevToolsActivePort`` file instead of using the fixed port 58489.


.. _evaluate:

evaluate
^^^^^^^^
Run a JavaScript function in the context of the web page and return the results.

This argument can be a mix of `Serializable
<https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/JSON/stringify#Description>`__ values
and Playwright's `JSHandle <https://playwright.dev/python/docs/api/class-jshandle>`__ instances. Handles are
automatically converted to the value they represent.


.. _executable_path:

executable_path
^^^^^^^^^^^^^^^
The path of the browser executable to launch instead of the one that :ref:`use_browser <use_browser_directive>`
selects (a string). Not set by default.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/
   use_browser: true
   executable_path: /usr/bin/chromium

A leading ``~`` is expanded to your home directory, and a relative path is taken from the current working directory.

The executable must be a build of the browser type that ``use_browser`` selects, because Playwright starts it with that
type's command line switches:

* ``true`` and the ``chrome…`` and ``msedge…`` values: any Chromium-based browser. The release channel named in the
  value is not used.
* ``firefox`` and ``webkit``: Playwright's own build of that browser only. Playwright `does not work
  <https://playwright.dev/python/docs/browsers#firefox>`__ with the branded Firefox or Safari.

Playwright `supports
<https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-option-executable-path>`__ only its
bundled browsers, so any other executable is used at your own risk. To use a browser that rejects Playwright's command
line switches, start it yourself with remote debugging turned on and attach to it with :ref:`connect_over_cdp`, which
ignores ``executable_path``.

To launch the same executable for every browser job, set the environment variable ``WEBCHANGES_BROWSER_PATH`` to its
path. A job's ``executable_path`` takes precedence over it.

.. versionadded:: 3.41


.. _http_credentials:

http_credentials
^^^^^^^^^^^^^^^^
Credentials for HTTP authentication, to be sent when 401 (Unauthorized) response with ``WWW-Authenticate`` header is
received.

A string in the format of ``username:password`` or ``scheme://username:password@host:port``.

For example, if the username is Adam and the password is Eve, use ``http_credentials: Adam:eve``:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: This website requires authentication
   note: It's just a test
   url: https://www.example.com
   use_browser: true
   http_credentials: Adam:Eve

To send the username and password only if requested by the server ``https://creation.com``:

.. code-block:: yaml

   # ... same as above
   http_credentials: https://Adam:Eve@creation.com


.. versionadded:: 3.32

.. versionchanged:: 3.34.2
   Ability to restrain sending http credentials on specific origin (scheme://host:port).

.. _ignore_default_args:

ignore_default_args
^^^^^^^^^^^^^^^^^^^
If true, Playwright does not pass its own configurations args to Google Chrome and only uses the ones from ``switches``
(args in Playwright-speak); if a list is given, then it filters out the given default arguments (true/false or list).
Defaults to false.

Dangerous option; use with care. However, the following settings at times improves things:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   ignore_default_args:
     - --enable-automation
     - --disable-extensions

.. versionadded:: 3.10


.. _ignore_https_errors:

ignore_https_errors
^^^^^^^^^^^^^^^^^^^
Ignore HTTPS errors (true/false). Defaults to false.

.. versionadded:: 3.0


.. _init_script:

init_script
^^^^^^^^^^^
Executes the JavaScript in Chrome after launching it and before navigating to ``url`` (a string).

This could be useful to e.g. unset certain default Chrome ``navigator`` properties by calling a JavaScript function
to do so.

.. versionadded:: 3.19


.. _initialization_js:

initialization_js
^^^^^^^^^^^^^^^^^
Only used with ``initialization_url``, executes the JavaScript in Chrome after navigating to ``initialization_url`` and
before navigating to ``url`` (a string).

This could be useful to e.g. emulate logging in when it's done by a JavaScript function.

.. versionadded:: 3.10


See :ref:`initialization_url`.


.. _referer:

referer
^^^^^^^
The referer header value (a string).

If provided, it will take preference over the the `Referer
<https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Referer>`__ header value set within the :ref:`headers`
directive.

.. versionadded:: 3.10


.. _switches:

switches
^^^^^^^^
Additional command line `switch(es) <https://peter.sh/experiments/chromium-command-line-switches/>`__ to pass to
Google Chrome, which is a derivative of Chromium (a list). These are called ``args`` in Playwright.

.. versionadded:: 3.0


.. _user_data_dir:

user_data_dir
^^^^^^^^^^^^^
A path to a pre-existing user directory (containing, e.g., cookies etc.) that Chrome should be using (a string).

A cookie of the :ref:`cookies` directive replaces the profile's saved cookie of the same name, which is then lost.

.. versionadded:: 3.0


.. _wait_for_function:

wait_for_function
^^^^^^^^^^^^^^^^^
Waits for a JavaScript string to be evaluated in the browser context to return a truthy value (a string or dict).

If the string (or the string in the ``expression`` key of the dict) looks like a function declaration, it is interpreted
as a function. Otherwise, it is evaluated as an expression.

If ``wait_for_url`` and/or ``wait_for_selector`` is also used, ``wait_for_function`` is applied after these.

Sub-directives
**************
* ``expression`` (string): (default) JavaScript expression to be evaluated in the browser context. If the expression
  evaluates to a function, the function is automatically invoked.
* ``polling`` (float): An interval in milliseconds at which the function would be executed. Default is for the
  expression to be constantly executed in requestAnimationFrame callback.
* ``timeout`` (float): Maximum time in milliseconds. Defaults to the job's ``timeout``. Pass 0 to disable timeout.


.. versionadded:: 3.10

.. versionchanged:: 3.10
   This directive replaces ``wait_for`` containing a JavaScript function.


.. _wait_for_selector:

wait_for_selector
^^^^^^^^^^^^^^^^^
Waits for the element specified by selector string to become visible (a string or dict).

This happens when for the element to have non-empty bounding box and no visibility:hidden. Note that an element without
any content or with display:none has an empty bounding box and is not considered visible.

Selectors supported include CSS selectors, XPath expressions, text (prefixed by ``text=``), React locators (experimental
and prefixed by ```_react=```) and Vue locators (experimental and prefixed by ``_vue=``).

The following CSS pseudo-classes are supported: ``:has-text()``, ``:text()``, ``:text-is()``, ``:text-matches()``,
``:visible``, ``:has()``, ``:is()``, and ``:nth-match()``, plus the Playwright layout CSS pseudo-classes listed `here
<https://playwright.dev/docs/other-locators#css-matching-elements-based-on-layout>`__.

More information on working with selectors (called "other locators" by Playwright) is `here
<https://playwright.dev/python/docs/other-locators>`__.

To wait for more than one selector, ``wait_for_selector`` can be a list of items, which is executed in order.

If ``wait_for_url`` is also used, ``wait_for_selector`` is applied after.  If ``wait_for_function`` is also used,
``wait_for_selector`` is applied before.

Examples:

To wait until no spans having "loading" in their class are visible:

.. code-block:: yaml

  # yaml-language-server: $schema=jobs.schema.json
  wait_for_selector:
    selector: //span[contains(@class, "loading")]
    state: hidden

To wait until no spans having "loading" in their class are present AND that the div with id "data" is visible:

.. code-block:: yaml

  # yaml-language-server: $schema=jobs.schema.json
  wait_for_selector:
    - selector: //span[contains(@class, "loading")]
      state: detached
    - //div[@id="data"]

Sub-directives
**************
* ``selector`` (string): (default) the selector to query for.
* ``state`` (string): one of ``attached``, ``detached``, ``visible`` (default) or ``hidden``:

  - ``attached`` - wait for element to be present in DOM.
  - ``detached`` - wait for element to not be present in DOM.
  - ``visible`` (default) - wait for element to have non-empty bounding box and no visibility:hidden. Note that element
    without any content or with display:none has an empty bounding box and is not considered visible.
  - ``hidden`` - wait for element to be either detached from DOM, or have an empty bounding box or visibility:hidden.
    This is opposite to the 'visible' option.
* ``strict`` (true/false): When true (default), the call requires selector to resolve to a single element. If given
  selector resolves to more than one element, the call throws an exception.
* ``timeout`` (float): Maximum time in milliseconds. Defaults to the job's ``timeout``. Pass 0 to disable timeout.

.. versionadded:: 3.10

.. versionchanged:: 3.10
   This directive replaces ``wait_for`` containing a CSS selector or XPath expression.

.. versionchanged:: 3.31
   This directive can now be a list to wait for multple selectors.


.. _wait_for_timeout:

wait_for_timeout
^^^^^^^^^^^^^^^^
Waits for the given timeout in seconds (a number).

If ``wait_for_url``, ``wait_for_selector`` and/or ``wait_for_function`` is also used, ``wait_for_timeout`` is applied
after.

Cannot be used with ``block_elements``.

.. versionadded:: 3.10

.. versionchanged:: 3.10
   This directive replaces ``wait_for`` containing a number.


.. _wait_for_url:

wait_for_url
^^^^^^^^^^^^
Wait until navigation lands on a URL matching this text (a string or dict).

The string (or the string in the ``url`` key of the dict) can be a glob pattern or regex pattern to match while
waiting for the navigation. Note that if the parameter is a string without wildcard characters, the method will wait for
navigation to a URL that is exactly equal to the string.

Useful to avoid capturing intermediate redirect pages.

Additional options can be passed when a dict is used: see `here
<https://playwright.dev/python/docs/api/class-page#page-wait-for-url>`__.

If other ``wait_for_*`` directives are used, ``wait_for_url`` is applied first.

Cannot be used with ``block_elements``.

.. versionadded:: 3.10

.. versionchanged:: 3.10
   This directive replaces ``wait_for_navigation``.


.. _wait_until:

wait_until
^^^^^^^^^^
The event of when to consider navigation succeeded (a string):

* ``load`` (default): Consider operation to be finished when the ``load`` event is fired (document's HTML is fully
  parsed and all resources are loaded).
* ``domcontentloaded``: Consider operation to be finished when the ``DOMContentLoaded`` event is fired (document's HTML
  is fully parsed, but resources may not be loaded yet).
* ``networkidle``: Consider operation to be finished when there are no network connections for at least 500 ms.
  Deprecated  ``networkidle0`` and ``networkidle2`` map here.
* ``commit``: Consider operation to be finished when network response is received and the document started loading.

.. versionadded:: 3.0

.. versionchanged:: 3.10
   ``networkidle0`` and ``networkidle2`` are replaced by ``networkidle``;  added ``commit``.


.. _command:

Command
=======
This job type allows you to watch the output of arbitrary shell commands. This could be useful for monitoring files
in a folder, output of scripts that query external devices (RPi GPIO), and many other applications.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: What is in my home directory?
   command: dir -al ~

The ``command`` and :ref:`url <url>` directives are mutually exclusive, as each one defines a different job type: a
job containing both is rejected with an error.

.. versionchanged:: 3.38
   A job containing both ``command`` and ``url`` is now rejected; previously it ran as a ``command`` job, silently
   ignoring the ``url`` directive.

.. _important_note_for_command_jobs:

.. important:: On Linux and macOS systems, due to security reasons, a ``command`` job or a job with a ``command`` differ
   will not run unless **both** the jobs file **and** the directory it is located in are **owned** and **writeable** by
   **only** the user who is running the job (and not by its group or by other users) or by the root user. To set this
   up:

   .. code-block:: bash

      cd ~/.config/webchanges  # could be different
      sudo chown $USER:$(id -g -n) . *.yaml
      sudo chmod go-w . *.yaml

   * ``sudo`` may or may not be required.
   * Replace ``$USER`` with the username that runs :program:`webchanges` if different than the one you're logged in when
     making the above changes, similarly with ``$(id -g -n)`` for the group.

The command's standard input is connected to the null device, so a command that unexpectedly prompts for input (e.g.
Python's ``input()``) reads end-of-file and exits with a reported error instead of hanging the run forever waiting for
keyboard input that will never arrive.

Internally, this type of job has the attribute ``kind: command``.

.. versionchanged:: 3.11
   ``kind`` attribute was renamed from ``shell`` to ``command`` but the former is still recognized.

.. versionchanged:: 3.37
   The command's standard input is connected to the null device (previously it was inherited from
   :program:`webchanges`, so a command prompting for input would wait forever).

.. _python_command_verbosity:

Verbosity is passed on to Python
--------------------------------
When you run :program:`webchanges` verbosely (``-v``, ``-vv`` or ``-vvv``), the matching verbosity flag is passed on to
any Python interpreter invoked by the command, so that the script's own logging shows up alongside that of
:program:`webchanges`. For example, when running ``webchanges -vv``, a job with
``command: python summarize.py --out report.txt`` is run as ``python summarize.py --out report.txt -vv``.

The flag is added at the *end* of the invocation, i.e. where the script or module being run will see it (it is never
inserted right after the interpreter, as ``-v`` there is Python's own trace-imports flag). Each command in the command
line is handled, so ``cd data && python fetch.py`` and both sides of ``python fetch.py | python clean.py`` receive it,
and it is placed before any pipe or redirection.

A verbosity flag you have written yourself is never removed or lowered: a command already running with e.g. ``-vvv``,
or with the long form ``--verbose``, is left untouched, while one running with ``-v`` is raised to ``-vv`` when
:program:`webchanges` is run with ``-vv``. The code string of a ``python -c`` invocation is left alone as well.

.. important:: This means that a Python script which does **not** accept a ``-v`` argument will fail when
   :program:`webchanges` is run verbosely. Note that :ref:`--log-file <log_file>` implies ``-v``.

.. versionadded:: 3.37

Required directives
-------------------

.. _command_directive:

command
^^^^^^^
The shell command to execute.

Optional directives
-------------------

.. _stderr:

stderr
^^^^^^
What to do with the command's standard error output (a string). Defaults to ``ignore``.

* ``ignore``: report it only when the command fails (exits with a non-zero code), as part of the error;
* ``forward``: as ``ignore``, but also write it to :program:`webchanges`' own standard error (e.g. the terminal, or
  the email that ``cron`` sends);
* ``fail``: fail the job if the command writes anything to standard error, even if it exits with code 0;
* ``stdout``: merge it into the standard output (like ``2>&1`` in the shell), so that it becomes part of the data that
  is filtered and compared.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: Disk usage, including permission errors
   command: du -sh ~/*
   stderr: stdout

.. versionchanged:: 3.39
   Implemented (for backward compatibility); previously a job with this directive failed.

Optional directives for all job types
=====================================
These optional directives apply to all job types:


.. _additions_only_(jobs):

additions_only
--------------
Filter the unified diff output to keep only addition lines (no value required).

See :ref:`here <additions_only>`.

.. versionadded:: 3.0


.. _compared_versions:

compared_versions
-----------------
Number of saved snapshots to compare against (int). Defaults to 1.

If set to a number greater than 1, instead of comparing the current data to only the very last snapshot captured, it
is matched against any of *n* snapshots. This is very useful when a webpage frequently changes between several known
stable states (e.g. they're doing A/B testing), as changes will be reported only when the content changes to a new
unknown state, in which case the differences are shown relative to the closest match.

Refer to the command line argument ``--max-snapshots`` to ensure that you are saving the number of snapshots you need
for this directive to run successfully (default is 4) (see :ref:`here <max-snapshots>`).

.. versionadded:: 3.10.2


.. _deletions_only_(jobs):

deletions_only
--------------
Filter the unified diff output to keep only deletion lines (no value required).

See :ref:`here <deletions_only>`.

.. versionadded:: 3.0


.. _diff_filters_job_directive:

diff_filters
------------
Filter(s) to be applied to the diff result (a list of dicts).

See :ref:`here <diff_filters>`.

Can be tested with ``--test-differ``.

.. versionchanged:: 3.28
   Renamed from ``diff_filter`` (singular).


diff_tool (deprecated)
----------------------
Deprecated command to an external tool for generating diff text (a string). See new :ref:`differs` directive
:ref:`command_diff`.

Replace:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   diff_tool: my_command


with:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   differ:
     command: my_command

.. versionchanged:: 3.21
   *Deprecated* and replaced with differ :ref:`command_diff`.

.. versionchanged:: 3.0.1
   * Reports now show date/time of diffs generated using ``diff_tool``.
   * Output from ``diff_tool: wdiff`` is colorized in html reports.


.. _empty_as_error:

empty_as_error
--------------
Treat empty data as an error instead of as valid (empty) content (true/false/``ignore``). Defaults to false.

This is useful with flaky websites (or CDNs) that every now and then return an empty page, or a page lacking the
content being monitored, and with commands that occasionally produce no output. Without this directive, the empty data
is saved as the new snapshot, and you receive a change report when the content "disappears" as well as another one when
it is restored — even if it is restored to the exact same content as before.

Data is empty when the response or command output is empty, or when the :ref:`filters <filters_job_directive>` leave
nothing of it (e.g. an ``xpath`` filter selecting an element that is missing from the page this time). Data consisting
only of whitespace (e.g. a lone newline, which a shell command emits very easily) counts as empty.

When this directive is set to true and the data is empty, the run is handled like a transient HTTP error (with the
synthetic HTTP response status code 999): the snapshot database retains the last non-empty content and, once the job
returns data again, any change is computed against that content, so a mere restoration does not trigger a change
report.

For jobs with ``use_browser: true``, the response is checked on the raw network response, as the rendered page source
is never empty (the browser always builds a minimal document skeleton). A page that renders without the content being
monitored (e.g. because client-side JavaScript has not yet populated it) is caught after filtering instead. If the
content is merely slow to appear, consider also adding the :ref:`wait_for_selector` directive so that the job waits for
it and captures it.

When set to true, empty data is still reported as an error (subject to :ref:`max_tries`), so it can be combined with
``max_tries: 3`` (for example) to be notified only if the data is empty for 3 consecutive runs. Set it to ``ignore``
instead to never be notified of empty data: the last non-empty snapshot is silently kept and nothing is reported,
whatever the job kind. Note that ``ignore_connection_errors`` does **not** silence it, as the server did respond.

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/flaky
   use_browser: true
   empty_as_error: ignore
   filters:
     - xpath: //table[@id="prices"]//tr[3]/td[6]
     - html2text

.. versionadded:: 3.38


.. _enabled:

enabled
-------
Convenience setting to disable running the job while leaving it in the jobs file (true/false). Defaults to true.

The command line arguments ``--disable`` and ``--enable`` set it for you, but rewrite the jobs file, losing all its
remarks (see :ref:`here <enable_disable>`).

.. versionadded:: 3.18


.. _filters_job_directive:

filters
-------
Filter(s) to apply to the data retrieved (a list of dicts).

See :ref:`here <filters>`.

Can be tested with ``--test``.

.. versionchanged:: 3.28
   Renamed from ``filter`` (singular).


.. _hook_data:

hook_data
---------
For Python programmers only, this carries any data (typically a mapping of names to values) to your own code in
``hooks.py``: a custom job Class (see :ref:`kind`) reads it as ``self.hook_data``, and a custom filter, differ or
reporter as ``self.job.hook_data``. :program:`webchanges` itself does not use it. Example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/flights/status
   hook_data:
     flight: XY123
     arrival_day_offset: 1
   filters:
     - hooks_flight_status:

This allows you to write a single custom Class that serves many jobs, each passing its own data. See
:ref:`here <hooks>` for an example.

A custom job Class could instead accept directives of its own by listing them in its ``__required__`` or
``__optional__`` attribute, and :program:`webchanges` would pass them to the job. However, editors that validate the
jobs file against its JSON Schema (``jobs.schema.json``) flag them as errors, as the schema does not know them.
``hook_data`` is defined in the schema, so a job using it passes validation, whatever data it carries.

.. versionadded:: 3.38


.. _kind:

kind
----
For Python programmers only, this is used to associate the job to a custom job Class defined in ``hooks.py``, by
matching the contents of this directive to the ``__kind__`` variable of the custom Class.

The three built-in job Classes are:

- ``kind: url`` for ``url`` jobs without the ``use_browser`` directive;
- ``kind: browser`` for ``url`` jobs with the ``use_browser: true`` directive;
- ``kind: command`` for ``command`` jobs (formerly called ``shell``).


.. _is_markdown:

is_markdown
-----------
Data is in Markdown format (true/false). Defaults to false unless the media type is ``text/markdown`` (from a website
or set by a filter, such as ``html2text``).

Tells the ``html`` report that the data is in Markdown format and should be reconstructed into HTML.


.. _is_rst:

is_rst
------
Data is in reStructuredText format (true/false). Defaults to false unless the media type is ``text/x-rst``.

Tells the ``html`` report that the data is in reStructuredText format and should be reconstructed into HTML.


.. _markdown_extras:

markdown_extras
---------------
Options used to convert Markdown data (see :ref:`is_markdown`) into HTML for the ``html`` and ``email`` reports, as a
dict of the name of each option followed by ``true``:

* ``middle-word-em``: renders emphasis markers within a word, so that ``snake_case_name`` becomes snake\ *case*\ name.
  By default, they are left as they are.
* ``smarty-pants``: renders straight quotes as “curly quotes”, ``--`` and ``---`` as en and em dashes, ``...`` as an
  ellipsis, and ``(c)``, ``(r)``, ``(tm)`` and ``+-`` as symbols.

For example:

.. code-block:: yaml

   url: https://example.com/
   markdown_extras:
     middle-word-em: true
     smarty-pants: true

Text enclosed in double tildes is always ``~~struck through~~``, and links always open in a new tab or window. The data
is converted by the `markdown-it-py <https://github.com/executablebooks/markdown-it-py>`__ library, which follows the
`CommonMark <https://commonmark.org/>`__ standard.

The directive can be set for all jobs, or for all jobs of a kind, with ``job_defaults`` in the configuration file
(see :ref:`here <job_defaults>`).

.. versionadded:: 3.38

.. versionchanged:: 3.41
   Only ``middle-word-em`` and ``smarty-pants`` are supported; the other options were specific to the ``markdown2``
   library, which is no longer used, and are ignored with a warning.


.. _markdown_padded_tables:

markdown_padded_tables
----------------------
Show the rows of Markdown tables (i.e. the lines containing a ``|``) in a monospace font when Markdown data (see
:ref:`is_markdown`) is rendered as HTML for the ``html`` and ``email`` reports (true/false), so that the columns of a
table padded with spaces line up. Defaults to false. Tables are now rendered as HTML tables (see
:ref:`markdown_tables`), so this applies only to the rows that are not, e.g. with ``markdown_tables: false``.

It is set automatically to the value of the ``pad_tables`` sub-directive of the ``html2text`` filter (see
:ref:`here <html2text>`), so it is normally needed only when the padded tables come from elsewhere, for example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   command: python3 make_table.py
   is_markdown: true
   markdown_tables: false
   markdown_padded_tables: true


.. _markdown_tables:

markdown_tables
---------------
Render the rows of Markdown tables as HTML tables when Markdown data (see :ref:`is_markdown`) is rendered as HTML for
the ``html`` and ``email`` reports (true/false). Defaults to true.

As reports render Markdown one line at a time, each row of a table would otherwise be shown as a line of text with its
``|`` separators. A table is a run of consecutive lines containing a ``|`` that includes a separator line between the
header and the body (e.g. ``|---|---|``, or ``---|---`` as output by the :ref:`html2text` filter), or a run of
consecutive lines starting and ending with a ``|`` (in a diff, the separator line may be out of context). The rows
before the separator line are the table's header. In the diffs of the ``unified`` differ each row keeps the colors of
an added or deleted line, and in those of the ``wdiff`` differ the changed words are marked within their cells.

Set it to false to show each row as a line of text, as in earlier versions (see also :ref:`markdown_padded_tables`):

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/prices.html
   filters:
     - html2text:
   markdown_tables: false

.. versionadded:: 3.40


.. _max_tries:

max_tries
---------
Number of consecutive times the job has to fail before reporting an error (an integer). Defaults to 1.

Due to legacy naming, this directive doesn't do what intuition would tell you it should do, rather, it tells
:program:`webchanges` **not** to report a job error until the job has failed for the number of consecutive times of
``max_tries``.

Specifically, when a job fails for *any* reason, :program:`webchanges` increases an internal counter; it will report an
error only when this counter reaches or exceeds the number of ``max_tries`` (default: 1, i.e. at the first error
encountered). The internal counter is reset to 0 when the job succeeds.

For example, if you set a job with ``max_tries: 12`` and run :program:`webchanges` every 5 minutes, you will only get
notified after the job has failed every single time during the span of one hour (5 minutes * 12 = 60 minutes), and from
then onwards at every run until the job succeeds again and the counter resets to 0.


.. _monospace:

monospace
---------
Use a monospace font for reports for this job (true/false). Defaults to false unless set to true by a filter or a
differ (see the documentation for that filter/differ). Especially useful with HTML reports, including when displaying
tabular data extracted by the ``pdf2text`` filter.

.. versionadded:: 3.9

.. versionchanged:: 3.20
   Default setting can be overridden by a filter or differ.


.. _name:

name
----
Human-readable name/label of the job used in reports (a string).

If this directive is not specified, the label used in reports will either be the ``url`` or the ``command`` itself or,
for ``url`` jobs retrieving HTML or XML data, the first 60 character of the contents of the <title> field if found.

While jobs are executed in parallel for speed, they appear in the report in alphabetical order by name, so
you can control the order in which they appear through their naming.

.. versionchanged:: 3.0
   Added auto-detect <title> tag in HTML or XML.

.. versionchanged:: 3.11
   Reports are sorted by job name.

.. _note:

note
----
Informational note added under the header in reports (a string, optionally in Markdown). Example:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: Weather warnings
   note: If there's a hurricane watch, book a flight to get out of town
   url: https://example.org/weatherwarnings


If the string is in Markdown, it will be converted to HTML by an HTML report.

.. versionadded:: 3.2

.. versionchanged:: 3.30
   Accepts Markdown strings.

.. versionchanged:: 3.41
   Shown also in Markdown reports that are not ``minimal``.


.. _suppress_error_ended:

suppress_error_ended
--------------------
Suppress the notification of when an error condition ends and the same content has returned to be accessible
(true/false). Defaults to false.

If you set ``suppress_error_ended`` to ``true``, :program:`webchanges` will not send a notification when an error
condition has terminated as long as the content has not changed.

.. versionadded:: 3.34


.. _suppress_errors:

suppress_errors
--------------------
Suppress the notification of all errors, including repeated ones (true/false). Defaults to false. Overrides the
configuration.

If you set ``suppress_errors`` to ``true``, :program:`webchanges` will not send a notification when an error
condition exists or terminates (and the content has not changed).

Equivalent to the configuration setting :ref:`display: error <configuration_display>`, and overrides it for the job.

.. versionadded:: 3.34


.. _suppress_repeated_errors:

suppress_repeated_errors
------------------------
Mute repeated notifications (once every run) of the same error condition (true/false). Defaults to false.

If you set ``suppress_repeated_errors`` to ``true``, :program:`webchanges` will only send a notification for an error
the first time it is encountered. No more error notifications will be sent unless for the same error, and you will
be notified only if the error resolves or a different error occurs.

.. versionadded:: 3.27


.. _tags:

tags
----
One tag, or a list of tags, used to group jobs (a string or a list of strings).

Tags do nothing by themselves; they let you act on a group of jobs:

* on the command line, ``--tags`` runs only the jobs having any of the tags listed (see :ref:`here <tags_cli>`);
* in the configuration file, a reporter's ``tags`` directive restricts that reporter to the jobs having any of the
  tags listed, which (combined with configuring the same reporter more than once) allows different jobs to be
  reported to different destinations (see :ref:`here <reporter_tags>`).

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   name: Bank balance
   url: https://example.com/balance
   tags: personal
   ---
   # yaml-language-server: $schema=jobs.schema.json
   name: Service status
   url: https://example.com/status
   tags:
     - team
     - ops

A job with no ``tags`` directive is never selected by ``--tags`` nor by a reporter's ``tags`` directive; it is
reported by every reporter that has no ``tags`` directive of its own.

.. versionadded:: 3.38


.. _treat_new_as_changed:

treat_new_as_changed
--------------------
Report a new job as changed instead of new (true/false). Defaults to false.

The first time a job runs successfully, :program:`webchanges` normally reports it as new, showing its content. With
``treat_new_as_changed: true``, it reports the job as changed instead, with the content shown as a diff from empty
content (every line added). The job's :ref:`differ <differs>` and :ref:`diff_filters <diff_filters_job_directive>`
then apply from the first run, and the job is reported under ``display: changed`` rather than ``display: new`` (see
:ref:`configuration_display`).

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   url: https://example.com/announcements
   treat_new_as_changed: true
   additions_only: true

.. versionadded:: 3.39
   For backward compatibility.


.. _user_visible_url:

user_visible_url
----------------
URL or text to use in reports instead of contents of ``url`` or ``command`` (a string).

Useful e.g. when a watched URL is a REST API endpoint or you are using a custom script but you want a link to the
webpage on your report.

.. versionadded:: 3.0.3

.. versionchanged:: 3.8
   Added support for ``command`` jobs; previously worked only with ``url`` jobs.


Setting default directives
==========================
See :ref:`here <job_defaults>` for how to set default directives for all jobs or for jobs of an individual ``kind``.
