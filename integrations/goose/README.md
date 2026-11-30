# CloudGPU models in goose

[Download the CloudGPU provider](https://raw.githubusercontent.com/cloudgpu-app/cloudgpu-mcp/main/integrations/goose/custom_cloudgpu.json) to use hosted models in goose Desktop or CLI. Save the file as `custom_cloudgpu.json` in the directory for your system.

| System | Directory |
| --- | --- |
| macOS or Linux | `~/.config/goose/custom_providers/` |
| Windows | `%APPDATA%\Block\goose\config\custom_providers\` |

Create the directory if needed and restart goose. In Desktop, open **Settings → Models → Configure providers**, select **CloudGPU**, and enter your own [CloudGPU API key](https://cloudgpu.app/api?utm_source=goose&utm_medium=referral&utm_campaign=agent_connect&utm_content=model_provider) in the credential field. In the CLI, supply that key through the `CLOUDGPU_API_KEY` environment variable and select the CloudGPU provider. Keep the credential out of the provider JSON.

The configuration offers DeepSeek V4 Pro and Kimi K2.7 Code with streaming. Check the [live model IDs](https://cloudgpu.app/v1/models) and [API rates](https://cloudgpu.app/api) before sending a request. Calls to the model API use your CloudGPU wallet.

For GPU rentals, [add the CloudGPU MCP extension](../downloads/README.md) to goose. The extension can show offers and estimate a job before you approve a rental.

In goose CLI, you can import the GPU server from CloudGPU's [registry manifest](https://raw.githubusercontent.com/cloudgpu-app/cloudgpu-mcp/main/server.json). Save it as `server.json`, then run:

```sh
goose plugin import-server ./server.json --package 0
```

Review the prompt to enable the MCP server. To add the GPU and model API skills as well, run `goose plugin install https://github.com/cloudgpu-app/cloudgpu-mcp.git`.
