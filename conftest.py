import sys
import pathlib

# Ensure the project root is importable so `from app... import` works under pytest.
sys.path.insert(0, str(pathlib.Path(__file__).parent))
