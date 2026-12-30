from __future__ import annotations

from cpp_renderer import CppRenderer
from cpp_utils import (
    AUTOGEN_BANNER,
    cpp_std_string_literal,
    pop_deprecated_warnings,
    push_deprecated_warnings,
    raw_string_literal,
)
from models import SpecialOperationPlan


class SpecialOperationRenderer:
    """Renders C++20/Qt6 headers for special designer-built GraphQL template operations."""

    def __init__(
        self,
        cpp_renderer: CppRenderer,
        *,
        emit_deprecated_attributes: bool = True,
    ) -> None:
        self.cpp_renderer = cpp_renderer
        self.emit_deprecated_attributes = emit_deprecated_attributes

    def render_special_header(self, plan: SpecialOperationPlan) -> str:
        empty_fallback = 'QString()' if plan.has_sibling_fields else 'QStringLiteral("__typename")'

        lines: list[str] = [
            AUTOGEN_BANNER,
            f"// Source: {plan.source_path.name}",
            "#pragma once",
            "",
            '#include "../GraphQLCommon.h"',
            '#include "../GraphQLEnums.h"',
            '#include "../GraphQLInputs.h"',
            "",
            "#include <QByteArray>",
            "#include <QJsonArray>",
            "#include <QJsonDocument>",
            "#include <QJsonObject>",
            "#include <QJsonValue>",
            "#include <QList>",
            "#include <QString>",
            "#include <QStringList>",
            "#include <QStringView>",
            "#include <concepts>",
            "#include <optional>",
            "#include <string_view>",
            "#include <type_traits>",
            "#include <utility>",
            "",
        ]
        if self.emit_deprecated_attributes:
            push_deprecated_warnings(lines)
            lines.append("")

        lines.extend(
            [
                "namespace graphql::special {",
                "",
                f"struct {plan.cpp_name} {{",
                f"    static constexpr std::string_view query = {raw_string_literal(plan.template_query)};",
                f"    static constexpr std::string_view placeholder = {cpp_std_string_literal(plan.placeholder)};",
                f"    static constexpr std::string_view typeName = {cpp_std_string_literal(plan.operation_type)};",
                f"    static constexpr std::string_view operationName = {cpp_std_string_literal(plan.name)};",
                "",
            ]
        )

        self.cpp_renderer.render_variables_struct(lines, plan.variables, indent=1)
        lines.extend(
            [
                "    using Variable = Variables;",
                "",
                "    struct Data {",
                "        QJsonObject data;",
                "",
                "        static Data fromJson(const QJsonObject& json) {",
                "            return Data{json};",
                "        }",
                "",
                "        QJsonObject toJson() const {",
                "            return data;",
                "        }",
                "    };",
                "",
                "    using Response = graphql::Response<Data>;",
                "",
                "    struct Builder {",
                "        QStringList fields;",
                "        Variables variables{};",
                "",
                "        template <typename QStr>",
                "            requires std::same_as<std::remove_cvref_t<QStr>, QString> ||",
                "                     std::same_as<std::remove_cvref_t<QStr>, QStringView>",
                "        Builder& addField(QStr&& fieldSnippet) {",
                "            const QString trimmed = QStringView(fieldSnippet).trimmed().toString();",
                "            if (!trimmed.isEmpty() && !fields.contains(trimmed)) {",
                "                fields.append(trimmed);",
                "            }",
                "            return *this;",
                "        }",
                "",
                "        Builder& addField(std::string_view fieldSnippet) {",
                "            return addField(graphql::stringViewToQString(fieldSnippet));",
                "        }",
                "",
                "        Builder& addFields(const QStringList& fieldSnippets) {",
                "            for (const QString& snippet : fieldSnippets) {",
                "                addField(snippet);",
                "            }",
                "            return *this;",
                "        }",
                "",
                "        Builder& clearFields() {",
                "            fields.clear();",
                "            return *this;",
                "        }",
                "",
                "        Builder& setVariables(Variables vars) {",
                "            variables = std::move(vars);",
                "            return *this;",
                "        }",
                "",
                "        QString buildQuery() const {",
                "            QString result = graphql::stringViewToQString(query);",
                "            const QString target = graphql::stringViewToQString(placeholder);",
                f"            const QString replacement = fields.isEmpty() ? {empty_fallback} : fields.join(QLatin1Char('\\n'));",
                "            result.replace(target, replacement);",
                "            return result;",
                "        }",
                "",
                f"        {plan.cpp_name} build() const {{",
                f"            {plan.cpp_name} op;",
                "            op.variables = variables;",
                "            op.builtQuery = buildQuery();",
                "            return op;",
                "        }",
                "",
                "        QJsonObject toJson() const {",
                "            return build().toJson();",
                "        }",
                "",
                "        QByteArray toJsonBytes() const {",
                "            return build().toJsonBytes();",
                "        }",
                "    };",
                "",
                "    Variables variables{};",
                "    QString builtQuery;",
                "",
                "    static Builder builder() {",
                "        return Builder{};",
                "    }",
                "",
                "    QString effectiveQuery() const {",
                "        if (!builtQuery.isEmpty()) {",
                "            return builtQuery;",
                "        }",
                "        QString result = graphql::stringViewToQString(query);",
                f"        result.replace(graphql::stringViewToQString(placeholder), {empty_fallback});",
                "        return result;",
                "    }",
                "",
                "    QJsonObject toJson() const {",
                "        QJsonObject body;",
                '        body.insert(QStringLiteral("query"), effectiveQuery());',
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
                f"static_assert(graphql::SpecialGraphQLOperation<{plan.cpp_name}>);",
                "",
                "} // namespace graphql::special",
            ]
        )

        if self.emit_deprecated_attributes:
            lines.append("")
            pop_deprecated_warnings(lines)
        lines.append("")
        return "\n".join(lines)
