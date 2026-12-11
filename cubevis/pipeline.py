import json
import re
import tempfile
import warnings
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator
from rich.prompt import Prompt

from cubevis.cube import Cube
from cubevis.output import convert_solution, solution_converter_names
from cubevis.parse import ParsedRecord, Parser, ParserConfig
from cubevis.solver.solver import (
    BatchInput,
    BatchResult,
    CaseResult,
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
    batching: Literal["none", "auto"] = "auto"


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
    destination: str | None = None
    metadata: TrainerMetadata
    solver: SolverConfig
    parser: ParserConfig
    output: OutputConfig

    @field_validator("name", "vis", "puzzle", "destination")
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
    visualizer: Visualizer | None = None


@dataclass(frozen=True)
class PipelineResult:
    destination: Path
    case_count: int
    output_paths: tuple[Path, ...]


SolverRunner = Callable[..., BatchResult]
SolverJsonMode = Literal["full", "missing", "skip"]
ERROR_DUPLICATE_CASE = "error duplicate case"


def run_pipeline(
    entry_path: str | Path,
    destination: str | Path | None = None,
    *,
    runner: SolverRunner = run_batch,
    node_path: Path = Path("node"),
    solver_json_mode: SolverJsonMode | None = None,
) -> PipelineResult:
    entry = Path(entry_path)
    data = _load_yaml_mapping(entry)
    config = PipelineConfig.model_validate(data)
    if destination is None:
        destination = config.destination
    if destination is None:
        raise ValueError("destination is required when the pipeline has no default")
    base_path = Path.cwd()
    cube = Cube.from_yaml(_resolve(base_path, config.puzzle))
    visualizer = (
        Visualizer.from_yaml(_resolve(base_path, config.vis))
        if config.vis is not None
        else None
    )
    parser = Parser(cube, config.parser, visualizer, base_path)
    prepared = prepare_pipeline(config, cube, parser.parse(), visualizer)
    if solver_json_mode not in (None, "full", "missing", "skip"):
        raise ValueError(f"unknown solver.json mode: {solver_json_mode!r}")

    destination_path = Path(destination)
    solver_json_path = destination_path / "solver.json"
    preserve_solver_json = False
    if solver_json_path.is_file():
        mode = solver_json_mode or _prompt_solver_json_mode()
        if mode == "skip":
            existing_result = _load_solver_result(solver_json_path)
            solver_result = existing_result
            preserve_solver_json = True
        elif mode == "missing":
            existing_result = _load_solver_result(solver_json_path)
            missing_setups = _missing_setups(prepared, existing_result)
            if missing_setups:
                missing_input = replace(
                    prepared.batch_input,
                    solve="[\n" + ",\n".join(missing_setups) + "\n]",
                )
                generated_result = runner(missing_input, node_path=node_path)
                solver_result = _merge_solver_results(
                    prepared, existing_result, generated_result, missing_setups
                )
            else:
                solver_result = existing_result
                preserve_solver_json = True
        else:
            solver_result = runner(prepared.batch_input, node_path=node_path)
    else:
        solver_result = runner(prepared.batch_input, node_path=node_path)

    outputs = build_outputs(prepared, solver_result)
    output_paths = _write_outputs(
        destination_path, outputs, preserve_solver_json=preserve_solver_json
    )
    return PipelineResult(destination_path, len(prepared.records), output_paths)


def _prompt_solver_json_mode() -> SolverJsonMode:
    answer = Prompt.ask(
        "solver.json already exists: (f)ull regeneration, "
        "(m)issing cases only, (s)kip",
        choices=["f", "m", "s"],
        default="m",
    )
    if answer == "f":
        return "full"
    if answer == "s":
        return "skip"
    return "missing"


def _load_solver_result(path: Path) -> BatchResult:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        raise ValueError(f"invalid solver.json structure: {path}")
    try:
        return BatchResult(
            num_states=data.get("num_states"),
            cases=[CaseResult(**case) for case in data["cases"]],
            move_weights=data.get("move_weights", {}),
            errors=data.get("errors", []),
            bfs_progress=data.get("bfs_progress", []),
        )
    except TypeError as error:
        raise ValueError(f"invalid solver.json structure: {path}") from error


def _missing_setups(
    prepared: PreparedPipeline, existing_result: BatchResult
) -> list[str]:
    existing_by_setup: dict[str, CaseResult] = {}
    expected_setups = set(prepared.setups)
    for case in existing_result.cases:
        if case.setup not in expected_setups:
            raise ValueError(f"solver.json contains unknown setup: {case.setup!r}")
        if case.setup in existing_by_setup:
            raise ValueError(
                f"solver.json contains setup more than once: {case.setup!r}"
            )
        existing_by_setup[case.setup] = case
    return [
        setup
        for setup in prepared.setups
        if setup not in existing_by_setup or not existing_by_setup[setup].solutions
    ]


def _merge_solver_results(
    prepared: PreparedPipeline,
    existing_result: BatchResult,
    generated_result: BatchResult,
    missing_setups: list[str],
) -> BatchResult:
    generated_by_setup: dict[str, CaseResult] = {}
    expected_missing = set(missing_setups)
    for case in generated_result.cases:
        if case.setup not in expected_missing:
            raise ValueError(
                f"solver returned unexpected setup while filling missing cases: "
                f"{case.setup!r}"
            )
        if case.setup in generated_by_setup:
            raise ValueError(f"solver returned setup more than once: {case.setup!r}")
        generated_by_setup[case.setup] = case
    omitted = expected_missing - generated_by_setup.keys()
    if omitted:
        warnings.warn(
            f"solver omitted setups; using duplicate-case errors: {sorted(omitted)!r}",
            RuntimeWarning,
            stacklevel=2,
        )

    cases_by_setup = {case.setup: case for case in existing_result.cases}
    cases_by_setup.update(generated_by_setup)
    cases = []
    for setup, case_id in prepared.setups.items():
        case = cases_by_setup.get(setup)
        if case is None or not case.solutions or all(
            not solution.strip() for solution in case.solutions
        ):
            case = CaseResult(
                index=case_id - 1,
                case_num=case_id,
                setup=ERROR_DUPLICATE_CASE,
                solutions=[ERROR_DUPLICATE_CASE],
            )
        else:
            case = CaseResult(
                index=case_id - 1,
                case_num=case_id,
                setup=case.setup,
                solutions=case.solutions,
            )
        cases.append(case)
    return BatchResult(
        num_states=(
            existing_result.num_states
            if existing_result.num_states is not None
            else generated_result.num_states
        ),
        cases=cases,
        move_weights=existing_result.move_weights or generated_result.move_weights,
        errors=existing_result.errors + generated_result.errors,
        bfs_progress=existing_result.bfs_progress + generated_result.bfs_progress,
    )


def prepare_pipeline(
    config: PipelineConfig,
    cube: Cube,
    records: list[ParsedRecord],
    visualizer: Visualizer | None = None,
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
        batching=config.solver.batching,
    )
    return PreparedPipeline(cube, config, records, setups, batch_input, visualizer)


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
        warnings.warn(
            f"solver omitted setups; using duplicate-case errors: {sorted(missing)!r}",
            RuntimeWarning,
            stacklevel=2,
        )
        for setup in missing:
            solutions_by_setup[setup] = [ERROR_DUPLICATE_CASE]

    solver_cases = list(result.cases)
    for setup in missing:
        case_id = prepared.setups[setup]
        solver_cases.append(
            CaseResult(
                index=case_id - 1,
                case_num=case_id,
                setup=ERROR_DUPLICATE_CASE,
                solutions=[ERROR_DUPLICATE_CASE],
            )
        )
    solver_result = BatchResult(
        num_states=result.num_states,
        cases=solver_cases,
        move_weights=result.move_weights,
        errors=result.errors,
        bfs_progress=result.bfs_progress,
    )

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
        "solver.json": solver_result.to_dict(),
    }
    adjustment = _equivalent_adjustment(
        prepared.cube,
        prepared.config.solver.pre_adjust,
        prepared.config.solver.post_adjust,
    )
    if adjustment is not None and prepared.visualizer is not None:
        try:
            outputs["u_move.json"] = prepared.visualizer.move_cycles(adjustment)
        except Exception as exc:
            warnings.warn(
                f"could not create u_move.json for adjustment {adjustment!r}: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )
    if any(record.svg is not None for record in prepared.records):
        if len(combined) != len(prepared.records):
            raise ValueError("visualizer produced incomplete SVG output")
        outputs["combined.json"] = combined
    return outputs


def _equivalent_adjustment(cube: Cube, pre: str, post: str) -> str | None:
    pre_tokens = cube._tokenize(pre)
    post_tokens = cube._tokenize(post)
    if len(pre_tokens) != 1 or len(post_tokens) != 1:
        return None

    def signature(token: tuple[str, int]) -> tuple[str, int]:
        move, quantity = token
        return move, quantity % cube.max_cycles[move]

    if signature(pre_tokens[0]) != signature(post_tokens[0]):
        return None
    return post


def _expose_solutions(
    solutions: list[str], cube: Cube, output: OutputConfig
) -> list[str]:
    exposed: list[str] = []
    seen: set[str] = set()
    for raw in solutions:
        without_annotation = re.sub(r"\([^\)]*\)\s*", "", raw).strip()
        if not without_annotation:
            continue
        if without_annotation == ERROR_DUPLICATE_CASE:
            return [ERROR_DUPLICATE_CASE]
        inverted = cube.clone().invert(without_annotation)
        converted = convert_solution(output.solution_notation, inverted)
        if converted and converted not in seen:
            seen.add(converted)
            exposed.append(converted)
            if len(exposed) == output.solution_limit:
                break
    if not exposed:
        return [ERROR_DUPLICATE_CASE]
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


def _write_outputs(
    destination: Path,
    outputs: dict[str, Any],
    *,
    preserve_solver_json: bool = False,
) -> tuple[Path, ...]:
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "selected_algsets.json").unlink(missing_ok=True)
    if "u_move.json" not in outputs:
        (destination / "u_move.json").unlink(missing_ok=True)
    written: list[Path] = []
    for filename, value in outputs.items():
        target = destination / filename
        if filename == "solver.json" and preserve_solver_json:
            written.append(target)
            continue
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
