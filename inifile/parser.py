"""Core parser: tokenising, typed values, interpolation, validation, writing."""
import os
import re
import io


class ConfigError(Exception):
    """Base class for configuration errors."""


class ParseError(ConfigError):
    """Raised when the source text is malformed."""


class ValidationError(ConfigError):
    """Raised when a value fails its registered validator."""


_TRUE = {"true", "yes", "on", "1"}
_FALSE = {"false", "no", "off", "0"}
_SECTION_RE = re.compile(r"^\[([^\[\]]+)\]\s*(?:#.*)?$")
_COMMENT_RE = re.compile(r"^\s*[;#]")
_KEY_RE = re.compile(r"^([^=:]+?)\s*[=:]\s*(.*)$")
_INTERP_RE = re.compile(r"%\(([^)]+)\)s")
_ENV_RE = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_DOTTED_RE = re.compile(r"([^.]+(?:\.[^.]+)*)")


def _coerce(raw):
    """Infer a Python type from a raw string value."""
    s = raw.strip()
    low = s.lower()
    if low in _TRUE:
        return True
    if low in _FALSE:
        return False
    if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"'":
        return s[1:-1]
    if re.fullmatch(r"[+-]?\d+", s):
        return int(s)
    if re.fullmatch(r"[+-]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?", s):
        return float(s)
    if s == "":
        return ""
    return s


class Section:
    """A mapping of keys to values within a :class:`Config`."""

    def __init__(self, name, data=None):
        self.name = name
        self._data = dict(data or {})

    def __getitem__(self, key):
        return self._data[key]

    def __setitem__(self, key, value):
        self._data[key] = value

    def __contains__(self, key):
        return key in self._data

    def get(self, key, default=None):
        return self._data.get(key, default)

    def keys(self):
        return self._data.keys()

    def items(self):
        return self._data.items()

    def as_dict(self):
        return dict(self._data)

    def __repr__(self):
        return f"Section({self.name!r}, {len(self._data)} keys)"


class Config:
    """A configuration with DEFAULT + named sections."""

    def __init__(self):
        self.DEFAULT = Section("DEFAULT")
        self.sections = {}
        self._validators = {}      # (section, key) -> callable or regex pattern
        self._comments = {}        # (section, key) -> comment string
        self._section_comments = {}

    # ---- construction ---------------------------------------------------
    @classmethod
    def loads(cls, text):
        cfg = cls()
        current = cfg.DEFAULT
        for lineno, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped or _COMMENT_RE.match(stripped):
                continue
            m = _SECTION_RE.match(stripped)
            if m:
                name = m.group(1).strip()
                if not name:
                    raise ParseError(f"line {lineno}: empty section name")
                if name == "DEFAULT":
                    current = cfg.DEFAULT
                else:
                    current = cfg.sections.setdefault(name, Section(name))
                continue
            m = _KEY_RE.match(line)
            if not m:
                raise ParseError(f"line {lineno}: invalid line {line!r}")
            key = m.group(1).strip()
            if not key:
                raise ParseError(f"line {lineno}: empty key")
            if "." in key:
                # dotted key -> nested section, e.g. db.host -> [db] host
                parts = key.split(".")
                sect_name = parts[0]
                sect = cfg.sections.setdefault(sect_name, Section(sect_name))
                sect[".".join(parts[1:])] = _coerce(m.group(2))
            else:
                current[key] = _coerce(m.group(2))
        return cfg

    @classmethod
    def load(cls, path, encoding="utf-8"):
        with open(path, "r", encoding=encoding) as f:
            return cls.loads(f.read())

    @classmethod
    def from_dict(cls, data):
        cfg = cls()
        for sect, values in data.items():
            target = cfg.DEFAULT if sect == "DEFAULT" else cfg.sections.setdefault(sect, Section(sect))
            for k, v in values.items():
                if isinstance(v, dict):
                    for sub, subv in v.items():
                        target[f"{k}.{sub}"] = subv
                else:
                    target[k] = v
        return cfg

    # ---- interpolation --------------------------------------------------
    def _expand_env(self, value):
        def sub(m):
            name = m.group(1)
            return os.environ.get(name, "")
        return _ENV_RE.sub(sub, str(value))

    def _interpolate(self, value, section, depth=0, self_key=None):
        # Non-string values (int/float/bool/list) pass through untouched —
        # coercion already happened at parse time.
        if not isinstance(value, str):
            return value
        if depth > 10:
            raise ConfigError("interpolation too deep (circular reference?)")
        s = self._expand_env(value)

        def sub(m):
            key = m.group(1)
            # A key referencing itself (e.g. [server] port = %(port)s) is
            # always resolved from DEFAULT, never from the section itself.
            if section is not None and section.name in self.sections and key != self_key:
                local = self.sections[section.name]
                if key in local:
                    return str(self._interpolate(local[key], section, depth + 1, key))
            if key in self.DEFAULT:
                return str(self._interpolate(self.DEFAULT[key], None, depth + 1, key))
            return m.group(0)

        return _INTERP_RE.sub(sub, s)

    # ---- getters --------------------------------------------------------
    def _section(self, name):
        if name in ("DEFAULT", None, ""):
            return self.DEFAULT
        if name not in self.sections:
            raise KeyError(f"no such section: {name}")
        return self.sections[name]

    def get(self, section, key, default=None, raw=False):
        try:
            sect = self._section(section)
        except KeyError:
            return default
        if key not in sect and key not in self.DEFAULT:
            return default
        value = sect[key] if key in sect else self.DEFAULT[key]
        if raw:
            return value
        # If the ORIGINAL value was a single %(...)s placeholder, the result
        # should keep the referenced value's type (e.g. port stays an int).
        single_interp = isinstance(value, str) and bool(_INTERP_RE.fullmatch(value.strip()))
        result = self._interpolate(value, sect if key in sect else None, self_key=key)
        if single_interp:
            return _coerce(result)
        return result

    def get_int(self, section, key, default=None):
        v = self.get(section, key)
        if v is None:
            return default
        return int(v)

    def get_float(self, section, key, default=None):
        v = self.get(section, key)
        if v is None:
            return default
        return float(v)

    def get_bool(self, section, key, default=None):
        v = self.get(section, key)
        if v is None:
            return default
        if isinstance(v, bool):
            return v
        low = str(v).strip().lower()
        if low in _TRUE:
            return True
        if low in _FALSE:
            return False
        raise ValueError(f"not a boolean: {v!r}")

    def get_list(self, section, key, default=None, sep=","):
        v = self.get(section, key)
        if v is None:
            return default if default is not None else []
        if isinstance(v, list):
            return v
        return [x.strip() for x in str(v).split(sep) if x.strip()]

    # ---- setters --------------------------------------------------------
    def set(self, section, key, value):
        sect = self._section(section) if section in ("DEFAULT", None, "") or section in self.sections \
            else self.sections.setdefault(section, Section(section))
        sect[key] = value
        keyt = (section or "DEFAULT", key)
        if keyt in self._validators:
            self.validate(section, key)
        return self

    def add_section(self, name):
        if name == "DEFAULT":
            return self.DEFAULT
        return self.sections.setdefault(name, Section(name))

    # ---- validation -----------------------------------------------------
    def validate(self, section, key, rule=None):
        """Register a validator (regex string or callable) and validate now."""
        keyt = (section or "DEFAULT", key)
        if rule is not None:
            self._validators[keyt] = rule
        rule = self._validators.get(keyt)
        if rule is None:
            return True
        value = self.get(section, key, raw=True)
        ok = bool(re.fullmatch(rule, str(value))) if isinstance(rule, str) else bool(rule(value))
        if not ok:
            raise ValidationError(f"{section}.{key}={value!r} failed validation")
        return True

    def validate_all(self):
        for section, key in self._validators:
            self.validate(section, key)
        return True

    # ---- output ---------------------------------------------------------
    def dumps(self):
        out = []

        def emit(section, data):
            if section != "DEFAULT":
                out.append(f"[{section}]")
            for k, v in data.items():
                if isinstance(v, bool):
                    rendered = "true" if v else "false"
                elif isinstance(v, (list, tuple)):
                    rendered = ", ".join(str(x) for x in v)
                else:
                    rendered = str(v)
                out.append(f"{k} = {rendered}")
            if out and out[-1] != "":
                out.append("")

        emit("DEFAULT", self.DEFAULT._data)
        for name, sect in self.sections.items():
            emit(name, sect._data)
        return "\n".join(out).rstrip() + "\n"

    def save(self, path, encoding="utf-8"):
        with open(path, "w", encoding=encoding) as f:
            f.write(self.dumps())

    def as_dict(self):
        return {"DEFAULT": self.DEFAULT.as_dict(),
                **{n: s.as_dict() for n, s in self.sections.items()}}

    # ---- dunders --------------------------------------------------------
    def __contains__(self, section):
        return section == "DEFAULT" or section in self.sections

    def __repr__(self):
        return f"Config({len(self.sections)} sections)"
