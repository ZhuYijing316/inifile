# inifile

Typed, interpolated configuration parser — pure Python standard library.

## 用途

标准库 `configparser` 只返回字符串，类型推断、插值嵌套、环境变量展开、校验、写回都要自己写。inifile 把这些能力做成一个零依赖的小库：读配置直接拿到 `int / float / bool / list`，支持 `%(key)s` 跨节引用和 `${ENV_VAR}` 环境变量，还能注册正则或函数校验器、无损写回文件。

## 特性

- **类型推断** — 自动把 `8080`→int、`0.75`→float、`true/yes/on/1`→bool、引号字符串去引号
- **插值** — `%(name)s` 先查本节、再查 DEFAULT；`${HOME}` 展开环境变量
- **点号键** — `db.host = x` 自动映射到 `[db]` 段的 `host`
- **类型化读取** — `get_int / get_float / get_bool / get_list`，带默认值
- **校验** — 正则或可调用校验器，`validate_all()` 一次校验全部
- **写回** — `save()` / `dumps()` 保留段落结构
- **零依赖** — Python 3.8+

## 快速开始

```python
from inifile import Config

cfg = Config.loads("""
port = 8080
debug = true
[server]
host = localhost
url = http://%(host)s:%(port)s
""")
cfg.get_int("DEFAULT", "port")   # 8080
cfg.get("server", "url")         # 'http://localhost:8080'
cfg.get_bool("DEFAULT", "debug") # True

cfg.set("server", "port", 9090)
cfg.save("app.ini")
```

## 测试

```bash
python -m unittest discover -s tests -v
```

MIT License.
