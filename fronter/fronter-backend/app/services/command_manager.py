"""
命令进程管理器

管理后台运行的命令进程，包括启动、停止、状态查询和输出捕获。
若设置环境变量 CONDA_ENV（如 lerobot），子进程将通过 conda run 在该环境中执行，
保证与当前后端进程是否在 conda 中启动无关，训练/采集等命令均使用指定环境。
"""

import asyncio
import logging
import os
import shlex
import signal
from typing import Dict, List, Optional
from datetime import datetime

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore

logger = logging.getLogger(__name__)

# 子进程使用的 conda 环境名，与后端启动方式解耦；未设置则直接执行命令（继承当前环境）
CONDA_ENV = os.environ.get("CONDA_ENV", "").strip()


class CommandProcess:
    """命令进程信息"""

    def __init__(self, command_id: str, command: str, process: asyncio.subprocess.Process):
        self.command_id = command_id
        self.command = command
        self.process = process
        self.status = "running"
        self.output_lines: List[str] = []
        self.start_time = datetime.now()
        self.end_time: Optional[datetime] = None
        self.exit_code: Optional[int] = None

    def add_output(self, line: str):
        """添加输出行"""
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.output_lines.append(f"[{timestamp}] {line}")

    def get_output(self, offset: int = 0, limit: int = 1000) -> List[str]:
        """获取输出行"""
        return self.output_lines[offset : offset + limit]

    def get_total_output_lines(self) -> int:
        """获取总输出行数"""
        return len(self.output_lines)


class CommandManager:
    """命令管理器"""

    def __init__(self):
        self.commands: Dict[str, CommandProcess] = {}
        self._output_tasks: Dict[str, asyncio.Task] = {}

    async def start_command(
        self,
        command_id: str,
        command: str,
        cwd: Optional[str] = None,
    ) -> CommandProcess:
        """
        启动命令进程

        Args:
            command_id: 命令ID
            command: 要执行的命令
            cwd: 子进程工作目录，未指定则继承当前进程 cwd

        Returns:
            CommandProcess: 命令进程对象
        """
        try:
            run_command = command
            if CONDA_ENV:
                # 保证子进程在指定 conda 环境中运行（如 lerobot），与后端是否 conda activate 无关
                run_command = (
                    f"conda run -n {shlex.quote(CONDA_ENV)} --no-capture-output "
                    f"bash -c {shlex.quote(command)}"
                )
                logger.info(f"Wrapping command in conda env {CONDA_ENV!r}: {run_command}")

            logger.info(f"Starting command {command_id}: {command}")

            cwd_str = str(cwd) if cwd is not None else None
            if cwd_str:
                logger.info(f"Command {command_id} cwd: {cwd_str}")

            # 创建子进程，使用 start_new_session 来创建新的进程组
            # 这样可以一次性终止所有子进程
            process = await asyncio.create_subprocess_shell(
                run_command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,  # 合并stderr到stdout
                stdin=asyncio.subprocess.PIPE,
                start_new_session=True,  # 关键：创建新的会话
                cwd=cwd_str,
            )

            # 创建命令进程对象
            cmd_process = CommandProcess(command_id, command, process)
            self.commands[command_id] = cmd_process

            # 启动输出捕获任务
            output_task = asyncio.create_task(self._capture_output(cmd_process))
            self._output_tasks[command_id] = output_task

            logger.info(f"Command {command_id} started with PID {process.pid}")
            return cmd_process

        except Exception as e:
            logger.error(f"Failed to start command {command_id}: {e}", exc_info=True)
            raise

    async def _capture_output(self, cmd_process: CommandProcess):
        """
        捕获进程输出

        Args:
            cmd_process: 命令进程对象
        """
        try:
            process = cmd_process.process

            # 读取stdout
            while True:
                line = await process.stdout.readline()
                if not line:
                    break

                line_str = line.decode("utf-8", errors="replace").rstrip()
                if line_str:
                    cmd_process.add_output(line_str)
                    logger.debug(f"[{cmd_process.command_id}] {line_str}")

            # 等待进程结束
            exit_code = await process.wait()
            cmd_process.exit_code = exit_code
            cmd_process.end_time = datetime.now()

            if exit_code == 0:
                cmd_process.status = "completed"
                cmd_process.add_output(f"✅ 命令执行成功，退出码: {exit_code}")
                logger.info(f"Command {cmd_process.command_id} completed successfully")
            else:
                cmd_process.status = "failed"
                cmd_process.add_output(f"❌ 命令执行失败，退出码: {exit_code}")
                logger.warning(
                    f"Command {cmd_process.command_id} failed with exit code {exit_code}"
                )

        except asyncio.CancelledError:
            logger.info(f"Output capture cancelled for command {cmd_process.command_id}")
            raise
        except Exception as e:
            cmd_process.status = "error"
            cmd_process.add_output(f"❌ 捕获输出时出错: {str(e)}")
            logger.error(f"Error capturing output for {cmd_process.command_id}: {e}", exc_info=True)

    def _kill_process_tree(self, pid: int, term_timeout: float = 3.0) -> None:
        """
        终止进程及其所有子进程（进程树），确保占用 GPU 的训练子进程被结束并释放显存。
        若未安装 psutil 则仅对当前进程组发 SIGTERM/SIGKILL。
        """
        if psutil is None:
            try:
                os.killpg(os.getpgid(pid), signal.SIGTERM)
            except (ProcessLookupError, OSError):
                pass
            return
        try:
            proc = psutil.Process(pid)
            children = proc.children(recursive=True)
            for c in children:
                try:
                    c.terminate()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            gone, alive = psutil.wait_procs(children, timeout=term_timeout)
            for p in alive:
                try:
                    p.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            try:
                proc.terminate()
                proc.wait(timeout=term_timeout)
            except (psutil.NoSuchProcess, psutil.TimeoutExpired):
                pass
            try:
                if proc.is_running():
                    proc.kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        except psutil.NoSuchProcess:
            pass
        except Exception as e:
            logger.warning(f"Kill process tree for pid {pid} failed: {e}")
            try:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            except (ProcessLookupError, OSError):
                pass

    async def stop_command(self, command_id: str) -> bool:
        """
        停止命令进程，并终止整棵进程树以释放 GPU 显存（训练子进程 lerobot-train 等）。
        """
        if command_id not in self.commands:
            logger.warning(f"Command {command_id} not found")
            return False

        cmd_process = self.commands[command_id]

        if cmd_process.status not in ["running"]:
            logger.info(f"Command {command_id} is not running (status: {cmd_process.status})")
            return False

        try:
            pid = cmd_process.process.pid
            logger.info(f"Stopping command {command_id} (PID: {pid}), killing process tree to free GPU")
            cmd_process.add_output(f"⏸️ 正在停止命令并释放 GPU (PID: {pid})...")

            # 先终止整棵进程树（含 conda run -> bash -> lerobot-train），确保 GPU 显存被释放
            await asyncio.to_thread(self._kill_process_tree, pid, 3.0)
            cmd_process.add_output("📤 已终止进程树（含训练子进程）")

            # 等待 asyncio 侧进程句柄结束，最多再等 3 秒
            try:
                await asyncio.wait_for(cmd_process.process.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                try:
                    await asyncio.to_thread(self._kill_process_tree, pid, 1.0)
                except Exception:
                    pass
                try:
                    await asyncio.wait_for(cmd_process.process.wait(), timeout=2.0)
                except asyncio.TimeoutError:
                    pass
            cmd_process.add_output("✅ 进程已停止，GPU 显存已释放")

            # 取消输出捕获任务
            if command_id in self._output_tasks:
                self._output_tasks[command_id].cancel()
                try:
                    await self._output_tasks[command_id]
                except asyncio.CancelledError:
                    pass
                del self._output_tasks[command_id]

            cmd_process.status = "stopped"
            cmd_process.end_time = datetime.now()
            cmd_process.add_output("⏹️ 命令已被停止")

            logger.info(f"Command {command_id} stopped successfully")
            return True

        except Exception as e:
            logger.error(f"Error stopping command {command_id}: {e}", exc_info=True)
            cmd_process.add_output(f"❌ 停止命令时出错: {str(e)}")
            return False

    async def emergency_hold_command(self, command_id: str) -> bool:
        """
        急停保持位：向遥操作子进程发送 SIGUSR1，子进程内 handler 将 hold_position_mode 置为 True，
        主循环下一拍用从动臂当前位置作为目标发给自己，机械臂立刻定住。不结束进程。
        调用接口：POST /api/commands/emergency-hold，请求体 {"commandId": "..."}。

        Args:
            command_id: 命令ID（当前遥操作会话的 commandId）

        Returns:
            bool: 是否成功发送信号（命令存在且为 running 时返回 True）
        """
        if command_id not in self.commands:
            logger.warning(f"Command {command_id} not found")
            return False

        cmd_process = self.commands[command_id]
        if cmd_process.status != "running":
            logger.info(f"Command {command_id} is not running (status: {cmd_process.status})")
            return False

        try:
            pid = cmd_process.process.pid
            logger.info(f"Emergency hold for command {command_id} (PID: {pid}), sending SIGUSR1")
            # 与 stop 一致：向进程组发信号，子进程（lerobot-teleoperate）会收到 SIGUSR1
            os.killpg(os.getpgid(pid), signal.SIGUSR1)
            cmd_process.add_output("🛑 已发送急停信号（保持当前位置）")
            return True
        except ProcessLookupError:
            logger.info(f"Process {pid} already terminated")
            return False
        except Exception as e:
            logger.error(f"Error sending emergency hold to {command_id}: {e}", exc_info=True)
            return False

    def get_command_status(self, command_id: str) -> Optional[Dict]:
        """
        获取命令状态

        Args:
            command_id: 命令ID

        Returns:
            Dict: 命令状态信息
        """
        if command_id not in self.commands:
            return None

        cmd_process = self.commands[command_id]

        return {
            "commandId": command_id,
            "status": cmd_process.status,
            "command": cmd_process.command,
            "startTime": cmd_process.start_time.isoformat(),
            "endTime": cmd_process.end_time.isoformat() if cmd_process.end_time else None,
            "exitCode": cmd_process.exit_code,
            "pid": cmd_process.process.pid if cmd_process.process else None,
            "outputLines": cmd_process.get_total_output_lines(),
        }

    def get_command_output(
        self, command_id: str, offset: int = 0, limit: int = 1000
    ) -> Optional[Dict]:
        """
        获取命令输出

        Args:
            command_id: 命令ID
            offset: 起始行号
            limit: 最大行数

        Returns:
            Dict: 输出信息
        """
        if command_id not in self.commands:
            return None

        cmd_process = self.commands[command_id]
        lines = cmd_process.get_output(offset, limit)
        total = cmd_process.get_total_output_lines()

        return {
            "commandId": command_id,
            "lines": lines,
            "total": total,
            "offset": offset,
            "limit": limit,
        }

    def list_commands(self) -> List[Dict]:
        """列出所有命令"""
        return [self.get_command_status(cmd_id) for cmd_id in self.commands.keys()]

    async def cleanup_finished_commands(self, keep_last_n: int = 10):
        """
        清理已完成的命令，保留最近N个

        Args:
            keep_last_n: 保留的命令数量
        """
        finished_commands = [
            cmd_id
            for cmd_id, cmd_proc in self.commands.items()
            if cmd_proc.status in ["completed", "failed", "stopped", "error"]
        ]

        if len(finished_commands) > keep_last_n:
            # 按结束时间排序
            finished_commands.sort(
                key=lambda cmd_id: self.commands[cmd_id].end_time or datetime.min
            )

            # 删除最旧的命令
            for cmd_id in finished_commands[:-keep_last_n]:
                logger.info(f"Cleaning up old command {cmd_id}")
                del self.commands[cmd_id]
                if cmd_id in self._output_tasks:
                    del self._output_tasks[cmd_id]


# 全局命令管理器实例
command_manager = CommandManager()