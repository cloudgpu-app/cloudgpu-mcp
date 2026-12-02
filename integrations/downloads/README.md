# Install CloudGPU in your agent

[Download the client files](https://github.com/cloudgpu-app/cloudgpu-mcp/releases/tag/agent-client-downloads-1) · [CloudGPU MCP documentation](https://cloudgpu.app/docs/mcp)

| Client | Install |
| --- | --- |
| Claude Desktop on macOS and Windows | Download [cloudgpu-claude-desktop.mcpb](https://github.com/cloudgpu-app/cloudgpu-mcp/releases/download/agent-client-downloads-1/cloudgpu-claude-desktop.mcpb), open it with Claude Desktop and review the install dialog. The bundle includes the MCP server and its JavaScript dependencies. Desktop extension policy may require admin approval. |
| Codex desktop | Import the [desktop plugin ZIP](https://github.com/cloudgpu-app/cloudgpu-mcp/releases/download/agent-desktop-2026.11.29/cloudgpu-desktop-plugin.zip) on clients offering plugin uploads, or add the marketplace URL `https://github.com/cloudgpu-app/cloudgpu-mcp` in Plugins. |
| Codex CLI | `codex mcp add cloudgpu -- npx -y cloudgpu-mcp@0.16.10` |
| Claude Code | `claude mcp add cloudgpu -- npx -y cloudgpu-mcp@0.16.10` |
| Cursor desktop | [Open the CloudGPU installer in Cursor](https://cursor.com/install-mcp?name=CloudGPU&config=eyJ1cmwiOiJodHRwczovL2Nsb3VkZ3B1LmFwcC9tY3AifQ%3D%3D). Review the server URL `https://cloudgpu.app/mcp` and approve account access in your browser. For local tools, use the stdio configuration below. |
| Cursor desktop / CLI (local), Cline, Windsurf, Qoder IDE | In [cloudgpu-agent-configs.zip](https://github.com/cloudgpu-app/cloudgpu-mcp/releases/download/agent-client-downloads-1/cloudgpu-agent-configs.zip), use your OS folder's **stdio.json** in the client's MCP settings. |
| GitHub Copilot in VS Code | [Install in VS Code](https://insiders.vscode.dev/redirect/mcp/install?name=cloudgpu&config=%7B%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Fcloudgpu.app%2Fmcp%22%7D) or [VS Code Insiders](https://insiders.vscode.dev/redirect/mcp/install?name=cloudgpu&config=%7B%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Fcloudgpu.app%2Fmcp%22%7D&quality=insiders). Confirm the hosted server in your editor. For manual configuration, merge **vscode.json** into the project's `.vscode/mcp.json`. |
| GitHub Copilot CLI | Merge **copilot-cli.json** into `~/.copilot/mcp-config.json`. Review tool permissions in the client. |
| OpenCode desktop / CLI | Merge **opencode.json** into the OpenCode configuration. |
| goose desktop / CLI | [Open the goose desktop installer](https://goose-docs.ai/extension?cmd=npx&arg=-y&arg=cloudgpu-mcp%400.16.10&id=cloudgpu&name=CloudGPU&description=Compare%20GPU%20offers). For manual configuration, merge the **cloudgpu** entry in **goose.yaml** into your goose extensions. The JSON syntax in this file is valid YAML. To use the hosted model API, [install the goose provider](../goose/README.md). |
| Devin Desktop (Local) / Devin CLI | Run `devin mcp add cloudgpu https://cloudgpu.app/mcp` in your project. For a shared project on version 3000.3 or later, merge the [downloadable Devin config](https://github.com/cloudgpu-app/cloudgpu-mcp/raw/refs/heads/main/integrations/downloads/cloudgpu-devin.json) into `.devin/mcp_config.json`. |
| 5ire desktop | [Download the 5ire installer](https://github.com/cloudgpu-app/cloudgpu-mcp/raw/refs/heads/main/integrations/downloads/cloudgpu-5ire.html), open the saved HTML locally, select your OS and confirm in 5ire. |
| Continue IDE / CLI | [Download the Continue block](https://github.com/cloudgpu-app/cloudgpu-mcp/raw/refs/heads/main/integrations/downloads/cloudgpu-continue.yaml) to `.continue/mcpServers/cloudgpu.yaml` in your project. The block connects to CloudGPU over Streamable HTTP. |
| Zed | Merge **zed.json** into your settings. |
| Gemini CLI | Clone the [public extension](https://github.com/cloudgpu-app/cloudgpu-mcp) with `git clone --depth 1 https://github.com/cloudgpu-app/cloudgpu-mcp cloudgpu-gemini`, then run `gemini extensions install ./cloudgpu-gemini`. Review the permissions prompt. |
| Antigravity | `agy plugin install https://github.com/cloudgpu-app/cloudgpu-mcp` |
| Kiro IDE / CLI | [Add to Kiro IDE](https://github.com/cloudgpu-app/cloudgpu-mcp#kiro-ide). CLI: `kiro-cli mcp add --name cloudgpu --command npx --args '["-y","cloudgpu-mcp@0.16.10"]'`. |
| Qoder desktop | [Download the Qoder plugin ZIP](https://github.com/cloudgpu-app/cloudgpu-mcp/releases/download/agent-client-downloads-1/cloudgpu-qoder.zip). Open **Extensions → Plugins → Add Plugins → Import Plugin** and select the ZIP. The MCP server and its dependencies are included. Requires a Qoder client with a bundled Node.js runtime of version 18.3 or later. |
| Qoder CLI | `qoder mcp add cloudgpu -- npx -y cloudgpu-mcp@0.16.10` |
| Kilo Code CLI / IDE | In **cloudgpu-agent-configs.zip**, merge the **mcp** section from **opencode.json** into Kilo’s own `kilo.jsonc`, or enter the local command in Settings → MCP. |
| Hermes Agent | `hermes plugins install cloudgpu-app/hermes-cloudgpu --enable` installs the [CloudGPU model provider](https://github.com/cloudgpu-app/hermes-cloudgpu). |
| WorkBuddy desktop / CodeBuddy Code | In WorkBuddy’s Plugins → +, add `https://github.com/cloudgpu-app/cloudgpu-mcp` as a marketplace and select CloudGPU. In CodeBuddy Code, run `/plugin marketplace add cloudgpu-app/cloudgpu-mcp`, then `/plugin install cloudgpu@cloudgpu`. |
| WorkBuddy public Connector market | **cloudgpu-workbuddy.zip** is the publisher connector package for marketplace review. Desktop installation from the public marketplace requires a published connector. On clients offering custom HTTP MCP with OAuth, enter `https://cloudgpu.app/mcp` and sign in. |

For configuration files, copy only the CloudGPU entry into the corresponding section of your existing settings. Local npx launchers need Node.js and npm. The CLI commands above use a POSIX shell. For Windows stdio clients the archive includes a cmd.exe launcher. Client policy and client version can affect local extensions and OAuth.

For the standalone CloudGPU CLI, [download the npm package](https://registry.npmjs.org/cloudgpu-mcp/-/cloudgpu-mcp-0.16.10.tgz) and run `npm install -g ./cloudgpu-mcp-0.16.10.tgz`, or install directly with `npm install -g cloudgpu-mcp@0.16.10`. Run `cloudgpu --help` to check installation.

For local MCP, ask the client to call `get_agent_readiness` and show the result. This first check requires no API key or rental. Use the user's browser to authorize account access when needed. A rental requires an approved billing quote. Direct installation and public marketplace review proceed separately.
