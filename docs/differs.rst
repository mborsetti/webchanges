.. role:: additions
    :class: additions
.. role:: deletions
    :class: deletions

.. _differ:
.. _differs:

=======
Differs
=======


Overview
--------
A differ is applied to the filtered data if it has changed from the previous run(s). A differ summarizes the changes in
the data and produces the content of the report sent to you. The output of the differ can be further filtered using any
of the filters listed in :ref:`filters` (see :ref:`diff_filters` below).

.. To convert the "webchanges --features" output, use:
   webchanges --features | sed -e 's/^  \* \(.*\) - \(.*\)$/- **\1**: \2/'

At the moment, the following differs are available:

  - :ref:`unified <unified_diff>`: (default) Compares data line-by-line, showing changed lines in a "unified format";
  - :ref:`command <command_diff>`: Executes an outside command that acts as a differ;
  - :ref:`deepdiff <deepdiff_diff>`: Compares structured data (JSON or XML) element-by-element;
  - :ref:`table <table_diff>`: A Python version of the :ref:`unified <unified_diff>` differ where the changes are
    displayed as an HTML table;
  - :ref:`wdiff <wdiff_diff>`: Compares data word-by-word, highlighting changed words and maintaining line breaks.

In addition, the following BETA differs are available:

  - :ref:`ai_google <ai_google_diff>`: Detects and summarizes changes using Generative AI (free API key required);
  - :ref:`image <image_diff>`: Detects changes in an image and displays them as overlay over a grayscale version of the
    old image.


A differ is specified using the job directive ``differ``. To select a differ with its default directive values, simply
use the name of the differ as the directive's value:

.. code-block:: yaml

   url: https://example.net/unified.html
   differ: unified  # this entire line can be omitted as it's the default differ

.. code-block:: yaml

   url: https://example.net/deepdiff.html
   differ: deepdiff  # use the deepdiff differ with its default values


Otherwise, the ``differ`` directive is a dictionary, and the ``name`` key contains the name of the differ:

.. code-block:: yaml

   url: https://example.net/unified_no_range.html
   differ:
     name: unified
     range_info: false


.. _unified_diff:

``unified`` (default)
---------------------
This is the default differ used when the ``differ`` job directive is not specified (except, for backward compatibility,
when in the configration file the ``html`` report has the deprecated ``diff`` key set to ``table``).

It does a line-by-line comparison of the data  and reports lines that have been added (:additions:`+`), deleted
(:deletions:`-`), or changed. Changed lines are displayed twice: once marked as "deleted" (:deletions:`-`)
representing the old content, and once as "added" (:additions:`+`) representing the new content. Results are
displayed in the `unified format <https://en.wikipedia.org/wiki/Diff#Unified_format>`__ (the "*unified diff*").

For HTML reports, :program:`webchanges` colorizes the unified diff for easier legibility.

Examples
````````
Using default settings:

.. code-block:: yaml

   url: https://example.net/unified.html
   differ: unified  # this can also be omitted as it's the default


Range information lines
:::::::::::::::::::::::

Range information lines (those starting with ``@@``) can be suppressed using ``range_info: false``:

.. code-block:: yaml

   url: https://example.net/unified_no_range.html
   differ:
     name: unified
     range_info: false

.. _contextlines:

Context lines
:::::::::::::

The ``context_lines`` directive causes a unified diff to have a set number of context lines that might be different from
Python's default of 3 (or 0 if the job contains ``additions_only: true`` or ``deletions_only: true``).

Example using 5 context lines:

.. code-block:: yaml

   url: https://example.com/#lots_of_contextlines
   differ:
     name: unified
     context_lines: 5

Output:

.. raw:: html

   <embed>
   <div class="output-box-mono">---------------------------------------------------------------------------
   CHANGED: https://example.com/#lots_of_contextlines
   ---------------------------------------------------------------------------
   --- @   Thu, 01 Oct 2020 00:00:00 +0000
   ... @   Thu, 01 Oct 2020 01:00:00 +0000
   @@ -1,15 +1,15 @@
    This is line 10
    This is line 11
    This is line 12
    This is line 13
    This is line 14
   -This is line 15
   +This is line fifteen
    This is line 16
    This is line 17
    This is line 18
    This is line 19
    This is line 20
   </div>
   <embed>

The same example using the default number of context lines, i.e. 3:

.. code-block:: yaml

   url: https://example.com/#default_contextlines

Output:

.. raw:: html

   <embed>
   <div class="output-box-mono">---------------------------------------------------------------------------
   CHANGED: https://example.com/#default_contextlines
   ---------------------------------------------------------------------------
   --- @   Thu, 01 Oct 2020 00:00:00 +0000
   ... @   Thu, 01 Oct 2020 01:00:00 +0000
   @@ -1,15 +1,15 @@
    This is line 12
    This is line 13
    This is line 14
   -This is line 15
   +This is line fifteen
    This is line 16
    This is line 17
    This is line 18
   </div>
   <embed>

.. _ignore_whitespace:

Ignoring whitespace
:::::::::::::::::::

The ``ignore_whitespace`` sub-directive (true/false) stops whitespace-only changes from being reported. Defaults to
false.

.. code-block:: yaml

   url: https://example.net/unified_ignore_whitespace.html
   differ:
     name: unified
     ignore_whitespace: true

* Runs of whitespace, including tabs and non-breaking spaces, count as one space, and leading and trailing whitespace
  is ignored.
* If only whitespace changed, the job is not reported. Its snapshot is still saved.
* If other lines also changed, only those are marked as changed. Context lines show the new data.
* A line with both a whitespace and a text change is displayed in full, including its whitespace change.
* A space removed altogether (``a b`` becoming ``ab``) and a blank line added or removed are reported. To also ignore
  those, use the :ref:`wdiff <wdiff_diff>` differ.
* With the :ref:`ai_google <ai_google_diff>` differ, this applies to the diff following the summary. The model still
  receives the whitespace changes, and is still called when only whitespace changed.

To apply it to all jobs using this differ, including those without a ``differ`` directive, add it to
:ref:`differ_defaults <differ_defaults>` in the :ref:`configuration <configuration>` file. A job can opt out with
``ignore_whitespace: false``.

.. code-block:: yaml

   differ_defaults:
     unified:
       ignore_whitespace: true

.. versionadded:: 3.40

Optional directives
```````````````````
* ``context_lines`` (int): The number of lines on each side surrounding changes to include in the report (default: 3).
* ``range_info`` (true/false): Whether to include line range information lines (those starting with ``@``) (default:
  true).
* ``ignore_whitespace`` (true/false): Whether to ignore changes of whitespace only; see :ref:`ignore_whitespace`
  (default: false).

.. versionchanged:: 3.21
   Became a standalone differ. Added the ``range_info`` and ``context_line`` directives, the latter replacing the
   job directive ``contextlines`` (added in version 3.0).


.. _ai_google_diff:

``ai_google``
-------------
.. versionadded:: 3.21
   as BETA.

.. versionadded:: 3.33

Prefaces a diff (a unified diff unless set otherwise by the ``diff`` sub-directive) with a textual summary of changes
generated by any of Google's `Gemini Generative AI models <https://ai.google.dev/gemini-api/docs/models/gemini>`__
called via an API call. This can be free of charge for most developers.

Gemini models are the first widely available models with a large context window (currently 1 million tokens),
which allow to analyze changes in long documents (of 350,000, or about 700 single-spaced pages) such as terms and
conditions, privacy policies, etc. that other models can't handle. For clarity, these models can handle up to
approximately 700,000 words, but to do a comparison between two versions we need approximately half of this for the old
text and the other half for the new text. They are also offered with a free tier.

.. important:: Requires a system environment variable ``GEMINI_API_KEY`` containing the Google Cloud AI Studio
   API Key, which you obtain `here <https://aistudio.google.com/app/apikey>`__ and which itself requires a `Google
   Cloud <https://cloud.google.com/>`__ account.

.. important:: Requires the `httpx2 <https://github.com/pydantic/httpx2>`__ HTTP client library, which is installed
   with :program:`webchanges` (or, temporarily, its predecessor ``httpx``). If neither is installed, :program:`webchanges` otherwise
   runs on ``requests`` (or ``curl_cffi``), but this differ cannot: it reports that ``httpx2`` cannot be imported.

.. warning::
   Gemini offers **free** use for developers for feedback and testing only (no production use; your data is
   used to train their models). If your use qualifies, you must create a **free of charge plan**, which you obtain by
   creating an API key from a (separate) Google Cloud project with `billing disabled
   <https://cloud.google.com/billing/docs/how-to/modify-project#disable_billing_for_a_project>`__. Otherwise we highly
   recommend that you set up a `budget
   <https://console.cloud.google.com/billing/01457C-2ABCC1-8A6144/budgets>`__ with threshold notification enabled to
   avoid the potential for surprises!

By default, we specify the `Gemini 2.0 Flash <https://ai.google.dev/gemini-api/docs/models/gemini#gemini-2.0-flash>`__
model (``gemini-2.0-flash``) since it's the last released model that allows 1,000,000 tokens per minute on the free
tier, and (if you are on a paid plan) is `cheaper <https://ai.google.dev/gemini-api/docs/pricing>`__ than Gemini 2.5 or
Gemini 3. You can find the full list of models `here <https://ai.google.dev/gemini-api/docs/models>`__. To evaluate
responses between models side-by-side, use the tool `here <https://aistudio.google.com/app/prompts/new_comparison>`__.

.. tip::
   If you can fit your input within the 250,000 tokens per minute `rate limit
   <https://ai.google.dev/gemini-api/docs/rate-limits>`__ of the free tier we have been
   having great success with the `Gemini 2.5 Flash <https://ai.google.dev/gemini-api/docs/models/gemini-2.5-flash>`__
   (``gemini-2.5-flash``) and `Gemini 3 Flash Preview
   <https://ai.google.dev/gemini-api/docs/models/gemini-3-flash-preview>`__
   (``gemini-3-flash-preview``) models which we highly recommend trying.

You can change the default model in the :ref:`configuration <configuration>` file as follows:

.. code-block:: yaml

   differ_defaults:
     _note: Default directives that are applied to individual differs.
     unified: {}
     ai_google:
       model: gemini-2.5-pro
     command: {}
     deepdiff: {}
     image: {}
     table: {}
     wdiff: {}


.. note:: These models work with `38 languages
   <https://ai.google.dev/gemini-api/docs/models#supported-languages>`__ and are available in over `220 countries
   and territories <https://ai.google.dev/gemini-api/docs/available-regions#available_regions>`__.

.. To improve speed and reduce the number of tokens, by default we generate a separate, complete, unified diff which we
   feed to the Generative AI model to summarize. See below for a custom prompt that instead feeds both the old data and
   the new data to the model asking it to make the comparison.

.. warning:: Generative AI can "hallucinate" (make things up), so **always** double-check the AI-generated summary with
   the accompanying diff.

The default prompt asks the Generative AI model make the comparison (see below for default prompt). However, to save
tokens and time (and potentially $), you might want the model to only summarize the differences from a unified diff
by using a prompt similar to the one here:

.. code-block to column ~103 only; beyond has horizontal scroll bar
   1234567890123456789012345678901234567890123456789012345678901234567890123456789012345678901234567890123

.. code-block:: yaml

   differ:
     name: ai_google
     prompt: >-
       Describe the differences between the two versions of text as summarized in this unified diff.
       Only highlight the most significant modifications.\n\n{unified_diff}

More information about writing input prompts for these models can be found `here
<https://ai.google.dev/gemini-api/docs/prompting-intro>`__. You may also use the "Help me write"
function in `AI Vertex Vertex Prompt <https://console.cloud.google.com/vertex-ai/studio/freeform>`__ or
ask the model itself (in `AI Studio <https://aistudio.google.com/>`__) to suggest prompts that are appropriate to your
use case.

Example
```````
Using the default ``prompt``, a summary is prefaced to a unified diff:

.. raw:: html

   <embed>
     <div class="output-box">
     The new version simply updates the time from 00:00:00 UTC to 01:00:00 UTC. This represents a difference of 1 hour.<br><br>
     <table style="border-collapse:collapse">
     <tr><td style="font-family:monospace;color:darkred">--- @ Thu, 01 Oct 2020 00:00:00 +0000</td></tr>
     <tr><td style="font-family:monospace;color:darkgreen">+++ @ Thu, 01 Oct 2020 01:00:00 +0000</td></tr>
     <tr><td style="background-color:#fbfbfb">@@ -1 +1 @@</td></tr>
     <tr style="background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through">
       <td>Sat Oct 1 00:00:00 UTC 2020</td>
     </tr>
     <tr style="background-color:#d1ffd1;color:#082b08"><td>Sat Oct 1 01:00:00 UTC 2020</td></tr>
     </table>
     <i><small>
     ---<br>
     Summary by Google Generative AI model gemini-2.0-flash
     </small></i>
     </div>
   </embed>

.. tip:: You can do "dry-runs" of this (or any) differ on an existing job by editing the differ in the job file and
   running e.g. ``webchanges --test-differ 1 --test-reporter browser``. Don't forget to revert your job file if you
   don't like the new outcome!

Mandatory environment variable
``````````````````````````````
* ``GEMINI_API_KEY``: Must contain your Google Cloud AI Studio `API Key <https://aistudio.google.com/app/apikey>`__.

Optional directives
```````````````````
* ``model`` (str): A `model code <https://ai.google.dev/gemini-api/docs/models/gemini>`__ (default:
  ``gemini-2.0-flash``).
* ``system_instructions`` (str): Optional tone and style instructions for the model (default: see below).
* ``prompt`` (str): The prompt sent to the model; the strings ``{unified_diff}``, ``{unified_diff_new}``,
  ``{old_text}`` and ``{new_text}`` will be replaced by the respective content; Any ``\n`` in the prompt will be
  replaced by a newline (default: see below).
* ``timeout`` (float): The number of seconds before timing out the API call (default: 300).

.. note::
   Transient API errors are retried automatically: an HTTP ``429`` (rate limit) is retried one second after the delay
   the server requests (the extra second covers the server truncating its requested delay to whole seconds), and an
   HTTP ``503`` (service unavailable) is retried after a fixed 45 seconds. Retries continue until the cumulative time
   spent waiting would exceed 244 seconds, at which point it gives up; the error summary then states how many retries
   were made and for how long it waited in total (or that the error was not retried).

Data to diff
::::::::::::

* ``additions_only`` (bool): provide a summary of only the new text (i.e. the lines added per unified diff).
* ``prompt_ud_context_lines`` (int): if ``{unified_diff}`` is present in the ``prompt``, the number of context lines in
  the unified diff sent to the model (default: 999). If the resulting model prompt becomes approximately
  too big for the model to handle, the unified diff will be recalculated with the default number of context lines (3).
  Note that this unified diff is a different one than the diff included in the report itself.

Model tuning
::::::::::::

.. model defaults are retrievable from
   https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash?key=$GEMINI_API_KEY

* ``temperature`` (float between 0.0 and 2.0): The model's Temperature parameter, which controls randomness; higher
  values increase diversity (default: 0.0).
* ``thinking_budget`` (int): Only for Gemini 2.5: The model's thinking budget; see `model documentation
  <https://ai.google.dev/gemini-api/docs/thinking#set-budget>`__ (default: unset, effect varies by model as per
  documentation).
* ``thinking_level`` ('low', 'medium', or 'high'): For Gemini 3 and above, the model's thinking level; see `model
  documentation <https://ai.google.dev/gemini-api/docs/gemini-3?thinking=high#thinking_level>`__ (default: unset).
* ``top_k`` (int of 1 or greater): The model's TopK parameter, i.e. k most likely next tokens to sample from at
  each step. Lower k focuses on higher probability tokens (default: Google's default, which is model-dependent, but
  typically 1; see `model documentation <https://ai.google.dev/gemini-api/docs/models/gemini>`__).
* ``top_p`` (float between 0.0 and 1.0): The model's TopP parameter, or the cumulative probability cutoff for token
  selection. Lower p means sampling from a smaller, more top-weighted nucleus and reduces diversity (default: 1.0 if
  ``temperature`` is 0.0 (default), otherwise Google's default, which is model-dependent, but typically 0.95 or 1.0; see
  `model documentation <https://ai.google.dev/gemini-api/docs/models/gemini>`__).
* ``tools`` (list): Data passed on to the API's 'tool' field, which calls a piece of code that enables the system to
  interact with external systems to perform an action, or set of actions, outside of knowledge and scope of the model
  (see `here <https://ai.google.dev/api/caching#Tool>`__).

.. note:: You can learn about Temperature, TopK and TopP parameters `here
   <https://ai.google.dev/gemini-api/docs/models/generative-models#model-parameters>`__ and `here
   <https://pub.towardsai.net/how-does-an-llm-generate-text-fd9c57781217>`__. In general, temperature
   increases creativity and diversity in phrasing variety, while top-p and top-k influences variety of individual
   words with low values leading to potentially repetitive summaries. The only way to get these "right" is through
   experimentation with actual data, as the results are highly dependent on the input and subjective to your personal
   preferences.

Diff following the summary
::::::::::::::::::::::::::

* ``diff`` (a string or a dict): The differ generating the diff that follows the summary in the report: either a
  differ name, or a dict with the differ's ``name`` and its sub-directives, written as for the :ref:`differ <differ>`
  directive. Any differ can be used except ``ai_google`` and ``image`` (default: ``unified``). For example, a
  word-by-word diff:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   command: date
   differ:
     name: ai_google
     diff: wdiff

Or a unified diff with 5 context lines and without range information:

.. code-block:: yaml

   # yaml-language-server: $schema=jobs.schema.json
   command: date
   differ:
     name: ai_google
     diff:
       name: unified
       context_lines: 5
       range_info: false

The differ's defaults in ``differ_defaults`` in the :ref:`configuration <configuration>` file apply, as they do
to the ``differ`` directive, and its sub-directives given in ``diff`` take precedence over them. An unknown differ, or
a sub-directive it does not support, stops :program:`webchanges` with an error message, as it does for the ``differ``
directive, and the model is not called. This diff is not the one sent to the model, which is set by the ``prompt``.

.. versionadded:: 3.40
   ``diff``.

.. deprecated:: 3.40
   ``unified`` (a dict of directives passed to the ``unified`` differ); replace ``unified: {...}`` with
   ``diff: {name: unified, ...}``. It still works but prints a deprecation warning, and is ignored if ``diff`` is also
   given.


Default system instructions and prompts:
::::::::::::::::::::::::::::::::::::::::

Special variables for prompt
............................
When present in the prompt text, the following will be replaced:

* ``{old_text}``: Replaced with the old text.
* ``{new_text}``: Replaced with the new (currently retrieved) text.
* ``{unified_diff}``: Replaced with a unified_diff, with 999 context lines unless changed by
  ``prompt_ud_context_lines`` (see above).
* ``{unified_diff_new}`` Replaced with the added lines from the unified_diff, with the initial ``+`` stripped
  (e.g. roughly the new text).


Default
.......

System instructions
'''''''''''''''''''
   You are a skilled journalist tasked with analyzing two versions of a text and summarizing the key differences in
   meaning between them. The audience for your summary is already familiar with the text's content, so you can focus on
   the most significant changes.

   **Instructions:**

   1. Carefully examine the old version of the text, provided within the ``<old_version>`` and ``</old_version>`` tags.
   2. Carefully examine the new version of the text, provided within the ``<new_version>`` and ``</new_version>`` tags.
   3. Compare the two versions, identifying areas where the meaning differs. This includes additions, removals, or
      alterations that change the intended message or interpretation.
   4. Ignore changes that do not affect the overall meaning, even if the wording has been modified.
   5. Summarize the identified differences, except those ignored, in a clear and concise manner, explaining how the
      meaning has shifted or evolved in the new version compared to the old version only when necessary. Be specific
      and provide examples to illustrate your points when needed.
   6. If there are only additions to the text, then summarize the additions.
   7. Use Markdown formatting to structure your summary effectively. Use headings, bullet points, and other Markdown
      elements as needed to enhance readability.
   8. Restrict your analysis and summary to the information provided within the ``<old_version>`` and ``<new_version>``
      tags. Do not introduce external information or assumptions.

Prompt
''''''
   <old_version>
   {old_text}
   </old_version>

   <new_version>
   {new_text}
   </new_version>


With ``additions_only``
.......................

System instructions
'''''''''''''''''''
   You are a skilled journalist. Your task is to summarize the provided text in a clear and concise manner.  Restrict
   your analysis and summary *only* to the text provided. Do not introduce any external information or assumptions.

   Format your summary using Markdown. Use headings, bullet points, and other Markdown elements where appropriate to
   create a well-structured and easily readable summary.

Prompt
''''''
   {unified_diff_new}


.. note::
   No changes are tracked here prior to v3.33 as the differ was in BETA; please refer to the
   :ref:`Changelog <changelog>`.

.. versionchanged:: 3.33
   Removed the BETA tag.
   Added ``thinking_level`` and ``media_resolution`` sub-directives.


.. _command_diff:

``command``
-----------
Call an external differ. The old data and new data are written to a temporary file, and the names of the
two files are appended to the command. The external program will have to exit with a status of 0 if no differences
are found, a status of 1 if any differences are found, or any other status to signify an error (mimicking wdiff's
behavior).

If your differ outputs HTML, you should set ``is_html`` is true.

If ``wdiff`` is called, its output will be colorized when displayed on stdout (typically a screen) and for HTML reports.
However, we strongly recommend you use the built-in :ref:`wdiff_diff` differ instead!

.. tip:: Use the job directive :ref:`monospace` if you want to use a monospace font in the report.

Example
```````

.. code-block:: yaml

   url: https://example.net/command.html
   differ:
     name: command
     command: python mycustomscript.py
     is_html: true  # if the custom differ outputs HTML

.. note:: See :ref:`this note <important_note_for_command_jobs>` for the file security settings required to
   run jobs with this differ in Linux.

.. versionchanged:: 3.21
   Was previously a job sub-directive by the name of ``diff_tool``.

.. versionchanged:: 3.29
   Added ``is_html`` sub-directive.

.. versionchanged:: 3.33
   Added ``context_lines`` sub-directive.



Required directives
```````````````````
* ``command``: The command to execute.

Optional directives
```````````````````
* ``is_html`` (true/false): Whether the output of the command is HTML, for correct formatting in reports (default:
  false).

.. versionchanged:: 3.29
   Added ``is_html`` sub-directive.



.. _deepdiff_diff:

``deepdiff``
------------
.. versionadded:: 3.21

Inspects structured data (JSON, YAML, or XML) on an element by element basis and reports which elements have changed,
using a customized report based on deepdiff's library `DeepDiff
<https://zepworks.com/deepdiff/current/diff.html#module-deepdiff.diff>`__ module.

Examples
````````

.. code-block:: yaml

   url: https://example.net/deepdiff_json.html
   differ: deepdiff


.. code-block:: yaml

   url: https://example.net/deepdiff_xml_ignore_oder.html
   differ:
     name: deepdiff
     data_type: xml  # override deriving it from data type (fka MIME type)
     ignore_order: true

Output:

.. raw:: html

   <embed>
   <div class="output-box-mono"><span style="color:darkred">--- @ Thu, 01 Oct 2020 00:00:00 +0000</span>
   <span style="color:darkgreen">+++ @ Thu, 01 Oct 2020 01:00:00 +0000</span>
   • Type of root[&#39;Items&#39;][0][&#39;<wbr>CurrentInventory&#39;] changed from int to NoneType and value changed from <span style="background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through">&quot;1&quot;</span> to <span style="background-color:#d1ffd1;color:#082b08">None</span>.
   • Type of root[&#39;Items&#39;][0][&#39;<wbr>Description&#39;] changed from str to NoneType and value changed from <span style="background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through">&quot;Gadget&quot;</span> to <span style="background-color:#d1ffd1;color:#082b08">None</span>.
   </div>
   </embed>

With ``compact``
::::::::::::::::::::

.. code-block:: yaml

   url: https://example.net/deepdiff_xml_ignore_oder.html
   differ:
     name: deepdiff
     compact: true  #  more compact YAML-style report, does not report type changes

Output:

.. raw:: html

   <embed>
   <div class="output-box-mono"><span style="color:darkred">--- @ Thu, 01 Oct 2020 00:00:00 +0000</span>
   <span style="color:darkgreen">+++ @ Thu, 01 Oct 2020 01:00:00 +0000</span>
   • ⊤[&#39;Items&#39;][0][&#39;<wbr>CurrentInventory&#39;]: <span style="background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through">&quot;1&quot;</span> ⮕ <span style="background-color:#d1ffd1;color:#082b08">None</span>.
   • ⊤[&#39;Items&#39;][0][&#39;<wbr>Description&#39;]: <span style="background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through">&quot;Gadget&quot;</span> ⮕ <span style="background-color:#d1ffd1;color:#082b08">None</span>.
   </div>
   </embed>


Optional directives
```````````````````
* ``data_type`` (``json``, ``yaml``, or ``xml``): The type of data being analyzed if different than the data's media
  type (fka MIME type), defaulting to ``json`` if unable to derive.
* ``ignore_order`` (true/false): Whether to ignore the order in which the items have appeared (default: false).
* ``ignore_string_case`` (true/false): Whether to be case-sensitive or not when comparing strings (default: false).
* ``significant_digits`` (int): The number of digits AFTER the decimal point to be used in the comparison (default:
  no limit).
* ``compact`` (true/false): Produce a more compact YAML-style report which also ignores type changes (e.g. "type changed
  from NoneType to str").
* ``cutoff_distance_for_pairs`` (float, 0 to 1): With ``ignore_order: true``, two changed items are paired and
  compared in depth only if their `deep distance
  <https://zepworks.com/deepdiff/current/deep_distance.html>`__ is below this value; otherwise they are reported as
  one item removed plus one item added (default: 1.0, i.e. always pair; the deepdiff library's own default is 0.3).
* ``cutoff_intersection_for_pairs`` (float, 0 to 1): With ``ignore_order: true``, pairing of changed items is
  attempted only if the intersection distance of the two iterables (0 = identical, 1 = nothing in common) is below
  this value; otherwise each changed item is reported in its entirety (default: 1.0, i.e. always attempt pairing; the
  deepdiff library's own default is 0.7).
* ``threshold_to_diff_deeper`` (float, 0 to 1): The fraction of keys two dictionaries must share for them to be
  compared key by key instead of being reported as one whole new value (default: 0, i.e. always compare key by key;
  the deepdiff library's own default is 0.33).


.. note::

   Unlike the deepdiff library's own defaults, :program:`webchanges` defaults ``cutoff_distance_for_pairs``,
   ``cutoff_intersection_for_pairs`` and ``threshold_to_diff_deeper`` to always drill down and report the individual
   nested values that changed: since the two snapshots being compared come from the same source, they are
   near-identical by construction, and a changed dictionary in a list is almost always "the same object, but
   modified" rather than an unrelated one. Doing so requires DeepDiff to run additional comparison passes, which can
   be slow when the data contains very large lists of changed items; if a run takes too long, set these directives to
   the deepdiff library's own defaults (0.3, 0.7 and 0.33 respectively) to trade granularity for speed, at the cost
   of a changed item potentially being reported as its entire old contents replaced by its entire new contents.



Required packages
`````````````````
To run jobs with this differ, you need to first install :ref:`additional Python packages <optional_packages>` as
follows:

.. code-block:: bash

   uv pip install --upgrade webchanges[deepdiff]

.. versionchanged:: 3.30
   Added support for YAML data.

.. versionchanged:: 3.30.1
   Added ``compact`` sub-directive.

.. versionchanged:: 3.37
   Changed items in iterables and dictionaries are now always compared in depth, so only the individual nested
   values that changed are reported instead of the entire before-and-after contents; added the
   ``cutoff_distance_for_pairs``, ``cutoff_intersection_for_pairs`` and ``threshold_to_diff_deeper`` sub-directives
   to tune this behavior.


.. _image_diff:

``image``
---------
.. versionadded:: 3.21
   As BETA.

.. note:: This differ is currently in BETA, mostly because it's unclear what more needs to be developed, changed or
   parametrized in order to make the differ work with the vast variety of images. Feedback welcomed `here
   <https://github.com/mborsetti/webchanges/discussions>`__.

Highlights changes in an image by overlaying them in yellow on a greyscale version of the original image. Only works
with HTML reports.

Examples
````````

Monitor a URL of an image directly, and see if the image changes:

.. code-block:: yaml

   url: https://sources.example.net/productimage.jpg
   filters:
     - ascii85
   differ:
     name: image
     data_type: ascii85


Extract an image URL from an HTML <img> tag and monitor if this URL changes:

.. code-block:: yaml

   url: https://www.example.net/productpage.html
   filters:
     - xpath: //div[@class="image"]/img/@src
   differ:
     name: image
     data_type: url

Optional directives
```````````````````
This differ is currently in BETA and these directives may change in the future.

* ``data_type`` (``url``, ``filename``, ``ascii85`` or ``base64``): The type of data to process: a link to the image,
  the path to the file containing the image, or the image itself encoded as `Ascii85
  <https://en.wikipedia.org/wiki/Ascii85>`__ or `RFC 4648 <https://datatracker.ietf.org/doc/html/rfc4648.html>`__
  `Base_64 <https://en.wikipedia.org/wiki/Base64>`__ text (default: ``url``).
* ``mse_threshold`` (float): The minimum mean squared error (MSE) between two images to consider them changed;
  requires the package ``numpy`` to be installed (default: 2.5).

.. note:: If you pass a ``url`` or ``filename`` to the differ, it will detect changes only if the url or
  filename changes, not if the image behind the url/filename does; no change will be reported if the url or filename
  changes but the image doesn't. To detect changes in an image when the url or filename doesn't change, build a job
  that captures the image itself encoded in Ascii85 (preferably, see the :ref:`ascii85` filter) or Base64 and set
  ``data_type`` accordingly.

Required packages
`````````````````
To run jobs with this differ, you need to first install :ref:`additional Python packages <optional_packages>` as
follows:

.. code-block:: bash

   uv pip install --upgrade webchanges[imagediff]

To download images from a URL, this differ uses the ``httpx2`` HTTP client library installed with
:program:`webchanges` or, if it has been removed, ``requests`` or ``curl_cffi``. Its ``ai_google``
sub-directive, however, requires ``httpx2`` (see :ref:`ai_google_diff`).

.. versionchanged:: 3.38
   Images can be downloaded with ``requests`` or ``curl_cffi`` when ``httpx2`` is not installed.



.. _table_diff:

``table``
---------
Similar to :ref:`unified <unified_diff>`, it performs a line-by-line comparison and reports lines that have been added,
deleted, or changed. However, this is reported in an HTML table format showing a side by side, line by line comparison
of text with inter-line and intra-line change highlights produced by Python's `difflib.HtmlDiff
<https://docs.python.org/3/library/difflib.html#difflib.HtmlDiff>`__ class.

Example
```````
.. code-block:: yaml

   url: https://example.net/table.html
   differ: table


Output:

.. raw:: html

   <embed>
     <style>
        .diff { border: 2px solid; }
        .diff_add { color: green; background-color: lightgreen; }
        .diff_sub { color: red; background-color: lightred; }
        .diff_chg { color: orange; background-color: lightyellow; }
     </style>
     <div class="output-box">
     <table class="diff" id="difflib_chg_to0__top" cellspacing="0" cellpadding="0" rules="groups" >
       <colgroup></colgroup> <colgroup></colgroup> <colgroup></colgroup>
       <colgroup></colgroup> <colgroup></colgroup> <colgroup></colgroup>
       <tbody>
       <tr>
         <td class="diff_next" id="difflib_chg_to0__1"><a href="#difflib_chg_to0__0">f</a></td>
         <td class="diff_header" id="from0_1">1</td>
         <td nowrap="nowrap">This&nbsp;line&nbsp;is&nbsp;the&nbsp;same</td>
         <td class="diff_next"><a href="#difflib_chg_to0__0">f</a></td>
         <td class="diff_header" id="to0_1">1</td>
         <td nowrap="nowrap">This&nbsp;line&nbsp;is&nbsp;the&nbsp;same</td>
       </tr>
       <tr>
         <td class="diff_next"><a href="#difflib_chg_to0__1">n</a></td>
         <td class="diff_header" id="from0_2">2</td>
         <td nowrap="nowrap"><span class="diff_sub">This&nbsp;line&nbsp;is&nbsp;in&nbsp;the&nbsp;left&nbsp;file&nbsp;but&nbsp;not&nbsp;the&nbsp;right</span></td>
         <td class="diff_next"><a href="#difflib_chg_to0__1">n</a></td>
         <td class="diff_header"></td>
         <td nowrap="nowrap"></td>
       </tr>
       <tr>
         <td class="diff_next"></td>
         <td class="diff_header" id="from0_3">3</td>
         <td nowrap="nowrap">Another&nbsp;line&nbsp;that&nbsp;is&nbsp;the&nbsp;same</td>
         <td class="diff_next"></td>
         <td class="diff_header" id="to0_2">2</td>
         <td nowrap="nowrap">Another&nbsp;line&nbsp;that&nbsp;is&nbsp;the&nbsp;same</td>
       </tr>
       <tr>
         <td class="diff_next"><a href="#difflib_chg_to0__top">t</a></td>
         <td class="diff_header"></td>
         <td nowrap="nowrap"></td>
         <td class="diff_next"><a href="#difflib_chg_to0__top">t</a></td>
         <td class="diff_header" id="to0_3">3</td>
         <td nowrap="nowrap"><span class="diff_add">This&nbsp;line&nbsp;is&nbsp;in&nbsp;the&nbsp;right&nbsp;file&nbsp;but&nbsp;not&nbsp;the&nbsp;left</span></td>
       </tr>
       </tbody>
    </table>
    </div>
   </embed>

For backwards compatibility, this is the default differ for an ``html`` reporter with the configuration setting
``diff`` (deprecated) set to ``html``.

Optional directives
```````````````````
* ``tabsize`` (int): Tab stop spacing (default: 8).

.. versionchanged:: 3.21
   Became a standalone differ (previously only accessible through configuration file settings).
   Added the ``tabsize`` directive.


.. _wdiff_diff:

``wdiff``
---------
.. versionadded:: 3.24

Performs a word-by-word comparison highlighting words that have been added (:additions:`added`) or deleted
(:deletions:`deleted`). Changed words are displayed twice: once marked as "deleted" (:deletions:`deleted`)
representing the old word(s), and the new word(s) as "added" (:additions:`added`). Line breaks are maintained.

It is similar to `GNU's Wdiff <https://www.gnu.org/software/wdiff/>`__ and to ``git diff --word-diff``, but requires
no external dependency:

* As with ``git``, the data is first compared line by line, then word by word within each block of changed lines. This
  is fast even with large data, and a word is never matched with a common one on a distant line.
* Whitespace separates words and is not compared, so a change of whitespace only (e.g. spaces added, a blank line
  removed, or a line split in two) is not a change, and is not reported.
* A word is a run of letters and digits, which can include a ``.``, ``,``, ``:``, ``/``, ``-`` or apostrophe between
  them (e.g. ``2.50``, ``1,000``, ``e-mail``, ``don't``); any other character, such as punctuation, is a word of its own.
  In Chinese and Japanese, which are written without spaces, each Han or kana character is a word.
* A rewritten phrase is reported as one change rather than as a patchwork of changes around the words it has in common
  with the old one (e.g. "the", "of"): unchanged words between two changes are included in them when they are no more
  than either (as the semantic cleanup of `diff-match-patch <https://github.com/google/diff-match-patch>`__ does),
  except at the start or end of a line.
* To limit the time a comparison takes, a block of changed lines with more than about 20,000 words is reported as
  replaced, except for the words at its start and end that have not changed. If this happens with a page that has no
  line breaks, add them with a filter (e.g. :ref:`beautify`).

When the data is Markdown, links, images and code spans are words (a change marker inside them would break them), and
bold (``**``, ``__``) and strikethrough (``~~``) markers are words of their own, so a change to a word inside an
emphasized phrase does not report the unchanged markers as part of the change (e.g. ``**one flower**`` becoming ``**two
flowers**`` is reported as ``**[-one flower-] {+two flowers+}**``).

When the data is HTML, tags, comments and character references (e.g. ``&copy;``) are words. In the text report they
are marked as any other word; in the HTML report the markup is that of the new data (deleted tags are dropped and added
ones kept as they are), and only the text is marked, so that the report remains valid HTML.

When unchanged lines are skipped, they are reported using ``@@``. For example, ``@@ 1...22 @@`` means that lines 1 to
22 of the diff are skipped from the report as they are unchanged.

.. versionchanged:: 3.40
   Compares lines first, ignores changes of whitespace only, splits punctuation and Han and kana characters into words
   of their own, reports rewritten phrases as one change, and keeps the HTML report of HTML data valid.

.. versionchanged:: 3.41
   Reports very large blocks of changed lines as replaced.

Example
```````

.. code-block:: yaml

   command: The time now is %time% UTC  # Windows
   differ: wdiff

Output:

.. raw:: html

   <embed>
     <div class="output-box">
     <span style="font-family:monospace"><span style="color:darkred">--- @ Thu, 01 Oct 2020 00:00:00 +0000</span><br>
     <span style="color:darkgreen">+++ @ Thu, 01 Oct 2020 01:00:00 +0000</span><br>
     The time now is <span style="background-color:#fff0f0;color:#9c1c1c;text-decoration:line-through">
     00:00:00.00</span>
     <span style="background-color:#d1ffd1;color:#082b08">01:00:00.00</span> UTC</span>
     <hr style="margin-top:0.5em;margin-bottom:0.5em">
     <span style="font-style:italic">Checked 1 source in 0.1 seconds with <a href="https://pypi.org/project/webchanges/" target="_blank">webchanges</a>.</span>
     </div>
   </embed>

Optional directives
```````````````````
* ``context_lines`` (int): The number of context lines on each side of changes to provide surrounding content to
  better understand the changes (default: 3).
* ``range_info`` (true/false): Include range information lines for unreported lines (default: true).
* ``color`` (true/false): Colorize the text report with ANSI escape codes, which a terminal displays in color; if
  false, removed words are marked ``[-like this-]`` and added ones ``{+like this+}`` instead (default: true). HTML
  reports are always colorized.

.. versionchanged:: 3.37
   Markdown bold (``**``) and strikethrough (``~~``) markers are tokenized separately, so unchanged markers around
   changed words are no longer reported as part of the change.
