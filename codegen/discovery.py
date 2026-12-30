from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

from graphql import parse, print_ast
from graphql.language import (
    FieldNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    InlineFragmentNode,
    OperationDefinitionNode,
    SelectionSetNode,
)

from cpp_utils import cpp_type_name
from models import CodegenError, DiscoveredSpecialDocument

PLACEHOLDER_RE = re.compile(r"__replace_custom\w*__")
_MARKER_FIELD = "__anilex_placeholder_marker__"
_RESERVED_OP_NAMES = {"Variables", "Variable", "Data", "Response", "Builder"}


def discover_normal_documents(
    operations_dir: Path,
    excluded_directories: Iterable[str] = ("old_queries", "special"),
) -> tuple[list[tuple[OperationDefinitionNode, Path]], dict[str, FragmentDefinitionNode]]:
    """Scan normal GraphQL operation files and deduplicate shared fragments."""
    if not operations_dir.exists():
        raise CodegenError(f"Operations directory does not exist: {operations_dir}")

    excluded = set(excluded_directories)
    operations: list[tuple[OperationDefinitionNode, Path]] = []
    fragments: dict[str, FragmentDefinitionNode] = {}
    fragment_sources: dict[str, Path] = {}
    operation_names: dict[str, Path] = {}
    operation_cpp_names: dict[str, Path] = {}
    errors: list[str] = []

    for path in sorted(operations_dir.rglob("*.graphql")):
        relative = path.relative_to(operations_dir)
        if any(part in excluded for part in relative.parts[:-1]):
            continue

        try:
            document = parse(path.read_text(encoding="utf-8"))
        except Exception as error:
            errors.append(f"{path}: {error}")
            continue

        for definition in document.definitions:
            if isinstance(definition, OperationDefinitionNode):
                if definition.name is None:
                    errors.append(f"{path}: anonymous operation is not supported")
                    continue
                name = definition.name.value
                if name in operation_names:
                    errors.append(
                        f"{path}: duplicate operation name '{name}' "
                        f"(already defined in {operation_names[name]})"
                    )
                    continue
                cpp_name = cpp_type_name(name)
                if cpp_name in _RESERVED_OP_NAMES:
                    errors.append(
                        f"{path}: operation name '{name}' collides with reserved type '{cpp_name}'"
                    )
                    continue
                if cpp_name in operation_cpp_names:
                    errors.append(
                        f"{path}: operation '{name}' maps to C++ type '{cpp_name}', "
                        f"already used by {operation_cpp_names[cpp_name]}"
                    )
                    continue
                operation_names[name] = path
                operation_cpp_names[cpp_name] = path
                operations.append((definition, path))

            elif isinstance(definition, FragmentDefinitionNode):
                frag_name = definition.name.value
                existing = fragments.get(frag_name)
                if existing is not None:
                    if print_ast(existing) != print_ast(definition):
                        errors.append(
                            f"{path}: fragment '{frag_name}' conflicts with definition in "
                            f"{fragment_sources[frag_name]}"
                        )
                    continue
                fragments[frag_name] = definition
                fragment_sources[frag_name] = path

    if errors:
        raise CodegenError("\n".join(errors))
    if not operations:
        raise CodegenError(f"No GraphQL operations found in {operations_dir}")

    return operations, fragments


def _selection_set_has_sibling_fields(selection_set: SelectionSetNode) -> bool | None:
    """Locate the placeholder marker in the AST and check if sibling selections exist."""
    for sel in selection_set.selections:
        if isinstance(sel, FieldNode) and sel.name.value == _MARKER_FIELD:
            return len(selection_set.selections) > 1
    for sel in selection_set.selections:
        if isinstance(sel, (FieldNode, InlineFragmentNode)) and sel.selection_set is not None:
            found = _selection_set_has_sibling_fields(sel.selection_set)
            if found is not None:
                return found
    return None


def discover_special_documents(special_dir: Path) -> list[DiscoveredSpecialDocument]:
    """Scan special GraphQL template files containing __replace_custom*__ placeholders."""
    if not special_dir.exists():
        return []

    discovered: list[DiscoveredSpecialDocument] = []
    seen_names: dict[str, Path] = {}
    seen_cpp_names: dict[str, Path] = {}
    errors: list[str] = []

    for path in sorted(special_dir.rglob("*.graphql")):
        if path.name == "schema.graphql":
            continue

        raw_text = path.read_text(encoding="utf-8").replace("\r\n", "\n").strip()
        placeholders = list(dict.fromkeys(PLACEHOLDER_RE.findall(raw_text)))
        if not placeholders:
            errors.append(f"{path}: no __replace_custom*__ placeholder found in special query")
            continue
        if len(placeholders) > 1:
            errors.append(
                f"{path}: multiple distinct placeholders found ({', '.join(placeholders)}); "
                "expected exactly one placeholder token per special operation"
            )
            continue

        placeholder = placeholders[0]

        # Parse once with a unique marker field to inspect sibling selections in the AST.
        marker_text = raw_text.replace(placeholder, _MARKER_FIELD)
        validation_text = raw_text.replace(placeholder, "__typename")

        try:
            marker_doc = parse(marker_text)
            validation_doc = parse(validation_text)
        except Exception as error:
            errors.append(f"{path}: failed to parse special GraphQL document: {error}")
            continue

        val_ops = [
            defn for defn in validation_doc.definitions if isinstance(defn, OperationDefinitionNode)
        ]
        marker_ops = [
            defn for defn in marker_doc.definitions if isinstance(defn, OperationDefinitionNode)
        ]
        if len(val_ops) != 1 or val_ops[0].name is None:
            errors.append(f"{path}: special document must contain exactly one named operation")
            continue

        op = val_ops[0]
        name = op.name.value
        cpp_name = cpp_type_name(name)
        if name in seen_names:
            errors.append(
                f"{path}: duplicate special operation '{name}' (already in {seen_names[name]})"
            )
            continue
        if cpp_name in _RESERVED_OP_NAMES or cpp_name in seen_cpp_names:
            errors.append(f"{path}: special operation '{name}' collides on C++ type '{cpp_name}'")
            continue

        seen_names[name] = path
        seen_cpp_names[cpp_name] = path

        has_siblings = _selection_set_has_sibling_fields(marker_ops[0].selection_set)
        if has_siblings is None:
            has_siblings = True

        local_fragments = {
            defn.name.value: defn
            for defn in validation_doc.definitions
            if isinstance(defn, FragmentDefinitionNode)
        }

        discovered.append(
            DiscoveredSpecialDocument(
                operation=op,
                source_path=path,
                template_query=raw_text,
                placeholder=placeholder,
                has_sibling_fields=has_siblings,
                local_fragments=local_fragments,
            )
        )

    if errors:
        raise CodegenError("\n".join(errors))

    return discovered
