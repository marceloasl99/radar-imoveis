"""Compatibilidade: use `radar collect --all`. Mantido para scripts antigos."""
import subprocess
import sys

sys.exit(subprocess.call([sys.executable, "-m", "radar.cli", "collect", "--all", *sys.argv[1:]]))
