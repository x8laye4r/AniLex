from pathlib import Path
import sys

from graphql import build_schema

from enums_generate import enums_from_schema, generate_qt_enums
from graphql_codegen import CodegenError, GraphQLCodeGenerator
import os

print(os.getcwd())

SCHEMA_PATH = Path("../src/api/schema.graphql")
OPERATIONS_DIR = Path("../src/api/operations")
OUTPUT_DIR = Path("../include/generated")
EXCLUDED_DIRECTORIES = ("old_queries", "special")

# Set to False if type descriptions / deprecated attributes should not be emitted.
EMIT_TYPE_DESCRIPTIONS = True
EMIT_DEPRECATED_ATTRIBUTES = True


def main() -> int:
    if not SCHEMA_PATH.exists():
        print(f"Schema does not exist: {SCHEMA_PATH}", file=sys.stderr)
        return 1
    if not OPERATIONS_DIR.exists():
        print(f"Queries directory does not exist: {OPERATIONS_DIR}", file=sys.stderr)
        return 1

    schema_text = SCHEMA_PATH.read_text(encoding="utf-8")
    try:
        schema = build_schema(schema_text)
    except Exception as error:
        print(f"Failed to load schema: {error}", file=sys.stderr)
        return 1

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    try:
        enums = enums_from_schema(schema)
        generate_qt_enums(
            enums,
            namespace="graphql::enums",
            output_path=str(OUTPUT_DIR / "GraphQLEnums.h"),
            emit_deprecated_attributes=EMIT_DEPRECATED_ATTRIBUTES,
        )
    except Exception as error:
        print(f"Failed to generate enums: {error}", file=sys.stderr)
        return 1

    generator = GraphQLCodeGenerator(
        schema=schema,
        output_dir=OUTPUT_DIR,
        excluded_directories=EXCLUDED_DIRECTORIES,
        emit_type_descriptions=EMIT_TYPE_DESCRIPTIONS,
        emit_deprecated_attributes=EMIT_DEPRECATED_ATTRIBUTES,
    )

    try:
        result = generator.generate(OPERATIONS_DIR)
    except CodegenError as error:
        print(error, file=sys.stderr)
        return 1

    print(f"Generated {result.operation_count} operations and {result.fragment_count} fragments")
    for path in result.files:
        print(f"  {path}")
    print(f"  {OUTPUT_DIR / 'GraphQLEnums.h'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
