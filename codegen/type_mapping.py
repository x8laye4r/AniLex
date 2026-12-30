from __future__ import annotations

from typing import Callable

from graphql import (
    GraphQLNamedType,
    GraphQLType,
    get_named_type,
    is_enum_type,
    is_input_object_type,
    is_list_type,
    is_non_null_type,
    is_scalar_type,
)

from cpp_utils import (
    cpp_enum_value,
    cpp_identifier,
    cpp_member_name,
    cpp_qstring_literal,
)
from models import CodegenError, SelectionPlan, TypePlan

# GraphQL scalar -> (C++ type, parse expression template, is_json)
SCALAR_INFO: dict[str, tuple[str, str, bool]] = {
    "Int": ("int", "{value}.toInt()", False),
    "Float": ("double", "{value}.toDouble()", False),
    "String": ("QString", "{value}.toString()", False),
    "Boolean": ("bool", "{value}.toBool()", False),
    "ID": ("QString", "graphql::idFromJson({value})", False),
    "CountryCode": ("QString", "{value}.toString()", False),
    "FuzzyDateInt": ("int", "{value}.toInt()", False),
    "Json": ("QJsonValue", "{value}", True),
}


def scalar_info(named: GraphQLNamedType) -> tuple[str, str, bool]:
    if is_scalar_type(named):
        return SCALAR_INFO.get(named.name, ("QJsonValue", "{value}", True))
    raise CodegenError(f"{named.name} is not a GraphQL scalar type")


def enum_cpp_type(named: GraphQLNamedType) -> str:
    return f"graphql::enums::{cpp_identifier(named.name)}"


def input_object_cpp_type(named: GraphQLNamedType) -> str:
    return f"graphql::inputs::{cpp_identifier(named.name)}"


def build_required_type_plan(
    graphql_type: GraphQLType,
    child: SelectionPlan | None,
    selection_type_resolver: Callable[[SelectionPlan], str] | None = None,
) -> TypePlan:
    """Build a non-optional TypePlan for the unwrapped inner GraphQL type."""
    if is_non_null_type(graphql_type):
        graphql_type = graphql_type.of_type

    if is_list_type(graphql_type):
        element_plan = build_type_plan(
            graphql_type.of_type,
            child,
            conditional=False,
            selection_type_resolver=selection_type_resolver,
        )
        list_cpp = f"QList<{element_plan.cpp_type}>"
        return TypePlan(
            graphql_type=graphql_type,
            cpp_type=list_cpp,
            required_cpp_type=list_cpp,
            optional=False,
            is_json=False,
            named=get_named_type(graphql_type),
            element=element_plan,
            child=child,
        )

    named = get_named_type(graphql_type)
    if is_scalar_type(named):
        cpp_type, _, is_json = scalar_info(named)
        return TypePlan(
            graphql_type=graphql_type,
            cpp_type=cpp_type,
            required_cpp_type=cpp_type,
            optional=False,
            is_json=is_json,
            named=named,
        )

    if is_enum_type(named):
        cpp_type = enum_cpp_type(named)
        return TypePlan(
            graphql_type=graphql_type,
            cpp_type=cpp_type,
            required_cpp_type=cpp_type,
            optional=False,
            is_json=False,
            named=named,
        )

    if is_input_object_type(named):
        cpp_type = input_object_cpp_type(named)
        return TypePlan(
            graphql_type=graphql_type,
            cpp_type=cpp_type,
            required_cpp_type=cpp_type,
            optional=False,
            is_json=False,
            named=named,
        )

    if child is None or selection_type_resolver is None:
        raise CodegenError(f"Missing child selection plan for composite type '{named.name}'")

    cpp_type = selection_type_resolver(child)
    return TypePlan(
        graphql_type=graphql_type,
        cpp_type=cpp_type,
        required_cpp_type=cpp_type,
        optional=False,
        is_json=False,
        named=named,
        child=child,
    )


def build_type_plan(
    graphql_type: GraphQLType,
    child: SelectionPlan | None = None,
    conditional: bool = False,
    selection_type_resolver: Callable[[SelectionPlan], str] | None = None,
) -> TypePlan:
    """Build a TypePlan including std::optional wrapping for nullable/conditional types."""
    is_non_null = is_non_null_type(graphql_type) and not conditional
    inner_type = graphql_type.of_type if is_non_null_type(graphql_type) else graphql_type
    base = build_required_type_plan(inner_type, child, selection_type_resolver)

    if is_non_null or base.is_json:
        return base

    return TypePlan(
        graphql_type=graphql_type,
        cpp_type=f"std::optional<{base.required_cpp_type}>",
        required_cpp_type=base.required_cpp_type,
        optional=True,
        is_json=False,
        named=base.named,
        element=base.element,
        child=base.child,
    )


def build_input_type_plan(graphql_type: GraphQLType) -> TypePlan:
    """Build a TypePlan for an input field or operation variable."""
    return build_type_plan(graphql_type, child=None, conditional=False)


def python_value_to_cpp(value: object, graphql_type: GraphQLType) -> str:
    """Convert a Python value produced by graphql.value_from_ast into a C++ expression."""
    unwrapped = graphql_type.of_type if is_non_null_type(graphql_type) else graphql_type

    if value is None:
        named = get_named_type(unwrapped)
        if is_scalar_type(named) and scalar_info(named)[2]:
            return "QJsonValue(QJsonValue::Null)"
        return "std::nullopt"

    if isinstance(value, bool):
        return "true" if value else "false"

    if isinstance(value, int):
        return str(value)

    if isinstance(value, float):
        raw = repr(value)
        return raw if any(ch in raw for ch in ".eE") else raw + ".0"

    if isinstance(value, str):
        named = get_named_type(unwrapped)
        if is_enum_type(named):
            return f"{enum_cpp_type(named)}::{cpp_enum_value(value)}"
        return cpp_qstring_literal(value)

    if isinstance(value, (list, tuple)):
        if is_list_type(unwrapped):
            elem_type = unwrapped.of_type
            elem_plan = build_input_type_plan(elem_type)
            items = ", ".join(python_value_to_cpp(item, elem_type) for item in value)
            return f"QList<{elem_plan.cpp_type}>{{{items}}}"
        return "{}"

    if isinstance(value, dict):
        named = get_named_type(unwrapped)
        if is_input_object_type(named):
            return_type = build_input_type_plan(graphql_type)
            value_type = build_required_type_plan(named, None)
            body = [
                f"([]() -> {return_type.cpp_type} {{",
                f"    {value_type.cpp_type} obj;",
            ]
            for key, item in value.items():
                input_field = named.fields.get(key)
                if input_field is None:
                    continue
                member = cpp_member_name(key)
                expr = python_value_to_cpp(item, input_field.type)
                if expr == "std::nullopt":
                    continue
                body.append(f"    obj.{member} = {expr};")
            body.append("    return obj;")
            body.append("})()")
            return "\n".join(body)
        return "{}"

    return "{}"
