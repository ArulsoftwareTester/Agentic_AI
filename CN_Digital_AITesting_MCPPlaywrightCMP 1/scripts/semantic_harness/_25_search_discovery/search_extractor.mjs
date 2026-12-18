/**
 * Search Discovery AST Extractor — spec §3.1-3.6
 *
 * Uses @babel/parser (loaded from frontend node_modules via createRequire) to
 * parse .tsx files and return their Babel ASTs as JSON. The Python-side
 * search_discoverer.py calls this script via subprocess and walks the returned
 * AST dicts to detect search patterns.
 *
 * Usage:
 *   node search_extractor.mjs <frontend_root> <pages_src_path> <output_json_path>
 *
 * Where:
 *   frontend_root      = path to the frontend repo root (containing node_modules)
 *   pages_src_path     = path to the src/pages/ directory to scan
 *   output_json_path   = where to write the JSON output
 *
 * Output schema:
 *   {
 *     "files": [
 *       { "path": "TestSuite/index.tsx", "has_search_keywords": true, "ast": {...} },
 *       { "path": "Home/index.tsx", "has_search_keywords": false }
 *     ]
 *   }
 *
 * Files without search-related keywords are listed (path only) so the Python
 * side can mark their pages as has_search: false. Files with keywords include
 * the full Babel AST (with verbose properties stripped to reduce size).
 */
import { readFileSync, writeFileSync, readdirSync, statSync } from 'fs';
import { join, extname, relative, sep, resolve } from 'path';
import { createRequire } from 'module';

const frontendRoot = process.argv[2];
const rootDir = process.argv[3];
const outputPath = process.argv[4];

if (!frontendRoot || !rootDir || !outputPath) {
  console.error('Usage: node search_extractor.mjs <frontend_root> <pages_src_path> <output_json_path>');
  process.exit(2);
}

// Load Babel from the frontend's node_modules (same pattern as ts_extractor.mjs)
// createRequire requires an absolute path, so resolve relative paths.
// Fallback chain (for frontends without node_modules, e.g. external repos
// like DealForce whose dependencies are not installed):
//   1. <frontend_root>/node_modules/@babel/parser
//   2. the harness scripts' own node_modules (npm-installed @babel/parser)
const frontendRequire = createRequire(resolve(frontendRoot, 'package.json'));
let parse;
try {
  ({ parse } = frontendRequire('@babel/parser'));
} catch {
  const selfRequire = createRequire(import.meta.url);
  ({ parse } = selfRequire('@babel/parser'));
  console.error('[search_extractor] @babel/parser not found in frontend node_modules — using harness-local copy');
}

// ── File discovery ─────────────────────────────────────────────────────────

const EXCLUDE_DIRS = new Set([
  'node_modules', '.git', 'dist', 'build', 'coverage',
  '__tests__', '__mocks__', '__test__',
]);
const EXCLUDE_SUFFIXES = [
  '.d.ts', '.test.ts', '.test.tsx', '.spec.ts', '.spec.tsx',
  '.stories.tsx', '.stories.ts',
];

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

// ── Pre-filter: only return ASTs for files with search-related keywords ────

const SEARCH_KEYWORDS = [
  'Form.Item', 'Input.Search', 'SearchPanel', 'SearchForm', 'FilterPanel',
  'FilterForm', 'onSearch', 'dataSource', 'filter',
  'search', 'Search', 'keyword', 'Keyword',
  'Table',
];

function hasSearchKeywords(source) {
  // Quick check: if the file is very small, skip keyword scan
  if (source.length < 20) return false;
  return SEARCH_KEYWORDS.some(kw => source.includes(kw));
}

// ── Babel parse ────────────────────────────────────────────────────────────

function parseFile(filePath) {
  const code = readFileSync(filePath, 'utf-8');
  try {
    return parse(code, {
      sourceType: 'module',
      plugins: [
        'jsx',
        'typescript',
        'decorators-legacy',
        'optionalChaining',
        'nullishCoalescingOperator',
      ],
      errorRecovery: true,
    });
  } catch (e) {
    return null;
  }
}

// ── JSON replacer: strip verbose properties to reduce payload size ─────────

function stripVerbose(key, value) {
  if (key === 'loc' || key === 'start' || key === 'end' ||
      key === 'extra' || key === 'range' ||
      key === 'leadingComments' || key === 'trailingComments' || key === 'innerComments') {
    return undefined;
  }
  return value;
}

// ── Main ───────────────────────────────────────────────────────────────────

function main() {
  const files = listTsFiles(rootDir);
  console.error(`[search_extractor] Scanning ${files.length} TS/TSX files under ${rootDir}`);

  const out = { files: [] };
  let withAst = 0;
  let parseFailed = 0;
  let noKeywords = 0;

  for (const file of files) {
    const code = readFileSync(file, 'utf-8');
    const relPath = relative(rootDir, file).split(sep).join('/');
    const hasKeywords = hasSearchKeywords(code);

    if (!hasKeywords) {
      out.files.push({ path: relPath, has_search_keywords: false });
      noKeywords++;
      continue;
    }

    const ast = parseFile(file);
    if (ast) {
      out.files.push({ path: relPath, has_search_keywords: true, ast });
      withAst++;
    } else {
      out.files.push({ path: relPath, has_search_keywords: true, ast: null, error: 'parse_failed' });
      parseFailed++;
    }
  }

  console.error(
    `[search_extractor] Done: ${files.length} files, ` +
    `${withAst} with AST, ${noKeywords} no keywords, ${parseFailed} parse failures`
  );

  const json = JSON.stringify(out, stripVerbose);
  writeFileSync(outputPath, json, 'utf-8');
  const sizeMB = (json.length / 1024 / 1024).toFixed(1);
  console.error(`[search_extractor] Wrote ${outputPath} (${sizeMB} MB)`);
}

main();
