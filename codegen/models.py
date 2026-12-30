from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from pathlib import Path

from graphql import (
    GraphQLField,
    GraphQLInterfaceType,
    GraphQLNamedType,
    GraphQLObjectType,
    GraphQLOutputType,
    GraphQLType,
    GraphQLUnionType,
)
from graphql.language import (
    FragmentDefinitionNode,
    OperationDefinitionNode,
    SelectionSetNode,
)


class CodegenError(Exception):
    """Raised when schema/document discovery, validation, or planning fails."""


@dataclass
class GenerationResult:
    files: list[Path] = field(default_factory=list)
    enum_count: int = 0
    input_count: int = 0
    fragment_count: int = 0
    operation_count: int = 0
    special_operation_count: int = 0


@dataclass(frozen=True)
class EnumValueInfo:
    name: str
    description: str | None
    deprecation_reason: str | None


@dataclass(frozen=True)
class EnumInfo:
    name: str
    description: str | None
    values: list[EnumValueInfo]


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


@dataclass(frozen=True)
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
    fragment_name: str | None = None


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
    is_fragment: bool = False
    fragment_name: str | None = None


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
    variables: list[ValueFieldPlan]
    document: str
    used_fragments: list[str]


@dataclass
class DiscoveredSpecialDocument:
    operation: OperationDefinitionNode
    source_path: Path
    template_query: str
    placeholder: str
    has_sibling_fields: bool
    local_fragments: dict[str, FragmentDefinitionNode] = field(default_factory=dict)


@dataclass
class SpecialOperationPlan:
    name: str
    cpp_name: str
    operation_type: str
    source_path: Path
    variables: list[ValueFieldPlan]
    template_query: str
    placeholder: str
    has_sibling_fields: bool
