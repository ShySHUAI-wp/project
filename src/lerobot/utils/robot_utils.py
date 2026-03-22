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

import logging
import platform
import time
from typing import Callable

logger = logging.getLogger(__name__)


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
    # 兼容 obs 用 "motor.pos" 或 "motor"：对每个 target 的 .pos 键取当前值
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


def precise_sleep(seconds: float, spin_threshold: float = 0.010, sleep_margin: float = 0.003):
    """
    Wait for `seconds` with better precision than time.sleep alone at the expense of more CPU usage.

    Parameters:
      - seconds: duration to wait
      - spin_threshold: if remaining <= spin_threshold -> spin; otherwise sleep (seconds). Default 10ms
      - sleep_margin: when sleeping leave this much time before deadline to avoid oversleep. Default 3ms

    Note:
        The default parameters are chosen to prioritize timing accuracy over CPU usage for the common 30 FPS use case.
    """
    if seconds <= 0:
        return

    system = platform.system()
    # On macOS and Windows the scheduler / sleep granularity can make
    # short sleeps inaccurate. Instead of burning CPU for the whole
    # duration, sleep for most of the time and spin for the final few
    # milliseconds to achieve good accuracy with much lower CPU usage.
    if system in ("Darwin", "Windows"):
        end_time = time.perf_counter() + seconds
        while True:
            remaining = end_time - time.perf_counter()
            if remaining <= 0:
                break
            # If there's more than a couple milliseconds left, sleep most
            # of the remaining time and leave a small margin for the final spin.
            if remaining > spin_threshold:
                # Sleep but avoid sleeping past the end by leaving a small margin.
                time.sleep(max(remaining - sleep_margin, 0))
            else:
                # Final short spin to hit precise timing without long sleeps.
                pass
    else:
        # On Linux time.sleep is accurate enough for most uses
        time.sleep(seconds)
