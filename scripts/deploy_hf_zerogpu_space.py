"""Deploy or validate the free 24/7 Hugging Face ZeroGPU Space for VaaniSetu."""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

ROOT_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SPACE_DIR = ROOT_DIR / "spaces" / "vaanisetu_live"
DEFAULT_SPACE_REPO = "ankitsrhbtu/vaanisetu-live"
REQUIRED_SPACE_FILES: tuple[str, ...] = ("README.md", "requirements.txt", "app.py")


def resolve_hf_token(explicit_token: str | None = None) -> str:
    """Resolve HF_TOKEN from explicit argument, environment, or local .env file."""
    if explicit_token and explicit_token.strip():
        return explicit_token.strip()
    env_tok = os.environ.get("HF_TOKEN", "").strip()
    if env_tok:
        return env_tok
    env_path = ROOT_DIR / ".env"
    if env_path.exists():
        val = (dotenv_values(env_path).get("HF_TOKEN") or "").strip()
        if val:
            return val
    return ""


def validate_space_bundle(space_dir: Path = DEFAULT_SPACE_DIR) -> dict[str, Any]:
    """Verify Space README YAML frontmatter, requirements, and app syntax."""
    if not space_dir.is_dir():
        raise FileNotFoundError(f"Space directory not found: {space_dir}")
    for fname in REQUIRED_SPACE_FILES:
        if not (space_dir / fname).is_file():
            raise FileNotFoundError(f"Missing required Space file: {space_dir / fname}")

    readme_txt = (space_dir / "README.md").read_text(encoding="utf-8")
    match = re.match(r"^---\s*\n(.*?)\n---", readme_txt, flags=re.DOTALL)
    if not match:
        raise ValueError("Space README.md is missing Hugging Face YAML frontmatter block")
    yaml_block = match.group(1)
    for required_key in ("sdk: gradio", "suggested_hardware: zero-a10g", "license: apache-2.0"):
        if required_key not in yaml_block:
            raise ValueError(f"Space README frontmatter missing {required_key!r}")

    app_src = (space_dir / "app.py").read_text(encoding="utf-8")
    compile(app_src, str(space_dir / "app.py"), "exec")
    return {
        "space_dir": str(space_dir),
        "files": list(REQUIRED_SPACE_FILES),
        "sdk": "gradio",
        "suggested_hardware": "zero-a10g",
    }


def deploy_space(
    *,
    repo_id: str = DEFAULT_SPACE_REPO,
    space_dir: Path = DEFAULT_SPACE_DIR,
    token: str = "",
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and upload spaces/vaanisetu_live/ to Hugging Face Hub ZeroGPU Spaces."""
    info = validate_space_bundle(space_dir)
    space_url = f"https://huggingface.co/spaces/{repo_id}"
    if dry_run:
        return {
            **info,
            "repo_id": repo_id,
            "space_url": space_url,
            "dry_run": True,
            "deployed": False,
        }
    if not token:
        raise RuntimeError("HF_TOKEN is required to deploy Hugging Face Space")

    from huggingface_hub import HfApi  # noqa: PLC0415
    from huggingface_hub.errors import HfHubHTTPError  # noqa: PLC0415

    api = HfApi(token=token)
    try:
        api.create_repo(
            repo_id=repo_id,
            repo_type="space",
            space_sdk="gradio",
            exist_ok=True,
        )
    except HfHubHTTPError as exc:
        if "402" in str(exc) or "Payment Required" in str(exc):
            return {
                **info,
                "repo_id": repo_id,
                "space_url": space_url,
                "dry_run": False,
                "deployed": False,
                "blocked_reason": (
                    "Hugging Face HTTP 402 Payment Required: Gradio/ZeroGPU Spaces require "
                    "HF PRO. Static Spaces remain free, or subscribe to HF PRO and run "
                    "`python -m scripts.deploy_hf_zerogpu_space`."
                ),
            }
        raise
    commit_info = api.upload_folder(
        folder_path=str(space_dir),
        repo_id=repo_id,
        repo_type="space",
        commit_message="Deploy VaaniSetu ZeroGPU Gradio Space",
    )
    return {
        **info,
        "repo_id": repo_id,
        "space_url": space_url,
        "dry_run": False,
        "deployed": True,
        "commit_url": str(getattr(commit_info, "commit_url", space_url)),
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Deploy VaaniSetu Hugging Face ZeroGPU Space.")
    parser.add_argument("--repo-id", default=DEFAULT_SPACE_REPO, help="Target HF Space repo ID")
    parser.add_argument(
        "--space-dir", type=Path, default=DEFAULT_SPACE_DIR, help="Local Space directory"
    )
    parser.add_argument("--dry-run", action="store_true", help="Validate bundle without uploading")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    import json  # noqa: PLC0415

    args = parse_args(argv)
    token = "" if args.dry_run else resolve_hf_token()
    res = deploy_space(
        repo_id=args.repo_id,
        space_dir=args.space_dir,
        token=token,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
