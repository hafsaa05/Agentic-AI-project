/* Ready-to-paste setup for each AI client, with the user's MCP URL and token
   filled in. Pure functions so tests can check every snippet without a DOM. */

export type ClientId = 'claude-code' | 'claude-desktop' | 'cursor' | 'vscode' | 'codex' | 'gemini' | 'curl';

export interface ClientConfig {
  id: ClientId;
  label: string;
  /** Where the snippet goes. */
  where: string;
  language: 'bash' | 'json' | 'toml';
  snippet: string;
  note?: string;
}

/** The public MCP endpoint: the API origin when it is separate, else this site's origin. */
export function mcpUrl(apiBase: string, origin: string): string {
  const base = (apiBase || origin).replace(/\/+$/, '');
  return `${base}/mcp`;
}

const PLACEHOLDER = '<your token>';

export function clientConfigs(url: string, token?: string | null): ClientConfig[] {
  const t = token || PLACEHOLDER;
  const auth = `Bearer ${t}`;
  const json = (o: unknown) => JSON.stringify(o, null, 2);
  return [
    {
      id: 'claude-code',
      label: 'Claude Code',
      where: 'Run once in a terminal',
      language: 'bash',
      snippet: `claude mcp add --transport http sir-jee ${url} --header "Authorization: ${auth}"`,
      note: 'Then `claude mcp list` should show sir-jee as connected; `/mcp` in a session lists the tools.',
    },
    {
      id: 'claude-desktop',
      label: 'Claude Desktop',
      where: 'Settings → Developer → Edit Config (claude_desktop_config.json)',
      language: 'json',
      snippet: json({
        mcpServers: {
          'sir-jee': {
            command: 'npx',
            args: ['-y', 'mcp-remote', url, '--header', 'Authorization:${SIRJEE_AUTH}'],
            env: { SIRJEE_AUTH: auth },
          },
        },
      }),
      note: 'Needs Node.js (for npx). Restart Claude Desktop after saving.',
    },
    {
      id: 'cursor',
      label: 'Cursor',
      where: '~/.cursor/mcp.json (or .cursor/mcp.json in a project)',
      language: 'json',
      snippet: json({ mcpServers: { 'sir-jee': { url, headers: { Authorization: auth } } } }),
    },
    {
      id: 'vscode',
      label: 'VS Code',
      where: '.vscode/mcp.json',
      language: 'json',
      snippet: json({ servers: { 'sir-jee': { type: 'http', url, headers: { Authorization: auth } } } }),
    },
    {
      id: 'codex',
      label: 'Codex CLI',
      where: '~/.codex/config.toml',
      language: 'toml',
      snippet: `[mcp_servers.sir-jee]\nurl = "${url}"\nhttp_headers = { "Authorization" = "${auth}" }`,
    },
    {
      id: 'gemini',
      label: 'Gemini CLI',
      where: '~/.gemini/settings.json',
      language: 'json',
      snippet: json({ mcpServers: { 'sir-jee': { httpUrl: url, headers: { Authorization: auth }, timeout: 300000 } } }),
    },
    {
      id: 'curl',
      label: 'Test (curl)',
      where: 'Any terminal: should print a JSON reply naming the server',
      language: 'bash',
      snippet: `curl -s ${url} -H "Authorization: ${auth}" -H "Content-Type: application/json" `
        + `-H "Accept: application/json, text/event-stream" `
        + `-d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"curl","version":"1"}}}'`,
    },
  ];
}

export function hasPlaceholder(snippet: string): boolean {
  return snippet.includes(PLACEHOLDER);
}
