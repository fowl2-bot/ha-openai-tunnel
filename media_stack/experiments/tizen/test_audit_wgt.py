"""Synthetic signature envelopes: payload-digest consistency, not author trust."""

import base64
import hashlib
from pathlib import Path
import tempfile
import unittest
from urllib.parse import quote
import zipfile
import xml.etree.ElementTree as ET

from audit_wgt import audit_wgt, PackageError

NS = 'http://www.w3.org/2000/09/xmldsig#'
S = '{' + NS + '}'
XML = b'''<widget xmlns="http://www.w3.org/ns/widgets" xmlns:tizen="http://tizen.org/ns/widgets" id="http://example.test/Jellyfin" version="0.1.0"><content src="index.html"/><tizen:application id="Sample.Jellyfin" required_version="2.3"/></widget>'''


def signed_xml(payload):
    root = ET.Element(S + 'Signature')
    info = ET.SubElement(root, S + 'SignedInfo')
    for name, content in payload.items():
        ref = ET.SubElement(info, S + 'Reference', URI=quote(name, safe='-._~'))
        ET.SubElement(ref, S + 'DigestMethod', Algorithm='http://www.w3.org/2001/04/xmlenc#sha512')
        ET.SubElement(ref, S + 'DigestValue').text = base64.b64encode(hashlib.sha512(content).digest()).decode()
    prop = ET.SubElement(info, S + 'Reference', URI='#prop')
    transforms = ET.SubElement(prop, S + 'Transforms')
    ET.SubElement(transforms, S + 'Transform', Algorithm='http://www.w3.org/2006/12/xml-c14n11')
    ET.SubElement(prop, S + 'DigestMethod', Algorithm='http://www.w3.org/2001/04/xmlenc#sha512')
    ET.SubElement(prop, S + 'DigestValue').text = base64.b64encode(bytes(64)).decode()
    ET.SubElement(root, S + 'Object', Id='prop')
    return ET.tostring(root)


class AuditTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.wgt = Path(temporary.name) / 'test.wgt'
        self.base = {'config.xml': XML, 'index.html': b'<html/>',
                     'www/assets/app.js': b'console.log("test")', 'tizen.js': b'original adapter'}

    def write(self, tamper=None, extra=None, miss=None):
        author = signed_xml(self.base)
        distributor = signed_xml({**self.base, 'author-signature.xml': author})
        files = {**self.base, 'author-signature.xml': author, 'signature1.xml': distributor}
        if tamper == 'author-signature.xml':
            # Keep XML well-formed so only the distributor digest detects it.
            files[tamper] = files[tamper].replace(b'</ns0:Signature>', b' </ns0:Signature>')
        elif tamper:
            files[tamper] += b' -- modified'
        if extra:
            files[extra] = b'uncovered'
        if miss:
            del files[miss]
        with zipfile.ZipFile(self.wgt, 'w', compression=zipfile.ZIP_DEFLATED) as w:
            for name, content in files.items():
                w.writestr(name, content)

    def test_entire_archive_referenced(self):
        self.write()
        result = audit_wgt(self.wgt)
        self.assertEqual([v['sha512_file_references_verified'] for v in result['signature_reference_audits']], [4, 5])
        self.assertFalse(result['signature_reference_audits'][0]['xml_signature_authenticity_verified'])
        self.assertIsNone(result['pinned_upstream_adapter_comparison'])

    def test_tampered_payload_fails(self):
        self.write(tamper='www/assets/app.js')
        with self.assertRaisesRegex(PackageError, 'digest mismatch'):
            audit_wgt(self.wgt)

    def test_tampered_author_signature_fails_distributor_hash(self):
        self.write(tamper='author-signature.xml')
        with self.assertRaisesRegex(PackageError, 'digest mismatch'):
            audit_wgt(self.wgt)

    def test_unsigned_or_malformed_package_fails(self):
        self.write(miss='signature1.xml')
        with self.assertRaisesRegex(PackageError, 'Missing signature1.xml'):
            audit_wgt(self.wgt)

    def test_unreferenced_new_asset_fails(self):
        self.write(extra='www/extra.js')
        with self.assertRaisesRegex(PackageError, 'reference set'):
            audit_wgt(self.wgt)

    def test_pinned_upstream_mismatch_fails(self):
        self.write()
        with self.assertRaisesRegex((PackageError, OSError), 'upstream hash|No such'):
            audit_wgt(self.wgt, self.wgt.parent)


if __name__ == '__main__':
    unittest.main()
