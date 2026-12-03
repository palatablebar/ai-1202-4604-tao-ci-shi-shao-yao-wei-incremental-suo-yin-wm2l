"""通过 `python3 -m kilnslot` 触发陶瓷试烧窑位增量索引命令行入口。"""

from __future__ import annotations

import sys
from typing import Optional, Sequence

from kilnslot.cli import run_kln_cli


def invoke_kln_entrypoint(argv: Optional[Sequence[str]] = None) -> int:
    """包装 CLI 执行入口并规范化退出码。"""
    args = list(argv) if argv is not None else sys.argv[1:]
    try:
        code = run_kln_cli(args)
    except KeyboardInterrupt:
        return 130
    return int(code)


def main() -> None:
    """标准模块脚本主函数。"""
    status_code = invoke_kln_entrypoint()
    if status_code != 0:
        raise SystemExit(status_code)


if __name__ == "__main__":
    main()
