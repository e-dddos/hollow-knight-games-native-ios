#!/bin/bash
# Build the iOS app from your Steam copy of Hollow Knight. Runs the same setup
# as build_silksong.sh (Python and Ruby dependencies), then the interactive
# build for Hollow Knight. Options: --yes accepts every default and remembered answer.
exec "$(dirname "$0")/build_silksong.sh" --game hollow-knight "$@"
