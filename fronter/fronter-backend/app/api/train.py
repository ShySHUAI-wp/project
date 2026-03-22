# Copyright 2024 The HuggingFace Inc. team. All rights reserved.
# 模型训练 API：按与数据采集相同的路径逻辑构造 lerobot-train 命令行并启动子进程。
# 训练输出目录相对「项目根」(lerobot_cobot_front-main) 解析，保证写到项目根下的 outputs/train/...。

import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from app.models.response import ApiResponse
from app.services.command_manager import command_manager

logger = logging.getLogger(__name__)

router = APIRouter()


def _lerobot_project_root() -> Path:
    """训练子进程的工作目录：项目根（lerobot_cobot_front-main），outputs/train 相对此目录。"""
    env_root = os.environ.get("LEROBOT_PROJECT_ROOT", "").strip()
    if env_root and Path(env_root).is_dir():
        return Path(env_root).resolve()
    # 默认：backend 在 项目根/fronter/fronter-backend/app/api/train.py -> 上 4 层为项目根
    return Path(__file__).resolve().parents[4]


# 与数据采集一致：数据集根目录在用户 cache 下，保证可移植性
def _lerobot_cache_root() -> Path:
    return Path.home() / ".cache" / "huggingface" / "lerobot"


def _list_dataset_episodes(dataset_name: str) -> List[str]:
    """扫描 cache 下 {dataset_name}/{dataset_name}_XXXXXX} 子目录，返回已存在的 episode 编号列表。"""
    cache_root = _lerobot_cache_root()
    parent = cache_root / dataset_name
    if not parent.exists() or not parent.is_dir():
        return []
    pattern = re.compile(rf"^{re.escape(dataset_name)}_(\d{{6}})$")
    episodes: List[str] = []
    for p in parent.iterdir():
        if p.is_dir() and pattern.match(p.name):
            episodes.append(p.name.replace(f"{dataset_name}_", ""))
    return sorted(episodes)


@router.get("/datasets")
async def list_datasets():
    """
    列出 cache 下所有可用于训练的数据集（与数据采集存储路径一致）。
    返回结构：{ "datasets": [ { "name": "dj_test4", "episodes": ["000000", "000001"] } ] }
    """
    try:
        cache_root = _lerobot_cache_root()
        if not cache_root.exists():
            return ApiResponse.success(data={"datasets": []})

        datasets: List[Dict[str, Any]] = []
        for d in sorted(cache_root.iterdir()):
            if not d.is_dir():
                continue
            name = d.name
            episodes = _list_dataset_episodes(name)
            datasets.append({"name": name, "episodes": episodes})
        return ApiResponse.success(data={"datasets": datasets})
    except Exception as e:
        logger.exception(e)
        return ApiResponse.error(message=f"列举数据集失败: {str(e)}")


@router.post("/start")
async def start_training(request: dict):
    """
    启动训练：按与数据采集相同的路径构造 --dataset.repo_id 与 --dataset.root，
    拼出完整 lerobot-train 命令行并用 command_manager 起子进程。返回 commandId 供前端轮询日志与停止。
    """
    dataset_name = request.get("dataset_name")
    if not dataset_name:
        raise HTTPException(status_code=400, detail="缺少 dataset_name")

    episode_index = request.get("episode_index")  # 可选，int，0-based
    policy_type = request.get("policy_type", "act")
    job_name = request.get("job_name", "act_train")
    output_dir_raw = request.get("output_dir") or f"outputs/train/{job_name}"
    steps = int(request.get("steps", 300000))
    batch_size = int(request.get("batch_size", 4))
    device = request.get("device", "cuda")
    wandb_enable = bool(request.get("wandb_enable", False))
    push_to_hub = bool(request.get("push_to_hub", False))
    dataset_revision = request.get("dataset_revision", "v3.0")

    # 与数据采集路径一致：root 指向 episode 子目录 {dataset_name}/{dataset_name}_XXXXXX}；repo_id 为 dataset_name（训练用）
    cache_root = _lerobot_cache_root()
    repo_id = dataset_name
    if episode_index is not None:
        episode_str = f"{int(episode_index):06d}"
        dataset_root = cache_root / dataset_name / f"{dataset_name}_{episode_str}"
    else:
        # 未选 episode 时默认使用第一个 episode（000000），保证 root 指向 episode 子目录
        episodes = _list_dataset_episodes(dataset_name)
        if not episodes:
            dataset_root = cache_root / dataset_name / f"{dataset_name}_000000"
        else:
            episode_str = episodes[0]
            dataset_root = cache_root / dataset_name / f"{dataset_name}_{episode_str}"

    dataset_root = dataset_root.resolve()
    if not dataset_root.exists():
        raise HTTPException(
            status_code=400,
            detail=f"数据集路径不存在: {dataset_root}，请先进行数据采集或检查 dataset_name/episode_index",
        )

    # 输出目录：统一解析为项目根下的绝对路径，避免 conda run 等导致 cwd 不一致
    project_root = _lerobot_project_root()
    if Path(output_dir_raw).is_absolute():
        output_dir = Path(output_dir_raw).resolve()
    else:
        output_dir = (project_root / output_dir_raw).resolve()
    # 不在此处创建 output_dir：lerobot 在 resume=False 时若目录已存在会报 FileExistsError

    command_id = f"train-{uuid.uuid4().hex[:8]}"
    cmd_parts = [
        "lerobot-train",
        f"--dataset.repo_id={repo_id}",
        f"--dataset.root={dataset_root}",
        "--dataset.streaming=False",
        f"--dataset.revision={dataset_revision}",
        f"--policy.type={policy_type}",
        f"--output_dir={output_dir}",
        f"--job_name={job_name}",
        f"--policy.device={device}",
        f"--wandb.enable={'true' if wandb_enable else 'false'}",
        f"--policy.push_to_hub={'true' if push_to_hub else 'false'}",
        f"--steps={steps}",
        f"--batch_size={batch_size}",
    ]
    command = " ".join(cmd_parts)

    logger.info(
        "[TRAIN-START] cwd=%s output_dir=%s command=%s",
        project_root,
        output_dir,
        command,
    )
    # 手动在项目根运行同一训练（输出会写到 output_dir）：cd <project_root> && <command>
    logger.info("[TRAIN] Run manually from project root: cd %s && %s", project_root, command)
    try:
        cmd_process = await command_manager.start_command(
            command_id, command, cwd=str(project_root)
        )
        return ApiResponse.success(
            data={
                "commandId": command_id,
                "status": "running",
                "command": command,
                "pid": cmd_process.process.pid,
            }
        )
    except Exception as e:
        logger.exception(e)
        raise HTTPException(status_code=500, detail=f"启动训练失败: {str(e)}")
