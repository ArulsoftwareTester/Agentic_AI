import re
content = open('src/mcp_server/nl_tools_registry.py', encoding='utf-8').read()

# Check click_button_or_text_or_breadcrumb's sample_code ending
idx = content.find("sample_code = '''", content.find('async def click_button_or_text_or_breadcrumb'))
# Find the closing quote
print(f'sample_code starts at pos {idx}')
print(f'Opening: {repr(content[idx:idx+30])}')

# Search for closing ''' or """
next_triple_single = content.find("'''", idx + 20)
next_triple_double = content.find('"""', idx + 20)
print(f'Next """ at pos {next_triple_double}: {repr(content[next_triple_double-20:next_triple_double+10])}')
print(f'Next \'\'\' at pos {next_triple_single}: {repr(content[next_triple_single-20:next_triple_single+10])}')

# Check audit_dom in playwright_tools.py
content2 = open('src/mcp_server/playwright_tools.py', encoding='utf-8').read()
idx2 = content2.find('sample_code = f"""import time')
if idx2 < 0:
    idx2 = content2.find('sample_code')
    print(f'\naudit_dom sample_code at pos {idx2}')
    print(f'Content: {repr(content2[idx2:idx2+200])}')
