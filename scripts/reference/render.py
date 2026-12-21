"""Render griffe objects (classes, functions, attributes) as VitePress Markdown.

VitePress compiles every page as a Vue template, so the rendered text must never hold an
HTML tag or a `{{` interpolation by accident:

- prose escapes `<`, `>`, `{{` and `}}`, plus the Markdown emphasis characters `*` and `_`
  (docstrings use none, but name `__cause__` or `*_array`);
- inline code holding `{{` or `}}` becomes `<code v-pre>`;
- signatures and code go in fences, which VitePress compiles with v-pre.

Links between symbols are written as placeholders while rendering, and resolved once every
page is known (`resolve_links`).
"""

from __future__ import annotations

import ast
import html
import json
import re
import textwrap
from collections.abc import Callable, Iterable

import griffe

# Special methods documented with the public API; the others (__repr__, __hash__,
# __getstate__...) are left out like private names.
DOCUMENTED_DUNDERS = frozenset(
    """
    __init__ __call__ __len__ __getitem__ __setitem__ __delitem__ __contains__ __iter__
    __next__ __enter__ __exit__ __bool__ __eq__ __ne__ __lt__ __le__ __gt__ __ge__
    __add__ __sub__ __mul__ __truediv__ __floordiv__ __mod__ __neg__ __pos__ __abs__
    __iadd__ __isub__ __imul__ __itruediv__ __and__ __or__ __xor__ __invert__
    """.split()
)

_LINK_START, _LINK_MIDDLE, _LINK_END = "\ue000", "\ue001", "\ue002"
_LINK_RE = re.compile(f"{_LINK_START}([^{_LINK_MIDDLE}]*){_LINK_MIDDLE}([^{_LINK_END}]*){_LINK_END}")

# Code spans and URLs are not escaped. VitePress links bare URLs, and checks the loopback
# ones (http://localhost:3000...) as dead links: those are examples, shown as code.
_PROTECTED_RE = re.compile(
    r"(?P<url>https?://[^\s<>`]*[^\s<>`.,;:!?)\]'\"])|(`+)(.+?)(?<!`)\2(?!`)"
)
_LOOPBACK_RE = re.compile(r"https?://(localhost|127\.0\.0\.1|0\.0\.0\.0|\[::1?\])\b")
_LIST_RE = re.compile(r"^([-*+]|\d+[.)])\s+")
_BULLET_RE = re.compile(r"^(\s*)([-*+]\s+)")
_SETEXT_RE = re.compile(r"^\s*(=+|-+)\s*$")
_FENCE_RE = re.compile(r"^\s*(```+|~~~+)")
_COMPILED_MODULE_RE = re.compile(r"\b([A-Za-z_]\w*)\.[A-Za-z_]\w*_py_\w+\.")
_ID_INVALID_RE = re.compile(r"[^A-Za-z0-9_.-]")


# --- anchors and headings ---------------------------------------------------


def anchor_id(qualname: str) -> str:
    """The HTML id of a symbol: its qualified name, invalid id characters replaced."""
    return _ID_INVALID_RE.sub("-", qualname)


def heading(level: int, text: str, anchor: str) -> str:
    """A heading with an explicit anchor.

    A dunder name would read as bold Markdown and break the `{#id}` syntax: such headings
    are written in HTML, as VitePress renders the others.
    """
    level = min(level, 6)
    if "__" not in text and "__" not in anchor and "*" not in text:
        return f"{'#' * level} {text} {{#{anchor}}}"
    label = html.escape(text)
    return (
        f'<h{level} id="{anchor}" tabindex="-1">{label} '
        f'<a class="header-anchor" href="#{anchor}" '
        f'aria-label="Permalink to &quot;{label}&quot;">&#8203;</a></h{level}>'
    )


# --- front matter -----------------------------------------------------------

DESCRIPTION_LENGTH = 200
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_TAG_RE = re.compile(r"<[^>]+>")
_EXAMPLE_TAIL_RE = re.compile(r"\s*\b(?:[Ff]or e|E)xample\b(?: of [^.:]*)?:?\.?$")


def plain_text(markdown: str, limit: int = DESCRIPTION_LENGTH) -> str:
    """The first prose paragraph of rendered Markdown as one line of plain text, for a
    page description: links as their text, no code spans, emphasis, escapes or HTML, cut
    at a word boundary past limit characters. Headings, code blocks, tables and lists
    are skipped."""
    paragraphs = [paragraph.strip() for paragraph in markdown.strip().split("\n\n")]
    skipped = ("#", "```", "~~~", "<h", "|", "- ", "* ", "1. ", ">")
    paragraph = next((found for found in paragraphs if found and not found.startswith(skipped)), "")
    text = _MARKDOWN_LINK_RE.sub(r"\1", paragraph)
    text = _TAG_RE.sub("", text).replace("`", "").replace("**", "")
    text = re.sub(r"\\([\\`*_{}\[\]()#+\-.!<>])", r"\1", text)
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    # The lead-in of an example that follows (`... can call methods Example:`)
    text = _EXAMPLE_TAIL_RE.sub("", text).rstrip(",;")
    if len(text) > limit:
        text = text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return text


def front_matter(title: str, description: str = "", **extra: str) -> str:
    """A YAML front matter block: the page title and description (the <title> and the
    meta description of the page), then extra keys written as given. The values are
    JSON strings, which YAML reads as they are."""
    lines = [f"title: {json.dumps(title, ensure_ascii=False)}"]
    if description:
        lines.append(f"description: {json.dumps(description, ensure_ascii=False)}")
    lines += [f"{key}: {value}" for key, value in extra.items()]
    return "---\n" + "\n".join(lines) + "\n---"


# --- escaping ---------------------------------------------------------------


def _escape_prose(text: str) -> str:
    return (
        text.replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("{{", "&#123;&#123;")
        .replace("}}", "&#125;&#125;")
        .replace("*", r"\*")
        .replace("_", r"\_")
    )


def _escape_code_span(match: re.Match) -> str:
    content = match.group(3)
    if "{{" not in content and "}}" not in content:
        return match.group(0)
    return f"<code v-pre>{html.escape(content.strip(), quote=False)}</code>"


def _escape_line(line: str) -> str:
    prefix = ""
    bullet = _BULLET_RE.match(line)
    if bullet:
        prefix, line = bullet.group(0), line[bullet.end() :]
    elif line.lstrip().startswith("#"):
        indent = len(line) - len(line.lstrip())
        prefix, line = line[:indent] + "\\", line[indent:]
    parts, position = [], 0
    for match in _PROTECTED_RE.finditer(line):
        parts.append(_escape_prose(line[position : match.start()]))
        if match.group("url"):
            url = match.group("url")
            parts.append(f"`{url}`" if _LOOPBACK_RE.match(url) else url)
        else:
            parts.append(_escape_code_span(match))
        position = match.end()
    parts.append(_escape_prose(line[position:]))
    return prefix + "".join(parts)


def escape_text(text: str) -> str:
    """Escape prose for VitePress: no HTML, no Vue interpolation, no stray emphasis.

    Inline code spans are kept, in `<code v-pre>` when they hold `{{` or `}}`.
    """
    return "\n".join(_escape_line(line) for line in text.split("\n"))


def _fence(code: str, language: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
    marker = "`" * max(3, longest + 1)
    return f"{marker}{language}\n{code}\n{marker}"


def _code_language(code: str) -> str:
    if code.lstrip().startswith(">>>"):
        return "python"
    try:
        ast.parse(code)
    except SyntaxError:
        return "text"
    return "python"


# --- docstrings -------------------------------------------------------------


def _indent_of(line: str) -> int:
    return len(line) - len(line.lstrip())


def docstring_to_markdown(text: str, heading_level: int | None = None) -> str:
    """Render a docstring as Markdown.

    - reStructuredText-like underlined titles become headings at heading_level (`=`) and
      heading_level + 1 (`-`), or bold paragraphs without heading_level;
    - doctest blocks and indented blocks become fences (Python when they parse as such);
    - the rest is prose, escaped by escape_text.
    """
    lines = [line.rstrip() for line in text.expandtabs(4).split("\n")]
    out: list[str] = []
    previous_blank, in_list = True, False
    index = 0
    while index < len(lines):
        line = lines[index]
        stripped = line.lstrip()
        indent = _indent_of(line)
        following = lines[index + 1] if index + 1 < len(lines) else ""

        if not stripped:
            out.append("")
            previous_blank = True
            index += 1
            continue

        fence = _FENCE_RE.match(line)
        if fence:
            block = [line]
            index += 1
            while index < len(lines):
                block.append(lines[index])
                index += 1
                if lines[index - 1].strip().startswith(fence.group(1)):
                    break
            out.extend(textwrap.dedent("\n".join(block)).split("\n"))
            previous_blank, in_list = False, False
            continue

        if indent < 4 and not stripped.startswith(">>>") and _SETEXT_RE.match(following):
            underline = following.strip()
            if len(underline) >= 3:
                title = _escape_line(stripped)
                if heading_level is None:
                    out.extend(["", f"**{title}**", ""])
                else:
                    level = min(heading_level + (underline[0] == "-"), 6)
                    out.extend(["", f"{'#' * level} {title}", ""])
                previous_blank, in_list = True, False
                index += 2
                continue

        doctest = indent < 4 and stripped.startswith(">>>")
        indented = indent >= 4 and previous_blank and not in_list
        if doctest or indented:
            block = []
            while index < len(lines):
                current = lines[index]
                if doctest and not current.strip():
                    break
                if indented and current.strip() and _indent_of(current) < 4:
                    break
                block.append(current)
                index += 1
            while block and not block[-1].strip():
                block.pop()
            code = textwrap.dedent("\n".join(block))
            if out and out[-1]:
                out.append("")
            out.extend([_fence(code, _code_language(code)), ""])
            previous_blank, in_list = True, False
            continue

        if _LIST_RE.match(stripped):
            in_list = True
        elif indent == 0:
            in_list = False
        out.append(_escape_line(line))
        previous_blank = False
        index += 1

    markdown = "\n".join(out).strip("\n")
    return re.sub(r"\n{3,}", "\n\n", markdown)


# --- annotations, signatures and links --------------------------------------


def clean_annotation(text: str) -> str:
    """Show the names of the compiled modules (`pkg.pkg_py_mesh.X`) as `pkg.X`."""
    return _COMPILED_MODULE_RE.sub(r"\1.", text)


def link_placeholder(target: str, text: str) -> str:
    """A link to the symbol whose path is target, resolved by resolve_links."""
    return f"{_LINK_START}{target}{_LINK_MIDDLE}{text}{_LINK_END}"


# A paragraph of the types a signature uses: link placeholders after this mark, which
# resolve_links turns into "Types: <links>", or drops when none is a class with a page
_TYPES_MARK = "\ue003"
_TYPES_RE = re.compile(f"\n\n{_TYPES_MARK}([^\n]*)")


def types_paragraph(types: Iterable[tuple[str, str]]) -> str:
    """The types a signature uses, (target, text) each, for the paragraph under the
    signature: resolve_links keeps those that name a class with a page (its type_link),
    each once, the class of the page itself left out. Empty without types."""
    placeholders = dict.fromkeys(link_placeholder(target, text) for target, text in types)
    return _TYPES_MARK + "".join(placeholders) if placeholders else ""


def annotation_types(annotations: Iterable[object]) -> list[tuple[str, str]]:
    """The names annotations use, as (canonical path, name) for types_paragraph: the
    builtins (list, int) and the names of other libraries resolve to no documented class
    and drop out there."""
    found = []
    for annotation in annotations:
        if annotation is None or isinstance(annotation, str):
            continue
        for node in annotation.iterate(flat=True):
            if isinstance(node, griffe.ExprName):
                try:
                    found.append((node.canonical_path, node.name))
                except Exception:  # noqa: BLE001 - an unresolvable name is no link
                    continue
    return found


def _function_annotations(function: griffe.Function, *, is_method: bool) -> list[object]:
    """The annotations of the parameters (self and cls left out) and of the return of a
    function."""
    parameters = [
        parameter
        for position, parameter in enumerate(function.parameters)
        if not (is_method and position == 0 and parameter.name in ("self", "cls"))
    ]
    return [*(parameter.annotation for parameter in parameters), function.returns]


def resolve_links(
    markdown: str,
    links: dict[str, str],
    canonicalize: Callable[[str], str] | None = None,
    *,
    type_link: Callable[[str], str | None] | None = None,
    page_link: str = "",
) -> str:
    """Replace the link placeholders by Markdown links, or code when there is no target.

    links maps symbol paths to page links; canonicalize maps a path to the path the links
    are keyed by (e.g. through griffe aliases). The types paragraphs (types_paragraph)
    link the types type_link resolves (default: as the other links), page_link, the page
    itself, left out.
    """

    def lookup(target: str) -> str | None:
        link = links.get(target)
        if link is None and canonicalize is not None:
            link = links.get(canonicalize(target))
        return link

    def replace(match: re.Match) -> str:
        link = lookup(match.group(1))
        text = match.group(2)
        return f"[`{text}`]({link})" if link else f"`{text}`"

    def replace_types(match: re.Match) -> str:
        found: dict[str, str] = {}
        for placeholder in _LINK_RE.finditer(match.group(1)):
            link = (type_link or lookup)(placeholder.group(1))
            if link and link != page_link and link not in found:
                found[link] = placeholder.group(2)
        if not found:
            return ""
        return "\n\nTypes: " + ", ".join(f"[{code_span(text)}]({link})" for link, text in found.items())

    return _LINK_RE.sub(replace, _TYPES_RE.sub(replace_types, markdown))


def _expression_target(expression: object) -> str | None:
    if isinstance(expression, griffe.ExprCall):
        expression = expression.function
    if isinstance(expression, (griffe.ExprName, griffe.ExprAttribute)):
        try:
            return expression.canonical_path
        except Exception:  # noqa: BLE001 - an unresolvable name stays plain code
            return None
    return None


def _base_name(expression: object) -> str:
    return str(expression).split("[")[0].rsplit(".", 1)[-1]


def _member(expression: object, obj: griffe.Object) -> object | None:
    """The griffe object a name or a call names, or None when it is unknown."""
    target = _expression_target(expression)
    if target is None:
        return None
    try:
        found = obj.modules_collection.get_member(target)
        return found.final_target if found.is_alias else found
    except Exception:  # noqa: BLE001 - unknown target: no type shown
        return None


def held_class(attribute: griffe.Attribute) -> tuple[str, str] | None:
    """The class of the object an attribute is set to, (path, text), or None: the class
    it calls (`DataResource(client)`), or the class that the function it calls returns
    (`_attribute(self, "vertex")`, annotated `-> AttributeStyle`)."""
    value = attribute.value
    if not isinstance(value, griffe.ExprCall):
        return None
    found = _member(value, attribute)
    if isinstance(found, griffe.Class):
        return found.path, clean_annotation(str(value.function))
    if isinstance(found, griffe.Function) and found.returns is not None:
        returned = _member(found.returns, found)
        if isinstance(returned, griffe.Class):
            return returned.path, clean_annotation(str(found.returns))
    return None


def _type_reference(expression: object) -> str:
    """A type, linked to its page when it is a plain name."""
    target = _expression_target(expression)
    text = clean_annotation(str(expression))
    return link_placeholder(target, text) if target else f"`{text}`"


def _parameter_text(parameter: griffe.Parameter) -> str:
    kind = parameter.kind
    name = parameter.name
    if kind is griffe.ParameterKind.var_positional:
        name = f"*{name}"
    elif kind is griffe.ParameterKind.var_keyword:
        name = f"**{name}"
    if parameter.annotation is not None:
        name += f": {clean_annotation(str(parameter.annotation))}"
        if parameter.default is not None:
            name += f" = {parameter.default}"
    elif parameter.default is not None:
        name += f"={parameter.default}"
    return name


def format_signature(function: griffe.Function, name: str, *, is_method: bool) -> str:
    """The decorators and `def` line of a function, self/cls left out, wrapped if long."""
    parameters = list(function.parameters)
    if (
        is_method
        and parameters
        and parameters[0].name in ("self", "cls")
        and "staticmethod" not in function.labels
    ):
        parameters = parameters[1:]
    texts: list[str] = []
    keyword_marker = any(p.kind is griffe.ParameterKind.var_positional for p in parameters)
    for position, parameter in enumerate(parameters):
        if parameter.kind is griffe.ParameterKind.keyword_only and not keyword_marker:
            texts.append("*")
            keyword_marker = True
        texts.append(_parameter_text(parameter))
        following = parameters[position + 1] if position + 1 < len(parameters) else None
        if parameter.kind is griffe.ParameterKind.positional_only and (
            following is None or following.kind is not griffe.ParameterKind.positional_only
        ):
            texts.append("/")
    returns = f" -> {clean_annotation(str(function.returns))}" if function.returns else ""
    prefix = "async def" if "async" in function.labels else "def"
    signature = f"{prefix} {name}({', '.join(texts)}){returns}"
    if len(signature) > 88 and texts:
        body = "".join(f"    {text},\n" for text in texts)
        signature = f"{prefix} {name}(\n{body}){returns}"
    decorators = [
        f"@{label}" for label in ("staticmethod", "classmethod", "property") if label in function.labels
    ]
    return "\n".join([*decorators, signature])


def _docstring(obj: object, heading_level: int | None = None) -> str:
    docstring = getattr(obj, "docstring", None)
    if docstring is None or not docstring.value.strip():
        return ""
    return docstring_to_markdown(docstring.value, heading_level)


def _entry(qualname: str, canonical: str, name: str, kind: str) -> dict[str, str]:
    return {"qualname": qualname, "canonical": canonical, "name": name, "kind": kind}


# --- symbols ----------------------------------------------------------------


def render_function(
    name: str,
    functions: list[griffe.Function],
    qualname: str,
    entries: list[dict],
    level: int,
    *,
    kind: str = "function",
    extra_docstring: str = "",
    types: bool = True,
) -> str:
    """A function, its overloads listed together under one heading, with the Types line
    of its signatures unless types is false."""
    is_method = kind in ("method", "property")
    parts = [heading(level, name, anchor_id(qualname))]
    docstrings = [_docstring(function) for function in functions]
    signatures = [format_signature(function, name, is_method=is_method) for function in functions]
    types = types and types_paragraph(
        found
        for function in functions
        for found in annotation_types(_function_annotations(function, is_method=is_method))
    )
    if len(set(docstrings)) == 1:
        parts.append(_fence("\n".join(signatures), "python"))
        if types:
            parts.append(types)
        if docstrings[0]:
            parts.append(docstrings[0])
    else:
        for index, (signature, docstring) in enumerate(zip(signatures, docstrings, strict=True)):
            parts.append(_fence(signature, "python"))
            if types and index == 0:
                parts.append(types)
            if docstring:
                parts.append(docstring)
    if extra_docstring:
        parts.append(extra_docstring)
    entries.append(_entry(qualname, functions[0].path, name, kind))
    return "\n\n".join(parts)


def render_attribute(
    attribute: griffe.Attribute, qualname: str, entries: list[dict], level: int, *, kind: str, types: bool = True
) -> str:
    """An attribute: its type, linked when it names a documented class, and its value."""
    name = attribute.name
    parts = [heading(level, name, anchor_id(qualname))]
    declaration = name
    if attribute.annotation is not None:
        declaration += f": {clean_annotation(str(attribute.annotation))}"
    if attribute.value is not None and "property" not in attribute.labels:
        declaration += f" = {clean_annotation(str(attribute.value))}"
    parts.append(_fence(declaration, "python"))
    types = types and types_paragraph(annotation_types([attribute.annotation]))
    if types:
        parts.append(types)
    if "property" in attribute.labels:
        parts.append("Writable property." if "writable" in attribute.labels else "Read-only property.")
    held = held_class(attribute) if attribute.annotation is None else None
    if held:
        # An instance attribute set to a new object, e.g. `self.data = DataResource(client)`
        parts.append(f"Type: {link_placeholder(*held)}")
    docstring = _docstring(attribute)
    if docstring:
        parts.append(docstring)
    entry = _entry(qualname, attribute.path, name, kind)
    if held:
        entry["type"] = held[0]
    entries.append(entry)
    return "\n\n".join(parts)


def is_documented(name: str) -> bool:
    """Public names and the special methods of DOCUMENTED_DUNDERS."""
    return not name.startswith("_") or name in DOCUMENTED_DUNDERS


def is_enum(cls: griffe.Class) -> bool:
    """Whether a class is an enumeration (an Enum or Flag subclass)."""
    return any(re.search(r"(Enum|Flag)\b", str(base)) for base in cls.bases)


def _mixin_bases(cls: griffe.Class) -> Iterable[griffe.Class]:
    """Bases with a private name (mixins), whose members the class shows as its own."""
    try:
        bases = cls.resolved_bases
    except Exception:  # noqa: BLE001 - unresolvable bases have nothing to show
        return []
    found = []
    for base in bases:
        if base.name.startswith("_"):
            found.append(base)
            found.extend(_mixin_bases(base))
    return found


def class_members(cls: griffe.Class) -> dict[str, tuple[object | None, list[griffe.Function]]]:
    """Name -> (member, overloads) for the class and its private bases, own first."""
    members: dict[str, tuple[object | None, list[griffe.Function]]] = {}
    for owner in [cls, *_mixin_bases(cls)]:
        names = list(owner.members) + [n for n, o in owner.overloads.items() if o]
        for name in names:
            if name in members or not is_documented(name):
                continue
            member = owner.members.get(name)
            if member is not None and member.is_alias:
                try:
                    member = member.final_target
                except Exception:  # noqa: BLE001 - an unresolvable alias is left out
                    continue
            overloads = list(owner.overloads.get(name) or [])
            if not overloads and isinstance(member, griffe.Function) and member.overloads:
                overloads = list(member.overloads)
            members[name] = (member, overloads)
    return members


# The sections of the members of a class on its page, by _member_order rank
MEMBER_GROUPS = ("Constructor", "Attributes", "Methods", "Special methods", "Nested classes")


def _member_order(item: tuple[str, tuple[object | None, list]]) -> tuple[int, str]:
    name, (member, _) = item
    if name == "__init__":
        rank = 0
    elif isinstance(member, griffe.Attribute) or (
        isinstance(member, griffe.Function) and "property" in member.labels
    ):
        rank = 1
    elif isinstance(member, griffe.Class):
        rank = 4
    elif name.startswith("__"):
        rank = 3
    else:
        rank = 2
    return rank, name.lower()


def summary(cls: griffe.Class, limit: int = 160) -> str:
    """The first sentence or paragraph of the docstring of a class, as one line of plain
    text: its summary in an index."""
    return plain_text(_docstring(cls), limit)


def member_kind(member: object | None, overloads: list[griffe.Function]) -> str | None:
    """What a member of a class is: method, static method, class method, property or
    attribute; None for a nested class or nothing documentable."""
    if isinstance(member, griffe.Attribute):
        return "property" if "property" in member.labels else "attribute"
    function = overloads[0] if overloads else member
    if not isinstance(function, griffe.Function):
        return None
    for label, kind in (("property", "property"), ("staticmethod", "static method"), ("classmethod", "class method")):
        if label in function.labels:
            return kind
    return "method"


def member_summary(member: object | None, overloads: list[griffe.Function], limit: int = 160) -> str:
    """The first paragraph of the docstring of a member (of its first documented
    overload), as one line of plain text."""
    for candidate in [member, *overloads]:
        text = plain_text(_docstring(candidate), limit) if candidate is not None else ""
        if text:
            return text
    return ""


def table_cell(text: str, *, markdown: bool = False) -> str:
    """Text for a cell of a Markdown table: on one line, its pipes escaped. Plain text is
    escaped for VitePress first (escape_text); Markdown (markdown=True) is kept."""
    if not markdown:
        text = escape_text(text)
    return text.replace("\n", " ").replace("|", "\\|")


def code_span(text: str) -> str:
    """Inline code of any text, with enough backticks, escaped by escape_text."""
    ticks = "`" * (max((len(run) for run in re.findall(r"`+", text)), default=0) + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return escape_text(f"{ticks}{pad}{text}{pad}{ticks}")


# --- inherited members ------------------------------------------------------

INHERITED_ANCHOR = "inherited-members"


def inherited_section(intro: str, groups: list[tuple[str, str, list[tuple[str, str, str, str]]]]) -> str:
    """The Inherited members section of a class page, the same in C++ and Python:

        ## Inherited members {#inherited-members}
        <intro>
        ### From [`Base`](<base page>) {#inherited-Base}
        | Member | Kind | Description |

    groups: (base, link of its page, rows), nearest base first; rows: (member name, link
    to its anchor on the page of the base or "", kind, description in Markdown). Empty
    without groups."""
    if not groups:
        return ""
    parts = [heading(2, "Inherited members", INHERITED_ANCHOR), intro]
    used: set[str] = set()
    for base, link, rows in groups:
        slug = re.sub(r"[^A-Za-z0-9_]+", "-", base).strip("-")
        anchor, count = f"inherited-{slug}", 1
        while anchor in used:
            count += 1
            anchor = f"inherited-{slug}-{count}"
        used.add(anchor)
        parts.append(heading(3, f"From [{code_span(base)}]({link})", anchor))
        table = ["| Member | Kind | Description |", "| --- | --- | --- |"]
        for name, member_link, kind, description in rows:
            cell = f"[{code_span(name)}]({member_link})" if member_link else code_span(name)
            table.append(
                f"| {table_cell(cell, markdown=True)} | {kind} | {table_cell(description, markdown=True)} |"
            )
        parts.append("\n".join(table))
    return "\n\n".join(parts)


def _class_heading_parts(cls: griffe.Class, level: int, anchor: str) -> list[str]:
    """The heading and the declaration of a class."""
    bases = [base for base in cls.bases if str(base) not in ("object", "")]
    declaration = f"class {cls.name}"
    if bases:
        declaration += f"({', '.join(clean_annotation(str(base)) for base in bases)})"
    return [heading(level, cls.name, anchor), _fence(declaration, "python")]


def _class_description_parts(cls: griffe.Class) -> list[str]:
    """The bases of a class, linked, then its docstring."""
    parts = []
    bases = [base for base in cls.bases if str(base) not in ("object", "")]
    # Private mixins are left out: their members are shown as the class's own
    public_bases = [base for base in bases if not _base_name(base).startswith("_")]
    if public_bases:
        parts.append("Bases: " + ", ".join(_type_reference(base) for base in public_bases))
    docstring = _docstring(cls)
    if docstring:
        parts.append(docstring)
    return parts


def _class_member_parts(
    cls: griffe.Class, qualname: str, entries: list[dict], level: int, *, types: bool = True
) -> tuple[list[str], list[tuple[int, str]]]:
    """The enumeration values of a class (a `Members:` line), then its members, each with
    its _member_order rank, rendered at level; types: with their Types lines."""
    parts = []
    members = class_members(cls)
    if is_enum(cls):
        values = [
            name
            for name, (member, _) in members.items()
            if isinstance(member, griffe.Attribute) and not name.startswith("_")
        ]
        if values:
            parts.append("Members: " + ", ".join(f"`{value}`" for value in values))
        members = {n: m for n, m in members.items() if n not in values}

    ranked = []
    for item in sorted(members.items(), key=_member_order):
        name, (member, overloads) = item
        rank = _member_order(item)[0]
        member_qualname = f"{qualname}.{name}"
        if isinstance(member, griffe.Class):
            ranked.append((rank, render_class(member, member_qualname, entries, level, types=types)))
        elif isinstance(member, griffe.Attribute):
            kind = "property" if "property" in member.labels else "attribute"
            ranked.append(
                (rank, render_attribute(member, member_qualname, entries, level, kind=kind, types=types))
            )
        elif overloads or isinstance(member, griffe.Function):
            functions = overloads or [member]
            extra = _docstring(member) if overloads and member is not None else ""
            kind = "property" if "property" in functions[0].labels else "method"
            ranked.append(
                (
                    rank,
                    render_function(
                        name,
                        functions,
                        member_qualname,
                        entries,
                        level,
                        kind=kind,
                        extra_docstring=extra,
                        types=types,
                    ),
                )
            )
    return parts, ranked


def render_class(
    cls: griffe.Class, qualname: str, entries: list[dict], level: int = 3, *, types: bool = True
) -> str:
    """A class within a page (an enumeration, a nested class): declaration, bases,
    docstring, then its members, one heading each, a level below; types: with their
    Types lines."""
    parts = _class_heading_parts(cls, level, anchor_id(qualname))
    parts += _class_description_parts(cls)
    entries.append(_entry(qualname, cls.path, cls.name, "class"))
    values, ranked = _class_member_parts(cls, qualname, entries, level + 1, types=types)
    parts += values + [markdown for _, markdown in ranked]
    return "\n\n".join(parts)


def render_class_page(cls: griffe.Class, qualname: str, entries: list[dict], facts: list[str]) -> str:
    """The body of the page of a class: its title (with the anchor of the class),
    declaration, facts (module, version...), bases and docstring, then its members by
    section (MEMBER_GROUPS), one heading each."""
    parts = _class_heading_parts(cls, 1, anchor_id(qualname))
    parts += facts
    parts += _class_description_parts(cls)
    entries.append(_entry(qualname, cls.path, cls.name, "class"))
    values, ranked = _class_member_parts(cls, qualname, entries, 3)
    parts += values
    for rank, title in enumerate(MEMBER_GROUPS):
        in_group = [markdown for member_rank, markdown in ranked if member_rank == rank]
        if in_group:
            parts.append(f"## {title}")
            parts += in_group
    return "\n\n".join(parts)
