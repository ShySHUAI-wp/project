#!/usr/bin/env python3
"""
导航 + 抓取 + 放置 串联脚本（一键跑完）。

前置条件（需先手动完成）：
  - 已用 wheelque_ws 建图并保存地图；
  - 已用「教导取放点」脚本或手动填写 task_config.yaml 中的 pick_pose / place_pose；
  - 导航已启动（ros2 launch wheeltec_nav2 ... map:=<你的地图>），且本机可访问 ROS2。

用法（在 lerobot 项目根目录）：
  python tests/dj_test_demo/run_nav_grasp_place.py [--config tests/dj_test_demo/task_config.yaml]
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
import yaml

# 项目根目录（tests/dj_test_demo 的上两级）
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
LEROBOT_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))


def load_config(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def pose_to_waypoint(pose: dict) -> dict:
    return {"x": float(pose["x"]), "y": float(pose["y"]), "yaw": float(pose.get("yaw", 0))}


def run_nav_to_pose(cfg: dict, pose: dict, label: str) -> bool:
    """用 wheelque_ws 的 nav_waypoints 脚本导航到单点。"""
    install = cfg["wheelque_ws_install"]
    scripts = cfg["wheelque_ws_scripts"]
    wp = pose_to_waypoint(pose)
    data = {"waypoints": [wp]}
    fd, path = tempfile.mkstemp(suffix=".yaml")
    try:
        with os.fdopen(fd, "w") as f:
            yaml.dump(data, f, default_flow_style=False, sort_keys=False)
        cmd = (
            f"source '{install}/setup.bash' && "
            f"python3 '{scripts}/nav_waypoints.py' '{path}' --single"
        )
        print(f"[run_nav_grasp_place] 导航到 {label}: x={wp['x']}, y={wp['y']}")
        ret = subprocess.run(["bash", "-c", cmd], env=os.environ, cwd=LEROBOT_ROOT)
        return ret.returncode == 0
    finally:
        os.unlink(path)


def run_lerobot_record(cfg: dict, phase: str) -> bool:
    """执行一次 lerobot-record（带 policy，1 episode）。phase 为 grasp 或 place。"""
    prefix = "grasp" if phase == "grasp" else "place"
    policy = cfg[f"{prefix}_policy_path"]
    repo = cfg[f"{prefix}_dataset_repo"]
    task = cfg[f"{prefix}_task"]
    timeout = int(cfg.get(f"{prefix}_timeout_sec", 50))
    # 若为相对路径，则相对于 lerobot 根目录
    if not os.path.isabs(policy):
        policy = os.path.join(LEROBOT_ROOT, policy)
    cmd = [
        "lerobot-record",
        "--robot.type=" + cfg.get("robot_type", "so100_follower"),
        "--robot.port=" + cfg.get("robot_port", "/dev/ttyACM0"),
        "--robot.cameras=" + cfg.get("cameras", "{}").strip().replace("\n", " "),
        "--robot.id=" + cfg.get("robot_id", "my_awesome_follower_arm"),
        "--display_data=false",
        "--dataset.repo_id=" + repo,
        "--dataset.num_episodes=1",
        "--dataset.single_task=" + task,
        "--dataset.push_to_hub=false",
        "--policy.path=" + policy,
    ]
    print(f"[run_nav_grasp_place] {phase}: 运行 lerobot-record (timeout={timeout}s)")
    try:
        subprocess.run(cmd, timeout=timeout, cwd=LEROBOT_ROOT, env=os.environ)
        return True
    except subprocess.TimeoutExpired as e:
        if getattr(e, "process", None):
            e.process.kill()
            e.process.wait()
        print(f"[run_nav_grasp_place] {phase} 超时被终止")
        return False
    except Exception as e:
        print(f"[run_nav_grasp_place] {phase} 异常: {e}")
        return False


def main():
    parser = argparse.ArgumentParser(description="导航到抓取点 → 抓取 → 导航到放置点 → 放置")
    parser.add_argument(
        "--config",
        default=os.path.join(SCRIPT_DIR, "task_config.yaml"),
        help="任务配置 YAML 路径",
    )
    parser.add_argument("--skip-grasp", action="store_true", help="仅做导航与放置，跳过抓取")
    parser.add_argument("--skip-place", action="store_true", help="仅做导航与抓取，跳过放置")
    args = parser.parse_args()

    if not os.path.isfile(args.config):
        print(f"未找到配置文件: {args.config}")
        print("请复制 task_config_example.yaml 为 task_config.yaml 并填写。")
        return 1

    cfg = load_config(args.config)
    if not cfg.get("pick_pose") or not cfg.get("place_pose"):
        print("请在配置中填写 pick_pose 与 place_pose（可用教导脚本生成）。")
        return 1

    # 1) 导航到抓取点
    if not run_nav_to_pose(cfg, cfg["pick_pose"], "抓取点"):
        print("导航到抓取点失败，退出")
        return 1
    time.sleep(1)

    # 2) 抓取
    if not args.skip_grasp:
        run_lerobot_record(cfg, "grasp")
        time.sleep(2)
    else:
        print("已跳过抓取（--skip-grasp）")

    # 3) 导航到放置点
    if not run_nav_to_pose(cfg, cfg["place_pose"], "放置点"):
        print("导航到放置点失败，退出")
        return 1
    time.sleep(1)

    # 4) 放置
    if not args.skip_place:
        run_lerobot_record(cfg, "place")
    else:
        print("已跳过放置（--skip-place）")

    print("[run_nav_grasp_place] 流程结束")
    return 0


if __name__ == "__main__":
    sys.exit(main())
