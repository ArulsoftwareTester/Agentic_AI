# Project MCP Fields Obsolete Migration Spec

> Version: 1.0 | Date: 2026-06-23 | Status: Executing

---

## 1. Context & Problem

### 1.1 Current State

ProjectEntity has 3 MCP endpoint fields stored in database:
- `McpBaseUrl` ([ProjectEntity.cs:38](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Entity/YiSha.Entity/AIMCPPlaywright/ProjectEntity.cs#L38))
- `OneFormaMcpEndpoint` ([ProjectEntity.cs:45](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Entity/YiSha.Entity/AIMCPPlaywright/ProjectEntity.cs#L45))
- `PlaywrightMcpEndpoint` ([ProjectEntity.cs:52](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Entity/YiSha.Entity/AIMCPPlaywright/ProjectEntity.cs#L52))

Core consumer: [TestCaseController.cs:4641-4661](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Web/YiSha.Admin.WebApi/Controllers/TestCaseController.cs#L4641-L4661) reads DB fields first, falls back to appsettings.

### 1.2 Why Change

- DB-driven MCP config causes confusion (4 projects need manual DB updates)
- Config file already has complete endpoint definitions
- Single source of truth: appsettings.json + environment variables
- Path integrity verified: all 3 endpoints exist in config file

### 1.3 Target State

- DB fields marked `[Obsolete]` but NOT deleted (avoid migration risk)
- TestCaseController reads ONLY from config file
- ProjectController stops writing these fields
- Config file remains single source of truth

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | TestCaseController.cs | 4641-4649 | Read (DB-first → config fallback) | Change to config-only |
| 2 | TestCaseController.cs | 4658 | mcpSource log | Remove DB source check |
| 3 | ProjectController.cs | 50-55 | Write (save form) | Skip these fields on save |
| 4 | ProjectEntity.cs | 38,45,52 | Entity definition | Add [Obsolete] attribute |
| 5 | ProjectCreateOrUpdateInput.cs | 35-37 | API input model | Add [Obsolete] attribute |

### 2.2 Config File (Target Source)

| # | File | Key | Value |
|---|------|-----|-------|
| 1 | appsettings.json | Orchestrator:MCP:BaseUrl | http://localhost:8002 |
| 2 | appsettings.json | Orchestrator:MCP:PlaywrightMcpEndpoint | http://localhost:8002/api/mcp |
| 3 | appsettings.json | Orchestrator:MCP:OneFormaMcpEndpoint | http://localhost:8002/oneforma/mcp |
| 4 | appsettings.Development.json | (same 3 keys) | (same values) |

### 2.3 Environment Variable Override (Preserved)

| # | File | Line | Variable | Action |
|---|------|------|----------|--------|
| 1 | Startup.cs | 164-179 | ORCHESTRATOR_MCP_BASEURL | Keep |
| 2 | Startup.cs | 164-179 | ORCHESTRATOR_MCP_PLAYWRIGHTENDPOINT | Keep |
| 3 | Startup.cs | 164-179 | ORCHESTRATOR_MCP_ONEFORMAENDPOINT | Keep |

---

## 3. Phased Migration Plan

### Phase P1: Obsolete DB Fields and Switch to Config-Only (P0)

**Goal**: Mark DB fields obsolete, TestCaseController reads config file only.

**Changes**:
| File | Change |
|------|--------|
| ProjectEntity.cs | Add `[Obsolete]` to 3 properties |
| ProjectCreateOrUpdateInput.cs | Add `[Obsolete]` to 3 properties |
| TestCaseController.cs | Remove DB read, use config file directly |
| ProjectController.cs | Skip writing 3 obsolete fields |

**Verification**:
- [ ] Build succeeds without errors
- [ ] TestCaseController logs show McpSource=Global
- [ ] MCP endpoints resolve to config file values
- [ ] RunFromStart can login and execute steps

**Rollback**: Revert TestCaseController.cs to DB-first logic

**RunFromStart Impact**: ✅ None — config file has complete endpoint definitions

---

## 4. Path Integrity Verification

### 4.1 Config File Values (Verified)

```
Orchestrator:MCP:BaseUrl              = http://localhost:8002
Orchestrator:MCP:PlaywrightMcpEndpoint = http://localhost:8002/api/mcp
Orchestrator:MCP:OneFormaMcpEndpoint   = http://localhost:8002/oneforma/mcp
```

### 4.2 OrchestratorEngine Fallback (Preserved)

[OrchestratorEngine.cs:68](file:///d:/EDGE/AI/codenew/cn_digital_aitesting_mcpplaywright/YiSha.Business/YiSha.Business/AIMCPPlaywright/Orchestrator/OrchestratorEngine.cs#L68):
```csharp
_playwrightMcpEndpoint = configuration["Orchestrator:MCP:PlaywrightMcpEndpoint"]
    ?? $"{_mcpBaseUrl.TrimEnd('/')}/api/mcp";
```

### 4.3 MCP Server Routes (Verified)

| Route | Purpose |
|-------|---------|
| /api/mcp | Playwright MCP (browser control) |
| /oneforma/mcp | OneForma MCP (business tools) |
| /flow/mcp | Flow MCP (business tools) |

**Conclusion**: Paths will NOT be lost. Config file + OrchestratorEngine fallback + Startup env override provide triple guarantee.

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P1 | Config file missing key | Verified all 3 keys exist | Revert to DB-first | 🟢 |

---

## 6. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| ProjectEntity.cs | P1 | Add [Obsolete] |
| ProjectCreateOrUpdateInput.cs | P1 | Add [Obsolete] |
| TestCaseController.cs | P1 | Config-only read |
| ProjectController.cs | P1 | Skip obsolete fields |

---

*End of Document — Status: Executing*
