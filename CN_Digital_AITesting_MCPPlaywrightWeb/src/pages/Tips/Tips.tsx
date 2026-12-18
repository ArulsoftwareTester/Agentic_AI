import { Card, Typography, Table, Space, Tag, Divider, Collapse } from 'antd';
import styles from './index.module.less';

const { Title, Paragraph, Text } = Typography;

/* ============================================================
 * Tips.tsx -- Chained Locator usage
 *
 * Shows how to use the [] convention to locate no-label controls
 * (shadcn Switch / radio / checkbox / icon button / dropdown /
 * stepper). 6 scenarios with DOM + NL step + Playwright locator
 * + intent_hint JSON. Lives under "Tips" in the sidebar.
 *
 * Design: Microsoft Fluent style -- clean cards, subtle shadows,
 * blue accent (#0078d4), dark code blocks.
 * ============================================================ */

// ─── container_type hierarchy ───────────────────────────────────
// container = generic default (try all tags); others pin a preferred tag.
const CONTAINER_TYPE_ROWS = [
  { type: 'container', tag: 'div, section, article, aside, fieldset, tr, th, td', useWhen: 'Unknown or mixed (default)' },
  { type: 'card', tag: 'div, section, article, aside', useWhen: 'shadcn/Card UI cards' },
  { type: 'section', tag: 'section, div, article, aside', useWhen: 'Semantic section blocks' },
  { type: 'fieldset', tag: 'fieldset, div, section', useWhen: 'Radio/checkbox groups with <legend>' },
  { type: 'row', tag: 'tr, div, section', useWhen: 'Table rows (<tr>)' },
  { type: 'column', tag: 'th, td, tr, div', useWhen: 'Table columns (<th>/<td>)' },
];

// ─── 6 Chained Locator scenarios ────────────────────────────────
const CONVENTION_EXAMPLES = [
  {
    key: '1',
    scenario: 'Switch in card (shadcn)',
    convention: 'Toggle switch in [QA] container',
    containerType: 'container',
    locator:
      "page.locator(\"div:has(h3:has-text('QA'))\").locator(\"button[role='switch']\")",
  },
  {
    key: '2',
    scenario: 'Radio in fieldset (native group)',
    convention: "Select 'M' radio in [Gender] fieldset",
    containerType: 'fieldset',
    locator:
      "page.locator(\"fieldset:has(legend:has-text('Gender'))\").locator(\"input[type='radio'][value='M']\")",
  },
  {
    key: '3',
    scenario: 'Checkbox in fieldset',
    convention: 'Toggle checkbox in [Preferences] fieldset',
    containerType: 'fieldset',
    locator:
      "page.locator(\"fieldset:has(legend:has-text('Preferences'))\").locator(\"input[type='checkbox']\")",
  },
  {
    key: '4',
    scenario: 'Icon button in table row',
    convention: "Click 'edit' icon in [Order #123] row",
    containerType: 'row',
    locator:
      "page.locator(\"tr:has(td:has-text('Order #123'))\").locator(\"button[aria-label='edit']\")",
  },
  {
    key: '5',
    scenario: 'Option in dropdown (shadcn combobox)',
    convention: "Select 'Active' in [Status] dropdown",
    containerType: 'container',
    locator:
      "page.locator(\"div:has(label:has-text('Status'))\").locator(\"button[role='combobox']\")",
  },
  {
    key: '6',
    scenario: 'Step in stepper',
    convention: 'Click step in [Shipping] stepper',
    containerType: 'container',
    locator:
      "page.locator(\"ol:has(li:has-text('Shipping'))\").locator(\"li\")",
  },
];

// ─── Per-scenario detail (DOM + NL step + locator + intent) ─────
const SCENARIO_DETAILS = [
  {
    key: 's1',
    title: '1. Switch in Container (shadcn Switch)',
    convention: 'Toggle switch in [QA duties surcharge] container',
    containerType: 'container',
    dom: `<div class="rounded-lg border p-4">
  <h3>QA duties surcharge</h3>
  <p>Applies a 1.13x multiplier to QA tasks</p>
  <button class="peer inline-flex h-6 w-11"
          role="switch" aria-checked="true">
    <span class="..." />
  </button>
</div>`,
    nlStep: 'Toggle switch in [QA duties surcharge] container',
    locator: `page.locator("div:has(h3:has-text('QA duties surcharge'))") \\
    .locator("button[role='switch']").click()`,
    intent: `{
  "action": "toggle",
  "target": {
    "type": "switch",
    "semantic_locator": {
      "label": "",
      "container_anchor": {
        "heading": "QA duties surcharge",
        "container_type": "container"
      }
    }
  }
}`,
  },
  {
    key: 's2',
    title: '2. Radio in Fieldset (native radio group)',
    convention: "Select 'M' radio in [Gender] fieldset",
    containerType: 'fieldset',
    dom: `<fieldset>
  <legend>Gender</legend>
  <label><input type="radio" name="gender" value="M"> Male</label>
  <label><input type="radio" name="gender" value="F"> Female</label>
  <label><input type="radio" name="gender" value="O"> Other</label>
</fieldset>`,
    nlStep: "Select 'M' radio in [Gender] fieldset",
    locator: `page.locator("fieldset:has(legend:has-text('Gender'))") \\
    .locator("input[type='radio'][value='M']").click()`,
    intent: `{
  "action": "select",
  "target": {
    "type": "radio",
    "semantic_locator": {
      "label": "",
      "value": "M",
      "container_anchor": {
        "heading": "Gender",
        "container_type": "fieldset"
      }
    }
  }
}`,
  },
  {
    key: 's3',
    title: '3. Checkbox in Fieldset (preference group)',
    convention: 'Toggle checkbox in [Preferences] fieldset',
    containerType: 'fieldset',
    dom: `<fieldset>
  <legend>Preferences</legend>
  <label><input type="checkbox" name="email"> Email updates</label>
  <label><input type="checkbox" name="sms"> SMS updates</label>
  <label><input type="checkbox" name="push"> Push notifications</label>
</fieldset>`,
    nlStep: 'Toggle checkbox in [Preferences] fieldset',
    locator: `page.locator("fieldset:has(legend:has-text('Preferences'))") \\
    .locator("input[type='checkbox']").first.click()`,
    intent: `{
  "action": "toggle",
  "target": {
    "type": "checkbox",
    "semantic_locator": {
      "label": "",
      "container_anchor": {
        "heading": "Preferences",
        "container_type": "fieldset"
      }
    }
  }
}`,
  },
  {
    key: 's4',
    title: '4. Icon Button in Table Row',
    convention: "Click 'edit' icon in [ORD-001] row",
    containerType: 'row',
    tablePreview: true,
    dom: `<table>
  <thead>
    <tr><th>Order #</th><th>Customer</th><th>Total</th><th>Actions</th></tr>
  </thead>
  <tbody>
    <tr>
      <td>ORD-001</td><td>Acme Corp</td><td>$1,200</td>
      <td>
        <button aria-label="edit"><svg>...</svg></button>
        <button aria-label="delete"><svg>...</svg></button>
      </td>
    </tr>
    <tr>
      <td>ORD-002</td><td>Globex</td><td>$850</td>
      <td>
        <button aria-label="edit"><svg>...</svg></button>
        <button aria-label="delete"><svg>...</svg></button>
      </td>
    </tr>
  </tbody>
</table>`,
    nlStep: "Click 'edit' icon in [ORD-001] row",
    locator: `page.locator("tr:has(td:has-text('ORD-001'))") \\
    .locator("button[aria-label='edit']").click()`,
    intent: `{
  "action": "click",
  "target": {
    "type": "icon",
    "semantic_locator": {
      "label": "edit",
      "container_anchor": {
        "heading": "ORD-001",
        "container_type": "row"
      }
    }
  }
}`,
  },
  {
    key: 's5',
    title: '5. Option in Dropdown (shadcn Combobox)',
    convention: "Select 'Active' in [Status] dropdown",
    containerType: 'container',
    dom: `<div class="form-field">
  <label>Status</label>
  <button role="combobox" aria-expanded="false">
    <span>Select...</span>
    <svg class="chevron" />
  </button>
  <!-- dropdown opens on click -->
  <div role="listbox">
    <div role="option">Active</div>
    <div role="option">Inactive</div>
    <div role="option">Pending</div>
  </div>
</div>`,
    nlStep: "Select 'Active' in [Status] dropdown",
    locator: `page.locator("div:has(label:has-text('Status'))") \\
    .locator("button[role='combobox']").click()
# then click the option:
page.locator("[role='option']:has-text('Active')").click()`,
    intent: `{
  "action": "select",
  "target": {
    "type": "dropdown",
    "semantic_locator": {
      "value": "Active",
      "container_anchor": {
        "heading": "Status",
        "container_type": "container"
      }
    }
  }
}`,
  },
  {
    key: 's6',
    title: '6. Step in Stepper (wizard progress)',
    convention: 'Click step in [Shipping] stepper',
    containerType: 'container',
    dom: `<ol class="stepper">
  <li class="step-completed">Cart</li>
  <li class="step-current">Shipping</li>
  <li class="step-pending">Payment</li>
  <li class="step-pending">Review</li>
</ol>`,
    nlStep: 'Click step in [Shipping] stepper',
    locator: `page.locator("ol:has(li:has-text('Shipping'))") \\
    .locator("li", has_text="Shipping").click()`,
    intent: `{
  "action": "click",
  "target": {
    "type": "stepper",
    "semantic_locator": {
      "container_anchor": {
        "heading": "Shipping",
        "container_type": "container"
      }
    }
  }
}`,
  },
];

// ─── Sample table data for scenario 4 (HTML preview) ────────────
const ORDERS_TABLE_COLUMNS = [
  { title: 'Order #', dataIndex: 'orderNo', key: 'orderNo' },
  { title: 'Customer', dataIndex: 'customer', key: 'customer' },
  { title: 'Total', dataIndex: 'total', key: 'total' },
  { title: 'Actions', dataIndex: 'actions', key: 'actions' },
];
const ORDERS_TABLE_DATA = [
  { key: '1', orderNo: 'ORD-001', customer: 'Acme Corp', total: '$1,200', actions: 'edit | delete' },
  { key: '2', orderNo: 'ORD-002', customer: 'Globex', total: '$850', actions: 'edit | delete' },
];

// ─── Variable Anchoring tips (Section 5) ───────────────────────
const VARIABLE_ANCHORING_TIPS = {
  intro:
    'When you create a row (e.g., a new "Service Details" entry) and need to verify it appears in the correct table on a multi-table page, use variable anchoring — a variable value scoped by a [] container heading.',
  syntaxTitle: 'NL step syntax',
  syntax: `Verify [{variable}] in [Container Heading]`,
  syntaxNote:
    'The {variable} can be a builtin ({random}, {timestamp}) or a custom variable. The [Container Heading] pins the search to the table whose section/card/fieldset heading matches.',
  exampleTitle: 'Example: centrifuge_pricing Service Details',
  exampleStep: `1. Fill 'test'{random} into the Name input
2. Click 'Save'
3. Verify ['test'{random}] in [Service Details]`,
  exampleNote:
    'After the variable is resolved, step 3 becomes "Verify [\'test\'608474] in [Service Details]". The system locates the "Service Details" heading, walks up to its container, and scans only the table inside that container — ignoring other tables on the same page (e.g., the "Adjustors" table).',
  intentTitle: 'intent_hint JSON (LLM standardizer output)',
  intent: `{
  "context": "table",
  "action": "verify",
  "target_type": "row",
  "value": "'test'{random}",
  "expected": true,
  "container_anchor": {
    "heading": "Service Details",
    "container_type": "container"
  }
}`,
  semanticsTitle: 'Exists-semantics (single-token + container_anchor)',
  semanticsIntro:
    'When the verify step has a single value token AND a container_anchor.heading, the verifier uses exists-semantics:',
  semanticsPoints: [
    '1 matching row found → PASS (the newly created row is present)',
    '0 matching rows → FAIL (the data was not saved or is in the wrong table)',
    'Other pre-existing rows are ignored — they are not treated as mismatches',
  ],
  semanticsNote:
    'This is the difference between "the new data exists in this table" (exists) and "every row in this table must match" (all-match). container_anchor is the signal that selects exists-semantics; without it, single-token verify uses all-match (mismatched rows fail).',
  whenToUseTitle: 'When to use variable anchoring',
  whenToUse: [
    'After creating a record, verify it appears in a specific table on a multi-table page',
    'After editing a record, verify the new value is saved in the correct section',
    'When the page has several tables with similar columns but different headings',
  ],
  whenNotToUseTitle: 'When NOT to use variable anchoring',
  whenNotToUse: [
    'Verifying that a table filter shows ONLY matching rows (use "table filters to show only ..." instead)',
    'Verifying row count or sort order (use row_count / sort_order assertions)',
    'Verifying a cell value in a specific column (use table_cell assertion with row + column)',
  ],
};

const Tips: React.FC = () => {
  return (
    <div className={styles.container}>
      {/* ===================== Hero ===================== */}
      <div className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>
            <i className="fas fa-bookmark" /> Tips &middot; Chained Locator
          </div>
          <h1 className={styles.heroTitle}>Chained Locator</h1>
          <div className={styles.heroSubtitle}>
            How to locate no-label controls with the <code>[]</code> convention
          </div>
          <p className={styles.heroDesc}>
            Use the <code>[]</code> syntax to anchor a control without an accessible name
            (shadcn Switch, radio, checkbox, icon button, dropdown, stepper) to its container
            heading. Write the NL step, the system builds the Playwright chained locator for you.
          </p>
          <div className={styles.heroMetaRow}>
            <span className={`${styles.tag} ${styles.tagBlue}`}>
              <i className="fas fa-crosshairs" /> 6 Scenarios
            </span>
            <span className={`${styles.tag} ${styles.tagGreen}`}>
              <i className="fas fa-check-circle" /> Examples Included
            </span>
            <span className={`${styles.tag} ${styles.tagPurple}`}>
              <i className="fas fa-keyboard" /> NL Syntax
            </span>
          </div>
        </div>
      </div>

      <Space direction="vertical" size="large" style={{ width: '100%' }}>
        {/* ===================== Section 1: Syntax ===================== */}
        <Card className={styles.sectionCard} id="syntax">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-code" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              1. The <code>[]</code> Syntax
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            Write the test step as plain English with the <code>[]</code> bracket wrapping the
            container heading. The system parses the brackets and builds the chained Playwright
            locator automatically.
          </Paragraph>
          <pre className={styles.codeBlockDark}>
            <code>{`<Action> <control> in [heading] <container_type>`}</code>
          </pre>
          <Space direction="vertical" size="small" style={{ width: '100%', marginTop: 12 }}>
            <Text>
              <Tag color="blue">Action</Tag> the verb -- Toggle / Select / Click / Verify.
            </Text>
            <Text>
              <Tag color="blue">control</Tag> switch / radio / checkbox / icon / dropdown / stepper.
            </Text>
            <Text>
              <Tag color="blue">[heading]</Tag> the visible heading or legend text of the container.
            </Text>
            <Text>
              <Tag color="blue">container_type</Tag> optional -- see the table below.
            </Text>
          </Space>
          <Paragraph style={{ marginTop: 12, marginBottom: 0 }}>
            <Text strong>Example:</Text>{' '}
            <Text code style={{ color: '#0078d4' }}>
              Toggle switch in [QA duties surcharge] container
            </Text>
          </Paragraph>
        </Card>

        {/* ===================== Section 2: container_type ===================== */}
        <Card className={styles.sectionCard} id="container-type">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-layer-group" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              2. container_type Values
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            <code>container</code> is the generic default -- the locator tries every supported tag.
            Specific types only <em>narrow the tag preference order</em> so the most likely tag is
            tried first. Use a specific type when you know the DOM structure; use{' '}
            <code>&quot;container&quot;</code> when you don&apos;t.
          </Paragraph>
          <Table
            className={styles.stripedTable}
            size="small"
            pagination={false}
            dataSource={CONTAINER_TYPE_ROWS}
            rowKey="type"
            columns={[
              {
                title: 'container_type',
                dataIndex: 'type',
                key: 'type',
                render: (v: string) => <Tag color="blue">{v}</Tag>,
              },
              {
                title: 'HTML tags tried (in order)',
                dataIndex: 'tag',
                key: 'tag',
                render: (v: string) => <Text code style={{ fontSize: 12, color: '#595959' }}>{v}</Text>,
              },
              {
                title: 'Use when',
                dataIndex: 'useWhen',
                key: 'useWhen',
                render: (v: string) => <Text>{v}</Text>,
              },
            ]}
          />
        </Card>

        {/* ===================== Section 3: 6 Scenarios ===================== */}
        <Card className={styles.sectionCard} id="scenarios">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-list-ol" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              3. Six Chained Locator Scenarios
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            Each scenario below has a dedicated builder in the template layer. Expand a panel to
            see the DOM, the NL step syntax, the generated Playwright locator, and the{' '}
            <code>intent_hint</code> JSON.
          </Paragraph>
          <Table
            className={styles.stripedTable}
            size="small"
            pagination={false}
            dataSource={CONVENTION_EXAMPLES}
            rowKey="key"
            columns={[
              {
                title: '#',
                dataIndex: 'key',
                key: 'key',
                width: 36,
                render: (v: string) => <Text strong>{v}</Text>,
              },
              {
                title: 'Scenario',
                dataIndex: 'scenario',
                key: 'scenario',
                render: (v: string) => <Text strong>{v}</Text>,
              },
              {
                title: 'NL step with [] convention',
                dataIndex: 'convention',
                key: 'convention',
                render: (v: string) => <Text code style={{ color: '#0078d4' }}>{v}</Text>,
              },
              {
                title: 'container_type',
                dataIndex: 'containerType',
                key: 'containerType',
                width: 110,
                render: (v: string) => <Tag color="geekblue">{v}</Tag>,
              },
              {
                title: 'Generated Playwright locator',
                dataIndex: 'locator',
                key: 'locator',
                render: (v: string) => (
                  <Text code style={{ fontSize: 12, color: '#595959' }}>{v}</Text>
                ),
              },
            ]}
          />
        </Card>

        {/* ===================== Section 4: Per-Scenario Examples ===================== */}
        <Card className={styles.sectionCard} id="examples">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-magic" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              4. Per-Scenario Examples
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            Click any panel to expand the full example: DOM structure, NL step (write this in your
            test case), generated Playwright locator, and <code>intent_hint</code> JSON.
          </Paragraph>
          <Collapse
            accordion
            className={styles.stripedTable}
            items={SCENARIO_DETAILS.map((s) => ({
              key: s.key,
              label: (
                <Space>
                  <Tag color="blue">{s.containerType}</Tag>
                  <Text strong>{s.title}</Text>
                  <Text code style={{ color: '#0078d4' }}>{s.convention}</Text>
                </Space>
              ),
              children: (
                <Space direction="vertical" size="small" style={{ width: '100%' }}>
                  {/* Live table preview for table scenarios */}
                  {s.tablePreview && s.key === 's4' && (
                    <div>
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        Live preview (Ant Design Table rendering the DOM):
                      </Text>
                      <Table
                        className={styles.stripedTable}
                        size="small"
                        pagination={false}
                        style={{ marginTop: 8, marginBottom: 12 }}
                        columns={ORDERS_TABLE_COLUMNS}
                        dataSource={ORDERS_TABLE_DATA}
                        rowKey="key"
                      />
                    </div>
                  )}

                  <Text type="secondary" style={{ fontSize: 12, marginTop: 4 }}>
                    DOM structure:
                  </Text>
                  <pre className={styles.codeBlockDark}>
                    <code>{s.dom}</code>
                  </pre>

                  <Text type="secondary" style={{ fontSize: 12, marginTop: 8 }}>
                    NL step (write this in your test case):
                  </Text>
                  <pre className={styles.codeBlockDark}>
                    <code>{s.nlStep}</code>
                  </pre>

                  <Text type="secondary" style={{ fontSize: 12, marginTop: 8 }}>
                    Generated Playwright locator:
                  </Text>
                  <pre className={styles.codeBlockDark}>
                    <code>{s.locator}</code>
                  </pre>

                  <Text type="secondary" style={{ fontSize: 12, marginTop: 8 }}>
                    intent_hint JSON (LLM standardizer output):
                  </Text>
                  <pre className={styles.codeBlockDark}>
                    <code>{s.intent}</code>
                  </pre>
                </Space>
              ),
            }))}
          />
        </Card>

        {/* ===================== Section 5: Variable Anchoring ===================== */}
        <Card className={styles.sectionCard} id="variable-anchoring">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-link" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              5. Variable Anchoring for Table Verify
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>{VARIABLE_ANCHORING_TIPS.intro}</Paragraph>

          {/* 5.1 Syntax */}
          <div style={{ marginTop: 16 }}>
            <Text strong>{VARIABLE_ANCHORING_TIPS.syntaxTitle}</Text>
          </div>
          <pre className={styles.codeBlockDark} style={{ marginTop: 8 }}>
            <code>{VARIABLE_ANCHORING_TIPS.syntax}</code>
          </pre>
          <Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
            <Text type="secondary">{VARIABLE_ANCHORING_TIPS.syntaxNote}</Text>
          </Paragraph>

          {/* 5.2 Example */}
          <div style={{ marginTop: 20 }}>
            <Text strong>{VARIABLE_ANCHORING_TIPS.exampleTitle}</Text>
          </div>
          <pre className={styles.codeBlockDark} style={{ marginTop: 8 }}>
            <code>{VARIABLE_ANCHORING_TIPS.exampleStep}</code>
          </pre>
          <Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
            <Text type="secondary">{VARIABLE_ANCHORING_TIPS.exampleNote}</Text>
          </Paragraph>

          {/* 5.3 intent_hint JSON */}
          <div style={{ marginTop: 20 }}>
            <Text strong>{VARIABLE_ANCHORING_TIPS.intentTitle}</Text>
          </div>
          <pre className={styles.codeBlockDark} style={{ marginTop: 8 }}>
            <code>{VARIABLE_ANCHORING_TIPS.intent}</code>
          </pre>
          <Paragraph style={{ marginTop: 8, marginBottom: 0 }}>
            <Text type="secondary">
              The <code>container_anchor.heading</code> tells the verifier which table to scan.
              Without it, the verifier would fall back to the first table on the page.
            </Text>
          </Paragraph>

          {/* 5.4 Exists-semantics */}
          <div style={{ marginTop: 20 }}>
            <Text strong>{VARIABLE_ANCHORING_TIPS.semanticsTitle}</Text>
          </div>
          <Paragraph style={{ marginTop: 8 }}>{VARIABLE_ANCHORING_TIPS.semanticsIntro}</Paragraph>
          <Space direction="vertical" size="small" style={{ width: '100%' }}>
            {VARIABLE_ANCHORING_TIPS.semanticsPoints.map((p, i) => (
              <Text key={i}>
                <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                  <i className="fas fa-check" />
                </Tag>
                {p}
              </Text>
            ))}
          </Space>
          <Paragraph style={{ marginTop: 12, marginBottom: 0 }}>
            <Text type="secondary">{VARIABLE_ANCHORING_TIPS.semanticsNote}</Text>
          </Paragraph>

          {/* 5.5 When to use */}
          <div style={{ marginTop: 20 }}>
            <Text strong>{VARIABLE_ANCHORING_TIPS.whenToUseTitle}</Text>
          </div>
          <Space direction="vertical" size="small" style={{ width: '100%', marginTop: 8 }}>
            {VARIABLE_ANCHORING_TIPS.whenToUse.map((p, i) => (
              <Text key={i}>
                <Tag color="blue" style={{ minWidth: 0, padding: '0 6px' }}>
                  <i className="fas fa-plus" />
                </Tag>
                {p}
              </Text>
            ))}
          </Space>

          {/* 5.6 When NOT to use */}
          <div style={{ marginTop: 16 }}>
            <Text strong>{VARIABLE_ANCHORING_TIPS.whenNotToUseTitle}</Text>
          </div>
          <Space direction="vertical" size="small" style={{ width: '100%', marginTop: 8 }}>
            {VARIABLE_ANCHORING_TIPS.whenNotToUse.map((p, i) => (
              <Text key={i}>
                <Tag color="red" style={{ minWidth: 0, padding: '0 6px' }}>
                  <i className="fas fa-minus" />
                </Tag>
                {p}
              </Text>
            ))}
          </Space>
        </Card>
      </Space>
    </div>
  );
};

export default Tips;
