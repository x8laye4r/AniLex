from __future__ import annotations

from pathlib import Path

from graphql import GraphQLSchema, is_enum_type

from cpp_utils import (
    AUTOGEN_BANNER,
    append_doc_comment,
    cpp_enum_value,
    cpp_identifier,
    cpp_std_string_literal,
    deprecated_attribute,
    pop_deprecated_warnings,
    push_deprecated_warnings,
)
from models import EnumInfo, EnumValueInfo


def enums_from_schema(schema: GraphQLSchema) -> list[EnumInfo]:
    """Collect all non-introspection GraphQL enums from the schema."""
    enums: list[EnumInfo] = []
    for name in sorted(schema.type_map):
        if name.startswith("__"):
            continue
        gql_type = schema.type_map[name]
        if not is_enum_type(gql_type):
            continue
        enums.append(
            EnumInfo(
                name=name,
                description=gql_type.description,
                values=[
                    EnumValueInfo(
                        name=val_name,
                        description=val.description,
                        deprecation_reason=val.deprecation_reason,
                    )
                    for val_name, val in gql_type.values.items()
                ],
            )
        )
    return enums


def render_enums_header(
    enums: list[EnumInfo],
    *,
    namespace: str = "graphql::enums",
    emit_descriptions: bool = True,
    emit_deprecated_attributes: bool = True,
) -> str:
    """Render GraphQLEnums.h with Q_NAMESPACE, Q_ENUM_NS, C++20 concepts & constexpr helpers."""
    lines: list[str] = [
        AUTOGEN_BANNER,
        "#pragma once",
        "",
        "#include <QByteArray>",
        "#include <QObject>",
        "#include <QString>",
        "#include <QStringView>",
        "#include <concepts>",
        "#include <cstddef>",
        "#include <optional>",
        "#include <string_view>",
        "#include <type_traits>",
        "",
        f"namespace {namespace} {{",
        "Q_NAMESPACE",
        "",
    ]

    for enum in enums:
        cpp_enum_name = cpp_identifier(enum.name)
        append_doc_comment(
            lines,
            0,
            enum.description,
            emit_descriptions=emit_descriptions,
        )
        lines.append(f"enum class {cpp_enum_name} {{")
        for idx, value in enumerate(enum.values):
            comma = "," if idx < len(enum.values) - 1 else ""
            cpp_val = cpp_enum_value(value.name)
            append_doc_comment(
                lines,
                1,
                value.description,
                value.deprecation_reason,
                emit_descriptions=emit_descriptions,
            )
            attr = deprecated_attribute(value.deprecation_reason, emit=emit_deprecated_attributes)
            attr_part = f" {attr}" if attr else ""
            lines.append(f"    {cpp_val}{attr_part}{comma}")
        lines.append("};")
        lines.append(f"Q_ENUM_NS({cpp_enum_name})")
        lines.append("")

    # Hide C++20 concepts / template traits from Qt's moc preprocessor while keeping them visible
    # to the C++20/23 compiler.
    lines.append("#ifndef Q_MOC_RUN")
    lines.append("")
    lines.append("template <typename T>")
    lines.append("struct EnumTraits {")
    lines.append("    static constexpr bool isSpecialized = false;")
    lines.append("};")
    lines.append("")

    if emit_deprecated_attributes:
        push_deprecated_warnings(lines)
        lines.append("")

    for enum in enums:
        cpp_enum_name = cpp_identifier(enum.name)
        lines.append("template <>")
        lines.append(f"struct EnumTraits<{cpp_enum_name}> {{")
        lines.append("    static constexpr bool isSpecialized = true;")
        lines.append(
            f"    static constexpr std::string_view typeName = {cpp_std_string_literal(enum.name)};"
        )
        lines.append("")
        lines.append(f"    static constexpr std::string_view toString({cpp_enum_name} value) noexcept {{")
        lines.append("        switch (value) {")
        for value in enum.values:
            cpp_val = cpp_enum_value(value.name)
            lines.append(
                f"            case {cpp_enum_name}::{cpp_val}: "
                f"return {cpp_std_string_literal(value.name)};"
            )
        lines.append("        }")
        lines.append("        return {};")
        lines.append("    }")
        lines.append("")
        lines.append(
            f"    static constexpr std::optional<{cpp_enum_name}> "
            "fromString(std::string_view value) noexcept {"
        )
        for value in enum.values:
            cpp_val = cpp_enum_value(value.name)
            lines.append(
                f"        if (value == {cpp_std_string_literal(value.name)}) "
                f"return {cpp_enum_name}::{cpp_val};"
            )
        lines.append("        return std::nullopt;")
        lines.append("    }")
        lines.append("};")
        lines.append("")

    if emit_deprecated_attributes:
        pop_deprecated_warnings(lines)
        lines.append("")

    lines.extend(
        [
            "template <typename T>",
            "concept GraphQLEnum = std::is_enum_v<T> && EnumTraits<T>::isSpecialized;",
            "",
            "template <GraphQLEnum Enum>",
            "constexpr inline std::string_view toString(Enum value) noexcept {",
            "    return EnumTraits<Enum>::toString(value);",
            "}",
            "",
            "template <GraphQLEnum Enum>",
            "constexpr inline std::optional<Enum> fromString(std::string_view value) noexcept {",
            "    return EnumTraits<Enum>::fromString(value);",
            "}",
            "",
            "template <GraphQLEnum Enum>",
            "inline QString toQString(Enum value) {",
            "    const std::string_view sv = toString(value);",
            "    return QString::fromUtf8(sv.data(), static_cast<qsizetype>(sv.size()));",
            "}",
            "",
            "// Constrained Qt string overload so narrow string literals unambiguously",
            "// resolve to the constexpr std::string_view overload above.",
            "template <GraphQLEnum Enum, typename QStr>",
            "    requires std::same_as<std::remove_cvref_t<QStr>, QString> ||",
            "             std::same_as<std::remove_cvref_t<QStr>, QStringView>",
            "inline std::optional<Enum> fromString(QStr&& value) {",
            "    const QByteArray utf8 = QStringView(value).toUtf8();",
            "    return EnumTraits<Enum>::fromString(",
            "        std::string_view(utf8.constData(), static_cast<std::size_t>(utf8.size()))",
            "    );",
            "}",
            "",
            "#endif // Q_MOC_RUN",
            "",
            f"}} // namespace {namespace}",
            "",
        ]
    )

    return "\n".join(lines)


def write_enums_header(
    schema: GraphQLSchema,
    output_path: Path,
    *,
    namespace: str = "graphql::enums",
    emit_descriptions: bool = True,
    emit_deprecated_attributes: bool = True,
) -> list[EnumInfo]:
    """Generate and write GraphQLEnums.h from the schema."""
    enums = enums_from_schema(schema)
    content = render_enums_header(
        enums,
        namespace=namespace,
        emit_descriptions=emit_descriptions,
        emit_deprecated_attributes=emit_deprecated_attributes,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return enums
