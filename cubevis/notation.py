import re
from collections.abc import Callable

from cubevis.cube import Cube, FTORotations

NotationConverter = Callable[[str, Cube], str]

_CONVERTERS: dict[str, NotationConverter] = {}


def register_notation(name: str) -> Callable[[NotationConverter], NotationConverter]:
    def decorator(converter: NotationConverter) -> NotationConverter:
        if not name:
            raise ValueError("notation name must not be empty")
        if name in _CONVERTERS:
            raise ValueError(f"notation {name!r} is already registered")
        _CONVERTERS[name] = converter
        return converter

    return decorator


def notation_names() -> tuple[str, ...]:
    return tuple(sorted(_CONVERTERS))


def get_notation(name: str) -> NotationConverter:
    try:
        return _CONVERTERS[name]
    except KeyError as exc:
        raise ValueError(
            f"unknown notation {name!r}; available notations: "
            f"{', '.join(notation_names())}"
        ) from exc


def convert_notation(name: str, alg: str, cube: Cube) -> str:
    return get_notation(name)(alg, cube)


@register_notation("identity")
def identity_notation(alg: str, cube: Cube) -> str:
    del cube
    return alg.strip()


@register_notation("cleanup")
def cleanup_notation(alg: str, cube: Cube) -> str:
    cleaned_alg = re.sub(
        r"/\w+'?| \(Cancel\)| \(cancel\)|[\(\)\[\]\"]",
        "",
        alg,
    ).strip()
    moves: list[str] = []
    for move in cleaned_alg.split():
        move_match = re.match(r"\d*[A-Za-z]+", move)
        if move_match is None:
            moves.append(move)
            continue

        move_name = move_match.group(0)
        if move_name not in cube.max_cycles:
            raise ValueError(f"unknown move {move_name!r} in algorithm {alg!r}")
        quantity_matches = re.findall(r"\d", move[move_match.end() :])
        quantity = int(quantity_matches[-1]) if quantity_matches else 1
        inverted = "'" in move
        cycles = cube.max_cycles[move_name]
        if quantity > cycles // 2:
            quantity = cycles - (quantity % cycles)
            inverted = not inverted
        inverse_suffix = "'" if inverted else ""
        quantity_suffix = "" if quantity == 1 else str(quantity)
        moves.append(f"{move_name}{quantity_suffix}{inverse_suffix}")
    return " ".join(moves)


_PYRAMINX_ROTATIONS = {
    "[b]": "z",
    "[b']": "z'",
    "[r]": "x",
    "[r']": "x'",
    "[l]": "xl",
    "[l']": "xl'",
}


@register_notation("pyraminx-bracket")
def pyraminx_bracket_notation(alg: str, cube: Cube) -> str:
    for source, target in _PYRAMINX_ROTATIONS.items():
        alg = alg.replace(source, target)
    return cleanup_notation(alg, cube)


@register_notation("fto-bracket")
def fto_bracket_notation(alg: str, cube: Cube) -> str:
    alg = re.sub(r",\s*", ",", cleanup_notation(alg, cube))
    cif_orbit = {"R", "L", "B", "D"}
    eif_orbit = {"R", "L", "B", "U"}
    cif = {
        "R": "R",
        "L": "P",
        "U": "W",
        "D": "Y",
        "F": "G",
        "B": "B",
        "BR": "Z",
        "BL": "O",
    }
    eif = {
        "R": "G",
        "L": "O",
        "U": "W",
        "D": "Y",
        "F": "P",
        "B": "Z",
        "BR": "R",
        "BL": "B",
    }
    front_checking_stickers = ["P", "G"]
    face_maps = [eif, cif]
    to_top_rotations = {
        "W": "",
        "Y": "t xl",
        "R": "t'",
        "P": "t",
        "G": "xr",
        "B": "xr' t",
        "O": "xl",
        "Z": "xr'",
    }

    in_cif = True
    converted: list[str] = []
    for move in alg.split():
        if "{" not in move:
            converted.append(move if in_cif else "e" + move)
            continue

        sides = move.strip("{}").upper().split(",")
        if len(sides) != 2:
            raise ValueError(f"invalid FTO orientation token: {move!r}")
        top, front = sides
        if top not in face_maps[in_cif] or front not in face_maps[in_cif]:
            raise ValueError(f"invalid FTO orientation token: {move!r}")
        top_side = face_maps[in_cif][top]
        front_side = face_maps[in_cif][front]
        if in_cif:
            switches = (top in cif_orbit) != (front in cif_orbit)
        else:
            switches = (top in eif_orbit) == (front in eif_orbit)
        if switches:
            in_cif = not in_cif

        rotation_cube = FTORotations()
        rotations = [to_top_rotations[top_side]]
        if rotations[0]:
            rotation_cube.move(rotations[0])
        else:
            rotations = []
        front_check = front_checking_stickers[in_cif]
        if rotation_cube.pieces[front_check][0] == front_side:
            converted.extend(rotations)
            continue

        for index in range(2):
            rotation_cube.move("y")
            if rotation_cube.pieces[front_check][0] == front_side:
                rotations.append("y'" if index > 0 else "y")
                break
        if rotation_cube.pieces[front_check][0] != front_side:
            raise ValueError(f"FTO orientation is impossible: {move!r}")
        converted.append(" ".join(rotations))

    return " ".join(converted)


_SQUARE_ONE_HEADER = re.compile(r"^\s*\[[ A-Z]*\]\s*")
_SQUARE_ONE_PART = re.compile(r"^\s*([+-]?\d+)\s*,\s*([+-]?\d+)\s*$")


@register_notation("sq1-slash")
def square_one_slash_notation(alg: str, cube: Cube) -> str:
    del cube
    source = _SQUARE_ONE_HEADER.sub("", alg).strip()
    if "/" not in source:
        raise ValueError(f"expected Square-1 slash notation: {alg!r}")

    converted: list[str] = []
    parts = source.split("/")
    for part in parts:
        if not part.strip():
            converted.append("")
            continue
        match = _SQUARE_ONE_PART.fullmatch(part)
        if match is None:
            raise ValueError(f"invalid Square-1 slash notation part: {part!r}")
        top, bottom = (int(value) % 12 for value in match.groups())
        part_moves: list[str] = []
        if top:
            part_moves.append(
                f"u{top}" if top <= 6 else f"u{12 - top}'"
            )
        if bottom:
            part_moves.append(
                f"d{bottom}" if bottom <= 6 else f"d{12 - bottom}'"
            )
        converted.append(" ".join(part_moves))

    result = " s ".join(converted).strip()
    return re.sub(r"([ud])1(?=[' ]|$)", r"\1", result)
