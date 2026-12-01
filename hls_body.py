"""Read a complete HTTP playlist before using any of its contents."""

from contextlib import contextmanager
import codecs
import gzip
from tempfile import SpooledTemporaryFile
import zlib


MAX_MANIFEST_BYTES = 2 * 1024 * 1024
BLOCK = 64 * 1024
SNIFF_BYTES = 8192


class ManifestTooLarge(ValueError):
    pass


def write_block(target, block, limit):
    if limit is not None and target.tell() + len(block) > limit:
        raise ManifestTooLarge("The HLS playlist exceeded the discovery size limit.")
    target.write(block)


def read_signature(response, wire, prefix, encoding, limit):
    gzip_stream = encoding in {"gzip", "x-gzip"}
    if encoding not in {"", "identity", "deflate", "gzip", "x-gzip"}:
        raise ValueError(f"Unsupported HLS content encoding: {encoding}.")
    block = prefix or response.read(SNIFF_BYTES)
    decoder = None
    if gzip_stream:
        decoder = zlib.decompressobj(zlib.MAX_WBITS | 16)
    elif encoding == "deflate":
        # Accept both the HTTP zlib wrapper and the common raw-deflate form.
        wrapped = len(block) >= 2 and block[0] & 15 == 8 and int.from_bytes(block[:2], "big") % 31 == 0
        decoder = zlib.decompressobj(zlib.MAX_WBITS if wrapped else -zlib.MAX_WBITS)
    sample = bytearray()
    while block:
        write_block(wire, block, limit)
        if decoder:
            while block:
                if decoder.eof:
                    if not gzip_stream:
                        raise ValueError("The deflate playlist contains trailing data.")
                    block = block.lstrip(b"\0")
                    if not block:
                        break
                    decoder = zlib.decompressobj(zlib.MAX_WBITS | 16)
                sample.extend(decoder.decompress(block, SNIFF_BYTES - len(sample)))
                if len(sample) == SNIFF_BYTES:
                    break
                block = decoder.unused_data
        else:
            sample.extend(block[:SNIFF_BYTES - len(sample)])
        signature = bytes(sample).removeprefix(codecs.BOM_UTF8).lstrip()
        if signature.startswith((b"#EXTM3U\r", b"#EXTM3U\n")):
            return
        if (len(sample) == SNIFF_BYTES
                or not (b"#EXTM3U".startswith(signature) or codecs.BOM_UTF8.startswith(signature))):
            break
        # A gzip header, an empty gzip member or sparse deflate output can
        # consume several wire blocks before the signature becomes available.
        block = response.read(SNIFF_BYTES)
    if not block and bytes(sample).removeprefix(codecs.BOM_UTF8).lstrip() == b"#EXTM3U":
        return
    raise ValueError("The response did not contain an HLS playlist.")


@contextmanager
def manifest_body(response, *, prefix=b"", limit=MAX_MANIFEST_BYTES):
    if response.status != 200:
        raise ValueError("The server returned only part of the HLS playlist.")
    encoding = response.headers.get("Content-Encoding", "identity").strip().lower()
    length = response.headers.get("Content-Length")
    with SpooledTemporaryFile(max_size=MAX_MANIFEST_BYTES) as wire:
        read_signature(response, wire, prefix, encoding, limit)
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
