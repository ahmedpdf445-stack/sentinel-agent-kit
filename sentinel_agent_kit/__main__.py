"""python3 -m sentinel_agent_kit quoting | clinic"""

import sys

from . import clinic, quoting


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 1 or argv[0] not in ("quoting", "clinic"):
        print("usage: python3 -m sentinel_agent_kit {quoting|clinic}")
        return 2
    (quoting if argv[0] == "quoting" else clinic).main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
