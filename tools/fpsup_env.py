"""Shared environment resolution for building Loader v4 plugins against ijigen/fpSup.

Resolves external dependencies without vendoring fpSup internals or hardcoding
personal workspace paths:
  - FPSUP_ROOT: checkout of https://github.com/ijigen/fpSup (containing fpSup/loader-v4
    and fpSup/fp_usb_shell)
  - FP_ROM: user-supplied SIGMA fp Ver. 5.02 decompressed main firmware image
    (49,245,696+ bytes, SHA-256 of first 49,245,696 B verified by each builder)
  - PEER_BIN_DIR: optional os.pathsep-separated extra directories of .BIN files to
    audit for hook/sup_id collisions
"""
from __future__ import annotations

import os
import pathlib


def find_fpsup_root(repo_root: pathlib.Path) -> pathlib.Path:
    """Locate an external ijigen/fpSup checkout containing Loader v4 tooling."""
    env = os.environ.get('FPSUP_ROOT', '').strip()
    if env:
        p = pathlib.Path(env).expanduser().resolve()
        if (p / 'fpSup' / 'loader-v4').is_dir() and (p / 'fpSup' / 'fp_usb_shell').is_dir():
            return p
        raise RuntimeError(
            f'FPSUP_ROOT={p} does not contain fpSup/loader-v4 and fpSup/fp_usb_shell. '
            'Clone https://github.com/ijigen/fpSup and run: '
            'export FPSUP_ROOT=/path/to/ijigen-fpSup'
        )

    candidates = (
        repo_root.parent / 'fpSup-fork',
        repo_root.parent / 'fpSup',
        repo_root / 'third_party' / 'fpSup',
    )
    for c in candidates:
        if (c / 'fpSup' / 'loader-v4').is_dir() and (c / 'fpSup' / 'fp_usb_shell').is_dir():
            return c.resolve()

    raise RuntimeError(
        'Could not locate an ijigen/fpSup checkout (needed for fpSup/loader-v4 and '
        'fpSup/fp_usb_shell). Clone https://github.com/ijigen/fpSup and set:\n'
        '  export FPSUP_ROOT=/path/to/ijigen-fpSup'
    )


def find_rom(repo_root: pathlib.Path, fpsup_root: pathlib.Path) -> pathlib.Path:
    """Locate the user-supplied SIGMA fp Ver. 5.02 decompressed main firmware image."""
    env = os.environ.get('FP_ROM', '').strip()
    if env:
        return pathlib.Path(env).expanduser().resolve()

    candidates = (
        fpsup_root / 'out' / 'MAIN_c0000000.bin',
        repo_root / 'out' / 'MAIN_c0000000.bin',
        repo_root.parent / 'sec0_main.decompressed',
        repo_root.parent / 'out' / 'MAIN_c0000000.bin',
    )
    for c in candidates:
        if c.is_file():
            return c.resolve()

    return candidates[0]


def find_peer_bin_dirs(repo_root: pathlib.Path, fpsup_root: pathlib.Path) -> tuple[pathlib.Path, ...]:
    """Collect existing plugin release directories for hook collision auditing."""
    dirs: list[pathlib.Path] = []
    seen: set[pathlib.Path] = set()

    def _add(path: pathlib.Path) -> None:
        if path.is_dir():
            rp = path.resolve()
            if rp not in seen:
                seen.add(rp)
                dirs.append(rp)

    plugins_dir = repo_root / 'plugins'
    if plugins_dir.is_dir():
        for rel in sorted(plugins_dir.glob('*/release')):
            _add(rel)

    _add(fpsup_root / 'fpSup' / 'releases')
    _add(fpsup_root / 'fpSup' / 'tools' / 'merge-v4' / 'inputs')

    extra = os.environ.get('PEER_BIN_DIR', '').strip()
    if extra:
        for part in extra.split(os.pathsep):
            if part.strip():
                _add(pathlib.Path(part.strip()).expanduser())

    return tuple(dirs)
