import re
from collections.abc import Callable

SolutionConverter = Callable[[str], str]

_CONVERTERS: dict[str, SolutionConverter] = {}


def register_solution_converter(
    name: str,
) -> Callable[[SolutionConverter], SolutionConverter]:
    def decorator(converter: SolutionConverter) -> SolutionConverter:
        if not name:
            raise ValueError("solution converter name must not be empty")
        if name in _CONVERTERS:
            raise ValueError(f"solution converter {name!r} is already registered")
        _CONVERTERS[name] = converter
        return converter

    return decorator


def solution_converter_names() -> tuple[str, ...]:
    return tuple(sorted(_CONVERTERS))


def convert_solution(name: str, solution: str) -> str:
    try:
        converter = _CONVERTERS[name]
    except KeyError as exc:
        raise ValueError(
            f"unknown solution converter {name!r}; available converters: "
            f"{', '.join(solution_converter_names())}"
        ) from exc
    return converter(solution)


@register_solution_converter("cube-notation")
def cube_notation(solution: str) -> str:
    return solution


@register_solution_converter("skewb-trainer")
def skewb_trainer_notation(solution: str) -> str:
    return (
        solution.replace("r", "R")
        .replace("l", "L")
        .replace("B", "U")
        .replace("b", "B")
    )


@register_solution_converter("sq1-standard")
def square_one_standard_notation(alg: str) -> str:
    moves = re.findall(r"T|[UD][2']?|t", alg)
    standard_moves: list[str] = []
    current_u = 0
    current_d = 0

    def normalize_move(move: int) -> int:
        return move - 12 if move > 6 else move

    for move in moves:
        move_type = move[0]
        multiplier = 1
        if move[-1] == "'":
            multiplier = -1
        if move[-1] == "2":
            multiplier = 2
        if move_type == "U":
            current_u += multiplier * 3
        if move_type == "D":
            current_d += multiplier * 3
        if move == "T":
            current_u += 1
            standard_moves += [
                f"{normalize_move(current_u)},{normalize_move(current_d)}",
                "/",
            ]
            current_u = -1
            current_d = 0
        if move == "t":
            current_d -= 1
            standard_moves += [
                f"{normalize_move(current_u)},{normalize_move(current_d)}",
                "/",
            ]
            current_u = 0
            current_d = 1
    standard_moves.append(f"{normalize_move(current_u)},{normalize_move(current_d)}")
    return " ".join(standard_moves)


@register_solution_converter("5x5-trainer")
def five_by_five_trainer_notation(solution: str) -> str:
    solution = re.sub(r"rur2", "r U2 r'", solution)
    solution = re.sub(r"rur'", "r U' r'", solution)
    solution = re.sub(r"rur", "r U r'", solution)
    solution = re.sub(r"lul2", "l' U2 l", solution)
    solution = re.sub(r"lul'", "l' U' l", solution)
    solution = re.sub(r"lul", "l' U l", solution)
    moves = solution.split()
    if moves and "U" in moves[0]:
        moves.pop(0)
    if moves and "U" in moves[-1]:
        moves.pop()
    return " ".join(moves)
