/**
 * Simple API utilities for the UI Navigator backend.
 * Primary communication now happens over WebSocket (see useNavigator.ts).
 */

const API_BASE = '/api';

export async function healthCheck(): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE}/health`);
    return res.ok;
  } catch {
    return false;
  }
}
