# LeRobot COBOT 项目工程架构解读

## 目录

1. [项目概述](#1-项目概述)
2. [整体架构](#2-整体架构)
3. [LeRobot 核心框架](#3-lerobot-核心框架)
4. [Fronter Web 控制平台](#4-fronter-web-控制平台)
5. [数据流与控制流](#5-数据流与控制流)
6. [关键模块详解](#6-关键模块详解)
7. [扩展开发指南](#7-扩展开发指南)

---

## 1. 项目概述

### 1.1 项目定位

**lerobot_cobot_front** 是基于 HuggingFace LeRobot 框架的机器人控制平台定制化项目，专门为 COBOT 机器人系统提供：

- 🤖 **统一的机器人控制接口**：支持多种机械臂和传感器
- 🧠 **端到端机器学习策略**：集成 ACT、Diffusion、VQ-BeT 等先进策略
- 📊 **标准化数据集格式**：Parquet + MP4 高效存储
- 🌐 **Web 可视化控制界面**：远程操作与数据采集
- 🔄 **实时遥操作系统**：支持主从控制模式

### 1.2 COBOT 硬件平台

```
COBOT 机器人系统
├── 执行端 (Follower)
│   ├── 双臂：2个 SO101 改进的 7-DOF 机械臂
│   └── 移动底盘：四轮麦克纳姆轮全向移动底盘
├── 控制端 (Leader/Teleop)
│   └── 示教臂：与执行端规格一致的 7-DOF 机械臂
└── 驱动系统
    └── 全身 ST3215 串行总线舵机
```

### 1.3 技术栈总览

| 层级 | 技术栈 | 用途 |
|------|--------|------|
| **硬件层** | ST3215 舵机, OpenCV/RealSense 相机 | 机器人执行与感知 |
| **驱动层** | PySerial, Feetech SDK | 串口通信与电机控制 |
| **核心层** | PyTorch, Transformers | ML 策略与数据处理 |
| **应用层** | FastAPI, React + TypeScript | Web 控制界面 |
| **通信层** | REST API, WebSocket | 前后端通信 |
| **存储层** | HuggingFace Hub, Parquet, MP4 | 数据集管理与存储 |

---

## 2. 整体架构

### 2.1 系统架构图

```
┌─────────────────────────────────────────────────────────────────────┐
│                         用户交互层                                   │
│  ┌──────────────────┐              ┌──────────────────┐             │
│  │  浏览器前端      │              │  CLI 命令行      │             │
│  │  (React + TS)    │              │  (Python)         │             │
│  └────────┬─────────┘              └────────┬─────────┘             │
│           │                                  │                       │
└───────────┼──────────────────────────────────┼───────────────────────┘
            │ HTTP/WebSocket                  │
            ↓                                  ↓
┌─────────────────────────────────────────────────────────────────────┐
│                      应用服务层 (FastAPI)                            │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐           │
│  │ 端口服务 │  │ 相机服务 │  │ 命令服务 │  │ 训练服务 │           │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘           │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐           │
│  │ 校准服务 │  │ 记录服务 │  │ 数据集   │  │ 教程服务 │           │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘           │
│                              │                                       │
│                     ┌────────┴────────┐                             │
│                     │ Process Manager │ ← 子进程管理                │
│                     └─────────────────┘                             │
└───────────────────────────────────┼────────────────────────────────┘
                                    │ subprocess + conda env
                                    ↓
┌─────────────────────────────────────────────────────────────────────┐
│                    LeRobot 核心框架层                                │
│  ┌───────────────────────────────────────────────────────────┐     │
│  │                    Robot 抽象层                            │     │
│  │  Robot (ABC) → SO100Follower, KochFollower, ...          │     │
│  └───────────────────────────────────────────────────────────┘     │
│  ┌───────────────────────────────────────────────────────────┐     │
│  │                   Teleoperator 抽象层                     │     │
│  │  Teleoperator → SO100Leader, KochLeader, ...             │     │
│  └───────────────────────────────────────────────────────────┘     │
│  ┌───────────────────────────────────────────────────────────┐     │
│  │                    Policy 抽象层                          │     │
│  │  PreTrainedPolicy → ACT, Diffusion, VQBeT, ...           │     │
│  └───────────────────────────────────────────────────────────┘     │
│  ┌───────────────────────────────────────────────────────────┐     │
│  │                   Dataset 抽象层                          │     │
│  │  LeRobotDataset → Parquet + MP4 存储                     │     │
│  └───────────────────────────────────────────────────────────┘     │
└───────────────────────────────────────┼────────────────────────────┘
                                        │
┌───────────────────────────────────────┼────────────────────────────┐
│                  硬件抽象层 (HAL)        │                          │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐          │
│  │MotorBus  │  │Cameras   │  │Sensors   │  │ Actuators │          │
│  │(Dynamixel│  │(OpenCV/  │  │          │  │           │          │
│  │ FeTech)  │  │RealSense)│  │          │  │           │          │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘          │
└───────────────────────────────────────────────────────────────────┘
```

### 2.2 目录结构

```
lerobot_cobot_front/
├── src/lerobot/                    # LeRobot 核心框架
│   ├── robots/                     # 机器人实现
│   │   ├── robot.py                # Robot 抽象基类
│   │   ├── config.py               # RobotConfig 基类
│   │   ├── so100_follower/         # SO-100 从动臂
│   │   ├── so101_follower/         # SO-101 从动臂
│   │   ├── bi_so100_follower/      # 双臂机器人
│   │   ├── koch_follower/          # Koch 机器人
│   │   ├── lekiwi/                 # LeKiwi 机器人
│   │   └── cobot/                  # COBOT 定制机器人
│   ├── teleoperators/              # 遥操作设备
│   │   ├── teleop.py               # Teleoperator 抽象基类
│   │   ├── so100_leader/           # SO-100 主臂
│   │   ├── so101_leader/           # SO-101 主臂
│   │   └── bi_so100_leader/        # 双臂主操作器
│   ├── motors/                     # 电机驱动
│   │   ├── motors_bus.py           # 电机总线抽象
│   │   ├── dynamixel/              # Dynamixel 舵机驱动
│   │   └── feetech/                # FeTech 舵机驱动
│   ├── cameras/                    # 相机接口
│   │   ├── opencv/                 # OpenCV 相机
│   │   └── realsense/              # RealSense 相机
│   ├── policies/                   # ML 策略
│   │   ├── pretrained.py           # PreTrainedPolicy 基类
│   │   ├── act/                    # ACT 策略
│   │   ├── diffusion/              # Diffusion Policy
│   │   ├── vqbet/                  # VQ-BeT
│   │   ├── pi0/                    # Pi0 策略
│   │   └── factory.py              # 策略工厂
│   ├── datasets/                   # 数据集处理
│   │   ├── lerobot_dataset.py      # LeRobotDataset 类
│   │   ├── image_writer.py         # 异步图像写入
│   │   └── video_utils.py          # 视频编解码
│   ├── scripts/                    # CLI 命令
│   │   ├── lerobot_calibrate.py    # 校准命令
│   │   ├── lerobot_teleoperate.py  # 遥操作命令
│   │   ├── lerobot_record.py       # 数据采集命令
│   │   ├── lerobot_train.py        # 训练命令
│   │   └── lerobot_eval.py         # 评估命令
│   └── configs/                    # 配置定义
│       ├── policies/               # 策略配置
│       └── train.py                # 训练配置
│
├── fronter/                        # Web 控制平台
│   ├── fronter-web/                # React 前端
│   │   ├── src/
│   │   │   ├── components/         # 组件
│   │   │   │   ├── Layout/         # 布局组件
│   │   │   │   ├── PortFinder/     # 端口查找
│   │   │   │   ├── CameraFinder/   # 相机查找
│   │   │   │   ├── Calibrate/      # 校准面板
│   │   │   │   ├── Teleoperate/    # 遥操面板
│   │   │   │   ├── Record/         # 数据采集面板
│   │   │   │   └── Common/         # 通用组件
│   │   │   ├── pages/              # 页面
│   │   │   ├── stores/             # Zustand 状态管理
│   │   │   │   ├── useDeviceStore.ts
│   │   │   │   ├── useCommandStore.ts
│   │   │   │   ├── useTrainingStore.ts
│   │   │   │   └── useTutorialStore.ts
│   │   │   ├── services/           # API 客户端
│   │   │   │   ├── api.ts          # REST API
│   │   │   │   └── socket.ts       # WebSocket
│   │   │   └── types/              # TypeScript 类型
│   │   └── package.json
│   │
│   └── fronter-backend/            # FastAPI 后端
│       ├── app/
│       │   ├── main.py             # 应用入口
│       │   ├── config.py           # 配置管理
│       │   ├── api/                # API 路由
│       │   │   ├── ports.py        # 端口 API
│       │   │   ├── cameras.py      # 相机 API
│       │   │   ├── commands.py     # 命令 API
│       │   │   ├── calibrate.py    # 校准 API
│       │   │   ├── record.py       # 记录 API
│       │   │   ├── train.py        # 训练 API
│       │   │   └── datasets.py     # 数据集 API
│       │   ├── services/           # 业务逻辑
│       │   │   ├── port_service.py
│       │   │   ├── camera_service.py
│       │   │   └── command_service.py
│       │   ├── models/             # 数据模型
│       │   ├── utils/              # 工具函数
│       │   └── websocket/          # WebSocket 处理
│       └── requirements.txt
│
├── tests/                          # 测试
├── docs/                           # 文档
├── pyproject.toml                  # Python 项目配置
├── setup.py                        # 安装脚本
└── README.md
```

---

## 3. LeRobot 核心框架

### 3.1 Robot 抽象层

#### 3.1.1 Robot 基类

`src/lerobot/robots/robot.py` 定义了所有机器人的抽象接口：

```python
class Robot(abc.ABC):
    """所有 LeRobot 兼容机器人的抽象基类"""

    # 子类必须设置
    config_class: builtins.type[RobotConfig]
    name: str

    @property
    @abc.abstractmethod
    def observation_features(self) -> dict:
        """观测特征：描述观测数据的结构和类型"""
        # 例如：{"joint.pos": float, "camera.image": (H, W, 3)}

    @property
    @abc.abstractmethod
    def action_features(self) -> dict:
        """动作特征：描述期望动作的结构和类型"""

    @abc.abstractmethod
    def connect(self, calibrate: bool = True) -> None:
        """建立通信并连接"""

    @abc.abstractmethod
    def get_observation(self) -> dict[str, Any]:
        """获取当前观测状态"""

    @abc.abstractmethod
    def send_action(self, action: dict[str, Any]) -> dict[str, Any]:
        """发送动作命令"""

    @abc.abstractmethod
    def disconnect(self) -> None:
        """断开连接"""
```

#### 3.1.2 RobotConfig 配置类

`src/lerobot/robots/config.py` 定义了配置基类：

```python
@dataclass(kw_only=True)
class RobotConfig(draccus.ChoiceRegistry, abc.ABC):
    id: str | None = None                    # 机器人唯一标识
    calibration_dir: Path | None = None     # 校准文件目录

    @property
    def type(self) -> str:
        return self.get_choice_name(self.__class__)
```

**Draccus 框架**：用于命令行参数解析和配置管理，支持 YAML 配置文件。

#### 3.1.3 具体实现示例：SO100Follower

`src/lerobot/robots/so100_follower/so100_follower.py`：

```python
class SO100Follower(Robot):
    config_class = SO100FollowerConfig
    name = "so100_follower"

    def __init__(self, config: SO100FollowerConfig):
        super().__init__(config)
        self.config = config

        # 创建 Feetech 舵机总线
        self.bus = FeetechMotorsBus(
            port=config.port,
            motors={
                "shoulder_pan": Motor(1, "sts3215", norm_mode_body),
                "shoulder_lift": Motor(2, "sts3215", norm_mode_body),
                "elbow_flex": Motor(4, "sts3215", norm_mode_body),
                # ... 更多关节
                "gripper": Motor(7, "sts3215", MotorNormMode.RANGE_0_100),
            },
            calibration=self.calibration,
        )

        # 创建相机实例
        self.cameras = make_cameras_from_configs(config.cameras)

    def connect(self, calibrate: bool = True) -> None:
        self.bus.connect()
        if not self.is_calibrated and calibrate:
            self.calibrate()
        for cam in self.cameras.values():
            cam.connect()
        self.configure()

    def get_observation(self) -> dict[str, Any]:
        obs = {}
        # 读取关节位置
        for motor in self.bus.motors:
            obs[f"{motor}.pos"] = self.bus.read("Present_Position", motor)
        # 读取相机图像
        for cam_name, cam in self.cameras.items():
            obs[cam_name] = cam.read()
        return obs

    def send_action(self, action: dict[str, Any]) -> dict[str, Any]:
        # 写入目标位置到舵机
        for motor in self.bus.motors:
            goal_pos = action[f"{motor}.pos"]
            self.bus.write("Goal_Position", motor, goal_pos)
        return action
```

### 3.2 Teleoperator 抽象层

遥操作设备（主臂）实现了类似的接口，用于读取用户输入并传递给从动臂：

```python
class Teleoperator(abc.ABC):
    @abc.abstractmethod
    def get_action(self) -> dict[str, Any]:
        """读取主臂输入（当前状态作为目标动作）"""

    @abc.abstractmethod
    def reset(self) -> None:
        """重置遥操作状态"""
```

### 3.3 Policy 策略层

#### 3.3.1 PreTrainedPolicy 基类

`src/lerobot/policies/pretrained.py`：

```python
class PreTrainedPolicy(nn.Module, HubMixin, abc.ABC):
    """所有策略模型的基类"""

    config_class: None
    name: None

    def __init__(self, config: PreTrainedConfig):
        super().__init__()
        self.config = config

    @classmethod
    def from_pretrained(cls, pretrained_name_or_path, **kwargs):
        """从 HuggingFace Hub 或本地加载预训练模型"""

    def select_action(self, observation: dict) -> dict:
        """根据观测选择动作"""
        self.eval()
        with torch.no_grad():
            action = self.forward(observation)
        return action

    @abc.abstractmethod
    def forward(self, batch: dict) -> dict:
        """前向传播：输入观测，输出动作"""
```

#### 3.3.2 策略类型

| 策略 | 描述 | 适用场景 |
|------|------|----------|
| **ACT** | Action Chunking with Transformers | 精细操作、快速响应 |
| **Diffusion** | Diffusion Policy | 复杂轨迹生成 |
| **VQ-BeT** | Vector Quantized Behavior Transformers | 长序列预测 |
| **Pi0/Pi0.5** | End-to-end VLAs | 视觉语言理解 |
| **Gr00t** | NVIDIA GR00T VLA | 通用机器人策略 |
| **TDMPC** | Model-based RL | 探索效率高的场景 |

#### 3.3.3 策略工厂

`src/lerobot/policies/factory.py` 提供统一的策略创建接口：

```python
def make_policy(
    policy_name: str,
    dataset_stats: dict,
    **kwargs
) -> PreTrainedPolicy:
    """根据配置创建策略实例"""
```

### 3.4 Dataset 数据集层

#### 3.4.1 LeRobotDataset 类

`src/lerobot/datasets/lerobot_dataset.py`：

```python
class LeRobotDataset:
    """LeRobot 标准数据集格式"""

    def __init__(
        self,
        repo_id: str,                    # HuggingFace Hub ID
        root: str | Path | None = None,  # 本地存储路径
        revision: str | None = None,     # 版本
    ):
        self.repo_id = repo_id
        self.root = Path(root) if root else HF_LEROBOT_HOME / repo_id

    def __len__(self):
        return self.info["total_frames"]

    def __getitem__(self, idx):
        """获取单个样本"""
        episode_index = self.episode_data_index["episode_index"][idx]
        frame_index = self.episode_data_index["frame_index"][idx]
        return self.load_frame(episode_index, frame_index)

    def save_episode(self, episode_data: dict):
        """保存一个 episode 到数据集"""
        # 1. 写入 Parquet 文件 (状态/动作数据)
        # 2. 编码并写入 MP4 文件 (视频数据)
        # 3. 更新 info.json 和 episodes.json
```

#### 3.4.2 数据集存储格式

```
lerobot/dataset_name/
├── info.json              # 数据集元信息
├── episodes.json          # Episode 索引
├── stats.json             # 数据统计
├── tasks.json             # 任务标签（可选）
├── data/
│   ├── episode_0.parquet  # Episode 0 的状态/动作数据
│   ├── episode_1.parquet
│   └── ...
└── videos/
    ├── episode_0.mp4      # Episode 0 的视频
    ├── episode_1.mp4
    └── ...
```

**Parquet Schema**：
```
episode_index  | frame_index  | timestamp  | action.shoulder_pan.pos  | observation.image  | ...
---------------|--------------|------------|--------------------------|--------------------|-----
0              | 0            | 0.000      | 0.5                      | <video_ref>        | ...
0              | 1            | 0.033      | 0.52                     | <video_ref>        | ...
```

**视频编码**：
- 格式：MP4 (H.264/AVC)
- 帧率：通常 30-50 FPS
- 分辨率：根据相机配置 (如 640x480)

### 3.5 Motors 电机驱动层

#### 3.5.1 MotorBus 抽象

`src/lerobot/motors/motors_bus.py`：

```python
class MotorsBus(abc.ABC):
    """电机总线抽象接口"""

    @abc.abstractmethod
    def connect(self) -> None:
        """连接总线"""

    @abc.abstractmethod
    def disconnect(self) -> None:
        """断开连接"""

    @abc.abstractmethod
    def read(self, register: str, motor: str) -> Any:
        """读取电机寄存器"""

    @abc.abstractmethod
    def write(self, register: str, motor: str, value: Any) -> None:
        """写入电机寄存器"""
```

#### 3.5.2 FeetechMotorsBus 实现

`src/lerobot/motors/feetech/__init__.py`：

```python
class FeetechMotorsBus(MotorsBus):
    def __init__(
        self,
        port: str,                    # 串口设备
        motors: dict[str, Motor],     # 电机字典
        calibration: dict = None,     # 校准数据
    ):
        self.port = port
        self.motors = motors
        self.calibration = calibration or {}

    def connect(self):
        import serial
        self.serial = serial.Serial(port, baudrate=1000000)
        # 握手、初始化

    def write(self, register, motor_name, value):
        motor_id = self.motors[motor_name].id
        # 应用校准（限位、零点偏移）
        if self.calibration:
            value = self._apply_calibration(motor_name, register, value)
        # 通过串口发送指令
        self._send_instruction(motor_id, register, value)

    def _apply_calibration(self, motor_name, register, value):
        """应用校准数据"""
        calib = self.calibration[motor_name]
        if register == "Goal_Position":
            # 应用零点偏移
            value += calib.homing_offset
            # 限位
            value = np.clip(value, calib.range_min, calib.range_max)
        return value
```

### 3.6 Scripts 命令行工具

#### 3.6.1 lerobot-calibrate

**功能**：校准机器人关节限位和零点

```python
# src/lerobot/scripts/lerobot_calibrate.py
@draccus.wrap()
def calibrate(cfg: CalibrateConfig):
    if isinstance(cfg.device, RobotConfig):
        device = make_robot_from_config(cfg.device)
    device.connect(calibrate=False)
    device.calibrate()  # 执行校准流程
    device.disconnect()
```

**校准流程**：
1. 连接设备
2. 卸力（disable torque）
3. 移动到中间位置 → 记录为零点（homing_offset）
4. 逐关节移动到极限位置 → 记录限位（range_min/max）
5. 保存校准文件到 `{calibration_dir}/{id}.json`

#### 3.6.2 lerobot-teleoperate

**功能**：主从遥操作

```python
# src/lerobot/scripts/lerobot_teleoperate.py
@draccus.wrap()
def teleoperate(cfg: TeleoperateConfig):
    robot = make_robot_from_config(cfg.robot)
    teleop = make_teleoperator_from_config(cfg.teleop)

    robot.connect()
    teleop.connect()

    while True:
        action = teleop.get_action()      # 读取主臂输入
        robot.send_action(action)         # 发送到从动臂

        if cfg.display_data:
            obs = robot.get_observation() # 获取观测
            display(obs)                  # Rerun 可视化
```

#### 3.6.3 lerobot-record

**功能**：数据采集

```python
# src/lerobot/scripts/lerobot_record.py
@draccus.wrap()
def record(cfg: RecordConfig):
    robot = make_robot_from_config(cfg.robot)
    teleop = make_teleoperator_from_config(cfg.teleop)
    dataset = LeRobotDataset(cfg.dataset.repo_id)

    for episode_idx in range(cfg.dataset.num_episodes):
        episode_data = []

        while not done:
            action = teleop.get_action()
            robot.send_action(action)
            observation = robot.get_observation()

            frame = {
                "action": action,
                "observation": observation,
                "timestamp": time.time(),
            }
            episode_data.append(frame)

        dataset.save_episode(episode_data)
```

#### 3.6.4 lerobot-train

**功能**：训练策略模型

```python
# src/lerobot/scripts/lerobot_train.py
@draccus.wrap()
def train(cfg: TrainPipelineConfig):
    # 1. 加载数据集
    datasets = make_dataset(cfg)

    # 2. 创建策略
    policy = make_policy(
        cfg.policy.type,
        dataset_stats=datasets[0].stats,
    )

    # 3. 优化器和调度器
    optimizer, scheduler = make_optimizer_and_scheduler(
        policy, cfg.optimizer
    )

    # 4. 训练循环
    for step in range(cfg.offline_steps):
        batch = next(dataloader)
        loss = policy.compute_loss(batch)

        optimizer.zero_grad()
        loss.backward()
        optimizer.step()

        if step % cfg.eval_freq == 0:
            eval_policy(policy, eval_envs)
```

---

## 4. Fronter Web 控制平台

### 4.1 整体架构

```
┌──────────────────────────────────────────────────────────────┐
│                        浏览器层                               │
│  ┌────────────────────────────────────────────────────┐     │
│  │               React + TypeScript                   │     │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐         │     │
│  │  │ Pages    │  │Components│  │ Stores   │         │     │
│  │  └──────────┘  └──────────┘  └──────────┘         │     │
│  │  ┌──────────────────────────────────────────┐      │     │
│  │  │         Services (API + WebSocket)        │      │     │
│  │  └──────────────────────────────────────────┘      │     │
│  └────────────────────────────────────────────────────┘     │
└───────────────────┬──────────────────────────────────────────┘
                    │ HTTP/WebSocket
┌───────────────────┼──────────────────────────────────────────┐
│                   ↓                                            │
│  ┌────────────────────────────────────────────────────┐     │
│  │                FastAPI Backend                     │     │
│  │  ┌──────────┐  ┌──────────┐  ┌──────────┐        │     │
│  │  │ API Routes│  │Services  │  │Process   │        │     │
│  │  │           │  │          │  │ Manager   │        │     │
│  │  └──────────┘  └──────────┘  └──────────┘        │     │
│  │  ┌──────────────────────────────────────────┐      │     │
│  │  │       WebSocket Handlers                 │      │     │
│  │  └──────────────────────────────────────────┘      │     │
│  └────────────────────────────────────────────────────┘     │
└───────────────────┬──────────────────────────────────────────┘
                    │ subprocess
┌───────────────────┼──────────────────────────────────────────┐
│                   ↓                                            │
│         LeRobot CLI 命令 (lerobot-*)                          │
└───────────────────────────────────────────────────────────────┘
```

### 4.2 前端架构

#### 4.2.1 状态管理 (Zustand)

**useDeviceStore** - 设备状态：
```typescript
interface DeviceState {
  ports: PortInfo[];
  cameras: CameraInfo[];
  selectedLeaderPort: string | null;
  selectedFollowerPort: string | null;

  // Actions
  setPorts: (ports: PortInfo[]) => void;
  selectLeaderPort: (port: string) => void;
  setCameras: (cameras: CameraInfo[]) => void;
}
```

**useCommandStore** - 命令执行状态：
```typescript
interface CommandState {
  currentCommand: string | null;
  commandStatus: 'idle' | 'running' | 'success' | 'error';
  commandOutput: string[];
  processId: number | null;

  executeCommand: (cmd: string, params: any) => Promise<void>;
  stopCommand: () => Promise<void>;
}
```

#### 4.2.2 核心组件

| 组件 | 路径 | 功能 |
|------|------|------|
| **PortFinder** | `components/PortFinder/` | 查找和选择串口 |
| **CameraFinder** | `components/CameraFinder/` | 查找和配置相机 |
| **CalibrationPanel** | `components/Calibrate/` | 机器人校准界面 |
| **TeleoperationPanel** | `components/Teleoperate/` | 遥操作控制界面 |
| **RecordPanel** | `components/Record/` | 数据采集界面 |
| **LogViewer** | `components/LogViewer/` | 实时日志显示 |

#### 4.2.3 API 服务封装

`services/api.ts`：
```typescript
class ApiClient {
  private baseUrl: string;

  // 端口相关
  async findPorts(): Promise<PortInfo[]>;
  async checkPortPermission(port: string): Promise<Permission>;

  // 相机相关
  async findCameras(type: string): Promise<CameraInfo[]>;

  // 命令执行
  async executeCommand(cmd: string, params: any): Promise<CommandResult>;
  async stopCommand(pid: number): Promise<void>;
}
```

`services/socket.ts`：
```typescript
class SocketClient {
  private socket: Socket;

  // 监听命令输出
  onCommandOutput(callback: (line: string) => void): void;

  // 监听命令状态
  onCommandStatus(callback: (status: CommandStatus) => void): void;

  // 发送交互式输入
  sendInput(input: string): void;
}
```

### 4.3 后端架构

#### 4.3.1 API 路由设计

| 路由 | 文件 | 功能 |
|------|------|------|
| `GET /api/system/info` | `system.py` | 系统信息 |
| `GET /api/ports/list` | `ports.py` | 列出所有串口 |
| `POST /api/ports/find` | `ports.py` | 交互式查找端口 |
| `GET /api/cameras/list` | `cameras.py` | 列出所有相机 |
| `POST /api/calibrate/start` | `calibrate.py` | 开始校准 |
| `POST /api/teleoperate/start` | `commands.py` | 开始遥操作 |
| `POST /api/record/start` | `record.py` | 开始数据采集 |
| `POST /api/train/start` | `train.py` | 开始训练 |
| `GET /api/datasets/list` | `datasets.py` | 列出数据集 |

#### 4.3.2 ProcessManager 进程管理

`app/utils/process_manager.py`：
```python
class ProcessManager:
    """管理 lerobot 子进程的生命周期"""

    def __init__(self):
        self.processes: Dict[str, subprocess.Popen] = {}
        self.output_queues: Dict[str, Queue] = {}

    async def execute_command(
        self,
        command_id: str,
        command: str,
        env: dict = None,
    ) -> None:
        """执行命令并实时捕获输出"""

        # 设置 conda 环境
        if os.getenv("CONDA_ENV"):
            command = f"conda run -n {os.getenv('CONDA_ENV')} {command}"

        process = subprocess.Popen(
            command,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            env=env,
            text=True,
        )

        self.processes[command_id] = process

        # 异步读取输出
        asyncio.create_task(self._read_output(process, command_id))

    async def _read_output(self, process, command_id):
        """实时读取进程输出并通过 WebSocket 推送"""
        for line in process.stdout:
            await sio.emit('command_output', {
                'commandId': command_id,
                'line': line.strip()
            })

        # 进程结束
        await sio.emit('command_status', {
            'commandId': command_id,
            'status': 'completed',
            'exitCode': process.returncode
        })

    async def stop_command(self, command_id: str) -> None:
        """停止正在执行的命令"""
        if command_id in self.processes:
            self.processes[command_id].terminate()
```

#### 4.3.3 PortService 端口服务

`app/services/port_service.py`：
```python
class PortService:
    """处理串口相关操作"""

    @staticmethod
    async def find_ports() -> List[PortInfo]:
        """查找所有可用串口"""
        import serial.tools.list_ports
        ports = serial.tools.list_ports.comports()
        return [
            PortInfo(
                device=port.device,
                description=port.description,
                hwid=port.hwid,
            )
            for port in ports
        ]

    @staticmethod
    async def check_permission(port: str) -> Permission:
        """检查端口权限"""
        import os
        return Permission(
            readable=os.access(port, os.R_OK),
            writable=os.access(port, os.W_OK),
        )

    @staticmethod
    async def grant_permission(port: str) -> bool:
        """授予权限（需要 sudo）"""
        subprocess.run(['sudo', 'chmod', '666', port])
        return True
```

### 4.4 WebSocket 通信协议

#### 4.4.1 服务端 → 客户端事件

```typescript
// 命令输出
{
  event: 'command_output',
  data: {
    commandId: string;
    line: string;
    timestamp: string;
  }
}

// 命令状态
{
  event: 'command_status',
  data: {
    commandId: string;
    status: 'running' | 'completed' | 'error';
    exitCode?: number;
  }
}

// 交互式输入请求
{
  event: 'input_required',
  data: {
    commandId: string;
    prompt: string;  // "Press ENTER to continue..."
    options: string[];
  }
}
```

#### 4.4.2 客户端 → 服务端事件

```typescript
// 执行命令
{
  event: 'execute_command',
  data: {
    command: string;     // 'lerobot-calibrate'
    params: object;      // { robot: {...} }
  }
}

// 发送交互式输入
{
  event: 'send_input',
  data: {
    commandId: string;
    input: string;
  }
}

// 停止命令
{
  event: 'stop_command',
  data: {
    commandId: string;
  }
}
```

---

## 5. 数据流与控制流

### 5.1 遥操作数据流

```
用户移动主臂
    ↓
SO100Leader.get_action()
    ↓
读取主臂关节位置 → action = {shoulder_pan.pos: 0.5, ...}
    ↓
WebSocket (可选：通过 Web 界面)
    ↓
SO100Follower.send_action(action)
    ↓
FeetechMotorsBus.write("Goal_Position", motor, value)
    ↓
串口发送指令到 ST3215 舵机
    ↓
舵机执行运动
    ↓
SO100Follower.get_observation()
    ↓
读取当前关节位置 + 相机图像
    ↓
Rerun 可视化显示
```

### 5.2 数据采集数据流

```
开始记录 (lerobot-record)
    ↓
初始化 LeRobotDataset
    ↓
循环（直到 episode 结束）：
    ├── 读取主臂输入: action = teleop.get_action()
    ├── 发送到从动臂: robot.send_action(action)
    ├── 读取观测: obs = robot.get_observation()
    ├── 添加到缓冲: episode_data.append({action, obs, timestamp})
    └── 显示实时数据 (可选)
    ↓
保存 Episode:
    ├── 状态/动作 → Parquet 文件
    ├── 图像帧 → MP4 视频 (H.264 编码)
    └── 更新索引 → info.json, episodes.json
    ↓
下一个 Episode (重复)
```

### 5.3 训练数据流

```
加载数据集 (LeRobotDataset)
    ↓
    ├── info.json: 元信息
    ├── episodes.json: episode 索引
    ├── stats.json: 数据统计（用于归一化）
    └── Parquet + MP4: 实际数据
    ↓
DataLoader 批量采样
    ↓
    ├── EpisodeAwareSampler: 保证 episode 边界
    └── VideoFrame 解码: 异步视频解码
    ↓
Policy.forward(batch)
    ↓
    ├── 输入: observation (图像 + 状态)
    ├── 编码: Vision Encoder (ResNet/CNN)
    ├── Transformer: 时序建模
    └── 输出: action 预测
    ↓
计算损失 (MSE/其他)
    ↓
反向传播 + 优化器更新
    ↓
保存 checkpoint → HuggingFace Hub / 本地
```

### 5.4 推理数据流

```
加载预训练策略 (Policy.from_pretrained)
    ↓
连接机器人 (robot.connect())
    ↓
循环：
    ├── 读取观测: obs = robot.get_observation()
    ├── 预处理: obs = pre_process(obs)  # 归一化、图像调整
    ├── 策略推理: action = policy.select_action(obs)
    ├── 后处理: action = post_process(action)  # 限幅、比例恢复
    ├── 发送动作: robot.send_action(action)
    └── 延迟: sleep(dt)  # 控制频率
```

---

## 6. 关键模块详解

### 6.1 相机系统

#### 6.1.1 相机抽象接口

```python
class Camera(abc.ABC):
    @abc.abstractmethod
    def connect(self) -> None:
        """连接相机"""

    @abc.abstractmethod
    def read(self) -> np.ndarray:
        """读取一帧图像 (H, W, 3)"""

    @abc.abstractmethod
    def disconnect(self) -> None:
        """断开连接"""
```

#### 6.1.2 OpenCV 相机实现

```python
class OpenCVCamera(Camera):
    def __init__(self, index_or_path: int | str, width: int, height: int, fps: int):
        self.cap = cv2.VideoCapture(index_or_path)
        self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        self.cap.set(cv2.CAP_PROP_FPS, fps)

    def read(self) -> np.ndarray:
        ret, frame = self.cap.read()
        if not ret:
            raise CameraReadError("Failed to read frame")
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
```

### 6.2 校准系统

#### 6.2.1 校准数据结构

```python
@dataclass
class MotorCalibration:
    """单个电机的校准数据"""
    homing_offset: float          # 零点偏移
    range_min: float              # 最小位置限位
    range_max: float              # 最大位置限位
    search_lower_limit: bool      # 是否搜索下限
    search_upper_limit: bool      # 是否搜索上限
```

#### 6.2.2 校准流程

```
1. 连接设备（不自动校准）
   robot.connect(calibrate=False)

2. 卸力（允许手动移动）
   robot.bus.disable_torque()

3. 零点校准（Homing）
   └── 用户手动移动到中间位置
       └── bus.set_half_turn_homings()
           └── 读取当前值 → homing_offset

4. 限位校准
   └── 用户手动移动每个关节到极限位置
       └── bus.record_min_max()
           └── 记录 range_min, range_max

5. 保存校准
   robot._save_calibration()
   └── 写入 {calibration_dir}/{id}.json
```

### 6.3 Rerun 可视化

#### 6.3.1 集成方式

```python
from lerobot.common.policies.act import ACTPolicy
from rerun_sdk import Pinhole

# 在遥操作中启用
if display_data:
    rr.init("lerobot_teleop", spawn=True)
    rr.connect(ws://127.0.0.1:9876)

# 记录观测
rr.set_time_sequence("step", step_idx)
rr.log("observation/joint_pos", rr.Array(joint_positions))
rr.log("observation/image", rr.Image(image))
rr.log("robot/arms", rr.Transform3D(arm_transforms))
```

#### 6.3.2 Web 嵌入

```typescript
// 前端 iframe 嵌入 Rerun 可视化
<IframeEmbed
  src={`https://app.rerun.io/version/0.20.3/index.html?url=ws://127.0.0.1:9876`}
  title="Robot Visualization"
/>
```

### 6.4 HuggingFace Hub 集成

#### 6.4.1 上传数据集

```python
from huggingface_hub import HfApi

api = HfApi()
api.create_repo(
    repo_id="username/my_robot_dataset",
    repo_type="dataset",
    private=False,
)

api.upload_folder(
    repo_id="username/my_robot_dataset",
    folder_path=dataset.root,
    repo_type="dataset",
)
```

#### 6.4.2 保存策略模型

```python
policy.save_pretrained("outputs/my_policy")

# 推送
api.push_to_hub(
    repo_id="username/my_act_policy",
    folder_path="outputs/my_policy",
)
```

---

## 7. 扩展开发指南

### 7.1 添加新的机器人类型

#### 步骤 1：创建配置类

```python
# src/lerobot/robots/my_robot/config.py
from lerobot.robots.config import RobotConfig

@dataclass
class MyRobotConfig(RobotConfig):
    port: str = "/dev/ttyACM0"
    camera_index: int = 0
    some_param: float = 1.0
```

#### 步骤 2：实现 Robot 类

```python
# src/lerobot/robots/my_robot/robot.py
from lerobot.robots.robot import Robot

class MyRobot(Robot):
    config_class = MyRobotConfig
    name = "my_robot"

    def __init__(self, config: MyRobotConfig):
        super().__init__(config)
        self.config = config
        # 初始化硬件...

    @property
    def observation_features(self) -> dict:
        return {
            "joint.pos": float,
            "camera": (480, 640, 3),
        }

    @property
    def action_features(self) -> dict:
        return {"joint.pos": float}

    def connect(self, calibrate: bool = True):
        # 连接硬件...

    def get_observation(self) -> dict:
        return {"joint.pos": 0.5, "camera": image}

    def send_action(self, action: dict) -> dict:
        # 发送动作...
        return action

    def disconnect(self):
        # 断开连接...
```

#### 步骤 3：注册到 `__init__.py`

```python
# src/lerobot/robots/__init__.py
from .my_robot import MyRobot, MyRobotConfig

__all__ = [..., "MyRobot", "MyRobotConfig"]
```

#### 步骤 4：添加到脚本导入

```python
# src/lerobot/scripts/lerobot_calibrate.py
from lerobot.robots import (  # noqa: F401
    ...
    my_robot,
)
```

### 7.2 添加新的策略

#### 步骤 1：定义配置

```python
# src/lerobot/policies/my_policy/config.py
from lerobot.configs.policies import PreTrainedConfig

@dataclass
class MyPolicyConfig(PreTrainedConfig):
    hidden_dim: int = 256
    num_layers: int = 4
```

#### 步骤 2：实现策略类

```python
# src/lerobot/policies/my_policy/model.py
from lerobot.policies.pretrained import PreTrainedPolicy

class MyPolicy(PreTrainedPolicy):
    config_class = MyPolicyConfig
    name = "my_policy"

    def __init__(self, config: MyPolicyConfig):
        super().__init__(config)
        self.encoder = nn.Conv2d(3, 64, 7, 3)
        self.transformer = nn.TransformerEncoder(...)
        self.head = nn.Linear(..., action_dim)

    def forward(self, batch):
        obs = batch["observation"]
        # 编码观测
        features = self.encoder(obs["image"])
        # Transformer 处理
        seq = self.transformer(features)
        # 预测动作
        action = self.head(seq)
        return {"action": action}
```

#### 步骤 3：注册到工厂

```python
# src/lerobot/policies/factory.py
POLICY_REGISTRY = {
    ...
    "my_policy": MyPolicy,
}
```

### 7.3 添加 Fronter Web 功能

#### 步骤 1：添加后端 API

```python
# app/api/my_feature.py
from fastapi import APIRouter
from app.models.response import ApiResponse

router = APIRouter()

@router.post("/api/my_feature/action")
async def my_action(params: dict):
    # 执行操作...
    return ApiResponse(data={"result": "success"})
```

#### 步骤 2：注册到 main.py

```python
# app/main.py
from app.api import my_feature

app.include_router(my_feature.router, tags=["my_feature"])
```

#### 步骤 3：添加前端组件

```typescript
// src/components/MyFeature/index.tsx
import React from 'react';

export const MyFeature: React.FC = () => {
  const handleClick = async () => {
    await apiClient.myAction({ param: 'value' });
  };

  return <button onClick={handleClick}>Execute</button>;
};
```

#### 步骤 4：添加路由

```typescript
// src/router.tsx
{
  path: 'my-feature',
  element: <MyFeature />
}
```

### 7.4 调试技巧

#### 7.4.1 串口调试

```bash
# 查看所有串口
python -m serial.tools.list_ports -v

# 读取串口数据
sudo cat /dev/ttyACM0

# 测试舵机通信
pip install pyserial
python -c "import serial; s = serial.Serial('/dev/ttyACM0', 1000000)"
```

#### 7.4.2 相机调试

```bash
# 列出相机
ls -l /dev/video*

# 测试 OpenCV 相机
python -c "import cv2; cap = cv2.VideoCapture(0); print(cap.isOpened())"

# 查看相机信息
v4l2-ctl --list-devices
v4l2-ctl -d /dev/video0 --list-formats
```

#### 7.4.3 策略调试

```python
# 可视化数据集
lerobot-dataset-viz --repo-id lerobot/aloha_mobile_cabinet

# 检查数据统计
from lerobot.datasets import LeRobotDataset
ds = LeRobotDataset("lerobot/aloha_mobile_cabinet")
print(ds.stats)
```

---

## 附录

### A. 常用命令速查

```bash
# 硬件相关
lerobot-find-port                    # 查找串口
lerobot-find-cameras opencv          # 查找相机
lerobot-calibrate                    # 校准机器人

# 数据采集
lerobot-teleoperate                  # 遥操作
lerobot-record                       # 采集数据集
lerobot-replay                       # 回放数据集

# 训练与评估
lerobot-train                        # 训练策略
lerobot-eval                         # 评估策略

# 工具
lerobot-dataset-viz                  # 可视化数据集
lerobot-info                         # 系统信息
```

### B. 环境变量

```bash
# Conda 环境设置
export CONDA_ENV=lerobot             # 子进程使用的环境

# 本地缓存路径
export HF_HOME=/path/to/cache        # HuggingFace 缓存
export LEROBOT_CACHE=/path/to/cache  # LeRobot 缓存

# API Token
export HF_TOKEN=hf_xxxxx             # HuggingFace Token
```

### C. 故障排除

| 问题 | 可能原因 | 解决方案 |
|------|----------|----------|
| 串口权限被拒绝 | 用户不在 dialout 组 | `sudo usermod -aG dialout $USER` |
| 相机无法打开 | 被其他程序占用 | `sudo lsof /dev/video*` |
| 训练内存溢出 | 批量大小过大 | 减少 `batch_size` |
| Rerun 无显示 | 混合内容问题 | 使用 HTTPS 访问前端 |
| 导入错误 | 依赖未安装 | `pip install -e ".[all]"` |

### D. 参考资料

- [LeRobot 官方文档](https://huggingface.co/docs/lerobot)
- [HuggingFace Hub](https://huggingface.co/lerobot)
- [Draccus 配置框架](https://github.com/draccus/draccus)
- [Rerun 可视化](https://rerun.io/)
- [FastAPI 文档](https://fastapi.tiangolo.com/)
- [React 文档](https://react.dev/)

---

**文档版本**: 1.0
**最后更新**: 2026-03-17
**维护者**: LeRobot COBOT 项目组
