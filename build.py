#!/usr/bin/env python3
"""Build a personal native iOS program from locally supplied game files."""
import argparse
import os
from pathlib import Path
import sys

from scripts.common import APP_VERSION, BUILD_NUMBER
from scripts.games import GAMES


def main():
    if not __debug__:
        raise SystemExit('Run Python without -O: conversion assertions are required.')
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    resources = commands.add_parser('resources', help="Convert the game's textures to ASTC (Silksong: the Documents resource pack)")
    resources.add_argument('--game-data', type=Path, required=True)
    resources.add_argument('--output', type=Path, required=True)
    resources.add_argument('--jobs', type=int, choices=range(1, 9), default=2)
    resources.add_argument('--refresh', action='store_true', help='Reconvert instead of resuming local outputs')
    prepare = commands.add_parser('prepare', help='Generate a complete, portable native build directory')
    prepare.add_argument('--game-data', type=Path, required=True)
    prepare.add_argument('--unity-data', type=Path, required=True)
    prepare.add_argument('--input-system', type=Path, required=True, help='Official Input System 1.14.2 package directory')
    prepare.add_argument('--resources', type=Path, required=True, help='The folder made by build.py resources')
    prepare.add_argument('--output', type=Path, required=True)
    prepare.add_argument('--bundle-id', required=True)
    prepare.add_argument('--app-name', help="Build metadata label (default: the game's English title); "
                         'home screen uses localized original titles')
    prepare.add_argument('--version', default=APP_VERSION)
    prepare.add_argument('--build-number', default=BUILD_NUMBER)
    prepare.add_argument('--diagnostics', action='store_true', help='Default diagnostic settings on; users can change them in iPadOS Settings')
    prepare.add_argument('--metal-hud', action='store_true', help='Default native HUD on; users can change it in iPadOS Settings')
    native = commands.add_parser('native', help='Compile and package the prepared project on macOS')
    native.add_argument('--work', type=Path, required=True)
    native.add_argument('--jobs', type=int, choices=range(1, 33), default=min(32, os.cpu_count() or 6))
    archive = commands.add_parser('resource-zip', help='Package already converted resources for Files import')
    archive.add_argument('--resources', type=Path, required=True)
    archive.add_argument('--output', type=Path, required=True)
    everything = commands.add_parser('all', help='Interactive: find the game and tools, then run every step')
    everything.add_argument('--yes', action='store_true', help='Accept every default and remembered answer without asking')
    everything.add_argument('--game', choices=sorted(GAMES), default='silksong',
                            help='The game to build (build_hollow_knight.sh passes hollow-knight)')
    args = parser.parse_args()
    try:
        if args.command == 'all':
            from scripts.wizard import build_all
            build_all(args)
        elif args.command == 'resources':
            from scripts.resources import prepare_resources
            prepare_resources(args)
        elif args.command == 'prepare':
            from scripts.prepare import prepare
            prepare(args)
        elif args.command == 'native':
            from scripts.native import build_native
            build_native(args)
        else:
            from scripts.resources import zip_resources
            zip_resources(args)
    except (OSError, ValueError, RuntimeError, AssertionError) as ex:
        print(f'Build stopped: {ex}', file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        print('\nBuild cancelled.', file=sys.stderr)
        return 130
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
