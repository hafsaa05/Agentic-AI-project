import { describe, expect, it } from 'vitest';
import { clientConfigs, hasPlaceholder, mcpUrl } from './clientConfigs';

const URL = 'https://api.sirjee.example/mcp';
const TOKEN = 'sj_mcp_abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG';

describe('Connect page client setup', () => {
  it('builds the MCP URL from the API origin, else the site origin', () => {
    expect(mcpUrl('https://api.sirjee.example/', 'https://sirjee.example')).toBe(URL);
    expect(mcpUrl('', 'http://localhost:5173')).toBe('http://localhost:5173/mcp');
  });

  it('fills the token and URL into every client snippet', () => {
    const configs = clientConfigs(URL, TOKEN);
    expect(configs.map((c) => c.id)).toEqual(['claude-code', 'claude-desktop', 'cursor', 'vscode', 'codex', 'gemini', 'curl']);
    for (const c of configs) {
      expect(c.snippet).toContain(URL);
      expect(c.snippet).toContain(TOKEN);
      expect(hasPlaceholder(c.snippet)).toBe(false);
    }
  });

  it('json snippets parse and carry a Bearer header', () => {
    for (const c of clientConfigs(URL, TOKEN).filter((x) => x.language === 'json')) {
      const text = JSON.stringify(JSON.parse(c.snippet));
      expect(text).toContain(`Bearer ${TOKEN}`);
    }
  });

  it('without a token shows a placeholder, never "undefined"', () => {
    for (const c of clientConfigs(URL, null)) {
      expect(hasPlaceholder(c.snippet)).toBe(true);
      expect(c.snippet).not.toContain('undefined');
    }
  });
});
