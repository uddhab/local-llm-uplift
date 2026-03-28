from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings


class Config(BaseSettings):
    lmstudio_url: str = Field(
        default="http://localhost:1234/v1",
        validation_alias="LMSTUDIO_URL",
    )
    lmstudio_model: str = Field(
        default="qwen3.5-9b",
        validation_alias="LMSTUDIO_MODEL",
    )
    skills_dir: Path = Field(
        default=Path("skills"),
        validation_alias="SKILLS_DIR",
    )
    tools_dir: Path = Field(
        default=Path("tools"),
        validation_alias="TOOLS_DIR",
    )
    evals_dir: Path = Field(
        default=Path("evals"),
        validation_alias="EVALS_DIR",
    )

    model_config = {"extra": "ignore"}
