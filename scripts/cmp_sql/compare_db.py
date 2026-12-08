import re
import json
import sys
from collections import defaultdict
from typing import List, Dict, Tuple


def extract_table_fields_with_types(file_path: str) -> Dict[str, List[Tuple[str, str]]]:
    with open(file_path, 'r', encoding='utf-8') as file:
        sql_content = file.read()

    tables_fields = defaultdict(list)

    # Match full CREATE TABLE blocks
    create_table_blocks = re.findall(
        r'CREATE TABLE\s+(IF NOT EXISTS\s+)?([^\s(]+)\s*\((.*?)\);',
        sql_content,
        re.DOTALL | re.IGNORECASE
    )

    for _, table_name, columns_block in create_table_blocks:
        table_name = table_name.strip('"')
        lines = columns_block.strip().splitlines()

        for line in lines:
            line = line.strip().rstrip(',')

            # Skip constraints
            if line.upper().startswith(('CONSTRAINT', 'PRIMARY KEY', 'UNIQUE', 'FOREIGN KEY', 'CHECK')):
                continue

            # Match column name and datatype
            match = re.match(
                r'^"?(?P<column>\w+)"?\s+'
                r'(?P<datatype>[a-zA-Z0-9_\s]+'
                r'(?:\([0-9,\s]+\))?'
                r'(?:\s+without time zone|\s+with time zone)?'
                r'(?:\[\])?)',
                line,
                re.IGNORECASE
            )

            if match:
                column_name = match.group('column')
                data_type = match.group('datatype').strip().lower()
                tables_fields[table_name].append((column_name, data_type))

    return dict(tables_fields)


def compare_sql_schemas(schema1: Dict[str, List[Tuple[str, str]]],
                        schema2: Dict[str, List[Tuple[str, str]]]) -> Dict:
    diff = {
        "tables_only_in_db1": [],
        "tables_only_in_db2": [],
        "table_differences": {}
    }

    tables1 = set(schema1.keys())
    tables2 = set(schema2.keys())

    diff["tables_only_in_db1"] = sorted(tables1 - tables2)
    diff["tables_only_in_db2"] = sorted(tables2 - tables1)

    common_tables = tables1 & tables2

    for table in common_tables:
        fields1 = dict(schema1[table])
        fields2 = dict(schema2[table])

        fields1_keys = set(fields1.keys())
        fields2_keys = set(fields2.keys())

        added = sorted(fields2_keys - fields1_keys)
        removed = sorted(fields1_keys - fields2_keys)
        modified = sorted([
            f for f in fields1_keys & fields2_keys
            if fields1[f] != fields2[f]
        ])

        if added or removed or modified:
            diff["table_differences"][table] = {
                "fields_exist_in_db2_only": {f: fields2[f] for f in added},
                "fields_exist_in_db1_only": {f: fields1[f] for f in removed},
                "fields_exist_in_db1_and_db2_but_difference": {
                    f: {"data_type_in_db1": fields1[f], "data_type_in_db2": fields2[f]} for f in modified
                }
            }

    return diff


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print("Usage: python compare_db.py <backup1.sql> <backup2.sql>")
        sys.exit(1)

    file1 = sys.argv[1]
    file2 = sys.argv[2]

    schema1 = extract_table_fields_with_types(file1)
    schema2 = extract_table_fields_with_types(file2)

    differences = compare_sql_schemas(schema1, schema2)

    # Write to JSON
    output_path = 'schema_diff.json'
    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(differences, f, indent=2, ensure_ascii=False)

    print(f"\n✅ Schema differences written to {output_path}")

# Print results
# from pprint import pprint
# pprint(differences, sort_dicts=False)
