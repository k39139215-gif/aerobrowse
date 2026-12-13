"""Compare the production walk with the former selector on 1,500 DOMs."""

import random

from bs4 import BeautifulSoup

from aerobrowse.pruner import _hidden, _sanitize

SELECTOR = '[hidden], [inert], [aria-hidden="true"], input[type="hidden"]'


def test_hidden_walk_matches_selector_including_nested_subtrees():
    rng = random.Random(20261213)
    attrs = (
        "",
        "hidden",
        'HIDDEN="false"',
        'hidden="until-found"',
        "inert",
        'inert=""',
        'aria-hidden="true"',
        'aria-hidden="TRUE"',
        'aria-hidden="false"',
        'aria-hidden=" true "',
        'type="hidden"',
        'type="HiDdEn"',
        'type="hidden "',
        'type="text"',
        'data-hidden="true"',
        'aria-hidden="tr&#117;e"',
        'type="h&#105;dden"',
    )
    for case in range(1500):

        def attributes():
            return " ".join(rng.sample(attrs, rng.randrange(3)))

        html = (
            f"<main><section {attributes()}><p {attributes()}>text {case}</p>"
            f"<input {attributes()}><button {attributes()}>child</button></section>"
            f"<input {attributes()}><div {attributes()}>tail</div></main>"
        )
        soup = BeautifulSoup(html, "html.parser")
        expected = BeautifulSoup(html, "html.parser")
        assert [id(tag) for tag in soup.find_all(_hidden)] == [
            id(tag) for tag in soup.select(SELECTOR)
        ], (case, html)
        for tag in expected.select(SELECTOR):
            if tag.parent:
                tag.decompose()
        _sanitize(soup, set())
        assert str(soup) == str(expected), (case, html)
