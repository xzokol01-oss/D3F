"""Recover v1.1 self-test arithmetic without running host/environment probes."""

from core.ast.nodes import CallExpr, FunctionExpr, IdentifierExpr, IndexExpr, LocalStmt, NumberLiteral
from deobfuscation.nerix.minilua import LuaClosure, LuaTable, MiniLua


def unlock_constants(result, runtime, decoder, trap_conditions):
    from deobfuscation.nerix.extractor import _walk_ast
    from deobfuscation.nerix.lifter import lift_nerix_vm
    from deobfuscation.nerix.opcodes import _fmt_node

    lifted, _ = lift_nerix_vm(result, strip_selftest=False, strip_decoys=True)
    sandbox = MiniLua(max_steps=2_000_000)
    sandbox.globals.rawset("pcall", lambda *args: True)
    keys = None
    for stmt in lifted.body.statements:
        if not (isinstance(stmt, LocalStmt) and len(stmt.values) == 1
                and isinstance(stmt.values[0], CallExpr)
                and isinstance(stmt.values[0].callee, FunctionExpr)):
            continue
        source = _fmt_node(stmt)
        if "67108864" not in source or "_pauseCheck" not in source:
            continue
        suite = sandbox.eval(stmt.values[0], [])
        if type(suite) is not LuaTable:
            continue
        for fn in suite.map.values():
            if type(fn) is not LuaClosure or len(fn.params) != 1:
                continue
            source = _fmt_node(fn.func_body)
            if "1009" not in source or "table.remove" not in source:
                continue
            instance = LuaTable()
            mt = LuaTable()
            mt.rawset("__index", lambda *args: lambda *args: True)
            instance.metatable = mt
            values = sandbox.call(fn, [instance])
            vals = getattr(values, "vals", [])
            if len(vals) == 3 and vals[0] is True and all(type(v) in (int, float) for v in vals[1:]):
                keys = vals[1:3]
                break
    if keys is None:
        raise RuntimeError("Could not recover Nerix sealed-constant self-test keys")

    # Locate the registered unlock factory structurally rather than by its
    # randomized global name. It stores both arguments and hashes four words.
    seen = set()
    stack = [cell[0] for frame in decoder.env for cell in frame.values()]
    while stack:
        obj = stack.pop()
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if type(obj) is LuaTable:
            stack.extend(obj.map.values())
        elif type(obj) is LuaClosure:
            if obj.params:
                continue
            nested = [n for n in _walk_ast(obj.func_body) if isinstance(n, FunctionExpr) and len(n.body.params) == 2]
            if not nested:
                continue
            src = _fmt_node(obj.func_body)
            if "4294967296" not in src or "67108864" not in src:
                continue
            unlock = runtime.call(obj, [])
            verified = False
            env = [*unlock.env, {name: [value] for name, value in zip(unlock.params, keys)}]
            for stmt in unlock.body.statements:
                if not (isinstance(stmt, LocalStmt) and len(stmt.names) == len(stmt.values) == 1
                        and isinstance(stmt.values[0], CallExpr) and len(stmt.values[0].args) == 4):
                    continue
                name = stmt.names[0].name
                for condition in trap_conditions:
                    indices = [n for n in _walk_ast(condition) if isinstance(n, IndexExpr)
                               and isinstance(n.base, IdentifierExpr) and n.base.name == name
                               and isinstance(n.index, NumberLiteral)]
                    if sorted(n.index.value for n in indices) != list(range(1, 9)):
                        continue
                    digest = runtime.eval(stmt.values[0], env)
                    check_env = [*env, {name: [digest]}]
                    if runtime.eval(condition, check_env) is not False:
                        continue
                    verified = True
                    break
            if not verified:
                raise RuntimeError("Nerix self-test unlock digest did not verify")
            runtime.call(unlock, keys)
            return
    raise RuntimeError("Could not locate Nerix sealed-constant unlock function")