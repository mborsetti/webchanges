"""Test utility functions."""

from __future__ import annotations

import time
from html import unescape
from typing import Any

import pytest

from webchanges.util import (
    _markdown_parser,
    chunk_string,
    dur_text,
    get_new_version_number,
    is_markdown_table_separator,
    linkify,
    mark_to_html,
    markdown_table_runs,
    split_markdown_table_row,
)

CHUNK_TEST_DATA = [
    # Numbering for just one item doesn't add the numbers
    ('Hello World', 100, True, ['Hello World']),
    ('This Is A Long Message', 5, False, ['This', 'Is A', 'Long', 'Messa', 'ge']),
    (
        (
            'This Is A Very Long Message That Should Be Numbered',
            20,
            True,
            # 12345678901234567890
            ['This Is A Very (1/4)', 'Long Message (2/4)', 'That Should Be (3/4)', 'Numbered (4/4)'],
        )
    ),
    (
        (
            'Averylongwordthathas\nnewlineseparationgoingon',
            15,
            True,
            # 123456789012345
            ['Averylong (1/5)', 'wordthath (2/5)', 'as\nnewlin (3/5)', 'eseparati (4/5)', 'ongoingon (5/5)'],
        )
    ),
]


@pytest.mark.parametrize(('string', 'length', 'numbering', 'output'), CHUNK_TEST_DATA)
def test_chunkstring(string: str, length: int, numbering: bool, output: list[str]) -> None:
    assert [x.strip() for x in chunk_string(string, length, numbering=numbering)] == output


def test_chunk_tooshort_1(caplog: pytest.LogCaptureFixture) -> None:
    chunk_string(
        'Lorem ipsum dolor sit amet, consectetur adipiscing elit, sed do eiusmod tempor incididunt ut labore et dolore '
        'magna aliqua.',
        9,
        numbering=True,
    )
    message = caplog.text
    assert 'Not enough space to chunkify string with line numbering (1)' in message


@pytest.mark.parametrize(
    ('duration', 'expected'), [(0.5, '0.5 seconds'), (1.0, '1 second'), (12.3, '12 seconds'), (75, '1:15')]
)
def test_dur_text(duration: float, expected: str) -> None:
    assert dur_text(duration) == expected


def test_linkify() -> None:
    assert linkify('Test www.example.com') == 'Test <a href="https://www.example.com">www.example.com</a>'
    assert (
        linkify(
            'Test https://www.example.com/thisisalonglink',
            shorten=True,
            require_protocol=True,
            extra_params='rel="nofollow"',
        )
        == 'Test <a href="https://www.example.com/thisisalonglink" rel="nofollow" '
        'title="https://www.example.com/thisisalonglink">https://www.example.com/thisisal...</a>'
    )
    assert linkify('ftp://test', require_protocol=True) == 'ftp://test'
    assert (
        linkify('ftp://test', require_protocol=True, permitted_protocols=('ftp',))
        == '<a href="ftp://test">ftp://test</a>'
    )
    assert (
        linkify('www.test.com', extra_params=' rel="nofollow"')
        == '<a href="https://www.test.com" rel="nofollow">www.test.com</a>'
    )
    assert (
        linkify('www.5678901234567890123.com/weather')
        == '<a href="https://www.5678901234567890123.com/weather">www.5678901234567890123.com/weather</a>'
    )
    assert (
        linkify('www.test.com?param1=true&param2=false')
        == '<a href="https://www.test.com?param1=true&amp;param2=false">www.test.com?param1=true&amp;param2=false</a>'
    )


def test_linkify_escapes_text() -> None:
    """None of the text is HTML in the result, whether in a link, next to it or without any."""
    assert linkify('<b>a</b> & "c"') == '&lt;b&gt;a&lt;/b&gt; &amp; &quot;c&quot;'
    url = 'https://example.com/a'
    assert linkify(f'<a href="{url}">b</a>') == (f'&lt;a href=&quot;<a href="{url}">{url}</a>&quot;&gt;b&lt;/a&gt;')
    assert linkify(f"{url}'onclick='b'c") == (
        f'<a href="{url}&#x27;onclick=&#x27;b&#x27;c">{url}&#x27;onclick=&#x27;b&#x27;c</a>'
    )
    assert linkify("ftp://a'b www.c'd", require_protocol=True) == 'ftp://a&#x27;b www.c&#x27;d'


@pytest.mark.parametrize('unit', ['a-', 'http://(', 'www.(!', 'a://'])
def test_linkify_hostile_text(unit: str) -> None:
    """Text made to be slow to search for links is not: this takes well below 1 s, or minutes in quadratic time."""
    start = time.process_time()
    linkify(unit * 50_000)
    assert time.process_time() - start < 10


def test_get_new_version_number() -> None:
    version = get_new_version_number(timeout=1)
    # '' = running the latest release, True = running a newer-than-released version (e.g. an rc), False = no
    # version information available; a version string means PyPi has a newer release than this code!
    assert version in ('', True, False)


@pytest.mark.parametrize(
    ('lines', 'runs'),
    [
        # GFM table with its separator, and one from the html2text filter (no outer pipes)
        (['text', '| a | b |', '|---|:-:|', '| 1 | 2 |', 'text'], [(1, 4, 2)]),
        (['a| b', '---|---', '1| 2'], [(0, 3, 1)]),
        # without a separator (e.g. out of a diff's context), only lines starting and ending with a '|'
        (['| 1 | 2 |', '| 3 | 4 |'], [(0, 2, None)]),
        (['Home | About', 'a | b'], []),
        (['| 1 | 2 |', 'x | y', '| 3 | 4 |'], [(0, 1, None), (2, 3, None)]),
        (['---', '***'], []),
    ],
)
def test_markdown_table_runs(lines: list[str], runs: list[tuple[int, int, int | None]]) -> None:
    assert markdown_table_runs(lines) == runs


def test_split_markdown_table_row() -> None:
    assert split_markdown_table_row('| a | b |') == ['a', 'b']
    assert split_markdown_table_row('a| b ') == ['a', 'b']
    assert split_markdown_table_row(r'| a \| b | |') == [r'a \| b', '']
    assert is_markdown_table_separator('| :--- | ---: |')
    assert not is_markdown_table_separator('| a | --- |')


LINK = '<a style="font-family:inherit" rel="noopener" target="_blank" href='
CODE = '<span style="font-family:monospace;white-space:pre-wrap">'


@pytest.mark.parametrize(
    ('text', 'expected'),
    [
        ('**a** _b_ *c* ~~d~~', '<strong>a</strong> <em>b</em> <em>c</em> <s>d</s>'),
        ('snake_case_name 2*3*4', 'snake_case_name 2*3*4'),  # no emphasis within words
        ('un**frigging**believable', 'un<strong>frigging</strong>believable'),
        ('## Title', '<strong>Title</strong>'),
        ('#hashtag', '#hashtag'),
        ('  * item', '&nbsp;&nbsp;● item'),
        ('`a  b` c', f'{CODE}a  b</span>&nbsp;c'),
        ('```', '```'),  # a line of a code block, not an empty code block
        ('[a](b)', f'{LINK}"b">a</a>'),
        ('[](b)', f'{LINK}"b">[<em>Link with no text</em>]</a>'),
        ('[a](https://b.org/c_\\(d\\))', f'{LINK}"https://b.org/c_(d)">a</a>'),  # escaped by html2text
        ('[a](b c.html)', f'{LINK}"b%20c.html">a</a>'),  # html2text does not escape spaces
        ('[a](b c "d")', f'{LINK}"b%20c" title="d">a</a>'),
        ('[a](b "say "hi"")', f'{LINK}"b" title="say &quot;hi&quot;">a</a>'),  # nor quotes
        ('`[a](b c)`', f'{CODE}[a](b c)</span>'),
        ('[a](file:///b)', f'{LINK}"file:///b">a</a>'),
        ('<a href="b">c</a>', f'{LINK}"b">c</a>'),
        ('<abbr>a</abbr>', '<abbr>a</abbr>'),
        ('![a](b)', '<img style="max-width:600px;height:auto" src="b" alt="a" />'),
        # emphasis does not overlap with spans, such as those marking the changes
        ('<span>**</span>a<span>**</span>', '<span>**</span>a<span>**</span>'),
        ('**a <span>b** c</span>', '**a <span>b** c</span>'),
        ('*a **b <span>c** d</span> e*', '<em>a **b <span>c** d</span> e</em>'),
        ('**a <span>b</span>** ~~c~~', '<strong>a <span>b</span></strong> <s>c</s>'),
    ],
)
def test_mark_to_html(text: str, expected: str) -> None:
    """Test how a line of Markdown is rendered."""
    assert mark_to_html(text) == expected


@pytest.mark.parametrize('text', ['>' * 200 + 'text', '> ' * 30 + 'text', '- ' * 30 + 'text', '1. ' * 30 + 'text'])
def test_mark_to_html_deep_nesting(text: str) -> None:
    """Test that the text of a line with many nested quotes or lists is not lost."""
    assert mark_to_html(text).endswith('text')


def test_mark_to_html_document() -> None:
    """Test that tables and code blocks of a whole document are rendered."""
    html = mark_to_html('a\n\n| b | c |\n|---|---|\n| 1 | 2 |\n\n```python\nd\n```\n', document=True)
    assert '<table border="1" cellspacing="0">' in html
    assert '<td>2</td>' in html
    assert f'<pre>{CODE}d\n</span></pre>' in html


@pytest.mark.parametrize(
    ('extras', 'expected'),
    [
        (None, 'a_b_c "d" -- e...'),
        ({'middle-word-em': True}, 'a<em>b</em>c "d" -- e...'),
        ({'middle-word-em': False}, 'a_b_c "d" -- e...'),
        ({'smarty-pants': None}, 'a_b_c “d” – e…'),
        ({'strike': None, 'target-blank-links': None}, 'a_b_c "d" -- e...'),
    ],
)
def test_mark_to_html_extras(extras: dict[str, Any] | None, expected: str, caplog: pytest.LogCaptureFixture) -> None:
    """Test the options of the markdown_extras directive."""
    _markdown_parser.cache_clear()
    assert unescape(mark_to_html('a_b_c "d" -- e...', extras=extras)) == expected
    assert not caplog.records


def test_mark_to_html_extras_not_supported(caplog: pytest.LogCaptureFixture) -> None:
    """Test that options that are not supported are ignored, with a single warning."""
    _markdown_parser.cache_clear()
    for _ in range(2):
        assert mark_to_html('a_b_c', extras={'wiki-tables': None, 'footnotes': {}, 'smarty-pants': None}) == 'a_b_c'
    assert [record.message for record in caplog.records] == [
        (
            "Job directive 'markdown_extras': Ignoring 'wiki-tables', as only 'middle-word-em' and 'smarty-pants' are "
            'supported'
        )
    ]


@pytest.mark.parametrize(
    'unit', ['[', '![', '[](', '[a](', '[a][', '](a ', '](a "', '*a ', '*a_ ', '~~a ', '<span>*', '`a``', '<a ', '<!--']
)
def test_mark_to_html_hostile_data(unit: str) -> None:
    """Test that a line made to be slow to render is not: these take well below 1 s, or minutes in quadratic time."""
    start = time.process_time()
    assert mark_to_html(unit * (20_000 // len(unit)))
    assert time.process_time() - start < 10
