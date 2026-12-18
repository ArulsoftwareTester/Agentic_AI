import { useState, useEffect, useMemo, useCallback } from 'react';
import styles from './index.module.less';
import { fetchHelperManifest } from './api';
import type {
  HelperManifestResponse,
  HelperEntry,
  HelperDisplayInfo,
  FilterTab,
  LoadStatus,
} from './types';
import V8DedupRoadmap from './components/V8DedupRoadmap';

/* ═══════════════════════════════════════════════════════════════════════════
 *  HelperManifest.tsx — Template Helper Knowledge Panel
 *
 *  P9 (v6 Spec): Visualization page for the auto-generated helper_manifest.json
 *  (P7) + test_impact_map.json (P8). Read-only, dev-time documentation.
 *
 *  Features:
 *    - Stats cards (Total / Shared / Overridden / Orphan)
 *    - Filter tabs (All / Shared / Overridden / Orphan)
 *    - Project dropdown filter
 *    - Search by helper name
 *    - Expandable cards with code snippets + related cases
 *    - For overridden helpers: side-by-side comparison
 *    - For orphan helpers: "Consider generalizing" hint
 *
 *  Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P9 (L558-674)
 * ═══════════════════════════════════════════════════════════════════════════ */

// ─── Constants ───

const PAGE_SIZE = 20;

const FILTER_TABS: { key: FilterTab; label: string; icon: string }[] = [
  { key: 'all', label: 'All', icon: 'fa-list' },
  { key: 'shared', label: 'Shared', icon: 'fa-share-nodes' },
  { key: 'overridden', label: 'Overridden', icon: 'fa-code-branch' },
  { key: 'orphan', label: 'Orphan', icon: 'fa-circle-exclamation' },
];

// ─── Helpers ───

/**
 * Extract a project name from a template_key string.
 * Template keys follow the patterns:
 *   "shared_ui_helpers.py.tpl" → "shared"
 *   "oneforma.page" → "oneforma"
 *   "centrifuge_pricing.form" → "centrifuge_pricing"
 *   "verify_engine.verify_runtime" → "verify_engine"
 */
function extractProject(templateKey: string): string {
  if (templateKey === 'shared_ui_helpers.py.tpl') return 'shared';
  if (templateKey.startsWith('verify_engine.')) return 'verify_engine';
  const dotIdx = templateKey.indexOf('.');
  if (dotIdx === -1) return templateKey;
  return templateKey.substring(0, dotIdx);
}

/**
 * Build display info for a helper from manifest + impact map data.
 */
function buildHelperDisplayInfo(
  helper: HelperEntry,
  impactMapHelpers: Record<string, string[]>,
): HelperDisplayInfo {
  const definedFiles = helper.defined_in || [];
  const usedBy = helper.used_by || [];

  const isShared = definedFiles.some((f) => f.includes('shared_ui_helpers'));
  const isOverridden = isShared && definedFiles.length > 1;
  const isOrphan = usedBy.length === 0;

  // Related cases from P8 impact map (helper name → [case_ids])
  const relatedCases = impactMapHelpers[helper.name] || [];

  // Derive unique project names from used_by template_keys
  const projectSet = new Set<string>();
  for (const tk of usedBy) {
    projectSet.add(extractProject(tk));
  }

  return {
    helper,
    isShared,
    isOverridden,
    isOrphan,
    relatedCases,
    relatedCaseCount: relatedCases.length,
    projectsUsedIn: Array.from(projectSet).sort(),
  };
}

// ─── Sub-components ───

interface StatCardProps {
  icon: string;
  iconClass: string;
  value: number;
  label: string;
}

const StatCard = ({ icon, iconClass, value, label }: StatCardProps) => (
  <div className={styles.statCard}>
    <div className={`${styles.statIcon} ${styles[iconClass]}`}>
      <i className={`fas ${icon}`} />
    </div>
    <div className={styles.statContent}>
      <span className={styles.statValue}>{value}</span>
      <span className={styles.statLabel}>{label}</span>
    </div>
  </div>
);

interface HelperCardProps {
  info: HelperDisplayInfo;
  expanded: boolean;
  onToggle: () => void;
}

const HelperCard = ({ info, expanded, onToggle }: HelperCardProps) => {
  const { helper, isShared, isOverridden, isOrphan, relatedCases, projectsUsedIn } = info;

  // Pick icon based on type priority: orphan > overridden > shared > default
  const iconClass = isOrphan
    ? styles.helperIconOrphan
    : isOverridden
    ? styles.helperIconOverridden
    : isShared
    ? styles.helperIconShared
    : styles.helperIcon;

  const icon = isOrphan
    ? 'fa-circle-exclamation'
    : isOverridden
    ? 'fa-code-branch'
    : isShared
    ? 'fa-share-nodes'
    : 'fa-cube';

  return (
    <div
      className={`${styles.helperCard} ${expanded ? styles.helperCardExpanded : ''}`}
      onClick={onToggle}
    >
      <div className={styles.helperCardHeader}>
        <div className={styles.helperCardLeft}>
          <div className={`${styles.helperIcon} ${iconClass}`}>
            <i className={`fas ${icon}`} />
          </div>
          <span className={styles.helperName}>{helper.name}</span>
        </div>
        <div className={styles.helperBadges}>
          {isShared && <span className={`${styles.badge} ${styles.badgeShared}`}>SHARED</span>}
          {isOverridden && (
            <span className={`${styles.badge} ${styles.badgeOverridden}`}>OVERRIDDEN</span>
          )}
          {isOrphan && <span className={`${styles.badge} ${styles.badgeOrphan}`}>ORPHAN</span>}
          {!isShared && !isOverridden && !isOrphan && projectsUsedIn.length > 0 && (
            <span className={`${styles.badge} ${styles.badgeProject}`}>
              {projectsUsedIn.length === 1 ? projectsUsedIn[0] : `${projectsUsedIn.length} PROJECTS`}
            </span>
          )}
          <span className={`${styles.badge} ${styles.badgeCount}`}>
            USED BY {helper.used_by?.length || 0}
          </span>
          <i
            className={`fas fa-chevron-down ${styles.helperCardExpand} ${
              expanded ? styles.helperCardExpandOpen : ''
            }`}
          />
        </div>
      </div>

      <div className={styles.helperCardMeta}>
        <div className={styles.helperCardMetaItem}>
          <i className="fas fa-file-code" />
          <span>Defined in: {(helper.defined_in || []).join(', ') || 'unknown'}</span>
        </div>
        <div className={styles.helperCardMetaItem}>
          <i className="fas fa-vial" />
          <span>Related cases: <strong>{relatedCases.length}</strong></span>
        </div>
      </div>

      {expanded && <HelperDetail info={info} />}
    </div>
  );
};

const HelperDetail = ({ info }: { info: HelperDisplayInfo }) => {
  const { helper, isOrphan, isOverridden, relatedCases, projectsUsedIn } = info;

  return (
    <div className={styles.helperDetail}>
      {/* Templates used in */}
      <div className={styles.detailSection}>
        <div className={styles.detailSectionTitle}>
          <i className="fas fa-layer-group" />
          Templates ({(helper.used_by || []).length})
        </div>
        <div className={styles.templateList}>
          {(helper.used_by || []).length === 0 ? (
            <span className={styles.caseEmpty}>Not used in any template</span>
          ) : (
            (helper.used_by || []).map((tk) => (
              <span key={tk} className={styles.templateChip}>
                <i className="fas fa-file" />
                {tk}
              </span>
            ))
          )}
        </div>
      </div>

      {/* Projects */}
      {projectsUsedIn.length > 0 && (
        <div className={styles.detailSection}>
          <div className={styles.detailSectionTitle}>
            <i className="fas fa-folder-tree" />
            Projects ({projectsUsedIn.length})
          </div>
          <div className={styles.templateList}>
            {projectsUsedIn.map((p) => (
              <span key={p} className={styles.templateChip}>
                <i className="fas fa-folder" />
                {p}
              </span>
            ))}
          </div>
        </div>
      )}

      {/* Related cases */}
      <div className={styles.detailSection}>
        <div className={styles.detailSectionTitle}>
          <i className="fas fa-vial" />
          Related Cases ({relatedCases.length})
          <span style={{ fontWeight: 400, textTransform: 'none', letterSpacing: 0, color: '#9ca3af' }}>
            — regression-test these case_ids when editing this helper
          </span>
        </div>
        <div className={styles.caseList}>
          {relatedCases.length === 0 ? (
            <span className={styles.caseEmpty}>
              No related cases recorded (P8 impact map has no entry for this helper).
              This may mean no CapabilityLearned record exists for it yet.
            </span>
          ) : (
            relatedCases.map((cid) => (
              <span key={cid} className={styles.caseChip}>
                {cid}
              </span>
            ))
          )}
        </div>
      </div>

      {/* Orphan hint */}
      {isOrphan && (
        <div className={styles.detailSection}>
          <div className={styles.hintBox}>
            <i className="fas fa-lightbulb" />
            <span>
              This helper is defined but never used in any template. Consider
              removing it (dead code) or generalizing it to
              <code style={{ margin: '0 4px', fontFamily: 'inherit' }}>shared_ui_helpers.py.tpl</code>
              if it has cross-project value.
            </span>
          </div>
        </div>
      )}

      {/* Overridden info */}
      {isOverridden && (
        <div className={styles.detailSection}>
          <div className={styles.detailSectionTitle}>
            <i className="fas fa-code-branch" />
            Override Definition
          </div>
          <div className={styles.codeSideBySide}>
            <div className={styles.codePanel}>
              <div className={`${styles.codePanelHeader} ${styles.codePanelHeaderShared}`}>
                <i className="fas fa-share-nodes" />
                Shared (base)
              </div>
              <div className={styles.codeBlock}>
                <pre>
{`# Defined in: shared_ui_helpers.py.tpl
# This is the base implementation that
# projects can override by defining the
# same name in their own template.

# (Code snippet not embedded in manifest
# to keep the JSON small — open the file
# directly to view the source.)`}
                </pre>
              </div>
            </div>
            <div className={styles.codePanel}>
              <div className={`${styles.codePanelHeader} ${styles.codePanelHeaderOverride}`}>
                <i className="fas fa-code-branch" />
                Project Override
              </div>
              <div className={styles.codeBlock}>
                <pre>
{`# Defined in: ${(helper.defined_in || [])
  .filter((f) => !f.includes('shared_ui_helpers'))
  .join(', ')}

# This project-specific definition overrides
# the shared one. Python uses the LAST
# definition in the spliced sample_code, so
# project templates take precedence.

# (Code snippet not embedded in manifest
# to keep the JSON small — open the file
# directly to view the source.)`}
                </pre>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Non-overridden shared or project helper */}
      {!isOverridden && (
        <div className={styles.detailSection}>
          <div className={styles.detailSectionTitle}>
            <i className="fas fa-code" />
            Definition
          </div>
          <div className={styles.codeBlock}>
            <pre>
{`# Defined in: ${(helper.defined_in || []).join(', ') || 'unknown'}

# Helper name: ${helper.name}

# Code snippet is not embedded in the manifest
# to keep the JSON file small. Open the
# template file directly to view the source:

#   src/mcp_server/${(helper.defined_in || [''])[0]?.includes('shared_ui_helpers')
    ? 'shared_ui_helpers.py.tpl'
    : 'projects/' + ((helper.defined_in || [''])[0] || '').replace('.', '/templates/') + '_template.py.tpl'}`}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
};

// ─── Main component ───

const HelperManifest = () => {
  const [status, setStatus] = useState<LoadStatus>('idle');
  const [response, setResponse] = useState<HelperManifestResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string>('');

  const [activeTab, setActiveTab] = useState<FilterTab>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [projectFilter, setProjectFilter] = useState<string>('all');
  const [expandedHelper, setExpandedHelper] = useState<string | null>(null);
  const [currentPage, setCurrentPage] = useState<number>(1);

  // ─── Load data ───
  const loadData = useCallback(async () => {
    setStatus('loading');
    setErrorMsg('');
    try {
      const data = await fetchHelperManifest();
      setResponse(data);
      setStatus('success');
    } catch (e) {
      const err = e as Error;
      setErrorMsg(err.message || 'Failed to load helper manifest');
      setStatus('error');
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  // ─── Derived data ───
  const helpers = response?.manifest?.helpers || [];
  const impactMapHelpers = response?.impact_map?.helpers || {};

  // Build display info for all helpers
  const helperInfos: HelperDisplayInfo[] = useMemo(
    () => helpers.map((h) => buildHelperDisplayInfo(h, impactMapHelpers)),
    [helpers, impactMapHelpers],
  );

  // All unique projects for the dropdown
  const allProjects = useMemo(() => {
    const set = new Set<string>();
    for (const info of helperInfos) {
      for (const p of info.projectsUsedIn) {
        set.add(p);
      }
    }
    return Array.from(set).sort();
  }, [helperInfos]);

  // Filtered helpers based on active tab + search + project
  const filteredInfos = useMemo(() => {
    let result = helperInfos;

    // Tab filter
    if (activeTab === 'shared') result = result.filter((i) => i.isShared);
    else if (activeTab === 'overridden') result = result.filter((i) => i.isOverridden);
    else if (activeTab === 'orphan') result = result.filter((i) => i.isOrphan);

    // Project filter
    if (projectFilter !== 'all') {
      result = result.filter((i) => i.projectsUsedIn.includes(projectFilter));
    }

    // Search filter (fuzzy on helper name)
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase().trim();
      result = result.filter((i) => i.helper.name.toLowerCase().includes(q));
    }

    // Sort: shared first, then by name
    return result.slice().sort((a, b) => {
      if (a.isShared !== b.isShared) return a.isShared ? -1 : 1;
      return a.helper.name.localeCompare(b.helper.name);
    });
  }, [helperInfos, activeTab, projectFilter, searchQuery]);

  // Pagination
  const totalPages = Math.max(1, Math.ceil(filteredInfos.length / PAGE_SIZE));
  const safeCurrentPage = Math.min(currentPage, totalPages);
  const paginatedInfos = filteredInfos.slice(
    (safeCurrentPage - 1) * PAGE_SIZE,
    safeCurrentPage * PAGE_SIZE,
  );

  // Reset page when filters change
  useEffect(() => {
    setCurrentPage(1);
  }, [activeTab, searchQuery, projectFilter]);

  // ─── Tab counts ───
  const tabCounts = useMemo(
    () => ({
      all: helperInfos.length,
      shared: helperInfos.filter((i) => i.isShared).length,
      overridden: helperInfos.filter((i) => i.isOverridden).length,
      orphan: helperInfos.filter((i) => i.isOrphan).length,
    }),
    [helperInfos],
  );

  // ─── Render ───
  if (status === 'loading' && !response) {
    return (
      <div className={styles.manifestPage}>
        <div className={styles.loadingState}>
          <i className="fas fa-spinner" />
          <h3>Loading Helper Manifest...</h3>
          <p>Fetching P7 (helper definitions) + P8 (test impact map) from MCP server...</p>
        </div>
      </div>
    );
  }

  if (status === 'error') {
    return (
      <div className={styles.manifestPage}>
        <div className={styles.topNav}>
          <div className={styles.topNavInner}>
            <div className={styles.topNavBrand}>
              <i className="fas fa-cubes" />
              Helper Manifest
            </div>
          </div>
        </div>
        <div className={styles.contentWrap}>
          <div className={styles.errorBanner}>
            <i className="fas fa-triangle-exclamation" />
            <div className={styles.errorBannerContent}>
              <div className={styles.errorBannerTitle}>Failed to load Helper Manifest</div>
              <div className={styles.errorBannerText}>
                <code>{errorMsg}</code>
                <br />
                Make sure the MCP server is running on port 8002. Try refreshing, or check
                the browser console for CORS/network errors.
              </div>
            </div>
          </div>
          <button className={styles.refreshButton} onClick={loadData}>
            <i className="fas fa-rotate-right" /> Retry
          </button>
        </div>
      </div>
    );
  }

  const stats = response?.stats;
  const lastUpdated = response?.generated_at
    ? new Date(response.generated_at).toLocaleString()
    : '';

  return (
    <div className={styles.manifestPage}>
      {/* ─── Top Navigation ─── */}
      <div className={styles.topNav}>
        <div className={styles.topNavInner}>
          <div className={styles.topNavBrand}>
            <i className="fas fa-cubes" />
            Helper Manifest · Template Function Catalog
          </div>
          <div className={styles.topNavActions}>
            {lastUpdated && (
              <span className={styles.lastUpdated}>Updated: {lastUpdated}</span>
            )}
            <button
              className={styles.refreshButton}
              onClick={loadData}
              disabled={status === 'loading'}
            >
              <i
                className={`fas fa-rotate-right ${status === 'loading' ? styles.refreshButtonSpinning : ''}`}
              />
              {status === 'loading' ? 'Refreshing...' : 'Refresh'}
            </button>
          </div>
        </div>
      </div>

      {/* ─── Hero ─── */}
      <div className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>
            <i className="fas fa-microscope" />
            P9 · Knowledge Panel · Read-Only
          </div>
          <h1>Helper Manifest &amp; Test Impact Map</h1>
          <p className={styles.heroDesc}>
            Browse the auto-generated catalog of template helpers across all projects.
            Discover which helpers are shared, overridden, or orphan. When you edit a
            helper, instantly see which test cases to regression-test.
          </p>
        </div>
      </div>

      {/* ─── Stats Cards ─── */}
      {stats && (
        <div className={styles.statsRow}>
          <div className={styles.statsGrid}>
            <StatCard
              icon="fa-cubes"
              iconClass="statIconBlue"
              value={stats.total_helpers}
              label="Total Helpers"
            />
            <StatCard
              icon="fa-share-nodes"
              iconClass="statIconGreen"
              value={stats.shared_helpers}
              label="Shared Helpers"
            />
            <StatCard
              icon="fa-code-branch"
              iconClass="statIconOrange"
              value={stats.overridden_helpers}
              label="Overridden"
            />
            <StatCard
              icon="fa-circle-exclamation"
              iconClass="statIconRed"
              value={stats.orphan_helpers}
              label="Orphan Helpers"
            />
          </div>
        </div>
      )}

      {/* ─── Errors banner (partial status) ─── */}
      {response?.status === 'partial' && response.errors.length > 0 && (
        <div className={styles.contentWrap}>
          <div className={styles.errorBanner}>
            <i className="fas fa-triangle-exclamation" />
            <div className={styles.errorBannerContent}>
              <div className={styles.errorBannerTitle}>Partial Data Loaded</div>
              <div className={styles.errorBannerText}>
                {response.errors.map((e, i) => (
                  <div key={i}>
                    <code>{e}</code>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ─── V8 Dedup Roadmap (knowledge panel above filter bar) ─── */}
      {response && (
        <div className={styles.contentWrap}>
          <V8DedupRoadmap
            manifestStats={{
              totalHelpers: response.stats?.total_helpers ?? 0,
              totalDuplicates: response.stats?.total_duplicates ?? 0,
              baselineDuplicates: 58,  // post-V7 closure baseline
              overriddenHelpers: response.stats?.overridden_helpers ?? 0,
            }}
          />
        </div>
      )}

      {/* ─── Filter Bar + Helper List ─── */}
      <div className={styles.contentWrap}>
        <div className={styles.filterBar}>
          <div className={styles.filterTabs}>
            {FILTER_TABS.map((tab) => (
              <button
                key={tab.key}
                className={`${styles.filterTab} ${
                  activeTab === tab.key ? styles.filterTabActive : ''
                }`}
                onClick={() => setActiveTab(tab.key)}
              >
                <i className={`fas ${tab.icon}`} />
                {tab.label}
                <span className={styles.filterTabCount}>{tabCounts[tab.key]}</span>
              </button>
            ))}
          </div>
          <div className={styles.searchBox}>
            <i className="fas fa-search" />
            <input
              className={styles.searchInput}
              placeholder="Search helper name (e.g. _click_with_spa_wait)..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
            />
          </div>
          <select
            className={styles.projectSelect}
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
          >
            <option value="all">All Projects</option>
            {allProjects.map((p) => (
              <option key={p} value={p}>
                {p}
              </option>
            ))}
          </select>
        </div>

        <div className={styles.resultCount}>
          Showing <strong>{filteredInfos.length}</strong> helper
          {filteredInfos.length !== 1 ? 's' : ''}
          {activeTab !== 'all' && ` in ${activeTab} filter`}
          {projectFilter !== 'all' && ` for project "${projectFilter}"`}
          {searchQuery && ` matching "${searchQuery}"`}
        </div>

        {/* ─── Helper Cards ─── */}
        {paginatedInfos.length === 0 ? (
          <div className={styles.emptyState}>
            <i className="fas fa-folder-open" />
            <h3>No helpers found</h3>
            <p>
              No helpers match the current filters. Try adjusting the filter tab,
              clearing the search query, or selecting "All Projects".
            </p>
          </div>
        ) : (
          <div className={styles.helperList}>
            {paginatedInfos.map((info) => (
              <HelperCard
                key={info.helper.name}
                info={info}
                expanded={expandedHelper === info.helper.name}
                onToggle={() =>
                  setExpandedHelper(
                    expandedHelper === info.helper.name ? null : info.helper.name,
                  )
                }
              />
            ))}
          </div>
        )}

        {/* ─── Pagination ─── */}
        {totalPages > 1 && (
          <div className={styles.pagination}>
            <button
              className={styles.paginationButton}
              onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
              disabled={safeCurrentPage === 1}
            >
              <i className="fas fa-chevron-left" /> Prev
            </button>
            <span className={styles.paginationInfo}>
              Page {safeCurrentPage} of {totalPages}
            </span>
            <button
              className={styles.paginationButton}
              onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
              disabled={safeCurrentPage === totalPages}
            >
              Next <i className="fas fa-chevron-right" />
            </button>
          </div>
        )}
      </div>

      {/* ─── Footer ─── */}
      <div className={styles.footer}>
        <p>
          Auto-generated from <code>helper_manifest.json</code> (P7) and{' '}
          <code>test_impact_map.json</code> (P8) at MCP startup · Read-only dev-time
          knowledge panel · Spec v6 P9
        </p>
      </div>
    </div>
  );
};

export default HelperManifest;
