# cython: language_level=3
# cython: infer_types=True
# cython: cdivision=True
"""Bounded pure-Python Lua/Luau AST interpreter for static VM bootstrap recovery.

Supports executing Lua/Luau obfuscated loader/bootstrap code safely in memory
with a strict step budget, metatable dispatch, `bit32`, `math`, `string`, `table`,
`pcall`/`xpcall`, closures, varargs, and an optional stop hook that aborts execution
the moment the VM dispatch entry is reached.
"""

from __future__ import annotations

import math
import re
import struct
from typing import Any, Callable

from core.ast.nodes import (
    AssignStmt,
    BinaryExpr,
    Block,
    BooleanLiteral,
    BreakStmt,
    CallExpr,
    CallStmt,
    Chunk,
    CompoundAssignStmt,
    ContinueStmt,
    DoStmt,
    EmptyStmt,
    Expr,
    FunctionBody,
    FunctionDeclStmt,
    FunctionExpr,
    GenericForStmt,
    IdentifierExpr,
    IfExpr,
    IfStmt,
    IndexExpr,
    InterpStringExpr,
    LocalStmt,
    MemberExpr,
    MethodCallExpr,
    NilLiteral,
    NumberLiteral,
    NumericForStmt,
    ParenExpr,
    RepeatStmt,
    ReturnStmt,
    Statement,
    StringLiteral,
    TableConstructorExpr,
    TypeCastExpr,
    UnaryExpr,
    VarargExpr,
    WhileStmt,
)


_MISSING = object()


class LuaError(Exception):
    """Lua runtime error thrown via `error(...)` or budget exhaustion."""

    def __init__(self, value: Any = "lua error") -> None:
        super().__init__(str(value))
        self.value = value


class MiniLuaStop(Exception):
    """Sentinel raised by a user stop hook once target VM state is reached."""


class _BreakSignal(Exception):
    pass


class _ContinueSignal(Exception):
    pass


class _ReturnSignal(Exception):
    def __init__(self, vals: list[Any]) -> None:
        self.vals = vals


class _MultiRet:
    """Wrapper holding explicit multiple Lua return values."""

    __slots__ = ("vals",)

    def __init__(self, vals: list[Any]) -> None:
        self.vals = vals


def _single(v: Any) -> Any:
    if type(v) is _MultiRet:
        return v.vals[0] if v.vals else None
    return v


def _expand(v: Any) -> list[Any]:
    if type(v) is _MultiRet:
        return list(v.vals)
    return [v]


def _is_truthy(v: Any) -> bool:
    return v is not None and v is not False


def _to_int32(x: Any) -> int:
    return int(x) & 0xFFFFFFFF


def _to_num(x: Any) -> int | float | None:
    if type(x) is bool or x is None:
        return None
    if type(x) is int or type(x) is float:
        return x
    if type(x) is str:
        s = x.strip()
        try:
            if s.lower().startswith(("0x", "-0x", "+0x")):
                return int(s, 16)
            return int(s) if "." not in s and "e" not in s.lower() else float(s)
        except ValueError:
            return None
    return None


class LuaBuffer:
    """Luau mutable byte buffer supporting little-endian binary reads/writes."""

    __slots__ = ("data",)

    def __init__(self, size_or_bytes: int | bytearray = 0) -> None:
        if isinstance(size_or_bytes, bytearray):
            self.data = size_or_bytes
        else:
            sz = int(size_or_bytes)
            if sz < 0:
                raise LuaError("buffer size must be non-negative")
            self.data = bytearray(sz)


def _lua_type(v: Any) -> str:
    if v is None:
        return "nil"
    if type(v) is bool:
        return "boolean"
    if type(v) is int or type(v) is float:
        return "number"
    if type(v) is str or type(v) is bytes:
        return "string"
    if type(v) is LuaTable:
        return "table"
    if type(v) is LuaBuffer:
        return "buffer"
    if type(v) is LuaClosure or callable(v):
        return "function"
    return "userdata"


class LuaTable:
    """Hybrid Lua array + hash table with optional metatable and freeze support."""

    __slots__ = ("arr", "map", "metatable", "frozen")

    def __init__(self) -> None:
        self.arr: list[Any] = []
        self.map: dict[Any, Any] = {}
        self.metatable: LuaTable | None = None
        self.frozen: bool = False

    def rawget(self, key: Any) -> Any:
        t = type(key)
        if t is int:
            if 1 <= key <= len(self.arr):
                return self.arr[key - 1]
            return self.map.get(key)
        if t is float and key.is_integer():
            key = int(key)
            if 1 <= key <= len(self.arr):
                return self.arr[key - 1]
        return self.map.get(key)

    def rawset(self, key: Any, val: Any) -> None:
        if self.frozen:
            raise LuaError("attempt to modify a readonly table")
        if key is None:
            raise LuaError("table index is nil")
        if type(key) is float:
            if math.isnan(key):
                raise LuaError("table index is NaN")
            if key.is_integer():
                key = int(key)
        if type(key) is int and 1 <= key <= len(self.arr) + 1:
            if key == len(self.arr) + 1:
                if val is not None:
                    self.arr.append(val)
                    # Absorb any consecutive keys now contiguous in map
                    nxt = key + 1
                    while nxt in self.map:
                        v = self.map.pop(nxt)
                        if v is None:
                            break
                        self.arr.append(v)
                        nxt += 1
            else:
                self.arr[key - 1] = val
                if val is None and key == len(self.arr):
                    while self.arr and self.arr[-1] is None:
                        self.arr.pop()
            return
        if val is None:
            self.map.pop(key, None)
        else:
            self.map[key] = val

    def rawlen(self) -> int:
        n = len(self.arr)
        while n > 0 and self.arr[n - 1] is None:
            n -= 1
        return n

    def iter_pairs(self) -> list[tuple[Any, Any]]:
        out: list[tuple[Any, Any]] = []
        for idx, v in enumerate(self.arr, start=1):
            if v is not None:
                out.append((idx, v))
        for k, v in self.map.items():
            if v is not None:
                out.append((k, v))
        return out


class LuaClosure:
    """User-defined Lua/Luau function capturing a copy of its enclosing lexical env stack."""

    __slots__ = ("params", "has_vararg", "body", "env", "func_body")

    def __init__(self, func_body: FunctionBody, env: list[dict[str, Any]]) -> None:
        self.func_body = func_body
        self.params = [p.name for p in func_body.params]
        self.has_vararg = func_body.has_vararg
        self.body = func_body.body
        # Snapshot lexical frame list so sibling/later scope mutations do not corrupt captured chain
        self.env = list(env)


_BYTES_CACHE: list[tuple[str, bytes]] = []


def _as_bytes(v: Any) -> bytes:
    if type(v) is bytes:
        return v
    if type(v) is str:
        if len(v) > 64:
            for idx, (cs, cb) in enumerate(_BYTES_CACHE):
                if v is cs:
                    if idx > 0:
                        _BYTES_CACHE.pop(idx)
                        _BYTES_CACHE.insert(0, (cs, cb))
                    return cb
            b = v.encode("utf-8", errors="surrogateescape")
            _BYTES_CACHE.insert(0, (v, b))
            if len(_BYTES_CACHE) > 8:
                _BYTES_CACHE.pop()
            return b
        return v.encode("utf-8", errors="surrogateescape")
    if type(v) is int or type(v) is float:
        return str(v).encode("ascii")
    return b""


def _from_bytes(b: bytes) -> str:
    return b.decode("utf-8", errors="surrogateescape")


def _lua_mod(a: int | float, b: int | float) -> int | float:
    if b == 0:
        raise LuaError("attempt to perform 'n%0'")
    if type(a) is int and type(b) is int:
        return a % b
    return a - math.floor(a / b) * b


def _lua_idiv(a: int | float, b: int | float) -> int | float:
    if b == 0:
        raise LuaError("attempt to divide by zero")
    if type(a) is int and type(b) is int:
        return a // b
    return math.floor(a / b)


class MiniLua:
    """Bounded AST interpreter supporting standard Lua 5.1/5.3 + Luau bit32."""

    def __init__(
        self,
        *,
        max_steps: int = 20_000_000,
        stop_hook: Callable[[LuaClosure, list[Any], MiniLua], bool] | None = None,
        on_load: Callable[[str, Chunk], None] | None = None,
    ) -> None:
        self.max_steps = max_steps
        self.steps = 0
        self.stop_hook = stop_hook
        self.on_load = on_load
        self.loaded_chunks: list[tuple[str, Chunk]] = []
        self._var_resolution: dict[int, int] = {}
        self.globals = self._build_globals()

    def _build_globals(self) -> LuaTable:
        g = LuaTable()
        vm = self

        def l_error(msg: Any = "error", _lvl: Any = 1) -> None:
            raise LuaError(msg)

        def l_assert(cond: Any, msg: Any = "assertion failed!") -> Any:
            if not _is_truthy(cond):
                raise LuaError(msg)
            return _MultiRet([cond])

        def l_pcall(fn: Any, *args: Any) -> Any:
            try:
                res = vm.call(fn, list(args))
                return _MultiRet([True, *_expand(res)])
            except MiniLuaStop:
                raise
            except LuaError as exc:
                return _MultiRet([False, exc.value])
            except Exception as exc:
                return _MultiRet([False, str(exc)])

        def l_xpcall(fn: Any, errh: Any, *args: Any) -> Any:
            try:
                res = vm.call(fn, list(args))
                return _MultiRet([True, *_expand(res)])
            except MiniLuaStop:
                raise
            except LuaError as exc:
                try:
                    mapped = vm.call(errh, [exc.value])
                except Exception:
                    mapped = exc.value
                return _MultiRet([False, _single(mapped)])
            except Exception as exc:
                return _MultiRet([False, str(exc)])

        def l_type(v: Any) -> str:
            return _lua_type(v)

        def l_typeof(v: Any) -> str:
            return _lua_type(v)

        def l_tonumber(v: Any, base: Any = None) -> int | float | None:
            if base is not None:
                b = int(base)
                if type(v) is str:
                    try:
                        return int(v.strip(), b)
                    except ValueError:
                        return None
                return None
            return _to_num(v)

        def l_tostring(v: Any) -> str:
            if v is None:
                return "nil"
            if type(v) is bool:
                return "true" if v else "false"
            if type(v) is float and v.is_integer():
                return str(int(v))
            if type(v) is LuaBuffer:
                return f"buffer: {hex(id(v))}"
            if type(v) is LuaTable:
                mt = v.metatable
                if mt is not None:
                    mm = mt.rawget("__tostring")
                    if mm is not None:
                        return str(_single(vm.call(mm, [v])))
                return f"table: {hex(id(v))}"
            return str(v)

        def l_setmetatable(tbl: LuaTable, mt: LuaTable | None) -> LuaTable:
            tbl.metatable = mt
            return tbl

        def l_getmetatable(tbl: Any) -> Any:
            if type(tbl) is LuaTable:
                mt = tbl.metatable
                if mt is not None:
                    guard = mt.rawget("__metatable")
                    return guard if guard is not None else mt
            return None

        def l_rawget(tbl: LuaTable, k: Any) -> Any:
            return tbl.rawget(k)

        def l_rawset(tbl: LuaTable, k: Any, v: Any) -> LuaTable:
            tbl.rawset(k, v)
            return tbl

        def l_rawlen(v: Any) -> int:
            if type(v) is LuaTable:
                return v.rawlen()
            return len(_as_bytes(v))

        def l_rawequal(a: Any, b: Any) -> bool:
            return type(a) is type(b) and a == b

        def l_select(idx: Any, *args: Any) -> Any:
            if idx == "#":
                return len(args)
            n = int(idx)
            if n < 0:
                n = len(args) + n + 1
            if 1 <= n <= len(args):
                return _MultiRet(list(args[n - 1 :]))
            return _MultiRet([])

        def l_unpack(tbl: LuaTable, i: Any = 1, j: Any = None) -> Any:
            start = int(i)
            end = int(j) if j is not None else tbl.rawlen()
            return _MultiRet([tbl.rawget(k) for k in range(start, end + 1)])

        def l_next(tbl: LuaTable, key: Any = None) -> Any:
            items = tbl.iter_pairs()
            if not items:
                return _MultiRet([None])
            if key is None:
                k, v = items[0]
                return _MultiRet([k, v])
            for idx, (k, _) in enumerate(items):
                if k == key:
                    if idx + 1 < len(items):
                        nk, nv = items[idx + 1]
                        return _MultiRet([nk, nv])
                    return _MultiRet([None])
            return _MultiRet([None])

        def l_pairs(tbl: LuaTable) -> Any:
            mt = tbl.metatable
            if mt is not None:
                mm = mt.rawget("__pairs")
                if mm is not None:
                    return vm.call(mm, [tbl])
            return _MultiRet([l_next, tbl, None])

        def _inext(tbl: LuaTable, idx: int = 0) -> Any:
            nxt = int(idx) + 1
            v = tbl.rawget(nxt)
            if v is None:
                return _MultiRet([None])
            return _MultiRet([nxt, v])

        def l_ipairs(tbl: LuaTable) -> Any:
            return _MultiRet([_inext, tbl, 0])

        def l_getfenv(_f: Any = None) -> LuaTable:
            return g

        def l_setfenv(f: Any, env_t: LuaTable) -> Any:
            return f

        def l_print(*_args: Any) -> None:
            return None

        def l_load(src_arg: Any, _chunkname: Any = None, _mode: Any = None, _env: Any = None) -> Any:
            if type(src_arg) is LuaClosure or callable(src_arg):
                chunks: list[str] = []
                while True:
                    piece = _single(vm.call(src_arg, []))
                    if piece is None or piece == "":
                        break
                    chunks.append(str(piece))
                src_str = "".join(chunks)
            elif type(src_arg) is str:
                src_str = src_arg
            else:
                return _MultiRet([None, f"bad argument #1 to 'load' (string expected, got {_lua_type(src_arg)})"])
            from core.errors import SourceError
            from core.parser import parse

            try:
                res = parse(src_str)
            except SourceError as exc:
                return _MultiRet([None, str(exc)])
            vm.loaded_chunks.append((src_str, res.chunk))
            if vm.on_load is not None:
                vm.on_load(src_str, res.chunk)
            return LuaClosure(FunctionBody(params=[], has_vararg=True, body=res.chunk.body), [])

        # --- bit32 library ---
        bit32 = LuaTable()
        bit32.rawset("band", lambda *xs: _band_all(xs))
        bit32.rawset("bor", lambda *xs: _bor_all(xs))
        bit32.rawset("bxor", lambda *xs: _bxor_all(xs))
        bit32.rawset("bnot", lambda x: (~_to_int32(x)) & 0xFFFFFFFF)
        bit32.rawset(
            "lshift",
            lambda x, disp: ((_to_int32(x) << int(disp)) & 0xFFFFFFFF)
            if int(disp) >= 0
            else (_to_int32(x) >> (-int(disp))) & 0xFFFFFFFF,
        )
        bit32.rawset(
            "rshift",
            lambda x, disp: ((_to_int32(x) >> int(disp)) & 0xFFFFFFFF)
            if int(disp) >= 0
            else (_to_int32(x) << (-int(disp))) & 0xFFFFFFFF,
        )
        bit32.rawset("arshift", lambda x, disp: _arshift(x, int(disp)))
        bit32.rawset("lrotate", lambda x, disp: _lrotate(x, int(disp)))
        bit32.rawset("rrotate", lambda x, disp: _lrotate(x, -int(disp)))
        bit32.rawset(
            "extract",
            lambda n, field, width=1: (_to_int32(n) >> int(field)) & ((1 << int(width)) - 1),
        )
        bit32.rawset("replace", lambda n, v, f, w=1: _bit_replace(n, v, int(f), int(w)))
        bit32.rawset("btest", lambda *xs: _band_all(xs) != 0)
        bit32.rawset("countlz", lambda x: 32 - _to_int32(x).bit_length())
        bit32.rawset("countrz", lambda x: _countrz(_to_int32(x)))

        def _band_all(xs: tuple[Any, ...]) -> int:
            acc = 0xFFFFFFFF
            for x in xs:
                acc &= _to_int32(x)
            return acc

        def _bor_all(xs: tuple[Any, ...]) -> int:
            acc = 0
            for x in xs:
                acc |= _to_int32(x)
            return acc

        def _bxor_all(xs: tuple[Any, ...]) -> int:
            acc = 0
            for x in xs:
                acc ^= _to_int32(x)
            return acc

        def _arshift(x: Any, disp: int) -> int:
            u = _to_int32(x)
            if disp < 0:
                return (u << (-disp)) & 0xFFFFFFFF
            if disp >= 32:
                return 0xFFFFFFFF if (u & 0x80000000) else 0
            if u & 0x80000000:
                signed = u - 0x100000000
                return (signed >> disp) & 0xFFFFFFFF
            return (u >> disp) & 0xFFFFFFFF

        def _lrotate(x: Any, disp: int) -> int:
            u = _to_int32(x)
            d = disp % 32
            return ((u << d) | (u >> (32 - d))) & 0xFFFFFFFF if d else u

        def _bit_replace(n: Any, v: Any, f: int, w: int) -> int:
            mask = ((1 << w) - 1) << f
            return ((_to_int32(n) & ~mask) | ((_to_int32(v) << f) & mask)) & 0xFFFFFFFF

        def _countrz(u: int) -> int:
            if u == 0:
                return 32
            return (u & -u).bit_length() - 1

        # --- string library ---
        slib = LuaTable()

        def s_byte(s: Any, i: Any = 1, j: Any = None) -> Any:
            if type(s) is str and s.isascii():
                n = len(s)
                ii = int(i)
                jj = int(j) if j is not None else ii
                if ii < 0:
                    ii = n + ii + 1
                if jj < 0:
                    jj = n + jj + 1
                if ii < 1:
                    ii = 1
                if jj > n:
                    jj = n
                if ii > jj:
                    return _MultiRet([])
                if ii == jj:
                    return _MultiRet([ord(s[ii - 1])])
                return _MultiRet([ord(ch) for ch in s[ii - 1 : jj]])
            b = _as_bytes(s)
            n = len(b)
            ii = int(i)
            jj = int(j) if j is not None else ii
            if ii < 0:
                ii = n + ii + 1
            if jj < 0:
                jj = n + jj + 1
            ii = max(1, ii)
            jj = min(n, jj)
            if ii > jj:
                return _MultiRet([])
            return _MultiRet([b[k - 1] for k in range(ii, jj + 1)])

        def s_char(*codes: Any) -> str:
            return _from_bytes(bytes(int(c) & 0xFF for c in codes))

        def s_sub(s: Any, i: Any, j: Any = -1) -> str:
            b = _as_bytes(s)
            n = len(b)
            ii = int(i)
            jj = int(j)
            if ii < 0:
                ii = n + ii + 1
            if jj < 0:
                jj = n + jj + 1
            ii = max(1, ii)
            jj = min(n, jj)
            if ii > jj:
                return ""
            return _from_bytes(b[ii - 1 : jj])

        def s_len(s: Any) -> int:
            return len(_as_bytes(s))

        def s_reverse(s: Any) -> str:
            return _from_bytes(_as_bytes(s)[::-1])

        def s_rep(s: Any, n: Any, sep: Any = "") -> str:
            cnt = int(n)
            if cnt <= 0:
                return ""
            chunk_b = _as_bytes(s)
            sep_b = _as_bytes(sep)
            return _from_bytes(sep_b.join([chunk_b] * cnt))

        def s_lower(s: Any) -> str:
            return str(s).lower()

        def s_upper(s: Any) -> str:
            return str(s).upper()

        def s_find(s: Any, pat: Any, init: Any = 1, plain: Any = False) -> Any:
            text = str(s)
            p = str(pat)
            pos = int(init)
            if pos < 0:
                pos = len(text) + pos + 1
            pos = max(1, pos) - 1
            if _is_truthy(plain):
                idx = text.find(p, pos)
                if idx == -1:
                    return _MultiRet([None])
                return _MultiRet([idx + 1, idx + len(p)])
            m = re.search(_lua_pat_to_re(p), text[pos:])
            if m is None:
                return _MultiRet([None])
            return _MultiRet([pos + m.start() + 1, pos + m.end(), *m.groups()])

        def s_gsub(s: Any, pat: Any, repl: Any, n: Any = None) -> Any:
            text = str(s)
            rx = re.compile(_lua_pat_to_re(str(pat)))
            cnt = int(n) if n is not None else 0
            if callable(repl) or type(repl) is LuaClosure:
                res, hits = rx.subn(lambda m: str(_single(vm.call(repl, list(m.groups()) or [m.group(0)]))), text, count=cnt)
            else:
                res, hits = rx.subn(str(repl), text, count=cnt)
            return _MultiRet([res, hits])

        def s_match(s: Any, pat: Any, init: Any = 1) -> Any:
            text = str(s)
            pos = int(init)
            if pos < 0:
                pos = len(text) + pos + 1
            pos = max(1, pos) - 1
            m = re.search(_lua_pat_to_re(str(pat)), text[pos:])
            if m is None:
                return _MultiRet([None])
            if m.groups():
                return _MultiRet(list(m.groups()))
            return m.group(0)

        def s_format(fmt: Any, *args: Any) -> str:
            fmt_s = str(fmt)
            idx = 0

            def _rep(m: re.Match[str]) -> str:
                nonlocal idx
                spec = m.group(0)
                if spec == "%%":
                    return "%"
                val = args[idx] if idx < len(args) else None
                idx += 1
                code = spec[-1]
                if code in ("d", "i", "u"):
                    return format(int(val), spec[:-1] + "d")
                if code in ("x", "X", "o"):
                    return format(int(val) & 0xFFFFFFFF if int(val) < 0 else int(val), spec[:-1] + code)
                if code == "s":
                    return l_tostring(val)
                if code == "c":
                    return chr(int(val) & 0xFF)
                if code in ("f", "g", "G", "e", "E"):
                    return format(float(val), spec[1:])
                return str(val)

            return re.sub(r"%[-+ #0]*\d*(?:\.\d+)?[cdiouxXfeEgGqs%]", _rep, fmt_s)

        slib.rawset("byte", s_byte)
        slib.rawset("char", s_char)
        slib.rawset("sub", s_sub)
        slib.rawset("len", s_len)
        slib.rawset("reverse", s_reverse)
        slib.rawset("rep", s_rep)
        slib.rawset("lower", s_lower)
        slib.rawset("upper", s_upper)
        slib.rawset("find", s_find)
        slib.rawset("gsub", s_gsub)
        slib.rawset("match", s_match)
        slib.rawset("format", s_format)

        # --- table library ---
        tlib = LuaTable()

        def t_insert(tbl: LuaTable, pos_or_val: Any, val: Any = None) -> None:
            n = tbl.rawlen()
            if val is None and pos_or_val is not None and not (type(pos_or_val) is int and 1 <= pos_or_val <= n + 1):
                # 2-arg call or value insertion when 3rd is None — check arity cleanly
                pass

        def t_insert_impl(tbl: LuaTable, *rest: Any) -> None:
            n = tbl.rawlen()
            if len(rest) == 1:
                tbl.rawset(n + 1, rest[0])
            elif len(rest) >= 2:
                pos = int(rest[0])
                v = rest[1]
                for i in range(n, pos - 1, -1):
                    tbl.rawset(i + 1, tbl.rawget(i))
                tbl.rawset(pos, v)

        def t_remove(tbl: LuaTable, pos: Any = None) -> Any:
            n = tbl.rawlen()
            idx = int(pos) if pos is not None else n
            if idx < 1 or idx > n:
                return None
            old = tbl.rawget(idx)
            for i in range(idx, n):
                tbl.rawset(i, tbl.rawget(i + 1))
            tbl.rawset(n, None)
            return old

        def t_concat(tbl: LuaTable, sep: Any = "", i: Any = 1, j: Any = None) -> str:
            sep_s = str(sep)
            start = int(i)
            end = int(j) if j is not None else tbl.rawlen()
            parts: list[str] = []
            for k in range(start, end + 1):
                parts.append(l_tostring(tbl.rawget(k)))
            return sep_s.join(parts)

        def t_move(src: LuaTable, f: Any, e: Any, t: Any, dst: Any = None) -> LuaTable:
            target = dst if type(dst) is LuaTable else src
            ff, ee, tt = int(f), int(e), int(t)
            vals = [src.rawget(k) for k in range(ff, ee + 1)]
            for idx, v in enumerate(vals):
                target.rawset(tt + idx, v)
            return target

        def t_create(n: Any, val: Any = None) -> LuaTable:
            tb = LuaTable()
            if val is not None:
                for i in range(1, int(n) + 1):
                    tb.rawset(i, val)
            return tb

        def t_sort(tbl: LuaTable, comp: Any = None) -> None:
            n = tbl.rawlen()
            items = [tbl.rawget(i) for i in range(1, n + 1)]
            if comp is None:
                items.sort()
            else:
                from functools import cmp_to_key

                def _cmp(a: Any, b: Any) -> int:
                    if _is_truthy(_single(vm.call(comp, [a, b]))):
                        return -1
                    if _is_truthy(_single(vm.call(comp, [b, a]))):
                        return 1
                    return 0

                items.sort(key=cmp_to_key(_cmp))
            for i, v in enumerate(items, start=1):
                tbl.rawset(i, v)

        def t_freeze(tbl: Any) -> Any:
            if type(tbl) is LuaTable:
                tbl.frozen = True
            return tbl

        def t_isfrozen(tbl: Any) -> bool:
            return type(tbl) is LuaTable and tbl.frozen

        def t_pack(*args: Any) -> LuaTable:
            tb = LuaTable()
            for i, v in enumerate(args, start=1):
                if v is not None:
                    tb.rawset(i, v)
                else:
                    # Keep slot count exact in arr/n even when trailing nils exist
                    tb.arr.extend([None] * (i - len(tb.arr)))
            tb.rawset("n", len(args))
            return tb

        tlib.rawset("insert", t_insert_impl)
        tlib.rawset("remove", t_remove)
        tlib.rawset("concat", t_concat)
        tlib.rawset("move", t_move)
        tlib.rawset("unpack", l_unpack)
        tlib.rawset("create", t_create)
        tlib.rawset("sort", t_sort)
        tlib.rawset("freeze", t_freeze)
        tlib.rawset("isfrozen", t_isfrozen)
        tlib.rawset("pack", t_pack)
        tlib.rawset("maxn", lambda t: t.rawlen())

        # --- Luau buffer library ---
        blib = LuaTable()

        def _req_buf(b: Any) -> bytearray:
            if type(b) is not LuaBuffer:
                raise LuaError(f"bad argument (buffer expected, got {_lua_type(b)})")
            return b.data

        def b_create(sz: Any) -> LuaBuffer:
            return LuaBuffer(int(sz))

        def b_fromstring(s: Any) -> LuaBuffer:
            return LuaBuffer(bytearray(_as_bytes(s)))

        def b_tostring(b: Any) -> str:
            return _from_bytes(bytes(_req_buf(b)))

        def b_len(b: Any) -> int:
            return len(_req_buf(b))

        def b_readu8(b: Any, off: Any) -> int:
            return _req_buf(b)[int(off)]

        def b_readi8(b: Any, off: Any) -> int:
            return struct.unpack_from("<b", _req_buf(b), int(off))[0]

        def b_readu16(b: Any, off: Any) -> int:
            return struct.unpack_from("<H", _req_buf(b), int(off))[0]

        def b_readi16(b: Any, off: Any) -> int:
            return struct.unpack_from("<h", _req_buf(b), int(off))[0]

        def b_readu32(b: Any, off: Any) -> int:
            return struct.unpack_from("<I", _req_buf(b), int(off))[0]

        def b_readi32(b: Any, off: Any) -> int:
            return struct.unpack_from("<i", _req_buf(b), int(off))[0]

        def b_readf32(b: Any, off: Any) -> float:
            return struct.unpack_from("<f", _req_buf(b), int(off))[0]

        def b_readf64(b: Any, off: Any) -> float:
            return struct.unpack_from("<d", _req_buf(b), int(off))[0]

        def b_writeu8(b: Any, off: Any, val: Any) -> None:
            _req_buf(b)[int(off)] = int(val) & 0xFF

        def b_writei8(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<b", _req_buf(b), int(off), int(val))

        def b_writeu16(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<H", _req_buf(b), int(off), int(val) & 0xFFFF)

        def b_writei16(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<h", _req_buf(b), int(off), int(val))

        def b_writeu32(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<I", _req_buf(b), int(off), int(val) & 0xFFFFFFFF)

        def b_writei32(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<i", _req_buf(b), int(off), int(val))

        def b_writef32(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<f", _req_buf(b), int(off), float(val))

        def b_writef64(b: Any, off: Any, val: Any) -> None:
            struct.pack_into("<d", _req_buf(b), int(off), float(val))

        def b_copy(dst: Any, dst_off: Any, src: Any, src_off: Any = 0, count: Any = None) -> None:
            d = _req_buf(dst)
            s = _req_buf(src)
            doff = int(dst_off)
            soff = int(src_off)
            cnt = (len(s) - soff) if count is None else int(count)
            d[doff : doff + cnt] = s[soff : soff + cnt]

        def b_fill(b: Any, off: Any, val: Any, count: Any = None) -> None:
            d = _req_buf(b)
            o = int(off)
            cnt = (len(d) - o) if count is None else int(count)
            d[o : o + cnt] = bytes([int(val) & 0xFF]) * cnt

        def b_readstring(b: Any, off: Any, count: Any) -> str:
            d = _req_buf(b)
            o = int(off)
            return _from_bytes(bytes(d[o : o + int(count)]))

        def b_writestring(b: Any, off: Any, val: Any, count: Any = None) -> None:
            d = _req_buf(b)
            o = int(off)
            raw = _as_bytes(val)
            cnt = len(raw) if count is None else int(count)
            d[o : o + cnt] = raw[:cnt]

        blib.rawset("create", b_create)
        blib.rawset("fromstring", b_fromstring)
        blib.rawset("tostring", b_tostring)
        blib.rawset("len", b_len)
        blib.rawset("readu8", b_readu8)
        blib.rawset("readi8", b_readi8)
        blib.rawset("readu16", b_readu16)
        blib.rawset("readi16", b_readi16)
        blib.rawset("readu32", b_readu32)
        blib.rawset("readi32", b_readi32)
        blib.rawset("readf32", b_readf32)
        blib.rawset("readf64", b_readf64)
        blib.rawset("writeu8", b_writeu8)
        blib.rawset("writei8", b_writei8)
        blib.rawset("writeu16", b_writeu16)
        blib.rawset("writei16", b_writei16)
        blib.rawset("writeu32", b_writeu32)
        blib.rawset("writei32", b_writei32)
        blib.rawset("writef32", b_writef32)
        blib.rawset("writef64", b_writef64)
        blib.rawset("copy", b_copy)
        blib.rawset("fill", b_fill)
        blib.rawset("readstring", b_readstring)
        blib.rawset("writestring", b_writestring)

        # --- math library ---
        mlib = LuaTable()
        mlib.rawset("floor", lambda x: int(math.floor(x)))
        mlib.rawset("ceil", lambda x: int(math.ceil(x)))
        mlib.rawset("abs", abs)
        mlib.rawset("min", min)
        mlib.rawset("max", max)
        mlib.rawset("sqrt", math.sqrt)
        mlib.rawset("pow", pow)
        mlib.rawset("sin", math.sin)
        mlib.rawset("cos", math.cos)
        mlib.rawset("tan", math.tan)
        mlib.rawset("log", math.log)
        mlib.rawset("exp", math.exp)
        mlib.rawset("fmod", lambda a, b: math.fmod(a, b))
        mlib.rawset("modf", lambda x: _MultiRet([int(x), x - int(x)]))
        mlib.rawset("ldexp", lambda x, exp: float(x) * math.pow(2.0, int(exp)))
        mlib.rawset("frexp", lambda x: _MultiRet(list(math.frexp(x))))
        mlib.rawset("huge", float("inf"))
        mlib.rawset("pi", math.pi)
        mlib.rawset("random", lambda *a: 1 if not a else int(a[0]))
        mlib.rawset("randomseed", lambda *a: None)

        # --- os library (deterministic stub) ---
        oslib = LuaTable()
        oslib.rawset("clock", lambda: 0.0)
        oslib.rawset("time", lambda *_: 1700000000)

        g.rawset("_G", g)
        g.rawset("_VERSION", "Lua 5.1")
        g.rawset("error", l_error)
        g.rawset("assert", l_assert)
        g.rawset("pcall", l_pcall)
        g.rawset("xpcall", l_xpcall)
        g.rawset("type", l_type)
        g.rawset("typeof", l_typeof)
        g.rawset("tonumber", l_tonumber)
        g.rawset("tostring", l_tostring)
        g.rawset("setmetatable", l_setmetatable)
        g.rawset("getmetatable", l_getmetatable)
        g.rawset("rawget", l_rawget)
        g.rawset("rawset", l_rawset)
        g.rawset("rawlen", l_rawlen)
        g.rawset("rawequal", l_rawequal)
        g.rawset("select", l_select)
        g.rawset("unpack", l_unpack)
        g.rawset("next", l_next)
        g.rawset("pairs", l_pairs)
        g.rawset("ipairs", l_ipairs)
        g.rawset("getfenv", l_getfenv)
        g.rawset("setfenv", l_setfenv)
        g.rawset("loadstring", l_load)
        g.rawset("load", l_load)
        g.rawset("print", l_print)
        g.rawset("bit32", bit32)
        g.rawset("bit", bit32)
        g.rawset("string", slib)
        g.rawset("table", tlib)
        g.rawset("buffer", blib)
        g.rawset("math", mlib)
        g.rawset("os", oslib)
        return g

    def _resolve_var_index(self, name: str, env: list[dict[str, Any]], node: Any = None) -> int:
        """Return the env-list index holding ``name`` (or -1 for global).

        Resolution is lexical and is cached per (node identity, env depth) so
        repeated evaluation of the same identifier (hot loops) collapses the
        frame-chain walk to a single dict probe.
        """
        key = None
        if node is not None:
            key = (id(node), len(env))
            cached = self._var_resolution.get(key)
            if cached is not None or key in self._var_resolution:
                if cached is not None and 0 <= cached < len(env):
                    return cached
                if cached == -1:
                    return -1
        found = -1
        for i in range(len(env) - 1, -1, -1):
            if name in env[i]:
                found = i
                break
        if key is not None:
            self._var_resolution[key] = found
        return found

    def _lookup_var(self, name: str, env: list[dict[str, Any]]) -> Any:
        for frame in reversed(env):
            cell = frame.get(name)
            if cell is not None:
                return cell[0]
        return self.globals.rawget(name)

    def _assign_var(self, name: str, val: Any, env: list[dict[str, Any]]) -> None:
        for frame in reversed(env):
            cell = frame.get(name)
            if cell is not None:
                cell[0] = val
                return
        self.globals.rawset(name, val)

    def get_tbl(self, tbl: Any, key: Any) -> Any:
        if type(tbl) is LuaTable:
            v = tbl.rawget(key)
            if v is not None:
                return v
            mt = tbl.metatable
            if mt is not None:
                mm = mt.rawget("__index")
                if mm is not None:
                    if type(mm) is LuaTable:
                        return self.get_tbl(mm, key)
                    return _single(self.call(mm, [tbl, key]))
            return None
        if type(tbl) is str:
            slib = self.globals.rawget("string")
            if type(slib) is LuaTable:
                return slib.rawget(key)
        raise LuaError(f"attempt to index a {_lua_type(tbl)} value with key {key!r}")

    def set_tbl(self, tbl: Any, key: Any, val: Any) -> None:
        if type(tbl) is LuaTable:
            if tbl.frozen:
                raise LuaError("attempt to modify a readonly table")
            if tbl.rawget(key) is not None or tbl.metatable is None:
                tbl.rawset(key, val)
                return
            mm = tbl.metatable.rawget("__newindex")
            if mm is None:
                tbl.rawset(key, val)
                return
            if type(mm) is LuaTable:
                self.set_tbl(mm, key, val)
            else:
                self.call(mm, [tbl, key, val])
            return
        raise LuaError(f"attempt to index a {_lua_type(tbl)} value")

    def call(self, fn: Any, args: list[Any]) -> Any:
        fn_type = type(fn)
        if fn_type is not LuaClosure and fn_type is not LuaTable and callable(fn):
            return fn(*args)
        if fn_type is LuaTable:
            mt = fn.metatable
            if mt is not None:
                mm = mt.rawget("__call")
                if mm is not None:
                    if self.stop_hook is not None and type(mm) is LuaClosure:
                        if self.stop_hook(mm, [fn, *args], self):
                            raise MiniLuaStop()
                    return self.call(mm, [fn, *args])
            raise LuaError("attempt to call a table value")
        if type(fn) is not LuaClosure:
            raise LuaError(f"attempt to call a {_lua_type(fn)} value")

        if self.stop_hook is not None:
            if self.stop_hook(fn, args, self):
                raise MiniLuaStop()

        frame: dict[str, list[Any]] = {}
        for idx, pname in enumerate(fn.params):
            if idx < len(args):
                frame[pname] = [args[idx]]
            else:
                frame[pname] = [None]
        if fn.has_vararg:
            frame["..."] = [args[len(fn.params) :]]
        local_env = [*fn.env, frame]
        try:
            for st in fn.body.statements:
                self.exec_stmt(st, local_env)
        except _ReturnSignal as ret:
            if not ret.vals:
                return _MultiRet([])
            if len(ret.vals) == 1:
                return ret.vals[0]
            return _MultiRet(ret.vals)
        return _MultiRet([])

    def run_chunk(self, chunk: Chunk) -> Any:
        env: list[dict[str, Any]] = [{"...": [[]]}]
        try:
            self.exec_block(chunk.body, env)
        except _ReturnSignal as ret:
            return ret.vals[0] if ret.vals else None
        return None

    def eval_multi(self, exprs: list[Expr], env: list[dict[str, Any]]) -> list[Any]:
        if not exprs:
            return []
        n = len(exprs) - 1
        out: list[Any] = []
        append = out.append
        _ev = self.eval
        for i in range(n):
            v = _ev(exprs[i], env)
            if type(v) is _MultiRet:
                v = v.vals[0] if v.vals else None
            append(v)
        last = _ev(exprs[n], env)
        if type(last) is _MultiRet:
            out.extend(last.vals)
        else:
            append(last)
        return out

    def eval(self, expr: Expr, env: list[dict[str, Any]]) -> Any:
        t = type(expr)
        if t is BinaryExpr:
            op = expr.op
            if op == "and":
                lv = self.eval(expr.left, env)
                if type(lv) is _MultiRet:
                    lv = lv.vals[0] if lv.vals else None
                return self.eval(expr.right, env) if (lv is not None and lv is not False) else lv
            if op == "or":
                lv = self.eval(expr.left, env)
                if type(lv) is _MultiRet:
                    lv = lv.vals[0] if lv.vals else None
                return lv if (lv is not None and lv is not False) else self.eval(expr.right, env)
            lv = self.eval(expr.left, env)
            if type(lv) is _MultiRet:
                lv = lv.vals[0] if lv.vals else None
            rv = self.eval(expr.right, env)
            if type(rv) is _MultiRet:
                rv = rv.vals[0] if rv.vals else None
            if type(lv) is int and type(rv) is int:
                if op == "+":
                    return lv + rv
                if op == "-":
                    return lv - rv
                if op == "*":
                    return lv * rv
                if op == "%":
                    if rv == 0:
                        raise LuaError("attempt to perform 'n%0'")
                    return lv % rv
                if op == "//":
                    if rv == 0:
                        raise LuaError("attempt to divide by zero")
                    return lv // rv
                if op == "<":
                    return lv < rv
                if op == "<=":
                    return lv <= rv
                if op == ">":
                    return lv > rv
                if op == ">=":
                    return lv >= rv
                if op == "==":
                    return lv == rv
                if op == "~=":
                    return lv != rv
            return self._eval_binop(op, lv, rv)
        if t is IdentifierExpr:
            name = expr.name
            _vr = self._var_resolution
            _key = id(expr)
            idx = _vr.get(_key, _MISSING)
            if idx is _MISSING:
                found = -1
                for i in range(len(env) - 1, -1, -1):
                    if name in env[i]:
                        found = i
                        break
                _vr[_key] = found
                idx = found
            if isinstance(idx, int):
                if 0 <= idx < len(env):
                    cell = env[idx].get(name)
                    if cell is not None:
                        return cell[0]
                if idx == -1:
                    return self.globals.rawget(name)
            for i in range(len(env) - 1, -1, -1):
                cell = env[i].get(name)
                if cell is not None:
                    return cell[0]
            return self.globals.rawget(name)
        if t is NumberLiteral:
            return expr.value
        if t is IndexExpr:
            base = self.eval(expr.base, env)
            if type(base) is _MultiRet:
                base = base.vals[0] if base.vals else None
            idx = self.eval(expr.index, env)
            if type(idx) is _MultiRet:
                idx = idx.vals[0] if idx.vals else None
            return self.get_tbl(base, idx)
        if t is MemberExpr:
            b = self.eval(expr.base, env)
            if type(b) is _MultiRet:
                b = b.vals[0] if b.vals else None
            return self.get_tbl(b, expr.member)
        if t is CallExpr:
            fn = self.eval(expr.callee, env)
            if type(fn) is _MultiRet:
                fn = fn.vals[0] if fn.vals else None
            args = self.eval_multi(expr.args, env)
            return self.call(fn, args)
        if t is UnaryExpr:
            op = expr.op
            v = self.eval(expr.operand, env)
            if type(v) is _MultiRet:
                v = v.vals[0] if v.vals else None
            if op == "not":
                return not _is_truthy(v)
            if op == "-":
                n = _to_num(v)
                if n is None:
                    raise LuaError(f"attempt to perform arithmetic on a {_lua_type(v)} value")
                return -n
            if op == "#":
                if type(v) is LuaTable:
                    mt = v.metatable
                    if mt is not None:
                        len_mm = mt.rawget("__len")
                        if len_mm is not None:
                            mm_res = self.call(len_mm, [v])
                            if type(mm_res) is _MultiRet:
                                mm_res = mm_res.vals[0] if mm_res.vals else None
                            return mm_res
                    return v.rawlen()
                if type(v) is bytes:
                    return len(v)
                return len(_as_bytes(v))
            if op == "~":
                return (~int(v)) & 0xFFFFFFFF
        if t is StringLiteral:
            return _from_bytes(expr.raw_bytes)
        if t is TableConstructorExpr:
            tbl = LuaTable()
            next_arr = 1
            fields = expr.fields
            for idx, fld in enumerate(fields):
                if fld.key is None:
                    if idx == len(fields) - 1:
                        vals = _expand(self.eval(fld.value, env))
                        for v in vals:
                            tbl.rawset(next_arr, v)
                            next_arr += 1
                    else:
                        tbl.rawset(next_arr, _single(self.eval(fld.value, env)))
                        next_arr += 1
                else:
                    if fld.is_name_key and isinstance(fld.key, IdentifierExpr):
                        k: Any = fld.key.name
                    else:
                        k = _single(self.eval(fld.key, env))
                    v = _single(self.eval(fld.value, env))
                    tbl.rawset(k, v)
            return tbl
        if t is MethodCallExpr:
            recv = self.eval(expr.receiver, env)
            if type(recv) is _MultiRet:
                recv = recv.vals[0] if recv.vals else None
            meth = self.get_tbl(recv, expr.method)
            args = self.eval_multi(expr.args, env)
            return self.call(meth, [recv, *args])
        if t is ParenExpr:
            v = self.eval(expr.expr, env)
            if type(v) is _MultiRet:
                return v.vals[0] if v.vals else None
            return v
        if t is BooleanLiteral:
            return expr.value
        if t is NilLiteral:
            return None
        if t is VarargExpr:
            varargs = self._lookup_var("...", env)
            return _MultiRet(list(varargs)) if type(varargs) is list else _MultiRet([])
        if t is FunctionExpr:
            return LuaClosure(expr.body, env)
        if t is IfExpr:
            for cl in expr.clauses:
                c = self.eval(cl.condition, env)
                if type(c) is _MultiRet:
                    c = c.vals[0] if c.vals else None
                if c is not None and c is not False:
                    return self.eval(cl.expr, env)
            return self.eval(expr.else_expr, env)
        if t is InterpStringExpr:
            out_parts: list[str] = []
            for idx, pbytes in enumerate(expr.parts):
                out_parts.append(_from_bytes(pbytes))
                if idx < len(expr.expressions):
                    out_parts.append(str(_single(self.eval(expr.expressions[idx], env))))
            return "".join(out_parts)
        if t is TypeCastExpr:
            return self.eval(expr.expr, env)
        raise LuaError(f"Unsupported expression node in MiniLua: {t.__name__}")

    def _eval_binop(self, op: str, lv: Any, rv: Any) -> Any:
        lt = type(lv)
        rt = type(rv)
        if op == "..":
            # NOTE: str operands are decoded with utf-8/surrogateescape to round-trip
            # arbitrary bytes. A naive lv + rv re-pairs bytes across the concatenation
            # boundary when the left operand ends with a truncated multi-byte sequence,
            # so the byte round-trip is required for losslessness (all C-level calls).
            if (lt is LuaTable and lv.metatable and lv.metatable.rawget("__concat") is not None) or (
                rt is LuaTable and rv.metatable and rv.metatable.rawget("__concat") is not None
            ):
                mm = (
                    (lv.metatable.rawget("__concat") if lt is LuaTable and lv.metatable else None)
                    or (rv.metatable.rawget("__concat") if rt is LuaTable and rv.metatable else None)
                )
                mm_res = self.call(mm, [lv, rv])
                if type(mm_res) is _MultiRet:
                    mm_res = mm_res.vals[0] if mm_res.vals else None
                return mm_res
            return _from_bytes(_as_bytes(lv) + _as_bytes(rv))
        if op == "==":
            if lt is LuaTable and rt is LuaTable and lv is not rv:
                mt1 = lv.metatable
                mt2 = rv.metatable
                if mt1 is not None and mt1 is mt2:
                    mm = mt1.rawget("__eq")
                    if mm is not None:
                        eq_res = self.call(mm, [lv, rv])
                        if type(eq_res) is _MultiRet:
                            eq_res = eq_res.vals[0] if eq_res.vals else None
                        return eq_res is not None and eq_res is not False
            if lt is rt:
                return lv == rv
            if (lt is int or lt is float) and (rt is int or rt is float):
                return lv == rv
            return False
        if op == "~=":
            return not self._eval_binop("==", lv, rv)
        if op in ("<", "<=", ">", ">="):
            if op == "<":
                return lv < rv
            if op == "<=":
                return lv <= rv
            if op == ">":
                return lv > rv
            return lv >= rv
        if (lt is int or lt is float) and (rt is int or rt is float):
            la: Any = lv
            ra: Any = rv
        else:
            la = _to_num(lv)
            ra = _to_num(rv)
        if la is None or ra is None:
            mm_map = {
                "+": "__add",
                "-": "__sub",
                "*": "__mul",
                "/": "__div",
                "//": "__idiv",
                "%": "__mod",
                "^": "__pow",
            }
            mm_name = mm_map.get(op)
            if mm_name:
                mm = (
                    (lv.metatable.rawget(mm_name) if type(lv) is LuaTable and lv.metatable else None)
                    or (rv.metatable.rawget(mm_name) if type(rv) is LuaTable and rv.metatable else None)
                )
                if mm is not None:
                    return _single(self.call(mm, [lv, rv]))
            raise LuaError(f"attempt to perform arithmetic ({op}) on {_lua_type(lv)} and {_lua_type(rv)}")
        if op == "+":
            return la + ra
        if op == "-":
            return la - ra
        if op == "*":
            return la * ra
        if op == "/":
            return la / ra
        if op == "//":
            if type(la) is int and type(ra) is int:
                if ra == 0:
                    raise LuaError("attempt to divide by zero")
                return la // ra
            return _lua_idiv(la, ra)
        if op == "%":
            if type(la) is int and type(ra) is int:
                if ra == 0:
                    raise LuaError("attempt to perform 'n%0'")
                return la % ra
            return _lua_mod(la, ra)
        if op == "^":
            return la ** ra
        raise LuaError(f"Unsupported binary operator {op!r}")

    def exec_block(self, block: Block, env: list[dict[str, Any]]) -> None:
        env.append({})
        try:
            for stmt in block.statements:
                self.exec_stmt(stmt, env)
        finally:
            env.pop()

    def exec_stmt(self, stmt: Statement, env: list[dict[str, Any]]) -> None:
        self.steps += 1
        if self.steps > self.max_steps:
            raise LuaError(f"MiniLua step budget exceeded ({self.max_steps})")

        t = type(stmt)
        if t is AssignStmt:
            # Evaluate LHS bases & index keys BEFORE RHS (Lua spec semantics!)
            evaluated_targets: list[tuple[str, Any, Any]] = []
            for tgt in stmt.targets:
                if type(tgt) is IdentifierExpr:
                    _vr = self._var_resolution
                    _key = id(tgt)
                    _idx = _vr.get(_key, _MISSING)
                    if _idx is _MISSING:
                        _found = -1
                        for _i in range(len(env) - 1, -1, -1):
                            if tgt.name in env[_i]:
                                _found = _i
                                break
                        _vr[_key] = _found
                        _idx = _found
                    evaluated_targets.append(("id", tgt.name, _idx))
                elif type(tgt) is MemberExpr:
                    base = self.eval(tgt.base, env)
                    if type(base) is _MultiRet:
                        base = base.vals[0] if base.vals else None
                    evaluated_targets.append(("tbl", base, tgt.member))
                elif type(tgt) is IndexExpr:
                    base = self.eval(tgt.base, env)
                    if type(base) is _MultiRet:
                        base = base.vals[0] if base.vals else None
                    idx = self.eval(tgt.index, env)
                    if type(idx) is _MultiRet:
                        idx = idx.vals[0] if idx.vals else None
                    evaluated_targets.append(("tbl", base, idx))
            vals = self.eval_multi(stmt.values, env)
            for idx, (kind, a, b) in enumerate(evaluated_targets):
                v = vals[idx] if idx < len(vals) else None
                if kind == "id":
                    assigned = False
                    if isinstance(b, int) and 0 <= b < len(env):
                        cell = env[b].get(a)
                        if cell is not None:
                            cell[0] = v
                            assigned = True
                    if not assigned:
                        self._assign_var(a, v, env)
                else:
                    self.set_tbl(a, b, v)
            return
        if t is CallStmt:
            self.eval(stmt.call, env)
            return
        if t is LocalStmt:
            vals = self.eval_multi(stmt.values, env)
            frame = env[-1]
            for idx, lname in enumerate(stmt.names):
                frame[lname.name] = [vals[idx] if idx < len(vals) else None]
            return
        if t is CompoundAssignStmt:
            op = stmt.op
            rv = self.eval(stmt.value, env)
            if type(rv) is _MultiRet:
                rv = rv.vals[0] if rv.vals else None
            tt = type(stmt.target)
            if tt is IdentifierExpr:
                name = stmt.target.name
                lv = self._lookup_var(name, env)
                newv = self._eval_binop(op, lv, rv)
                _vr = self._var_resolution
                _key = id(stmt.target)
                idx = _vr.get(_key, _MISSING)
                if idx is _MISSING:
                    _found = -1
                    for _i in range(len(env) - 1, -1, -1):
                        if name in env[_i]:
                            _found = _i
                            break
                    _vr[_key] = _found
                    idx = _found
                assigned = False
                if 0 <= idx < len(env):
                    cell = env[idx].get(name)
                    if cell is not None:
                        cell[0] = newv
                        assigned = True
                if not assigned:
                    self._assign_var(name, newv, env)
            elif tt is MemberExpr:
                b = self.eval(stmt.target.base, env)
                if type(b) is _MultiRet:
                    b = b.vals[0] if b.vals else None
                lv = self.get_tbl(b, stmt.target.member)
                self.set_tbl(b, stmt.target.member, self._eval_binop(op, lv, rv))
            elif tt is IndexExpr:
                b = self.eval(stmt.target.base, env)
                if type(b) is _MultiRet:
                    b = b.vals[0] if b.vals else None
                k = self.eval(stmt.target.index, env)
                if type(k) is _MultiRet:
                    k = k.vals[0] if k.vals else None
                lv = self.get_tbl(b, k)
                self.set_tbl(b, k, self._eval_binop(op, lv, rv))
            return
        if t is WhileStmt:
            while True:
                c = self.eval(stmt.condition, env)
                if type(c) is _MultiRet:
                    c = c.vals[0] if c.vals else None
                if c is None or c is False:
                    break
                self.steps += 1
                if self.steps > self.max_steps:
                    raise LuaError(f"MiniLua step budget exceeded ({self.max_steps})")
                try:
                    self.exec_block(stmt.body, env)
                except _BreakSignal:
                    break
                except _ContinueSignal:
                    continue
            return
        if t is IfStmt:
            _ev = self.eval
            _eb = self.exec_block
            for cl in stmt.clauses:
                c = _ev(cl.condition, env)
                if type(c) is _MultiRet:
                    c = c.vals[0] if c.vals else None
                if c is not None and c is not False:
                    _eb(cl.body, env)
                    return
            if stmt.else_body is not None:
                _eb(stmt.else_body, env)
            return
        if t is NumericForStmt:
            sv = self.eval(stmt.start, env)
            if type(sv) is _MultiRet:
                sv = sv.vals[0] if sv.vals else None
            start = _to_num(sv)
            sv = self.eval(stmt.stop, env)
            if type(sv) is _MultiRet:
                sv = sv.vals[0] if sv.vals else None
            stop = _to_num(sv)
            if stmt.step is not None:
                sv = self.eval(stmt.step, env)
                if type(sv) is _MultiRet:
                    sv = sv.vals[0] if sv.vals else None
                step = _to_num(sv)
            else:
                step = 1
            if start is None or stop is None or step is None or step == 0:
                raise LuaError("bad 'for' bounds")
            v = start
            vname = stmt.var.name
            while (step > 0 and v <= stop) or (step < 0 and v >= stop):
                self.steps += 1
                if self.steps > self.max_steps:
                    raise LuaError(f"MiniLua step budget exceeded ({self.max_steps})")
                env.append({vname: [v]})
                try:
                    try:
                        for st in stmt.body.statements:
                            self.exec_stmt(st, env)
                    except _BreakSignal:
                        break
                    except _ContinueSignal:
                        pass
                finally:
                    env.pop()
                v += step
            return
        if t is FunctionDeclStmt:
            fn = LuaClosure(stmt.body, env)
            if stmt.is_local:
                env[-1][stmt.name.parts[0]] = [fn]
            elif len(stmt.name.parts) == 1 and stmt.name.method is None:
                self._assign_var(stmt.name.parts[0], fn, env)
            else:
                obj = self._lookup_var(stmt.name.parts[0], env)
                for part in stmt.name.parts[1:-1]:
                    obj = self.get_tbl(obj, part)
                last = stmt.name.method if stmt.name.method is not None else stmt.name.parts[-1]
                self.set_tbl(obj, last, fn)
            return
        if t is ReturnStmt:
            vals = self.eval_multi(stmt.values, env)
            raise _ReturnSignal(vals)
        if t is GenericForStmt:
            it_vals = self.eval_multi(stmt.iterators, env)
            fn = it_vals[0] if len(it_vals) > 0 else None
            state_obj = it_vals[1] if len(it_vals) > 1 else None
            ctrl = it_vals[2] if len(it_vals) > 2 else None
            # Luau generalized iteration over plain tables
            if type(fn) is LuaTable and (
                fn.metatable is None or fn.metatable.rawget("__call") is None
            ):
                state_obj = fn
                fn = self.globals.rawget("next")
            while True:
                self.steps += 1
                if self.steps > self.max_steps:
                    raise LuaError(f"MiniLua step budget exceeded ({self.max_steps})")
                res = _expand(self.call(fn, [state_obj, ctrl]))
                ctrl = res[0] if res else None
                if ctrl is None:
                    break
                env.append(
                    {
                        vn.name: [res[idx] if idx < len(res) else None]
                        for idx, vn in enumerate(stmt.vars)
                    }
                )
                try:
                    try:
                        for st in stmt.body.statements:
                            self.exec_stmt(st, env)
                    except _BreakSignal:
                        break
                    except _ContinueSignal:
                        continue
                finally:
                    env.pop()
            return

        if t is RepeatStmt:
            while True:
                self.steps += 1
                if self.steps > self.max_steps:
                    raise LuaError(f"MiniLua step budget exceeded ({self.max_steps})")
                env.append({})
                try:
                    try:
                        for st in stmt.body.statements:
                            self.exec_stmt(st, env)
                    except _BreakSignal:
                        break
                    except _ContinueSignal:
                        pass
                    c = self.eval(stmt.condition, env)
                    if type(c) is _MultiRet:
                        c = c.vals[0] if c.vals else None
                    if c is not None and c is not False:
                        break
                finally:
                    env.pop()
            return
        if t is DoStmt:
            self.exec_block(stmt.body, env)
            return
        if t is BreakStmt:
            raise _BreakSignal()
        if t is ContinueStmt:
            raise _ContinueSignal()
        if t is EmptyStmt:
            return

def _lua_pat_to_re(pat: str) -> str:
    """Best-effort Lua pattern to Python regex translator for common VM helpers."""
    out: list[str] = []
    i = 0
    n = len(pat)
    cls_map = {
        "a": "A-Za-z",
        "c": "\\x00-\\x1f\\x7f",
        "d": "0-9",
        "l": "a-z",
        "u": "A-Z",
        "w": "A-Za-z0-9",
        "s": "\\s",
        "x": "0-9A-Fa-f",
        "p": r"!\"#$%&'()*+,\-./:;<=>?@[\\\]^_`{|}~",
    }
    while i < n:
        ch = pat[i]
        if ch == "%" and i + 1 < n:
            nxt = pat[i + 1]
            if nxt in cls_map:
                out.append(f"[{cls_map[nxt]}]")
            elif nxt.lower() in cls_map:
                out.append(f"[^{cls_map[nxt.lower()]}]")
            else:
                out.append(re.escape(nxt))
            i += 2
        elif ch == "-" and out and out[-1] in ("+", "*", ")", "]"):
            out.append("*?")
            i += 1
        elif ch in (".", "^", "$", "(", ")", "[", "]", "+", "*", "?"):
            out.append(ch)
            i += 1
        else:
            out.append(re.escape(ch))
            i += 1
    return "".join(out)
