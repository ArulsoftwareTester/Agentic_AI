/**
 * TS/TSX AST rule extractor — spec §2.1, §6.
 *
 * Uses @babel/parser + @babel/traverse (from frontend node_modules) to extract
 * business rules from event handlers and form validators in .tsx/.ts files.
 *
 * Output: JSON on stdout — { files: [{ path, handlers: [...], role_patterns: [...] }] }
 *
 * Rule extraction targets (spec §6):
 *   1. Event handlers (onClick, onSubmit, handleChange, handleXxx)
 *   2. Form validators (validate, checkXxx)
 *   3. if-else / switch / ternary inside handlers
 *   4. State transition conditions
 *
 * Usage:
 *   node ts_extractor.mjs <frontend_root> <project_src_path> [output_json_path]
 *
 * Where:
 *   frontend_root      = path to the frontend repo root (containing node_modules)
 *   project_src_path   = path to the src/ directory to scan
 *   output_json_path   = optional; if omitted, print to stdout
 *
 * Note: We use createRequire(frontend_root) to load Babel from the frontend's
 * node_modules, because ESM import resolution cannot find packages outside
 * the script's own directory tree.
 */
import { readFileSync, writeFileSync, readdirSync, statSync } from 'fs';
import { join, extname, relative, sep } from 'path';
import { createRequire } from 'module';

// First arg = frontend root (for node_modules resolution)
const frontendRoot = process.argv[2];
const rootDir = process.argv[3];
const outputPath = process.argv[4];

// Load Babel from the frontend's node_modules
const frontendRequire = createRequire(join(frontendRoot, 'package.json'));
const { parse } = frontendRequire('@babel/parser');
const _traverse = frontendRequire('@babel/traverse');
const traverse = _traverse.default || _traverse;

// ── File discovery ─────────────────────────────────────────────────────────

const EXCLUDE_DIRS = new Set([
  'node_modules', '.git', 'dist', 'build', 'coverage',
  '__tests__', '__mocks__', '__test__',
]);
const EXCLUDE_SUFFIXES = ['.d.ts', '.test.ts', '.test.tsx', '.spec.ts', '.spec.tsx',
                          '.stories.tsx', '.stories.ts'];

function shouldExclude(filePath) {
  const parts = filePath.split(sep);
  if (parts.some(p => EXCLUDE_DIRS.has(p))) return true;
  return EXCLUDE_SUFFIXES.some(suf => filePath.endsWith(suf));
}

function listTsFiles(rootDir) {
  const results = [];
  function walk(dir) {
    let entries;
    try { entries = readdirSync(dir); } catch { return; }
    for (const entry of entries) {
      const full = join(dir, entry);
      let st;
      try { st = statSync(full); } catch { continue; }
      if (st.isDirectory()) {
        walk(full);
      } else if (st.isFile()) {
        const ext = extname(entry);
        if ((ext === '.ts' || ext === '.tsx') && !shouldExclude(full)) {
          results.push(full);
        }
      }
    }
  }
  walk(rootDir);
  return results;
}

// ── Babel parse ────────────────────────────────────────────────────────────

function parseFile(filePath) {
  const code = readFileSync(filePath, 'utf-8');
  try {
    return parse(code, {
      sourceType: 'module',
      plugins: ['jsx', 'typescript', 'decorators-legacy', 'optionalChaining', 'nullishCoalescingOperator'],
      errorRecovery: true,
    });
  } catch (e) {
    return null;  // parse failure on one file should not abort the whole scan
  }
}

// ── Condition / action stringification ─────────────────────────────────────

function nodeToString(node, code) {
  if (!node) return '';
  // Use start/end to slice source — preserves original formatting
  if (node.start != null && node.end != null && code) {
    return code.slice(node.start, node.end).trim();
  }
  // Fallback: type-based
  return node.type || '';
}

function condToString(testNode, code) {
  if (!testNode) return 'default';
  return nodeToString(testNode, code);
}

function actionToString(consequentNode, code) {
  if (!consequentNode) return '';
  // BlockStatement → join statements
  if (consequentNode.type === 'BlockStatement') {
    return consequentNode.body.map(s => nodeToString(s, code)).filter(Boolean).join('; ');
  }
  return nodeToString(consequentNode, code);
}

// ── Handler detection ──────────────────────────────────────────────────────

const HANDLER_PATTERNS = [
  /^handle[A-Z]/,           // handleSubmit, handleClick
  /^on[A-Z]/,                // onClick, onSubmit (when defined as const)
  /^validate[A-Z]?/,         // validate, validateForm
  /^check[A-Z]/,             // checkPermission, checkStatus
  /^submit[A-Z]?/,           // submit, submitForm
];

function isHandlerName(name) {
  return HANDLER_PATTERNS.some(re => re.test(name));
}

function isEventHandlerProp(propName) {
  return /^on[A-Z]/.test(propName);  // onClick, onChange, onSubmit
}

// ── Rule extraction inside a handler body ──────────────────────────────────

function classifyRule(condition, action) {
  // Heuristics mapping condition/action text → (type, severity) hints.
  // Final type/severity assigned by Python side; this is just a hint.
  const c = (condition || '').toLowerCase();
  const a = (action || '').toLowerCase();

  // Permission/auth → api_guard + critical
  if (/\b(forbid|unauthorized|permission|role|admin)\b/.test(c) ||
      /\b(forbid|unauthorized)\b/.test(a)) {
    return { type_hint: 'api_guard', severity_hint: 'critical' };
  }
  // Validation (empty/required/too long/invalid format)
  if (/\b(required|empty|null|undefined|length\s*<|length\s*>|includes|match|test|valid|format)\b/.test(c) ||
      /\b(seterror|seterrors|return\s+false|throw|e\.preventdefault)\b/.test(a)) {
    return { type_hint: 'validation', severity_hint: 'major' };
  }
  // State transition (disabled/visible/loading)
  if (/\b(setstate|setloading|setdisabled|setvisible|navigate|setactive)\b/.test(a)) {
    return { type_hint: 'state_transition', severity_hint: 'major' };
  }
  // API call (post/get/put/delete/fetch/axios)
  if (/\b(api\.|axios|fetch|post|get|put|delete|create|update|remove)\b/.test(a)) {
    return { type_hint: 'business_logic', severity_hint: 'major' };
  }
  // Default: data display
  return { type_hint: 'data_display', severity_hint: 'minor' };
}

function extractIfRules(path, code, source_file, rules_out, rule_counter) {
  // path.node = IfStatement
  // We support nested if-else by recursing into alternate.
  const cond = condToString(path.node.test, code);
  const action = actionToString(path.node.consequent, code);
  const hints = classifyRule(cond, action);

  rule_counter.n += 1;
  rules_out.push({
    id: `R-${String(rule_counter.n).padStart(3, '0')}`,
    source_file,
    source_line: (path.node.loc && path.node.loc.start.line) || 0,
    condition: cond,
    action,
    type_hint: hints.type_hint,
    severity_hint: hints.severity_hint,
  });

  // Recurse into else / else-if
  if (path.node.alternate) {
    if (path.node.alternate.type === 'IfStatement') {
      // else if — recurse with same path API
      extractIfRules({ node: path.node.alternate }, code, source_file, rules_out, rule_counter);
    } else {
      // else block — emit a "default" rule
      const elseAction = actionToString(path.node.alternate, code);
      const elseHints = classifyRule('default', elseAction);
      rule_counter.n += 1;
      rules_out.push({
        id: `R-${String(rule_counter.n).padStart(3, '0')}`,
        source_file,
        source_line: (path.node.alternate.loc && path.node.alternate.loc.start.line) || 0,
        condition: 'default',
        action: elseAction,
        type_hint: elseHints.type_hint,
        severity_hint: elseHints.severity_hint,
      });
    }
  }
}

function extractSwitchRules(path, code, source_file, rules_out, rule_counter) {
  // path.node = SwitchStatement
  const disc = nodeToString(path.node.discriminant, code);
  for (const caseNode of path.node.cases) {
    const cond = caseNode.test ? `${disc} === ${nodeToString(caseNode.test, code)}` : 'default';
    const action = actionToString(caseNode.consequent && caseNode.consequent[0], code);
    const hints = classifyRule(cond, action);
    rule_counter.n += 1;
    rules_out.push({
      id: `R-${String(rule_counter.n).padStart(3, '0')}`,
      source_file,
      source_line: (caseNode.loc && caseNode.loc.start.line) || 0,
      condition: cond,
      action,
      type_hint: hints.type_hint,
      severity_hint: hints.severity_hint,
    });
  }
}

function extractTernaryRules(path, code, source_file, rules_out, rule_counter) {
  // path.node = ConditionalExpression (ternary)
  // Only extract if it has side effects (state/api calls), not pure renders
  const cond = condToString(path.node.test, code);
  const consequent = nodeToString(path.node.consequent, code);
  const alternate = nodeToString(path.node.alternate, code);
  // Skip pure JSX renders — they are role patterns, not business rules
  if (consequent.startsWith('<') || alternate.startsWith('<')) return;
  if (consequent.startsWith('(') && consequent.length < 30) return;

  const hints = classifyRule(cond, consequent);
  rule_counter.n += 1;
  rules_out.push({
    id: `R-${String(rule_counter.n).padStart(3, '0')}`,
    source_file,
    source_line: (path.node.loc && path.node.loc.start.line) || 0,
    condition: cond,
    action: consequent,
    type_hint: hints.type_hint,
    severity_hint: hints.severity_hint,
  });
}

// ── Role pattern extraction (spec §13.19.8) ────────────────────────────────

function extractRolePatterns(path, code, source_file, patterns_out) {
  const node = path.node;

  // Pattern 1: direct comparison — user.role === 'admin'
  if (node.type === 'BinaryExpression' &&
      (node.operator === '===' || node.operator === '!==') &&
      ((node.left.type === 'MemberExpression' &&
        node.left.property && node.left.property.name === 'role') ||
       (node.right.type === 'MemberExpression' &&
        node.right.property && node.right.property.name === 'role'))) {
    const roleNode = node.left.type === 'MemberExpression' && node.left.property && node.left.property.name === 'role' ? node.right : node.left;
    const role = roleNode.value || roleNode.name || '';
    patterns_out.push({
      kind: 'direct_compare',
      role: String(role),
      line: (node.loc && node.loc.start.line) || 0,
      source_file,
      context: nodeToString(node, code),
    });
  }

  // Pattern 4: permission function — hasPermission('delete')
  if (node.type === 'CallExpression') {
    const callee = node.callee;
    const calleeName = callee.type === 'Identifier' ? callee.name :
                       (callee.type === 'MemberExpression' && callee.property) ? callee.property.name : '';
    if (/^(has|can|is)Permission|hasAccess|canAccess|checkPermission$/i.test(calleeName)) {
      const permArg = node.arguments && node.arguments[0];
      const permission = permArg ? (permArg.value || permArg.name || '') : '';
      patterns_out.push({
        kind: 'permission_function',
        permission: String(permission),
        function_name: calleeName,
        line: (node.loc && node.loc.start.line) || 0,
        source_file,
      });
    }
  }

  // Pattern 5: HOC wrapper — <RequireRole role="admin">...</RequireRole>
  if (node.type === 'JSXElement' && node.openingElement) {
    const tagName = node.openingElement.name;
    if (tagName && tagName.type === 'JSXIdentifier' &&
        /^(RequireRole|RoleGuard|Authorized|WithPermission|Can|IfRole)$/i.test(tagName.name)) {
      const roleAttr = node.openingElement.attributes.find(
        a => a.type === 'JSXAttribute' && a.name && a.name.name === 'role'
      );
      const role = roleAttr && roleAttr.value ?
                   (roleAttr.value.value || (roleAttr.value.expression && roleAttr.value.expression.value) || '') : '';
      patterns_out.push({
        kind: 'hoc_wrapper',
        component: tagName.name,
        role: String(role),
        line: (node.loc && node.loc.start.line) || 0,
        source_file,
      });
    }
  }
}

// ── Per-file processing ────────────────────────────────────────────────────

function processFile(filePath, rootDir) {
  const ast = parseFile(filePath);
  if (!ast) return null;

  const code = readFileSync(filePath, 'utf-8');
  const relPath = relative(rootDir, filePath).split(sep).join('/');
  const handlers = [];
  const role_patterns = [];
  const rule_counter = { n: 0 };

  // Find handler functions (named function declarations, const arrow fns, etc.)
  traverse(ast, {
    FunctionDeclaration(path) {
      const name = path.node.id && path.node.id.name;
      if (name && isHandlerName(name)) {
        collectRulesInHandler(path, name, code, relPath, handlers, rule_counter);
      }
    },
    VariableDeclarator(path) {
      const name = path.node.id && path.node.id.name;
      if (name && isHandlerName(name) &&
          (path.node.init && (path.node.init.type === 'ArrowFunctionExpression' ||
                              path.node.init.type === 'FunctionExpression'))) {
        collectRulesInHandler(path, name, code, relPath, handlers, rule_counter);
      }
    },
    ObjectMethod(path) {
      const key = path.node.key && path.node.key.name;
      if (key && isEventHandlerProp(key)) {
        collectRulesInHandler(path, key, code, relPath, handlers, rule_counter);
      }
    },
    ClassMethod(path) {
      const key = path.node.key && path.node.key.name;
      if (key && isHandlerName(key)) {
        collectRulesInHandler(path, key, code, relPath, handlers, rule_counter);
      }
    },
    // Role patterns (collected regardless of handler context)
    BinaryExpression(path) { extractRolePatterns(path, code, relPath, role_patterns); },
    CallExpression(path) { extractRolePatterns(path, code, relPath, role_patterns); },
    JSXElement(path) { extractRolePatterns(path, code, relPath, role_patterns); },
    // Also collect ternary role patterns (Pattern 2): user.role === 'admin' ? <A/> : <B/>
    ConditionalExpression(path) {
      const test = path.node.test;
      if (test.type === 'BinaryExpression' &&
          test.operator === '===' &&
          ((test.left.type === 'MemberExpression' && test.left.property && test.left.property.name === 'role') ||
           (test.right.type === 'MemberExpression' && test.right.property && test.right.property.name === 'role'))) {
        const roleNode = test.left.type === 'MemberExpression' && test.left.property && test.left.property.name === 'role' ? test.right : test.left;
        const role = roleNode.value || '';
        const consequent = nodeToString(path.node.consequent, code);
        const alternate = nodeToString(path.node.alternate, code);
        role_patterns.push({
          kind: 'ternary_render',
          role: String(role),
          consequent,
          alternate,
          line: (path.node.loc && path.node.loc.start.line) || 0,
          source_file: relPath,
        });
      }
    },
    // Pattern 3: logical AND render — user.role === 'admin' && <Element/>
    LogicalExpression(path) {
      if (path.node.operator === '&&') {
        const test = path.node.test || path.node.left;
        if (test.type === 'BinaryExpression' &&
            test.operator === '===' &&
            ((test.left.type === 'MemberExpression' && test.left.property && test.left.property.name === 'role') ||
             (test.right.type === 'MemberExpression' && test.right.property && test.right.property.name === 'role'))) {
          const roleNode = test.left.type === 'MemberExpression' && test.left.property && test.left.property.name === 'role' ? test.right : test.left;
          const role = roleNode.value || '';
          const element = nodeToString(path.node.right, code);
          role_patterns.push({
            kind: 'logical_and_render',
            role: String(role),
            element,
            line: (path.node.loc && path.node.loc.start.line) || 0,
            source_file: relPath,
          });
        }
      }
    },
  });

  return { path: relPath, handlers, role_patterns };
}

function collectRulesInHandler(path, name, code, source_file, handlers_out, rule_counter) {
  const rules = [];
  const start_line = (path.node.loc && path.node.loc.start.line) || 0;

  // Walk descendants of this handler for if/switch/ternary
  path.traverse({
    IfStatement(ifPath) {
      // Only direct nested if-else, not from inner functions
      if (isWithinSameFunction(ifPath, path)) {
        extractIfRules(ifPath, code, source_file, rules, rule_counter);
      }
    },
    SwitchStatement(swPath) {
      if (isWithinSameFunction(swPath, path)) {
        extractSwitchRules(swPath, code, source_file, rules, rule_counter);
      }
    },
    ConditionalExpression(ternPath) {
      if (isWithinSameFunction(ternPath, path)) {
        extractTernaryRules(ternPath, code, source_file, rules, rule_counter);
      }
    },
  });

  handlers_out.push({ name, start_line, rules });
}

function isWithinSameFunction(innerPath, outerPath) {
  // Don't descend into nested functions — they have their own scope
  let cur = innerPath.parentPath;
  while (cur && cur !== outerPath) {
    if (cur.isFunction() && cur !== outerPath) return false;
    cur = cur.parentPath;
  }
  return true;
}

// ── Main ───────────────────────────────────────────────────────────────────

function main() {
  // Args already parsed at top of file: frontendRoot, rootDir, outputPath
  if (!frontendRoot || !rootDir) {
    console.error('Usage: node ts_extractor.mjs <frontend_root> <project_src_path> [output_json_path]');
    process.exit(2);
  }

  const files = listTsFiles(rootDir);
  console.error(`[ts_extractor] Scanning ${files.length} TS/TSX files under ${rootDir}`);

  const out = { files: [] };
  let totalHandlers = 0;
  let totalRules = 0;
  let totalRolePatterns = 0;

  for (const file of files) {
    const result = processFile(file, rootDir);
    if (result) {
      out.files.push(result);
      totalHandlers += result.handlers.length;
      totalRolePatterns += result.role_patterns.length;
      for (const h of result.handlers) totalRules += h.rules.length;
    }
  }

  console.error(`[ts_extractor] Done: ${out.files.length} files, ${totalHandlers} handlers, ${totalRules} rules, ${totalRolePatterns} role patterns`);

  const json = JSON.stringify(out, null, 2);
  if (outputPath) {
    writeFileSync(outputPath, json, 'utf-8');
    console.error(`[ts_extractor] Wrote ${outputPath}`);
  } else {
    process.stdout.write(json);
  }
}

main();
