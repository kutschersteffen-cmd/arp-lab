"""Phrases of a text for the M1 replay: token 2- and 3-grams, no model involved (spec m1-corpus-replay).

Segments end at . ! ? ; : and line breaks; a word that is not a token (shorter than 2 characters or without a
letter) ends a run of tokens like a segment end. A phrase's first and last token are not stopwords.
"""

import re

# English stop words from scikit-learn's ENGLISH_STOP_WORDS (sklearn/feature_extraction/_stop_words.py),
# which takes them from the Glasgow Information Retrieval Group list.
# Copyright (c) 2007-2024 The scikit-learn developers. BSD-3-Clause licence:
# https://github.com/scikit-learn/scikit-learn/blob/main/COPYING
_STOPWORD_TEXT = """
a about above across after afterwards again against all almost alone along already also although
always am among amongst amoungst amount an and another any anyhow anyone anything anyway anywhere
are around as at back be became because become becomes becoming been before beforehand behind being
below beside besides between beyond bill both bottom but by call can cannot cant co con could
couldnt cry de describe detail do done down due during each eg eight either eleven else elsewhere
empty enough etc even ever every everyone everything everywhere except few fifteen fifty fill find
fire first five for former formerly forty found four from front full further get give go had has
hasnt have he hence her here hereafter hereby herein hereupon hers herself him himself his how
however hundred i ie if in inc indeed interest into is it its itself keep last latter latterly least
less ltd made many may me meanwhile might mill mine more moreover most mostly move much must my
myself name namely neither never nevertheless next nine no nobody none noone nor not nothing now
nowhere of off often on once one only onto or other others otherwise our ours ourselves out over own
part per perhaps please put rather re same see seem seemed seeming seems serious several she should
show side since sincere six sixty so some somehow someone something sometime sometimes somewhere
still such system take ten than that the their them themselves then thence there thereafter thereby
therefore therein thereupon these they thick thin third this those though three through throughout
thru thus to together too top toward towards twelve twenty two un under until up upon us very via
was we well were what whatever when whence whenever where whereafter whereas whereby wherein
whereupon wherever whether which while whither who whoever whole whom whose why will with within
without would yet you your yours yourself yourselves
"""
STOPWORDS = frozenset(_STOPWORD_TEXT.split())

_SEGMENT_END = re.compile(r"[.!?;:\n\r]")
_SENTENCE_END = re.compile(r"(?<=[.!?])|[\n\r]")
_WORD = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")


def _is_token(word: str) -> bool:
    return len(word) >= 2 and any(c.isalpha() for c in word)


def _runs(text: str):
    """Runs of consecutive tokens; a segment end or a non-token word closes a run."""
    for segment in _SEGMENT_END.split(text.lower()):
        run: list[str] = []
        for word in _WORD.findall(segment):
            if _is_token(word):
                run.append(word)
            else:
                if run:
                    yield run
                run = []
        if run:
            yield run


def phrases(text: str) -> set[str]:
    """Distinct 2- and 3-grams whose first and last token are not stopwords."""
    found = set()
    for run in _runs(text):
        for n in (2, 3):
            for i in range(len(run) - n + 1):
                gram = run[i:i + n]
                if gram[0] not in STOPWORDS and gram[-1] not in STOPWORDS:
                    found.add(" ".join(gram))
    return found


def contains(a: str, b: str) -> bool:
    """True when a's tokens appear as a contiguous run in b's tokens (either phrase may be the longer)."""
    ta, tb = a.split(), b.split()
    if len(ta) > len(tb):
        return False
    return any(tb[i:i + len(ta)] == ta for i in range(len(tb) - len(ta) + 1))


def sentence_with(text: str, phrase: str) -> str:
    """The first sentence (split at . ! ? and line breaks, original case) whose phrases include phrase."""
    for sentence in _SENTENCE_END.split(text):
        if phrase in phrases(sentence):
            return " ".join(sentence.split())[:300]
    return ""
