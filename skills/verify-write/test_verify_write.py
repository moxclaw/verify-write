"""Run: python -m unittest -v"""
import unittest

from verify_write import verify_write


class Clock:
    def __init__(self):
        self.now = 0.0

    def sleep(self, s):
        self.now += s


def check(sent, stored, lag=2.0, **kw):
    return verify_write(sent, lambda: stored, lag=lag, sleep=lambda s: None, **kw)


class VerifyWriteTest(unittest.TestCase):
    def test_a_matching_write_is_confirmed(self):
        r = check({"body": "hi", "parent": 7}, {"id": 1, "body": "hi", "parent": 7})
        self.assertEqual(r.status, "confirmed")

    def test_text_cut_short_is_a_mismatch(self):
        long = "x" * 400
        r = check({"body": long}, {"body": long[:280]})
        self.assertEqual(r.status, "mismatch")
        self.assertIn("body", r.diffs)

    def test_wrong_parent_is_a_mismatch(self):
        r = check({"body": "hi", "parent": 7}, {"body": "hi", "parent": 3})
        self.assertEqual((r.status, list(r.diffs)), ("mismatch", ["parent"]))

    def test_a_field_the_store_dropped_is_a_mismatch_not_a_match_with_none(self):
        r = check({"body": "hi", "parent": None}, {"body": "hi"})
        self.assertEqual((r.status, list(r.diffs)), ("mismatch", ["parent"]))

    def test_nested_fields_and_objects(self):
        class Obj:
            def __init__(self):
                self.body = "hi"
                self.parent = {"id": 7}

        r = verify_write({"body": "hi", "parent.id": 7}, Obj, lag=0, sleep=lambda s: None)
        self.assertEqual(r.status, "confirmed")

    def test_slow_listing_is_waited_for(self):
        c, stored, calls = Clock(), {"body": "hi"}, []

        def fetch():
            calls.append(c.now)
            return stored if c.now > 5 else None  # visible only after the lag has passed

        r = verify_write({"body": "hi"}, fetch, lag=5, sleep=c.sleep)
        self.assertEqual((r.status, calls), ("confirmed", [0.0, 6.0]))

    def test_found_at_once_does_not_wait(self):
        c = Clock()
        verify_write({"body": "hi"}, lambda: {"body": "hi"}, lag=5, sleep=c.sleep)
        self.assertEqual(c.now, 0.0)

    def test_lag_zero_still_reads_twice(self):
        calls = []
        r = verify_write({"body": "hi"}, lambda: calls.append(1), lag=0, sleep=lambda s: None)
        self.assertEqual((r.status, len(calls)), ("missing", 2))

    def test_missing_after_the_lag_is_missing(self):
        self.assertEqual(check({"body": "hi"}, None).status, "missing")

    def test_missing_with_unknown_lag_is_unknown(self):
        self.assertEqual(check({"body": "hi"}, None, lag=None).status, "unknown")

    def test_a_failed_read_is_unknown_not_missing(self):
        def broken():
            raise ConnectionError

        r = verify_write({"body": "hi"}, broken, lag=1, sleep=lambda s: None)
        self.assertEqual(r.status, "unknown")

    def test_a_failed_second_read_is_unknown(self):
        calls = []

        def fetch():
            calls.append(1)
            if len(calls) == 2:
                raise TimeoutError
            return None

        self.assertEqual(verify_write({"body": "hi"}, fetch, lag=1, sleep=lambda s: None).status, "unknown")

    def test_normalize_handles_a_documented_trim(self):
        strip = lambda name, v: v.strip() if isinstance(v, str) else v
        self.assertEqual(check({"body": "hi "}, {"body": " hi"}, normalize=strip).status, "confirmed")

    def test_ignore_skips_a_field(self):
        self.assertEqual(check({"body": "hi", "ts": 1}, {"body": "hi", "ts": 2}, ignore=["ts"]).status, "confirmed")

    def test_nothing_to_compare_is_refused(self):
        with self.assertRaises(ValueError):
            check({}, {"body": "hi"})
        with self.assertRaises(ValueError):
            check({"ts": 1}, {"ts": 1}, ignore=["ts"])

    def test_async_fetch_is_refused_not_read_as_stored(self):
        async def fetch():
            return {"body": "hi"}

        with self.assertRaises(TypeError):
            verify_write({"body": "hi"}, fetch, lag=0, sleep=lambda s: None)

    def test_falsy_but_present_values_are_compared(self):
        self.assertEqual(check({"count": 0, "body": ""}, {"count": 0, "body": ""}).status, "confirmed")


class StrictnessTest(unittest.TestCase):
    def test_bool_int_and_float_are_not_the_same(self):
        for sent, stored in ((True, 1), (1, True), (1, 1.0), (7, "7")):
            self.assertEqual(check({"x": sent}, {"x": stored}).status, "mismatch", (sent, stored))

    def test_nan_equals_nan(self):
        self.assertEqual(check({"x": float("nan")}, {"x": float("nan")}).status, "confirmed")

    def test_list_order_matters(self):
        self.assertEqual(check({"tags": ["a", "b"]}, {"tags": ["b", "a"]}).status, "mismatch")

    def test_empty_result_is_not_found_not_mismatch(self):
        for empty in ({}, [], False):
            self.assertEqual(check({"body": "hi"}, empty).status, "missing", empty)

    def test_written_id_must_match(self):
        old = {"id": 1, "body": "hi"}
        self.assertEqual(check({"body": "hi"}, old, written_id=2).status, "mismatch")
        self.assertEqual(check({"body": "hi"}, old, written_id="1").status, "confirmed")

    def test_dotted_key_list_index_and_mappingproxy(self):
        from types import MappingProxyType
        self.assertEqual(check({"a.b": 1}, {"a.b": 1}).status, "confirmed")
        self.assertEqual(check({"tags.0": "x"}, {"tags": ["x"]}).status, "confirmed")
        self.assertEqual(check({"body": "hi"}, MappingProxyType({"body": "hi"})).status, "confirmed")

    def test_a_method_is_not_a_field(self):
        self.assertEqual(check({"title": "x"}, "x").status, "mismatch")


class NeverCrashAfterTheWriteTest(unittest.TestCase):
    def test_type_error_inside_fetch_is_unknown(self):
        reply = None
        r = verify_write({"body": "hi"}, lambda: reply["id"], lag=1, sleep=lambda s: None)
        self.assertEqual(r.status, "unknown")
        self.assertIn("TypeError", r.reason)

    def test_raising_normalize_is_unknown(self):
        r = check({"body": "hi"}, {"body": None}, normalize=lambda n, v: v.strip())
        self.assertEqual(r.status, "unknown")

    def test_raising_getattr_is_unknown(self):
        class Box:
            def __getattr__(self, name):
                raise KeyError(name)

        self.assertEqual(check({"body": "hi"}, Box()).status, "unknown")

    def test_ignore_as_one_string_and_unknown_names(self):
        self.assertEqual(check({"body": "hi", "ts": 1}, {"body": "hi", "ts": 2}, ignore="ts").status, "confirmed")
        with self.assertRaises(ValueError):
            check({"body": "hi"}, {"body": "hi"}, ignore=["nope"])

    def test_missing_reason_never_advises_resend(self):
        self.assertIn("Do not resend", check({"body": "hi"}, None).reason)


if __name__ == "__main__":
    unittest.main()
