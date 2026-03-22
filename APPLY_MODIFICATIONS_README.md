# 修改复现说明（在新项目上按此文档重新应用所有修改）

本文档面向**与 lerobot_cobot_front-main 目录结构完全一致、但尚未集成本批修改**的新项目。按下列路径与要点逐项修改即可复现全部功能。

**前置条件**：项目根目录与 `lerobot_cobot_front-main` 一致（含 `fronter/`、`src/lerobot/` 等），且后端为 FastAPI、前端可调用 `/api/commands/*`。

---

## 一、修改总览与依赖关系

### 1.1 功能模块

| 模块 | 说明 | 涉及路径（见下） |
|------|------|------------------|
| **急停/泄力** | 遥操子进程响应 SIGUSR1（急停）、SIGTERM（泄力） | 遥操脚本、commands、command_manager |
| **校准本地化** | 校准保存/加载使用项目下 `calibration/` | calibration_paths、calibrate、commands、record |
| **首帧插值** | 首帧用 `gradual_move_to_first_target` 缓慢到位 | robot_utils、lerobot_teleoperate、lerobot_record_socket |

### 1.2 调用关系简图

```
[前端]
  急停 → POST /api/commands/emergency-hold → command_manager.emergency_hold_command(id) → os.killpg(pid, SIGUSR1)
  泄力 → POST /api/commands/stop            → command_manager.stop_command(id)            → os.killpg(pid, SIGTERM)
  遥操 → POST /api/commands/teleoperate    → 拼 cmd，含 --robot.calibration_dir, --teleop.calibration_dir
  采集 → POST /api/record/start            → 拼 cmd，含 --robot.calibration_dir, --teleop.calibration_dir
  校准 → POST /api/calibrate/start 等      → get_*_calibration_dir() → 创建设备时传入 calibration_dir

[子进程 lerobot-teleoperate]
  main() → teleoperate(cfg) → teleop_loop()
    每拍: exit_requested? break
          hold_position_mode? 用 obs.pos 作目标发给自己
          否则 首帧? gradual_move_to_first_target(...) : send_action(...)

[子进程 lerobot-record-socket]
  main() → record(cfg) → record_loop() / _wait_for_reset()
    录制首帧: gradual_move_to_first_target(..., check_abort=events["stop_recording"])
    回正首帧: gradual_move_to_first_target(..., check_abort=events["stop_recording"]|events["reset_done"])
```

### 1.3 建议实施顺序

1. **新建** `fronter/fronter-backend/app/utils/calibration_paths.py`（其他文件依赖它）
2. **修改** `src/lerobot/utils/robot_utils.py`（新增 `gradual_move_to_first_target`）
3. **修改** `src/lerobot/scripts/lerobot_teleoperate.py`（急停/泄力 + 首帧插值）
4. **修改** `src/lerobot/scripts/lerobot_record_socket.py`（首帧插值）
5. **修改** `fronter/fronter-backend/app/api/calibrate.py`（使用 calibration_paths）
6. **修改** `fronter/fronter-backend/app/api/commands.py`（calibration_dir + emergency-hold/stop 接口）
7. **修改** `fronter/fronter-backend/app/api/record.py`（calibration_dir）
8. **修改** `fronter/fronter-backend/app/services/command_manager.py`（emergency_hold_command 发 SIGUSR1；stop_command 发 SIGTERM）
9. **创建** 项目根下 `calibration/` 目录（可空，或含 `calibration/README.md`）
10. **前端**：左侧边栏增加「急停」「泄力」按钮，分别请求 `POST /api/commands/emergency-hold`、`POST /api/commands/stop`（请求体 `{"commandId": "当前遥操 commandId"}`）

---

## 二、按文件列出的修改要点

以下路径均相对于**项目根目录**（与 lerobot_cobot_front-main 同级）。

---

### 2.1 新建：`fronter/fronter-backend/app/utils/calibration_paths.py`

- **作用**：定义项目本地校准根目录及机器人/遥操器校准目录与文件路径；被 calibrate、commands、record 引用。
- **依赖**：无（仅 `pathlib.Path`）。
- **路径约定**：
  - 项目根：由本文件路径反推（`Path(__file__).resolve().parent.parent.parent.parent.parent`，即 `.../fronter-backend/app/utils` → 项目根）。
  - 机器人：`<项目根>/calibration/robots/<arm_type>/<arm_id>.json`
  - 遥操器：`<项目根>/calibration/teleoperators/<arm_type>/<arm_id>.json`

**完整内容**（可直接新建并粘贴）：

```python
"""
本地校准目录：校准文件统一保存到项目下的 calibration/ 文件夹，不再使用 ~/.cache。
- 路径：<项目根目录>/calibration/robots/<arm_type>/<arm_id>.json 与 calibration/teleoperators/...
- 新校准会覆盖同 arm_type + arm_id 的已有文件。
- 遥操/校准流程均从该目录读取配置。
"""
from pathlib import Path

# 项目根目录：从 app/utils/calibration_paths.py -> utils -> app -> fronter-backend -> fronter -> 项目根
_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent.parent.parent

LOCAL_CALIBRATION_ROOT = _PROJECT_ROOT / "calibration"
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
```

---

### 2.2 修改：`src/lerobot/utils/robot_utils.py`

- **作用**：提供首帧安全接口 `gradual_move_to_first_target`，供遥操与录制脚本调用。
- **调用方**：`lerobot_teleoperate.py`、`lerobot_record_socket.py`。

**修改要点**：

1. 在文件顶部 import 中增加：`import logging`、`from typing import Callable`；并增加 `logger = logging.getLogger(__name__)`。
2. 在 `precise_sleep` 定义**之前**新增函数（保持与现有 `precise_sleep` 不重叠）：

```python
def gradual_move_to_first_target(
    robot,
    current_obs: dict,
    target_action: dict,
    num_steps: int = 10,
    sleep_s: float = 0.5,
    check_abort: Callable[[], bool] | None = None,
) -> None:
    """
    安全保护：在当前位置与目标位置之间做线性插值，分 num_steps 步逐步移动到目标，
    每步后 sleep(sleep_s)，使从动臂缓慢到达目标，避免首帧猛动。
    插值仅针对 .pos 关节角。若提供 check_abort，每步前调用，返回 True 则立即退出。
    """
    pos_pairs: list[tuple[str, float]] = []
    for k in target_action:
        if not k.endswith(".pos"):
            continue
        cur = current_obs.get(k)
        if cur is None and k.removesuffix(".pos") in current_obs:
            cur = current_obs[k.removesuffix(".pos")]
        if cur is not None:
            pos_pairs.append((k, float(cur)))

    if not pos_pairs:
        logger.warning("gradual_move_to_first_target: 无共同 .pos 键，直接发目标")
        robot.send_action(target_action)
        return

    logger.info("gradual_move_to_first_target: 首帧插值 %d 步", num_steps)
    for step in range(1, num_steps + 1):
        if check_abort is not None and check_abort():
            return
        alpha = step / num_steps
        action = {
            k: current_val * (1.0 - alpha) + target_action[k] * alpha
            for k, current_val in pos_pairs
        }
        for k, v in target_action.items():
            if k not in action:
                action[k] = v
        robot.send_action(action)
        if step < num_steps:
            time.sleep(sleep_s)
```

---

### 2.3 修改：`src/lerobot/scripts/lerobot_teleoperate.py`

- **作用**：急停/泄力（信号 + 主循环逻辑）+ 遥操首帧调用 `gradual_move_to_first_target`。
- **调用**：`hold_position_mode`/`exit_requested` 被主循环读取；`gradual_move_to_first_target` 来自 `lerobot.utils.robot_utils`。
- **被调用**：由后端启动的 `lerobot-teleoperate` 子进程执行本脚本。

**修改要点**：

1. **Import**：增加 `from lerobot.utils.robot_utils import gradual_move_to_first_target, precise_sleep`（若已有 `precise_sleep` 则合并到同一 import）。
2. **全局变量**（在信号处理函数之前）：  
   `hold_position_mode: list[bool] = [False]`  
   `exit_requested: list[bool] = [False]`
3. **信号处理函数**：  
   - `_signal_hold_position(signum, frame)`：设 `hold_position_mode[0] = True`，打日志。  
   - `_signal_exit(signum, frame)`：设 `exit_requested[0] = True`，打日志。
4. **teleoperate(cfg)**：在 `teleop.connect()` 之前注册信号：  
   `signal.signal(signal.SIGUSR1, _signal_hold_position)`  
   `signal.signal(signal.SIGTERM, _signal_exit)`
5. **主循环（teleop_loop）**：  
   - 循环开始处：若 `exit_requested[0]` 则 `break`。  
   - 获取 `obs = robot.get_observation()` 后：若 `hold_position_mode[0]`，则 `robot_action_to_send = {k: v for k, v in obs.items() if k.endswith(".pos")}`，`robot.send_action(robot_action_to_send)`，然后本拍不执行下面的“正常遥操”分支。  
   - 正常遥操分支：在得到 `robot_action_to_send` 后，若 `first_frame` 为 True，则打日志「遥操首帧：调用 gradual_move_to_first_target」，调用 `gradual_move_to_first_target(robot, obs, robot_action_to_send, num_steps=10, sleep_s=0.5, check_abort=lambda: exit_requested[0] or hold_position_mode[0])`，再设 `first_frame = False`；否则 `robot.send_action(robot_action_to_send)`。  
   - 在循环开始前定义 `first_frame = True`（与 `start = time.perf_counter()` 等同一层级）。
6. **finally**：保持 `robot.disconnect()`（泄力后由此处执行）。

---

### 2.4 修改：`src/lerobot/scripts/lerobot_record_socket.py`

- **作用**：录制首帧、回正首帧调用 `gradual_move_to_first_target`，保证安全。
- **调用**：`gradual_move_to_first_target` 来自 `lerobot.utils.robot_utils`；`events["stop_recording"]`、`events["reset_done"]` 由本脚本内 socket 线程写入。

**修改要点**：

1. **Import**：增加 `from lerobot.utils.robot_utils import gradual_move_to_first_target, precise_sleep`（若已有 `precise_sleep` 则合并）。
2. **record_loop 内**：  
   - 在 `while timestamp < control_time_s:` 之前设 `first_frame = True`。  
   - 在得到 `robot_action_to_send` 且尚未写 dataset 之前：  
     - 若 `first_frame`：打日志「录制首帧：调用 gradual_move_to_first_target」，调用 `gradual_move_to_first_target(robot, obs, robot_action_to_send, num_steps=10, sleep_s=0.5, check_abort=lambda: events["stop_recording"])`，然后 `first_frame = False`。  
     - 否则：`robot.send_action(robot_action_to_send)`。
3. **_wait_for_reset 内**：  
   - 在 `while not events["reset_done"] and not events["stop_recording"]:` 之前设 `first_frame_reset = True`。  
   - 在“遥操循环：读取遥操动作并发送给机器人”处，得到 `robot_action_to_send` 后：  
     - 若 `first_frame_reset`：打日志「回正首帧：调用 gradual_move_to_first_target」，调用 `gradual_move_to_first_target(robot, obs, robot_action_to_send, num_steps=10, sleep_s=0.5, check_abort=lambda: events["stop_recording"] or events["reset_done"])`，然后 `first_frame_reset = False`。  
     - 否则：`robot.send_action(robot_action_to_send)`。

---

### 2.5 修改：`fronter/fronter-backend/app/api/calibrate.py`

- **作用**：校准流程使用项目本地 `calibration/` 目录创建设备并保存。
- **调用**：`get_robot_calibration_dir`、`get_teleoperator_calibration_dir`、`get_calibration_file_path` 来自 `app.utils.calibration_paths`。

**修改要点**：

1. **Import**：  
   `from app.utils.calibration_paths import get_calibration_file_path, get_robot_calibration_dir, get_teleoperator_calibration_dir`
2. **get_config_path**（若有）：实现为 `return get_calibration_file_path(arm_type, arm_id)`。
3. **start_calibration**：  
   - 根据 `request.arm_type` 判断 `device_type = "teleop" if "leader" in request.arm_type else "robot"`。  
   - `calibration_dir = get_teleoperator_calibration_dir(request.arm_type) if device_type == "teleop" else get_robot_calibration_dir(request.arm_type)`。  
   - 创建各 Leader/Follower Config 时传入 `calibration_dir=calibration_dir`（SO101LeaderConfig、SO100LeaderConfig、BiSO100LeaderConfig、SO101FollowerConfig、SO100FollowerConfig、BiSO100FollowerConfig 等）。  
   - 创建设备后，保存校准时仍使用 `device._save_calibration()`，此时会写入 `device.calibration_fpath`（即 `calibration_dir / f"{arm_id}.json"`）。

---

### 2.6 修改：`fronter/fronter-backend/app/api/commands.py`

- **作用**：遥操命令拼装时传入本地 calibration 目录；提供急停、泄力接口。
- **调用**：`get_robot_calibration_dir`、`get_teleoperator_calibration_dir` 来自 `app.utils.calibration_paths`；`command_manager.emergency_hold_command`、`command_manager.stop_command`。

**修改要点**：

1. **Import**：  
   `from app.utils.calibration_paths import get_robot_calibration_dir, get_teleoperator_calibration_dir`
2. **teleoperate 接口**：在拼 `lerobot-teleoperate` 命令时，在 `--robot.id=...` 之后增加：  
   `robot_cal_dir = get_robot_calibration_dir(request.robot_type)`  
   `cmd_parts.append(f"--robot.calibration_dir={robot_cal_dir.resolve()}")`  
   在 `--teleop.id=...` 之后增加：  
   `teleop_cal_dir = get_teleoperator_calibration_dir(request.teleop_type)`  
   `cmd_parts.append(f"--teleop.calibration_dir={teleop_cal_dir.resolve()}")`
3. **急停接口**：  
   - 新增 `POST /emergency-hold`，请求体含 `commandId`；调用 `command_manager.emergency_hold_command(command_id)`；成功返回 200，失败可返回 404/400 及说明。
4. **泄力接口**：  
   - 使用现有或新增 `POST /stop`，请求体含 `commandId`；调用 `command_manager.stop_command(command_id)`；成功返回 200，失败可返回 404/400。

---

### 2.7 修改：`fronter/fronter-backend/app/api/record.py`

- **作用**：数据采集命令拼装时传入本地 calibration 目录，与遥操、校准一致。
- **调用**：`get_robot_calibration_dir`、`get_teleoperator_calibration_dir` 来自 `app.utils.calibration_paths`。

**修改要点**：

1. **Import**：  
   `from app.utils.calibration_paths import get_robot_calibration_dir, get_teleoperator_calibration_dir`
2. **start_recording**：在拼 `lerobot-record-socket` 的 `cmd` 列表时，在 `--robot.id=...` 之后插入：  
   `robot_cal_dir = get_robot_calibration_dir(robot_type)`  
   `f"--robot.calibration_dir={robot_cal_dir.resolve()}"`  
   在 `--teleop.id=...` 之后插入：  
   `teleop_cal_dir = get_teleoperator_calibration_dir(teleop_type)`  
   `f"--teleop.calibration_dir={teleop_cal_dir.resolve()}"`

---

### 2.8 修改：`fronter/fronter-backend/app/services/command_manager.py`

- **作用**：急停向遥操子进程发 SIGUSR1；泄力/停止向子进程发 SIGTERM，使子进程退出并在 finally 中 disconnect。
- **被调用**：`commands.py` 的 `POST /emergency-hold`、`POST /stop`。

**修改要点**：

1. **emergency_hold_command(command_id)**：  
   - 根据 `command_id` 找到对应 `CommandProcess`，取其子进程 PID。  
   - 使用 `os.killpg(os.getpgid(pid), signal.SIGUSR1)` 向进程组发 SIGUSR1（与 lerobot-teleoperate 在同一进程组时，子进程会收到）。  
   - 不结束进程，只让主循环进入“保持位”逻辑。
2. **stop_command(command_id)**：  
   - 根据 `command_id` 找到对应进程，使用 `os.killpg(os.getpgid(pid), signal.SIGTERM)` 发 SIGTERM，子进程退出后执行 `robot.disconnect()`。

（若原项目已有 `stop_command` 发 SIGTERM、`emergency_hold_command` 发 SIGUSR1，则仅需确认行为一致。）

---

### 2.9 目录：`calibration/`

- **作用**：存放本地校准 json；由 `calibration_paths` 与各 API 使用。
- **操作**：在项目根下创建目录 `calibration/`。可选：创建 `calibration/robots/`、`calibration/teleoperators/` 或由首次校准/首次 get_*_calibration_dir 自动创建。
- **说明**：无需预先放文件，校准保存或首次加载时会按 arm_type 建子目录。

---

### 2.10 前端（说明）

- **急停**：在遥操作界面（或左侧边栏）增加「急停」按钮，请求 `POST /api/commands/emergency-hold`，请求体 `{"commandId": "当前遥操作返回的 commandId"}`。
- **泄力**：增加「泄力」按钮，请求 `POST /api/commands/stop`，请求体 `{"commandId": "当前遥操作返回的 commandId"}`。
- 具体组件路径与实现以你当前前端项目为准，此处不指定文件路径。

---

## 三、路径与调用关系汇总表

| 文件路径（相对项目根） | 操作 | 依赖 | 被谁使用 |
|------------------------|------|------|----------|
| `fronter/fronter-backend/app/utils/calibration_paths.py` | 新建 | 无 | calibrate, commands, record |
| `src/lerobot/utils/robot_utils.py` | 修改 | 无 | lerobot_teleoperate, lerobot_record_socket |
| `src/lerobot/scripts/lerobot_teleoperate.py` | 修改 | robot_utils | 后端启动的子进程 |
| `src/lerobot/scripts/lerobot_record_socket.py` | 修改 | robot_utils | 后端启动的子进程 |
| `fronter/fronter-backend/app/api/calibrate.py` | 修改 | calibration_paths | 前端校准流程 |
| `fronter/fronter-backend/app/api/commands.py` | 修改 | calibration_paths, command_manager | 前端遥操/急停/泄力 |
| `fronter/fronter-backend/app/api/record.py` | 修改 | calibration_paths | 前端数据采集 |
| `fronter/fronter-backend/app/services/command_manager.py` | 修改 | 无 | commands（emergency-hold, stop） |
| `calibration/` | 创建目录 | 无 | calibration_paths 写入/读取 |

---

## 四、校验清单

完成上述修改后，建议按下列项自检：

- [ ] 新建 `calibration_paths.py` 后，从项目根运行 Python 能正确解析到项目根路径（例如在 `fronter-backend` 下执行 `from app.utils.calibration_paths import _PROJECT_ROOT` 打印）。
- [ ] 校准流程：选择设备并保存后，能在 `calibration/robots/<arm_type>/` 或 `calibration/teleoperators/<arm_type>/` 下看到对应 `<arm_id>.json`。
- [ ] 遥操：启动遥操后，子进程参数中包含 `--robot.calibration_dir=...`、`--teleop.calibration_dir=...`，且路径指向项目下 `calibration/`。
- [ ] 数据采集：启动录制后，`lerobot-record-socket` 命令中同样包含上述两个 `calibration_dir` 参数。
- [ ] 急停：点击急停后，遥操子进程日志出现 SIGUSR1 或 hold 相关输出，从动臂保持不动。
- [ ] 泄力：点击泄力后，遥操子进程退出，从动臂卸力。
- [ ] 遥操首帧：首次发送动作时，日志出现「遥操首帧：调用 gradual_move_to_first_target」及「首帧插值 N 步」。
- [ ] 录制首帧：点击开始采集后首帧，日志出现「录制首帧：调用 gradual_move_to_first_target」；回正阶段首帧出现「回正首帧：调用 gradual_move_to_first_target」。

---

*按本文档在新项目中逐项实施即可复现与 lerobot_cobot_front-main 当前一致的全部修改。*
