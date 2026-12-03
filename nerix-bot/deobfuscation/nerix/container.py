"""Bounded, non-executing decoder for Nerix base90/LCG/DEFLATE shells."""

import zlib

from core.ast.nodes import (
    AssignStmt, BinaryExpr, CallExpr, FunctionExpr, IdentifierExpr, LocalStmt,
    MemberExpr, NumberLiteral, NumericForStmt, ParenExpr, StringLiteral,
    TableConstructorExpr, UnaryExpr,
)
from core.parser import parse
from deobfuscation.nerix.opcodes import _eval_opaque_const


def _unparen(expr):
    while isinstance(expr, ParenExpr):
        expr = expr.expr
    return expr


def _checksum_parameters(closure, env, walk):
    """Discover the byte-sum and position-weighted checksum guard constants."""
    sums = {}
    for stmt in walk(closure.body.body):
        if not (isinstance(stmt, AssignStmt) and len(stmt.targets) == len(stmt.values) == 1
                and isinstance(stmt.targets[0], IdentifierExpr)):
            continue
        name = stmt.targets[0].name
        rhs = _unparen(stmt.values[0])
        if not (isinstance(rhs, BinaryExpr) and rhs.op == "%"
                and isinstance(rhs.right, NumberLiteral) and rhs.right.value == 2 ** 32):
            continue
        addition = _unparen(rhs.left)
        if not (isinstance(addition, BinaryExpr) and addition.op == "+"
                and isinstance(addition.left, IdentifierExpr) and addition.left.name == name):
            continue
        term = _unparen(addition.right)
        if isinstance(term, IdentifierExpr):
            sums[name] = (term.name, None)
        elif isinstance(term, BinaryExpr) and term.op == "*":
            byte, weight = _unparen(term.left), _unparen(term.right)
            if (isinstance(byte, IdentifierExpr) and isinstance(weight, BinaryExpr)
                    and weight.op == "%" and isinstance(weight.left, IdentifierExpr)
                    and isinstance(weight.right, NumberLiteral)
                    and type(weight.right.value) is int and weight.right.value > 0):
                sums[name] = (byte.name, weight.right.value)
    expected = {}
    for expr in walk(closure.body.body):
        if not (isinstance(expr, BinaryExpr) and expr.op == "~="):
            continue
        for name_expr, value_expr in ((expr.left, expr.right), (expr.right, expr.left)):
            if isinstance(name_expr, IdentifierExpr) and name_expr.name in sums:
                ok, value = _eval_opaque_const(value_expr, env)
                if ok and type(value) is int:
                    expected[name_expr.name] = value
    plain = [(name, byte) for name, (byte, weight) in sums.items() if weight is None and name in expected]
    weighted = [(name, byte, weight) for name, (byte, weight) in sums.items() if weight is not None and name in expected]
    if len(plain) == len(weighted) == 1 and plain[0][1] == weighted[0][1]:
        return expected[plain[0][0]], expected[weighted[0][0]], weighted[0][2]
    return None


def unwrap_container(chunk, walk):
    """Return an inner chunk/source pair, or None for a different wrapper.

    No Lua is run. Require a complete alphabet, literal payload, the LCG
    recurrence and declared compressed/decompressed sizes before decoding.
    """
    for node in walk(chunk):
        if not isinstance(node, FunctionExpr):
            continue
        env = {}
        alphabet = None
        payload = None
        payload_name = None
        payloads = {}
        for st in node.body.body.statements:
            if not isinstance(st, LocalStmt) or len(st.names) != 1 or len(st.values) != 1:
                continue
            value = st.values[0]
            if isinstance(value, TableConstructorExpr) and len(value.fields) == 90:
                if all(isinstance(f.key, NumberLiteral) and isinstance(f.value, NumberLiteral) for f in value.fields):
                    candidate = {f.key.value: f.value.value for f in value.fields}
                    if set(candidate.values()) == set(range(90)) and all(type(k) is int and 0 <= k < 256 for k in candidate):
                        alphabet = candidate
            if (isinstance(value, CallExpr) and isinstance(value.callee, MemberExpr)
                    and isinstance(value.callee.base, IdentifierExpr) and value.callee.base.name == 'table'
                    and value.callee.member == 'concat' and len(value.args) == 1
                    and isinstance(value.args[0], TableConstructorExpr)):
                fields = value.args[0].fields
                if fields and all(f.key is None and isinstance(f.value, StringLiteral) for f in fields):
                    payload = b''.join(f.value.raw_bytes for f in fields)
                    payload_name = st.names[0].name
            elif isinstance(value, StringLiteral) and len(value.raw_bytes) > 100:
                payload = value.raw_bytes
                payload_name = st.names[0].name
            elif isinstance(value, IdentifierExpr) and value.name in payloads:
                payload = payloads[value.name]
                payload_name = st.names[0].name
            if payload_name == st.names[0].name:
                payloads[payload_name] = payload
            ok, val = _eval_opaque_const(value, env)
            if ok:
                env[st.names[0].name] = val
        if alphabet is None or not payloads:
            continue
        # Locate the decoder closure through its exact Park-Miller recurrence.
        for closure in walk(node.body.body):
            if not isinstance(closure, FunctionExpr):
                continue
            seed_name = None
            for st in walk(closure.body.body):
                if not (isinstance(st, AssignStmt) and len(st.targets) == len(st.values) == 1
                        and isinstance(st.targets[0], IdentifierExpr)):
                    continue
                name = st.targets[0].name
                expr = st.values[0]
                ok, val = _eval_opaque_const(expr, {name: 1})
                ok2, val2 = _eval_opaque_const(expr, {name: 2147483646})
                if ok and ok2 and val == 48271 and val2 == 2147435376:
                    seed_name = name
            if seed_name is None:
                continue
            # Header sizes vary across builds. Derive the first base90 group
            # from the decoder's five-byte loop instead of assuming six bytes.
            starts = []
            for loop in walk(closure.body.body):
                if not (isinstance(loop, NumericForStmt)
                        and isinstance(loop.step, NumberLiteral) and loop.step.value == 5):
                    continue
                stop = _unparen(loop.stop)
                if (isinstance(stop, UnaryExpr) and stop.op == "#"
                        and isinstance(stop.operand, IdentifierExpr)
                        and stop.operand.name in payloads):
                    ok, start = _eval_opaque_const(loop.start, env)
                    if ok and type(start) is int:
                        starts.append((start, payloads[stop.operand.name]))
            if len(starts) != 1:
                continue
            start, payload = starts[0]
            header_size = start - 1
            if not (0 <= header_size < len(payload) and (len(payload) - header_size) % 5 == 0):
                raise ValueError('Invalid Nerix base90 payload grouping')
            seeds = [s.values[0].value for s in closure.body.body.statements
                     if isinstance(s, LocalStmt) and len(s.names) == len(s.values) == 1
                     and s.names[0].name == seed_name and isinstance(s.values[0], NumberLiteral)]
            sizes = []
            for call in walk(closure.body.body):
                if isinstance(call, CallExpr) and len(call.args) == 4 and isinstance(call.args[1], NumberLiteral) and call.args[1].value == 1:
                    a, b = (_eval_opaque_const(arg, env) for arg in call.args[2:])
                    if a[0] and b[0] and type(a[1]) is type(b[1]) is int:
                        sizes.append((a[1], b[1]))
            if len(seeds) != 1 or len(sizes) != 1:
                continue
            compressed_size, output_size = sizes[0]
            checksums = _checksum_parameters(closure, env, walk)
            if checksums is None:
                continue  # Unknown integrity scheme: use the bounded runtime.
            if not (0 < compressed_size <= 32_000_000 and 0 < output_size <= 32_000_000):
                raise ValueError('Nerix container exceeds size limit')
            if not 0 <= (len(payload) - header_size) // 5 * 4 - compressed_size <= 3:
                raise ValueError('Invalid Nerix container length')
            decoded = bytearray()
            seed = seeds[0]
            for off in range(header_size, len(payload), 5):
                try:
                    word = sum(alphabet[c] * 90 ** j for j, c in enumerate(payload[off:off + 5]))
                except KeyError as exc:
                    raise ValueError('Invalid Nerix base90 digit') from exc
                if word >= 2 ** 32:
                    raise ValueError('Invalid Nerix base90 word')
                for j in range(4):
                    seed = seed * 48271 % 2147483647
                    decoded.append(((word >> (8 * j)) - seed % 251) & 255)
            compressed = bytes(decoded[:compressed_size])
            byte_sum, weighted_sum, weight_modulus = checksums
            if (sum(compressed) % 2 ** 32 != byte_sum
                    or sum(value * (position % weight_modulus)
                           for position, value in enumerate(compressed, 1)) % 2 ** 32 != weighted_sum):
                raise ValueError('Invalid Nerix container checksum')
            inflater = zlib.decompressobj(-15)
            source = inflater.decompress(compressed, output_size + 1)
            if len(source) != output_size or not inflater.eof or inflater.unused_data or inflater.unconsumed_tail:
                raise ValueError('Invalid Nerix DEFLATE stream or size')
            text = source.decode('latin1')
            return parse(text).chunk, text
    return None