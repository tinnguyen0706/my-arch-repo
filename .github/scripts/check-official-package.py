#!/usr/bin/env python3
import argparse
from io import BytesIO
import re
import tarfile
from urllib.request import Request, urlopen


def repository_package_version(database: bytes, package_name: str) -> str:
    with tarfile.open(fileobj=BytesIO(database), mode='r:*') as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith('/desc'):
                continue
            stream = archive.extractfile(member)
            if stream is None:
                continue
            fields = re.findall(r'^%([A-Z]+)%\n(.*?)(?=\n\n|\Z)', stream.read().decode(), re.M | re.S)
            metadata = dict(fields)
            if metadata.get('NAME') == package_name and 'VERSION' in metadata:
                return metadata['VERSION'].strip()
    raise ValueError(f'{package_name} not found in repository database')


def official_update(current_pkgver: str, current_pkgrel: int, official_version: str) -> tuple[str, int] | None:
    match = re.fullmatch(r'(.+)-([0-9]+)', official_version)
    if match is None:
        return None
    official_pkgver, official_pkgrel = match.group(1), int(match.group(2))
    if (official_pkgver, official_pkgrel) == (current_pkgver, current_pkgrel):
        return None
    return official_pkgver, official_pkgrel


def main() -> None:
    parser = argparse.ArgumentParser(description='Read the package version published in an official Arch repository.')
    parser.add_argument('repo_url')
    parser.add_argument('package_name')
    parser.add_argument('pkgver')
    parser.add_argument('upstream_pkgrel', type=int)
    args = parser.parse_args()

    request = Request(args.repo_url.rstrip('/') + f'/{args.package_name}.db', headers={'User-Agent': 'my-arch-repo-sync'})
    with urlopen(request, timeout=30) as response:
        database = response.read(64 * 1024 * 1024 + 1)
    if len(database) > 64 * 1024 * 1024:
        raise ValueError('repository database exceeds 64 MiB')
    version = repository_package_version(database, args.package_name)
    update = official_update(args.pkgver, args.upstream_pkgrel, version)
    if update is not None:
        print(f'{update[0]}\t{update[1]}')


if __name__ == '__main__':
    main()
