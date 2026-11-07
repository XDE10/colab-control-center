from __future__ import annotations

import argparse
import sys
from .server import serve


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == 'train':
        p = argparse.ArgumentParser(description='监控通过后启动 Colab 训练（WSL 脚本）')
        p.add_argument('-s', '--session', required=True)
        p.add_argument('-f', '--file', required=True)
        p.add_argument('--expected-vm', default='', help=argparse.SUPPRESS)
        args = p.parse_args(sys.argv[2:])
        from .backend import ColabBackend, CliError, SubprocessRunner
        from .workspace import local_path
        import subprocess
        import hashlib
        try:
            target = local_path(args.file)
            if not target.is_file() or target.suffix != '.py':
                raise ValueError('请选择 ~/projects 下的 .py 文件')
            backend = ColabBackend()
            matches = [s for s in backend.sessions() if s.manageable and s.name == args.session]
            if len(matches) != 1:
                raise CliError('找不到当前活动会话')
            session = matches[0]
            if args.expected_vm and hashlib.sha256(session.endpoint.encode()).hexdigest() != args.expected_vm:
                raise CliError('会话 VM 已变化；拒绝在新实例中运行旧任务')
            session_status = backend.status(session.name)
            if session_status and session_status.status.upper().startswith('BUSY'):
                raise CliError('会话正在执行其他任务，拒绝叠加启动训练')
            print('正在确认连续两份有效的 GPU/内存/磁盘监控采样...', flush=True)
            backend.monitor_preflight(session.name, session.hardware)
            if not any(s.name == session.name and s.endpoint == session.endpoint for s in backend.sessions()):
                raise CliError('会话在监控检查期间发生变化，已取消启动')
            status_after = backend.status(session.name)
            if status_after and status_after.status.upper().startswith('BUSY'):
                raise CliError('训练启动前发现会话忙碌，已取消启动')
            print('监控检查通过，启动训练。stdout/stderr 将实时输出在此训练终端。', flush=True)
            binary = SubprocessRunner().binary
            completed = subprocess.run([binary, 'exec', '-s', session.name, '-f', str(target)], check=False)
            raise SystemExit(completed.returncode)
        except (CliError, ValueError, OSError) as exc:
            p.exit(1, '训练已阻止：' + str(exc) + '\n')
    parser = argparse.ArgumentParser(description="Colab CLI 本地可视化控制台")
    parser.add_argument("--demo", action="store_true", help="使用完全离线的演示数据")
    parser.add_argument("--install-claude-font", action="store_true", help="从 Anthropic 官方站点下载字体到本机（不含在安装包中）")
    parser.add_argument("--port", type=int, default=0, help="监听端口（默认自动分配）")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()
    if args.install_claude_font:
        from .fonts import install_anthropic_sans
        try:
            where, msg = install_anthropic_sans()
        except Exception as exc:
            parser.exit(1, str(exc) + "\n")
        print(msg + "\n保存位置：" + str(where))
        return
    serve(demo=args.demo, port=args.port, open_browser=not args.no_browser)


if __name__ == "__main__":
    main()
