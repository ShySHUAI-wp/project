import os
from pydantic import computed_field
from pydantic.fields import Field
from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    """应用配置"""

    # LeRobot 配置
    LEROBOT_PATH: str = "/home/shuo/cola/lerobot"
    TUTORIAL_PATH: str = "/home/shuo/cola/lerobot_cobot/fronter/turtorial"

    # 服务配置
    MAX_CONCURRENT_COMMANDS: int = 5
    LOG_LEVEL: str = "INFO"

    # CORS：.env 中为逗号分隔字符串，如 CORS_ORIGINS=http://localhost:5173,http://localhost:3000
    cors_origins_raw: str = Field(
        default="http://localhost:5173,http://localhost:3000",
        validation_alias="CORS_ORIGINS",
    )

    @computed_field
    @property
    def CORS_ORIGINS(self) -> List[str]:
        if not self.cors_origins_raw.strip():
            return []
        return [x.strip() for x in self.cors_origins_raw.split(",") if x.strip()]

    model_config = {
        "env_file": ".env",
        "case_sensitive": True,
        "populate_by_name": True,
        "extra": "ignore",
    }


# 全局配置实例
settings = Settings()
