"""uv run python -m dummy_data [folder]   (default folder: .data)"""

import sys
from pathlib import Path

from dummy_data import make_all

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    for path in make_all(Path(args[0]) if args else Path(".data")):
        print(path)
