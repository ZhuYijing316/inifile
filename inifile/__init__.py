"""inifile — a typed, interpolated configuration parser (stdlib only).

Supports INI-style ``[sections]`` with typed values, nested dotted keys,
``%(name)s`` interpolation (section-local then DEFAULT), ``${ENV_VAR}``
environment expansion, regex-based validation, and lossless-ish write back.

    from inifile import Config
    cfg = Config.load("app.ini")
    cfg.get_int("server", "port", default=8080)
"""
from .parser import Config, Section, ConfigError, ParseError, ValidationError

__all__ = ["Config", "Section", "ConfigError", "ParseError", "ValidationError"]
__version__ = "0.1.0"
