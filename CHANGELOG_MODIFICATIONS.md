# 项目修改汇总（截至目前）

本文档汇总当前项目中所有已做修改，包括：**急停/泄力**、**校准文件本地化**、**首帧线性插值安全保护**，以及相关注释与日志。

---

## 一、急停与泄力

### 1.1 功能说明

- **急停（保持位）**：从动臂立刻保持当前位置不动，不再跟随主控臂；解除需点击「泄力」。
- **泄力**：主循环退出，`robot.disconnect()` 卸力并关闭串口，需重新连接后才能再次控制。

### 1.2 实现方式

| 层级 | 说明 |
|------|------|
| **信号** | 急停 = `SIGUSR1`，泄力/退出 = `SIGTERM` |
| **子进程** | 主循环每拍检查 `hold_position_mode[0]`、`exit_requested[0]`；急停时用从动臂当前关节角作为目标发给自己；泄力时 `break` 出循环，`finally` 中 `robot.disconnect()` |
| **后端** | `POST /api/commands/emergency-hold` 向当前遥操子进程发 SIGUSR1；`POST /api/commands/stop` 发 SIGTERM |
| **前端** | 左侧边栏提供「急停」「泄力」按钮，分别调用上述两个接口 |

### 1.3 涉及文件

- **`src/lerobot/scripts/lerobot_teleoperate.py`**
  - 全局：`hold_position_mode: list[bool] = [False]`，`exit_requested: list[bool] = [False]`
  - 信号处理：`_signal_hold_position`（SIGUSR1）、`_signal_exit`（SIGTERM）
  - 主循环：优先判断 `exit_requested` → `break`；再判断 `hold_position_mode` → 用 `obs` 中 `.pos` 作为目标发给自己；否则正常遥操
  - `teleoperate()` 中注册 `signal.signal(SIGUSR1, ...)`、`signal.signal(SIGTERM, ...)`
- **`fronter/fronter-backend/app/api/commands.py`**
  - `POST /emergency-hold`：根据 `commandId` 调用 `command_manager.emergency_hold_command(command_id)`（发 SIGUSR1）
  - `POST /stop`：调用 `command_manager.stop_command(command_id)`（发 SIGTERM）
- **`fronter/fronter-backend/app/services/command_manager.py`**
  - `emergency_hold_command`：向对应子进程发 SIGUSR1
  - `stop_command`：向对应子进程发 SIGTERM
- **前端**：左侧边栏急停/泄力按钮及对应 API 调用（具体组件以实际前端代码为准）

---

## 二、校准文件保存与加载本地化

### 2.1 策略

- 校准**不再**使用 `~/.cache/huggingface/lerobot/...`，改为项目下的 **`calibration/`** 目录。
- 路径约定：
  - 机器人：`<项目根>/calibration/robots/<arm_type>/<arm_id>.json`
  - 遥操器：`<项目根>/calibration/teleoperators/<arm_type>/<arm_id>.json`
- 校准 API 保存、遥操命令、数据采集命令均从该目录**读取/写入**，与校准流程一致。

### 2.2 涉及文件

- **`fronter/fronter-backend/app/utils/calibration_paths.py`**（新建）
  - `_PROJECT_ROOT`：从本文件路径推导项目根（`lerobot_cobot_front-main`）
  - `LOCAL_CALIBRATION_ROOT` = `_PROJECT_ROOT / "calibration"`
  - `LOCAL_CALIBRATION_ROBOTS`、`LOCAL_CALIBRATION_TELEOPERATORS`
  - `get_robot_calibration_dir(arm_type)`：返回 `calibration/robots/<arm_type>`，并 `mkdir`
  - `get_teleoperator_calibration_dir(arm_type)`：返回 `calibration/teleoperators/<arm_type>`，并 `mkdir`
  - `get_calibration_file_path(arm_type, arm_id)`：根据 leader/follower 选 base，返回 `base / f"{arm_id}.json"`
- **`fronter/fronter-backend/app/api/calibrate.py`**
  - `start_calibration`：根据 `request.arm_type` 用 `get_robot_calibration_dir` 或 `get_teleoperator_calibration_dir` 得到 `calibration_dir`，创建设备时传入 `calibration_dir=calibration_dir`
  - 保存校准时：`device._save_calibration()` 写入的即为上述目录下的 `<arm_id>.json`
- **`fronter/fronter-backend/app/api/commands.py`**
  - 拼遥操命令时：`robot_cal_dir = get_robot_calibration_dir(request.robot_type)`，`teleop_cal_dir = get_teleoperator_calibration_dir(request.teleop_type)`
  - 追加 `--robot.calibration_dir=...`、`--teleop.calibration_dir=...`
- **`fronter/fronter-backend/app/api/record.py`**
  - 拼数据采集命令（`lerobot-record-socket`）时：同样用 `get_robot_calibration_dir(robot_type)`、`get_teleoperator_calibration_dir(teleop_type)`，追加 `--robot.calibration_dir=...`、`--teleop.calibration_dir=...`
- **`src/lerobot/robots/robot.py`**（已有逻辑，未改）
  - `Robot.__init__`：`self.calibration_dir = config.calibration_dir or HF_LEROBOT_CALIBRATION/...`，`self.calibration_fpath = self.calibration_dir / f"{self.id}.json"`
  - `_save_calibration(fpath=None)`：默认写 `self.calibration_fpath`
- **`calibration/`**（项目下目录）
  - 示例：`calibration/robots/so101_follower/follower.json`、`calibration/teleoperators/so101_leader/leader.json`

---

## 三、首帧线性插值安全保护（gradual_move_to_first_target）

### 3.1 目的

仅对「第一个目标位置」做安全保护：在**当前位置**与**目标位置**之间做**线性插值**，分多步（默认 10 步）逐步发目标，每步后 `sleep(0.5s)`，使从动臂首帧缓慢到达目标，避免首帧猛动。不修改 robot 的 config（如 `max_relative_target`）。

### 3.2 共享接口

- **`src/lerobot/utils/robot_utils.py`**
  - **`gradual_move_to_first_target(robot, current_obs, target_action, num_steps=10, sleep_s=0.5, check_abort=None)`**
  - 仅对 `.pos` 关节角插值；兼容观测中键名为 `motor.pos` 或 `motor`（用 `current_obs.get(k)` / `current_obs.get(k.removesuffix(".pos"))`）。
  - 若无共同 `.pos` 键：打 warning 并直接 `robot.send_action(target_action)`；否则分步插值并每步 `robot.send_action(action)`，步间 `time.sleep(sleep_s)`。
  - `check_abort`：可选 `Callable[[], bool]`，每步前调用，返回 `True` 则立即退出插值。
  - 日志：`logger.info("gradual_move_to_first_target: 首帧插值 %d 步", num_steps)`；无键时 `logger.warning("gradual_move_to_first_target: 无共同 .pos 键，直接发目标")`。

### 3.3 遥操脚本

- **`src/lerobot/scripts/lerobot_teleoperate.py`**
  - 从 `lerobot.utils.robot_utils` 导入 `gradual_move_to_first_target`。
  - 主循环中 `first_frame = True`；在**正常遥操**分支（非急停）：
    - 若 `first_frame`：打日志 `遥操首帧：调用 gradual_move_to_first_target`，调用 `gradual_move_to_first_target(robot, obs, robot_action_to_send, num_steps=10, sleep_s=0.5, check_abort=lambda: exit_requested[0] or hold_position_mode[0])`，然后 `first_frame = False`。
    - 否则：`robot.send_action(robot_action_to_send)`。

### 3.4 数据采集脚本

- **`src/lerobot/scripts/lerobot_record_socket.py`**
  - 从 `lerobot.utils.robot_utils` 导入 `gradual_move_to_first_target`。
  - **录制主循环 `record_loop`**：
    - 进入循环前 `first_frame = True`。
    - 在得到 `robot_action_to_send` 后：若 `first_frame`，打日志 `录制首帧：调用 gradual_move_to_first_target`，调用 `gradual_move_to_first_target(..., check_abort=lambda: events["stop_recording"])`，然后 `first_frame = False`；否则 `robot.send_action(robot_action_to_send)`。
  - **回正阶段 `_wait_for_reset`**：
    - 进入回正 while 前 `first_frame_reset = True`。
    - 在遥操发送分支：若 `first_frame_reset`，打日志 `回正首帧：调用 gradual_move_to_first_target`，调用 `gradual_move_to_first_target(..., check_abort=lambda: events["stop_recording"] or events["reset_done"])`，然后 `first_frame_reset = False`；否则 `robot.send_action(robot_action_to_send)`。

### 3.5 涉及文件小结

| 文件 | 修改内容 |
|------|----------|
| `src/lerobot/utils/robot_utils.py` | 新增 `gradual_move_to_first_target`，键匹配兼容 + 日志 |
| `src/lerobot/scripts/lerobot_teleoperate.py` | 首帧分支调用 + 遥操首帧日志 |
| `src/lerobot/scripts/lerobot_record_socket.py` | 录制首帧、回正首帧调用 + 对应日志 |

---

## 四、注释与文档

- **`src/lerobot/scripts/lerobot_teleoperate.py`**：对主要逻辑增加中文注释（import、全局变量、信号处理、配置、主循环、teleoperate/main）。
- **`src/lerobot/scripts/lerobot_record_socket.py`**：对 `record_loop` 中约 266–329 行一段（退出条件、观测、动作来源、pipeline、发送）增加中文注释。

---

## 五、未修改或已撤销的项

- **`config_so101_follower.py` / `config_so100_follower.py`**：未修改 `max_relative_target` 默认值（仍为 `None` 或保持原样），按用户要求不通过 config 做首帧限速。
- **首帧比例（first_frame_scale）**：曾加入又按用户要求撤销，首帧只通过 `gradual_move_to_first_target` 的插值步数与 sleep 控制。

---

## 六、修改文件清单（按路径）

```
fronter/fronter-backend/app/utils/calibration_paths.py   # 新建
fronter/fronter-backend/app/api/calibrate.py              # 使用本地 calibration 目录
fronter/fronter-backend/app/api/commands.py               # 遥操传 calibration_dir + 急停/泄力接口
fronter/fronter-backend/app/api/record.py                 # 数据采集传 calibration_dir
fronter/fronter-backend/app/services/command_manager.py   # 急停 SIGUSR1、泄力 SIGTERM（若在本轮有改动）
src/lerobot/utils/robot_utils.py                         # gradual_move_to_first_target
src/lerobot/scripts/lerobot_teleoperate.py                # 急停/泄力、首帧插值、注释
src/lerobot/scripts/lerobot_record_socket.py             # 录制/回正首帧插值、注释
calibration/                                              # 目录及示例 json（由校准流程生成）
```

前端急停/泄力按钮与 API 的对接以实际前端仓库为准，未在本文档逐文件列出。

---

*文档生成后可根据后续改动增补。*
