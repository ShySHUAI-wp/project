#!/usr/bin/env python
"""
演示脚本：在子进程中依次运行两条 lerobot-record 命令。
- 第一条运行完后进行清理和终结，再启动第二条；
- 每条若超过 40 秒未结束则手动终结该进程；
- 第二条同样：运行完后清理终结，超过 40s 则手动终结。

用法（在项目根目录下）：
  python tests/dj_test_demo/run_record_demo.py
或：
  pytest tests/dj_test_demo/run_record_demo.py -s  # -s 以看到打印
"""

import subprocess
import sys
import time
from typing import List

# 单条命令最长运行时间（秒），超时则终止
TIMEOUT_SEC = 50

# 相机参数字符串（两条命令共用）
CAMERAS = (
    "{ front: {type: opencv, index_or_path: 2, width: 640, height: 480, fps: 30, fourcc: \"MJPG\"},"
    "   side: {type: opencv, index_or_path: 4, width: 640, height: 480, fps: 30, fourcc: \"MJPG\"}}"
)


def run_record(args: List[str]) -> bool:
    """
    在子进程中执行 lerobot-record，若超过 TIMEOUT_SEC 秒未结束则 kill 子进程。
    返回 True 表示正常结束，False 表示超时被终止。
    """
    cmd_str = " ".join(args)
    print(f"[run_record_demo] 执行: {cmd_str[:120]}...")
    try:
        result = subprocess.run(
            args,
            timeout=TIMEOUT_SEC,
        )
        print(f"[run_record_demo] 进程正常结束，退出码: {result.returncode}")
        return True
    except subprocess.TimeoutExpired as e:
        proc = getattr(e, "process", None)
        if proc is not None:
            print(f"[run_record_demo] 超过 {TIMEOUT_SEC} 秒未结束，手动结束进程 (PID={proc.pid})")
            proc.kill()
            proc.wait()
        else:
            print(f"[run_record_demo] 超过 {TIMEOUT_SEC} 秒未结束，进程已由 run() 终止")
        return False


def cleanup_after_record():
    """
    第一条/第二条 lerobot-record 进程结束后调用：等待串口与相机释放，避免下一条命令占不到设备。
    """
    print("[run_record_demo] 清理并终结：等待资源释放...")
    time.sleep(2)
    print("[run_record_demo] 清理完成，可启动下一条录制。")


def main():
    # 第一条：repo_id=anno/eval_dj_test5，policy=act_so100_test1
    cmd1 = [
        "lerobot-record",
        "--robot.type=so100_follower",
        "--robot.port=/dev/ttyACM0",
        f"--robot.cameras={CAMERAS}",
        "--robot.id=my_awesome_follower_arm",
        "--display_data=false",
        "--dataset.repo_id=anno/eval_dj_test5",
        "--dataset.num_episodes=1",
        '--dataset.single_task=Put lego brick into the transparent box',
        "--dataset.push_to_hub=false",
        "--policy.path=outputs/train/act_so100_test1/checkpoints/last/pretrained_model",
    ]
    ok1 = run_record(cmd1)
    cleanup_after_record()

    # 第二条：repo_id=anno/eval_dj_Put_the_orange_cube_...，policy=act_so100_Put_the_orange_cube_...
    cmd2 = [
        "lerobot-record",
        "--robot.type=so100_follower",
        "--robot.port=/dev/ttyACM0",
        f"--robot.cameras={CAMERAS}",
        "--robot.id=my_awesome_follower_arm",
        "--display_data=false",
        "--dataset.repo_id=anno/eval_dj_Put_the_orange_cube_from_the_red_target_on_the_table_back_to_the_white_plate",
        "--dataset.num_episodes=1",
        '--dataset.single_task=Put lego brick into the transparent box',
        "--dataset.push_to_hub=false",
        "--policy.path=outputs/train/act_so100_Put_the_orange_cube_from_the_red_target_on_the_table_back_to_the_white_plate/checkpoints/last/pretrained_model",
    ]
    ok2 = run_record(cmd2)
    cleanup_after_record()

    print("[run_record_demo] 两条命令均已完成（或已超时终止）")
    print(f"  第一条: {'正常结束' if ok1 else '超时终止'}")
    print(f"  第二条: {'正常结束' if ok2 else '超时终止'}")
    return 0 if (ok1 and ok2) else 1


if __name__ == "__main__":
    sys.exit(main())
