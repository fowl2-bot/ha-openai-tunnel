"""Managed PE fixtures exercise metadata parsing without CLR SDK or network."""
import struct
import unittest

from clr_assets import ManagedAssemblyError, audit_server_only, metadata_strings


def fake_managed_assembly(strings):
    data = bytearray(4096)
    data[:2] = b'MZ'
    struct.pack_into('<I', data, 0x3c, 0x80)
    data[0x80:0x84] = b'PE\0\0'
    coff = 0x84
    struct.pack_into('<H', data, coff + 2, 1)
    struct.pack_into('<H', data, coff + 16, 224)
    opt = coff + 20
    struct.pack_into('<H', data, opt, 0x10b)
    struct.pack_into('<I', data, opt + 96 + 14 * 8, 0x2000)
    section = opt + 224
    struct.pack_into('<IIII', data, section + 8, 2048, 0x2000, 2048, 0x200)
    struct.pack_into('<I', data, 0x200 + 8, 0x2100)
    md = 0x300
    data[md:md + 4] = b'BSJB'
    struct.pack_into('<I', data, md + 12, 12)
    data[md + 16:md + 28] = b'v4.0.30319\0\0'
    struct.pack_into('<H', data, md + 30, 1)
    data[md + 32:md + 40] = struct.pack('<II', 0x100, 1024)
    data[md + 40:md + 49] = b'#Strings\0'
    heap = b'\0' + b'\0'.join(x.encode() for x in strings) + b'\0'
    data[md + 0x100:md + 0x100 + len(heap)] = heap
    return bytes(data)


class AssetTests(unittest.TestCase):
    def test_server_only_json_preserved(self):
        raw = fake_managed_assembly(['Jellyfin.Plugin.JellyfinEnhanced.js.tags.status-vocabulary.json',
                                     'Server.Plugin'])
        self.assertEqual(audit_server_only(raw, require_json=True)['json_names'], 1)

    def test_rejects_embedded_browser_resources_even_if_unregistered(self):
        for suffix in ('.js', '.html', '.mjs', '.htm', '.xhtml'):
            with self.subTest(suffix=suffix):
                raw = fake_managed_assembly(['Plugin.Web.bundle' + suffix])
                with self.assertRaisesRegex(ManagedAssemblyError, 'browser JS/HTML'):
                    audit_server_only(raw)

    def test_rejects_missing_required_json(self):
        with self.assertRaisesRegex(ManagedAssemblyError, 'JSON'):
            audit_server_only(fake_managed_assembly(['Plugin.Service']), require_json=True)

    def test_non_managed_or_truncated_pe_is_not_a_valid_plugin(self):
        for invalid in (b'MZ' + bytes(200), fake_managed_assembly(['Plugin'])[:555],
                        b'not a PE', bytes(3000)):
            with self.subTest(length=len(invalid)), self.assertRaises(ManagedAssemblyError):
                metadata_strings(invalid)

    def test_checked_array_of_metadata_names(self):
        names = ['Jellyfin.Plugin.Type', 'Plugin.Value', 'Assets.localization.json']
        self.assertEqual(metadata_strings(fake_managed_assembly(names)), tuple(names))


if __name__ == '__main__':
    unittest.main()
