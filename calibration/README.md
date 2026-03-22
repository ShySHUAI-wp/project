# 校准文件目录（本地）

所有机械臂/遥操器校准结果统一保存在此目录，**不再使用** `~/.cache/huggingface/lerobot/calibration`。

## 目录结构（按机械臂类型分文件夹，命名不冲突）

```
calibration/
├── robots/                    # 从动臂（Follower）
│   ├── so100_follower/        # 单臂 SO100，如 <arm_id>.json
│   ├── so101_follower/        # 单臂 SO101，如 <arm_id>.json
│   └── bi_so100_follower/     # 双臂 SO100，如 <id>_left.json、<id>_right.json
└── teleoperators/             # 主控臂（Leader）
    ├── so100_leader/
    ├── so101_leader/
    └── bi_so100_leader/
```

- 每种机械臂类型单独一个子目录，不同类型的校准文件不会冲突。
- 单臂：一个设备一个文件，如 `so101_follower/my_arm.json`。
- 双臂：一次校准生成两个文件，如 `bi_so100_follower/bimanual_follower_left.json`、`bimanual_follower_right.json`。

## 谁会写入/读取

- **命令行**：在项目根目录执行 `lerobot-calibrate` 或 `lerobot-teleoperate` / `lerobot-record-socket` 时，若检测到本目录存在，会默认使用此处路径保存与加载校准（可通过环境变量 `LEROBOT_CALIBRATION_ROOT` 指向本目录覆盖）。
- **前端 + 后端**：Fronter 的校准页、遥操、录制流程均从本目录读取/写入，与上面命令行使用同一套路径。

同一 `arm_type` + `arm_id` 再次校准时会**覆盖**原有文件。
