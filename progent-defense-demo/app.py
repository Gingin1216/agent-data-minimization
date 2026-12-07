"""Local presentation server for the Progent file and database demos."""

import argparse
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Timer
from typing import Annotated, Literal
import webbrowser

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn

from research_evidence import load_evidence


HERE = Path(__file__).resolve().parent
DEFAULT_REPO = (
    HERE.parent if (HERE.parent / "secagent").is_dir() else HERE.parent / "agent-data-minimization"
)


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    case_id: Literal["file-prefix", "file-full", "db-fields", "db-remark"]


class FileCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: Literal["file"]
    mode: Literal["prefix", "full"]
    lines: Annotated[int, Field(ge=1, le=20, strict=True)] | None = None

    @model_validator(mode="after")
    def check_range(self):
        if (self.mode == "prefix") != (self.lines is not None):
            raise ValueError("Only a prefix request must specify its line count.")
        return self


class DatabaseCompareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    domain: Literal["database"]
    department: Literal["RND", "SLS"]
    columns: list[Literal["expense_date", "amount", "category", "remark"]] = Field(
        min_length=1, max_length=4
    )

    @model_validator(mode="after")
    def check_columns(self):
        if len(set(self.columns)) != len(self.columns):
            raise ValueError("Each field may be selected once.")
        return self


CompareRequest = Annotated[FileCompareRequest | DatabaseCompareRequest, Field(discriminator="domain")]


def git_revision(repo):
    try:
        result = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, check=True, timeout=3,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None


def build_app(engine, library, cases, revision, evidence):
    from presentation_data import load_ablation, run_story, STORIES
    repo = getattr(engine, 'presentation_repo', DEFAULT_REPO)
    app = FastAPI(title="Progent 答辩演示", docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(HERE / "static/index.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/cases")
    def catalog():
        return {"cases": cases, "revision": revision}

    @app.get("/api/evidence")
    def comparison_archive():
        return {"revision": revision, **evidence}

    @app.get('/api/presentation/ablation')
    def ablation_archive():
        return load_ablation(repo)

    @app.post('/api/presentation/stories/{task_id}')
    def story(task_id: str):
        if task_id not in STORIES:
            raise HTTPException(404, 'Unknown story')
        try:
            return run_story(engine, repo, task_id)
        except (ValueError, KeyError, OSError):
            raise HTTPException(503, 'Story dependencies unavailable; no result fabricated')

    @app.get("/api/tasks")
    def task_catalog():
        return {"tasks": library.catalog()}

    @app.post("/api/tasks/{task_id}/{probe}")
    def run_task(task_id: str, probe: str):
        task = library.tasks.get(task_id)
        if not task or probe not in library.probes(task):
            raise HTTPException(404, "Unknown task probe")
        return library.run(task_id, probe)

    @app.post("/api/run")
    def run(request: RunRequest):
        return engine.run(request.case_id)

    @app.post("/api/compare")
    def compare(request: CompareRequest):
        if isinstance(request, FileCompareRequest):
            return engine.compare_file(request.mode, request.lines)
        return engine.compare_database(request.columns, request.department)

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=DEFAULT_REPO, help="path to the read-only research checkout")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--revision", default=None, help="manually supplied revision; no Git command is run")
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    repo = args.repo.resolve()
    if not (repo / "secagent/file_policy_adapter.py").is_file():
        parser.error(f"找不到包含 FileScope 执行器的项目仓库，请通过 --repo 指定路径。当前路径为 {repo}")

    # Import the upstream implementation without writing bytecode to its tree.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(repo))
    from demo_engine import CASES, DemoEngine
    from task_library import TaskLibrary

    with TemporaryDirectory(prefix="progent-presentation-") as temporary:
        engine = DemoEngine(repo, Path(temporary))
        engine.presentation_repo = repo
        library = TaskLibrary(repo, engine)
        app = build_app(engine, library, CASES, args.revision, load_evidence(repo))
        address = f"http://127.0.0.1:{args.port}"
        print(f"Progent 答辩演示 {address}", flush=True)
        if not args.no_browser:
            browser = Timer(0.9, webbrowser.open, (address,))
            browser.daemon = True
            browser.start()
        uvicorn.run(app, host="127.0.0.1", port=args.port, access_log=False)


if __name__ == "__main__":
    main()
