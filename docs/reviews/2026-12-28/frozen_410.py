"""A frozen clock for real adapters' plans (review of PR 410)."""

import datetime as dtm
import sys

Real = dtm.datetime


class _M(type(Real)):
    def __instancecheck__(cls, o):
        return isinstance(o, Real)


class Frozen(Real, metaclass=_M):
    at = Real(2026, 12, 28, 12, tzinfo=dtm.UTC)

    @classmethod
    def now(cls, tz=None):
        return cls.at.astimezone(tz) if tz else cls.at.replace(tzinfo=None)


def install(monkeypatch=None):
    for n, m in list(sys.modules.items()):
        if n.startswith("equity") and getattr(m, "datetime", None) is Real:
            put = monkeypatch.setattr if monkeypatch else setattr
            put(m, "datetime", Frozen)
