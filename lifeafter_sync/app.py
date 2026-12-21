from __future__ import annotations

import argparse
import sys

from . import __version__, winapi


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="LifeAfterSync",
        description="明日之后多开同步器（本机键鼠窗口输入同步）",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--mock-lab",
        action="store_true",
        help="只打开 3 个本地安全测试窗口，不启动同步器界面",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    winapi.enable_dpi_awareness()
    if args.mock_lab:
        from .mocklab import run_lab

        return run_lab()
    from .ui import run_app

    return run_app()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

