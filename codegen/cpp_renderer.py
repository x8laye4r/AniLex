from __future__ import annotations

from pathlib import Path
from typing import Sequence

from graphql import (
    GraphQLInputObjectType,
    is_enum_type,
    is_input_object_type,
    is_scalar_type,
)

from cpp_utils import (
    AUTOGEN_BANNER,
    NameAllocator,
    append_doc_comment,
    cpp_identifier,
    cpp_member_name,
    cpp_qstring_literal,
    cpp_std_string_literal,
    cpp_type_name,
    deprecated_attribute,
    pop_deprecated_warnings,
    push_deprecated_warnings,
    raw_string_literal,
)
from models import (
    AbstractPlan,
    AlternativePlan,
    CodegenError,
    FieldPlan,
    FragmentPlan,
    FragmentRef,
    ObjectPlan,
    OperationPlan,
    SelectionPlan,
    TypePlan,
    ValueFieldPlan,
)
from planner import Planner
from type_mapping import scalar_info


class CppRenderer:
    """Renders C++20/Qt6 headers for common runtime types, inputs, fragments, and operations."""

    def __init__(
        self,
        planner: Planner,
        *,
        emit_descriptions: bool = True,
        emit_deprecated_attributes: bool = True,
    ) -> None:
        self.planner = planner
        self.emit_descriptions = emit_descriptions
        self.emit_deprecated_attributes = emit_deprecated_attributes

    @staticmethod
    def _append(lines: list[str], indent: int, text: str = "") -> None:
        if text:
            lines.append("    " * indent + text)
        else:
            lines.append("")

    def _fragment_cpp(self, name: str) -> str:
        return f"graphql::fragments::{self.planner.fragment_cpp_names[name]}"

    def _alternative_type(self, alternative: AlternativePlan) -> str:
        if alternative.exact_fragment is not None:
            return self._fragment_cpp(alternative.exact_fragment)
        assert alternative.cpp_name is not None
        return alternative.cpp_name

    # -- GraphQLCommon.h -------------------------------------------------

    def render_common_header(self) -> str:
        return f"""{AUTOGEN_BANNER}
#pragma once

#include "GraphQLEnums.h"

#include <QByteArray>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonParseError>
#include <QJsonValue>
#include <QList>
#include <QString>
#include <QStringList>
#include <QStringView>
#include <concepts>
#include <optional>
#include <string_view>
#include <type_traits>
#include <utility>

namespace graphql {{

using graphql::enums::GraphQLEnum;

inline QString stringViewToQString(std::string_view sv) {{
    return QString::fromUtf8(sv.data(), static_cast<qsizetype>(sv.size()));
}}

template <GraphQLEnum Enum>
constexpr inline std::string_view enumToStringView(Enum value) noexcept {{
    return graphql::enums::toString(value);
}}

template <GraphQLEnum Enum>
inline QString enumToString(Enum value) {{
    return graphql::enums::toQString(value);
}}

template <GraphQLEnum Enum>
constexpr inline std::optional<Enum> enumFromString(std::string_view value) noexcept {{
    return graphql::enums::fromString<Enum>(value);
}}

template <GraphQLEnum Enum, typename QStr>
    requires std::same_as<std::remove_cvref_t<QStr>, QString> ||
             std::same_as<std::remove_cvref_t<QStr>, QStringView>
inline std::optional<Enum> enumFromString(QStr&& value) {{
    return graphql::enums::fromString<Enum>(std::forward<QStr>(value));
}}

inline QString idFromJson(const QJsonValue& value) {{
    if (value.isString()) {{
        return value.toString();
    }}
    if (value.isDouble()) {{
        return QString::number(value.toDouble(), 'g', 17);
    }}
    return QString();
}}

inline QJsonValue toJsonValue(const QString& value) {{
    return QJsonValue(value);
}}

inline QJsonValue toJsonValue(int value) {{
    return QJsonValue(value);
}}

inline QJsonValue toJsonValue(double value) {{
    return QJsonValue(value);
}}

inline QJsonValue toJsonValue(bool value) {{
    return QJsonValue(value);
}}

inline QJsonValue toJsonValue(const QJsonValue& value) {{
    return value;
}}

struct ErrorLocation {{
    int line = 0;
    int column = 0;

    static ErrorLocation fromJson(const QJsonObject& json) {{
        return ErrorLocation{{
            json.value(QStringLiteral("line")).toInt(),
            json.value(QStringLiteral("column")).toInt(),
        }};
    }}

    QJsonObject toJson() const {{
        QJsonObject json;
        json.insert(QStringLiteral("line"), line);
        json.insert(QStringLiteral("column"), column);
        return json;
    }}
}};

struct Error {{
    QString message;
    QList<ErrorLocation> locations;
    QJsonValue path;
    QJsonObject extensions;

    static Error fromJson(const QJsonObject& json) {{
        Error error;
        error.message = json.value(QStringLiteral("message")).toString();
        const QJsonValue locationsValue = json.value(QStringLiteral("locations"));
        if (locationsValue.isArray()) {{
            for (const QJsonValue& locVal : locationsValue.toArray()) {{
                if (locVal.isObject()) {{
                    error.locations.append(ErrorLocation::fromJson(locVal.toObject()));
                }}
            }}
        }}
        error.path = json.value(QStringLiteral("path"));
        const QJsonValue extVal = json.value(QStringLiteral("extensions"));
        if (extVal.isObject()) {{
            error.extensions = extVal.toObject();
        }}
        return error;
    }}

    QJsonObject toJson() const {{
        QJsonObject json;
        json.insert(QStringLiteral("message"), message);
        if (!locations.isEmpty()) {{
            QJsonArray arr;
            for (const ErrorLocation& loc : locations) {{
                arr.append(loc.toJson());
            }}
            json.insert(QStringLiteral("locations"), arr);
        }}
        if (!path.isUndefined() && !path.isNull()) {{
            json.insert(QStringLiteral("path"), path);
        }}
        if (!extensions.isEmpty()) {{
            json.insert(QStringLiteral("extensions"), extensions);
        }}
        return json;
    }}
}};

template <typename T>
concept GraphQLJsonParsable = requires(const QJsonObject& json) {{
    {{ T::fromJson(json) }} -> std::same_as<T>;
}};

template <typename T>
concept GraphQLJsonSerializable = requires(const T& value) {{
    {{ value.toJson() }} -> std::same_as<QJsonObject>;
}};

template <GraphQLJsonParsable DataType>
struct Response {{
    using Data = DataType;

    std::optional<DataType> data;
    QList<Error> errors;
    QJsonObject extensions;
    QString parseError;

    bool hasErrors() const noexcept {{
        return !errors.isEmpty() || !parseError.isEmpty();
    }}

    explicit operator bool() const noexcept {{
        return !hasErrors() && data.has_value();
    }}

    static Response fromJson(const QJsonObject& json) {{
        Response response;
        const QJsonValue dataValue = json.value(QStringLiteral("data"));
        if (dataValue.isObject()) {{
            response.data = DataType::fromJson(dataValue.toObject());
        }}
        const QJsonValue errorsValue = json.value(QStringLiteral("errors"));
        if (errorsValue.isArray()) {{
            for (const QJsonValue& errVal : errorsValue.toArray()) {{
                if (errVal.isObject()) {{
                    response.errors.append(Error::fromJson(errVal.toObject()));
                }}
            }}
        }}
        const QJsonValue extValue = json.value(QStringLiteral("extensions"));
        if (extValue.isObject()) {{
            response.extensions = extValue.toObject();
        }}
        return response;
    }}

    static Response fromJson(const QByteArray& payload) {{
        QJsonParseError jsonError{{}};
        const QJsonDocument doc = QJsonDocument::fromJson(payload, &jsonError);
        if (jsonError.error != QJsonParseError::NoError) {{
            Response response;
            response.parseError = jsonError.errorString();
            return response;
        }}
        if (!doc.isObject()) {{
            Response response;
            response.parseError = QStringLiteral("GraphQL response payload is not a JSON object");
            return response;
        }}
        return fromJson(doc.object());
    }}

    QJsonObject toJson() const
        requires GraphQLJsonSerializable<DataType>
    {{
        QJsonObject json;
        if (data.has_value()) {{
            json.insert(QStringLiteral("data"), data->toJson());
        }}
        if (!errors.isEmpty()) {{
            QJsonArray arr;
            for (const Error& err : errors) {{
                arr.append(err.toJson());
            }}
            json.insert(QStringLiteral("errors"), arr);
        }}
        if (!extensions.isEmpty()) {{
            json.insert(QStringLiteral("extensions"), extensions);
        }}
        return json;
    }}
}};

template <typename Op>
concept GraphQLOperation = requires(const Op& op, const QJsonObject& json, const QByteArray& bytes) {{
    typename Op::Variable;
    typename Op::Variables;
    typename Op::Data;
    typename Op::Response;
    requires GraphQLJsonSerializable<typename Op::Variables>;
    requires GraphQLJsonParsable<typename Op::Data>;
    {{ Op::query }} -> std::convertible_to<std::string_view>;
    {{ Op::typeName }} -> std::convertible_to<std::string_view>;
    {{ Op::operationName }} -> std::convertible_to<std::string_view>;
    {{ op.variables }} -> std::convertible_to<const typename Op::Variables&>;
    {{ op.toJson() }} -> std::same_as<QJsonObject>;
    {{ op.toJsonBytes() }} -> std::same_as<QByteArray>;
    {{ Op::fromJson(json) }} -> std::same_as<typename Op::Response>;
    {{ Op::fromJson(bytes) }} -> std::same_as<typename Op::Response>;
}};

template <typename Op>
concept SpecialGraphQLOperation = GraphQLOperation<Op> && requires(typename Op::Builder& b, const QString& f, const QStringList& fs) {{
    typename Op::Builder;
    {{ Op::placeholder }} -> std::convertible_to<std::string_view>;
    {{ Op::builder() }} -> std::same_as<typename Op::Builder>;
    {{ b.addField(f) }} -> std::same_as<typename Op::Builder&>;
    {{ b.addFields(fs) }} -> std::same_as<typename Op::Builder&>;
    {{ b.buildQuery() }} -> std::same_as<QString>;
    {{ b.build() }} -> std::same_as<Op>;
    {{ b.toJson() }} -> std::same_as<QJsonObject>;
    {{ b.toJsonBytes() }} -> std::same_as<QByteArray>;
}};

}} // namespace graphql
"""

    # -- GraphQLInputs.h -------------------------------------------------

    def render_inputs_header(self, input_types: Sequence[GraphQLInputObjectType]) -> str:
        lines: list[str] = [
            AUTOGEN_BANNER,
            "#pragma once",
            "",
            '#include "GraphQLCommon.h"',
            '#include "GraphQLEnums.h"',
            "",
            "#include <QJsonArray>",
            "#include <QJsonObject>",
            "#include <QJsonValue>",
            "#include <QList>",
            "#include <QString>",
            "#include <optional>",
            "#include <string_view>",
            "",
        ]
        if self.emit_deprecated_attributes:
            push_deprecated_warnings(lines)
            lines.append("")

        lines.append("namespace graphql::inputs {")
        lines.append("")

        for input_type in input_types:
            cpp_name = cpp_identifier(input_type.name)
            fields = self.planner.plan_input_fields(input_type)
            append_doc_comment(
                lines,
                0,
                input_type.description,
                emit_descriptions=self.emit_descriptions,
            )
            lines.append(f"struct {cpp_name} {{")
            lines.append(
                f"    static constexpr std::string_view typeName = "
                f"{cpp_std_string_literal(input_type.name)};"
            )
            lines.append("")
            for vf in fields:
                self._render_value_member(lines, vf, indent=1)
            if fields:
                lines.append("")
            self._render_value_to_json(lines, fields, indent=1)
            lines.append("")
            self._render_value_from_json(lines, cpp_name, fields, indent=1)
            lines.append("};")
            lines.append("")

        lines.append("} // namespace graphql::inputs")
        if self.emit_deprecated_attributes:
            lines.append("")
            pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)

    # -- GraphQLFragments.h ----------------------------------------------

    def render_fragments_header(self, fragment_plans: Sequence[FragmentPlan]) -> str:
        lines: list[str] = [
            AUTOGEN_BANNER,
            "#pragma once",
            "",
            '#include "GraphQLCommon.h"',
            '#include "GraphQLEnums.h"',
            "",
            "#include <QJsonArray>",
            "#include <QJsonObject>",
            "#include <QJsonValue>",
            "#include <QList>",
            "#include <QString>",
            "#include <optional>",
            "#include <string_view>",
            "#include <type_traits>",
            "#include <variant>",
            "",
        ]
        if self.emit_deprecated_attributes:
            push_deprecated_warnings(lines)
            lines.append("")

        lines.append("namespace graphql::fragments {")
        lines.append("")
        for frag_plan in fragment_plans:
            if isinstance(frag_plan.plan, FragmentRef):
                raise CodegenError(f"Fragment '{frag_plan.name}' resolved to a bare FragmentRef")
            self._render_selection_plan(lines, frag_plan.plan, indent=0)
            lines.append("")

        lines.append("} // namespace graphql::fragments")
        if self.emit_deprecated_attributes:
            lines.append("")
            pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)

    # -- operations/<Op>.h -----------------------------------------------

    def render_operation_header(self, operation: OperationPlan) -> str:
        lines: list[str] = [
            AUTOGEN_BANNER,
            f"// Source: {operation.source_path.name}",
            "#pragma once",
            "",
            '#include "../GraphQLCommon.h"',
            '#include "../GraphQLEnums.h"',
            '#include "../GraphQLInputs.h"',
            '#include "../GraphQLFragments.h"',
            "",
            "#include <QByteArray>",
            "#include <QJsonArray>",
            "#include <QJsonDocument>",
            "#include <QJsonObject>",
            "#include <QJsonValue>",
            "#include <QList>",
            "#include <QString>",
            "#include <optional>",
            "#include <string_view>",
            "#include <type_traits>",
            "#include <variant>",
            "",
        ]
        if self.emit_deprecated_attributes:
            push_deprecated_warnings(lines)
            lines.append("")

        lines.append("namespace graphql::operations {")
        lines.append("")
        lines.append(f"struct {operation.cpp_name} {{")
        lines.append(
            f"    static constexpr std::string_view query = {raw_string_literal(operation.document)};"
        )
        lines.append(
            f"    static constexpr std::string_view typeName = "
            f"{cpp_std_string_literal(operation.operation_type)};"
        )
        lines.append(
            f"    static constexpr std::string_view operationName = "
            f"{cpp_std_string_literal(operation.name)};"
        )
        lines.append("")
        self.render_variables_struct(lines, operation.variables, indent=1)
        lines.append("    using Variable = Variables;")
        lines.append("")
        self._render_selection_plan(lines, operation.data_plan, indent=1)
        lines.append("")
        lines.append("    using Response = graphql::Response<Data>;")
        lines.append("")
        lines.append("    Variables variables{};")
        lines.append("")
        lines.extend(
            [
                "    QJsonObject toJson() const {",
                "        QJsonObject body;",
                '        body.insert(QStringLiteral("query"), graphql::stringViewToQString(query));',
                '        body.insert(QStringLiteral("operationName"), graphql::stringViewToQString(operationName));',
                '        body.insert(QStringLiteral("variables"), variables.toJson());',
                "        return body;",
                "    }",
                "",
                "    QByteArray toJsonBytes() const {",
                "        return QJsonDocument(toJson()).toJson(QJsonDocument::Compact);",
                "    }",
                "",
                "    QJsonObject toRequestBody() const { return toJson(); }",
                "    QByteArray toRequestBodyBytes() const { return toJsonBytes(); }",
                "",
                "    static Response fromJson(const QJsonObject& json) {",
                "        return Response::fromJson(json);",
                "    }",
                "",
                "    static Response fromJson(const QByteArray& payload) {",
                "        return Response::fromJson(payload);",
                "    }",
                "};",
                "",
                f"static_assert(graphql::GraphQLOperation<{operation.cpp_name}>);",
                "",
                "} // namespace graphql::operations",
            ]
        )

        if self.emit_deprecated_attributes:
            lines.append("")
            pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)

    # -- umbrella GraphQL.h ----------------------------------------------

    @staticmethod
    def render_umbrella_header(
        operation_headers: Sequence[Path],
        special_headers: Sequence[Path],
    ) -> str:
        lines: list[str] = [
            AUTOGEN_BANNER,
            "#pragma once",
            "",
            '#include "GraphQLCommon.h"',
            '#include "GraphQLEnums.h"',
            '#include "GraphQLInputs.h"',
            '#include "GraphQLFragments.h"',
            "",
        ]
        for header in operation_headers:
            lines.append(f'#include "operations/{header.name}"')
        if special_headers:
            lines.append("")
            for header in special_headers:
                lines.append(f'#include "special/{header.name}"')
        lines.append("")
        return "\n".join(lines)

    # -- shared Variables / Input rendering ------------------------------

    def render_variables_struct(
        self,
        lines: list[str],
        variables: Sequence[ValueFieldPlan],
        indent: int,
    ) -> None:
        self._append(lines, indent, "struct Variables {")
        for vf in variables:
            self._render_value_member(lines, vf, indent + 1)
        if variables:
            lines.append("")
        self._render_value_to_json(lines, variables, indent + 1)
        lines.append("")
        self._render_value_from_json(lines, "Variables", variables, indent + 1)
        self._append(lines, indent, "};")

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
        self,
        lines: list[str],
        value_field: ValueFieldPlan,
        indent: int,
    ) -> None:
        if value_field.member_name != value_field.graphql_name:
            self._append(
                lines,
                indent,
                f'// GraphQL name: "{value_field.graphql_name}"',
            )
        append_doc_comment(
            lines,
            indent,
            value_field.description,
            value_field.deprecation_reason,
            emit_descriptions=self.emit_descriptions,
        )
        attr = deprecated_attribute(
            value_field.deprecation_reason, emit=self.emit_deprecated_attributes
        )
        attr_prefix = f"{attr} " if attr else ""
        suffix = self._member_initializer(value_field.type_plan, value_field.default_expr)
        decl = f"{attr_prefix}{value_field.type_plan.cpp_type} {value_field.member_name}{suffix};"
        for line_idx, raw_line in enumerate(decl.splitlines()):
            self._append(lines, indent if line_idx == 0 else indent + 1, raw_line)

    def _render_value_to_json(
        self,
        lines: list[str],
        fields: Sequence[ValueFieldPlan],
        indent: int,
    ) -> None:
        if not fields:
            self._append(lines, indent, "QJsonObject toJson() const { return {}; }")
            return
        names = NameAllocator({"toJson", *(vf.member_name for vf in fields)})
        json_var = names.allocate("json")
        self._append(lines, indent, "QJsonObject toJson() const {")
        self._append(lines, indent + 1, f"QJsonObject {json_var};")
        for vf in fields:
            self._render_serialize_field(
                lines,
                vf.type_plan,
                vf.graphql_name,
                vf.member_name,
                json_var,
                indent + 1,
                names,
            )
        self._append(lines, indent + 1, f"return {json_var};")
        self._append(lines, indent, "}")

    def _render_value_from_json(
        self,
        lines: list[str],
        cpp_name: str,
        fields: Sequence[ValueFieldPlan],
        indent: int,
    ) -> None:
        if not fields:
            self._append(
                lines,
                indent,
                f"static {cpp_name} fromJson(const QJsonObject&) {{ return {{}}; }}",
            )
            return
        names = NameAllocator({"fromJson", "json", "out", *(vf.member_name for vf in fields)})
        self._append(lines, indent, f"static {cpp_name} fromJson(const QJsonObject& json) {{")
        self._append(lines, indent + 1, f"{cpp_name} out;")
        for vf in fields:
            self._render_parse_field(
                lines,
                vf.type_plan,
                vf.graphql_name,
                f"out.{vf.member_name}",
                indent + 1,
                names,
                clear_optional_on_null=vf.default_expr is not None,
            )
        self._append(lines, indent + 1, "return out;")
        self._append(lines, indent, "}")

    # -- selection plan rendering ----------------------------------------

    def _render_selection_plan(
        self,
        lines: list[str],
        plan: ObjectPlan | AbstractPlan,
        indent: int,
    ) -> None:
        if isinstance(plan, ObjectPlan):
            self._render_object_plan(lines, plan, indent)
        else:
            self._render_abstract_plan(lines, plan, indent)

    def _render_object_plan(
        self,
        lines: list[str],
        plan: ObjectPlan,
        indent: int,
    ) -> None:
        append_doc_comment(
            lines,
            indent,
            plan.graphql_type.description,
            emit_descriptions=self.emit_descriptions,
        )
        bases = ", ".join(self._fragment_cpp(name) for name in plan.inherited_fragments)
        header = f"struct {plan.cpp_name} : {bases} {{" if bases else f"struct {plan.cpp_name} {{"
        self._append(lines, indent, header)
        self._append(
            lines,
            indent + 1,
            f"static constexpr std::string_view typeName = "
            f"{cpp_std_string_literal(plan.graphql_type.name)};",
        )
        if plan.fragment_name is not None:
            self._append(
                lines,
                indent + 1,
                f"static constexpr std::string_view fragmentName = "
                f"{cpp_std_string_literal(plan.fragment_name)};",
            )
        lines.append("")

        for fp in plan.fields:
            if fp.child is not None and not isinstance(fp.child, FragmentRef):
                self._render_selection_plan(lines, fp.child, indent + 1)
                lines.append("")

        for fp in plan.fields:
            assert fp.type_plan is not None
            if fp.member_name != fp.response_key:
                self._append(lines, indent + 1, f'// JSON key: "{fp.response_key}"')
            append_doc_comment(
                lines,
                indent + 1,
                fp.field_def.description,
                fp.field_def.deprecation_reason,
                emit_descriptions=self.emit_descriptions,
            )
            attr = deprecated_attribute(
                fp.field_def.deprecation_reason, emit=self.emit_deprecated_attributes
            )
            attr_prefix = f"{attr} " if attr else ""
            suffix = self._member_initializer(fp.type_plan)
            self._append(
                lines,
                indent + 1,
                f"{attr_prefix}{fp.type_plan.cpp_type} {fp.member_name}{suffix};",
            )

        if plan.explicit_typename:
            self._append(lines, indent + 1, "QString typename_;")

        if plan.fields or plan.explicit_typename:
            lines.append("")

        self._render_object_methods(lines, plan, indent + 1)
        self._append(lines, indent, "};")

    def _render_object_methods(
        self,
        lines: list[str],
        plan: ObjectPlan,
        indent: int,
    ) -> None:
        # fromJson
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

        # apply
        has_apply_body = bool(plan.inherited_fragments or plan.explicit_typename or plan.fields)
        if not has_apply_body:
            self._append(
                lines,
                indent,
                f"static void apply(const QJsonObject&, {plan.cpp_name}&) {{}}",
            )
        else:
            names = NameAllocator({"json", "out", *(fp.member_name for fp in plan.fields)})
            self._append(
                lines,
                indent,
                f"static void apply(const QJsonObject& json, {plan.cpp_name}& out) {{",
            )
            for frag_name in plan.inherited_fragments:
                self._append(
                    lines,
                    indent + 1,
                    f"{self._fragment_cpp(frag_name)}::apply(json, out);",
                )
            if plan.explicit_typename:
                self._append(
                    lines,
                    indent + 1,
                    'out.typename_ = json.value(QStringLiteral("__typename")).toString();',
                )
            for fp in plan.fields:
                assert fp.type_plan is not None
                self._render_parse_field(
                    lines,
                    fp.type_plan,
                    fp.response_key,
                    f"out.{fp.member_name}",
                    indent + 1,
                    names,
                )
            self._append(lines, indent, "}")
        lines.append("")

        # appendToJson
        has_serialize_body = bool(plan.inherited_fragments or plan.explicit_typename or plan.fields)
        if not has_serialize_body:
            self._append(lines, indent, "void appendToJson(QJsonObject&) const {}")
        else:
            names = NameAllocator({"json", *(fp.member_name for fp in plan.fields)})
            json_param = names.allocate("json")
            self._append(lines, indent, f"void appendToJson(QJsonObject& {json_param}) const {{")
            for frag_name in plan.inherited_fragments:
                self._append(
                    lines,
                    indent + 1,
                    f"{self._fragment_cpp(frag_name)}::appendToJson({json_param});",
                )
            if plan.explicit_typename:
                self._append(lines, indent + 1, "if (!typename_.isEmpty()) {")
                self._append(
                    lines,
                    indent + 2,
                    f'{json_param}.insert(QStringLiteral("__typename"), typename_);',
                )
                self._append(lines, indent + 1, "}")
            for fp in plan.fields:
                assert fp.type_plan is not None
                self._render_serialize_field(
                    lines,
                    fp.type_plan,
                    fp.response_key,
                    fp.member_name,
                    json_param,
                    indent + 1,
                    names,
                )
            self._append(lines, indent, "}")
        lines.append("")

        # toJson
        self._append(lines, indent, "QJsonObject toJson() const {")
        self._append(lines, indent + 1, "QJsonObject json;")
        self._append(lines, indent + 1, "appendToJson(json);")
        self._append(lines, indent + 1, "return json;")
        self._append(lines, indent, "}")

    def _render_abstract_plan(
        self,
        lines: list[str],
        plan: AbstractPlan,
        indent: int,
    ) -> None:
        append_doc_comment(
            lines,
            indent,
            plan.graphql_type.description,
            emit_descriptions=self.emit_descriptions,
        )
        self._append(lines, indent, f"struct {plan.cpp_name} {{")
        self._append(
            lines,
            indent + 1,
            f"static constexpr std::string_view typeName = "
            f"{cpp_std_string_literal(plan.graphql_type.name)};",
        )
        if plan.fragment_name is not None:
            self._append(
                lines,
                indent + 1,
                f"static constexpr std::string_view fragmentName = "
                f"{cpp_std_string_literal(plan.fragment_name)};",
            )
        lines.append("")

        for alt in plan.alternatives:
            if alt.plan is not None:
                self._render_object_plan(lines, alt.plan, indent + 1)
                lines.append("")

        variant_types = ["std::monostate"] + [
            self._alternative_type(alt) for alt in plan.alternatives
        ]
        self._append(
            lines,
            indent + 1,
            f"using Value = std::variant<{', '.join(variant_types)}>;",
        )
        self._append(lines, indent + 1, "QString typename_;")
        self._append(lines, indent + 1, "Value value;")
        lines.append("")
        self._append(
            lines,
            indent + 1,
            "bool isUnknown() const noexcept { return std::holds_alternative<std::monostate>(value); }",
        )

        accessor_names = NameAllocator({"Unknown"})
        for alt in plan.alternatives:
            accessor = accessor_names.allocate(cpp_type_name(alt.graphql_type.name))
            alt_type = self._alternative_type(alt)
            self._append(
                lines,
                indent + 1,
                f"bool is{accessor}() const noexcept {{ return std::holds_alternative<{alt_type}>(value); }}",
            )
            self._append(
                lines,
                indent + 1,
                f"const {alt_type}* as{accessor}() const noexcept {{ return std::get_if<{alt_type}>(&value); }}",
            )
            self._append(
                lines,
                indent + 1,
                f"{alt_type}* as{accessor}() noexcept {{ return std::get_if<{alt_type}>(&value); }}",
            )

        lines.append("")
        self._append(
            lines,
            indent + 1,
            f"static {plan.cpp_name} fromJson(const QJsonObject& json) {{",
        )
        self._append(lines, indent + 2, f"{plan.cpp_name} out;")
        self._append(
            lines,
            indent + 2,
            'out.typename_ = json.value(QStringLiteral("__typename")).toString();',
        )
        for idx, alt in enumerate(plan.alternatives):
            branch = "if" if idx == 0 else "} else if"
            alt_type = self._alternative_type(alt)
            self._append(
                lines,
                indent + 2,
                f"{branch} (out.typename_ == {cpp_qstring_literal(alt.graphql_type.name)}) {{",
            )
            self._append(lines, indent + 3, f"out.value = {alt_type}::fromJson(json);")
        if plan.alternatives:
            self._append(lines, indent + 2, "}")
        self._append(lines, indent + 2, "return out;")
        self._append(lines, indent + 1, "}")
        lines.append("")

        self._append(lines, indent + 1, "QJsonObject toJson() const {")
        self._append(lines, indent + 2, "QJsonObject json;")
        self._append(lines, indent + 2, "std::visit([&json](const auto& alt) {")
        self._append(lines, indent + 3, "using T = std::decay_t<decltype(alt)>;")
        self._append(lines, indent + 3, "if constexpr (!std::is_same_v<T, std::monostate>) {")
        self._append(lines, indent + 4, "json = alt.toJson();")
        self._append(
            lines,
            indent + 4,
            'json.insert(QStringLiteral("__typename"), graphql::stringViewToQString(T::typeName));',
        )
        self._append(lines, indent + 3, "}")
        self._append(lines, indent + 2, "}, value);")
        self._append(
            lines,
            indent + 2,
            'if (!typename_.isEmpty() && !json.contains(QStringLiteral("__typename"))) {',
        )
        self._append(lines, indent + 3, 'json.insert(QStringLiteral("__typename"), typename_);')
        self._append(lines, indent + 2, "}")
        self._append(lines, indent + 2, "return json;")
        self._append(lines, indent + 1, "}")
        self._append(lines, indent, "};")

    # -- recursive JSON parse / serialize helpers ------------------------

    def _render_parse_field(
        self,
        lines: list[str],
        type_plan: TypePlan,
        json_key: str,
        member_expr: str,
        indent: int,
        names: NameAllocator,
        *,
        clear_optional_on_null: bool = False,
    ) -> None:
        key_lit = cpp_qstring_literal(json_key)
        self._append(lines, indent, "{")
        val_var = names.allocate("jsonValue")
        self._append(lines, indent + 1, f"const QJsonValue {val_var} = json.value({key_lit});")

        if type_plan.is_json:
            self._append(lines, indent + 1, f"if (!{val_var}.isUndefined()) {{")
            self._append(lines, indent + 2, f"{member_expr} = {val_var};")
            self._append(lines, indent + 1, "}")
            self._append(lines, indent, "}")
            return

        if clear_optional_on_null and type_plan.optional:
            self._append(lines, indent + 1, f"if ({val_var}.isNull()) {{")
            self._append(lines, indent + 2, f"{member_expr} = std::nullopt;")
            self._append(lines, indent + 1, f"}} else if (!{val_var}.isUndefined()) {{")
            self._emit_parse_value(lines, type_plan, val_var, member_expr, indent + 2, names)
            self._append(lines, indent + 1, "}")
        else:
            self._append(
                lines,
                indent + 1,
                f"if (!{val_var}.isUndefined() && !{val_var}.isNull()) {{",
            )
            self._emit_parse_value(lines, type_plan, val_var, member_expr, indent + 2, names)
            self._append(lines, indent + 1, "}")

        self._append(lines, indent, "}")

    def _emit_parse_value(
        self,
        lines: list[str],
        type_plan: TypePlan,
        source_var: str,
        target_expr: str,
        indent: int,
        names: NameAllocator,
    ) -> None:
        req = type_plan.required()

        if req.element is not None:
            self._append(lines, indent, f"if ({source_var}.isArray()) {{")
            list_var = names.allocate("items")
            item_var = names.allocate("item")
            self._append(lines, indent + 1, f"{req.cpp_type} {list_var};")
            self._append(
                lines,
                indent + 1,
                f"for (const QJsonValue& {item_var} : {source_var}.toArray()) {{",
            )
            if req.element.is_json:
                self._append(lines, indent + 2, f"{list_var}.append({item_var});")
            elif req.element.optional:
                self._append(
                    lines,
                    indent + 2,
                    f"if ({item_var}.isNull() || {item_var}.isUndefined()) {{",
                )
                self._append(lines, indent + 3, f"{list_var}.append(std::nullopt);")
                self._append(lines, indent + 2, "} else {")
                elem_var = names.allocate("elem")
                self._append(lines, indent + 3, f"{req.element.cpp_type} {elem_var};")
                self._emit_parse_value(lines, req.element, item_var, elem_var, indent + 3, names)
                self._append(lines, indent + 3, f"{list_var}.append(std::move({elem_var}));")
                self._append(lines, indent + 2, "}")
            else:
                self._append(
                    lines,
                    indent + 2,
                    f"if (!{item_var}.isNull() && !{item_var}.isUndefined()) {{",
                )
                elem_var = names.allocate("elem")
                self._append(lines, indent + 3, f"{req.element.cpp_type} {elem_var}{{}};")
                self._emit_parse_value(lines, req.element, item_var, elem_var, indent + 3, names)
                self._append(lines, indent + 3, f"{list_var}.append(std::move({elem_var}));")
                self._append(lines, indent + 2, "}")
            self._append(lines, indent + 1, "}")
            self._append(lines, indent + 1, f"{target_expr} = std::move({list_var});")
            self._append(lines, indent, "}")
            return

        if req.is_json:
            self._append(lines, indent, f"{target_expr} = {source_var};")
            return

        if is_scalar_type(req.named):
            _, parse_tpl, _ = scalar_info(req.named)
            self._append(lines, indent, f"{target_expr} = {parse_tpl.format(value=source_var)};")
            return

        if is_enum_type(req.named):
            parsed_var = names.allocate("parsed")
            self._append(
                lines,
                indent,
                f"if (const auto {parsed_var} = "
                f"graphql::enums::fromString<{req.cpp_type}>({source_var}.toString()); "
                f"{parsed_var}.has_value()) {{",
            )
            self._append(lines, indent + 1, f"{target_expr} = *{parsed_var};")
            self._append(lines, indent, "}")
            return

        if is_input_object_type(req.named) or req.child is not None:
            self._append(lines, indent, f"if ({source_var}.isObject()) {{")
            self._append(
                lines,
                indent + 1,
                f"{target_expr} = {req.cpp_type}::fromJson({source_var}.toObject());",
            )
            self._append(lines, indent, "}")
            return

        raise CodegenError(f"Unsupported type during JSON parse rendering: {req.cpp_type}")

    def _render_serialize_field(
        self,
        lines: list[str],
        type_plan: TypePlan,
        json_key: str,
        member_expr: str,
        json_var: str,
        indent: int,
        names: NameAllocator,
    ) -> None:
        key_lit = cpp_qstring_literal(json_key)

        if type_plan.is_json:
            self._append(lines, indent, f"if (!{member_expr}.isUndefined()) {{")
            self._append(lines, indent + 1, f"{json_var}.insert({key_lit}, {member_expr});")
            self._append(lines, indent, "}")
            return

        if type_plan.optional:
            self._append(lines, indent, f"if ({member_expr}.has_value()) {{")
            self._emit_insert_required(
                lines,
                type_plan.required(),
                f"*{member_expr}",
                json_var,
                key_lit,
                indent + 1,
                names,
            )
            self._append(lines, indent, "}")
            return

        self._emit_insert_required(
            lines,
            type_plan,
            member_expr,
            json_var,
            key_lit,
            indent,
            names,
        )

    def _emit_insert_required(
        self,
        lines: list[str],
        req: TypePlan,
        value_expr: str,
        json_var: str,
        key_lit: str,
        indent: int,
        names: NameAllocator,
    ) -> None:
        if req.element is not None:
            arr_var = self._emit_serialize_array(lines, req, value_expr, indent, names)
            self._append(lines, indent, f"{json_var}.insert({key_lit}, {arr_var});")
            return

        expr = self._serialize_scalar_or_object_expr(req, value_expr)
        self._append(lines, indent, f"{json_var}.insert({key_lit}, {expr});")

    def _emit_serialize_array(
        self,
        lines: list[str],
        list_plan: TypePlan,
        source_expr: str,
        indent: int,
        names: NameAllocator,
    ) -> str:
        assert list_plan.element is not None
        arr_var = names.allocate("arr")
        item_var = names.allocate("item")
        self._append(lines, indent, f"QJsonArray {arr_var};")
        self._append(lines, indent, f"for (const auto& {item_var} : {source_expr}) {{")

        elem = list_plan.element
        if elem.is_json:
            self._append(
                lines,
                indent + 1,
                f"{arr_var}.append({item_var}.isUndefined() ? QJsonValue(QJsonValue::Null) : {item_var});",
            )
        elif elem.optional:
            self._append(lines, indent + 1, f"if (!{item_var}.has_value()) {{")
            self._append(lines, indent + 2, f"{arr_var}.append(QJsonValue::Null);")
            self._append(lines, indent + 1, "} else {")
            self._emit_append_required(
                lines, elem.required(), f"*{item_var}", arr_var, indent + 2, names
            )
            self._append(lines, indent + 1, "}")
        else:
            self._emit_append_required(lines, elem, item_var, arr_var, indent + 1, names)

        self._append(lines, indent, "}")
        return arr_var

    def _emit_append_required(
        self,
        lines: list[str],
        req: TypePlan,
        value_expr: str,
        arr_var: str,
        indent: int,
        names: NameAllocator,
    ) -> None:
        if req.element is not None:
            nested_arr = self._emit_serialize_array(lines, req, value_expr, indent, names)
            self._append(lines, indent, f"{arr_var}.append({nested_arr});")
            return
        expr = self._serialize_scalar_or_object_expr(req, value_expr)
        self._append(lines, indent, f"{arr_var}.append({expr});")

    @staticmethod
    def _serialize_scalar_or_object_expr(req: TypePlan, value_expr: str) -> str:
        if req.is_json:
            return value_expr
        if is_scalar_type(req.named):
            return f"graphql::toJsonValue({value_expr})"
        if is_enum_type(req.named):
            return f"QJsonValue(graphql::enums::toQString({value_expr}))"
        if is_input_object_type(req.named) or req.child is not None:
            return f"QJsonValue(({value_expr}).toJson())"
        raise CodegenError(f"Unsupported type during JSON serialization: {req.cpp_type}")
