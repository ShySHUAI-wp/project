# Copyright 2024 The HuggingFace Inc. team. All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
通过遥操作控制机械臂的脚本。
Simple script to control a robot from teleoperation.

Example:

```shell
lerobot-teleoperate \
    --robot.type=so101_follower \
    --robot.port=/dev/tty.usbmodem58760431541 \
    --robot.cameras="{ front: {type: opencv, index_or_path: 0, width: 1920, height: 1080, fps: 30}}" \
    --robot.id=black \
    --teleop.type=so101_leader \
    --teleop.port=/dev/tty.usbmodem58760431551 \
    --teleop.id=blue \
    --display_data=true
```

Example teleoperation with bimanual so100:

```shell
lerobot-teleoperate \
  --robot.type=bi_so100_follower \
  ...
```

"""

import logging  # 日志模块
import signal  # 信号处理（如 SIGUSR1 急停、SIGTERM 泄力）
import time  # 计时与 sleep
from dataclasses import asdict, dataclass  # 配置类与转字典
from pprint import pformat  # 格式化打印配置

import rerun as rr  # 可视化库，用于在 Rerun 中显示观测与动作

# -----------------------------------------------------------------------------
# 急停/泄力 全局标志（由信号处理器设置，主循环读取，优先级最高）
# - hold_position_mode[0]==True：急停模式，主循环不再跟主控臂，改为用从动臂当前位置作为目标发给自己，机械臂定住
# - exit_requested[0]==True：泄力/退出，主循环 break，finally 中执行 robot.disconnect() 卸力并关串口
# -----------------------------------------------------------------------------
hold_position_mode: list[bool] = [False]  # 急停标志，用列表以便在信号处理器中可修改
exit_requested: list[bool] = [False]  # 泄力/退出标志，用列表以便在信号处理器中可修改


def _signal_hold_position(signum, frame):
    """SIGUSR1 处理器：仅设置急停标志，主循环下一拍进入「保持当前位置」逻辑。由后端 POST /commands/emergency-hold 触发。"""
    hold_position_mode[0] = True  # 置为 True，主循环下一拍进入急停逻辑
    logging.getLogger(__name__).info("SIGUSR1 received: hold_position_mode=True (emergency hold)")  # 记录日志


def _signal_exit(signum, frame):
    """SIGTERM 处理器：设置退出标志，主循环 break 后执行 finally，robot.disconnect() 卸力并关串口。由后端「泄力」停止命令触发。"""
    exit_requested[0] = True  # 置为 True，主循环 break 后执行 finally 卸力
    logging.getLogger(__name__).info("SIGTERM received: exit_requested=True (will disconnect and disable torque)")  # 记录日志


from lerobot.cameras.opencv.configuration_opencv import OpenCVCameraConfig  # noqa: F401  # OpenCV 相机配置（供解析器注册）
from lerobot.cameras.realsense.configuration_realsense import RealSenseCameraConfig  # noqa: F401  # RealSense 相机配置（供解析器注册）
from lerobot.configs import parser  # 命令行/配置解析器
from lerobot.processor import (  # 动作与观测的处理管道
    RobotAction,
    RobotObservation,
    RobotProcessorPipeline,
    make_default_processors,  # 创建默认的遥操→机器人动作、观测处理器
)
from lerobot.robots import (  # noqa: F401  # 机械臂实现（供解析器注册与工厂使用）
    Robot,
    RobotConfig,
    bi_so100_follower,
    earthrover_mini_plus,
    hope_jr,
    koch_follower,
    make_robot_from_config,
    omx_follower,
    so100_follower,
    so101_follower,
)
from lerobot.teleoperators import (  # noqa: F401  # 遥操作设备实现（供解析器注册与工厂使用）
    Teleoperator,
    TeleoperatorConfig,
    bi_so100_leader,
    gamepad,
    homunculus,
    keyboard,
    koch_leader,
    make_teleoperator_from_config,
    omx_leader,
    so100_leader,
    so101_leader,
)
from lerobot.utils.import_utils import register_third_party_plugins  # 注册第三方插件
from lerobot.utils.robot_utils import gradual_move_to_first_target, precise_sleep  # 高精度 sleep，用于控制循环频率
from lerobot.utils.utils import init_logging, move_cursor_up  # 初始化日志、控制台光标上移
from lerobot.utils.visualization_utils import init_rerun, log_rerun_data  # 初始化 Rerun、记录观测与动作到 Rerun


@dataclass
class TeleoperateConfig:  # 遥操作脚本的配置类（由 parser 从命令行填充）
    # TODO: pepijn, steven: if more robots require multiple teleoperators (like lekiwi) its good to make this possibele in teleop.py and record.py with List[Teleoperator]
    teleop: TeleoperatorConfig  # 主控端（遥操作设备）配置
    robot: RobotConfig  # 从动机械臂配置
    fps: int = 60  # 控制循环最大帧率（帧/秒）
    teleop_time_s: float | None = None  # 遥操作最长时长（秒），None 表示不限制
    display_data: bool = False  # 是否在控制台和 Rerun 中显示观测与动作
    display_ip: str | None = None  # 远程 Rerun 服务端 IP
    display_port: int | None = None  # 远程 Rerun 服务端端口
    display_compressed_images: bool = False  # 是否在 Rerun 中显示压缩后的图像


def teleop_loop(
    teleop: Teleoperator,  # 主控端实例（如 so101_leader）
    robot: Robot,  # 从动机械臂实例
    fps: int,  # 目标循环频率
    teleop_action_processor: RobotProcessorPipeline[tuple[RobotAction, RobotObservation], RobotAction],  # 主控原始动作 → 机器人空间动作
    robot_action_processor: RobotProcessorPipeline[tuple[RobotAction, RobotObservation], RobotAction],  # 机器人动作再处理（如校准映射）
    robot_observation_processor: RobotProcessorPipeline[RobotObservation, RobotObservation],  # 从动臂观测处理（如用于可视化）
    display_data: bool = False,  # 是否显示数据
    duration: float | None = None,  # 最长运行时长（秒）
    display_compressed_images: bool = False,  # 是否压缩图像再送 Rerun
):
    """
    遥操作主循环：持续从主控端读取动作，经 pipeline 处理后发给从动臂，可选显示观测与动作。
    以指定频率运行，直到达到时长或收到中断/泄力。
    """

    display_len = max(len(key) for key in robot.action_features)  # 用于控制台对齐的动作名最大长度
    start = time.perf_counter()  # 记录开始时间，用于 duration 判断
    first_frame = True  # 仅第一帧使用插值渐变到目标，作为安全保护

    while True:  # 主循环
        loop_start = time.perf_counter()  # 本拍开始时间

        # 最高优先级：泄力/退出请求（SIGTERM），直接退出循环，finally 中执行 robot.disconnect() 卸力
        if exit_requested[0]:
            break

        # 获取从动臂当前观测（用于可视化，或急停时作为目标）
        obs = robot.get_observation()

        # 急停模式（SIGUSR1）：不再跟主控臂，用从动臂当前位置作为本拍目标，机械臂立刻定住
        if hold_position_mode[0]:
            robot_action_to_send = {k: v for k, v in obs.items() if k.endswith(".pos")}  # 仅取关节位置作为目标
            _ = robot.send_action(robot_action_to_send)  # 发给自己当前位，实现定住
            teleop_action = robot_action_to_send  # 用于下方 display 显示
        else:
            # 正常遥操：读主控臂动作，经 pipeline 后发给从动臂
            raw_action = teleop.get_action()  # 从主控设备读取原始动作
            teleop_action = teleop_action_processor((raw_action, obs))  # 主控动作转成机器人空间
            robot_action_to_send = robot_action_processor((teleop_action, obs))  # 再处理（如校准）得到最终要发的动作
            if first_frame:  # 第一帧：用安全接口缓慢到达目标，遇泄力/急停则退出插值
                logging.getLogger(__name__).info("遥操首帧：调用 gradual_move_to_first_target")
                gradual_move_to_first_target(
                    robot, obs, robot_action_to_send,
                    num_steps=10, sleep_s=0.5,
                    check_abort=lambda: exit_requested[0] or hold_position_mode[0],
                )
                first_frame = False
            else:  # 后续帧：直接发当前目标
                _ = robot.send_action(robot_action_to_send)

        if display_data:  # 若开启显示，则处理观测并记录到 Rerun、打印到控制台
            obs_transition = robot_observation_processor(obs)  # 观测经 pipeline 处理（如归一化）

            log_rerun_data(  # 将观测与动作写入 Rerun
                observation=obs_transition,
                action=teleop_action,
                compress_images=display_compressed_images,
            )

            print("\n" + "-" * (display_len + 10))  # 分隔线
            print(f"{'NAME':<{display_len}} | {'NORM':>7}")  # 表头
            for motor, value in robot_action_to_send.items():  # 打印本拍发往从动臂的各关节动作
                print(f"{motor:<{display_len}} | {value:>7.2f}")
            move_cursor_up(len(robot_action_to_send) + 3)  # 光标上移，下次循环覆盖本块输出

        dt_s = time.perf_counter() - loop_start  # 本拍已耗时
        precise_sleep(max(1 / fps - dt_s, 0.0))  # 按 fps 限频，不足部分用 sleep 补足
        loop_s = time.perf_counter() - loop_start  # 本拍总耗时（含 sleep）
        print(f"Teleop loop time: {loop_s * 1e3:.2f}ms ({1 / loop_s:.0f} Hz)")  # 打印本拍耗时与实际频率
        move_cursor_up(1)  # 下次循环覆盖该行

        if duration is not None and time.perf_counter() - start >= duration:  # 若设置了时长且已到，则退出循环
            return


@parser.wrap()  # 用 draccus 解析命令行并填充 TeleoperateConfig，再调用本函数
def teleoperate(cfg: TeleoperateConfig):
    init_logging()  # 初始化日志
    logging.info(pformat(asdict(cfg)))  # 打印当前配置
    if cfg.display_data:  # 若开启显示，则初始化 Rerun（本地或远程）
        init_rerun(session_name="teleoperation", ip=cfg.display_ip, port=cfg.display_port)
    display_compressed_images = (  # 是否压缩图像：若为远程 Rerun 则强制 True，否则用配置
        True
        if (cfg.display_data and cfg.display_ip is not None and cfg.display_port is not None)
        else cfg.display_compressed_images
    )

    # 注册信号：急停=SIGUSR1（保持位），泄力/退出=SIGTERM（主循环退出后 finally 中 robot.disconnect()）
    signal.signal(signal.SIGUSR1, _signal_hold_position)
    signal.signal(signal.SIGTERM, _signal_exit)

    teleop = make_teleoperator_from_config(cfg.teleop)  # 根据配置创建主控端实例
    robot = make_robot_from_config(cfg.robot)  # 根据配置创建从动臂实例
    teleop_action_processor, robot_action_processor, robot_observation_processor = make_default_processors()  # 默认处理管道

    teleop.connect()  # 连接主控设备（如串口）
    robot.connect()  # 连接从动臂（如串口、使能舵机）

    try:
        teleop_loop(  # 进入遥操作主循环
            teleop=teleop,
            robot=robot,
            fps=cfg.fps,
            display_data=cfg.display_data,
            duration=cfg.teleop_time_s,
            teleop_action_processor=teleop_action_processor,
            robot_action_processor=robot_action_processor,
            robot_observation_processor=robot_observation_processor,
            display_compressed_images=display_compressed_images,
        )
    except KeyboardInterrupt:  # Ctrl+C 时静默退出，由 finally 做清理
        pass
    finally:
        # 泄力：由前端「泄力」按钮触发 POST /commands/stop → 后端发 SIGTERM → 主循环 break 后执行此处
        # robot.disconnect() 会调用 bus.disconnect(disable_torque_on_disconnect) 卸力并关串口，需重新连接才能再控臂
        if cfg.display_data:
            rr.rerun_shutdown()  # 关闭 Rerun
        teleop.disconnect()  # 断开主控设备
        robot.disconnect()  # 从动臂卸力并断开连接


def main():
    register_third_party_plugins()  # 注册第三方机器人/相机等插件
    teleoperate()  # 解析配置并执行遥操作


if __name__ == "__main__":  # 直接运行本脚本时入口
    main()
