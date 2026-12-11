"""verify_write: a success response is not proof. Read the write back and compare it.

One file, standard library only. Copy it into your project.

    reply = api.post_comment(body=text, parent=parent_id, timeout=30)
    item_id = reply["id"]                             # no id back? the write is unknown: do not resend
    result = verify_write(
        sent={"body": text, "parent": parent_id},
        fetch=lambda: api.get_comment(item_id),       # None if not found. Raise if the read fails.
        lag=LISTING_LAG_SECONDS,                       # measure it. None if you do not know
        written_id=item_id,
    )

result.status is one of:
    "confirmed"  the stored item matches every field you sent, with the same types.
    "mismatch"   it is stored, but a field differs (cut short, wrong parent, changed). See result.diffs.
    "missing"    it is not there after the lag. Do NOT resend on this alone: a resend can duplicate.
    "unknown"    the read or the comparison failed, or the lag is unknown. Nobody can say yet.
Report "done" only on "confirmed".
"""
from __future__ import annotations

import inspect
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, Optional, Tuple

__all__ = ["verify_write", "Result"]

_ABSENT = object()


class _AsyncFetch(Exception):
    pass


@dataclass
class Result:
    status: str  # "confirmed", "mismatch", "missing" or "unknown"
    stored: Any = None  # what fetch() returned, when it returned something
    diffs: Dict[str, Tuple[Any, Any]] = field(default_factory=dict)  # field: (sent, stored)
    reason: str = ""


def _get(obj: Any, path: str) -> Any:
    """A field by name, or by a dotted path ("parent.id", "tags.0"), from mappings, lists or objects.
    An exact key with a dot in it wins over the path."""
    if isinstance(obj, Mapping) and path in obj:
        return obj[path]
    for part in path.split("."):
        if isinstance(obj, Mapping):
            obj = obj[part] if part in obj else _ABSENT
        elif isinstance(obj, Sequence) and not isinstance(obj, (str, bytes)) and part.isdigit():
            i = int(part)
            obj = obj[i] if i < len(obj) else _ABSENT
        elif isinstance(obj, (str, bytes, int, float, bool)) or obj is None:
            return _ABSENT
        else:
            obj = getattr(obj, part, _ABSENT)
            if callable(obj):
                return _ABSENT  # a method, not a stored field
        if obj is _ABSENT:
            return _ABSENT
    return obj


def _same(a: Any, b: Any) -> bool:
    """Strict equality: the same type and the same value. True is not 1, 1 is not 1.0, 7 is not "7".
    Mappings compare by keys; lists and tuples compare in order. NaN equals NaN."""
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        return a.keys() == b.keys() and all(_same(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return type(a) is type(b) and len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    if type(a) is not type(b):
        return False
    if isinstance(a, float) and math.isnan(a) and math.isnan(b):
        return True
    return bool(a == b)


def _not_found(x: Any) -> bool:
    return x is None or x is False or (isinstance(x, (Mapping, list, tuple)) and len(x) == 0)


def _why(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:200]}"


def verify_write(
    sent: Dict[str, Any],
    fetch: Callable[[], Any],
    *,
    lag: Optional[float],
    written_id: Any = None,
    id_field: str = "id",
    ignore: Iterable[str] = (),
    normalize: Optional[Callable[[str, Any], Any]] = None,
    margin: float = 1.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Result:
    """Compare the stored item, field by field, with what was sent.

    sent:  the fields you wrote, by the name the stored item uses. Dotted paths reach nested
           fields ("parent.id", "tags.0"). Leave out fields the destination fills in itself.
    fetch: reads THIS item, by the id the write returned. Returns it, or None if not found.
           Raise if the read itself fails: a failed read is not "missing".
    lag:   longest time the destination takes to show a write. None if you do not know.
           After a miss, this waits lag + margin seconds and reads once more.
    written_id: the id the write returned. If given, the stored item's `id_field` must equal it
           (compared as text), so an older item with the same content is not confirmed.
    ignore: field names in `sent` not to compare.
    normalize: optional fn(field, value) applied to both sides before comparing, for a
           documented change such as trimmed whitespace, or an id stored as text. It sees only
           present values. Anything it hides, you will not see.

    Comparison is strict: types must match (True is not 1, 7 is not "7"). Lists compare in order.
    """
    if isinstance(ignore, str):
        ignore = [ignore]
    skip = set(ignore)
    if not sent:
        raise ValueError("sent is empty: there is nothing to compare, so nothing can be confirmed")
    if skip - set(sent):
        raise ValueError(f"ignore names fields that are not in sent: {sorted(skip - set(sent))}")
    if skip >= set(sent):
        raise ValueError("every sent field is ignored: there is nothing to compare")

    def look() -> Any:
        found = fetch()
        if inspect.isawaitable(found):
            close = getattr(found, "close", None)
            if close:
                close()
            raise _AsyncFetch
        return found

    try:
        stored = look()
        if _not_found(stored) and lag is not None:
            sleep(lag + margin)  # a miss before the lag has passed proves nothing
            stored = look()
    except _AsyncFetch:
        raise TypeError("fetch must not be async: pass a plain function") from None
    except Exception as exc:
        return Result("unknown", reason=f"read-back failed: {_why(exc)}")

    if _not_found(stored):
        if lag is None:
            return Result("unknown", reason="not found, and the publication lag is unknown")
        return Result("missing", reason="not found after the lag. Do not resend on this alone")

    try:
        if written_id is not None:
            got_id = _get(stored, id_field)
            if got_id is _ABSENT or str(got_id) != str(written_id):
                shown = "<field not in stored item>" if got_id is _ABSENT else got_id
                return Result("mismatch", stored=stored, diffs={id_field: (written_id, shown)},
                              reason="the stored item is not the one this write created")
        diffs: Dict[str, Tuple[Any, Any]] = {}
        for name, want in sent.items():
            if name in skip:
                continue
            got = _get(stored, name)
            if got is _ABSENT:
                diffs[name] = (want, "<field not in stored item>")
                continue
            a, b = (normalize(name, want), normalize(name, got)) if normalize else (want, got)
            if not _same(a, b):
                diffs[name] = (want, got)
    except Exception as exc:
        return Result("unknown", stored=stored, reason=f"comparison failed: {_why(exc)}")

    if diffs:
        return Result("mismatch", stored=stored, diffs=diffs, reason=f"{len(diffs)} field(s) differ: {', '.join(diffs)}")
    return Result("confirmed", stored=stored)
