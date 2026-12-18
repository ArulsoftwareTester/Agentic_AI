/**
 * Wave 4 Task 13 unit tests: ElementRegistryDrawer shared component.
 *
 * Why a source-contract test (not a render test):
 *   vitest config uses `environment: 'node'` (no jsdom). Rendering the
 *   component would require jsdom + @testing-library/react + antd message
 *   mocks — overkill for a behavior contract. These tests assert invariants
 *   directly on the source file, following the same pattern as
 *   `useRecordingPoller.complete.test.ts`.
 *
 * Contracts under test:
 *   1. The Drawer title renders `{title}` and the Tooltip uses `tooltipText`.
 *   2. `fetchList` is called when `visible` is true (useEffect deps include
 *      `visible`, `project`, `refreshKey`).
 *   3. The "Reload from Disk" button only renders when `onReload` is provided,
 *      and its onClick calls `onReload` then refetches.
 *   4. The detail Modal only renders when `detailRenderer` is provided; the
 *      `showDetail` helper (passed to the columns render-prop) sets the
 *      `detailRecord` that drives `open`.
 *   5. `columns` accepts both a plain array and a function of `{ showDetail }`.
 *   6. `refreshKey` is in the useEffect dependency array (so callers can force
 *      a refetch).
 *   7. Both ListPages (ElementAliasListPage, ElementDnaListPage) consume the
 *      shared component — regression guard for the extraction.
 */
import { describe, it, expect } from 'vitest';
import { readFileSync } from 'fs';
import { join } from 'path';

const SHARED_PATH = join(__dirname, '..', 'index.tsx');
const SHARED = readFileSync(SHARED_PATH, 'utf-8');

const ALIAS_PATH = join(
  __dirname,
  '..',
  '..',
  'ElementAliasListPage',
  'index.tsx',
);
const ALIAS = readFileSync(ALIAS_PATH, 'utf-8');

const DNA_PATH = join(
  __dirname,
  '..',
  '..',
  'ElementDnaListPage',
  'index.tsx',
);
const DNA = readFileSync(DNA_PATH, 'utf-8');

// ─── Tests ─────────────────────────────────────────────────────────────

describe('ElementRegistryDrawer: title + tooltip contract', () => {
  it('renders {title} inside the Drawer title', () => {
    // The Drawer title uses <span>{title}</span>.
    expect(SHARED).toContain('{title}');
  });

  it('uses tooltipText in the Tooltip title', () => {
    expect(SHARED).toContain('title={tooltipText}');
  });

  it('uses InfoCircleOutlined with the canonical help color', () => {
    expect(SHARED).toContain('InfoCircleOutlined');
    expect(SHARED).toContain('#1677ff');
    expect(SHARED).toContain("cursor: 'help'");
  });

  it('uses placement="bottomLeft" for the tooltip (matches both ListPages)', () => {
    expect(SHARED).toContain('placement="bottomLeft"');
  });
});

describe('ElementRegistryDrawer: fetchList on visible', () => {
  it('useEffect depends on [visible, project, refreshKey]', () => {
    // Extract the useEffect dependency array.
    const useEffectMatch = SHARED.match(
      /useEffect\(\(\) => \{[\s\S]*?\}, \[([^\]]+)\]\)/,
    );
    expect(useEffectMatch).not.toBeNull();
    const deps = useEffectMatch![1];
    expect(deps).toContain('visible');
    expect(deps).toContain('project');
    expect(deps).toContain('refreshKey');
  });

  it('calls doFetchList inside the effect when visible is true', () => {
    const effectBlock = SHARED.match(
      /useEffect\(\(\) => \{([\s\S]*?)\}, \[/,
    );
    expect(effectBlock).not.toBeNull();
    expect(effectBlock![1]).toContain('if (visible)');
    expect(effectBlock![1]).toContain('doFetchList()');
  });

  it('doFetchList calls the fetchList prop', () => {
    const doFetchBlock = SHARED.match(
      /const doFetchList = async \(\) => \{([\s\S]*?)\n  \};/,
    );
    expect(doFetchBlock).not.toBeNull();
    expect(doFetchBlock![1]).toContain('await fetchList()');
  });

  it('stores data, description, and total from fetchList result', () => {
    const doFetchBlock = SHARED.match(
      /const doFetchList = async \(\) => \{([\s\S]*?)\n  \};/,
    );
    expect(doFetchBlock).not.toBeNull();
    const body = doFetchBlock![1];
    expect(body).toContain('setList(');
    expect(body).toContain('setMeta(');
    expect(body).toContain('setTotal(');
  });
});

describe('ElementRegistryDrawer: Reload from Disk button', () => {
  it('only renders the Reload button when onReload is provided', () => {
    expect(SHARED).toContain('{onReload && (');
  });

  it('Reload button onClick calls handleReload', () => {
    // Find the Reload button's onClick.
    const reloadButtonMatch = SHARED.match(
      /icon=\{<CloudSyncOutlined \/>\}[\s\S]*?onClick=\{handleReload\}/,
    );
    expect(reloadButtonMatch).not.toBeNull();
  });

  it('handleReload calls onReload then doFetchList', () => {
    const handleReloadBlock = SHARED.match(
      /const handleReload = async \(\) => \{([\s\S]*?)\n  \};/,
    );
    expect(handleReloadBlock).not.toBeNull();
    const body = handleReloadBlock![1];
    expect(body).toContain('await onReload()');
    expect(body).toContain('await doFetchList()');
  });

  it('handleReload guards against missing onReload', () => {
    const handleReloadBlock = SHARED.match(
      /const handleReload = async \(\) => \{([\s\S]*?)\n  \};/,
    );
    expect(handleReloadBlock).not.toBeNull();
    expect(handleReloadBlock![1]).toContain('if (!onReload) return');
  });

  it('uses reloadTooltip or a default fallback', () => {
    expect(SHARED).toContain('reloadTooltip');
    expect(SHARED).toContain('Clear the in-memory cache and re-read from disk');
  });
});

describe('ElementRegistryDrawer: detail Modal + showDetail', () => {
  it('only renders the Modal when detailRenderer is provided', () => {
    expect(SHARED).toContain('{detailRenderer && (');
  });

  it('Modal open is driven by detailRecord', () => {
    expect(SHARED).toContain('open={!!detailRecord}');
  });

  it('Modal onCancel clears detailRecord', () => {
    expect(SHARED).toContain('onCancel={() => setDetailRecord(null)}');
  });

  it('showDetail sets detailRecord', () => {
    const showDetailBlock = SHARED.match(
      /const showDetail = \(record: T\) => \{([\s\S]*?)\};/,
    );
    expect(showDetailBlock).not.toBeNull();
    expect(showDetailBlock![1]).toContain('setDetailRecord(record)');
  });

  it('detailTitle prop is used for the Modal title when provided', () => {
    expect(SHARED).toContain('detailTitle');
    expect(SHARED).toContain('detailTitle(detailRecord)');
  });

  it('detailRenderer receives the record (not detailRecord state directly)', () => {
    expect(SHARED).toContain('detailRecord && detailRenderer(detailRecord)');
  });
});

describe('ElementRegistryDrawer: columns render-prop', () => {
  it('accepts columns as a function of { showDetail }', () => {
    expect(SHARED).toContain(
      'columns: any[] | ((helpers: ElementRegistryDrawerHelpers<T>) => any[])',
    );
  });

  it('resolves columns via typeof check', () => {
    expect(SHARED).toContain("typeof columns === 'function'");
    expect(SHARED).toContain('columns({ showDetail })');
  });

  it('showDetail is passed in the helpers object', () => {
    expect(SHARED).toContain('columns({ showDetail })');
  });
});

describe('ElementRegistryDrawer: pagination merge', () => {
  it('merges total from fetchList into the pagination config', () => {
    expect(SHARED).toContain(
      'pagination === false ? false : { total, ...pagination }',
    );
  });
});

describe('ElementRegistryDrawer: beforeTable + extraActions slots', () => {
  it('renders beforeTable between meta bar and Table', () => {
    // The {beforeTable} should appear before <Table.
    const beforeTableIdx = SHARED.indexOf('{beforeTable}');
    const tableIdx = SHARED.indexOf('<Table');
    expect(beforeTableIdx).toBeGreaterThan(-1);
    expect(tableIdx).toBeGreaterThan(-1);
    expect(beforeTableIdx).toBeLessThan(tableIdx);
  });

  it('renders extraActions in the actions row before the Reload button', () => {
    // Extract the <div className={styles.actions}> block so we only compare
    // indices within the JSX (not in JSDoc comments / the props interface).
    const actionsBlockMatch = SHARED.match(
      /<div className=\{styles\.actions\}>([\s\S]*?)<\/div>/,
    );
    expect(actionsBlockMatch).not.toBeNull();
    const actionsBlock = actionsBlockMatch![1];
    const extraActionsIdx = actionsBlock.indexOf('{extraActions}');
    // "Reload from Disk" as button text (between > and <), not in a comment.
    const reloadIdx = actionsBlock.indexOf('Reload from Disk');
    expect(extraActionsIdx).toBeGreaterThan(-1);
    expect(reloadIdx).toBeGreaterThan(-1);
    // extraActions should come before the Reload button.
    expect(extraActionsIdx).toBeLessThan(reloadIdx);
  });
});

// ─── Regression guards: both ListPages consume the shared component ────

describe('Regression: ElementAliasListPage uses ElementRegistryDrawer', () => {
  it('imports ElementRegistryDrawer', () => {
    expect(ALIAS).toContain("import ElementRegistryDrawer from '../ElementRegistryDrawer'");
  });

  it('renders <ElementRegistryDrawer', () => {
    expect(ALIAS).toContain('<ElementRegistryDrawer');
  });

  it('passes fetchList that calls getElementAliasList', () => {
    expect(ALIAS).toContain('getElementAliasList');
    expect(ALIAS).toContain('fetchList={async () => {');
  });

  it('passes refreshKey state for refetch control', () => {
    expect(ALIAS).toContain('refreshKey');
    expect(ALIAS).toContain('setRefreshKey');
  });

  it('passes pagination config with onChange that bumps refreshKey', () => {
    expect(ALIAS).toContain('pagination={{');
    expect(ALIAS).toContain('onChange:');
    // onChange handler should call setRefreshKey
    const onChangeBlock = ALIAS.match(
      /onChange: \(p: number, r: number\) => \{([\s\S]*?)\},/,
    );
    expect(onChangeBlock).not.toBeNull();
    expect(onChangeBlock![1]).toContain('setRefreshKey');
  });

  it('passes extraActions for the Add Alias button', () => {
    expect(ALIAS).toContain('extraActions=');
    expect(ALIAS).toContain('Add Alias');
  });

  it('passes beforeTable for the filter row', () => {
    expect(ALIAS).toContain('beforeTable=');
    expect(ALIAS).toContain('filterRow');
  });

  it('does NOT render its own <Drawer> (shell is delegated)', () => {
    // The only <Drawer should be inside ElementRegistryDrawer, not in AliasListPage.
    expect(ALIAS).not.toMatch(/<Drawer/);
  });

  it('keeps ElementAliasDialog rendered as a sibling', () => {
    expect(ALIAS).toContain('<ElementAliasDialog');
  });

  it('uses projectLabel="Project ID:"', () => {
    expect(ALIAS).toContain('projectLabel="Project ID:"');
  });
});

describe('Regression: ElementDnaListPage uses ElementRegistryDrawer', () => {
  it('imports ElementRegistryDrawer', () => {
    expect(DNA).toContain("import ElementRegistryDrawer from '../ElementRegistryDrawer'");
  });

  it('renders <ElementRegistryDrawer', () => {
    expect(DNA).toContain('<ElementRegistryDrawer');
  });

  it('passes fetchList that calls getElementDnaList', () => {
    expect(DNA).toContain('getElementDnaList');
    expect(DNA).toContain('fetchList={async () => {');
  });

  it('passes onReload that calls reloadElementDna', () => {
    expect(DNA).toContain('onReload={async () => {');
    expect(DNA).toContain('reloadElementDna()');
  });

  it('passes columns as a function (to access showDetail)', () => {
    expect(DNA).toContain('columns={columns}');
    expect(DNA).toContain('({ showDetail }');
  });

  it('passes detailRenderer for the DNA detail Modal', () => {
    expect(DNA).toContain('detailRenderer={detailRenderer}');
  });

  it('passes detailTitle that includes the DNA id', () => {
    expect(DNA).toContain('detailTitle=');
    expect(DNA).toContain('DNA Detail');
    expect(DNA).toContain('record.id');
  });

  it('passes pagination={false} (DNA is unpaginated)', () => {
    expect(DNA).toContain('pagination={false}');
  });

  it('passes emptyText with project-conditional message', () => {
    expect(DNA).toContain('emptyText=');
    expect(DNA).toContain('No DNA entries');
    expect(DNA).toContain('Select a project first');
  });

  it('does NOT render its own <Drawer> (shell is delegated)', () => {
    expect(DNA).not.toMatch(/<Drawer/);
  });

  it('does NOT render its own <Modal> for detail (shell is delegated)', () => {
    // The detail Modal is now inside ElementRegistryDrawer; DnaListPage only
    // provides the detailRenderer content.
    expect(DNA).not.toMatch(/<Modal/);
  });

  it('keeps the DNA-specific styles for detailRenderer content', () => {
    expect(DNA).toContain('styles.detailBody');
    expect(DNA).toContain('styles.detailSummary');
    expect(DNA).toContain('styles.detailCollapse');
    expect(DNA).toContain('styles.jsonBlock');
  });
});
