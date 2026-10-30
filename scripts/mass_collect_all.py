"""Compatibilidade: use `radar collect --all --limit N`. Mantido para scripts antigos."""
import subprocess
import sys

limit = sys.argv[1] if len(sys.argv) > 1 else "100"
sys.exit(subprocess.call([sys.executable, "-m", "radar.cli", "collect", "--all", "--limit", limit]))
