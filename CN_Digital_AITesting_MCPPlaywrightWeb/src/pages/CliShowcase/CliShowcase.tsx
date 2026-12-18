import docStyles from '../Documentation/index.module.less';
import cliStyles from './CliShowcase.module.less';

function CliShowcase() {
  return (
    <div className={docStyles['docs-container']}>

      {/* Hero Section */}
      <div className={docStyles['docs-hero']}>
        <span className={docStyles['hero-badge']}><i className="fas fa-terminal" style={{ marginRight: 6 }} /> CI/CD Integration</span>
        <h1>Testing Coworker CLI</h1>
        <p className={docStyles['hero-desc']}>Not just a CLI tool — the complete capability boundary of Testing Coworker called by CI/CD</p>
      </div>

      <div className={docStyles['tech-stack']}>
        <div className={docStyles['tech-item']}>
          <div className={`${docStyles['tech-icon']} ${docStyles['mcp-icon']}`}><i className="fas fa-user-shield"></i></div>
          <div>
            <div style={{ fontWeight: 600 }}>Service Account</div>
            <div style={{ fontSize: 12, color: '#6b7280' }}>Secure Enterprise Access</div>
          </div>
        </div>
        <div className={docStyles['tech-item']}>
          <div className={`${docStyles['tech-icon']} ${docStyles['mcp-icon']}`}><i className="fas fa-terminal"></i></div>
          <div>
            <div style={{ fontWeight: 600 }}>CLI</div>
            <div style={{ fontSize: 12, color: '#6b7280' }}>Developer-Friendly Interface</div>
          </div>
        </div>
        <div className={docStyles['tech-item']}>
          <div className={`${docStyles['tech-icon']} ${docStyles['playwright-icon']}`}><i className="fas fa-bolt"></i></div>
          <div>
            <div style={{ fontWeight: 600 }}>Webhook</div>
            <div style={{ fontSize: 12, color: '#6b7280' }}>Async Scenario Support</div>
          </div>
        </div>
        <div className={docStyles['tech-item']}>
          <div className={`${docStyles['tech-icon']} ${docStyles['playwright-icon']}`}><i className="fas fa-file-code"></i></div>
          <div>
            <div style={{ fontWeight: 600 }}>JUnit</div>
            <div style={{ fontSize: 12, color: '#6b7280' }}>CI Native Understanding</div>
          </div>
        </div>
      </div>

      {/* Transform Statement */}
      <div className={cliStyles['transform-quote']}>
        <i className="fas fa-quote-left" style={{ color: '#0066ff', opacity: 0.4, fontSize: 24, marginRight: 12 }} />
        <span>With this, Testing Coworker transforms from a <strong>'QA Web Tool'</strong> into a <strong>'Quality Infrastructure that the entire R&D pipeline can rely on'</strong></span>
        <i className="fas fa-quote-right" style={{ color: '#0066ff', opacity: 0.4, fontSize: 24, marginLeft: 12 }} />
      </div>

      {/* Role-Based Value Propositions */}
      <h2>Who Benefits?</h2>
      <div className={cliStyles['role-grid']}>
        <div className={docStyles['card']}>
          <div className={cliStyles['role-icon']}><i className="fas fa-cogs"></i></div>
          <h4>DevOps Engineer</h4>
          <p className={docStyles['text-small']}>One command to integrate into CI/CD, no complex scripting needed</p>
        </div>
        <div className={docStyles['card']}>
          <div className={cliStyles['role-icon']}><i className="fas fa-clipboard-check"></i></div>
          <h4>QA Lead</h4>
          <p className={docStyles['text-small']}>Test execution automated, results auto-reported, no manual clicking</p>
        </div>
        <div className={docStyles['card']}>
          <div className={cliStyles['role-icon']}><i className="fas fa-code-branch"></i></div>
          <h4>Developer</h4>
          <p className={docStyles['text-small']}>PR auto-triggers regression, failures immediately visible in JUnit report</p>
        </div>
        <div className={docStyles['card']}>
          <div className={cliStyles['role-icon']}><i className="fas fa-shield-alt"></i></div>
          <h4>Security / Compliance</h4>
          <p className={docStyles['text-small']}>Service accounts independent of users, auditable, revocable, with expiration</p>
        </div>
        <div className={docStyles['card']}>
          <div className={cliStyles['role-icon']}><i className="fas fa-chart-line"></i></div>
          <h4>CTO / CIO</h4>
          <p className={docStyles['text-small']}>Test assets callable by CI/CD, quality gates truly enforced</p>
        </div>
      </div>

      {/* Service Account Authentication Section */}
      <div style={{ margin: '80px 0' }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className={docStyles['hero-badge']}><i className="fas fa-key" style={{ marginRight: 6 }} /> Authentication</span>
          <h2 style={{ marginTop: 16 }}>Service Account Authentication</h2>
          <p className={docStyles['text-large']} style={{ maxWidth: 700, margin: '0 auto' }}>API key with <code>mcp_sk_</code> prefix, SHA256 hashed storage, project-scoped access control</p>
        </div>

        <div className={docStyles['flow-steps']}>
          <div className={docStyles['flow-step']}>
            <div className={docStyles['step-number']}>1</div>
            <div className={docStyles['step-content']}>
              <div className={docStyles['step-title']}>Admin Creates Service Account</div>
              <div className={docStyles['step-desc']}>System generates API key with <code>mcp_sk_</code> prefix. The key is shown only once — store it securely.</div>
            </div>
          </div>
          <div className={docStyles['flow-step']}>
            <div className={docStyles['step-number']}>2</div>
            <div className={docStyles['step-content']}>
              <div className={docStyles['step-title']}>Partner Team Stores API Key Securely</div>
              <div className={docStyles['step-desc']}>Store as environment variable (<code>MCP_TEST_API_KEY</code>) or use <code>mcp-test auth login</code> for interactive login.</div>
            </div>
          </div>
          <div className={docStyles['flow-step']}>
            <div className={docStyles['step-number']}>3</div>
            <div className={docStyles['step-content']}>
              <div className={docStyles['step-title']}>CLI Authenticates with API Key</div>
              <div className={docStyles['step-desc']}>Every request includes <code>Authorization: Bearer mcp_sk_xxx</code> header. Server validates and scopes access to the assigned project.</div>
            </div>
          </div>
        </div>

        <div style={{ marginTop: 40, background: '#f8fafd', borderRadius: 24, padding: 32 }}>
          <h4>Security Features</h4>
          <div className={cliStyles['security-grid']}>
            <div className={cliStyles['security-item']}>
              <i className="fas fa-ban" style={{ color: '#0066ff', marginRight: 10 }} />
              <div>
                <div style={{ fontWeight: 600 }}>Revocable</div>
                <div className={docStyles['text-small']}>Instantly revoke compromised keys</div>
              </div>
            </div>
            <div className={cliStyles['security-item']}>
              <i className="fas fa-clock" style={{ color: '#0066ff', marginRight: 10 }} />
              <div>
                <div style={{ fontWeight: 600 }}>Expirable</div>
                <div className={docStyles['text-small']}>Set TTL on service accounts</div>
              </div>
            </div>
            <div className={cliStyles['security-item']}>
              <i className="fas fa-project-diagram" style={{ color: '#0066ff', marginRight: 10 }} />
              <div>
                <div style={{ fontWeight: 600 }}>Project-Scoped</div>
                <div className={docStyles['text-small']}>Keys limited to specific projects</div>
              </div>
            </div>
            <div className={cliStyles['security-item']}>
              <i className="fas fa-tachometer-alt" style={{ color: '#0066ff', marginRight: 10 }} />
              <div>
                <div style={{ fontWeight: 600 }}>Rate-Limited</div>
                <div className={docStyles['text-small']}>60 requests/min per key</div>
              </div>
            </div>
            <div className={cliStyles['security-item']}>
              <i className="fas fa-fingerprint" style={{ color: '#0066ff', marginRight: 10 }} />
              <div>
                <div style={{ fontWeight: 600 }}>HMAC-SHA256 Webhook Signing</div>
                <div className={docStyles['text-small']}>Verify webhook authenticity</div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Command Reference Section */}
      <div style={{ margin: '80px 0' }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className={docStyles['hero-badge']}><i className="fas fa-list-alt" style={{ marginRight: 6 }} /> Command Reference</span>
          <h2 style={{ marginTop: 16 }}>CLI Command Tree</h2>
        </div>

        <div className={docStyles['code-block']}>
          <span className={docStyles['code-comment']}># mcp-test command tree</span><br />
          mcp-test<br />
          ├── auth login / status<br />
          ├── projects list<br />
          ├── suites list<br />
          ├── environments list<br />
          ├── modules list<br />
          ├── run&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span className={docStyles['code-comment']}># Trigger batch test run</span><br />
          ├── status&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span className={docStyles['code-comment']}># Check batch run status</span><br />
          ├── results&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span className={docStyles['code-comment']}># Get detailed results</span><br />
          ├── cancel&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span className={docStyles['code-comment']}># Cancel running batch</span><br />
          ├── report&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span className={docStyles['code-comment']}># Generate JUnit/JSON report</span><br />
          └── version&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;<span className={docStyles['code-comment']}># Show version &amp; check updates</span>
        </div>

        <h3 style={{ marginTop: 48 }}>Key Command Examples</h3>

        <div className={docStyles['code-block']}>
          <span className={docStyles['code-comment']}># Trigger a batch run and wait for completion</span><br />
          mcp-test run --project "Payment" --env staging --modules Login,Payment --wait --format junit --output results.xml
        </div>

        <div className={docStyles['code-block']}>
          <span className={docStyles['code-comment']}># Check batch run status</span><br />
          mcp-test status 932314063994626048
        </div>

        <div className={docStyles['code-block']}>
          <span className={docStyles['code-comment']}># Get detailed results</span><br />
          mcp-test results 932314063994626048
        </div>

        <div className={docStyles['code-block']}>
          <span className={docStyles['code-comment']}># Generate JUnit report from completed run</span><br />
          mcp-test report 932314063994626048 --format junit --output results.xml
        </div>

        <h3 style={{ marginTop: 48 }}>Exit Codes</h3>
        <table className={docStyles['comparison-table']}>
          <thead>
            <tr>
              <th>Code</th>
              <th>Meaning</th>
              <th>CI/CD Behavior</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><code>0</code></td>
              <td>All tests passed</td>
              <td>Pipeline continues</td>
            </tr>
            <tr>
              <td><code>1</code></td>
              <td>One or more tests failed</td>
              <td>Pipeline fails</td>
            </tr>
            <tr>
              <td><code>2</code></td>
              <td>Invalid arguments</td>
              <td>Pipeline fails</td>
            </tr>
            <tr>
              <td><code>3</code></td>
              <td>Authentication error</td>
              <td>Pipeline fails</td>
            </tr>
            <tr>
              <td><code>4</code></td>
              <td>Network error</td>
              <td>Pipeline fails</td>
            </tr>
            <tr>
              <td><code>5</code></td>
              <td>Timeout</td>
              <td>Pipeline fails</td>
            </tr>
            <tr>
              <td><code>6</code></td>
              <td>No test cases found</td>
              <td>Pipeline fails</td>
            </tr>
            <tr>
              <td><code>130</code></td>
              <td>Process interrupted</td>
              <td>Pipeline cancelled</td>
            </tr>
          </tbody>
        </table>
      </div>

      {/* CI/CD Integration Section */}
      <div style={{ margin: '80px 0' }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className={docStyles['hero-badge']}><i className="fas fa-infinity" style={{ marginRight: 6 }} /> CI/CD Integration</span>
          <h2 style={{ marginTop: 16 }}>Plug Into Any Pipeline</h2>
          <p className={docStyles['text-large']} style={{ maxWidth: 700, margin: '0 auto' }}>First-class support for all major CI/CD platforms. One command, consistent behavior everywhere.</p>
        </div>

        <div className={cliStyles['cicd-grid']}>
          <div className={cliStyles['cicd-card']}>
            <div className={cliStyles['cicd-header']}>
              <i className="fab fa-github" style={{ fontSize: 24, marginRight: 10 }} />
              <h4 style={{ margin: 0 }}>GitHub Actions</h4>
            </div>
            <div className={docStyles['code-block']} style={{ margin: 0 }}>
              <span className={docStyles['code-comment']}># .github/workflows/test.yml</span><br />
              - name: Setup MCP Test CLI<br />
              &nbsp;&nbsp;run: dotnet tool install -g McpTest.Cli<br />
              - name: Run Regression Tests<br />
              &nbsp;&nbsp;env:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;MCP_TEST_API_KEY: {'${{ secrets.MCP_TEST_API_KEY }}'}<br />
              &nbsp;&nbsp;&nbsp;&nbsp;MCP_TEST_SERVER: {'${{ secrets.MCP_TEST_SERVER }}'}<br />
              &nbsp;&nbsp;run: mcp-test run --wait --timeout 600 --format junit --output test-results.xml<br />
              - name: Publish Test Results<br />
              &nbsp;&nbsp;uses: mikepenz/action-junit-report@v4<br />
              &nbsp;&nbsp;if: always()<br />
              &nbsp;&nbsp;with:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;report_paths: test-results.xml
            </div>
          </div>

          <div className={cliStyles['cicd-card']}>
            <div className={cliStyles['cicd-header']}>
              <i className="fab fa-jenkins" style={{ fontSize: 24, marginRight: 10 }} />
              <h4 style={{ margin: 0 }}>Jenkins</h4>
            </div>
            <div className={docStyles['code-block']} style={{ margin: 0 }}>
              <span className={docStyles['code-comment']}>// Jenkinsfile</span><br />
              stage('Regression Test') {'{'}<br />
              &nbsp;&nbsp;steps {'{'}<br />
              &nbsp;&nbsp;&nbsp;&nbsp;sh 'dotnet tool install -g McpTest.Cli || true'<br />
              &nbsp;&nbsp;&nbsp;&nbsp;sh 'mcp-test run --wait --timeout 600 --format junit --output test-results.xml'<br />
              &nbsp;&nbsp;{'}'}<br />
              &nbsp;&nbsp;post {'{'}<br />
              &nbsp;&nbsp;&nbsp;&nbsp;always {'{'} junit 'test-results.xml' {'}'}<br />
              &nbsp;&nbsp;{'}'}<br />
              {'}'}
            </div>
          </div>

          <div className={cliStyles['cicd-card']}>
            <div className={cliStyles['cicd-header']}>
              <i className="fab fa-gitlab" style={{ fontSize: 24, marginRight: 10 }} />
              <h4 style={{ margin: 0 }}>GitLab CI</h4>
            </div>
            <div className={docStyles['code-block']} style={{ margin: 0 }}>
              <span className={docStyles['code-comment']}># .gitlab-ci.yml</span><br />
              regression-test:<br />
              &nbsp;&nbsp;script:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;- mcp-test run --wait --timeout 600 --format junit --output test-results.xml<br />
              &nbsp;&nbsp;artifacts:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;reports:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;junit: test-results.xml
            </div>
          </div>

          <div className={cliStyles['cicd-card']}>
            <div className={cliStyles['cicd-header']}>
              <i className="fab fa-microsoft" style={{ fontSize: 24, marginRight: 10 }} />
              <h4 style={{ margin: 0 }}>Azure DevOps</h4>
            </div>
            <div className={docStyles['code-block']} style={{ margin: 0 }}>
              <span className={docStyles['code-comment']}># azure-pipelines.yml</span><br />
              - script: 'mcp-test run --wait --timeout 600 --format junit --output test-results.xml'<br />
              &nbsp;&nbsp;displayName: 'Run Regression Tests'<br />
              - task: PublishTestResults@2<br />
              &nbsp;&nbsp;condition: always()<br />
              &nbsp;&nbsp;inputs:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;testResultsFiles: 'test-results.xml'
            </div>
          </div>
        </div>
      </div>

      {/* JUnit XML & Webhook Section */}
      <div style={{ margin: '80px 0' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 48 }}>
          <div>
            <span className={docStyles['hero-badge']}><i className="fas fa-file-code" style={{ marginRight: 6 }} /> JUnit XML</span>
            <h2 style={{ marginTop: 16 }}>CI-Native Report Format</h2>
            <p className={docStyles['text-large']}>Standard JUnit XML output understood by every CI/CD platform. No plugins, no adapters — just works.</p>
            <div className={docStyles['code-block']}>
              &lt;?xml version="1.0" encoding="UTF-8"?&gt;<br />
              &lt;testsuites tests="42" failures="2" time="204"&gt;<br />
              &nbsp;&nbsp;&lt;testsuite name="Login" tests="10" failures="1" time="45"&gt;<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&lt;testcase name="Login with valid credentials"<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;classname="Login" time="45"/&gt;<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&lt;testcase name="Login with expired password"<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;classname="Login" time="30"&gt;<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&lt;failure message="Element '#error-msg' not found"<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;type="AssertionError"/&gt;<br />
              &nbsp;&nbsp;&nbsp;&nbsp;&lt;/testcase&gt;<br />
              &nbsp;&nbsp;&lt;/testsuite&gt;<br />
              &lt;/testsuites&gt;
            </div>
          </div>
          <div>
            <span className={docStyles['hero-badge']}><i className="fas fa-bolt" style={{ marginRight: 6 }} /> Webhook</span>
            <h2 style={{ marginTop: 16 }}>Async Callback</h2>
            <p className={docStyles['text-large']}>For long-running test suites, use webhooks instead of polling. Get notified when results are ready.</p>
            <div className={docStyles['flow-steps']}>
              <div className={docStyles['flow-step']}>
                <div className={docStyles['step-number']}>1</div>
                <div className={docStyles['step-content']}>
                  <div className={docStyles['step-title']}>Trigger with Callback URL</div>
                  <div className={docStyles['step-desc']}>Batch run triggered with <code>callbackUrl</code> parameter</div>
                </div>
              </div>
              <div className={docStyles['flow-step']}>
                <div className={docStyles['step-number']}>2</div>
                <div className={docStyles['step-content']}>
                  <div className={docStyles['step-title']}>All Cases Finish</div>
                  <div className={docStyles['step-desc']}>System sends HTTP POST to callback URL with full results</div>
                </div>
              </div>
              <div className={docStyles['flow-step']}>
                <div className={docStyles['step-number']}>3</div>
                <div className={docStyles['step-content']}>
                  <div className={docStyles['step-title']}>Signature Verification</div>
                  <div className={docStyles['step-desc']}>Payload signed with <code>X-MCP-Test-Signature</code> (HMAC-SHA256)</div>
                </div>
              </div>
              <div className={docStyles['flow-step']}>
                <div className={docStyles['step-number']}>4</div>
                <div className={docStyles['step-content']}>
                  <div className={docStyles['step-title']}>Automatic Retries</div>
                  <div className={docStyles['step-desc']}>Retries up to 3 times with exponential backoff (5s, 15s, 45s)</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Configuration File Section */}
      <div style={{ margin: '80px 0' }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 48, alignItems: 'start' }}>
          <div>
            <span className={docStyles['hero-badge']}><i className="fas fa-cog" style={{ marginRight: 6 }} /> Configuration</span>
            <h2 style={{ marginTop: 16 }}>Project Config File</h2>
            <p className={docStyles['text-large']}>Store common settings in <code>.mcp-test.yml</code> so your CI commands stay clean and consistent.</p>
            <div className={docStyles['code-block']}>
              <span className={docStyles['code-comment']}># .mcp-test.yml</span><br />
              version: 1<br />
              server: https://test.example.com<br />
              project: Payment Platform<br />
              environment: staging<br />
              run:<br />
              &nbsp;&nbsp;modules:<br />
              &nbsp;&nbsp;&nbsp;&nbsp;- Login<br />
              &nbsp;&nbsp;&nbsp;&nbsp;- Payment<br />
              &nbsp;&nbsp;timeout: 600<br />
              &nbsp;&nbsp;poll_interval: 10<br />
              reporting:<br />
              &nbsp;&nbsp;format: junit<br />
              &nbsp;&nbsp;output: test-results.xml
            </div>
          </div>
          <div>
            <h3>Configuration Precedence</h3>
            <p className={docStyles['text-large']}>When the same setting is defined in multiple places, the highest-priority source wins:</p>
            <div className={cliStyles['precedence-list']}>
              <div className={cliStyles['precedence-item']}>
                <div className={cliStyles['precedence-rank']}>1</div>
                <div>
                  <div style={{ fontWeight: 600 }}>CLI Flags</div>
                  <div className={docStyles['text-small']}>Highest priority — <code>--project</code>, <code>--env</code>, etc.</div>
                </div>
              </div>
              <div className={cliStyles['precedence-item']}>
                <div className={cliStyles['precedence-rank']}>2</div>
                <div>
                  <div style={{ fontWeight: 600 }}>Environment Variables</div>
                  <div className={docStyles['text-small']}><code>MCP_TEST_API_KEY</code>, <code>MCP_TEST_SERVER</code>, etc.</div>
                </div>
              </div>
              <div className={cliStyles['precedence-item']}>
                <div className={cliStyles['precedence-rank']}>3</div>
                <div>
                  <div style={{ fontWeight: 600 }}>Project Config</div>
                  <div className={docStyles['text-small']}><code>.mcp-test.yml</code> in project root</div>
                </div>
              </div>
              <div className={cliStyles['precedence-item']}>
                <div className={cliStyles['precedence-rank']}>4</div>
                <div>
                  <div style={{ fontWeight: 600 }}>User Config</div>
                  <div className={docStyles['text-small']}><code>~/.mcp-test/config.yml</code> (global defaults)</div>
                </div>
              </div>
              <div className={cliStyles['precedence-item']}>
                <div className={cliStyles['precedence-rank']}>5</div>
                <div>
                  <div style={{ fontWeight: 600 }}>Built-in Defaults</div>
                  <div className={docStyles['text-small']}>Lowest priority — sensible defaults</div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Architecture Diagram */}
      <div className={docStyles['arch-diagram']}>
        <h2 style={{ color: 'white', marginBottom: 8 }}>CLI Architecture</h2>
        <p style={{ color: '#a0b8cc', marginBottom: 32 }}>From CI/CD Pipeline to Platform API — A Three-Layer Request Flow</p>
        <div className={docStyles['arch-layers']}>
          <div className={docStyles['layer']}>
            <div className={docStyles['layer-title']}>Layer 3: CI/CD Pipeline</div>
            <p style={{ color: '#cbd5e0', fontSize: 14 }}>GitHub Actions / Jenkins / GitLab CI / Azure DevOps</p>
            <p style={{ color: '#94a3b8', marginTop: 8 }}>Each pipeline calls <code>mcp-test</code> with consistent arguments and receives standard JUnit XML output.</p>
          </div>
          <div className={docStyles['layer']}>
            <div className={docStyles['layer-title']}>Layer 2: mcp-test CLI</div>
            <p style={{ color: '#cbd5e0', fontSize: 14 }}>Command Parser → API Client → Polling Engine → Report Generator</p>
            <p style={{ color: '#94a3b8', marginTop: 8 }}>The CLI handles authentication, request construction, long-polling for async results, and JUnit/JSON report generation.</p>
          </div>
          <div className={docStyles['layer']}>
            <div className={docStyles['layer-title']}>Layer 1: Platform API</div>
            <p style={{ color: '#cbd5e0', fontSize: 14 }}>CliController → CliRunBLL → TestCaseEnqueueService → AI Agent</p>
            <p style={{ color: '#94a3b8', marginTop: 8 }}>The backend validates the service account, enqueues test cases, orchestrates AI Agent execution, and returns structured results.</p>
          </div>
        </div>
      </div>

      {/* V6/V7 Commands Section */}
      <div style={{ margin: '80px 0' }}>
        <div style={{ textAlign: 'center', marginBottom: 40 }}>
          <span className={docStyles['hero-badge']}><i className="fas fa-rocket" style={{ marginRight: 6 }} /> V6/V7 Commands</span>
          <h2 style={{ marginTop: 16 }}>New CLI Commands &amp; Verification Flows</h2>
          <p className={docStyles['text-large']} style={{ maxWidth: 700, margin: '0 auto' }}>
            Auto-generated artifacts, hash-based migrations, HelperManifest UI, and post-fix verification commands for V6/V7 releases.
          </p>
        </div>

        {/* Section 1: V6 Auto-Generated Artifacts */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-cube" style={{ marginRight: 10, color: '#0066ff' }} />
          V6 Auto-Generated Artifacts
        </h3>
        <p className={docStyles['text-large']}>
          The MCP server automatically regenerates these JSON artifacts on every startup. They power the HelperManifest UI and test-impact analysis.
        </p>
        <table className={docStyles['comparison-table']}>
          <thead>
            <tr>
              <th>Artifact</th>
              <th>Path</th>
              <th>Generated When</th>
              <th>Content</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td><code>helper_manifest.json</code></td>
              <td><code>CN_Digital_AITesting_MCPPlaywrightCMP/helper_manifest.json</code></td>
              <td>Every MCP startup</td>
              <td>223 helpers, 62 duplicates, 4 dead code (helper signatures extracted from all template files)</td>
            </tr>
            <tr>
              <td><code>test_impact_map.json</code></td>
              <td><code>CN_Digital_AITesting_MCPPlaywrightCMP/test_impact_map.json</code></td>
              <td>Every MCP startup</td>
              <td>21 templates &times; 53 four_tuples &rarr; case_ids mapping (answers &ldquo;which cases to regression-test when helper X changes&rdquo;)</td>
            </tr>
          </tbody>
        </table>

        {/* Section 2: V6 P5 TemplateHash Migration */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-database" style={{ marginRight: 10, color: '#0066ff' }} />
          V6 P5 TemplateHash Migration
        </h3>
        <p className={docStyles['text-large']}>
          Idempotent EF migration that adds the <code>TemplateHash</code> column to <code>CapabilityLearnedEntity</code> and backfills existing records.
        </p>
        <div className={docStyles['code-block']}>
          <pre>{String.raw`# EF migration (idempotent - column may already exist)
cd cn_digital_aitesting_mcpplaywright/YiSha.Web/YiSha.Admin.WebApi
dotnet ef migrations add AddTemplateHashToCapabilityLearned
dotnet ef database update

# Backfill existing records (54 records set to empty hash -> force re-sediment on next run)
# Done automatically by migration`}</pre>
        </div>

        {/* Section 3: V6 P9 HelperManifest UI */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-window-maximize" style={{ marginRight: 10, color: '#0066ff' }} />
          V6 P9 HelperManifest UI
        </h3>
        <p className={docStyles['text-large']}>
          A dedicated UI route that surfaces the P7 manifest data and P8 test-impact map for inspection.
        </p>
        <div className={docStyles['card']} style={{ marginBottom: 16 }}>
          <div style={{ fontWeight: 600, marginBottom: 8 }}>
            <i className="fas fa-link" style={{ marginRight: 8, color: '#0066ff' }} />
            URL: <a href="http://localhost:5173/helper-manifest" target="_blank" rel="noreferrer">http://localhost:5173/helper-manifest</a>
          </div>
          <div className={docStyles['text-small']}>
            Entry: Top nav &rarr; Docs dropdown &rarr; Helper Manifest
          </div>
        </div>
        <div className={cliStyles['security-grid']}>
          <div className={cliStyles['security-item']}>
            <i className="fas fa-search" style={{ color: '#0066ff', marginRight: 10 }} />
            <div>
              <div style={{ fontWeight: 600 }}>Search</div>
              <div className={docStyles['text-small']}>Find helpers by name</div>
            </div>
          </div>
          <div className={cliStyles['security-item']}>
            <i className="fas fa-filter" style={{ color: '#0066ff', marginRight: 10 }} />
            <div>
              <div style={{ fontWeight: 600 }}>Filter</div>
              <div className={docStyles['text-small']}>all / shared / overridden / orphan</div>
            </div>
          </div>
          <div className={cliStyles['security-item']}>
            <i className="fas fa-project-diagram" style={{ color: '#0066ff', marginRight: 10 }} />
            <div>
              <div style={{ fontWeight: 600 }}>Project Dropdown</div>
              <div className={docStyles['text-small']}>Scope to one project</div>
            </div>
          </div>
          <div className={cliStyles['security-item']}>
            <i className="fas fa-code" style={{ color: '#0066ff', marginRight: 10 }} />
            <div>
              <div style={{ fontWeight: 600 }}>Code Snippet Expand</div>
              <div className={docStyles['text-small']}>Inline source preview</div>
            </div>
          </div>
        </div>
        <p className={docStyles['text-small']} style={{ marginTop: 12, color: '#6b7280' }}>
          Shows P7 manifest data + P8 test_impact_map data.
        </p>

        {/* Section 4: Service Restart Commands */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-power-off" style={{ marginRight: 10, color: '#0066ff' }} />
          Service Restart Commands
        </h3>
        <p className={docStyles['text-large']}>
          Standard restart sequences for the three services. Always check port occupancy first to avoid orphaned processes.
        </p>
        <div className={docStyles['code-block']}>
          <pre>{String.raw`# MCP Server (port 8002)
netstat -ano | findstr :8002
Stop-Process -Id <PID> -Force
cd D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP
python main.py

# Backend (port 5001)
netstat -ano | findstr :5001
Stop-Process -Id <PID> -Force
cd D:\EDGE\AI\codenew\cn_digital_aitesting_mcpplaywright\YiSha.Web\YiSha.Admin.WebApi
dotnet run

# Frontend (port 5173)
netstat -ano | findstr :5173
cd D:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightWeb
npm run dev`}</pre>
        </div>

        {/* Section 5: B7 Fix Verification (radix-ui modal detection) */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-bug" style={{ marginRight: 10, color: '#dc2626' }} />
          B7 Fix Verification &mdash; radix-ui Modal Detection
        </h3>
        <p className={docStyles['text-large']}>
          After updating <code>side_effect_detector.py</code> with four new radix-ui/shadcn selectors, run this flow to confirm modal detection.
        </p>
        <div className={docStyles['code-block']}>
          <pre>{String.raw`# After updating side_effect_detector.py (added 4 radix-ui/shadcn selectors):
# 1. Restart MCP server (see above)
# 2. Run centrifuge_pricing case
# 3. Check MCP log for modal_count > 0:
#    grep "modal_count" CN_Digital_AITesting_MCPPlaywrightCMP/logs/mcp-$(date).log
# 4. Expected: Step 7 "Click the 'Create' button" passes, no MODAL_NOT_OPENED error`}</pre>
        </div>

        {/* Section 6: B9 AutoJob Slow SQL Verification */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-stopwatch" style={{ marginRight: 10, color: '#dc2626' }} />
          B9 Fix Verification &mdash; AutoJob Slow SQL
        </h3>
        <p className={docStyles['text-large']}>
          After updating <code>PostTestCaseToAIAgentJob.cs</code> and <code>StartupConsistencyCheckService.cs</code>, verify the AutoJob query time is back under 500ms.
        </p>
        <div className={docStyles['code-block']}>
          <pre>{String.raw`# After updating PostTestCaseToAIAgentJob.cs + StartupConsistencyCheckService.cs:
# 1. Restart backend (see above)
# 2. Trigger AutoJob (wait for next schedule or run manually)
# 3. Check backend log for query time:
#    grep "GetRunningLight" cn_digital_aitesting_mcpplaywright/YiSha.Web/YiSha.Admin.WebApi/bin/Debug/net8.0/logs/$(date).log
# 4. Expected: query time < 500ms (was 18s+)
# 5. Check ADO.NET connection pool: no more timeouts`}</pre>
        </div>

        {/* Section 7: Database Diagnostic Queries */}
        <h3 style={{ marginTop: 48 }}>
          <i className="fas fa-table" style={{ marginRight: 10, color: '#0066ff' }} />
          Database Diagnostic Queries
        </h3>
        <p className={docStyles['text-large']}>
          Quick SQL snippets to verify V6 P5 records, V6 P2 async runs, and B1 CapabilityGap project-field normalization.
        </p>
        <div className={docStyles['code-block']}>
          <pre>{`-- Check CapabilityLearned records (V6 P5 TemplateHash)
SELECT TOP 10 Id, ProjectId, Context, Action, TargetType, Confidence, TemplateHash, BaseIsDelete
FROM CapabilityLearnedEntity
WHERE BaseIsDelete = 0
ORDER BY BaseModifyTime DESC

-- Check TestCaseRunHistory (V6 P2 async, B9 slow SQL fix)
SELECT TOP 10 Id, RunGuid, RunStatus, RunResult, StartRunTime, EndRunTime
FROM TestCaseRunHistoryEntity
WHERE RunStatus IN (1, 5)  -- Running, Recording
ORDER BY BaseCreateTime DESC

-- Check CapabilityGap (B1 project field)
SELECT Id, Project, ErrorPattern, RootCauseCode, IsCascadedFailure
FROM CapabilityGapEntity
WHERE BaseIsDelete = 0
ORDER BY BaseCreateTime DESC`}</pre>
        </div>
      </div>

      {/* Footer */}
      <div className={docStyles['docs-footer']}>
        <div>© Centific 2026 · Testing Coworker CLI · Enterprise AI Quality Infrastructure</div>
        <div>
          <a href="#">Terms</a>
          <a href="#">Privacy</a>
          <a href="#">SOC2/GDPR</a>
          <a href="#">Documentation</a>
        </div>
      </div>
    </div>
  );
}

export default CliShowcase;
