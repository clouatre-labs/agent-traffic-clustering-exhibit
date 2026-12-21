"""
v2 feature builder for the Mintlify corpus. Pure functions; no clustering.

Labels (operator) are used only for record selection and stoplist generation.

Arms:
- names_included: version-masked lowercase token bag of the literal UA examples.
- identity_stripped: names_included with every URL or email replaced by one URL
  sentinel and every token containing a stoplist term removed.
A bag with no token other than sentinels is encoded as {EMPTY: 1} before L2.
"""

import collections
import json
import re

import numpy as np

from scripts.v2.ingest import MINTLIFY_PATH

EXCLUDED_OPERATORS = ("Various",)
MIN_CLASS_SIZE = 3
STOPLIST_MIN_LEN = 4
ARMS = ("names_included", "identity_stripped")

VERSION = "<v>"
URL = "<url>"
EMPTY = "<empty>"
SENTINELS = (VERSION, URL, EMPTY)

# Regex syntax found in userAgents patterns; removed before tokenizing so no
# escape-artifact tokens ("bgptbot", "version>") survive.
_REGEX_GROUP = re.compile(r"\(\?(?:<[A-Za-z_][A-Za-z0-9_]*>|<[=!]|[:=!])")
_REGEX_CLASS = re.compile(r"\[[^\]]*\][+*?]?")
_REGEX_DIGIT = re.compile(r"\\d[+*?]?")
_REGEX_ESCAPE_LETTER = re.compile(r"\\[A-Za-z]")
_REGEX_ESCAPE_PUNCT = re.compile(r"\\(.)")

_URL = re.compile(r"(?:[a-z][a-z0-9+.-]*://|www\.)[^\s;()]+|[^\s;()+]+@[^\s;()]+")
_VERSION = re.compile(r"\d+(?:[._]\d+)*")
_TOKEN = re.compile(r"(?:[a-z]|<v>|<url>)(?:[a-z/_.-]|<v>)*")


def load_agents(path=MINTLIFY_PATH):
    return json.loads(path.read_text(encoding="utf-8"))


def select_records(agents):
    """Drop 'Various' and agents without a literal example, then classes < 3.

    Returns (records, labels) in source order.
    """
    eligible = [
        agent
        for agent in agents
        if agent["operator"] not in EXCLUDED_OPERATORS and agent.get("examples")
    ]
    sizes = collections.Counter(agent["operator"] for agent in eligible)
    records = [
        agent for agent in eligible if sizes[agent["operator"]] >= MIN_CLASS_SIZE
    ]
    return records, [agent["operator"] for agent in records]


def _strip_regex(text):
    text = _REGEX_GROUP.sub("", text)
    text = _REGEX_CLASS.sub(lambda m: "0" if "\\d" in m.group() else " ", text)
    text = _REGEX_DIGIT.sub("0", text)
    text = _REGEX_ESCAPE_LETTER.sub(" ", text)
    return _REGEX_ESCAPE_PUNCT.sub(r"\1", text)


def tokenize(text, mask_urls=False):
    """Lowercase tokens with digit runs masked to <v>; optional URL sentinel."""
    text = _strip_regex(text).lower()
    if mask_urls:
        text = _URL.sub(f" {URL} ", text)
    text = _VERSION.sub(VERSION, text)
    tokens = (token.strip("/._-") for token in _TOKEN.findall(text))
    return [token for token in tokens if token]


def build_stoplist(records):
    """Sorted terms (len >= 4) from operator names, agent ids, and agent names.

    Each token from tokenize() contributes itself and its alphabetic parts.
    """
    terms = set()
    for agent in records:
        for text in (agent["operator"], agent["id"], agent["name"]):
            for token in tokenize(text):
                for part in (token, *re.split(r"[^a-z]+", token)):
                    if len(part) >= STOPLIST_MIN_LEN and "<" not in part:
                        terms.add(part)
    return sorted(terms)


def build_bag(agent, arm, stoplist=()):
    """Token counts over the agent's literal examples for one arm."""
    if arm not in ARMS:
        raise ValueError(f"unknown arm: {arm}")
    stripped = arm == "identity_stripped"
    bag = collections.Counter()
    for example in agent.get("examples", []):
        for token in tokenize(example, mask_urls=stripped):
            if (
                stripped
                and token not in SENTINELS
                and any(t in token for t in stoplist)
            ):
                continue
            bag[token] += 1
    if all(token in SENTINELS for token in bag):
        return {EMPTY: 1}
    return dict(sorted(bag.items()))


def vectorize(bags):
    """Fixed sorted vocabulary and L2-normalized count matrix."""
    vocabulary = sorted({token for bag in bags for token in bag})
    index = {token: i for i, token in enumerate(vocabulary)}
    matrix = np.zeros((len(bags), len(vocabulary)), dtype=float)
    for row, bag in enumerate(bags):
        for token, count in bag.items():
            matrix[row, index[token]] = count
    norms = np.linalg.norm(matrix, axis=1)
    if np.any(norms == 0):
        raise ValueError("zero row: every bag must carry a token or the EMPTY sentinel")
    return vocabulary, matrix / norms[:, None]
