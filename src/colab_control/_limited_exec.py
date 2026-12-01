"""Execute one internal command with an inherited regular-file size limit.

The wrapper is a separate process so the threaded dashboard never changes its
own resource limits or relies on ``preexec_fn``.  The hard limit survives exec
and cannot be raised by the unprivileged child process.
"""
from __future__ import annotations

import os
import resource
import signal
import sys
from collections.abc import Sequence
from typing import NoReturn


def exec_with_file_limit(args: Sequence[str]) -> NoReturn:
    if len(args) < 2:
        raise ValueError('file limit and command are required')
    try:
        max_bytes = int(args[0])
    except (TypeError, ValueError) as exc:
        raise ValueError('file limit must be a positive integer') from exc
    if max_bytes < 1:
        raise ValueError('file limit must be a positive integer')
    command = list(args[1:])
    # EFBIG gives the CLI a normal write failure without producing a core file.
    # Ignored signal dispositions and both resource-limit values survive exec.
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    resource.setrlimit(resource.RLIMIT_FSIZE, (max_bytes, max_bytes))
    os.execvp(command[0], command)
    raise AssertionError('exec returned unexpectedly')


def main() -> None:
    exec_with_file_limit(sys.argv[1:])


if __name__ == '__main__':
    main()
