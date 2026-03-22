# Copyright 2024 The HuggingFace Inc. team. All rights reserved.
# 模型训练请求/响应模型，与数据采集、遥操等保持风格一致。

from typing import Optional, List
from pydantic import BaseModel, Field


class TrainStartRequest(BaseModel):
    """训练启动请求：与数据采集相同路径逻辑，使用 cache 下的数据集。"""

    # 数据集：与数据采集命名一致，repo_id 为 dataset_name（或 dataset_name/episode）
    dataset_name: str = Field(..., description="数据集名称，与数据采集中的 dataset_name 一致，如 dj_test4")
    episode_index: Optional[int] = Field(
        None,
        description="指定某一 episode 训练时传入 0-based 序号；不传则训练整个 dataset_name 下所有 episode",
    )

    # 策略与训练参数
    policy_type: str = Field("act", description="策略类型，当前支持 act，其他保留接口")
    job_name: str = Field(..., description="本次训练任务名，如 act_so100_test1")
    output_dir: Optional[str] = Field(
        None,
        description="输出目录相对路径，如 outputs/train/act_so100_test1；不传则用 outputs/train/{job_name}",
    )
    steps: int = Field(300000, description="训练步数")
    batch_size: int = Field(4, description="batch size")
    device: str = Field("cuda", description="device: cuda 或 cpu")
    wandb_enable: bool = Field(False, description="是否启用 wandb")
    push_to_hub: bool = Field(False, description="是否 push 到 hub")

    # 可选：revision
    dataset_revision: str = Field("v3.0", description="dataset revision")


class TrainStartResponse(BaseModel):
    """训练启动响应：返回 commandId 与完整命令行，便于日志展示。"""

    command_id: str = Field(..., description="命令 ID，用于轮询日志与停止")
    command: str = Field(..., description="完整命令行，与项目风格一致便于在日志中查看")
    status: str = Field("running", description="状态")
