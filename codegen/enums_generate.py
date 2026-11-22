from dataclasses import dataclass
from pathlib import Path

from graphql import GraphQLSchema, build_schema, is_enum_type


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


def enums_from_schema(schema: GraphQLSchema) -> list[EnumInfo]:
    """Collect enum metadata from the built GraphQL schema.

    Using the schema keeps descriptions and deprecation reasons consistent with
    the rest of the generator. Introspection enums (``__TypeKind`` etc.) are
    ignored because they are not part of the application API.
    """
    result: list[EnumInfo] = []

    for name, graphql_type in schema.type_map.items():
        if name.startswith("__") or not is_enum_type(graphql_type):
            continue

        result.append(
            EnumInfo(
                name=name,
                description=graphql_type.description,
                values=[
                    EnumValueInfo(
                        name=value_name,
                        description=value.description,
                        deprecation_reason=value.deprecation_reason,
                    )
                    for value_name, value in graphql_type.values.items()
                ],
            )
        )

    return result


def _cpp_enum_value(value: str) -> str:
    """GraphQL enum values are normally valid C++ identifiers, but keep this safe."""
    if value in {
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
    }:
        return value + "_"
    return value.replace("__", "_")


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


def _deprecated_attribute(reason: str | None) -> str:
    if not reason:
        return ""

    escaped = (
        reason.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
    )
    return f' [[deprecated("{escaped}")]]'


def generate_qt_enums(
        enums: list[EnumInfo],
        namespace: str = "graphql::enums",
        output_path: str = "include/generated/GraphQLEnums.h",
        *,
        emit_deprecated_attributes: bool = True,
) -> None:
    lines = [
        "#pragma once",
        "#include <QObject>",
        "#include <QString>",
        "#include <optional>",
        "",
        "/*",
        " * Auto Generated File via a python script",
        " * Do not Edit manually",
        " */",
        "",
        f"namespace {namespace} {{",
        "    Q_NAMESPACE",
        "",
    ]

    for enum in enums:
        _append_doc_comment(lines, 1, enum.description)
        lines.append(f"    enum class {enum.name} {{")
        for i, value in enumerate(enum.values):
            comma = "," if i < len(enum.values) - 1 else ""
            cpp_value = _cpp_enum_value(value.name)
            _append_doc_comment(
                lines,
                2,
                value.description,
                value.deprecation_reason,
            )
            attribute = (
                _deprecated_attribute(value.deprecation_reason)
                if emit_deprecated_attributes
                else ""
            )
            lines.append(f"        {cpp_value}{attribute}{comma}")

        lines.append("    };")
        lines.append(f"    Q_ENUM_NS({enum.name})")
        lines.append("")

    lines.append("    template <typename Enum>")
    lines.append("    struct EnumTraits;")
    lines.append("")

    lines.append("#if defined(__GNUC__) || defined(__clang__)")
    lines.append("#pragma GCC diagnostic push")
    lines.append("#pragma GCC diagnostic ignored \"-Wdeprecated-declarations\"")
    lines.append("#elif defined(_MSC_VER)")
    lines.append("#pragma warning(push)")
    lines.append("#pragma warning(disable: 4996)")
    lines.append("#endif")
    lines.append("")

    for enum in enums:
        lines.append("    template <>")
        lines.append(f"    struct EnumTraits<{enum.name}> {{")
        lines.append(f"        static std::optional<{enum.name}> fromString(const QString& value) {{")
        for value in enum.values:
            cpp_value = _cpp_enum_value(value.name)
            lines.append(
                f"            if (value == QStringLiteral(\"{value.name}\")) return {enum.name}::{cpp_value};"
            )
        lines.append("            return std::nullopt;")
        lines.append("        }")
        lines.append("")
        lines.append(f"        static QString toString({enum.name} value) {{")
        lines.append("            switch (value) {")
        for value in enum.values:
            cpp_value = _cpp_enum_value(value.name)
            lines.append(
                f"            case {enum.name}::{cpp_value}: return QStringLiteral(\"{value.name}\");"
            )
        lines.append("            }")
        lines.append("            return QString();")
        lines.append("        }")
        lines.append("    };")
        lines.append("")

    lines.append("#if defined(__GNUC__) || defined(__clang__)")
    lines.append("#pragma GCC diagnostic pop")
    lines.append("#elif defined(_MSC_VER)")
    lines.append("#pragma warning(pop)")
    lines.append("#endif")
    lines.append("")
    lines.append(f"}} // namespace {namespace}")

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    schema_path = Path("./schema.graphql")

    if not schema_path.exists():
        print("Schema does not exist!")
        return 1

    schema = build_schema(schema_path.read_text(encoding="utf-8"))
    generate_qt_enums(
        enums_from_schema(schema),
        namespace="graphql::enums",
        output_path=str("./include/generated/GraphQLEnums.h"),
    )
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
