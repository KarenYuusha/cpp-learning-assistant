"""Conservative constant and extent inference for simple C/C++ loops."""

import re


INTEGER_EXPRESSION = r"(?:[A-Za-z_]\w*|[+-]?\d+)(?:\s*[+-]\s*\d+)?"
_DECLARATION = re.compile(
    r"\b(?P<unsigned>unsigned\s+)?(?P<type>int|char|long|short|size_t|std\s*::\s*vector\s*<[^;<>]+>)\s+"
    r"(?P<items>[^;()]+);"
)
_DECLARATOR = re.compile(
    r"\s*(?P<name>[A-Za-z_]\w*)\s*(?:\[(?P<extent>[^\[\]]*)\])?"
    r"\s*(?:=\s*(?P<value>[^{}]+)|=?\s*\{(?P<elements>[^{}]*)\})?\s*"
)


def integer_value(expression: str, constants: dict[str, int]) -> int | None:
    value = re.fullmatch(r"\s*([A-Za-z_]\w*|[+-]?\d+)\s*([+-]\s*\d+)?\s*", expression)
    if value is None:
        return None
    base, shift = value.groups()
    number = constants.get(base) if base[0].isalpha() or base[0] == "_" else int(base)
    return None if number is None else number + int(re.sub(r"\s+", "", shift or "0"))


def writes_variable(code: str, name: str) -> bool:
    name = re.escape(name)
    return bool(re.search(
        rf"(?:\+\+|--|&)\s*\b{name}\b|\b{name}\b\s*(?:\+\+|--|[+\-*/%&|^]=|<<=|>>=|=(?!=))"
        rf"|\b\w+\s*\((?:[^;{{}}()]*,\s*|\s*){name}\s*[,)]"
        rf"|&+\s*\w+\s*=\s*{name}\b",
        code,
    ))


def _active_blocks(code: str) -> set[int]:
    stack = []
    for match in re.finditer(r"[{}]", code):
        if match.group() == "{":
            stack.append(match.start())
        elif stack:
            stack.pop()
    return set(stack)


def declarations_at_loop(prefix: str, body: str) -> tuple[dict[str, int], dict[str, int]]:
    constants: dict[str, int] = {}
    extents: dict[str, int] = {}
    visible_blocks = _active_blocks(prefix)
    for declaration in _DECLARATION.finditer(prefix):
        blocks = _active_blocks(prefix[:declaration.start()])
        if not blocks <= visible_blocks:
            continue
        vector = "::" in declaration["type"]
        for item in re.split(r",(?![^{}]*\})", declaration["items"]):
            match = _DECLARATOR.fullmatch(item)
            if match is None:
                continue
            name, extent, value, elements = match.groups()
            later = prefix[declaration.end():] + "\n" + body
            if vector or extent is not None:
                size = integer_value(extent, constants) if extent else None
                if (vector or extent == "") and elements is not None:
                    size = len([element for element in elements.split(",") if element.strip()])
                vector_changed = vector and (
                    not blocks or writes_variable(later, name)
                    or re.search(rf"\b{re.escape(name)}\s*\.\s*(?!size\s*\()[A-Za-z_]\w*\s*\(", later)
                )
                if size is not None and not vector_changed:
                    extents[name] = size
                else:
                    extents.pop(name, None)
                constants.pop(name, None)
            else:
                number = integer_value(value, constants) if value else None
                if (
                    number is not None and blocks and not declaration["unsigned"]
                    and declaration["type"] != "size_t" and not writes_variable(later, name)
                ):
                    constants[name] = number
                else:
                    constants.pop(name, None)
                extents.pop(name, None)
    return constants, extents
