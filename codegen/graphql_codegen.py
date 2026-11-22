from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Iterable, Sequence

from graphql import (
    GraphQLField,
    GraphQLInputObjectType,
    GraphQLInterfaceType,
    GraphQLNamedType,
    GraphQLObjectType,
    GraphQLOutputType,
    GraphQLSchema,
    GraphQLType,
    GraphQLUnionType,
    Undefined,
    get_named_type,
    is_abstract_type,
    is_enum_type,
    is_input_object_type,
    is_interface_type,
    is_list_type,
    is_non_null_type,
    is_object_type,
    is_scalar_type,
    parse,
    print_ast,
    type_from_ast,
    validate,
)
from graphql.language import (
    BooleanValueNode,
    DocumentNode,
    EnumValueNode,
    FieldNode,
    FloatValueNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    InlineFragmentNode,
    IntValueNode,
    ListValueNode,
    NameNode,
    NullValueNode,
    ObjectValueNode,
    OperationDefinitionNode,
    SelectionSetNode,
    StringValueNode,
    VariableDefinitionNode,
)


# ---------------------------------------------------------------------------
# Errors / result
# ---------------------------------------------------------------------------


class CodegenError(Exception):
    pass


@dataclass
class GenerationResult:
    files: list[Path] = field(default_factory=list)
    operation_count: int = 0
    fragment_count: int = 0
    warnings: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Naming helpers
# ---------------------------------------------------------------------------


CPP_KEYWORDS = {
    "alignas", "alignof", "and", "and_eq", "asm", "auto", "bitand", "bitor",
    "bool", "break", "case", "catch", "char", "char8_t", "char16_t", "char32_t",
    "class", "compl", "concept", "const", "consteval", "constexpr", "constinit",
    "const_cast", "continue", "co_await", "co_return", "co_yield", "decltype",
    "default", "delete", "do", "double", "dynamic_cast", "else", "enum",
    "explicit", "export", "extern", "false", "float", "for", "friend", "goto",
    "if", "inline", "int", "long", "mutable", "namespace", "new", "noexcept",
    "not", "not_eq", "nullptr", "operator", "or", "or_eq", "private", "protected",
    "public", "register", "reinterpret_cast", "requires", "return", "short",
    "signed", "sizeof", "static", "static_assert", "static_cast", "struct",
    "switch", "template", "this", "thread_local", "throw", "true", "try",
    "typedef", "typeid", "typename", "union", "unsigned", "using", "virtual",
    "void", "volatile", "wchar_t", "while", "xor", "xor_eq",
}


def cpp_identifier(name: str) -> str:
    """
    If name is empty it returns "value"
    If name is a CPP_KEYWORD it appends a _
    If name contains __ it replaces it with _
    If name starts with a digit it prepends a _
    :param name: name to correctly name for a cpp
    :return: str
    """
    if not name:
        return "value"
    if name in CPP_KEYWORDS:
        return name + "_"
    if "__" in name:
        name = re.sub(r"__+", "_", name)
    if name[0].isdigit():
        name = "_" + name
    return name


def cpp_member_name(name: str) -> str:
    """
    If name is empty it return "value"
    If name is uppercase it makes it lowercase
    Then it calls cpp_identifier to get a correct name for a cpp member
    :param name: name to correctly name for a cpp
    :return: str
    """
    if not name:
        return "value"
    if name[0].isupper():
        name = name[0].lower() + name[1:]
    return cpp_identifier(name)


def cpp_type_name(name: str) -> str:
    """
    If name is empty it returns "Value"
    If name starts with a lowercase letter it makes it uppercase
    Then it calls cpp_identifier to get a correct name for a cpp type
    :param name: name to correctly name for a cpp
    :return: str
    """
    if not name:
        return "Value"
    if name[0].islower():
        name = name[0].upper() + name[1:]
    return cpp_identifier(name)


def cpp_enum_value(value: str) -> str:
    """
    If value is in CPP_KEYWORDS it appends a _
    If value contains __ it replaces it with _
    :param value: name to correctly name for a cpp
    :return: str
    """
    if value in CPP_KEYWORDS:
        return value + "_"
    return value.replace("__", "_")


def cpp_string_literal(value: str) -> str:
    """
    Escapes special characters in a string literal for use in a C++ QStringLiteral.
    Example:
        QStringLiteral("Hello, \"World\"!")
    :param value: The string value to be converted to a QStringLiteral.
    :return: A QStringLiteral representation of the input string.
    """
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", "\\r")
        .replace("\n", "\\n")
        .replace("\t", "\\t")
    )
    return f'QStringLiteral("{escaped}")'


def raw_string_literal(value: str) -> str:
    """
    Creates a raw string literal with a unique delimiter.
    Example:
        R"gql(
            query {
                hero {
                    name
                }
            }
        )gql"

    :param value: The string value to be converted to a raw string literal.
    :return: A raw string literal representation of the input string.
    """
    delimiter = "gql"
    while f'){delimiter}"' in value:
        delimiter += "_"
    return f'R"{delimiter}({value}){delimiter}"'


class NameAllocator:
    """
    Allocates unique names for variables and types.
    Saves used names in a set to avoid conflicts.
    """
    def __init__(self, reserved: Iterable[str] = ()) -> None:
        self.used = set(reserved)

    def allocate(self, base: str) -> str:
        """
        Allocates a unique name based on the provided base name.
        If the base name is already in use, it appends a number to make it unique.
        :param base: The base name to allocate.
        :return: A unique name str.
        """
        name = base
        index = 2
        while name in self.used:
            suffix = str(index) if base.endswith("_") else f"_{index}"
            name = f"{base}{suffix}"
            index += 1
        self.used.add(name)
        return name


# ---------------------------------------------------------------------------
# Plan data
# ---------------------------------------------------------------------------


@dataclass
class TypePlan:
    graphql_type: GraphQLType
    cpp_type: str
    required_cpp_type: str
    optional: bool
    is_json: bool
    named: GraphQLNamedType
    element: TypePlan | None = None
    child: SelectionPlan | None = None

    def required(self) -> TypePlan:
        if not self.optional:
            return self
        return TypePlan(
            graphql_type=self.graphql_type,
            cpp_type=self.required_cpp_type,
            required_cpp_type=self.required_cpp_type,
            optional=False,
            is_json=self.is_json,
            named=self.named,
            element=self.element,
            child=self.child,
        )


@dataclass
class FragmentRef:
    name: str


@dataclass
class FieldPlan:
    response_key: str
    field_name: str
    field_type: GraphQLOutputType
    field_def: GraphQLField
    member_name: str = ""
    selections: list[SelectionSetNode] = field(default_factory=list)
    conditional: bool = False
    child: SelectionPlan | None = None
    type_plan: TypePlan | None = None


@dataclass
class ObjectPlan:
    cpp_name: str
    graphql_type: GraphQLObjectType
    fields: list[FieldPlan] = field(default_factory=list)
    inherited_fragments: list[str] = field(default_factory=list)
    explicit_typename: bool = False
    is_fragment: bool = False


@dataclass
class AlternativePlan:
    graphql_type: GraphQLObjectType
    cpp_name: str | None
    exact_fragment: str | None
    plan: ObjectPlan | None
    response_keys: list[str]


@dataclass
class AbstractPlan:
    cpp_name: str
    graphql_type: GraphQLInterfaceType | GraphQLUnionType
    alternatives: list[AlternativePlan] = field(default_factory=list)


SelectionPlan = ObjectPlan | AbstractPlan | FragmentRef


@dataclass
class CollectedFields:
    fields: dict[str, FieldPlan] = field(default_factory=OrderedDict)
    typename: bool = False
    fragments: list[str] = field(default_factory=list)


@dataclass
class ValueFieldPlan:
    graphql_name: str
    member_name: str
    type_plan: TypePlan
    default_expr: str | None = None
    description: str | None = None
    deprecation_reason: str | None = None


@dataclass
class FragmentPlan:
    name: str
    cpp_name: str
    condition_type: GraphQLInterfaceType | GraphQLObjectType | GraphQLUnionType
    definition: FragmentDefinitionNode
    plan: SelectionPlan


@dataclass
class OperationPlan:
    name: str
    cpp_name: str
    operation_type: str
    source_path: Path
    definition: OperationDefinitionNode
    data_plan: ObjectPlan
    data_cpp_name: str
    variables: list[ValueFieldPlan]
    document: str
    used_fragments: list[str]


# ---------------------------------------------------------------------------
# Type mapping
# ---------------------------------------------------------------------------

SCALAR_INFO: dict[str, tuple[str, str, bool]] = {
    # GraphQL scalar -> (C++ type, parse expression template, behaves like Json)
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
        if named.name in SCALAR_INFO:
            return SCALAR_INFO[named.name]
        return "QJsonValue", "{value}", True
    raise CodegenError(f"{named.name} is not a scalar")


def enum_cpp_type(named: GraphQLNamedType) -> str:
    return f"graphql::enums::{cpp_identifier(named.name)}"


def input_object_cpp_type(named: GraphQLNamedType) -> str:
    return f"graphql::inputs::{cpp_identifier(named.name)}"


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------


class Planner:
    def __init__(self, schema: GraphQLSchema, fragments: dict[str, FragmentDefinitionNode]) -> None:
        self.schema = schema
        self.fragments = fragments
        self.fragment_cpp_names: dict[str, str] = {}
        self.fragment_dependencies: dict[str, set[str]] = {}
        self.fragment_order: list[str] = []
        self.fragment_plans: dict[str, FragmentPlan] = {}
        self._possible_type_names: dict[str, set[str]] = {}

    # -- public planning -------------------------------------------------

    def plan_fragments(self) -> list[FragmentPlan]:
        self._build_fragment_dependencies()
        ordered = self._topological_fragment_order()
        self.fragment_order = ordered

        allocator = NameAllocator({"EnumTraits", "QObject", "QString", "std"})
        for name in ordered:
            self.fragment_cpp_names[name] = allocator.allocate(cpp_type_name(name))

        plans: list[FragmentPlan] = []
        for name in ordered:
            definition = self.fragments[name]
            condition_name = definition.type_condition.name.value # fragment UserBasic on User - type condition is User
            condition_type = self.schema.get_type(condition_name)
            if condition_type is None:
                raise CodegenError(
                    f"Fragment '{name}' references unknown type '{condition_name}'"
                )
            if is_object_type(condition_type):
                plan: SelectionPlan = self._build_object_plan(
                    condition_type, definition.selection_set, self.fragment_cpp_names[name]
                )
            elif is_abstract_type(condition_type):
                plan = self._build_abstract_plan(
                    condition_type, definition.selection_set, self.fragment_cpp_names[name]
                )
            else:
                raise CodegenError(
                    f"Fragment '{name}' is defined on non-composite type '{condition_name}'"
                )
            fragment_plan = FragmentPlan(
                name=name,
                cpp_name=self.fragment_cpp_names[name],
                condition_type=condition_type,  # type: ignore[arg-type]
                definition=definition,
                plan=plan,
            )
            self.fragment_plans[name] = fragment_plan
            plans.append(fragment_plan)
        return plans

    def plan_operation(self, operation: OperationDefinitionNode, source_path: Path) -> OperationPlan:
        if operation.name is None:
            raise CodegenError(f"{source_path}: anonymous operations are not supported")
        operation_name = operation.name.value

        operation_kind = getattr(operation.operation, "value", operation.operation)
        if operation_kind == "query":
            root_type = self.schema.query_type
        elif operation_kind == "mutation":
            root_type = self.schema.mutation_type
        elif operation_kind == "subscription":
            root_type = self.schema.subscription_type
        else:
            raise CodegenError(f"{source_path}: unsupported operation kind '{operation_kind}'")
        if root_type is None:
            raise CodegenError(
                f"{source_path}: schema does not define a {operation.operation} root type"
            )

        collected = self._collect_fields(root_type, operation.selection_set, root_type)
        operation_cpp_name = cpp_type_name(operation_name)
        data_cpp_name = "Data" if operation_cpp_name != "Data" else "ResponseData"
        data_plan = self._build_object_from_collected(
            root_type,
            collected,
            data_cpp_name,
            reserved_type_names={
                "Variables",
                data_cpp_name,
                "Response",
                operation_cpp_name,
            },
            reserved_member_names={"variables", "toJson", "requestBody"},
        )

        variables = self._plan_variables(operation.variable_definitions or ())
        used_fragments = [
            name for name in self.fragment_order if name in self._used_fragments(operation.selection_set)
        ]
        document = self._build_document(operation, root_type, used_fragments)

        return OperationPlan(
            name=operation_name,
            cpp_name=operation_cpp_name,
            operation_type=getattr(operation.operation, "value", operation.operation),
            source_path=source_path,
            definition=operation,
            data_plan=data_plan,
            data_cpp_name=data_cpp_name,
            variables=variables,
            document=document,
            used_fragments=used_fragments,
        )

    # -- fragment dependency helpers ------------------------------------

    def _build_fragment_dependencies(self) -> None:
        for name, definition in self.fragments.items():
            self.fragment_dependencies[name] = self._direct_fragment_spreads(definition.selection_set)

    def _direct_fragment_spreads(self, selection_set: SelectionSetNode) -> set[str]:
        result: set[str] = set()
        for selection in selection_set.selections:
            if isinstance(selection, FragmentSpreadNode):
                result.add(selection.name.value)
            elif isinstance(selection, InlineFragmentNode):
                result.update(self._direct_fragment_spreads(selection.selection_set))
            elif isinstance(selection, FieldNode) and selection.selection_set is not None:
                result.update(self._direct_fragment_spreads(selection.selection_set))
        return result

    def _transitive_fragment_closure(self, names: Iterable[str]) -> set[str]:
        result: set[str] = set()
        stack = list(names)
        while stack:
            name = stack.pop()
            if name in result:
                continue
            result.add(name)
            stack.extend(self.fragment_dependencies.get(name, ()))
        return result

    def _topological_fragment_order(self) -> list[str]:
        """
        Sorts your GraphQL fragments based on their dependencies.
        It uses a topological sort algorithm with DFS
        :return: list[str]
        """
        temporary: set[str] = set()
        permanent: set[str] = set()
        result: list[str] = []

        def visit(name: str) -> None:
            if name in permanent:
                return
            if name in temporary:
                raise CodegenError(f"Cyclic fragment dependency detected at '{name}'")
            if name not in self.fragments:
                raise CodegenError(f"Unknown fragment '{name}'")
            temporary.add(name)
            for dependency in sorted(self.fragment_dependencies.get(name, ())):
                visit(dependency)
            temporary.remove(name)
            permanent.add(name)
            result.append(name)

        for fragment_name in sorted(self.fragments):
            visit(fragment_name)
        return result

    def _used_fragments(self, selection_set: SelectionSetNode) -> set[str]:
        return self._transitive_fragment_closure(self._direct_fragment_spreads(selection_set))

    def _fragment_uses(self, names: Iterable[str]) -> list[str]:
        """Remove base fragments that are already brought in transitively by another base."""
        unique: list[str] = []
        for name in names:
            if name not in unique:
                unique.append(name)
        result: list[str] = []
        for name in unique:
            included_elsewhere = False
            for other in unique:
                if other == name:
                    continue
                if name in self._transitive_fragment_closure(self.fragment_dependencies.get(other, ())):
                    included_elsewhere = True
                    break
            if not included_elsewhere:
                result.append(name)
        return result

    # -- selection collection -------------------------------------------

    def _possible_type_names_for(self, abstract_type: GraphQLInterfaceType | GraphQLUnionType) -> set[str]:
        key = abstract_type.name
        if key not in self._possible_type_names:
            self._possible_type_names[key] = {
                possible.name for possible in self.schema.get_possible_types(abstract_type)
            }
        return self._possible_type_names[key]

    def _type_applies(self, condition_type: GraphQLType, concrete_type: GraphQLObjectType) -> bool:
        if is_object_type(condition_type):
            return condition_type.name == concrete_type.name
        if is_abstract_type(condition_type):
            return concrete_type.name in self._possible_type_names_for(condition_type)
        return False

    def _field_definition(self, parent_type: GraphQLType, field_name: str) -> GraphQLField | None:
        if is_object_type(parent_type) or is_interface_type(parent_type):
            return parent_type.fields.get(field_name)  # type: ignore[union-attr]
        return None

    @staticmethod
    def _has_condition_directive(node: object) -> bool:
        directives = getattr(node, "directives", ()) or ()
        return any(directive.name.value in ("skip", "include") for directive in directives)

    def _collect_fields(
        self,
        parent_type: GraphQLType,
        selection_set: SelectionSetNode,
        concrete_type: GraphQLObjectType,
        conditional: bool = False,
        fragment_stack: tuple[str, ...] = (),
    ) -> CollectedFields:
        result = CollectedFields()

        for selection in selection_set.selections:
            selection_conditional = conditional or self._has_condition_directive(selection)

            if isinstance(selection, FieldNode):
                name = selection.name.value
                if name == "__typename":
                    result.typename = True
                    continue

                field_def = self._field_definition(parent_type, name)
                if field_def is None:
                    raise CodegenError(
                        f"Unknown field '{name}' on GraphQL type '{parent_type.name}'"
                    )

                response_key = selection.alias.value if selection.alias is not None else name
                child_selection = (
                    SelectionSetNode(selections=tuple(selection.selection_set.selections))
                    if selection.selection_set is not None
                    else None
                )
                existing = result.fields.get(response_key)
                if existing is None:
                    result.fields[response_key] = FieldPlan(
                        response_key=response_key,
                        field_name=name,
                        field_type=field_def.type,
                        field_def=field_def,
                        selections=[child_selection] if child_selection is not None else [],
                        conditional=selection_conditional,
                    )
                else:
                    if child_selection is not None:
                        existing.selections.append(child_selection)
                    existing.conditional = existing.conditional or selection_conditional
                continue

            if isinstance(selection, InlineFragmentNode):
                if selection.type_condition is not None:
                    condition_type = self.schema.get_type(selection.type_condition.name.value)
                    if condition_type is None:
                        raise CodegenError(
                            f"Unknown inline fragment type '{selection.type_condition.name.value}'"
                        )
                else:
                    condition_type = parent_type
                if not self._type_applies(condition_type, concrete_type):
                    continue
                child_result = self._collect_fields(
                    condition_type,
                    selection.selection_set,
                    concrete_type,
                    selection_conditional,
                    fragment_stack,
                )
                self._merge_collected(result, child_result)
                continue

            if isinstance(selection, FragmentSpreadNode):
                fragment_name = selection.name.value
                if fragment_name in fragment_stack:
                    raise CodegenError(f"Cyclic fragment reference detected at '{fragment_name}'")
                fragment = self.fragments.get(fragment_name)
                if fragment is None:
                    raise CodegenError(f"Unknown fragment '{fragment_name}'")
                condition_type = self.schema.get_type(fragment.type_condition.name.value)
                if condition_type is None or not self._type_applies(condition_type, concrete_type):
                    continue

                if (
                    not selection_conditional
                    and is_object_type(condition_type)
                    and condition_type.name == concrete_type.name
                ):
                    result.fragments.append(fragment_name)

                child_result = self._collect_fields(
                    condition_type,
                    fragment.selection_set,
                    concrete_type,
                    selection_conditional,
                    fragment_stack + (fragment_name,),
                )
                self._merge_collected(result, child_result)

        return result

    def _merge_collected(self, target: CollectedFields, source: CollectedFields) -> None:
        for key, field_plan in source.fields.items():
            existing = target.fields.get(key)
            if existing is None:
                target.fields[key] = field_plan
            else:
                existing.selections.extend(field_plan.selections)
                existing.conditional = existing.conditional or field_plan.conditional
        target.typename = target.typename or source.typename
        target.fragments.extend(source.fragments)

    @staticmethod
    def _selection_set_from(field: FieldPlan) -> SelectionSetNode | None:
        if not field.selections:
            return None
        selections = []
        for selection_set in field.selections:
            selections.extend(selection_set.selections)
        return SelectionSetNode(selections=tuple(selections))

    # -- planning --------------------------------------------------------

    def _plan_selection(
        self,
        parent_type: GraphQLType,
        selection_set: SelectionSetNode,
        cpp_name: str,
    ) -> SelectionPlan:
        if is_object_type(parent_type):
            return self._build_object_plan(parent_type, selection_set, cpp_name)
        if is_abstract_type(parent_type):
            return self._build_abstract_plan(parent_type, selection_set, cpp_name)
        raise CodegenError(f"Cannot plan a selection on non-composite type '{parent_type}'")

    def _exact_fragment_reference(
        self, parent_type: GraphQLType, selection_set: SelectionSetNode
    ) -> str | None:
        typename_selected = any(
            isinstance(selection, FieldNode) and selection.name.value == "__typename"
            for selection in selection_set.selections
        )
        selections = [
            selection
            for selection in selection_set.selections
            if not (isinstance(selection, FieldNode) and selection.name.value == "__typename")
        ]

        # Allow an unqualified inline fragment to simply wrap the spread.
        while len(selections) == 1 and isinstance(selections[0], InlineFragmentNode):
            inline = selections[0]
            if self._has_condition_directive(inline):
                return None
            if inline.type_condition is not None:
                condition_type = self.schema.get_type(inline.type_condition.name.value)
                if condition_type is None:
                    return None
                if is_object_type(parent_type):
                    if not self._type_applies(condition_type, parent_type):
                        return None
                elif is_abstract_type(parent_type):
                    if condition_type.name != parent_type.name:
                        return None
            typename_selected = typename_selected or any(
                isinstance(selection, FieldNode) and selection.name.value == "__typename"
                for selection in inline.selection_set.selections
            )
            selections = [
                selection
                for selection in inline.selection_set.selections
                if not (isinstance(selection, FieldNode) and selection.name.value == "__typename")
            ]

        if len(selections) != 1 or not isinstance(selections[0], FragmentSpreadNode):
            return None
        # An object field that explicitly asks for __typename needs a generated struct
        # so that the value can be stored. Abstract fields store it on their wrapper.
        if typename_selected and is_object_type(parent_type):
            return None
        spread = selections[0]
        if self._has_condition_directive(spread):
            return None
        fragment_name = spread.name.value
        fragment = self.fragments.get(fragment_name)
        if fragment is None:
            return None
        condition_type = self.schema.get_type(fragment.type_condition.name.value)
        if condition_type is None:
            return None

        if is_object_type(parent_type):
            return fragment_name if self._type_applies(condition_type, parent_type) else None
        if is_abstract_type(parent_type):
            return fragment_name if condition_type.name == parent_type.name else None
        return None

    def _build_object_plan(
        self,
        object_type: GraphQLObjectType,
        selection_set: SelectionSetNode,
        cpp_name: str,
        is_fragment: bool = False,
    ) -> ObjectPlan:
        collected = self._collect_fields(object_type, selection_set, object_type)
        return self._build_object_from_collected(
            object_type,
            collected,
            cpp_name,
            reserved_type_names={cpp_name},
            reserved_member_names=set(),
            is_fragment=is_fragment,
        )

    def _fragment_collected_for(
        self, fragment_name: str, concrete_type: GraphQLObjectType
    ) -> CollectedFields | None:
        fragment = self.fragments.get(fragment_name)
        if fragment is None:
            return None
        condition_type = self.schema.get_type(fragment.type_condition.name.value)
        if condition_type is None or not self._type_applies(condition_type, concrete_type):
            return None
        if not is_object_type(condition_type):
            return None
        return self._collect_fields(
            condition_type,
            fragment.selection_set,
            concrete_type,
            fragment_stack=(fragment_name,),
        )

    def _build_object_from_collected(
        self,
        object_type: GraphQLObjectType,
        collected: CollectedFields,
        cpp_name: str,
        reserved_type_names: Iterable[str] = (),
        reserved_member_names: Iterable[str] = (),
        is_fragment: bool = False,
    ) -> ObjectPlan:
        type_names = NameAllocator(
            {
                cpp_name,
                "fromJson",
                "apply",
                "Value",
                "Variables",
                "Data",
                "Response",
                "typename_",
                *reserved_type_names,
            }
        )
        member_names = NameAllocator(
            {"fromJson", "apply", "typename_", "variables", *reserved_member_names}
        )

        base_names: list[str] = []
        fallback_to_flatten = False
        base_fields: dict[str, dict[str, FieldPlan]] = {}

        if not is_fragment:
            base_names = self._fragment_uses(collected.fragments)
            for name in base_names:
                fragment_fields = self._fragment_collected_for(name, object_type)
                if fragment_fields is None:
                    base_names = []
                    fallback_to_flatten = True
                    break
                base_fields[name] = fragment_fields.fields

        if base_names:
            # Two inherited fragments must not expose the same response key.
            names = list(base_fields)
            for index, first in enumerate(names):
                for second in names[index + 1:]:
                    if set(base_fields[first]) & set(base_fields[second]):
                        fallback_to_flatten = True
                        break
                if fallback_to_flatten:
                    break

        if base_names and not fallback_to_flatten:
            for key, own_field in collected.fields.items():
                for fragment_name in base_names:
                    base_field = base_fields[fragment_name].get(key)
                    if base_field is None:
                        continue
                    if not self._selection_is_subset(own_field, base_field):
                        fallback_to_flatten = True
                        break
                if fallback_to_flatten:
                    break

        if fallback_to_flatten:
            base_names = []

        own_fields: list[FieldPlan] = []
        for key, field_plan in collected.fields.items():
            covered_by_base = False
            if base_names:
                for fragment_name in base_names:
                    if key in base_fields[fragment_name]:
                        covered_by_base = True
                        break
            if not covered_by_base:
                own_fields.append(field_plan)

        for field_plan in own_fields:
            field_plan.member_name = member_names.allocate(cpp_member_name(field_plan.response_key))
            selection_set = self._selection_set_from(field_plan)
            if selection_set is None:
                field_plan.child = None
                field_plan.type_plan = self._build_type_plan(field_plan.field_type, None, field_plan.conditional)
                continue

            named_type = get_named_type(field_plan.field_type)
            child_plan: SelectionPlan | None
            fragment_ref = self._exact_fragment_reference(named_type, selection_set)
            if fragment_ref is not None:
                child_plan = FragmentRef(fragment_ref)
            else:
                child_name = type_names.allocate(cpp_type_name(field_plan.response_key))
                child_plan = self._plan_selection(named_type, selection_set, child_name)
            field_plan.child = child_plan
            field_plan.type_plan = self._build_type_plan(
                field_plan.field_type, child_plan, field_plan.conditional
            )

        return ObjectPlan(
            cpp_name=cpp_name,
            graphql_type=object_type,
            fields=own_fields,
            inherited_fragments=base_names,
            explicit_typename=collected.typename,
            is_fragment=is_fragment,
        )

    def _fields_are_equal(
        self, first: dict[str, FieldPlan], second: dict[str, FieldPlan]
    ) -> bool:
        if set(first) != set(second):
            return False
        return all(
            self._selection_is_subset(first[key], second[key])
            and self._selection_is_subset(second[key], first[key])
            for key in first
        )

    def _selection_is_subset(self, first: FieldPlan, second: FieldPlan) -> bool:
        first_selection = self._selection_set_from(first)
        second_selection = self._selection_set_from(second)
        if first_selection is None:
            return True
        if second_selection is None:
            return False

        first_named = get_named_type(first.field_type)
        second_named = get_named_type(second.field_type)
        if first_named.name != second_named.name:
            return False

        if is_object_type(first_named):
            first_fields = self._collect_fields(first_named, first_selection, first_named).fields
            second_fields = self._collect_fields(second_named, second_selection, second_named).fields
            for key, first_field in first_fields.items():
                second_field = second_fields.get(key)
                if second_field is None or not self._selection_is_subset(first_field, second_field):
                    return False
            return True

        if is_abstract_type(first_named):
            for concrete in self.schema.get_possible_types(first_named):
                first_fields = self._collect_fields(first_named, first_selection, concrete).fields
                second_fields = self._collect_fields(second_named, second_selection, concrete).fields
                for key, first_field in first_fields.items():
                    second_field = second_fields.get(key)
                    if second_field is None or not self._selection_is_subset(first_field, second_field):
                        return False
            return True

        return print_ast(first_selection) == print_ast(second_selection)

    def _build_abstract_plan(
        self,
        abstract_type: GraphQLInterfaceType | GraphQLUnionType,
        selection_set: SelectionSetNode,
        cpp_name: str,
    ) -> AbstractPlan:
        type_names = NameAllocator(
            {cpp_name, "Value", "fromJson", "apply", "parseValue", "typename_"}
        )
        alternatives: list[AlternativePlan] = []

        for concrete_type in self.schema.get_possible_types(abstract_type):
            collected = self._collect_fields(abstract_type, selection_set, concrete_type)
            if not collected.fields and not collected.typename:
                continue

            response_keys = list(collected.fields)

            base_names = self._fragment_uses(collected.fragments)
            exact_fragment: str | None = None
            if len(base_names) == 1:
                fragment_fields = self._fragment_collected_for(base_names[0], concrete_type)
                if fragment_fields is not None and self._fields_are_equal(
                    collected.fields, fragment_fields.fields
                ):
                    exact_fragment = base_names[0]

            if exact_fragment is not None:
                alternatives.append(
                    AlternativePlan(
                        graphql_type=concrete_type,
                        cpp_name=None,
                        exact_fragment=exact_fragment,
                        plan=None,
                        response_keys=response_keys,
                    )
                )
            else:
                alternative_name = type_names.allocate(cpp_type_name(concrete_type.name))
                plan = self._build_object_from_collected(
                    concrete_type,
                    collected,
                    alternative_name,
                    reserved_type_names={alternative_name},
                    reserved_member_names=set(),
                )
                alternatives.append(
                    AlternativePlan(
                        graphql_type=concrete_type,
                        cpp_name=plan.cpp_name,
                        exact_fragment=None,
                        plan=plan,
                        response_keys=response_keys,
                    )
                )

        return AbstractPlan(
            cpp_name=cpp_name,
            graphql_type=abstract_type,
            alternatives=alternatives,
        )

    # -- type plans ------------------------------------------------------

    def _build_type_plan(
        self,
        graphql_type: GraphQLType,
        child: SelectionPlan | None,
        force_optional: bool = False,
    ) -> TypePlan:
        if is_non_null_type(graphql_type):
            inner = self._build_required_type_plan(graphql_type.of_type, child)
            if force_optional:
                if inner.is_json:
                    return inner
                return TypePlan(
                    graphql_type=graphql_type,
                    cpp_type=f"std::optional<{inner.cpp_type}>",
                    required_cpp_type=inner.cpp_type,
                    optional=True,
                    is_json=False,
                    named=inner.named,
                    element=inner.element,
                    child=inner.child,
                )
            return inner

        inner = self._build_required_type_plan(graphql_type, child)
        if inner.is_json:
            return inner
        return TypePlan(
            graphql_type=graphql_type,
            cpp_type=f"std::optional<{inner.cpp_type}>",
            required_cpp_type=inner.cpp_type,
            optional=True,
            is_json=False,
            named=inner.named,
            element=inner.element,
            child=inner.child,
        )

    def _build_required_type_plan(
        self, graphql_type: GraphQLType, child: SelectionPlan | None
    ) -> TypePlan:
        if is_non_null_type(graphql_type):
            return self._build_required_type_plan(graphql_type.of_type, child)

        if is_list_type(graphql_type):
            element_plan = self._build_type_plan(graphql_type.of_type, child)
            return TypePlan(
                graphql_type=graphql_type,
                cpp_type=f"QList<{element_plan.cpp_type}>",
                required_cpp_type=f"QList<{element_plan.cpp_type}>",
                optional=False,
                is_json=False,
                named=get_named_type(graphql_type),
                element=element_plan,
                child=child,
            )

        named = get_named_type(graphql_type)
        if is_scalar_type(named):
            cpp, _parse, is_json = scalar_info(named)
            return TypePlan(
                graphql_type=graphql_type,
                cpp_type=cpp,
                required_cpp_type=cpp,
                optional=False,
                is_json=is_json,
                named=named,
                child=child,
            )
        if is_enum_type(named):
            cpp = enum_cpp_type(named)
            return TypePlan(
                graphql_type=graphql_type,
                cpp_type=cpp,
                required_cpp_type=cpp,
                optional=False,
                is_json=False,
                named=named,
                child=child,
            )
        if is_input_object_type(named):
            cpp = input_object_cpp_type(named)
            return TypePlan(
                graphql_type=graphql_type,
                cpp_type=cpp,
                required_cpp_type=cpp,
                optional=False,
                is_json=False,
                named=named,
                child=child,
            )
        if child is None:
            raise CodegenError(f"Missing selection for composite type '{named.name}'")
        cpp = self._selection_type(child)
        return TypePlan(
            graphql_type=graphql_type,
            cpp_type=cpp,
            required_cpp_type=cpp,
            optional=False,
            is_json=False,
            named=named,
            child=child,
        )

    # -- variables / defaults -------------------------------------------

    def _plan_variables(
        self, definitions: Sequence[VariableDefinitionNode]
    ) -> list[ValueFieldPlan]:
        allocator = NameAllocator({"toJson"})
        plans: list[ValueFieldPlan] = []
        for definition in definitions:
            name = definition.variable.name.value
            graphql_type = type_from_ast(self.schema, definition.type)
            if graphql_type is None:
                raise CodegenError(f"Variable '${name}' has an invalid input type")
            type_plan = self._build_input_type_plan(graphql_type)
            default_expr = None
            if definition.default_value is not None:
                default_expr = self._ast_value_to_cpp(definition.default_value, graphql_type)
            plans.append(
                ValueFieldPlan(
                    graphql_name=name,
                    member_name=allocator.allocate(cpp_member_name(name)),
                    type_plan=type_plan,
                    default_expr=default_expr,
                )
            )
        return plans

    def _build_input_type_plan(self, graphql_type: GraphQLType) -> TypePlan:
        return self._build_type_plan(graphql_type, None)

    def _ast_value_to_cpp(self, value_node: object, graphql_type: GraphQLType) -> str:
        if isinstance(value_node, NullValueNode):
            return "std::nullopt"

        nullable_type = graphql_type
        if is_non_null_type(nullable_type):
            nullable_type = nullable_type.of_type
        if is_list_type(nullable_type):
            element_type = nullable_type.of_type
            element_plan = self._build_input_type_plan(element_type)
            if isinstance(value_node, ListValueNode):
                values = [
                    self._ast_value_to_cpp(value, element_type) for value in value_node.values
                ]
            else:
                values = [self._ast_value_to_cpp(value_node, element_type)]
            items = ", ".join(values)
            return f"QList<{element_plan.cpp_type}>{{{items}}}"

        named = get_named_type(nullable_type)
        if isinstance(value_node, BooleanValueNode):
            return "true" if value_node.value else "false"
        if isinstance(value_node, IntValueNode):
            return str(value_node.value)
        if isinstance(value_node, FloatValueNode):
            raw = str(value_node.value)
            return raw if any(character in raw for character in ".eE") else raw + ".0"
        if isinstance(value_node, StringValueNode):
            return cpp_string_literal(value_node.value)
        if isinstance(value_node, EnumValueNode):
            if is_enum_type(named):
                return f"{enum_cpp_type(named)}::{cpp_enum_value(value_node.value)}"
            return cpp_string_literal(value_node.value)
        if isinstance(value_node, ObjectValueNode):
            if is_input_object_type(named):
                return_type = self._build_input_type_plan(named)
                value_type = self._build_required_type_plan(named, None)
                lines = [
                    f"([]() -> {return_type.cpp_type} {{",
                    f"    {value_type.cpp_type} value;",
                ]
                for object_field in value_node.fields:
                    field_name = object_field.name.value
                    input_field = named.fields.get(field_name)
                    if input_field is None:
                        continue
                    member_name = cpp_member_name(field_name)
                    expression = self._ast_value_to_cpp(object_field.value, input_field.type)
                    if expression == "std::nullopt":
                        continue
                    lines.append(f"    value.{member_name} = {expression};")
                lines.append("    return value;")
                lines.append("})()")
                return "\n".join(lines)
        return "{}"

    # -- document generation --------------------------------------------

    def _build_document(
        self,
        operation: OperationDefinitionNode,
        root_type: GraphQLObjectType,
        used_fragments: list[str],
    ) -> str:
        operation_copy = replace(
            operation,
            selection_set=self._inject_typenames(operation.selection_set, root_type),
        )
        definitions: list[object] = [operation_copy]
        for name in used_fragments:
            fragment = self.fragments[name]
            condition_type = self.schema.get_type(fragment.type_condition.name.value)
            if condition_type is None:
                continue
            definitions.append(
                replace(
                    fragment,
                    selection_set=self._inject_typenames(fragment.selection_set, condition_type),
                )
            )
        return print_ast(DocumentNode(definitions=tuple(definitions)))  # type: ignore[arg-type]

    def _inject_typenames(
        self, selection_set: SelectionSetNode, parent_type: GraphQLType
    ) -> SelectionSetNode:
        new_selections = []
        for selection in selection_set.selections:
            if isinstance(selection, FieldNode):
                if selection.selection_set is None:
                    new_selections.append(selection)
                    continue
                field_def = self._field_definition(parent_type, selection.name.value)
                if field_def is None:
                    new_selections.append(selection)
                    continue
                child_parent = get_named_type(field_def.type)
                new_selections.append(
                    replace(
                        selection,
                        selection_set=self._inject_typenames(selection.selection_set, child_parent),
                    )
                )
            elif isinstance(selection, InlineFragmentNode):
                if selection.type_condition is not None:
                    condition_type = self.schema.get_type(selection.type_condition.name.value)
                else:
                    condition_type = parent_type
                if condition_type is None:
                    new_selections.append(selection)
                    continue
                new_selections.append(
                    replace(
                        selection,
                        selection_set=self._inject_typenames(selection.selection_set, condition_type),
                    )
                )
            else:
                new_selections.append(selection)

        if is_abstract_type(parent_type):
            already_selected = any(
                isinstance(selection, FieldNode)
                and (selection.alias.value if selection.alias else selection.name.value)
                == "__typename"
                for selection in new_selections
            )
            if not already_selected:
                new_selections.append(FieldNode(name=NameNode(value="__typename")))

        return SelectionSetNode(selections=tuple(new_selections))

    def _selection_type(self, plan: SelectionPlan) -> str:
        if isinstance(plan, FragmentRef):
            return f"graphql::fragments::{self.fragment_cpp_names[plan.name]}"
        return plan.cpp_name


# ---------------------------------------------------------------------------
# C++ rendering
# ---------------------------------------------------------------------------


class CppRenderer:
    def __init__(
        self,
        planner: Planner,
        *,
        emit_type_descriptions: bool = True,
        emit_deprecated_attributes: bool = True,
    ) -> None:
        self.planner = planner
        self.emit_type_descriptions = emit_type_descriptions
        self.emit_deprecated_attributes = emit_deprecated_attributes

    # -- generic helpers -------------------------------------------------

    @staticmethod
    def _line(lines: list[str], indent: int, text: str = "") -> None:
        if text:
            lines.append("    " * indent + text)
        else:
            lines.append("")

    @staticmethod
    def _append_doc_comment(
            lines: list[str],
            indent: int,
            description: str | None,
            deprecated: str | None = None,
    ) -> None:
        if description:
            for line in description.strip().splitlines():
                lines.append("    " * indent + f"/// {line}".rstrip())

        if deprecated:
            lines.append("    " * indent + f"/// \\deprecated {deprecated}")

    def _deprecated_attribute(self, reason: str | None) -> str:
        if not reason or not self.emit_deprecated_attributes:
            return ""

        escaped = (
            reason.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\r", " ")
            .replace("\n", " ")
        )

        return f'[[deprecated("{escaped}")]] '

    @staticmethod
    def _push_deprecated_warnings(lines: list[str]) -> None:
        lines.append("#if defined(__GNUC__) || defined(__clang__)")
        lines.append("#pragma GCC diagnostic push")
        lines.append('#pragma GCC diagnostic ignored "-Wdeprecated-declarations"')
        lines.append("#elif defined(_MSC_VER)")
        lines.append("#pragma warning(push)")
        lines.append("#pragma warning(disable: 4996)")
        lines.append("#endif")

    @staticmethod
    def _pop_deprecated_warnings(lines: list[str]) -> None:
        lines.append("#if defined(__GNUC__) || defined(__clang__)")
        lines.append("#pragma GCC diagnostic pop")
        lines.append("#elif defined(_MSC_VER)")
        lines.append("#pragma warning(pop)")
        lines.append("#endif")

    def _append(self, lines: list[str], indent: int, text: str = "") -> None:
        self._line(lines, indent, text)

    def _selection_type(self, plan: SelectionPlan) -> str:
        if isinstance(plan, FragmentRef):
            return f"graphql::fragments::{self.planner.fragment_cpp_names[plan.name]}"
        return plan.cpp_name

    @staticmethod
    def _base_type(plan: ObjectPlan) -> str:
        return plan.cpp_name

    def _fragment_cpp(self, name: str) -> str:
        return f"graphql::fragments::{self.planner.fragment_cpp_names[name]}"

    # -- fragments -------------------------------------------------------

    def render_fragments_header(self, fragment_plans: Sequence[FragmentPlan]) -> str:
        lines: list[str] = []
        self._header_comment(lines)
        lines.append("#pragma once")
        lines.append("")
        self._common_includes(lines)
        lines.append('#include "GraphQLEnums.h"')
        lines.append("")
        if self.emit_deprecated_attributes:
            self._push_deprecated_warnings(lines)
            lines.append("")
        lines.append("namespace graphql::fragments {")
        lines.append("")
        for fragment_plan in fragment_plans:
            if isinstance(fragment_plan.plan, FragmentRef):
                raise CodegenError(f"Fragment '{fragment_plan.name}' resolved to a bare reference")
            self._render_selection_plan(lines, fragment_plan.plan, 1)
            lines.append("")
        lines.append("} // namespace graphql::fragments")
        if self.emit_deprecated_attributes:
            self._pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)

    # -- inputs ----------------------------------------------------------

    def render_inputs_header(self, input_types: Sequence[GraphQLInputObjectType]) -> str:
        lines: list[str] = []
        self._header_comment(lines)
        lines.append("#pragma once")
        lines.append("")
        self._common_includes(lines)
        lines.append('#include "GraphQLEnums.h"')
        lines.append("")
        if self.emit_deprecated_attributes:
            self._push_deprecated_warnings(lines)
            lines.append("")
        lines.append("namespace graphql::inputs {")
        lines.append("")
        for input_type in input_types:
            self._render_input_struct(lines, input_type, 1)
            lines.append("")
        lines.append("} // namespace graphql::inputs")
        if self.emit_deprecated_attributes:
            self._pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)

    def _render_input_struct(
        self, lines: list[str], input_type: GraphQLInputObjectType, indent: int
    ) -> None:
        name = cpp_identifier(input_type.name)
        if self.emit_type_descriptions:
            self._append_doc_comment(lines, indent, input_type.description)
        self._append(lines, indent, f"struct {name} {{")
        member_allocator = NameAllocator({"toJson"})
        fields: list[ValueFieldPlan] = []
        for field_name, input_field in input_type.fields.items():
            type_plan = self.planner._build_input_type_plan(input_field.type)
            default_expr = None
            if input_field.default_value is not Undefined:
                default_expr = self._python_value_to_cpp(input_field.default_value, input_field.type)
            fields.append(
                ValueFieldPlan(
                    graphql_name=field_name,
                    member_name=member_allocator.allocate(cpp_member_name(field_name)),
                    type_plan=type_plan,
                    default_expr=default_expr,
                    description=input_field.description,
                    deprecation_reason=input_field.deprecation_reason,
                )
            )

        for value_field in fields:
            self._render_value_member(lines, value_field, indent + 1)
        lines.append("")
        self._render_to_json_method(lines, fields, indent + 1)
        self._append(lines, indent, "};")

    def _python_value_to_cpp(self, value: object, graphql_type: GraphQLType) -> str:
        if value is None:
            return "std::nullopt"
        if isinstance(value, bool):
            return "true" if value else "false"
        if isinstance(value, int):
            return str(value)
        if isinstance(value, float):
            raw = repr(value)
            return raw if any(character in raw for character in ".eE") else raw + ".0"
        if isinstance(value, str):
            named = get_named_type(graphql_type)
            if is_enum_type(named):
                return f"{enum_cpp_type(named)}::{cpp_enum_value(value)}"
            return cpp_string_literal(value)
        if isinstance(value, (list, tuple)):
            if is_list_type(graphql_type):
                element_type = graphql_type.of_type
                element_plan = self.planner._build_input_type_plan(element_type)
                items = ", ".join(
                    self._python_value_to_cpp(item, element_type) for item in value
                )
                return f"QList<{element_plan.cpp_type}>{{{items}}}"
            return "{}"
        if isinstance(value, dict):
            named = get_named_type(graphql_type)
            if is_input_object_type(named):
                return_type = self.planner._build_input_type_plan(named)
                value_type = self.planner._build_required_type_plan(named, None)
                lines = [
                    f"([]() -> {return_type.cpp_type} {{",
                    f"    {value_type.cpp_type} value;",
                ]
                for key, item in value.items():
                    input_field = named.fields.get(key)
                    if input_field is None:
                        continue
                    member_name = cpp_member_name(key)
                    expression = self._python_value_to_cpp(item, input_field.type)
                    if expression == "std::nullopt":
                        continue
                    lines.append(f"    value.{member_name} = {expression};")
                lines.append("    return value;")
                lines.append("})()")
                return "\n".join(lines)
        return "{}"

    @staticmethod
    def _member_initializer(type_plan: TypePlan, default_expr: str | None = None) -> str:
        if default_expr is not None:
            return f" = {default_expr}"
        if type_plan.optional:
            return ""
        if type_plan.is_json:
            return " = QJsonValue(QJsonValue::Undefined)"
        return "{}"

    def _render_value_member(
        self, lines: list[str], value_field: ValueFieldPlan, indent: int
    ) -> None:
        if value_field.member_name != value_field.graphql_name:
            self._append(
                lines, indent, f'// GraphQL field/variable name: "{value_field.graphql_name}"'
            )

        self._append_doc_comment(
            lines,
            indent,
            value_field.description,
            value_field.deprecation_reason,
        )

        attribute = self._deprecated_attribute(value_field.deprecation_reason)

        suffix = self._member_initializer(value_field.type_plan, value_field.default_expr)
        self._append(
            lines,
            indent,
            f"{attribute}{value_field.type_plan.cpp_type} {value_field.member_name}{suffix};",
        )

    def _render_to_json_method(
        self, lines: list[str], fields: Sequence[ValueFieldPlan], indent: int
    ) -> None:
        names = NameAllocator({"toJson", *(value_field.member_name for value_field in fields)})
        json_name = names.allocate("json")
        self._append(lines, indent, "QJsonObject toJson() const {")
        self._append(lines, indent + 1, f"QJsonObject {json_name};")
        for value_field in fields:
            self._render_value_serialization(lines, value_field, indent + 1, json_name, names)
        self._append(lines, indent + 1, f"return {json_name};")
        self._append(lines, indent, "}")

    def _render_value_serialization(
        self,
        lines: list[str],
        value_field: ValueFieldPlan,
        indent: int,
        json_name: str,
        names: NameAllocator,
    ) -> None:
        type_plan = value_field.type_plan
        member = value_field.member_name
        key = value_field.graphql_name

        if type_plan.is_json:
            self._append(lines, indent, f"if (!{member}.isUndefined()) {{")
            self._append(
                lines, indent + 1, f'{json_name}.insert({cpp_string_literal(key)}, {member});'
            )
            self._append(lines, indent, "}")
            return

        if type_plan.optional:
            self._append(lines, indent, f"if ({member}.has_value()) {{")
            inner_indent = indent + 1
            value_name = names.allocate("value")
            self._append(lines, inner_indent, f"QJsonValue {value_name};")
            self._emit_serialize(
                lines, type_plan.required(), f"(*{member})", value_name, inner_indent, names
            )
            self._append(
                lines,
                inner_indent,
                f"{json_name}.insert({cpp_string_literal(key)}, {value_name});",
            )
            self._append(lines, indent, "}")
            return

        self._append(lines, indent, "{")
        value_name = names.allocate("value")
        self._append(lines, indent + 1, f"QJsonValue {value_name};")
        self._emit_serialize(lines, type_plan, member, value_name, indent + 1, names)
        self._append(
            lines, indent + 1, f"{json_name}.insert({cpp_string_literal(key)}, {value_name});"
        )
        self._append(lines, indent, "}")

    def _emit_serialize(
        self,
        lines: list[str],
        type_plan: TypePlan,
        expression: str,
        target: str,
        indent: int,
        names: NameAllocator,
    ) -> None:
        if type_plan.optional:
            self._emit_serialize(
                lines, type_plan.required(), f"(*{expression})", target, indent, names
            )
            return

        if type_plan.is_json:
            self._append(lines, indent, f"{target} = {expression};")
            return

        if type_plan.element is not None:
            array_name = names.allocate("array")
            item_name = names.allocate("item")
            self._append(lines, indent, f"QJsonArray {array_name};")
            self._append(lines, indent, f"for (const auto& {item_name} : {expression}) {{")
            self._emit_serialize_append(
                lines, type_plan.element, item_name, array_name, indent + 1, names
            )
            self._append(lines, indent, "}")
            self._append(lines, indent, f"{target} = {array_name};")
            return

        named = type_plan.named
        if is_enum_type(named):
            self._append(
                lines,
                indent,
                f"{target} = QJsonValue(graphql::enumToString({expression}));",
            )
            return
        if is_input_object_type(named):
            self._append(lines, indent, f"{target} = {expression}.toJson();")
            return
        self._append(lines, indent, f"{target} = graphql::toJsonValue({expression});")

    def _emit_serialize_append(
        self,
        lines: list[str],
        element_plan: TypePlan,
        item: str,
        array: str,
        indent: int,
        names: NameAllocator,
    ) -> None:
        if element_plan.optional:
            self._append(lines, indent, f"if ({item}.has_value()) {{")
            element_name = names.allocate("elementValue")
            self._append(lines, indent + 1, f"QJsonValue {element_name};")
            self._emit_serialize(
                lines, element_plan.required(), f"(*{item})", element_name, indent + 1, names
            )
            self._append(lines, indent + 1, f"{array}.append({element_name});")
            self._append(lines, indent, "} else {")
            self._append(
                lines, indent + 1, f"{array}.append(QJsonValue(QJsonValue::Null));"
            )
            self._append(lines, indent, "}")
            return

        if element_plan.is_json:
            self._append(lines, indent, f"{array}.append({item});")
            return

        if element_plan.element is not None:
            nested = names.allocate("nested")
            nested_item = names.allocate("nestedItem")
            self._append(lines, indent, f"QJsonArray {nested};")
            self._append(lines, indent, f"for (const auto& {nested_item} : {item}) {{")
            self._emit_serialize_append(
                lines,
                element_plan.element,
                nested_item,
                nested,
                indent + 1,
                names,
            )
            self._append(lines, indent, "}")
            self._append(lines, indent, f"{array}.append({nested});")
            return

        named = element_plan.named
        if is_enum_type(named):
            self._append(
                lines, indent, f"{array}.append(QJsonValue(graphql::enumToString({item})));"
            )
            return
        if is_input_object_type(named):
            self._append(lines, indent, f"{array}.append({item}.toJson());")
            return
        self._append(lines, indent, f"{array}.append(graphql::toJsonValue({item}));")

    # -- selection plans -------------------------------------------------

    def _render_selection_plan(
        self, lines: list[str], plan: SelectionPlan, indent: int
    ) -> None:
        if isinstance(plan, ObjectPlan):
            self._render_object_plan(lines, plan, indent)
        elif isinstance(plan, AbstractPlan):
            self._render_abstract_plan(lines, plan, indent)
        else:
            raise CodegenError("Attempted to render a bare fragment reference as a struct")

    def _render_object_plan(self, lines: list[str], plan: ObjectPlan, indent: int) -> None:
        base_list = ""
        if plan.inherited_fragments:
            base_list = " : " + ", ".join(
                f"public {self._fragment_cpp(name)}" for name in plan.inherited_fragments
            )
        if (
            self.emit_type_descriptions
            and plan.cpp_name not in {"Data", "ResponseData"}
        ):
            self._append_doc_comment(lines, indent, plan.graphql_type.description)
        self._append(lines, indent, f"struct {plan.cpp_name}{base_list} {{")

        for field_plan in plan.fields:
            if field_plan.child is not None and not isinstance(field_plan.child, FragmentRef):
                self._render_selection_plan(lines, field_plan.child, indent + 1)
                lines.append("")

        for field_plan in plan.fields:
            if field_plan.member_name != field_plan.response_key:
                self._append(
                    lines,
                    indent + 1,
                    f'// JSON key: "{field_plan.response_key}"',
                )
            assert field_plan.type_plan is not None

            self._append_doc_comment(
                lines,
                indent + 1,
                field_plan.field_def.description,
                field_plan.field_def.deprecation_reason,
            )

            attribute = self._deprecated_attribute(field_plan.field_def.deprecation_reason)

            suffix = self._member_initializer(field_plan.type_plan)
            self._append(
                lines,
                indent + 1,
                f"{attribute}{field_plan.type_plan.cpp_type} {field_plan.member_name}{suffix};",
            )

        if plan.explicit_typename:
            self._append(lines, indent + 1, "QString typename_;")

        lines.append("")
        self._render_object_parse_methods(lines, plan, indent + 1)
        self._append(lines, indent, "};")

    def _render_object_parse_methods(
        self, lines: list[str], plan: ObjectPlan, indent: int
    ) -> None:
        self._append(
            lines,
            indent,
            f"static {plan.cpp_name} fromJson(const QJsonObject& json) {{",
        )
        self._append(lines, indent + 1, f"{plan.cpp_name} out;")
        self._append(lines, indent + 1, "apply(json, out);")
        self._append(lines, indent + 1, "return out;")
        self._append(lines, indent, "}")
        lines.append("")
        self._append(
            lines,
            indent,
            f"static void apply(const QJsonObject& json, {plan.cpp_name}& out) {{",
        )
        for fragment_name in plan.inherited_fragments:
            self._append(
                lines,
                indent + 1,
                f"{self._fragment_cpp(fragment_name)}::apply(json, out);",
            )
        if plan.explicit_typename:
            self._append(
                lines,
                indent + 1,
                'out.typename_ = json.value(QStringLiteral("__typename")).toString();',
            )
        for field_plan in plan.fields:
            self._render_field_parse(lines, field_plan, indent + 1)
        self._append(lines, indent, "}")

    def _render_field_parse(
        self, lines: list[str], field_plan: FieldPlan, indent: int
    ) -> None:
        assert field_plan.type_plan is not None
        type_plan = field_plan.type_plan
        key_literal = cpp_string_literal(field_plan.response_key)
        member = f"out.{field_plan.member_name}"

        self._append(lines, indent, "{")
        self._append(
            lines, indent + 1, f"const QJsonValue jsonValue = json.value({key_literal});"
        )

        if type_plan.is_json:
            self._append(lines, indent + 1, "if (!jsonValue.isUndefined()) {")
            self._append(lines, indent + 2, f"{member} = jsonValue;")
            self._append(lines, indent + 1, "}")
            self._append(lines, indent, "}")
            return

        self._append(
            lines,
            indent + 1,
            "if (!jsonValue.isUndefined() && !jsonValue.isNull()) {",
        )
        self._emit_parse(lines, type_plan, "jsonValue", member, indent + 2)
        self._append(lines, indent + 1, "}")
        self._append(lines, indent, "}")

    def _emit_parse(
        self,
        lines: list[str],
        plan: TypePlan,
        value: str,
        target: str,
        indent: int,
        depth: int = 0,
    ) -> None:
        if plan.optional:
            if is_enum_type(plan.named):
                self._append(
                    lines,
                    indent,
                    f"{target} = graphql::enumFromString<{enum_cpp_type(plan.named)}>({value}.toString());",
                )
                return
            self._emit_parse(lines, plan.required(), value, target, indent, depth)
            return

        if plan.is_json:
            self._append(lines, indent, f"{target} = {value};")
            return

        if plan.element is not None:
            self._emit_parse_list(lines, plan, value, target, indent, depth)
            return

        named = plan.named
        if is_enum_type(named):
            enum_type = enum_cpp_type(named)
            self._append(
                lines,
                indent,
                f"{target} = graphql::enumFromString<{enum_type}>({value}.toString())"
                f".value_or(static_cast<{enum_type}>(0));",
            )
            return
        if is_input_object_type(named):
            self._append(lines, indent, f"{target} = {input_object_cpp_type(named)}::fromJson({value}.toObject());")
            return
        if is_scalar_type(named):
            _cpp, parse_expression, _is_json = scalar_info(named)
            self._append(
                lines, indent, f"{target} = {parse_expression.format(value=value)};"
            )
            return

        assert plan.child is not None
        self._append(
            lines,
            indent,
            f"{target} = {self._selection_type(plan.child)}::fromJson({value}.toObject());",
        )

    def _emit_parse_list(
        self,
        lines: list[str],
        plan: TypePlan,
        value: str,
        target: str,
        indent: int,
        depth: int,
    ) -> None:
        assert plan.element is not None
        array_name = f"array{depth if depth else ''}"
        item_name = f"item{depth if depth else ''}"
        list_name = f"values{depth if depth else ''}"
        self._append(lines, indent, f"const QJsonArray {array_name} = {value}.toArray();")
        self._append(
            lines, indent, f"{plan.required_cpp_type} {list_name};"
        )
        self._append(lines, indent, f"{list_name}.reserve({array_name}.size());")
        self._append(lines, indent, f"for (const QJsonValue& {item_name} : {array_name}) {{")
        self._emit_parse_append(
            lines, plan.element, item_name, list_name, indent + 1, depth + 1
        )
        self._append(lines, indent, "}")
        self._append(lines, indent, f"{target} = std::move({list_name});")

    def _emit_parse_append(
        self,
        lines: list[str],
        element_plan: TypePlan,
        item: str,
        list_name: str,
        indent: int,
        depth: int,
    ) -> None:
        if element_plan.optional:
            if is_enum_type(element_plan.named):
                self._append(
                    lines,
                    indent,
                    f"{list_name}.append(graphql::enumFromString<{enum_cpp_type(element_plan.named)}>({item}.toString()));",
                )
                return

            self._append(lines, indent, f"if ({item}.isNull() || {item}.isUndefined()) {{")
            self._append(lines, indent + 1, f"{list_name}.append(std::nullopt);")
            self._append(lines, indent, "} else {")
            if element_plan.element is not None:
                nested_name = f"nested{depth}"
                self._append(
                    lines, indent + 1, f"{element_plan.required_cpp_type} {nested_name};"
                )
                self._emit_parse(
                    lines,
                    element_plan.required(),
                    item,
                    nested_name,
                    indent + 1,
                    depth,
                )
                self._append(
                    lines, indent + 1, f"{list_name}.append(std::move({nested_name}));"
                )
            elif is_scalar_type(element_plan.named):
                _cpp, parse_expression, _is_json = scalar_info(element_plan.named)
                self._append(
                    lines,
                    indent + 1,
                    f"{list_name}.append({parse_expression.format(value=item)});",
                )
            else:
                self._append(
                    lines,
                    indent + 1,
                    f"{list_name}.append({self._selection_type(element_plan.child)}::fromJson({item}.toObject()));",
                )
            self._append(lines, indent, "}")
            return

        if element_plan.is_json:
            self._append(lines, indent, f"{list_name}.append({item});")
            return

        if element_plan.element is not None:
            nested_name = f"nested{depth}"
            self._append(lines, indent, f"{element_plan.required_cpp_type} {nested_name};")
            self._emit_parse(
                lines, element_plan.required(), item, nested_name, indent, depth
            )
            self._append(lines, indent, f"{list_name}.append(std::move({nested_name}));")
            return

        named = element_plan.named
        if is_enum_type(named):
            enum_type = enum_cpp_type(named)
            self._append(
                lines,
                indent,
                f"{list_name}.append(graphql::enumFromString<{enum_type}>({item}.toString())"
                f".value_or(static_cast<{enum_type}>(0)));",
            )
            return
        if is_scalar_type(named):
            _cpp, parse_expression, _is_json = scalar_info(named)
            self._append(
                lines, indent, f"{list_name}.append({parse_expression.format(value=item)});"
            )
            return
        self._append(
            lines,
            indent,
            f"{list_name}.append({self._selection_type(element_plan.child)}::fromJson({item}.toObject()));",
        )

    def _render_abstract_plan(
        self, lines: list[str], plan: AbstractPlan, indent: int
    ) -> None:
        if self.emit_type_descriptions:
            self._append_doc_comment(lines, indent, plan.graphql_type.description)
        self._append(lines, indent, f"struct {plan.cpp_name} {{")

        for alternative in plan.alternatives:
            if alternative.plan is not None:
                self._render_object_plan(lines, alternative.plan, indent + 1)
                lines.append("")

        alternatives = [
            self._alternative_type(alternative) for alternative in plan.alternatives
        ]
        variant_types = "".join(f", {alternative}" for alternative in alternatives)
        self._append(
            lines,
            indent + 1,
            f"using Value = std::variant<std::monostate{variant_types}>;",
        )
        lines.append("")
        self._append(lines, indent + 1, "QString typename_;")
        self._append(lines, indent + 1, "Value value;")
        lines.append("")
        self._render_abstract_parse_methods(lines, plan, indent + 1)
        lines.append("")
        self._render_abstract_accessors(lines, plan, indent + 1)
        self._append(lines, indent, "};")

    def _alternative_type(self, alternative: AlternativePlan) -> str:
        if alternative.exact_fragment is not None:
            return self._fragment_cpp(alternative.exact_fragment)
        assert alternative.plan is not None
        return alternative.plan.cpp_name

    def _render_abstract_parse_methods(
        self, lines: list[str], plan: AbstractPlan, indent: int
    ) -> None:
        self._append(
            lines,
            indent,
            f"static {plan.cpp_name} fromJson(const QJsonObject& json) {{",
        )
        self._append(lines, indent + 1, f"{plan.cpp_name} out;")
        self._append(lines, indent + 1, "apply(json, out);")
        self._append(lines, indent + 1, "return out;")
        self._append(lines, indent, "}")
        lines.append("")
        self._append(
            lines,
            indent,
            f"static void apply(const QJsonObject& json, {plan.cpp_name}& out) {{",
        )
        self._append(
            lines,
            indent + 1,
            'out.typename_ = json.value(QStringLiteral("__typename")).toString();',
        )
        self._append(
            lines, indent + 1, "out.value = parseValue(json, out.typename_);"
        )
        self._append(lines, indent, "}")
        lines.append("")
        self._append(
            lines,
            indent,
            "static Value parseValue(const QJsonObject& json, const QString& typeName) {",
        )

        if plan.alternatives:
            self._append(lines, indent + 1, "if (!typeName.isEmpty()) {")
            for alternative in plan.alternatives:
                self._append(
                    lines,
                    indent + 2,
                    f"if (typeName == {cpp_string_literal(alternative.graphql_type.name)}) {{",
                )
                self._append(
                    lines,
                    indent + 3,
                    f"return {self._alternative_type(alternative)}::fromJson(json);",
                )
                self._append(lines, indent + 2, "}")

            self._append(lines, indent + 2, "return std::monostate{};")
            self._append(lines, indent + 1, "}")

            key_counts: dict[str, int] = {}
            for alternative in plan.alternatives:
                for key in alternative.response_keys:
                    if key != "__typename":
                        key_counts[key] = key_counts.get(key, 0) + 1

            initial_score = "-1" if len(plan.alternatives) == 1 else "0"
            self._append(lines, indent + 1, f"int bestScore = {initial_score};")
            self._append(lines, indent + 1, "Value best;")
            self._append(
                lines,
                indent + 1,
                "auto consider = [&bestScore, &best](int score, Value candidate) {",
            )
            self._append(lines, indent + 2, "if (score > bestScore) {")
            self._append(lines, indent + 3, "bestScore = score;")
            self._append(lines, indent + 3, "best = std::move(candidate);")
            self._append(lines, indent + 2, "}")
            self._append(lines, indent + 1, "};")

            for index, alternative in enumerate(plan.alternatives):
                self._append(lines, indent + 1, f"int score{index} = 0;")
                for key in alternative.response_keys:
                    if key == "__typename":
                        continue
                    weight = 4 if key_counts.get(key, 0) == 1 else 1
                    self._append(
                        lines,
                        indent + 1,
                        f"if (json.contains({cpp_string_literal(key)})) score{index} += {weight};",
                    )
                self._append(
                    lines,
                    indent + 1,
                    f"consider(score{index}, {self._alternative_type(alternative)}::fromJson(json));",
                )
            self._append(lines, indent + 1, "return best;")
        else:
            self._append(lines, indent + 1, "(void)json;")
            self._append(lines, indent + 1, "(void)typeName;")
            self._append(lines, indent + 1, "return std::monostate{};")

        self._append(lines, indent, "}")

    def _render_abstract_accessors(
        self, lines: list[str], plan: AbstractPlan, indent: int
    ) -> None:
        self._append(
            lines,
            indent,
            "bool isNull() const { return std::holds_alternative<std::monostate>(value); }",
        )
        used = NameAllocator({"isNull", "value", "typename_", "fromJson", "apply", "parseValue"})
        for alternative in plan.alternatives:
            accessor = used.allocate(cpp_member_name(alternative.graphql_type.name))
            type_name = self._alternative_type(alternative)
            self._append(
                lines,
                indent,
                f"bool is{cpp_type_name(accessor)}() const {{ return std::get_if<{type_name}>(&value) != nullptr; }}",
            )
            self._append(
                lines,
                indent,
                f"const {type_name}* as{cpp_type_name(accessor)}() const {{ return std::get_if<{type_name}>(&value); }}",
            )
            self._append(
                lines,
                indent,
                f"{type_name}* as{cpp_type_name(accessor)}() {{ return std::get_if<{type_name}>(&value); }}",
            )

    # -- operation -------------------------------------------------------

    def render_operation_header(self, operation: OperationPlan) -> str:
        lines: list[str] = []
        self._header_comment(lines, operation.source_path)
        lines.append("#pragma once")
        lines.append("")
        self._common_includes(lines, "../")
        lines.append('#include "../GraphQLEnums.h"')
        lines.append('#include "../GraphQLInputs.h"')
        lines.append('#include "../GraphQLFragments.h"')
        lines.append("")
        if self.emit_deprecated_attributes:
            self._push_deprecated_warnings(lines)
            lines.append("")
        lines.append("namespace graphql::operations {")
        lines.append("")
        self._append(lines, 1, f"struct {operation.cpp_name} {{")
        lines.append("")
        self._render_variables_struct(lines, operation.variables, 2)
        lines.append("")
        self._render_selection_plan(lines, operation.data_plan, 2)
        lines.append("")
        self._render_response_struct(lines, 2, operation.data_cpp_name)
        lines.append("")
        self._append(
            lines,
            2,
            f"inline static const QString document = QString::fromUtf8({raw_string_literal(operation.document)});",
        )
        self._append(
            lines,
            2,
            f"inline static const QString operationName = {cpp_string_literal(operation.name)};",
        )
        lines.append("")
        self._append(lines, 2, "Variables variables;")
        lines.append("")
        self._append(
            lines,
            2,
            "QJsonObject variablesToJson() const { return variables.toJson(); }",
        )
        self._append(lines, 2, "QJsonObject toRequestBody() const {")
        self._append(lines, 3, "QJsonObject body;")
        self._append(lines, 3, 'body.insert(QStringLiteral("query"), document);')
        self._append(lines, 3, 'body.insert(QStringLiteral("variables"), variables.toJson());')
        self._append(lines, 3, 'body.insert(QStringLiteral("operationName"), operationName);')
        self._append(lines, 3, "return body;")
        self._append(lines, 2, "}")
        self._append(
            lines,
            2,
            "QByteArray toRequestBodyBytes() const { return QJsonDocument(toRequestBody()).toJson(QJsonDocument::Compact); }",
        )
        self._append(
            lines,
            2,
            "Response parseResponse(const QByteArray& payload) const { return Response::fromJson(payload); }",
        )
        self._append(
            lines,
            2,
            "Response parseResponse(const QJsonObject& payload) const { return Response::fromJson(payload); }",
        )
        self._append(lines, 1, "};")
        lines.append("")
        lines.append("} // namespace graphql::operations")
        if self.emit_deprecated_attributes:
            self._pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)

    def _render_variables_struct(
        self, lines: list[str], variables: Sequence[ValueFieldPlan], indent: int
    ) -> None:
        self._append(lines, indent, "struct Variables {")
        if not variables:
            self._append(lines, indent + 1, "QJsonObject toJson() const { return {}; }")
        else:
            for value_field in variables:
                self._render_value_member(lines, value_field, indent + 1)
            lines.append("")
            self._render_to_json_method(lines, variables, indent + 1)
        self._append(lines, indent, "};")

    def _render_response_struct(
        self, lines: list[str], indent: int, data_cpp_name: str
    ) -> None:
        self._append(lines, indent, "struct Response {")
        self._append(lines, indent + 1, f"std::optional<{data_cpp_name}> data;")
        self._append(lines, indent + 1, "QList<graphql::Error> errors;")
        self._append(lines, indent + 1, "QJsonObject extensions;")
        self._append(lines, indent + 1, "QString parseError;")
        lines.append("")
        self._append(
            lines,
            indent + 1,
            "bool hasErrors() const { return !errors.isEmpty() || !parseError.isEmpty(); }",
        )
        lines.append("")
        self._append(
            lines,
            indent + 1,
            "static Response fromJson(const QJsonObject& json) {",
        )
        self._append(lines, indent + 2, "Response response;")
        self._append(
            lines,
            indent + 2,
            'const QJsonValue dataValue = json.value(QStringLiteral("data"));',
        )
        self._append(lines, indent + 2, "if (dataValue.isObject()) {")
        self._append(
            lines,
            indent + 3,
            f"response.data = {data_cpp_name}::fromJson(dataValue.toObject());",
        )
        self._append(lines, indent + 2, "}")
        self._append(
            lines,
            indent + 2,
            'const QJsonValue errorsValue = json.value(QStringLiteral("errors"));',
        )
        self._append(lines, indent + 2, "if (errorsValue.isArray()) {")
        self._append(lines, indent + 3, "for (const QJsonValue& errorValue : errorsValue.toArray()) {")
        self._append(lines, indent + 4, "if (errorValue.isObject()) {")
        self._append(
            lines,
            indent + 5,
            "response.errors.append(graphql::Error::fromJson(errorValue.toObject()));",
        )
        self._append(lines, indent + 4, "}")
        self._append(lines, indent + 3, "}")
        self._append(lines, indent + 2, "}")
        self._append(
            lines,
            indent + 2,
            'response.extensions = json.value(QStringLiteral("extensions")).toObject();',
        )
        self._append(lines, indent + 2, "return response;")
        self._append(lines, indent + 1, "}")
        lines.append("")
        self._append(
            lines,
            indent + 1,
            "static Response fromJson(const QByteArray& payload) {",
        )
        self._append(lines, indent + 2, "QJsonParseError parseError{};")
        self._append(
            lines,
            indent + 2,
            "const QJsonDocument jsonDocument = QJsonDocument::fromJson(payload, &parseError);",
        )
        self._append(
            lines,
            indent + 2,
            "if (parseError.error != QJsonParseError::NoError) {",
        )
        self._append(lines, indent + 3, "Response response;")
        self._append(lines, indent + 3, "response.parseError = parseError.errorString();")
        self._append(lines, indent + 3, "return response;")
        self._append(lines, indent + 2, "}")
        self._append(lines, indent + 2, "if (!jsonDocument.isObject()) {")
        self._append(lines, indent + 3, "Response response;")
        self._append(
            lines,
            indent + 3,
            'response.parseError = QStringLiteral("GraphQL response is not a JSON object");',
        )
        self._append(lines, indent + 3, "return response;")
        self._append(lines, indent + 2, "}")
        self._append(lines, indent + 2, "return fromJson(jsonDocument.object());")
        self._append(lines, indent + 1, "}")
        self._append(lines, indent, "};")

    # -- shared header helpers ------------------------------------------

    @staticmethod
    def _header_comment(lines: list[str], source_path: Path | None = None) -> None:
        lines.append("// Auto-generated by the GraphQL C++ code generator.")
        lines.append("// Do not edit this file manually.")
        if source_path is not None:
            lines.append(f"// Source: {source_path.as_posix()}")
        lines.append("")

    @staticmethod
    def _common_includes(lines: list[str], prefix: str = "") -> None:
        lines.append("#include <QByteArray>")
        lines.append("#include <QJsonArray>")
        lines.append("#include <QJsonDocument>")
        lines.append("#include <QJsonObject>")
        lines.append("#include <QJsonParseError>")
        lines.append("#include <QJsonValue>")
        lines.append("#include <QList>")
        lines.append("#include <QString>")
        lines.append("#include <optional>")
        lines.append("#include <utility>")
        lines.append("#include <variant>")
        lines.append(f'#include "{prefix}GraphQLCommon.h"')


# ---------------------------------------------------------------------------
# Top-level generator
# ---------------------------------------------------------------------------


class GraphQLCodeGenerator:
    def __init__(
        self,
        schema: GraphQLSchema,
        output_dir: Path,
        excluded_directories: Iterable[str] = ("old_queries",),
        *,
        emit_type_descriptions: bool = True,
        emit_deprecated_attributes: bool = True,
    ) -> None:
        self.schema = schema
        self.output_dir = output_dir
        self.excluded_directories = set(excluded_directories)
        self.emit_type_descriptions = emit_type_descriptions
        self.emit_deprecated_attributes = emit_deprecated_attributes

    def generate(self, operations_dir: Path) -> GenerationResult:
        result = GenerationResult()
        operations, fragments = self._discover(operations_dir)
        self._validate(operations, fragments)

        planner = Planner(self.schema, fragments)
        fragment_plans = planner.plan_fragments()
        operation_plans = [
            planner.plan_operation(operation, source_path)
            for operation, source_path in operations
        ]

        renderer = CppRenderer(
            planner,
            emit_type_descriptions=self.emit_type_descriptions,
            emit_deprecated_attributes=self.emit_deprecated_attributes,
        )
        self.output_dir.mkdir(parents=True, exist_ok=True)
        operations_output = self.output_dir / "operations"
        self._clean_operation_directory(operations_output)
        operations_output.mkdir(parents=True, exist_ok=True)

        common_path = self.output_dir / "GraphQLCommon.h"
        common_path.write_text(self._render_common_header(), encoding="utf-8")
        result.files.append(common_path)

        inputs = self._sorted_input_types()
        inputs_path = self.output_dir / "GraphQLInputs.h"
        inputs_path.write_text(renderer.render_inputs_header(inputs), encoding="utf-8")
        result.files.append(inputs_path)

        fragments_path = self.output_dir / "GraphQLFragments.h"
        fragments_path.write_text(
            renderer.render_fragments_header(fragment_plans), encoding="utf-8"
        )
        result.files.append(fragments_path)

        operation_headers: list[Path] = []
        for operation in operation_plans:
            header_path = operations_output / f"{operation.cpp_name}.h"
            header_path.write_text(renderer.render_operation_header(operation), encoding="utf-8")
            operation_headers.append(header_path)
            result.files.append(header_path)

        umbrella_path = self.output_dir / "GraphQL.h"
        umbrella_lines = [
            "// Auto-generated by the GraphQL C++ code generator.",
            "// Do not edit this file manually.",
            "#pragma once",
            "",
            '#include "GraphQLCommon.h"',
            '#include "GraphQLEnums.h"',
            '#include "GraphQLInputs.h"',
            '#include "GraphQLFragments.h"',
            "",
        ]
        for header_path in operation_headers:
            umbrella_lines.append(f'#include "operations/{header_path.name}"')
        umbrella_lines.append("")
        umbrella_path.write_text("\n".join(umbrella_lines), encoding="utf-8")
        result.files.append(umbrella_path)

        result.operation_count = len(operation_plans)
        result.fragment_count = len(fragment_plans)
        return result

    def _discover(
        self, operations_dir: Path
    ) -> tuple[list[tuple[OperationDefinitionNode, Path]], dict[str, FragmentDefinitionNode]]:
        if not operations_dir.exists():
            raise CodegenError(f"Queries directory does not exist: {operations_dir}")

        operations: list[tuple[OperationDefinitionNode, Path]] = []
        fragments: dict[str, FragmentDefinitionNode] = {}
        fragment_sources: dict[str, Path] = {}
        operation_names: dict[str, Path] = {}
        operation_cpp_names: dict[str, Path] = {}
        errors: list[str] = []

        for path in sorted(operations_dir.rglob("*.graphql")):
            relative = path.relative_to(operations_dir)
            if any(part in self.excluded_directories for part in relative.parts[:-1]):
                continue
            try:
                document = parse(path.read_text(encoding="utf-8"))
            except Exception as error:  # graphql raises GraphQLSyntaxError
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
                            f"(also defined in {operation_names[name]})"
                        )
                        continue
                    cpp_name = cpp_type_name(name)
                    if cpp_name in {"Variables", "Data", "Response", "ResponseData"}:
                        errors.append(
                            f"{path}: operation name '{name}' collides with a generated "
                            f"type name '{cpp_name}'; please rename the operation"
                        )
                        continue
                    if cpp_name in operation_cpp_names:
                        errors.append(
                            f"{path}: operation '{name}' maps to C++ type '{cpp_name}', "
                            f"which is already used by {operation_cpp_names[cpp_name]}"
                        )
                        continue
                    operation_names[name] = path
                    operation_cpp_names[cpp_name] = path
                    operations.append((definition, path))
                elif isinstance(definition, FragmentDefinitionNode):
                    name = definition.name.value
                    existing = fragments.get(name)
                    if existing is not None:
                        if print_ast(existing) != print_ast(definition):
                            errors.append(
                                f"{path}: fragment '{name}' conflicts with the definition in "
                                f"{fragment_sources[name]}"
                            )
                        continue
                    fragments[name] = definition
                    fragment_sources[name] = path

        if errors:
            raise CodegenError("\n".join(errors))
        if not operations:
            raise CodegenError(f"No GraphQL operations found in {operations_dir}")
        return operations, fragments

    def _sorted_input_types(self) -> list[GraphQLInputObjectType]:
        input_types = {
            graphql_type.name: graphql_type
            for graphql_type in self.schema.type_map.values()
            if is_input_object_type(graphql_type)
        }
        dependencies: dict[str, set[str]] = {}
        for name, input_type in input_types.items():
            dependencies[name] = {
                get_named_type(input_field.type).name
                for input_field in input_type.fields.values()
                if is_input_object_type(get_named_type(input_field.type))
            }

        temporary: set[str] = set()
        permanent: set[str] = set()
        ordered: list[GraphQLInputObjectType] = []

        def visit(name: str) -> None:
            if name in permanent:
                return
            if name in temporary:
                raise CodegenError(
                    f"Recursive input object types are not supported (cycle at '{name}')"
                )
            temporary.add(name)
            for dependency in sorted(dependencies.get(name, ())):
                visit(dependency)
            temporary.remove(name)
            permanent.add(name)
            ordered.append(input_types[name])

        for name in sorted(input_types):
            visit(name)
        return ordered

    def _validate(
        self,
        operations: list[tuple[OperationDefinitionNode, Path]],
        fragments: dict[str, FragmentDefinitionNode],
    ) -> None:
        planner = Planner(self.schema, fragments)
        planner._build_fragment_dependencies()
        fragment_order = planner._topological_fragment_order()
        errors: list[str] = []
        for operation, path in operations:
            assert operation.name is not None
            used_names = planner._transitive_fragment_closure(
                planner._direct_fragment_spreads(operation.selection_set)
            )
            missing = sorted(name for name in used_names if name not in fragments)
            if missing:
                errors.append(
                    f"{path}: operation '{operation.name.value}' uses unknown fragment(s): "
                    + ", ".join(missing)
                )
                continue
            definitions = [operation] + [
                fragments[name] for name in fragment_order if name in used_names
            ]
            document = DocumentNode(definitions=tuple(definitions))
            for error in validate(self.schema, document):
                errors.append(f"{path}: {error.message}")

        if errors:
            raise CodegenError("\n".join(errors))

    def _clean_operation_directory(self, directory: Path) -> None:
        if not directory.exists():
            return
        for path in directory.glob("*.h"):
            if not path.is_file():
                continue
            try:
                header = path.read_text(encoding="utf-8")[:256]
            except OSError:
                continue
            if "Auto-generated by the GraphQL C++ code generator" in header:
                path.unlink()

    @staticmethod
    def _render_common_header() -> str:
        return """// Auto-generated by the GraphQL C++ code generator.
// Do not edit this file manually.
#pragma once

#include <QJsonArray>
#include <QJsonObject>
#include <QJsonValue>
#include <QList>
#include <QString>
#include <optional>

namespace graphql::enums {
template <typename Enum>
struct EnumTraits;
}

namespace graphql {

struct ErrorLocation {
    int line = 0;
    int column = 0;
};

struct Error {
    QString message;
    QList<ErrorLocation> locations;
    QJsonValue path;
    QJsonObject extensions;

    static Error fromJson(const QJsonObject& json) {
        Error error;
        error.message = json.value(QStringLiteral("message")).toString();
        const QJsonValue locationsValue = json.value(QStringLiteral("locations"));
        if (locationsValue.isArray()) {
            for (const QJsonValue& locationValue : locationsValue.toArray()) {
                if (!locationValue.isObject()) {
                    continue;
                }
                const QJsonObject location = locationValue.toObject();
                error.locations.append(ErrorLocation{
                    location.value(QStringLiteral("line")).toInt(),
                    location.value(QStringLiteral("column")).toInt(),
                });
            }
        }
        error.path = json.value(QStringLiteral("path"));
        error.extensions = json.value(QStringLiteral("extensions")).toObject();
        return error;
    }
};

template <typename Enum>
inline std::optional<Enum> enumFromString(const QString& value) {
    return graphql::enums::EnumTraits<Enum>::fromString(value);
}

template <typename Enum>
inline QString enumToString(Enum value) {
    return graphql::enums::EnumTraits<Enum>::toString(value);
}

inline QString idFromJson(const QJsonValue& value) {
    if (value.isString()) {
        return value.toString();
    }
    if (value.isDouble()) {
        return QString::number(value.toDouble(), 'g', 17);
    }
    return QString();
}

inline QJsonValue toJsonValue(const QString& value) {
    return QJsonValue(value);
}

inline QJsonValue toJsonValue(int value) {
    return QJsonValue(value);
}

inline QJsonValue toJsonValue(double value) {
    return QJsonValue(value);
}

inline QJsonValue toJsonValue(bool value) {
    return QJsonValue(value);
}

inline QJsonValue toJsonValue(const QJsonValue& value) {
    return value;
}

} // namespace graphql
"""
