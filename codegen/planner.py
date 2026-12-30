from __future__ import annotations

from collections import OrderedDict
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Sequence

from graphql import (
    GraphQLField,
    GraphQLInputObjectType,
    GraphQLInterfaceType,
    GraphQLNonNull,
    GraphQLObjectType,
    GraphQLOutputType,
    GraphQLSchema,
    GraphQLString,
    GraphQLUnionType,
    Undefined,
    get_named_type,
    is_abstract_type,
    is_input_object_type,
    is_object_type,
    print_ast,
    type_from_ast,
    validate,
    value_from_ast,
)
from graphql.language import (
    DocumentNode,
    FieldNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    InlineFragmentNode,
    NameNode,
    OperationDefinitionNode,
    SelectionSetNode,
    VariableDefinitionNode,
)

from cpp_utils import NameAllocator, cpp_member_name, cpp_type_name
from models import (
    AbstractPlan,
    AlternativePlan,
    CodegenError,
    CollectedFields,
    DiscoveredSpecialDocument,
    FieldPlan,
    FragmentPlan,
    FragmentRef,
    ObjectPlan,
    OperationPlan,
    SelectionPlan,
    SpecialOperationPlan,
    ValueFieldPlan,
)
from type_mapping import (
    build_input_type_plan,
    build_type_plan,
    python_value_to_cpp,
)

_RESERVED_TYPE_NAMES: frozenset[str] = frozenset(
    {
        "Variables",
        "Variable",
        "Data",
        "Response",
        "Builder",
        "Value",
        "fromJson",
        "toJson",
        "apply",
        "appendToJson",
        "typeName",
        "fragmentName",
        "operationName",
        "query",
        "placeholder",
        "typename_",
    }
)

_RESERVED_MEMBER_NAMES: frozenset[str] = frozenset(
    {
        "fromJson",
        "toJson",
        "toJsonBytes",
        "toRequestBody",
        "toRequestBodyBytes",
        "apply",
        "appendToJson",
        "typeName",
        "fragmentName",
        "operationName",
        "query",
        "placeholder",
        "typename_",
        "variables",
        "builtQuery",
    }
)


def _has_conditional_directive(node: FieldNode | InlineFragmentNode | FragmentSpreadNode) -> bool:
    if not node.directives:
        return False
    return any(d.name.value in ("include", "skip") for d in node.directives)


def _does_fragment_type_apply(
    schema: GraphQLSchema,
    object_type: GraphQLObjectType,
    condition_type: GraphQLObjectType | GraphQLInterfaceType | GraphQLUnionType | None,
) -> bool:
    if condition_type is None:
        return True
    if condition_type == object_type:
        return True
    if is_abstract_type(condition_type):
        return schema.is_sub_type(condition_type, object_type)
    return False


def sorted_input_types(schema: GraphQLSchema) -> list[GraphQLInputObjectType]:
    """Topologically sort all GraphQL input object types in the schema."""
    input_types: dict[str, GraphQLInputObjectType] = {
        gql_type.name: gql_type
        for gql_type in schema.type_map.values()
        if not gql_type.name.startswith("__") and is_input_object_type(gql_type)
    }

    dependencies: dict[str, set[str]] = {}
    for name, input_type in input_types.items():
        dependencies[name] = {
            get_named_type(f.type).name
            for f in input_type.fields.values()
            if is_input_object_type(get_named_type(f.type))
        }

    temporary: set[str] = set()
    permanent: set[str] = set()
    ordered: list[GraphQLInputObjectType] = []

    def visit(name: str) -> None:
        if name in permanent:
            return
        if name in temporary:
            raise CodegenError(
                f"Recursive GraphQL input object types are not supported (cycle at '{name}')"
            )
        temporary.add(name)
        for dep in sorted(dependencies.get(name, ())):
            visit(dep)
        temporary.remove(name)
        permanent.add(name)
        ordered.append(input_types[name])

    for name in sorted(input_types):
        visit(name)
    return ordered


class Planner:
    """Validates GraphQL documents against the schema and builds typed C++ plans."""

    def __init__(
        self,
        schema: GraphQLSchema,
        fragments: dict[str, FragmentDefinitionNode],
    ) -> None:
        self.schema = schema
        self.fragments = fragments
        self.fragment_cpp_names: dict[str, str] = {}
        self._fragment_dependencies: dict[str, list[str]] = {}
        self._fragment_order: list[str] = []
        self._fragment_plans: dict[str, FragmentPlan] = {}
        self._build_fragment_order()

    # -- fragment dependency graph ---------------------------------------

    def _direct_fragment_spreads(self, selection_set: SelectionSetNode) -> list[str]:
        spreads: list[str] = []
        seen: set[str] = set()

        def walk(ss: SelectionSetNode) -> None:
            for sel in ss.selections:
                if isinstance(sel, FragmentSpreadNode):
                    name = sel.name.value
                    if name not in seen:
                        seen.add(name)
                        spreads.append(name)
                elif isinstance(sel, (FieldNode, InlineFragmentNode)) and sel.selection_set:
                    walk(sel.selection_set)

        walk(selection_set)
        return spreads

    def _build_fragment_order(self) -> None:
        for name, frag in self.fragments.items():
            self._fragment_dependencies[name] = self._direct_fragment_spreads(frag.selection_set)

        temporary: set[str] = set()
        permanent: set[str] = set()
        order: list[str] = []

        def visit(name: str) -> None:
            if name in permanent:
                return
            if name in temporary:
                raise CodegenError(f"Cyclic fragment spread involving '{name}'")
            if name not in self.fragments:
                return
            temporary.add(name)
            for dep in self._fragment_dependencies.get(name, ()):
                visit(dep)
            temporary.remove(name)
            permanent.add(name)
            order.append(name)

        for name in sorted(self.fragments):
            visit(name)

        self._fragment_order = order
        allocator = NameAllocator(_RESERVED_TYPE_NAMES)
        for name in self._fragment_order:
            self.fragment_cpp_names[name] = allocator.allocate(cpp_type_name(name))

    def transitive_fragment_closure(self, initial: Iterable[str]) -> set[str]:
        visited: set[str] = set()
        stack = list(initial)
        while stack:
            name = stack.pop()
            if name in visited:
                continue
            visited.add(name)
            for dep in self._fragment_dependencies.get(name, ()):
                if dep not in visited:
                    stack.append(dep)
        return visited

    # -- validation ------------------------------------------------------

    def validate_normal_operations(
        self,
        operations: Sequence[tuple[OperationDefinitionNode, Path]],
    ) -> None:
        errors: list[str] = []
        for op, path in operations:
            assert op.name is not None
            used = self.transitive_fragment_closure(
                self._direct_fragment_spreads(op.selection_set)
            )
            missing = sorted(name for name in used if name not in self.fragments)
            if missing:
                errors.append(
                    f"{path}: operation '{op.name.value}' references unknown fragment(s): "
                    + ", ".join(missing)
                )
                continue

            definitions = [op] + [
                self.fragments[name] for name in self._fragment_order if name in used
            ]
            document = DocumentNode(definitions=tuple(definitions))
            for err in validate(self.schema, document):
                errors.append(f"{path}: {err.message}")

        if errors:
            raise CodegenError("\n".join(errors))

    def validate_special_operations(
        self,
        specials: Sequence[DiscoveredSpecialDocument],
    ) -> None:
        errors: list[str] = []
        for item in specials:
            op = item.operation
            combined_frags = {**self.fragments, **item.local_fragments}
            direct = self._direct_fragment_spreads(op.selection_set)
            used: set[str] = set()
            stack = list(direct)
            while stack:
                name = stack.pop()
                if name in used:
                    continue
                used.add(name)
                if name in combined_frags:
                    for dep in self._direct_fragment_spreads(combined_frags[name].selection_set):
                        if dep not in used:
                            stack.append(dep)
            missing = sorted(name for name in used if name not in combined_frags)
            if missing:
                errors.append(
                    f"{item.source_path}: special operation references unknown fragment(s): "
                    + ", ".join(missing)
                )
                continue

            definitions = [op] + [combined_frags[name] for name in sorted(used)]
            document = DocumentNode(definitions=tuple(definitions))
            for err in validate(self.schema, document):
                errors.append(f"{item.source_path}: {err.message}")

        if errors:
            raise CodegenError("\n".join(errors))

    # -- selection type resolution ---------------------------------------

    def selection_cpp_type(self, plan: SelectionPlan) -> str:
        if isinstance(plan, FragmentRef):
            return f"graphql::fragments::{self.fragment_cpp_names[plan.name]}"
        return plan.cpp_name

    # -- fragment planning -----------------------------------------------

    def plan_fragments(self) -> list[FragmentPlan]:
        plans: list[FragmentPlan] = []
        for name in self._fragment_order:
            frag_def = self.fragments[name]
            cond_type = self.schema.get_type(frag_def.type_condition.name.value)
            if not (is_object_type(cond_type) or is_abstract_type(cond_type)):
                raise CodegenError(
                    f"Fragment '{name}' targets non-composite type '{frag_def.type_condition.name.value}'"
                )
            cpp_name = self.fragment_cpp_names[name]
            selection_plan = self._plan_selection(
                cond_type,
                frag_def.selection_set,
                cpp_name,
                enclosing_types=frozenset({cpp_name}),
                is_fragment=True,
                fragment_name=name,
            )
            frag_plan = FragmentPlan(
                name=name,
                cpp_name=cpp_name,
                condition_type=cond_type,
                definition=frag_def,
                plan=selection_plan,
            )
            self._fragment_plans[name] = frag_plan
            plans.append(frag_plan)
        return plans

    # -- operation planning ----------------------------------------------

    def _plan_operation(self, op: OperationDefinitionNode, source_path: Path) -> OperationPlan:
        assert op.name is not None
        op_name = op.name.value
        op_cpp_name = cpp_type_name(op_name)
        op_type_str = op.operation.value

        if op_type_str == "query":
            root_type = self.schema.query_type
        elif op_type_str == "mutation":
            root_type = self.schema.mutation_type
        elif op_type_str == "subscription":         # anilist doesn't have any subscriptions so this is not needed normally
            root_type = self.schema.subscription_type
        else:
            raise CodegenError(f"{source_path}: unsupported operation kind '{op_type_str}'")

        if root_type is None:
            raise CodegenError(f"{source_path}: schema has no root type for '{op_type_str}'")

        variables = self.plan_variables(op.variable_definitions or ())
        data_plan = self._plan_object(
            root_type,
            self._collect_fields(root_type, op.selection_set, conditional=False),
            "Data",
            enclosing_types=frozenset({op_cpp_name, "Data"}),
            is_fragment=False,
        )

        used_set = self.transitive_fragment_closure(
            self._direct_fragment_spreads(op.selection_set)
        )
        used_ordered = [name for name in self._fragment_order if name in used_set]

        document_str = self._build_operation_document(op, root_type, used_ordered)

        return OperationPlan(
            name=op_name,
            cpp_name=op_cpp_name,
            operation_type=op_type_str,
            source_path=source_path,
            definition=op,
            data_plan=data_plan,
            variables=variables,
            document=document_str,
            used_fragments=used_ordered,
        )

    def plan_special_operation(self, item: DiscoveredSpecialDocument) -> SpecialOperationPlan:
        op = item.operation
        assert op.name is not None
        op_name = op.name.value
        op_cpp_name = cpp_type_name(op_name)
        variables = self.plan_variables(op.variable_definitions or ())
        return SpecialOperationPlan(
            name=op_name,
            cpp_name=op_cpp_name,
            operation_type=op.operation.value,
            source_path=item.source_path,
            variables=variables,
            template_query=item.template_query,
            placeholder=item.placeholder,
            has_sibling_fields=item.has_sibling_fields,
        )

    # -- variable & input planning ---------------------------------------

    def plan_variables(
        self,
        var_defs: Sequence[VariableDefinitionNode],
    ) -> list[ValueFieldPlan]:
        allocator = NameAllocator(_RESERVED_MEMBER_NAMES)
        planned: list[ValueFieldPlan] = []
        for var_def in var_defs:
            gql_name = var_def.variable.name.value
            gql_type = type_from_ast(self.schema, var_def.type)
            if gql_type is None:
                raise CodegenError(f"Unknown GraphQL type for variable '${gql_name}'")
            type_plan = build_input_type_plan(gql_type)

            default_expr: str | None = None
            if var_def.default_value is not None:
                py_val = value_from_ast(var_def.default_value, gql_type)
                if py_val is not Undefined:
                    default_expr = python_value_to_cpp(py_val, gql_type)

            planned.append(
                ValueFieldPlan(
                    graphql_name=gql_name,
                    member_name=allocator.allocate(cpp_member_name(gql_name)),
                    type_plan=type_plan,
                    default_expr=default_expr,
                )
            )
        return planned

    def plan_input_fields(self, input_type: GraphQLInputObjectType) -> list[ValueFieldPlan]:
        allocator = NameAllocator(_RESERVED_MEMBER_NAMES)
        planned: list[ValueFieldPlan] = []
        for gql_name, input_field in input_type.fields.items():
            type_plan = build_input_type_plan(input_field.type)
            default_expr: str | None = None
            if input_field.default_value is not Undefined:
                default_expr = python_value_to_cpp(input_field.default_value, input_field.type)
            planned.append(
                ValueFieldPlan(
                    graphql_name=gql_name,
                    member_name=allocator.allocate(cpp_member_name(gql_name)),
                    type_plan=type_plan,
                    default_expr=default_expr,
                    description=input_field.description,
                    deprecation_reason=input_field.deprecation_reason,
                )
            )
        return planned

    # -- selection planning internals ------------------------------------

    def _collect_fields(
        self,
        object_type: GraphQLObjectType,
        selection_set: SelectionSetNode,
        *,
        conditional: bool,
        visited_fragments: set[str] | None = None,
    ) -> CollectedFields:
        collected = CollectedFields()
        if visited_fragments is None:
            visited_fragments = set()

        for sel in selection_set.selections:
            if isinstance(sel, FieldNode):
                field_name = sel.name.value
                response_key = sel.alias.value if sel.alias else field_name
                is_cond = conditional or _has_conditional_directive(sel)

                if field_name == "__typename" and sel.alias is None:
                    collected.typename = True
                    continue

                if field_name == "__typename":
                    field_def = GraphQLField(GraphQLNonNull(GraphQLString))
                else:
                    field_def = object_type.fields.get(field_name)
                    if field_def is None:
                        raise CodegenError(
                            f"Field '{field_name}' does not exist on GraphQL type '{object_type.name}'"
                        )

                existing = collected.fields.get(response_key)
                if existing is None:
                    selections = [sel.selection_set] if sel.selection_set is not None else []
                    collected.fields[response_key] = FieldPlan(
                        response_key=response_key,
                        field_name=field_name,
                        field_type=field_def.type,
                        field_def=field_def,
                        selections=selections,
                        conditional=is_cond,
                    )
                else:
                    existing.conditional = existing.conditional and is_cond
                    if sel.selection_set is not None:
                        existing.selections.append(sel.selection_set)

            elif isinstance(sel, InlineFragmentNode):
                cond_type = (
                    self.schema.get_type(sel.type_condition.name.value)
                    if sel.type_condition is not None
                    else None
                )
                if not _does_fragment_type_apply(self.schema, object_type, cond_type):
                    continue
                sub_cond = conditional or _has_conditional_directive(sel)
                sub = self._collect_fields(
                    object_type,
                    sel.selection_set,
                    conditional=sub_cond,
                    visited_fragments=set(visited_fragments),
                )
                self._merge_collected(collected, sub, include_fragments=not sub_cond)

            elif isinstance(sel, FragmentSpreadNode):
                frag_name = sel.name.value
                if frag_name in visited_fragments:
                    continue
                frag_def = self.fragments[frag_name]
                cond_type = self.schema.get_type(frag_def.type_condition.name.value)
                if not _does_fragment_type_apply(self.schema, object_type, cond_type):
                    continue
                sub_cond = conditional or _has_conditional_directive(sel)
                if not sub_cond and frag_name not in collected.fragments:
                    collected.fragments.append(frag_name)
                next_visited = set(visited_fragments)
                next_visited.add(frag_name)
                sub = self._collect_fields(
                    object_type,
                    frag_def.selection_set,
                    conditional=sub_cond,
                    visited_fragments=next_visited,
                )
                self._merge_collected(collected, sub, include_fragments=False)

        return collected

    @staticmethod
    def _merge_collected(
        target: CollectedFields,
        source: CollectedFields,
        *,
        include_fragments: bool,
    ) -> None:
        if source.typename:
            target.typename = True
        if include_fragments:
            for frag_name in source.fragments:
                if frag_name not in target.fragments:
                    target.fragments.append(frag_name)
        for key, field_plan in source.fields.items():
            existing = target.fields.get(key)
            if existing is None:
                target.fields[key] = field_plan
            else:
                existing.conditional = existing.conditional and field_plan.conditional
                existing.selections.extend(field_plan.selections)

    @staticmethod
    def _selection_set_from(field_plan: FieldPlan) -> SelectionSetNode | None:
        if not field_plan.selections:
            return None
        if len(field_plan.selections) == 1:
            return field_plan.selections[0]
        merged = []
        for ss in field_plan.selections:
            merged.extend(ss.selections)
        return SelectionSetNode(selections=tuple(merged))

    def _exact_fragment_reference(
        self,
        named_type: GraphQLObjectType | GraphQLInterfaceType | GraphQLUnionType,
        selection_set: SelectionSetNode,
    ) -> str | None:
        if len(selection_set.selections) != 1:
            return None
        sel = selection_set.selections[0]
        if not isinstance(sel, FragmentSpreadNode) or _has_conditional_directive(sel):
            return None
        frag_name = sel.name.value
        frag_def = self.fragments.get(frag_name)
        if frag_def is None:
            return None
        cond_type = self.schema.get_type(frag_def.type_condition.name.value)
        if cond_type != named_type:
            return None
        if frag_name not in self._fragment_plans:
            return None
        return frag_name

    def _fragment_collected_for(
        self,
        frag_name: str,
        object_type: GraphQLObjectType,
    ) -> CollectedFields | None:
        frag_plan = self._fragment_plans.get(frag_name)
        if frag_plan is None or not isinstance(frag_plan.plan, ObjectPlan):
            return None
        cond_type = self.schema.get_type(frag_plan.definition.type_condition.name.value)
        if not _does_fragment_type_apply(self.schema, object_type, cond_type):
            return None
        return self._collect_fields(
            object_type, frag_plan.definition.selection_set, conditional=False
        )

    def _selection_is_subset(
        self,
        first: FieldPlan,
        second: FieldPlan,
        parent_field_type: GraphQLOutputType,
    ) -> bool:
        first_ss = self._selection_set_from(first)
        second_ss = self._selection_set_from(second)
        if first_ss is None:
            return True
        if second_ss is None:
            return False

        named = get_named_type(parent_field_type)
        if is_object_type(named):
            first_fields = self._collect_fields(named, first_ss, conditional=False)
            second_fields = self._collect_fields(named, second_ss, conditional=False)
            if first_fields.typename and not second_fields.typename:
                return False
            for key, sub_first in first_fields.fields.items():
                sub_second = second_fields.fields.get(key)
                if sub_second is None:
                    return False
                if sub_first.conditional != sub_second.conditional:
                    return False
                if not self._selection_is_subset(sub_first, sub_second, sub_first.field_type):
                    return False
            return True

        if is_abstract_type(named):
            for possible in self.schema.get_possible_types(named):
                first_fields = self._collect_fields(possible, first_ss, conditional=False)
                second_fields = self._collect_fields(possible, second_ss, conditional=False)
                for key, sub_first in first_fields.fields.items():
                    sub_second = second_fields.fields.get(key)
                    if sub_second is None:
                        return False
                    if sub_first.conditional != sub_second.conditional:
                        return False
                    if not self._selection_is_subset(sub_first, sub_second, sub_first.field_type):
                        return False
            return True

        return False

    def _fields_are_equal(
        self,
        object_type: GraphQLObjectType,
        first: CollectedFields,
        second: CollectedFields,
    ) -> bool:
        if set(first.fields) != set(second.fields):
            return False
        for key in first.fields:
            f1 = first.fields[key]
            f2 = second.fields[key]
            if f1.conditional != f2.conditional:
                return False
            if not (
                self._selection_is_subset(f1, f2, f1.field_type)
                and self._selection_is_subset(f2, f1, f2.field_type)
            ):
                return False
        return True

    def _plan_selection(
        self,
        composite_type: GraphQLObjectType | GraphQLInterfaceType | GraphQLUnionType,
        selection_set: SelectionSetNode,
        cpp_name: str,
        *,
        enclosing_types: frozenset[str],
        is_fragment: bool = False,
        fragment_name: str | None = None,
    ) -> ObjectPlan | AbstractPlan:
        if is_object_type(composite_type):
            collected = self._collect_fields(composite_type, selection_set, conditional=False)
            return self._plan_object(
                composite_type,
                collected,
                cpp_name,
                enclosing_types=enclosing_types,
                is_fragment=is_fragment,
                fragment_name=fragment_name,
            )

        return self._plan_abstract(
            composite_type,
            selection_set,
            cpp_name,
            enclosing_types=enclosing_types,
            is_fragment=is_fragment,
            fragment_name=fragment_name,
        )

    def _plan_object(
        self,
        object_type: GraphQLObjectType,
        collected: CollectedFields,
        cpp_name: str,
        *,
        enclosing_types: frozenset[str],
        is_fragment: bool = False,
        fragment_name: str | None = None,
    ) -> ObjectPlan:
        base_names: list[str] = []
        base_fields: dict[str, dict[str, FieldPlan]] = {}
        fallback_to_flatten = False

        if not is_fragment and collected.fragments:
            base_names = list(dict.fromkeys(collected.fragments))
            for name in base_names:
                frag_collected = self._fragment_collected_for(name, object_type)
                if frag_collected is None:
                    fallback_to_flatten = True
                    break
                base_fields[name] = frag_collected.fields

        if base_names and not fallback_to_flatten:
            names = list(base_fields)
            for idx, first in enumerate(names):
                for second in names[idx + 1 :]:
                    if set(base_fields[first]) & set(base_fields[second]):
                        fallback_to_flatten = True
                        break
                if fallback_to_flatten:
                    break

        if base_names and not fallback_to_flatten:
            for key, own_field in collected.fields.items():
                for frag_name in base_names:
                    base_field = base_fields[frag_name].get(key)
                    if base_field is None:
                        continue
                    if own_field.conditional != base_field.conditional:
                        fallback_to_flatten = True
                        break
                    if not self._selection_is_subset(own_field, base_field, own_field.field_type):
                        fallback_to_flatten = True
                        break
                if fallback_to_flatten:
                    break

        if fallback_to_flatten:
            base_names = []

        inherited_member_names: set[str] = set()
        inherited_nested_types: set[str] = set()
        inherited_explicit_typename = False
        for frag_name in base_names:
            fplan = self._fragment_plans[frag_name].plan
            assert isinstance(fplan, ObjectPlan)
            inherited_explicit_typename = inherited_explicit_typename or fplan.explicit_typename
            for f in fplan.fields:
                inherited_member_names.add(f.member_name)
                if f.child is not None and not isinstance(f.child, FragmentRef):
                    inherited_nested_types.add(f.child.cpp_name)

        type_names = NameAllocator(
            _RESERVED_TYPE_NAMES | enclosing_types | inherited_nested_types | {cpp_name}
        )
        member_names = NameAllocator(_RESERVED_MEMBER_NAMES | inherited_member_names)

        own_fields: list[FieldPlan] = []
        for key, field_plan in collected.fields.items():
            covered = any(key in base_fields[b] for b in base_names)
            if not covered:
                own_fields.append(field_plan)

        for field_plan in own_fields:
            field_plan.member_name = member_names.allocate(
                cpp_member_name(field_plan.response_key)
            )
            selection_set = self._selection_set_from(field_plan)
            if selection_set is None:
                field_plan.child = None
                field_plan.type_plan = build_type_plan(
                    field_plan.field_type,
                    child=None,
                    conditional=field_plan.conditional,
                    selection_type_resolver=self.selection_cpp_type,
                )
                continue

            named_type = get_named_type(field_plan.field_type)
            frag_ref = self._exact_fragment_reference(named_type, selection_set)
            if frag_ref is not None:
                child_plan: SelectionPlan = FragmentRef(frag_ref)
            else:
                child_cpp_name = type_names.allocate(cpp_type_name(field_plan.response_key))
                child_plan = self._plan_selection(
                    named_type,
                    selection_set,
                    child_cpp_name,
                    enclosing_types=enclosing_types | {cpp_name, child_cpp_name},
                    is_fragment=False,
                )

            field_plan.child = child_plan
            field_plan.type_plan = build_type_plan(
                field_plan.field_type,
                child=child_plan,
                conditional=field_plan.conditional,
                selection_type_resolver=self.selection_cpp_type,
            )

        return ObjectPlan(
            cpp_name=cpp_name,
            graphql_type=object_type,
            fields=own_fields,
            inherited_fragments=base_names,
            explicit_typename=collected.typename and not inherited_explicit_typename,
            is_fragment=is_fragment,
            fragment_name=fragment_name,
        )

    def _plan_abstract(
        self,
        abstract_type: GraphQLInterfaceType | GraphQLUnionType,
        selection_set: SelectionSetNode,
        cpp_name: str,
        *,
        enclosing_types: frozenset[str],
        is_fragment: bool = False,
        fragment_name: str | None = None,
    ) -> AbstractPlan:
        type_names = NameAllocator(_RESERVED_TYPE_NAMES | enclosing_types | {cpp_name})
        alternatives: list[AlternativePlan] = []
        used_exact_fragments: set[str] = set()

        for possible_type in self.schema.get_possible_types(abstract_type):
            collected = self._collect_fields(possible_type, selection_set, conditional=False)
            if not collected.fields and not collected.typename:
                continue

            exact_fragment: str | None = None
            if len(collected.fragments) == 1:
                candidate = collected.fragments[0]
                frag_collected = self._fragment_collected_for(candidate, possible_type)
                if (
                    frag_collected is not None
                    and candidate not in used_exact_fragments
                    and self._fields_are_equal(possible_type, collected, frag_collected)
                ):
                    exact_fragment = candidate
                    used_exact_fragments.add(candidate)

            if exact_fragment is not None:
                alternatives.append(
                    AlternativePlan(
                        graphql_type=possible_type,
                        cpp_name=None,
                        exact_fragment=exact_fragment,
                        plan=None,
                        response_keys=list(collected.fields.keys()),
                    )
                )
            else:
                alt_cpp_name = type_names.allocate(cpp_type_name(possible_type.name))
                alt_plan = self._plan_object(
                    possible_type,
                    collected,
                    alt_cpp_name,
                    enclosing_types=enclosing_types | {cpp_name, alt_cpp_name},
                    is_fragment=False,
                )
                alternatives.append(
                    AlternativePlan(
                        graphql_type=possible_type,
                        cpp_name=alt_cpp_name,
                        exact_fragment=None,
                        plan=alt_plan,
                        response_keys=list(collected.fields.keys()),
                    )
                )

        return AbstractPlan(
            cpp_name=cpp_name,
            graphql_type=abstract_type,
            alternatives=alternatives,
            is_fragment=is_fragment,
            fragment_name=fragment_name,
        )

    # -- query printing with auto-injected __typename --------------------

    def _inject_typenames(
        self,
        selection_set: SelectionSetNode,
        parent_type: GraphQLObjectType | GraphQLInterfaceType | GraphQLUnionType,
    ) -> SelectionSetNode:
        new_selections = []
        for sel in selection_set.selections:
            if isinstance(sel, FieldNode):
                if sel.selection_set is None:
                    new_selections.append(sel)
                    continue
                field_def = (
                    parent_type.fields.get(sel.name.value)
                    if hasattr(parent_type, "fields")
                    else None
                )
                if field_def is None:
                    new_selections.append(sel)
                    continue
                child_named = get_named_type(field_def.type)
                if is_object_type(child_named) or is_abstract_type(child_named):
                    new_selections.append(
                        replace(
                            sel,
                            selection_set=self._inject_typenames(sel.selection_set, child_named),
                        )
                    )
                else:
                    new_selections.append(sel)
            elif isinstance(sel, InlineFragmentNode):
                cond_type = (
                    self.schema.get_type(sel.type_condition.name.value)
                    if sel.type_condition is not None
                    else parent_type
                )
                if cond_type is not None and (
                    is_object_type(cond_type) or is_abstract_type(cond_type)
                ):
                    new_selections.append(
                        replace(
                            sel,
                            selection_set=self._inject_typenames(sel.selection_set, cond_type),
                        )
                    )
                else:
                    new_selections.append(sel)
            else:
                new_selections.append(sel)

        if is_abstract_type(parent_type):
            already_has_typename = any(
                isinstance(s, FieldNode)
                and (s.alias.value if s.alias else s.name.value) == "__typename"
                for s in new_selections
            )
            if not already_has_typename:
                new_selections.insert(0, FieldNode(name=NameNode(value="__typename")))

        return SelectionSetNode(selections=tuple(new_selections))

    def _build_operation_document(
        self,
        op: OperationDefinitionNode,
        root_type: GraphQLObjectType,
        used_fragments: Sequence[str],
    ) -> str:
        cloned_op = replace(
            op,
            selection_set=self._inject_typenames(op.selection_set, root_type),
        )
        parts = [print_ast(cloned_op)]

        for frag_name in used_fragments:
            frag_def = self.fragments[frag_name]
            cond_type = self.schema.get_type(frag_def.type_condition.name.value)
            if cond_type is not None and (
                is_object_type(cond_type) or is_abstract_type(cond_type)
            ):
                cloned_frag = replace(
                    frag_def,
                    selection_set=self._inject_typenames(frag_def.selection_set, cond_type),
                )
            else:
                cloned_frag = frag_def
            parts.append(print_ast(cloned_frag))

        return "\n\n".join(parts)
