with open(r'd:\Code\AI Testing Web\src\context\AppContext.tsx', 'r', encoding='utf-8') as f:
    content = f.read()

old_type = "'home' | 'suite' | 'library' | 'prd' | 'account' | 'terminology' | 'documentation' | 'mcp-guide' | 'context-capture' | 'cli' | 'new-project-online' | 'evolve-guide' | 'troubleshoot-sop' | 'how-it-works' | 'coach-once' | 'capability-insights' | 'tech-share'"
new_type = old_type + " | 'todo'"

content = content.replace(old_type, new_type)

with open(r'd:\Code\AI Testing Web\src\context\AppContext.tsx', 'w', encoding='utf-8') as f:
    f.write(content)

with open(r'd:\Code\AI Testing Web\src\pages\Todo\Todo.tsx', 'r', encoding='utf-8') as f:
    content = f.read()

content = content.replace("import { ReactNode } from 'react';", "import type { ReactNode } from 'react';")

with open(r'd:\Code\AI Testing Web\src\pages\Todo\Todo.tsx', 'w', encoding='utf-8') as f:
    f.write(content)

print('Done')
