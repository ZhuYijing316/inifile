import os, sys, unittest, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from inifile import Config, ParseError, ValidationError


SAMPLE = """
# a comment
title = My App
port = 8080
debug = true
ratio = 0.75
names = a, b, c
quoted = "hello world"
env_path = ${INIFILE_TEST_DIR}/data

[server]
host = localhost
port = %(port)s
url = http://%(host)s:%(port)s

[db]
host = db.local
db.port = 5432
timeout = 30
password = %(secret)s
"""


class LoadTests(unittest.TestCase):
    def test_types(self):
        c = Config.loads(SAMPLE)
        self.assertEqual(c.get("DEFAULT", "title"), "My App")
        self.assertEqual(c.get("DEFAULT", "port"), 8080)
        self.assertIs(c.get("DEFAULT", "debug"), True)
        self.assertAlmostEqual(c.get("DEFAULT", "ratio"), 0.75)
        self.assertEqual(c.get("DEFAULT", "names"), "a, b, c")
        self.assertEqual(c.get("DEFAULT", "quoted"), "hello world")

    def test_sections(self):
        c = Config.loads(SAMPLE)
        self.assertIn("server", c)
        self.assertIn("db", c)
        self.assertEqual(c.get("server", "host"), "localhost")

    def test_interpolation(self):
        c = Config.loads(SAMPLE)
        self.assertEqual(c.get("server", "port"), 8080)
        self.assertEqual(c.get("server", "url"), "http://localhost:8080")

    def test_missing_interp_left_intact(self):
        c = Config.loads("[s]\nx = %(nope)s\n")
        self.assertEqual(c.get("s", "x"), "%(nope)s")

    def test_env_expansion(self):
        os.environ["INIFILE_TEST_DIR"] = "/tmp/work"
        c = Config.loads(SAMPLE)
        try:
            self.assertEqual(c.get("DEFAULT", "env_path"), "/tmp/work/data")
        finally:
            del os.environ["INIFILE_TEST_DIR"]

    def test_dotted_keys(self):
        c = Config.loads(SAMPLE)
        self.assertEqual(c.get("db", "port"), 5432)
        self.assertEqual(c.get("db", "db", raw=True), None)  # key is 'port', not 'db.port' in section db

    def test_invalid_line(self):
        with self.assertRaises(ParseError):
            Config.loads("[s]\nthis line has no separator at all\n")

    def test_empty_section_name(self):
        with self.assertRaises(ParseError):
            Config.loads("[]\n")


class GetterTests(unittest.TestCase):
    def setUp(self):
        self.c = Config.loads(SAMPLE)

    def test_typed_getters(self):
        self.assertEqual(self.c.get_int("DEFAULT", "port"), 8080)
        self.assertAlmostEqual(self.c.get_float("DEFAULT", "ratio"), 0.75)
        self.assertTrue(self.c.get_bool("DEFAULT", "debug"))
        self.assertEqual(self.c.get_list("DEFAULT", "names"), ["a", "b", "c"])

    def test_defaults(self):
        self.assertEqual(self.c.get("s", "missing", 42), 42)
        self.assertEqual(self.c.get_int("s", "missing", 7), 7)
        self.assertEqual(self.c.get_list("s", "missing", [1]), [1])

    def test_invalid_bool(self):
        c = Config.loads("[s]\nx = maybe\n")
        with self.assertRaises(ValueError):
            c.get_bool("s", "x")

    def test_raw_value(self):
        self.assertEqual(self.c.get("server", "url", raw=True), "http://%(host)s:%(port)s")


class MutationTests(unittest.TestCase):
    def test_set_and_save(self):
        c = Config.loads("[s]\nname = old\n")
        c.set("s", "name", "new")
        c.set("s", "count", 5)
        self.assertEqual(c.get("s", "name"), "new")
        self.assertEqual(c.get("s", "count"), 5)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "out.ini")
            c.save(p)
            c2 = Config.load(p)
            self.assertEqual(c2.get("s", "name"), "new")

    def test_set_creates_section(self):
        c = Config()
        c.set("newsec", "k", "v")
        self.assertIn("newsec", c)


class ValidationTests(unittest.TestCase):
    def test_regex_validator(self):
        c = Config.loads("[s]\nport = 8080\n")
        c.validate("s", "port", r"\d+")
        self.assertTrue(c.validate_all())

    def test_regex_validator_fail(self):
        c = Config.loads("[s]\nport = abc\n")
        with self.assertRaises(ValidationError):
            c.validate("s", "port", r"\d+")

    def test_callable_validator(self):
        c = Config.loads("[s]\nn = 5\n")
        c.validate("s", "n", lambda v: int(v) > 0)
        self.assertTrue(c.validate("s", "n"))


class RoundTripTests(unittest.TestCase):
    def test_from_dict_and_as_dict(self):
        c = Config.from_dict({"DEFAULT": {"a": 1}, "server": {"host": "x", "opts": {"tls": True}}})
        self.assertEqual(c.get("server", "opts.tls"), True)
        self.assertIn("server", c.as_dict())

    def test_dumps_loads(self):
        c = Config.loads("[a]\nx = 1\n[b]\ny = yes\n")
        c2 = Config.loads(c.dumps())
        self.assertEqual(c2.get("a", "x"), 1)
        self.assertEqual(c2.get("b", "y"), True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
