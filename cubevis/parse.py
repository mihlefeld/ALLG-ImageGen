import itertools
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from cubevis.cube import Cube
from cubevis.documents import document_format_names, read_document
from cubevis.notation import convert_notation, notation_names
from cubevis.vis import Visualizer

logger = logging.getLogger(__name__)


class ReferenceRotationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rotsets: list[list[str]] = Field(min_length=1)
    reference: str = Field(min_length=1)
    overrides: dict[str, str] = Field(default_factory=dict)

    @field_validator("rotsets")
    @classmethod
    def validate_rotsets(cls, rotsets: list[list[str]]) -> list[list[str]]:
        if any(not rotations for rotations in rotsets):
            raise ValueError("reference rotation sets must not be empty")
        return rotsets

    @field_validator("reference")
    @classmethod
    def validate_reference(cls, reference: str) -> str:
        reference = reference.strip()
        if not reference:
            raise ValueError("reference must not be blank")
        return reference

    @field_validator("overrides")
    @classmethod
    def validate_overrides(cls, overrides: dict[str, str]) -> dict[str, str]:
        invalid = {
            key: value
            for key, value in overrides.items()
            if not key.strip() or not value.strip()
        }
        if invalid:
            raise ValueError(f"reference rotation overrides must not be blank: {invalid!r}")
        return {key.strip(): value.strip() for key, value in overrides.items()}


class ParserConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_format: str = Field(min_length=1)
    notation: str = Field(min_length=1)
    source_path: str = Field(min_length=1)
    source_link: str | None = None
    algsets: list[str] | None = None
    refrot: ReferenceRotationConfig | None = None

    @field_validator("document_format")
    @classmethod
    def validate_document_format(cls, value: str) -> str:
        if value not in document_format_names():
            raise ValueError(
                f"unknown document format {value!r}; available formats: "
                f"{', '.join(document_format_names())}"
            )
        return value

    @field_validator("notation")
    @classmethod
    def validate_notation(cls, value: str) -> str:
        if value not in notation_names():
            raise ValueError(
                f"unknown notation {value!r}; available notations: "
                f"{', '.join(notation_names())}"
            )
        return value

    @field_validator("source_path")
    @classmethod
    def validate_source_path(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("source_path must not be blank")
        return value

    @field_validator("algsets")
    @classmethod
    def validate_algsets(cls, values: list[str] | None) -> list[str] | None:
        if values is None:
            return None
        cleaned = [value.strip() for value in values]
        if not cleaned or any(not value for value in cleaned):
            raise ValueError("algsets must contain non-blank names")
        return cleaned


class ParsedRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int
    algset: str
    group: str
    name: str
    algs: list[str]
    parsed_alg: str
    svg: str | None = None


class Parser:
    def __init__(
        self,
        cube: Cube,
        config: ParserConfig | Mapping[str, Any],
        visualizer: Visualizer | None = None,
        base_path: str | Path = ".",
    ) -> None:
        self.cube = cube
        self.config = (
            config
            if isinstance(config, ParserConfig)
            else ParserConfig.model_validate(config)
        )
        self.visualizer = visualizer
        self.base_path = Path(base_path)

    def parse(self) -> list[ParsedRecord]:
        source_path = Path(self.config.source_path)
        if not source_path.is_absolute():
            source_path = self.base_path / source_path
        document_rows = read_document(self.config.document_format, source_path)
        if self.config.algsets is not None:
            selected_algsets = set(self.config.algsets)
            document_algsets = {row.algset for row in document_rows}
            missing_algsets = selected_algsets - document_algsets
            if missing_algsets:
                raise ValueError(
                    f"document is missing configured algsets: "
                    f"{sorted(missing_algsets)!r}"
                )
            document_rows = [
                row for row in document_rows if row.algset in selected_algsets
            ]
        grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
        for row in document_rows:
            key = (row.algset, row.group, row.name)
            if key not in grouped:
                grouped[key] = {
                    "index": row.index,
                    "algset": row.algset,
                    "group": row.group,
                    "name": row.name,
                    "algs": list(row.algs),
                    "first_alg": row.first_alg,
                }
            else:
                grouped[key]["algs"].extend(row.algs)

        records: list[ParsedRecord] = []
        for group in grouped.values():
            parsed_alg = convert_notation(
                self.config.notation, group["first_alg"], self.cube
            )
            rotation = self._reference_rotation(group["algset"], parsed_alg)
            if rotation is None:
                logger.error(
                    "Skipping alg %r (%s/%s): no configured reference rotation",
                    group["name"],
                    group["algset"],
                    group["group"],
                )
                continue
            parsed_alg = " ".join(value for value in (parsed_alg, rotation) if value)
            records.append(
                ParsedRecord(
                    index=group["index"],
                    algset=group["algset"],
                    group=group["group"],
                    name=group["name"],
                    algs=group["algs"],
                    parsed_alg=parsed_alg,
                    svg=self.visualizer.inverse(parsed_alg) if self.visualizer else None,
                )
            )
        if not records:
            raise ValueError(f"document produced no valid algorithms: {source_path}")
        return records

    def _reference_rotation(self, algset: str, parsed_alg: str) -> str | None:
        if self.config.refrot is None:
            return ""
        reference = self.config.refrot.overrides.get(
            algset, self.config.refrot.reference
        )
        if reference not in self.cube.pieces:
            raise ValueError(
                f"reference piece {reference!r} is not present in cube {self.cube.name!r}"
            )
        candidates = []
        for rotations in itertools.product(*self.config.refrot.rotsets):
            candidate = " ".join(
                rotation for rotation in rotations if rotation
            ).strip()
            self.cube._tokenize(candidate)
            candidates.append(candidate)
        alg_cube = self.cube.clone()
        alg_cube.scramble(parsed_alg)
        for candidate in candidates:
            candidate_cube = alg_cube.clone()
            candidate_cube.move(candidate)
            if candidate_cube.pieces[reference] == (reference, 0):
                return candidate
        return None
