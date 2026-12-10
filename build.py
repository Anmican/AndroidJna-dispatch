#!/usr/bin/env python3
"""Fetch JNA AAR from Maven Central, verify ELF64 metadata, and package Android dispatch library."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import struct
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / '.cache'

ABI = 'arm64-v8a'
MIN_ANDROID_API = 29
ARTIFACT = 'net.java.dev.jna:jna'
LIBRARY_NAME = 'libjnidispatch.so'
MAVEN_BASE = 'https://repo1.maven.org/maven2/net/java/dev/jna/jna'
LICENSES = ('LICENSE', 'AL2.0', 'LGPL2.1')

SHA256_RE = re.compile(r'^[a-f0-9]{64}$')


def digest_bytes(data):
    return hashlib.sha256(data).hexdigest()


def digest_file(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fetch_aar(config, offline):
    version = config['version']
    expected_sha256 = config['aarSha256']
    if not SHA256_RE.match(expected_sha256):
        raise RuntimeError('Invalid aarSha256 in build-manifest.json')
    CACHE.mkdir(parents=True, exist_ok=True)
    archive = CACHE / f'jna-{version}.aar'
    if archive.is_file() and digest_file(archive) == expected_sha256:
        return archive
    if offline:
        raise RuntimeError('Cached JNA AAR missing or SHA-256 mismatch in offline mode: ' + str(archive))
    url = f'{MAVEN_BASE}/{version}/jna-{version}.aar'
    print('Downloading', url, flush=True)
    staging = archive.with_suffix('.download')
    with urllib.request.urlopen(url, timeout=180) as response, staging.open('wb') as out:
        shutil.copyfileobj(response, out)
    actual = digest_file(staging)
    if actual != expected_sha256:
        staging.unlink(missing_ok=True)
        raise RuntimeError(f'SHA-256 mismatch for {url}: expected {expected_sha256}, got {actual}')
    staging.replace(archive)
    return archive


def inspect_elf64_aarch64(data):
    if len(data) < 64 or data[:4] != b'\x7fELF':
        raise RuntimeError(f'{LIBRARY_NAME}: not an ELF binary')
    if data[4] != 2 or data[5] != 1:
        raise RuntimeError(f'{LIBRARY_NAME}: expected little-endian ELF64')
    e_type, e_machine = struct.unpack_from('<HH', data, 16)
    if e_type != 3:
        raise RuntimeError(f'{LIBRARY_NAME}: expected ET_DYN shared object, got e_type={e_type}')
    if e_machine != 0xb7:
        raise RuntimeError(f'{LIBRARY_NAME}: expected EM_AARCH64 (0xb7), got e_machine={hex(e_machine)}')

    e_phoff = struct.unpack_from('<Q', data, 32)[0]
    e_phentsize, e_phnum = struct.unpack_from('<HH', data, 54)
    if e_phentsize < 56 or e_phoff + e_phentsize * e_phnum > len(data):
        raise RuntimeError(f'{LIBRARY_NAME}: invalid ELF64 program header table')

    alignments = []
    for index in range(e_phnum):
        offset = e_phoff + index * e_phentsize
        p_type = struct.unpack_from('<I', data, offset)[0]
        if p_type == 1:  # PT_LOAD
            p_align = struct.unpack_from('<Q', data, offset + 48)[0]
            alignments.append(p_align)
    if not alignments:
        raise RuntimeError(f'{LIBRARY_NAME}: no PT_LOAD segments found')
    min_align = min(alignments)
    print(f'Verified {LIBRARY_NAME}: ELF64 AArch64 ET_DYN, min PT_LOAD p_align={min_align}', flush=True)
    if min_align < 16384:
        raise RuntimeError(f'{LIBRARY_NAME}: ELF segment alignment below 16 KiB ({min_align})')
    return min_align


def resolve_replaces(config):
    replaces = config.get('replaces')
    if replaces is None:
        return None
    if not isinstance(replaces, dict):
        raise RuntimeError('replaces must be an object')
    hashes = replaces.get('sha256')
    reason = replaces.get('reason')
    if not isinstance(hashes, list) or not hashes or not all(isinstance(h, str) and SHA256_RE.match(h) for h in hashes):
        raise RuntimeError('replaces.sha256 must be a non-empty list of lowercase 64-char SHA-256 hex digests')
    if not isinstance(reason, str) or not reason.strip():
        raise RuntimeError('replaces.reason must be a non-empty string')
    return {'sha256': hashes, 'reason': reason}


def package_dispatch(config, aar_path):
    version = config['version']
    compatible_versions = config['compatibleVersions']
    if not isinstance(compatible_versions, list) or not compatible_versions:
        raise RuntimeError('compatibleVersions must be a non-empty list')

    with zipfile.ZipFile(aar_path) as aar:
        library = aar.read(f'jni/{ABI}/{LIBRARY_NAME}')
        classes_bytes = aar.read('classes.jar')

    inspect_elf64_aarch64(library)
    library_sha256 = digest_bytes(library)

    entry = {
        'name': f'JNA {version}',
        'artifact': ARTIFACT,
        'path': f'{ABI}/{LIBRARY_NAME}',
        'compatibleVersions': compatible_versions,
        'size': len(library),
        'sha256': library_sha256,
    }
    replaces = resolve_replaces(config)
    if replaces is not None:
        entry['replaces'] = replaces

    manifest = {
        'schemaVersion': 1,
        'abi': ABI,
        'minAndroidApi': MIN_ANDROID_API,
        'libraries': [entry],
    }

    dist = ROOT / 'dist'
    if dist.exists():
        shutil.rmtree(dist)
    dist.mkdir(parents=True)

    manifest_text = json.dumps(manifest, indent=2) + '\n'
    manifest_path = dist / 'manifest.json'
    manifest_path.write_text(manifest_text, encoding='utf-8')

    package = dist / f'jna-{version}-android-arm64.zip'
    with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as archive, zipfile.ZipFile(io.BytesIO(classes_bytes)) as jar:
        archive.writestr('manifest.json', manifest_text)
        archive.writestr(f'{ABI}/{LIBRARY_NAME}', library)
        for notice in LICENSES:
            archive.writestr('licenses/jna/' + notice, jar.read('META-INF/' + notice))

    (dist / 'SHA256SUMS').write_text(
        f'{digest_file(package)}  {package.name}\n',
        encoding='utf-8',
    )
    print('Package:', package, flush=True)
    return package


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fetch-only', action='store_true')
    parser.add_argument('--offline', action='store_true', help='Use previously cached JNA AAR')
    args = parser.parse_args()

    config = json.loads((ROOT / 'build-manifest.json').read_text(encoding='utf-8'))
    aar_path = fetch_aar(config, offline=args.offline)
    if args.fetch_only:
        return
    package_dispatch(config, aar_path)


if __name__ == '__main__':
    main()
