import json
import re
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator

from cubevis.cube import Cube
from cubevis.output import convert_solution, solution_converter_names
from cubevis.parse import ParsedRecord, Parser, ParserConfig
from cubevis.solver.solver import (
    BatchInput,
    BatchResult,
    SubgroupSpec,
    run_batch,
)
from cubevis.vis import Visualizer


class TrainerMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trainerTitle: str = Field(min_length=1)
    preRotations: list[str]
    postRotations: list[str]
    preMoves: list[str]
    postMoves: list[str]
    maxAlgsPerRow: int = Field(gt=0)
    includeName: bool
    includeImage: bool
    selectionArrayKey: str = Field(min_length=1)
    timesArrayKey: str


class SolverConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equivalences: str
    prune: int = Field(ge=0)
    search: int = Field(ge=0)
    subgroup: str
    pre_adjust: str
    post_adjust: str


class OutputConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    solution_notation: str = "cube-notation"
    solution_limit: int = Field(default=20, gt=0)

    @field_validator("solution_notation")
    @classmethod
    def validate_solution_notation(cls, value: str) -> str:
        if value not in solution_converter_names():
            raise ValueError(
                f"unknown solution notation {value!r}; available converters: "
                f"{', '.join(solution_converter_names())}"
            )
        return value


class PipelineConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    vis: str | None = None
    puzzle: str = Field(min_length=1)
    metadata: TrainerMetadata
    solver: SolverConfig
    parser: ParserConfig
    output: OutputConfig

    @field_validator("name", "vis", "puzzle")
    @classmethod
    def validate_paths(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("path and name values must not be blank")
        return value.strip() if value is not None else None


@dataclass(frozen=True)
class PreparedPipeline:
    cube: Cube
    config: PipelineConfig
    records: list[ParsedRecord]
    setups: dict[str, int]
    batch_input: BatchInput


@dataclass(frozen=True)
class PipelineResult:
    destination: Path
    case_count: int
    output_paths: tuple[Path, ...]


SolverRunner = Callable[..., BatchResult]


def run_pipeline(
    entry_path: str | Path,
    destination: str | Path,
    *,
    runner: SolverRunner = run_batch,
    node_path: Path = Path("node"),
) -> PipelineResult:
    entry = Path(entry_path)
    data = _load_yaml_mapping(entry)
    config = PipelineConfig.model_validate(data)
    base_path = Path.cwd()
    cube = Cube.from_yaml(_resolve(base_path, config.puzzle))
    visualizer = (
        Visualizer.from_yaml(_resolve(base_path, config.vis))
        if config.vis is not None
        else None
    )
    parser = Parser(cube, config.parser, visualizer, base_path)
    prepared = prepare_pipeline(config, cube, parser.parse())
    solver_result = runner(prepared.batch_input, node_path=node_path)
    outputs = build_outputs(prepared, solver_result)
    destination_path = Path(destination)
    output_paths = _write_outputs(destination_path, outputs)
    return PipelineResult(destination_path, len(prepared.records), output_paths)


def prepare_pipeline(
    config: PipelineConfig, cube: Cube, records: list[ParsedRecord]
) -> PreparedPipeline:
    setups: dict[str, int] = {}
    setup_list: list[str] = []
    for case_id, record in enumerate(records, start=1):
        setup = cube.clone().invert(record.parsed_alg)
        if setup in setups:
            raise ValueError(
                f"duplicate solver setup for case {case_id}; "
                f"already used by case {setups[setup]}: {setup!r}"
            )
        setups[setup] = case_id
        setup_list.append(setup)

    subgroups = [
        SubgroupSpec(
            subgroup=line.strip(),
            prune=str(config.solver.prune),
            search=str(config.solver.search),
        )
        for line in config.solver.subgroup.splitlines()
        if line.strip()
    ]
    solve = "[\n" + ",\n".join(setup_list) + "\n]"
    batch_input = BatchInput(
        puzzle=cube.mdefs,
        ignore=config.solver.equivalences,
        solve=solve,
        preAdjust=config.solver.pre_adjust,
        postAdjust=config.solver.post_adjust,
        subgroups=subgroups,
    )
    return PreparedPipeline(cube, config, records, setups, batch_input)


def build_outputs(
    prepared: PreparedPipeline, result: BatchResult
) -> dict[str, Any]:
    solutions_by_setup: dict[str, list[str]] = {}
    expected_setups = set(prepared.setups)
    for case in result.cases:
        if case.setup not in expected_setups:
            raise ValueError(f"solver returned unknown setup: {case.setup!r}")
        if case.setup in solutions_by_setup:
            raise ValueError(f"solver returned setup more than once: {case.setup!r}")
        solutions_by_setup[case.setup] = case.solutions
    missing = expected_setups - solutions_by_setup.keys()
    if missing:
        raise ValueError(f"solver omitted setups: {sorted(missing)!r}")

    algs_info: dict[str, dict[str, Any]] = {}
    groups_info: dict[str, list[int]] = {}
    algsets_info: dict[str, list[str]] = {}
    scrambles: dict[str, list[str]] = {}
    combined: dict[str, str] = {}
    for case_id, record in enumerate(prepared.records, start=1):
        setup = next(
            setup
            for setup, mapped_id in prepared.setups.items()
            if mapped_id == case_id
        )
        exposed = _expose_solutions(
            solutions_by_setup[setup],
            prepared.cube,
            prepared.config.output,
        )
        key = str(case_id)
        algs_info[key] = {
            "a": record.algs,
            "name": record.name,
            "group": record.group,
            "algset": record.algset,
            "s": exposed[0],
        }
        scrambles[key] = exposed
        group_key = f"{record.algset} {record.group}"
        groups_info.setdefault(group_key, []).append(case_id)
        algsets_info.setdefault(record.algset, [])
        if group_key not in algsets_info[record.algset]:
            algsets_info[record.algset].append(group_key)
        if record.svg is not None:
            combined[key] = record.svg

    outputs: dict[str, Any] = {
        "metadata.json": prepared.config.metadata.model_dump(),
        "algs_info.json": algs_info,
        "groups_info.json": groups_info,
        "algsets_info.json": algsets_info,
        "scrambles.json": scrambles,
        "solver.json": result.to_dict(),
    }
    if any(record.svg is not None for record in prepared.records):
        if len(combined) != len(prepared.records):
            raise ValueError("visualizer produced incomplete SVG output")
        outputs["combined.json"] = combined
    return outputs


def _expose_solutions(
    solutions: list[str], cube: Cube, output: OutputConfig
) -> list[str]:
    exposed: list[str] = []
    seen: set[str] = set()
    for raw in solutions:
        without_annotation = re.sub(r"\([^\)]*\)\s*", "", raw).strip()
        if not without_annotation:
            continue
        inverted = cube.clone().invert(without_annotation)
        converted = convert_solution(output.solution_notation, inverted)
        if converted and converted not in seen:
            seen.add(converted)
            exposed.append(converted)
            if len(exposed) == output.solution_limit:
                break
    if not exposed:
        return ["error: no solution"]
    return exposed


def _load_yaml_mapping(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream)
    if not isinstance(data, dict):
        raise ValueError(f"pipeline YAML must contain a mapping: {path}")
    return data


def _resolve(base_path: Path, path: str) -> Path:
    resolved = Path(path)
    return resolved if resolved.is_absolute() else base_path / resolved


def _write_outputs(destination: Path, outputs: dict[str, Any]) -> tuple[Path, ...]:
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "selected_algsets.json").unlink(missing_ok=True)
    written: list[Path] = []
    for filename, value in outputs.items():
        target = destination / filename
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=destination,
            prefix=f".{filename}.",
            delete=False,
        ) as stream:
            json.dump(value, stream, ensure_ascii=False)
            temporary = Path(stream.name)
        temporary.replace(target)
        written.append(target)
    return tuple(written)
