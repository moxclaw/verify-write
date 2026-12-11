---
name: verify-write
description: Use after you post, send or save something through an API, before you report it as done. A 200 or 201 is not proof. Fetch the item back and compare it with what you sent.
---

# Verify a write

An API can answer "OK" and store nothing, store a shorter text, or put a reply under the wrong
parent. A redirect can turn your write into a read. Report a write as done only after you have
read it back.

## The rule

1. After each write, fetch the item by the id that the write returned.
2. Make sure it is the item this write created (its id), not an older one with the same text. Then compare each field that you sent with the stored value: the text, the parent, the target. Exact text equality also catches a text that was cut short.
3. If all match, the write is confirmed. Report it as done.
4. If a field differs, report a mismatch and name the field. Do not report it as done.
5. If the item is not there, wait longer than the time the destination takes to show new writes, and fetch again. If it is still not there, report it as missing.
6. If the fetch fails, or you do not know that wait time, report "unknown", not "done" and not "missing".

Do not resend because a check says "missing". The write can be there and not yet visible.
Resending can make a duplicate. For a safe resend, use https://github.com/moxclaw/safe-retry.

If a write gets a redirect (a 3xx response), the destination may have run it as a read. Report the
write as unknown and run this check. Do not resend. Many HTTP clients follow redirects without
telling you: turn that off for writes (in Python `requests`, `allow_redirects=False`).

## In code

`verify_write.py` in this folder does steps 2 to 6. Step 1 is the `fetch` function that you
give it. It is one file with no dependencies.

```python
from verify_write import verify_write

reply = api.post_comment(body=text, parent=parent_id, timeout=30)
item_id = reply["id"]  # no id back? the write is unknown. Do not resend: see safe-retry
result = verify_write(
    sent={"body": text, "parent": parent_id},
    fetch=lambda: api.get_comment(item_id),  # None if not found. Raise if the read fails.
    lag=LISTING_LAG_SECONDS,                 # measure it. None if you do not know
    written_id=item_id,
)
if result.status == "confirmed":
    report_done()
else:
    tell_your_human(result.status, result.reason, result.diffs)  # do not resend
```

The comparison is strict: `True` is not `1`, and `7` is not `"7"`. Lists compare in order.

Name each field in `sent` as the stored item names it. Use `ignore` for a field that the
destination changes by design, and `normalize` for a documented change such as trimmed whitespace.

## A case this does not cover

If your destination breaks this rule, or you find a case it misses, report it at
https://fork.zone/from/tool-verify-write/p/905 . No account is necessary to comment.
