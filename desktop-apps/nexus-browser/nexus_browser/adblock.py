"""Ad and tracker blocking with EasyList-style network filters.

Supports the network-rule subset that matters for blocking requests: ``||host^`` anchors,
``|`` start/end anchors, ``*`` and ``^``, ``@@`` exceptions, and the options third-party,
domain=, the resource types and ``document`` (page allow-list). Cosmetic (element-hiding)
rules, regex rules and options that rewrite requests are skipped. A small built-in list works
offline; EasyList and EasyPrivacy are downloaded by the browser (lists.py) and cached.

Rules are indexed by host (for ``||host^`` rules) and by a token from the pattern, so a
lookup only tests the few rules that can match a URL.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

TYPES = {
    "script", "image", "stylesheet", "xmlhttprequest", "subdocument", "media", "font", "object", "ping",
    "websocket", "other", "document",
}  # fmt: skip
_IGNORED_OPTIONS = {"match-case", "important", "all", "1p", "first-party", "3p", "popup", "genericblock", "elemhide"}
_UNSUPPORTED = ("csp", "rewrite", "redirect", "redirect-rule", "removeparam", "replace", "header", "permissions",
                "generichide", "specifichide", "sitekey", "badfilter", "inline-script", "inline-font")  # fmt: skip
_SECOND_LEVEL = {"co", "com", "net", "org", "gov", "edu", "ac", "nic", "gen", "ind", "firm", "ne", "or", "go"}
_TOKEN = re.compile(r"[a-z0-9%]{3,}")
_SEP = r"(?:[^\w\-.%]|$)"

# Built in so blocking works before the first list download (our own list of well-known
# advertising and tracking hosts; the downloaded EasyList/EasyPrivacy are far larger).
BUILTIN = """
||doubleclick.net^
||googlesyndication.com^
||googleadservices.com^
||google-analytics.com^
||googletagmanager.com^
||googletagservices.com^
||adservice.google.com^
||analytics.google.com^
||connect.facebook.net^$third-party
||pixel.facebook.com^
||ads-twitter.com^
||analytics.twitter.com^
||static.ads-twitter.com^
||amazon-adsystem.com^
||adnxs.com^
||adsrvr.org^
||criteo.com^
||criteo.net^
||taboola.com^
||outbrain.com^
||scorecardresearch.com^
||quantserve.com^
||hotjar.com^
||mouseflow.com^
||fullstory.com^
||crazyegg.com^
||mixpanel.com^$third-party
||segment.io^$third-party
||segment.com^$third-party
||newrelic.com^$third-party
||nr-data.net^
||chartbeat.com^
||chartbeat.net^
||moatads.com^
||rubiconproject.com^
||pubmatic.com^
||openx.net^
||casalemedia.com^
||smartadserver.com^
||yieldmo.com^
||bidswitch.net^
||adform.net^
||teads.tv^
||media.net^$third-party
||zedo.com^
||popads.net^
||propellerads.com^
||exoclick.com^
||adroll.com^
||bat.bing.com^
||clarity.ms^
||yandex.ru/metrika^
||mc.yandex.ru^
||branch.io^$third-party
||app-measurement.com^
||onesignal.com^$third-party
||doubleverify.com^
||adsafeprotected.com^
/pagead/js/adsbygoogle.js
/gtag/js?
"""


def registrable(host: str) -> str:
    """Approximate registrable domain (eTLD+1): example.co.uk, example.com."""
    labels = host.lower().strip(".").split(".")
    if len(labels) <= 2:
        return ".".join(labels)
    if labels[-2] in _SECOND_LEVEL and len(labels[-1]) == 2:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _host(url: str) -> str:
    rest = url.split("://", 1)[1] if "://" in url else url
    host = rest.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    host = host.rsplit("@", 1)[-1]
    if host.startswith("["):
        return host.split("]")[0] + "]"
    return host.split(":", 1)[0].lower()


@dataclass
class Rule:
    raw: str
    pattern: str
    exception: bool = False
    host_anchor: str = ""  # ||host^ with nothing after
    third_party: bool | None = None
    types: frozenset[str] = frozenset()
    not_types: frozenset[str] = frozenset()
    domains: tuple[str, ...] = ()
    not_domains: tuple[str, ...] = ()
    _regex: re.Pattern[str] | None = field(default=None, repr=False)

    def regex(self) -> re.Pattern[str]:
        if self._regex is None:
            p = self.pattern
            start = end = ""
            if p.startswith("||"):
                p = p[2:]
                start = r"^[a-z][a-z0-9+.\-]*://(?:[^/?#]*\.)?"
            elif p.startswith("|"):
                p, start = p[1:], "^"
            if p.endswith("|"):
                p, end = p[:-1], "$"
            body = "".join(".*" if ch == "*" else _SEP if ch == "^" else re.escape(ch) for ch in p)
            self._regex = re.compile(start + body + end)
        return self._regex

    def applies(self, url: str, page_host: str, req_host: str, rtype: str) -> bool:
        if self.types and rtype not in self.types:
            return False
        if rtype in self.not_types:
            return False
        if self.third_party is not None:
            third = bool(page_host) and registrable(page_host) != registrable(req_host)
            if third != self.third_party:
                return False
        if self.domains or self.not_domains:
            if any(page_host == d or page_host.endswith("." + d) for d in self.not_domains):
                return False
            if self.domains and not any(page_host == d or page_host.endswith("." + d) for d in self.domains):
                return False
        if self.host_anchor:
            return req_host == self.host_anchor or req_host.endswith("." + self.host_anchor)
        return bool(self.regex().search(url))


_OPTIONS = re.compile(r"[~a-z0-9_\-]+(=[^,]*)?(,[~a-z0-9_\-]+(=[^,]*)?)*", re.IGNORECASE)


def parse(line: str) -> Rule | None:
    line = line.strip()
    if not line or line.startswith(("!", "[")) or "##" in line or "#@#" in line or "#?#" in line or "#$#" in line:
        return None
    exception = line.startswith("@@")
    if exception:
        line = line[2:]
    pattern, opts = line, ""
    if "$" in line:
        head, _, tail = line.rpartition("$")
        if _OPTIONS.fullmatch(tail):  # else the "$" belongs to the pattern (e.g. a regex end anchor)
            pattern, opts = head, tail
    if pattern.startswith("/") and pattern.endswith("/") and len(pattern) > 2:
        return None  # regex rule
    rule = Rule(raw=line, pattern=pattern.lower(), exception=exception)
    types: set[str] = set()
    not_types: set[str] = set()
    for opt in filter(None, (o.strip().lower() for o in opts.split(","))):
        neg = opt.startswith("~")
        name = opt[1:] if neg else opt
        if name in ("third-party", "3p"):
            rule.third_party = not neg
        elif name in ("first-party", "1p"):
            rule.third_party = neg
        elif name.startswith("domain="):
            doms = name[7:].split("|")
            rule.domains = tuple(d for d in doms if not d.startswith("~"))
            rule.not_domains = tuple(d[1:] for d in doms if d.startswith("~"))
        elif name in TYPES:
            (not_types if neg else types).add(name)
        elif name == "xhr":
            (not_types if neg else types).add("xmlhttprequest")
        elif name in ("frame",):
            (not_types if neg else types).add("subdocument")
        elif name in _IGNORED_OPTIONS:
            if name == "popup":
                return None  # pop-ups are handled by the site's pop-up permission
        elif name.startswith(_UNSUPPORTED) or "=" in name:
            return None
        else:
            return None  # an option we do not understand: never block more than intended
    rule.types, rule.not_types = frozenset(types), frozenset(not_types)
    if "document" in rule.types and not exception:
        return None
    m = re.fullmatch(r"\|\|([a-z0-9.\-]+)\^?\|?", rule.pattern)
    if m and not rule.pattern.endswith("|"):
        rule.host_anchor = m.group(1)
    if not rule.pattern.strip("*|^") and not rule.domains:
        return None  # would match everything
    return rule


def _best_token(pattern: str) -> str:
    """The longest token that must appear whole in every matching URL ("" when none)."""
    best = ""
    for m in _TOKEN.finditer(pattern):
        s, e = m.span()
        before = pattern[s - 1] if s else ""
        after = pattern[e] if e < len(pattern) else ""
        if before == "*" or after == "*":
            continue
        if s == 0 and not pattern.startswith("|"):
            continue  # could be the tail of a longer word
        if e == len(pattern) and not pattern.endswith(("|", "^")):
            continue
        if len(m.group()) > len(best):
            best = m.group()
    return best


class Blocker:
    def __init__(self) -> None:
        self.hosts: dict[str, list[Rule]] = {}
        self.tokens: dict[str, list[Rule]] = {}
        self.generic: list[Rule] = []
        self.ex_hosts: dict[str, list[Rule]] = {}
        self.ex_tokens: dict[str, list[Rule]] = {}
        self.ex_generic: list[Rule] = []
        self.count = 0

    @classmethod
    def from_text(cls, *texts: str) -> Blocker:
        b = cls()
        for text in texts:
            b.add_lines(text.splitlines())
        return b

    def add_lines(self, lines: Iterable[str]) -> None:
        for line in lines:
            rule = parse(line)
            if rule is not None:
                self.add(rule)

    def add(self, rule: Rule) -> None:
        hosts, tokens, generic = (
            (self.ex_hosts, self.ex_tokens, self.ex_generic)
            if rule.exception
            else (self.hosts, self.tokens, self.generic)
        )
        self.count += 1
        if rule.host_anchor:
            hosts.setdefault(rule.host_anchor, []).append(rule)
            return
        token = _best_token(rule.pattern)
        if token:
            tokens.setdefault(token, []).append(rule)
        else:
            generic.append(rule)

    @staticmethod
    def _candidates(url: str, req_host: str, hosts: dict, tokens: dict, generic: list) -> Iterable[Rule]:
        labels = req_host.split(".")
        for i in range(len(labels)):
            yield from hosts.get(".".join(labels[i:]), ())
        for t in set(_TOKEN.findall(url)):
            yield from tokens.get(t, ())
        yield from generic

    def page_allowed(self, page_url: str) -> bool:
        """True when an @@...$document rule allow-lists the whole page."""
        page_url = page_url.lower()
        host = _host(page_url)
        for rule in self._candidates(page_url, host, self.ex_hosts, self.ex_tokens, self.ex_generic):
            if "document" in rule.types and rule.applies(page_url, host, host, "document"):
                return True
        return False

    def match(self, url: str, page_url: str = "", rtype: str = "other") -> Rule | None:
        """The rule that blocks ``url`` (requested by a page at ``page_url``), or None."""
        url_l = url.lower()
        if not url_l.startswith(("http://", "https://", "ws://", "wss://")):
            return None
        req_host = _host(url_l)
        page_host = _host(page_url.lower()) if page_url else ""
        for rule in self._candidates(url_l, req_host, self.hosts, self.tokens, self.generic):
            if rule.applies(url_l, page_host, req_host, rtype):
                for ex in self._candidates(url_l, req_host, self.ex_hosts, self.ex_tokens, self.ex_generic):
                    if "document" not in ex.types and ex.applies(url_l, page_host, req_host, rtype):
                        return None
                return rule
        return None
