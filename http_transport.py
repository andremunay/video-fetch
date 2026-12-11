"""Configure urllib to validate HTTPS peers with the native Windows or macOS trust store."""

from http.client import HTTPSConnection
import ssl
import sys
from urllib.request import HTTPSHandler, build_opener as urllib_build_opener

SYSTEM_NAMES = {"win32": "Windows", "darwin": "macOS"}


class NativeHTTPSHandler(HTTPSHandler):
    def https_open(self, request):
        try:
            import truststore
        except ImportError as error:
            raise OSError(f"{SYSTEM_NAMES[sys.platform]} HTTPS verification requires truststore. "
                          f'Run "{sys.executable}" -m pip install truststore and reopen Video Fetch.') from error
        context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.set_alpn_protocols(["http/1.1"])
        return self.do_open(HTTPSConnection, request, context=context)


def build_opener(*handlers):
    if sys.platform in SYSTEM_NAMES:
        return urllib_build_opener(*handlers, NativeHTTPSHandler())
    return urllib_build_opener(*handlers)
