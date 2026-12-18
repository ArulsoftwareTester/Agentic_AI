"""Diagnostic script to see all extracted sample_codes and their compile status."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from tests.conftest import extract_sample_codes_with_re, simulate_encode_custom_code, get_all_tool_files

DEFAULT_REPLACEMENTS = {
    "{label_placeholder}": "test_label",
    "{value_placeholder}": "test_value",
    "{label}": "test_label",
    "{value}": "test_value",
    "{title}": "test_title",
    "{menu_path}": "RECRUITMENT,Jobs",
    "{iconName}": "edit",
    "{index}": "1",
    "{action_type}": "click",
    "{check_type}": "exists",
    "{expected}": "true",
    "{moment}": "now",
    "{context_text}": "context",
    "{button_text}": "submit",
    "{option_list}": "option1,option2",
    "{file_name}": "test.txt",
    "{column_name}": "Name",
    "{column_value}": "John",
    "{text_length}": "10",
    "{direction}": "down",
    "{timeline}": "2024-01-01",
    "{source_timeline}": "2024-01-01",
    "{modified_timeline}": "2024-01-02",
    "{message}": "test message",
    "{large_file}": "0",
}

def apply_replacements(sample_code, replacements):
    for placeholder, value in replacements.items():
        sample_code = sample_code.replace(placeholder, value)
    return sample_code

print("=" * 80)
print("Diagnostic: All sample_codes extraction and compile status")
print("=" * 80)

all_entries = []
for file_path in get_all_tool_files():
    if not file_path.exists():
        continue
    print(f"\n--- File: {file_path.name} ---")
    codes = extract_sample_codes_with_re(file_path)
    for i, (tool_name, raw_code, context, replace_calls) in enumerate(codes):
        entry = {
            "tool_name": tool_name,
            "raw_code": raw_code,
            "context": context,
            "replace_calls": replace_calls,
            "file": file_path.name,
            "idx": len(all_entries),
        }
        all_entries.append(entry)
        print(f"  [{len(all_entries)-1}] {tool_name} ({context}) - replace_calls: {replace_calls}")

print(f"\n{'=' * 80}")
print(f"Total extracted: {len(all_entries)}")
print(f"{'=' * 80}")

print(f"\n{'=' * 80}")
print("Compile status for each sample_code:")
print(f"{'=' * 80}")

failed = []
passed = []
for entry in all_entries:
    idx = entry["idx"]
    tool_name = entry["tool_name"]
    raw_code = entry["raw_code"]
    context = entry["context"]

    processed = apply_replacements(raw_code, DEFAULT_REPLACEMENTS)
    full_code = simulate_encode_custom_code(processed)

    try:
        compile(full_code, f'<{context}>', 'exec')
        passed.append(entry)
        print(f"  [{idx}] PASS: {tool_name} ({context})")
    except SyntaxError as e:
        failed.append((entry, e))
        print(f"  [{idx}] FAIL: {tool_name} ({context})")
        print(f"       Error: {e.msg} (line {e.lineno})")
        print(f"       Line: {e.text}")
        # Print context lines
        lines = full_code.split('\n')
        if e.lineno:
            start = max(0, e.lineno - 3)
            end = min(len(lines), e.lineno + 2)
            for i in range(start, end):
                marker = ">>>" if i == e.lineno - 1 else "   "
                print(f"       {marker} L{i+1}: {lines[i]}")

print(f"\n{'=' * 80}")
print(f"Summary: {len(passed)} passed, {len(failed)} failed")
print(f"{'=' * 80}")

if failed:
    print(f"\nFailed tools:")
    for entry, e in failed:
        print(f"  - {entry['tool_name']} ({entry['context']}): {e.msg} (line {e.lineno})")
