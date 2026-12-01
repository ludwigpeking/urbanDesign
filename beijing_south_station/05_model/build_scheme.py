"""Build the USD model, specification sheet and plan drawings from a sketch.

Usage:
  python 05_model/build_scheme.py                 existing station only
  python 05_model/build_scheme.py <sketch_name>   proposal sketch from 04_sketchboard/sketches/
  add --rebuild-context to regenerate usd/context.usdc
"""

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent.parent))

from station_toolkit import scheme_build  # noqa: E402


def main():
    arguments = [argument for argument in sys.argv[1:] if not argument.startswith("--")]
    sketch_name = arguments[0] if arguments else None
    outputs = scheme_build.build_scheme(sketch_name, rebuild_context="--rebuild-context" in sys.argv)
    print(json.dumps(outputs, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
