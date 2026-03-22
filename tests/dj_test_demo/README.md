# 导航 + 机械臂抓取/放置 串联任务

本目录提供「建图 → 导航到指定位置 → 抓取 → 导航到另一位置 → 放置」的完整方案与一键脚本，结合：

- **wheelque_ws**：底盘建图与 Nav2 导航（只有物理位置、没有地图坐标时，通过「教导取放点」得到坐标）
- **lerobot_cobot_front-main**：机械臂抓取/放置（训练好的 ACT 模型 + `lerobot-record` 带 policy 跑 1 个 episode，与 `run_record_demo.py` 相同方式）

---

## 一、方案概述

| 阶段 | 内容 |
|------|------|
| 1. 建图 | 用 wheelque_ws 对目标场景建图并保存地图（得到 `.yaml` + `.pgm`） |
| 2. 教导取放点 | 加载该地图并启动导航后，把机器人开到「抓取位置」和「放置位置」，用脚本**记录当前位姿**为地图坐标，解决「只有物理位置、没有坐标」的问题 |
| 3. 一键任务 | 运行 `run_nav_grasp_place.py`：按配置先导航到抓取点 → 执行抓取（policy）→ 导航到放置点 → 执行放置（policy） |

**核心思路**：  
- 坐标来源：不依赖手动测量，用 **AMCL 当前位姿**（`/amcl_pose`）在「教导」时写入 YAML。  
- 抓取/放置：与 `run_record_demo.py` 一致，用 **lerobot-record + policy** 控制机械臂执行 1 个 episode。

---

## 二、环境与依赖

- **wheelque_ws**：已编译并可 `source install/setup.bash`；能正常建图、保存地图、启动 Nav2 导航（参见 wheelque_ws 的 README）。
- **lerobot_cobot_front-main**：已安装依赖；具备训练好的抓取（及可选放置）模型；机械臂、相机、串口与 `run_record_demo.py` 要求一致。
- **硬件**：底盘 + 雷达（建图/导航）、机械臂（抓取/放置）、相机（policy 输入）。
- **同一台机器**：导航脚本与抓取脚本均在本机执行；若底盘/机械臂在不同机器，需自行把「导航到某点」与「在本机执行 lerobot-record」的调用关系理清（例如通过 SSH 或 ROS 多机）。

---

## 三、建图（wheelque_ws）

1. 启动底盘、雷达、建图（如 SLAM Toolbox / Cartographer）、RViz。
2. 控制底盘跑完目标区域后，保存地图，例如：
   ```bash
   # 在 wheelque_ws 下
   source install/setup.bash
   ros2 run nav2_map_server map_saver_cli -f /path/to/my_map
   ```
3. 得到 `my_map.yaml` 与 `my_map.pgm`，记下路径，后面配置里会用到（如 `map_path`）。

---

## 四、教导取放点（把物理位置变成地图坐标）

你只有「现实世界里的抓取位置、放置位置」，没有它们在 map 里的坐标。做法是：**在已加载地图的导航下，把车开到这两个位置，用当前机器人位姿作为该点的地图坐标**。

### 4.1 原理

- 导航运行时，AMCL 会发布机器人在 map 系下的位姿：话题 `/amcl_pose`（`geometry_msgs/PoseWithCovarianceStamped`）。
- 教导脚本订阅该话题，在您按键时把**当前位姿**的 `x, y, yaw` 写入 YAML，作为 `pick_pose` 或 `place_pose`。

这样就不需要手算坐标，只需「开车到点 + 按键保存」。

### 4.2 操作步骤

1. **启动导航并加载刚建好的地图**（在 wheelque_ws 下）：
   ```bash
   source install/setup.bash
   ros2 launch wheeltec_nav2 wheeltec_nav2.launch.py map:=/path/to/my_map.yaml
   ```
2. 在 RViz 中给一个 **2D Pose Estimate** 做初始定位（或等 AMCL 收敛）。
3. **另开终端**，运行教导脚本（wheelque_ws 下）：
   ```bash
   cd /path/to/wheelque_ws
   source install/setup.bash
   python3 scripts/teach_waypoints.py --output task_waypoints.yaml
   ```
4. 用**键盘控制底盘**（如 `wheeltec_keyboard`）把机器人开到**抓取位置**（机械臂能抓取的位置），在教导脚本终端按 **`p`**，保存为抓取点。
5. 再把机器人开到**放置位置**，在教导脚本终端按 **`q`**，保存为放置点。
6. `Ctrl+C` 退出脚本。会生成 `task_waypoints.yaml`，内容形如：
   ```yaml
   pick_pose: {x: 1.23, y: -0.45, yaw: 0.1}
   place_pose: {x: 2.0, y: 0.5, yaw: 1.57}
   ```

若 AMCL 话题被 remap（例如带命名空间），可使用：

```bash
python3 scripts/teach_waypoints.py --output task_waypoints.yaml --topic /你的命名空间/amcl_pose
```

### 4.3 把教导结果填进任务配置

把 `task_waypoints.yaml` 里的 `pick_pose`、`place_pose` 复制到本目录的 **task_config.yaml**（见下一节）中对应字段；或直接把 `task_waypoints.yaml` 内容合并进 `task_config.yaml` 的 `pick_pose` / `place_pose`。

---

## 五、任务配置 task_config.yaml

复制示例并按本机环境修改：

```bash
cp tests/dj_test_demo/task_config_example.yaml tests/dj_test_demo/task_config.yaml
```

主要字段说明：

| 字段 | 说明 |
|------|------|
| `map_path` | 建图得到的地图 YAML 的**绝对路径**（与 .pgm 同目录） |
| `pick_pose` / `place_pose` | 上一步教导得到的 `x, y, yaw`（yaw 单位：弧度） |
| `wheelque_ws_install` | wheelque_ws 的 **install** 目录绝对路径（用于 source 后调导航脚本） |
| `wheelque_ws_scripts` | wheelque_ws 的 **scripts** 目录绝对路径（`nav_waypoints.py`、`teach_waypoints.py` 所在目录） |
| `robot_port`、`robot_id`、`cameras` | 与 `run_record_demo.py` 一致，机械臂与相机配置 |
| `grasp_policy_path` | 抓取用模型路径（相对 lerobot 项目根或绝对路径） |
| `grasp_dataset_repo`、`grasp_task` | 抓取时 lerobot-record 的 dataset、task（可与 run_record_demo 一致） |
| `place_policy_path`、`place_dataset_repo`、`place_task` | 放置阶段同理；可与抓取共用同一 policy，或单独「放置」模型 |
| `grasp_timeout_sec` / `place_timeout_sec` | 单次 lerobot-record 最长运行时间（秒），超时则终止该步 |

---

## 六、运行一键任务（导航 + 抓取 + 放置）

### 6.1 启动导航（必须先做）

在 **wheelque_ws** 下启动导航并加载**同一张地图**（与 `task_config.yaml` 里 `map_path` 一致）：

```bash
cd /path/to/wheelque_ws
source install/setup.bash
ros2 launch wheeltec_nav2 wheeltec_nav2.launch.py map:=/path/to/my_map.yaml
```

保持该终端运行；RViz 可选，用于观察。

### 6.2 运行串联脚本（lerobot 项目根目录）

在**另一个终端**（lerobot 环境，可与 conda/venv 一致）：

```bash
cd /path/to/lerobot_cobot_front-main
python tests/dj_test_demo/run_nav_grasp_place.py --config tests/dj_test_demo/task_config.yaml
```

脚本会依次：

1. 调用 wheelque_ws 的 `nav_waypoints.py`，导航到 **pick_pose**；
2. 执行 **抓取**：`lerobot-record` + 配置中的 `grasp_policy_path`，1 个 episode（与 `run_record_demo.py` 相同方式）；
3. 再调用 `nav_waypoints.py`，导航到 **place_pose**；
4. 执行 **放置**：`lerobot-record` + `place_policy_path`，1 个 episode。

可选参数：

- `--skip-grasp`：只做「导航到抓取点 → 导航到放置点 → 放置」（跳过抓取）；
- `--skip-place`：只做「导航到抓取点 → 抓取 → 导航到放置点」（不执行放置）。

---

## 七、脚本与文件一览

| 文件 | 用途 |
|------|------|
| **wheelque_ws/scripts/teach_waypoints.py** | 教导取放点：订阅 `/amcl_pose`，按键 `p`/`q` 保存当前位姿到 YAML |
| **wheelque_ws/scripts/nav_waypoints.py** | 按 YAML 航点导航（被串联脚本调用来去 pick/place） |
| **task_config_example.yaml** | 任务配置示例；复制为 `task_config.yaml` 并修改 |
| **run_nav_grasp_place.py** | 一键执行：导航→抓取→导航→放置 |
| **run_record_demo.py** | 原有演示：仅连续两次 lerobot-record（不带导航） |

---

## 八、常见问题

**Q：没有地图坐标，只有现实中的位置怎么办？**  
A：用「教导取放点」：先建图并启动导航，把车开到该位置，运行 `teach_waypoints.py` 并按 `p` 或 `q`，即可把该点的地图坐标写入 YAML。这是推荐做法。

**Q：能否在 RViz 里点击得到坐标？**  
A：可以。在已加载地图的 RViz 里用「Publish Point」会得到该点的坐标，您可手动填入 `task_config.yaml` 的 `pick_pose`/`place_pose`。但教导方式更简单且与当前机器人朝向一致。

**Q：抓取/放置用的是什么？**  
A：与 `run_record_demo.py` 相同：**lerobot-record** 指定 `--policy.path=...`，跑 **1 个 episode**，由 policy 控制机械臂完成一次抓取或放置。如需「只推理、不录数据」，可自行改为调用 lerobot 的 eval 接口，本方案为最小改动、直接复用 record+policy。

**Q：导航和 lerobot 不在同一台机器？**  
A：本脚本假定在同一台机器上：先 `source wheelque_ws` 调导航脚本，再在本机起 lerobot-record。若底盘/机械臂分布多机，需自行把「导航目标」与「在哪台机器执行 record」通过 SSH 或 ROS 多机协调好。

**Q：教导时按 p/q 没反应？**  
A：确认导航已启动且 AMCL 在发布：`ros2 topic echo /amcl_pose` 应有数据。若话题被 remap，用 `--topic` 指定正确话题。

**Q：地图和代价地图差 90°？**  
A：属于 wheelque_ws 建图/地图朝向问题，见 wheelque_ws README 中「代价地图与保存的地图相差 90°」的解决办法（如地图 yaml 的 `origin` 第三项 yaw）。

---

## 九、流程小结

1. **建图**（wheelque_ws）→ 保存地图。  
2. **教导取放点**：启动导航 + `teach_waypoints.py`，把车开到抓取/放置位置，按 `p`/`q` 得到 `pick_pose`、`place_pose`。  
3. **配置**：复制 `task_config_example.yaml` 为 `task_config.yaml`，填写 `map_path`、`pick_pose`、`place_pose`、wheelque 路径、policy 路径与相机/机械臂参数。  
4. **一键任务**：先起导航（带同一地图），再运行 `run_nav_grasp_place.py`，完成「导航→抓取→导航→放置」。

上述方案用「教导」解决「只有物理位置没有坐标」的问题，用现有 lerobot-record+policy 完成抓取与放置，便于封装成单脚本一次跑完。
