#!/bin/bash
# Build the iOS app from your Steam copy of Silksong (build_hollow_knight.sh
# runs this for Hollow Knight). Sets up Python and Ruby
# dependencies, then asks only for what it cannot find and runs every step.
# Options: --yes accepts every default and remembered answer.
set -eo pipefail
cd "$(dirname "$0")"

if [[ "$(uname)" != Darwin ]]; then
  echo "This build needs a Mac with Xcode." >&2
  exit 1
fi

# Reuse an existing environment (venv or .venv); otherwise create .venv.
if [[ -x venv/bin/python ]]; then
  env=venv
elif [[ -x .venv/bin/python ]]; then
  env=.venv
else
  python=
  for candidate in python3.12 python3.13 python3.14 python3 python3.11 python3.10; do
    if command -v "$candidate" >/dev/null &&
       "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then
      python=$candidate
      break
    fi
  done
  if [[ -z $python ]]; then
    echo "Python 3.10 or newer is needed (3.12 recommended)." >&2
    exit 1
  fi
  echo "Creating the Python environment in .venv"
  "$python" -m venv .venv
  env=.venv
fi
py="$PWD/$env/bin/python"

# Install Python packages only when requirements.txt changed.
stamp="$env/.silksong-requirements"
wanted=$(shasum -a 256 requirements.txt | cut -d' ' -f1)
if [[ ! -f $stamp || "$(cat "$stamp")" != "$wanted" ]]; then
  echo "Installing Python packages"
  "$py" -m pip install --disable-pip-version-check -q -r requirements.txt
  echo "$wanted" > "$stamp"
fi

if ! ruby -e "gem 'xcodeproj', '=1.27.0'" 2>/dev/null; then
  echo "Installing the xcodeproj Ruby gem"
  gem install xcodeproj -v 1.27.0 --no-document --user-install
fi

exec "$py" build.py all "$@"
