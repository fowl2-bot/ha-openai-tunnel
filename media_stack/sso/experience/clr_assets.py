"""Dependency-free, conservative offline browser-asset audit of managed PE files.

A CLR assembly's metadata #Strings heap includes embedded resource names. This
checker rejects *any* name ending in JS/HTML, even if it is not registered in
the ManifestResource table. It does not prove that source code cannot generate
JS or alter Web pages: pair it with exact source attestation and runtime probes.
It never loads/executes a plugin or needs dotnet, Mono, Docker or network access.
"""
import re
import struct
from pathlib import Path


class ManagedAssemblyError(ValueError):
    pass


# JVM-style extensions are not included: this is specifically browser assets.
BROWSER_SUFFIX = re.compile(r'\.(?:js|mjs|html?|xhtml)$', re.IGNORECASE)


def metadata_strings(raw: bytes) -> tuple[str, ...]:
    """Read bounded CLR #Strings heap without executing code or native DLLs."""
    def u16(p):
        if p < 0 or p + 2 > len(raw):
            raise ManagedAssemblyError('Truncated managed assembly')
        return struct.unpack_from('<H', raw, p)[0]

    def u32(p):
        if p < 0 or p + 4 > len(raw):
            raise ManagedAssemblyError('Truncated managed assembly')
        return struct.unpack_from('<I', raw, p)[0]

    if len(raw) > 32 * 1024 * 1024 or len(raw) < 512 or raw[:2] != b'MZ':
        raise ManagedAssemblyError('Not a bounded PE executable')
    pe = u32(0x3c)
    if raw[pe:pe + 4] != b'PE\0\0':
        raise ManagedAssemblyError('Missing PE signature')
    coff = pe + 4
    count = u16(coff + 2)
    if count == 0 or count > 96:
        raise ManagedAssemblyError('Invalid PE section count')
    optional = coff + 20
    size = u16(coff + 16)
    magic = u16(optional)
    if magic not in (0x10b, 0x20b):
        raise ManagedAssemblyError('Unsupported PE optional header')
    directory = optional + (112 if magic == 0x20b else 96)
    if size < directory - optional + 15 * 8:
        raise ManagedAssemblyError('Missing CLR data directory')
    cli_rva = u32(directory + 14 * 8)
    if not cli_rva:
        raise ManagedAssemblyError('Native/non-CLR PE binary')
    sections = optional + size
    if sections + 40 * count > len(raw):
        raise ManagedAssemblyError('Truncated PE section table')

    def rva_file_offset(rva):
        for i in range(count):
            at = sections + i * 40
            virtual_size = u32(at + 8)
            virtual_address = u32(at + 12)
            raw_size = u32(at + 16)
            raw_offset = u32(at + 20)
            if virtual_address <= rva < virtual_address + min(virtual_size, raw_size):
                result = raw_offset + rva - virtual_address
                if result >= len(raw):
                    break
                return result
        raise ManagedAssemblyError('CLR metadata RVA not backed by PE data')

    cli = rva_file_offset(cli_rva)
    metadata = rva_file_offset(u32(cli + 8))
    if raw[metadata:metadata + 4] != b'BSJB':
        raise ManagedAssemblyError('Invalid CLR metadata root')
    version_length = u32(metadata + 12)
    if version_length > 1024:
        raise ManagedAssemblyError('Oversized CLR metadata version')
    stream_header = metadata + 16 + (version_length + 3 & ~3)
    stream_count = u16(stream_header + 2)
    if not 1 <= stream_count <= 16:
        raise ManagedAssemblyError('Unexpected CLR metadata streams')
    position = stream_header + 4
    strings = None
    for _ in range(stream_count):
        stream_offset, stream_length = u32(position), u32(position + 4)
        start = position + 8
        terminator = raw.find(b'\0', start, min(start + 128, len(raw)))
        if terminator == -1:
            raise ManagedAssemblyError('Malformed CLR stream name')
        try:
            name = raw[start:terminator].decode('ascii')
        except UnicodeDecodeError:
            raise ManagedAssemblyError('Non-ASCII CLR stream header') from None
        position = start + (terminator - start + 1 + 3 & ~3)
        if stream_offset + stream_length > len(raw) - metadata:
            raise ManagedAssemblyError('CLR stream outside the assembly')
        if name == '#Strings':
            if strings is not None or stream_length > 8 * 1024 * 1024:
                raise ManagedAssemblyError('Unexpected CLR Strings heap')
            strings = raw[metadata + stream_offset:metadata + stream_offset + stream_length]
    if not strings or strings[0] != 0:
        raise ManagedAssemblyError('No valid CLR Strings heap')
    names = []
    for entry in strings.split(b'\0'):
        if not entry:
            continue
        try:
            names.append(entry.decode('utf-8', 'strict'))
        except UnicodeDecodeError:
            raise ManagedAssemblyError('Invalid CLR metadata string') from None
    return tuple(names)


def audit_server_only(raw: bytes, *, require_json=False):
    """Reject browser-asset metadata; return metadata JSON count for diagnostics."""
    names = metadata_strings(raw)
    forbidden = sorted({s for s in names if BROWSER_SUFFIX.search(s)})
    if forbidden:
        raise ManagedAssemblyError(
            f'Compiled assembly still contains {len(forbidden)} browser JS/HTML resource names')
    json_count = sum(s.lower().endswith('.json') for s in names)
    if require_json and json_count == 0:
        raise ManagedAssemblyError('Missing server-required embedded JSON resources')
    return {'metadata_strings': len(names), 'json_names': json_count}


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('assembly', type=Path)
    parser.add_argument('--require-json', action='store_true')
    args = parser.parse_args()
    try:
        if args.assembly.is_symlink() or not args.assembly.is_file():
            raise ManagedAssemblyError('Unsafe assembly input')
        result = audit_server_only(args.assembly.read_bytes(), require_json=args.require_json)
    except (ManagedAssemblyError, OSError) as exc:
        parser.exit(1, f'CLR browser-assets audit FAILED: {exc}\n')
    print('CLR browser-assets audit passed:', result)


if __name__ == '__main__':
    main()
