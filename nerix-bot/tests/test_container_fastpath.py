"""Native container decoding must retain grouping, checksum and size checks."""

import json
import random
import unittest
import zlib

from core.ast.nodes import Chunk, Block
from core.parser import parse
from deobfuscation.nerix.container import unwrap_container
from deobfuscation.nerix.extractor import _walk_ast
from deobfuscation.nerix.lifter import _eliminate_dead_block_locals
from formatter.generator import generate_source


def make_container(header_size, bad_checksum=False):
    randomizer = random.Random(17)
    text = '-- ' + ''.join(randomizer.choice('abcdefghijklmnopqrstuvwxyz0123456789')
                           for _ in range(2000)) + '\nprint("recovered")\n'
    compressor = zlib.compressobj(wbits=-15)
    compressed = compressor.compress(text.encode()) + compressor.flush()
    padded = compressed + b'\0' * (-len(compressed) % 4)
    alphabet = bytes(range(33, 123))
    encoded = bytearray(b'H' * header_size)
    seed = 7311
    for offset in range(0, len(padded), 4):
        word = 0
        for index, byte in enumerate(padded[offset:offset + 4]):
            seed = seed * 48271 % 2147483647
            word |= ((byte + seed % 251) & 255) << (index * 8)
        for _ in range(5):
            encoded.append(alphabet[word % 90])
            word //= 90
    table = '{' + ','.join(f'[{char}]={index}' for index, char in enumerate(alphabet)) + '}'
    byte_sum = sum(compressed) + int(bad_checksum)
    weighted = sum(byte * (index % 997) for index, byte in enumerate(compressed, 1))
    source = f'''return function()
        local alphabet = {table}
        local pieces = table.concat({{{json.dumps(encoded.decode())}}})
        local data = pieces
        local decoy = {json.dumps('decoy' * 40)}
        local size = {len(compressed)}
        local output_size = {len(text)}
        local sum_check = {byte_sum}
        local weighted_check = {weighted}
        local decode = function()
            local seed = 7311
            for pos = {header_size + 1}, #data, 5 do
                seed = seed * 48271 % 2147483647
            end
            local sum, weighted = 0, 0
            for position = 1, size do
                local byte = 0
                sum = (sum + byte) % 4294967296
                weighted = (weighted + byte * (position % 997)) % 4294967296
            end
            if sum ~= sum_check or weighted ~= weighted_check then return nil end
            return inflate(nil, 1, size, output_size)
        end
    end'''
    return source, text


class TestContainerFastPath(unittest.TestCase):
    def test_variable_headers_aliases_and_decoys(self):
        for header in (6, 9, 13):
            with self.subTest(header=header):
                source, expected = make_container(header)
                result = unwrap_container(parse(source).chunk, _walk_ast)
                self.assertIsNotNone(result)
                self.assertEqual(result[1], expected)

    def test_checksum_failure_is_not_bypassed(self):
        source, _ = make_container(9, bad_checksum=True)
        with self.assertRaisesRegex(ValueError, 'checksum'):
            unwrap_container(parse(source).chunk, _walk_ast)

    def test_unknown_checksum_scheme_uses_runtime_fallback(self):
        source, _ = make_container(9)
        source = source.replace('weighted + byte * (position % 997)',
                                'weighted + byte * position')
        self.assertIsNone(unwrap_container(parse(source).chunk, _walk_ast))


class TestSuffixLocalCleanup(unittest.TestCase):
    def test_shadowing_rhs_reads_and_bare_writes(self):
        for source, required in (
            ('local x = 1; local x = x + 1; print(x)', 'local x = 1'),
            ('local x = 1; local x = 2; print(x)', 'local x = 2'),
            ('local x; x = get_value(); print(x)', 'local x'),
            ('local x = 1; local f = function() return x end; print(f())', 'local x = 1'),
        ):
            with self.subTest(source=source):
                statements = parse(source).chunk.body.statements
                cleaned, _ = _eliminate_dead_block_locals(statements)
                output = generate_source(Chunk(body=Block(statements=cleaned)))
                self.assertIn(required, output)
                if source.startswith('local x = 1; local x = 2'):
                    self.assertNotIn('local x = 1', output)


if __name__ == '__main__':
    unittest.main()