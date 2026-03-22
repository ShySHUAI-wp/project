"""
本地校准目录：校准文件统一保存到项目下的 calibration/ 文件夹，不再使用 ~/.cache。
- 路径：<项目根目录>/calibration/robots/<arm_type>/<arm_id>.json 与 calibration/teleoperators/...
- 新校准会覆盖同 arm_type + arm_id 的已有文件。
- 遥操/校准流程均从该目录读取配置。
"""
from pathlib import Path

# 项目根目录：从 app/utils/calibration_paths.py -> utils -> app -> fronter-backend -> fronter -> lerobot_cobot_front-main
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent

# 本地校准根目录，所有校准文件存于此
LOCAL_CALIBRATION_ROOT = _PROJECT_ROOT / "calibration"

# 子目录
LOCAL_CALIBRATION_ROBOTS = LOCAL_CALIBRATION_ROOT / "robots"
LOCAL_CALIBRATION_TELEOPERATORS = LOCAL_CALIBRATION_ROOT / "teleoperators"


def get_robot_calibration_dir(arm_type: str) -> Path:
    """机器人校准目录，例如 calibration/robots/so101_follower"""
    d = LOCAL_CALIBRATION_ROBOTS / arm_type
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_teleoperator_calibration_dir(arm_type: str) -> Path:
    """遥操器校准目录，例如 calibration/teleoperators/so101_leader"""
    d = LOCAL_CALIBRATION_TELEOPERATORS / arm_type
    d.mkdir(parents=True, exist_ok=True)
    return d


def get_calibration_file_path(arm_type: str, arm_id: str) -> Path:
    """校准文件路径。新校准保存时覆盖该路径。"""
    if "leader" in arm_type:
        base = LOCAL_CALIBRATION_TELEOPERATORS / arm_type
    else:
        base = LOCAL_CALIBRATION_ROBOTS / arm_type
    base.mkdir(parents=True, exist_ok=True)
    return base / f"{arm_id}.json"
