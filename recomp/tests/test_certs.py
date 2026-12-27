"""certs.py: expired entries of the Windows certificate stores are left out of the launcher's HTTPS context."""
import calendar
import os
import ssl
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'release'))
import certs  # noqa: E402


def der(tag, content):
    n = len(content)
    head = bytes([n]) if n < 0x80 else bytes([0x80 | len(n.to_bytes((n.bit_length() + 7) // 8, 'big'))]) + \
        n.to_bytes((n.bit_length() + 7) // 8, 'big')
    return bytes([tag]) + head + content


def cert(not_after, tag=0x17, version=True, pad=0):
    """the outline of a certificate with these validity dates (no key, no signature: only what not_after reads)"""
    name = der(0x30, der(0x31, der(0x30, der(0x06, b'\x55\x04\x03') + der(0x0C, b'made-up issuer' + b'x' * pad))))
    validity = der(0x30, der(0x17, b'200101000000Z') + der(tag, not_after.encode('ascii')))
    tbs = (der(0xA0, der(0x02, b'\x02')) if version else b'') + der(0x02, b'\x01\x02\x03') + \
        der(0x30, der(0x06, b'\x2a\x86\x48\xce\x3d\x04\x03\x02')) + name + validity + name
    return der(0x30, der(0x30, tbs) + der(0x30, b'') + der(0x03, b'\x00'))


class NotAfter(unittest.TestCase):
    def test_utc_time(self):
        self.assertEqual(certs.not_after(cert('250915160000Z')), calendar.timegm((2025, 9, 15, 16, 0, 0)))

    def test_utc_time_of_the_last_century(self):
        self.assertEqual(certs.not_after(cert('991231235959Z')), calendar.timegm((1999, 12, 31, 23, 59, 59)))

    def test_generalized_time(self):
        self.assertEqual(certs.not_after(cert('20510102030405Z', tag=0x18)), calendar.timegm((2051, 1, 2, 3, 4, 5)))

    def test_without_a_version_and_with_long_lengths(self):
        self.assertEqual(certs.not_after(cert('300101000000Z', version=False, pad=300)),
                         calendar.timegm((2030, 1, 1, 0, 0, 0)))

    def test_broken_bytes_raise(self):
        for bad in (b'', b'\x30', b'\x30\x82\xff\xff', cert('300101000000Z')[:40], cert('3001010000Z')):
            with self.assertRaises((ValueError, IndexError, UnicodeDecodeError)):
                certs.not_after(bad)

    @unittest.skipUnless(hasattr(ssl, 'enum_certificates'), 'Windows certificate stores')
    def test_real_store_certificates_read(self):
        entries = [e for e in ssl.enum_certificates('ROOT') if e[1] == 'x509_asn']
        self.assertTrue(entries)
        for d, _, _ in entries:
            self.assertGreater(certs.not_after(d), calendar.timegm((1990, 1, 1, 0, 0, 0)))


class Current(unittest.TestCase):
    NOW = calendar.timegm((2026, 12, 26, 0, 0, 0))

    def test_expired_entries_are_left_out(self):
        old, good = cert('250915160000Z'), cert('320902235959Z')
        self.assertEqual(certs.current([(old, 'x509_asn', True), (good, 'x509_asn', True)], self.NOW), [good])

    def test_trust_and_encoding_as_python_loads_them(self):
        good = cert('320902235959Z')
        entries = [(good, 'x509_asn', {certs.SERVER_AUTH}), (good, 'x509_asn', {'1.3.6.1.5.5.7.3.3'}),
                   (good, 'pkcs_7_asn', True), (good, 'x509_asn', set())]
        self.assertEqual(certs.current(entries, self.NOW), [good])

    def test_unreadable_dates_are_kept(self):
        self.assertEqual(certs.current([(b'\x30\x03abc', 'x509_asn', True)], self.NOW), [b'\x30\x03abc'])


class Context(unittest.TestCase):
    def test_context_checks_the_chain_and_the_host(self):
        c = certs.context()
        self.assertIs(c, certs.context())
        self.assertEqual(c.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(c.check_hostname)


if __name__ == '__main__':
    unittest.main()
