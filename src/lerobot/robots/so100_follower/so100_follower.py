#!/usr/bin/env python
# SO-100 从动臂模块：接收目标关节角并驱动舵机，支持观测当前关节角与相机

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

import logging  # 日志
import time  # 计时（观测/调试）
from functools import cached_property  # 观测/动作特征缓存
from typing import Any  # 类型注解

from lerobot.cameras.utils import make_cameras_from_configs  # 根据配置创建相机实例
from lerobot.motors import Motor, MotorCalibration, MotorNormMode  # 电机定义、校准、归一化模式
from lerobot.motors.feetech import (
    FeetechMotorsBus,  # Feetech 舵机总线
    OperatingMode,     # 舵机工作模式（位置/速度等）
)
from lerobot.utils.errors import DeviceAlreadyConnectedError, DeviceNotConnectedError  # 连接状态异常

from ..robot import Robot  # 机器人基类
from ..utils import ensure_safe_goal_position  # 目标位置安全限幅
from .config_so100_follower import SO100FollowerConfig  # 本机配置类

logger = logging.getLogger(__name__)  # 本模块日志器


class SO100Follower(Robot):
    """
    SO-100 从动臂：接收目标关节角并写入舵机 Goal_Position，可读当前关节角与相机图像。
    [SO-100 Follower Arm](https://github.com/TheRobotStudio/SO-ARM100) designed by TheRobotStudio
    """

    config_class = SO100FollowerConfig  # 配置类，用于解析 YAML/CLI
    name = "so100_follower"  # 机器人类型名，脚本中 --robot.type 使用

    def __init__(self, config: SO100FollowerConfig):
        super().__init__(config)  # 基类初始化（含 calibration 等）
        self.config = config  # 保存配置引用
        # 身体关节归一化：度数或 [-100,100]；夹爪单独用 [0,100]
        norm_mode_body = MotorNormMode.DEGREES if config.use_degrees else MotorNormMode.RANGE_M100_100
        # 创建 Feetech 舵机总线：串口 + 7 个关节电机定义（与主臂 so100_leader 一致）+ 校准
        self.bus = FeetechMotorsBus(
            port=self.config.port,  # 从动臂串口，如 /dev/ttyACM0
            motors={
                "shoulder_pan": Motor(1, "sts3215", norm_mode_body),
                "shoulder_lift": Motor(2, "sts3215", norm_mode_body),
                "shoulder_rotate": Motor(3, "sts3215", norm_mode_body),
                "elbow_flex": Motor(4, "sts3215", norm_mode_body),
                "wrist_flex": Motor(5, "sts3215", norm_mode_body),
                "wrist_roll": Motor(6, "sts3215", norm_mode_body),
                "gripper": Motor(7, "sts3215", MotorNormMode.RANGE_0_100),  # 夹爪 0~100
            },
            calibration=self.calibration,  # 关节限位、零点等，来自校准文件或 None
        )
        self.cameras = make_cameras_from_configs(config.cameras)  # 根据 config 创建相机字典

    # 关节在 feature 中的键名与类型（用于观测/动作的 schema）
    @property
    def _motors_ft(self) -> dict[str, type]:
        return {f"{motor}.pos": float for motor in self.bus.motors}  # 如 shoulder_pan.pos: float

    # 相机在 feature 中的形状 (H, W, 3)
    @property
    def _cameras_ft(self) -> dict[str, tuple]:
        return {
            cam: (self.config.cameras[cam].height, self.config.cameras[cam].width, 3) for cam in self.cameras
        }

    # 观测特征：关节角 + 所有相机图像形状（数据集/策略输入用）
    @cached_property
    def observation_features(self) -> dict[str, type | tuple]:
        return {**self._motors_ft, **self._cameras_ft}

    # 动作特征：仅关节目标位置，与 send_action 的 action 键一致
    @cached_property
    def action_features(self) -> dict[str, type]:
        return self._motors_ft

    # 是否已连接：总线与所有相机均连接才为 True
    @property
    def is_connected(self) -> bool:
        return self.bus.is_connected and all(cam.is_connected for cam in self.cameras.values())

    def connect(self, calibrate: bool = True) -> None:
        """
        连接从动臂：串口总线 + 相机；若未校准且 calibrate=True 则进入校准流程。
        We assume that at connection time, arm is in a rest position,
        and torque can be safely disabled to run calibration.
        """
        if self.is_connected:
            raise DeviceAlreadyConnectedError(f"{self} already connected")

        self.bus.connect()  # 打开串口、握手、加载校准到总线
        # 若电机内校准与本地文件不一致或不存在，则执行校准
        if not self.is_calibrated and calibrate:
            logger.info(
                "Mismatch between calibration values in the motor and the calibration file or no calibration file found"
            )
            self.calibrate()

        for cam in self.cameras.values():
            cam.connect()  # 连接各相机

        self.configure()  # 写入工作模式、PID、力矩限制等
        logger.info(f"{self} connected.")

    # 总线是否已加载有效校准（关节限位、零点等）
    @property
    def is_calibrated(self) -> bool:
        return self.bus.is_calibrated

    def calibrate(self) -> None:
        """ 执行从动臂校准：零点（homing_offset）与各关节位置限位（range_min/max）。 """
        if self.calibration:
            # 已有校准文件时，询问是直接写入电机还是重新校准
            user_input = input(
                f"Press ENTER to use provided calibration file associated with the id {self.id}, or type 'c' and press ENTER to run calibration: "
            )
            if user_input.strip().lower() != "c":
                logger.info(f"Writing calibration file associated with the id {self.id} to the motors")
                self.bus.write_calibration(self.calibration)  # 将当前校准写入舵机
                return

        logger.info(f"\nRunning calibration of {self}")
        self.bus.disable_torque()  # 卸力，便于手动掰动机械臂
        for motor in self.bus.motors:
            self.bus.write("Operating_Mode", motor, OperatingMode.POSITION.value)  # 设为位置模式

        # 步骤1：将臂移到各关节中间位置，记录为零点
        input(f"Move {self} to the middle of its range of motion and press ENTER....")
        homing_offsets = self.bus.set_half_turn_homings()  # 计算并写入 homing_offset

        # 步骤2：除 wrist_roll 外，手动转动各关节记录最小/最大位置
        full_turn_motor = "wrist_roll"  # 腕滚转按 0~4095 全范围
        unknown_range_motors = [motor for motor in self.bus.motors if motor != full_turn_motor]
        print(
            f"Move all joints except '{full_turn_motor}' sequentially through their "
            "entire ranges of motion.\nRecording positions. Press ENTER to stop..."
        )
        range_mins, range_maxes = self.bus.record_ranges_of_motion(unknown_range_motors)
        range_mins[full_turn_motor] = 0
        range_maxes[full_turn_motor] = 4095

        # 组装校准字典并写入舵机、保存到本地文件
        self.calibration = {}
        for motor, m in self.bus.motors.items():
            self.calibration[motor] = MotorCalibration(
                id=m.id,
                drive_mode=0,
                homing_offset=homing_offsets[motor],
                range_min=range_mins[motor],
                range_max=range_maxes[motor],
            )

        self.bus.write_calibration(self.calibration)  # 写入舵机 EEPROM
        self._save_calibration()  # 保存到 ~/.cache/huggingface/lerobot/calibration/robots/...
        print("Calibration saved to", self.calibration_fpath)

    def configure(self) -> None:
        """ 连接后配置：工作模式、PID、力矩/电流限制（在卸力状态下写寄存器）。 """
        with self.bus.torque_disabled():  # 临时卸力以便写部分寄存器
            self.bus.configure_motors()  # 总线级配置（如波特率、返回延迟等）
            for motor in self.bus.motors:
                self.bus.write("Operating_Mode", motor, OperatingMode.POSITION.value)  # 位置模式
                # 降低 P 减小抖动（默认 32）
                self.bus.write("P_Coefficient", motor, 16)
                self.bus.write("I_Coefficient", motor, 0)
                self.bus.write("D_Coefficient", motor, 32)

                if motor == "gripper":  # 夹爪单独限制力矩/电流，防止过载烧毁
                    self.bus.write("Max_Torque_Limit", motor, 500)  # 50% of max torque to avoid burnout
                    self.bus.write("Protection_Current", motor, 250)  # 50% of max current to avoid burnout
                    self.bus.write("Overload_Torque", motor, 25)  # 25% torque when overloaded

    def setup_motors(self) -> None:
        """ 逐关节连接并设置舵机 ID（硬件初次配置用）。 """
        for motor in reversed(self.bus.motors):
            input(f"Connect the controller board to the '{motor}' motor only and press enter.")
            self.bus.setup_motor(motor)  # 给当前连接的舵机分配 motor 对应 ID
            print(f"'{motor}' motor id set to {self.bus.motors[motor].id}")

    def get_observation(self) -> dict[str, Any]:
        """ 获取从动臂当前状态：所有关节当前位置（舵机角度）+ 所有相机图像。 """
        if not self.is_connected:
            raise DeviceNotConnectedError(f"{self} is not connected.")

        # 从舵机总线同步读取当前关节角（Present_Position）
        start = time.perf_counter()
        obs_dict = self.bus.sync_read("Present_Position")  # {motor_name: value, ...}
        obs_dict = {f"{motor}.pos": val for motor, val in obs_dict.items()}  # 统一为 xxx.pos 键
        dt_ms = (time.perf_counter() - start) * 1e3
        logger.debug(f"{self} read state: {dt_ms:.1f}ms")

        # 读取各相机最新一帧
        for cam_key, cam in self.cameras.items():
            start = time.perf_counter()
            obs_dict[cam_key] = cam.async_read()  # 返回图像数组
            dt_ms = (time.perf_counter() - start) * 1e3
            logger.debug(f"{self} read {cam_key}: {dt_ms:.1f}ms")

        return obs_dict

    def send_action(self, action: dict[str, Any]) -> dict[str, Any]:
        """ 将目标关节角写入从动臂舵机（Goal_Position），舵机内部闭环运动到目标。

        The relative action magnitude may be clipped depending on the configuration parameter
        `max_relative_target`. In this case, the action sent differs from original action.
        Thus, this function always returns the action actually sent.

        Raises:
            RobotDeviceNotConnectedError: if robot is not connected.

        Returns:
            the action sent to the motors, potentially clipped.
        """
        if not self.is_connected:
            raise DeviceNotConnectedError(f"{self} is not connected.")

        # 从 action 中抽出所有 *.pos 键，得到 关节名 -> 目标值
        goal_pos = {key.removesuffix(".pos"): val for key, val in action.items() if key.endswith(".pos")}

        # 可选：限制单步目标与当前位的最大偏差，避免突变（会多一次 sync_read，降低 fps）
        if self.config.max_relative_target is not None:
            present_pos = self.bus.sync_read("Present_Position")  # 从动臂当前关节角
            goal_present_pos = {key: (g_pos, present_pos[key]) for key, g_pos in goal_pos.items()}
            goal_pos = ensure_safe_goal_position(goal_present_pos, self.config.max_relative_target)

        # 将目标位置一次性写入所有舵机的 Goal_Position 寄存器
        self.bus.sync_write("Goal_Position", goal_pos)
        return {f"{motor}.pos": val for motor, val in goal_pos.items()}  # 返回实际下发的动作

    def disconnect(self):
        """ 断开从动臂：可选先卸力再关串口，并断开所有相机。 """
        if not self.is_connected:
            raise DeviceNotConnectedError(f"{self} is not connected.")

        self.bus.disconnect(self.config.disable_torque_on_disconnect)  # 默认先 disable_torque 再关串口
        for cam in self.cameras.values():
            cam.disconnect()

        logger.info(f"{self} disconnected.")
