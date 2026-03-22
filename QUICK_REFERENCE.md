# LeRobot COBOT 快速参考指南

## 目录结构速查

```
关键目录速查：
├── src/lerobot/
│   ├── robots/           → 机器人实现 [添加新机器人]
│   ├── policies/         → ML 策略 [添加新策略]
│   ├── datasets/         → 数据集处理 [数据处理]
│   ├── scripts/          → CLI 命令 [命令行工具]
│   └── motors/           → 电机驱动 [硬件接口]
│
├── fronter/
│   ├── fronter-web/src/
│   │   ├── components/   → React 组件 [UI 组件]
│   │   ├── stores/       → Zustand 状态 [状态管理]
│   │   └── services/     → API 客户端 [API 调用]
│   └── fronter-backend/app/
│       ├── api/          → REST 路由 [API 端点]
│       └── services/     → 业务逻辑 [后端服务]
```

## 常用命令速查

### 开发命令

```bash
# 安装与配置
cd lerobot_cobot_front
pip install -e .
pip install -e ".[feetech,realsense]"

# 查找硬件
lerobot-find-port                      # 查找串口设备
lerobot-find-cameras opencv            # 查找相机

# 机器人操作
lerobot-calibrate \
  --robot.type=so100_follower \
  --robot.port=/dev/ttyACM0 \
  --robot.id=my_arm

lerobot-teleoperate \
  --robot.type=so100_follower \
  --robot.port=/dev/ttyACM0 \
  --teleop.type=so100_leader \
  --teleop.port=/dev/ttyACM1 \
  --display_data=true

# 数据采集
lerobot-record \
  --robot.type=so100_follower \
  --robot.port=/dev/ttyACM0 \
  --teleop.type=so100_leader \
  --teleop.port=/dev/ttyACM1 \
  --dataset.repo_id=username/dataset_name \
  --dataset.num_episodes=10 \
  --dataset.fps=30

# 训练与评估
lerobot-train \
  --policy=act \
  --dataset.repo_id=lerobot/aloha_mobile_cabinet

lerobot-eval \
  --policy.path=lerobot/pi0_libero_finetuned \
  --env.type=libero \
  --eval.n_episodes=10
```

### Web 界面命令

```bash
# 后端启动
cd fronter/fronter-backend
export CONDA_ENV=lerobot  # 确保子进程使用正确环境
uvicorn app.main:socket_app --reload --host 0.0.0.0 --port 8000

# 前端启动
cd fronter/fronter-web
npm install
npm run dev              # http://localhost:5173
```

### 测试命令

```bash
# 运行测试
pytest -sv ./tests                    # 全部测试
pytest -sv tests/test_*.py           # 单个文件
pytest -sv tests/robots/test_so100_follower.py  # 特定测试

# 代码检查
pre-commit run --all-files            # 运行所有检查
ruff format .                         # 格式化代码
ruff check .                          # 检查代码
```

## 核心概念速查

### Robot 接口

```python
from lerobot.robots import make_robot_from_config

# 创建机器人
robot = make_robot_from_config(config)
robot.connect()

# 读取观测
obs = robot.get_observation()
# {'shoulder_pan.pos': 0.5, 'elbow_flex.pos': -0.3, 'camera': ndarray(...)}

# 发送动作
action = {'shoulder_pan.pos': 0.6, 'elbow_flex.pos': -0.2}
robot.send_action(action)

# 断开连接
robot.disconnect()
```

### Policy 接口

```python
from lerobot.policies import make_policy

# 加载预训练策略
policy = make_policy(
    "act",
    dataset_stats={"observation": {...}, "action": {...}}
)

# 从预训练模型加载
policy = ACTPolicy.from_pretrained("lerobot/aloha_mobile_cabinet_act")

# 选择动作
action = policy.select_action(observation)
```

### Dataset 接口

```python
from lerobot.datasets import LeRobotDataset

# 加载数据集
dataset = LeRobotDataset("lerobot/aloha_mobile_cabinet")

# 访问数据
print(len(dataset))                   # 总帧数
frame = dataset[0]                    # 单帧
episode = dataset.load_episode(0)     # 整个 episode

# 创建新数据集
dataset = LeRobotDataset.create("username/my_dataset")
dataset.save_episode(episode_data)
dataset.push_to_hub()
```

## 配置文件示例

### Robot 配置

```python
# config_so100_follower.py
@dataclass
class SO100FollowerConfig(RobotConfig):
    # 基础配置
    id: str = "so100_follower"
    port: str = "/dev/ttyACM0"

    # 相机配置
    cameras: dict[str, OpenCVCameraConfig] = field(default_factory=dict)

    # 其他参数
    use_degrees: bool = False
```

### Policy 配置

```python
# configs/policies/act.yaml
policy:
  type: "act"

  # 模型参数
  embed_dim: 512
  num_layers: 4
  num_heads: 8

  # 训练参数
  batch_size: 64
  learning_rate: 1e-4
```

### 训练配置

```python
# configs/train.py
@dataclass
class TrainPipelineConfig:
    # 数据集
    dataset: LeRobotDatasetConfig

    # 策略
    policy: PreTrainedPolicyConfig

    # 训练
    offline_steps: 50000
    eval_freq: 5000
    save_freq: 10000
```

## 常见任务快速指南

### 添加新机器人

```
1. 创建 src/lerobot/robots/my_robot/
   ├── config.py        # MyRobotConfig
   └── robot.py         # MyRobot 类

2. 更新 src/lerobot/robots/__init__.py
   from .my_robot import MyRobot, MyRobotConfig

3. 更新脚本导入
   # src/lerobot/scripts/*.py
   from lerobot.robots import my_robot

4. 测试
   lerobot-calibrate --robot.type=my_robot
```

### 采集新数据集

```
1. 准备机器人
   lerobot-calibrate --robot.type=so100_follower --robot.port=/dev/ttyACM0

2. 配置相机
   --robot.cameras="{front: {type: opencv, index_or_path: 0}}"

3. 开始采集
   lerobot-record \
     --robot.type=so100_follower \
     --robot.port=/dev/ttyACM0 \
     --teleop.type=so100_leader \
     --teleop.port=/dev/ttyACM1 \
     --dataset.repo_id=username/my_dataset \
     --dataset.num_episodes=50 \
     --dataset.fps=30

4. 推送到 Hub
   # 设置 HF_TOKEN 后会自动推送
```

### 训练自定义策略

```
1. 准备数据集
   dataset = LeRobotDataset("username/my_dataset")

2. 创建配置
   # configs/policies/my_policy.yaml

3. 开始训练
   lerobot-train \
     --policy=my_policy \
     --dataset.repo_id=username/my_dataset \
     --training.offline_steps=100000

4. 监控训练
   tensorboard --logdir outputs/
```

### 部署策略到机器人

```
1. 加载策略
   policy = Policy.from_pretrained("username/my_policy")

2. 连接机器人
   robot = make_robot_from_config(config)
   robot.connect()

3. 推理循环
   while True:
       obs = robot.get_observation()
       action = policy.select_action(obs)
       robot.send_action(action)
```

## 调试技巧

### 检查硬件连接

```bash
# 串口
ls -l /dev/tty* | grep ACM
sudo chmod 666 /dev/ttyACM0

# 相机
ls -l /dev/video*
v4l2-ctl --list-devices

# 测试舵机通信
python -c "from lerobot.motors.feetech import FeetechMotorsBus; ..."
```

### 数据集可视化

```bash
# 可视化单个 episode
lerobot-dataset-viz \
  --repo-id lerobot/aloha_mobile_cabinet \
  --episode-index 0

# 检查数据统计
from lerobot.datasets import LeRobotDataset
ds = LeRobotDataset("lerobot/aloha_mobile_cabinet")
print(ds.stats)
```

### 策略调试

```python
# 单步推理
policy.eval()
with torch.no_grad():
    batch = next(iter(dataloader))
    output = policy(batch)
    print(output)

# 可视化注意力权重
# (需要在策略代码中添加 hooks)
```

## 故障排除速查表

| 症状 | 可能原因 | 快速修复 |
|------|----------|----------|
| `Permission denied: /dev/ttyACM0` | 用户不在 dialout 组 | `sudo usermod -aG dialout $USER` |
| `Camera not found` | 相机被占用或权限问题 | `sudo chmod 666 /dev/video0` |
| `Motor calibration failed` | 校准文件损坏 | 删除 `~/.cache/huggingface/lerobot/calibration/` |
| `CUDA out of memory` | 批量大小过大 | 减少 `batch_size` 或使用 CPU |
| `ImportError: xxx` | 依赖未安装 | `pip install -e ".[all]"` |
| `WebSocket connection failed` | 后端未启动或端口冲突 | 检查 `localhost:8000` |
| Rerun 不显示 | 混合内容限制 | 使用 HTTPS 访问前端 |

## 环境变量参考

```bash
# Conda 环境
export CONDA_ENV=lerobot              # 子进程环境

# 缓存路径
export HF_HOME=/path/to/cache         # HuggingFace 缓存
export LEROBOT_CACHE=/path/to/cache   # LeRobot 特定缓存

# API Token
export HF_TOKEN=hf_xxxxxxxxxxxxxx     # HuggingFace Token
export WANDB_API_KEY=xxx              # Weights & Biases

# 后端配置
export CORS_ORIGINS=http://localhost:3000,http://localhost:5173
export LOG_LEVEL=INFO
export TUTORIAL_PATH=/path/to/tutorials
```

## 重要文件路径

```bash
# LeRobot 数据
~/.cache/huggingface/lerobot/
├── calibration/              # 校准文件
│   └── robots/
│       └── {robot_type}/
│           └── {id}.json
├── datasets/                 # 数据集缓存
│   └── {username}/{dataset}/
└── hub/                      # 模型缓存

# Fronter 配置
fronter/fronter-backend/
├── .env                      # 环境变量
└── app/                      # 应用代码

fronter/fronter-web/
├── .env                      # 前端环境变量
├── vite.config.ts            # Vite 配置
└── tsconfig.json             # TypeScript 配置
```

## 相关资源链接

- 📖 [LeRobot 官方文档](https://huggingface.co/docs/lerobot)
- 🤗 [HuggingFace Hub](https://huggingface.co/lerobot)
- 💬 [Discord 社区](https://discord.gg/q8Dzzpym3f)
- 📝 [项目 GitHub](https://github.com/huggingface/lerobot)
- 🎬 [视频教程](https://huggingface.co/spaces/lerobot/robot-learning-tutorial)

---

**提示**: 完整的架构详解请参考 `PROJECT_ARCHITECTURE.md`
