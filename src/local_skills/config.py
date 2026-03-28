from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings


def _find_project_root() -> Path:
    """Walk up from this file to find the directory containing pyproject.toml."""
    current = Path(__file__).resolve().parent
    for parent in [current] + list(current.parents):
        if (parent / "pyproject.toml").exists():
            return parent
    return Path.cwd()


_PROJECT_ROOT = _find_project_root()


class Config(BaseSettings):
    lmstudio_url: str = Field(
        default="http://localhost:1234/v1",
        validation_alias="LMSTUDIO_URL",
    )
    lmstudio_model: str = Field(
        default="qwen/qwen3.5-9b",
        validation_alias="LMSTUDIO_MODEL",
    )
    # lmstudio_model: str = Field(
    #     default="qwen/qwen3.5-35b-a3b",
    #     validation_alias="LMSTUDIO_MODEL",
    # )
    skills_dir: Path = Field(
        default=_PROJECT_ROOT / "skills",
        validation_alias="SKILLS_DIR",
    )
    tools_dir: Path = Field(
        default=_PROJECT_ROOT / "tools",
        validation_alias="TOOLS_DIR",
    )
    evals_dir: Path = Field(
        default=_PROJECT_ROOT / "evals",
        validation_alias="EVALS_DIR",
    )
    shell_whitelist_path: Path = Field(
        default=_PROJECT_ROOT / "shell_whitelist.yaml",
        validation_alias="SHELL_WHITELIST_PATH",
    )

    model_config = {"extra": "ignore"}
