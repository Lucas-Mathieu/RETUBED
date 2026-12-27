"""HTTPS for the launcher's downloads: the Windows certificate stores without their expired entries.

Python hands OpenSSL every certificate of the Windows ROOT and CA stores, expired ones included. Windows keeps
intermediate certificates it has seen in the CA store and does not take them out when they expire. When a server
then sends a newer certificate of the same name, OpenSSL still picks the expired one from the store, and the
connection is refused with "certificate has expired" although Windows itself and every browser accept it. Seen on
2026-12-26 with api.github.com and codeload.github.com, which stopped the update check and the mod updates.

open(request, timeout) is urllib.request.urlopen with a context that leaves the expired entries out. Everything
else is checked as before: the chain, the dates of the certificates the server sends, and the host name. Outside
Windows, or when the stores cannot be read, it is Python's default context.
"""
import ssl
import time
import urllib.request

SERVER_AUTH = '1.3.6.1.5.5.7.3.1'
_context = None


def _item(d, i):
    """(tag, start of the content, end of the content) of the DER item at i"""
    tag, n, i = d[i], d[i + 1], i + 2
    if n & 0x80:
        k = n & 0x7F
        if not 1 <= k <= 4:
            raise ValueError('length')
        n, i = int.from_bytes(d[i:i + k], 'big'), i + k
    if i + n > len(d):
        raise ValueError('short')
    return tag, i, i + n


def not_after(der):
    """the end of a certificate's validity in seconds since 1970 (UTC), read from its DER bytes"""
    tag, i, _ = _item(der, 0)                    # Certificate
    tag, i, _ = _item(der, i)                    # tbsCertificate
    tag, a, b = _item(der, i)
    if tag == 0xA0:                              # [0] version
        tag, a, b = _item(der, b)
    for _ in range(3):                           # past serialNumber, signature, issuer
        tag, a, b = _item(der, b)
    if tag != 0x30:
        raise ValueError('validity')
    tag, a2, b2 = _item(der, a)                  # notBefore
    tag, a2, b2 = _item(der, b2)                 # notAfter
    s = der[a2:b2].decode('ascii')
    if tag == 0x17:                              # UTCTime: YYMMDDHHMMSSZ, 50 to 99 mean 19xx
        s = ('19' if int(s[:2]) >= 50 else '20') + s
    elif tag != 0x18:                            # GeneralizedTime: YYYYMMDDHHMMSSZ
        raise ValueError('time')
    if len(s) != 15 or s[14] != 'Z':
        raise ValueError('time')
    import calendar
    return calendar.timegm((int(s[0:4]), int(s[4:6]), int(s[6:8]), int(s[8:10]), int(s[10:12]), int(s[12:14]), 0, 0, 0))


def current(entries, now):
    """the DER certificates of (der, encoding, trust) store entries that Python would load and that have not expired;
    one whose dates cannot be read is kept, as Python keeps it"""
    out = []
    for der, encoding, trust in entries:
        if encoding != 'x509_asn' or not (trust is True or SERVER_AUTH in trust):
            continue
        try:
            if not_after(der) < now:
                continue
        except (ValueError, IndexError, UnicodeDecodeError):
            pass
        out.append(der)
    return out


def context():
    global _context
    if _context is None:
        ctx = None
        if hasattr(ssl, 'enum_certificates'):
            try:
                c, n = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT), 0
                for store in ('CA', 'ROOT'):
                    for der in current(ssl.enum_certificates(store), time.time()):
                        try:
                            c.load_verify_locations(cadata=der)
                            n += 1
                        except ssl.SSLError:
                            pass
                ctx = c if n else None
            except (OSError, ssl.SSLError):
                ctx = None
        _context = ctx or ssl.create_default_context()
    return _context


def open(request, timeout):
    return urllib.request.urlopen(request, timeout=timeout, context=context())
