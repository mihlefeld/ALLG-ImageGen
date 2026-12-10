import csv
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

DocumentReader = Callable[[str | Path], list["DocumentRow"]]

_READERS: dict[str, DocumentReader] = {}


@dataclass(frozen=True)
class DocumentRow:
    index: int
    algset: str
    group: str
    name: str
    algs: tuple[str, ...]
    first_alg: str


def register_document_format(
    name: str,
) -> Callable[[DocumentReader], DocumentReader]:
    def decorator(reader: DocumentReader) -> DocumentReader:
        if not name:
            raise ValueError("document format name must not be empty")
        if name in _READERS:
            raise ValueError(f"document format {name!r} is already registered")
        _READERS[name] = reader
        return reader

    return decorator


def document_format_names() -> tuple[str, ...]:
    return tuple(sorted(_READERS))


def get_document_format(name: str) -> DocumentReader:
    try:
        return _READERS[name]
    except KeyError as exc:
        raise ValueError(
            f"unknown document format {name!r}; available formats: "
            f"{', '.join(document_format_names())}"
        ) from exc


def read_document(name: str, path: str | Path) -> list[DocumentRow]:
    return get_document_format(name)(path)


def _read_allg_csv(path: str | Path, *, skewb: bool) -> list[DocumentRow]:
    path = Path(path)
    rows: list[DocumentRow] = []
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"Algset", "Group", "Name", "Algs"}
        if reader.fieldnames is None:
            raise ValueError(f"document {path} has no CSV header")
        missing = required - set(reader.fieldnames)
        if missing:
            raise ValueError(
                f"document {path} is missing required columns: {sorted(missing)!r}"
            )
        for index, row in enumerate(reader):
            algset = (row["Algset"] or "").strip()
            group = (row["Group"] or "").strip()
            name = (row["Name"] or "").strip()
            algs = tuple(
                alg.strip()
                for alg in (row["Algs"] or "").splitlines()
                if alg.strip()
            )
            if not algs:
                continue
            first_alg = algs[0]
            if skewb:
                candidates = [alg for alg in algs if "H" not in alg and "S" not in alg]
                if not candidates:
                    raise ValueError(
                        f"Skewb document row {index} has no algorithm without H or S"
                    )
                first_alg = candidates[0]
            rows.append(
                DocumentRow(
                    index=index,
                    algset=algset,
                    group=group,
                    name=name,
                    algs=algs,
                    first_alg=first_alg,
                )
            )
    return rows


@register_document_format("allg-csv")
def read_allg_csv(path: str | Path) -> list[DocumentRow]:
    return _read_allg_csv(path, skewb=False)


@register_document_format("allg-csv-skewb")
def read_allg_csv_skewb(path: str | Path) -> list[DocumentRow]:
    return _read_allg_csv(path, skewb=True)
