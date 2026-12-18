// HelperManifest page — API service
// P9 (v6 Spec): Fetches the merged P7+P8 payload from MCP Starlette server.
// Spec: MCPPlaywright-Platform-Stability-v6-Spec.md Phase P9 (L558-674)
import axios from 'axios';
import type { HelperManifestResponse } from './types';

// The MCP Starlette server (port 8002) hosts the P9 endpoint under /api2
// (separate from /api which is reserved for MCP protocol mounts).
// The endpoint is read-only and returns a merged P7+P8 payload.
const MCP_BASE_URL = 'http://localhost:8002';

// Standalone axios instance — do NOT use the shared axiosInstance because:
//  1. The shared instance targets the C# backend (port 5001) with Tag-based
//     response validation that doesn't apply to MCP responses.
//  2. MCP returns a plain JSON object (no Tag/Message envelope).
//  3. We want a shorter timeout (15s) since this is dev-time data.
const mcpAxios = axios.create({
  baseURL: MCP_BASE_URL,
  timeout: 15000,
});

/**
 * Fetch the merged Helper Manifest + Test Impact Map payload.
 *
 * Calls MCP `/api2/helper-manifest` (Starlette route registered in main.py).
 * Returns a combined payload with both P7 (manifest) and P8 (impact map)
 * data plus pre-computed aggregate stats.
 *
 * On failure, throws an Error with a human-readable message. The caller
 * (HelperManifest page) catches and displays an error banner.
 */
export const fetchHelperManifest = async (): Promise<HelperManifestResponse> => {
  const { data } = await mcpAxios.get<HelperManifestResponse>('/api2/helper-manifest');
  return data;
};
