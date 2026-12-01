"""Read a complete HTTP playlist before using any of its contents."""

from contextlib import contextmanager
import gzip
from tempfile import SpooledTemporaryFile
import zlib


MAX_MANIFEST_BYTES = 2 * 1024 * 1024
BLOCK = 64 * 1024


class ManifestTooLarge(ValueError):
    pass


def write_block(target, block, limit):
    if limit is not None and target.tell() + len(block) > limit:
        raise ManifestTooLarge("The HLS playlist exceeded the discovery size limit.")
    target.write(block)


@contextmanager
def manifest_body(response, *, prefix=b"", limit=MAX_MANIFEST_BYTES):
    if response.status != 200:
        raise ValueError("The server returned only part of the HLS playlist.")
    encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
    length = response.headers.get("Content-Length")
    with SpooledTemporaryFile(max_size=MAX_MANIFEST_BYTES) as wire:
        write_block(wire, prefix, limit)
        while block := response.read(BLOCK):
            write_block(wire, block, limit)
        if length is not None and not response.headers.get("Transfer-Encoding") and wire.tell() != int(length):
            raise ValueError("The HLS response ended before its advertised Content-Length.")
        wire.seek(0)
        if encoding in {"", "identity"}:
            yield wire
            return
        with SpooledTemporaryFile(max_size=MAX_MANIFEST_BYTES) as decoded:
            if encoding in {"gzip", "x-gzip"}:
                try:
                    with gzip.GzipFile(fileobj=wire, mode="rb") as compressed:
                        while block := compressed.read(BLOCK):
                            write_block(decoded, block, limit)
                except EOFError as error:
                    raise ValueError("The gzip playlist ended early.") from error
            elif encoding == "deflate":
                for bits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
                    decoder = zlib.decompressobj(bits)
                    try:
                        while block := wire.read(BLOCK):
                            while block:
                                write_block(decoded, decoder.decompress(block, BLOCK), limit)
                                if decoder.unused_data:
                                    raise ValueError("The deflate playlist contains trailing data.")
                                block = decoder.unconsumed_tail
                        while block := decoder.decompress(b"", BLOCK):
                            write_block(decoded, block, limit)
                        if not decoder.eof or decoder.unused_data:
                            raise ValueError("The deflate playlist is incomplete or malformed.")
                        break
                    except zlib.error:
                        if bits < 0:
                            raise
                        wire.seek(0)
                        decoded.seek(0)
                        decoded.truncate()
            else:
                raise ValueError(f"Unsupported HLS content encoding: {encoding}.")
            decoded.seek(0)
            yield decoded
