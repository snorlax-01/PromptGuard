"""Pattern-based PII: e-mail, phone (KR / international), RRN, card number."""
import re

from promptguard.core.interfaces import Detector, Finding


def _digits(s):
    return re.sub(r"\D", "", s)


def _luhn(digits):
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def _valid_rrn(value):
    d = _digits(value)
    month, day = int(d[2:4]), int(d[4:6])
    return 1 <= month <= 12 and 1 <= day <= 31


def _valid_card(value):
    d = _digits(value)
    return 13 <= len(d) <= 19 and _luhn(d) and len(set(d)) > 1


def _valid_phone(value):
    return 9 <= len(_digits(value)) <= 15


def mask_email(v):
    local, _, domain = v.partition("@")
    return local[:2] + "***@" + domain


def mask_digits(v, keep_tail=4):
    """Replace digits with '*', keeping separators and the last `keep_tail` digits."""
    total = len(_digits(v))
    seen, out = 0, []
    for ch in v:
        if ch.isdigit():
            seen += 1
            out.append(ch if seen > total - keep_tail else "*")
        else:
            out.append(ch)
    return "".join(out)


_SEP = r"[ .-]?"

# A run of digit groups joined by single space/hyphen separators. A card may start or end at
# any group boundary inside it (e.g. after a year: "2024 4111 1111 1111 1111").
_DIGIT_RUN = re.compile(r"\d+(?:[ -]\d+)*")
_GROUP = re.compile(r"\d+")


class _CardFinder:
    """Tries every group-aligned window of 13-19 digits, longest first per start, so a number
    next to a card cannot make a greedy match fail validation and hide the card."""

    def finditer(self, text):
        for run in _DIGIT_RUN.finditer(text):
            groups = [(m.start(), m.end()) for m in _GROUP.finditer(run.group(0))]
            i = 0
            while i < len(groups):
                windows, digits = [], 0
                for j in range(i, len(groups)):
                    digits += groups[j][1] - groups[j][0]
                    if digits > 19:
                        break
                    if digits >= 13:
                        windows.append(j)
                hit = None
                for j in reversed(windows):
                    a, b = run.start() + groups[i][0], run.start() + groups[j][1]
                    if _valid_card(text[a:b]):
                        hit = (a, b, j)
                        break
                if hit:
                    yield _Span(hit[0], hit[1], text[hit[0]:hit[1]])
                    i = hit[2] + 1
                else:
                    i += 1


class _Span:
    def __init__(self, start, end, value):
        self._start, self._end, self._value = start, end, value

    def start(self):
        return self._start

    def end(self):
        return self._end

    def group(self, _=0):
        return self._value


PATTERNS = [
    # (type, regex, validator, masker, priority)
    ("EMAIL",
     re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![A-Za-z0-9-])"),
     None, mask_email, 10),
    ("RRN",
     re.compile(r"(?<!\d)\d{6}[ -]?[1-8]\d{6}(?!\d)"),
     _valid_rrn, lambda v: mask_digits(v, 0), 20),
    ("CARD",
     _CardFinder(),
     _valid_card, mask_digits, 30),
    ("PHONE",
     re.compile(
         r"(?<![\d+])(?:\+82" + _SEP + r"0?1[016789]|01[016789])" + _SEP + r"\d{3,4}" + _SEP + r"\d{4}(?!\d)"
         r"|(?<![\d+])(?:\+82" + _SEP + r"0?|0)(?:2|[3-6][1-5]|70)" + _SEP + r"\d{3,4}" + _SEP + r"\d{4}(?!\d)"
         r"|(?<![\w+])\+(?!82)[1-9]\d{0,2}(?:" + _SEP + r"\d{2,4}){2,4}(?!\d)"),
     _valid_phone, mask_digits, 40),
]


class RegexPIIDetector(Detector):
    name = "regex_pii"

    def __init__(self, config, ctx):
        super().__init__(config, ctx)
        enabled = config.get("types", {})
        self.patterns = [p for p in PATTERNS if enabled.get(p[0], True)]

    def detect(self, text):
        findings = []
        for ftype, regex, valid, mask, priority in self.patterns:
            for m in regex.finditer(text):
                value = m.group(0)
                if valid and not valid(value):
                    continue
                findings.append(Finding(type=ftype, start=m.start(), end=m.end(), detector=self.name,
                                        masked=mask(value), priority=priority))
        return findings
