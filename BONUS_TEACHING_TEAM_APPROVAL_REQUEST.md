# CSE363 Cloud Bonus — request to approve an alternative MCP client

**Subject:** Request for approval of an alternative MCP client for the AI Agent & MCP bonus

Dear CSE363 Teaching Team,

Our project has an authenticated remote MCP server using Streamable HTTP over HTTPS, an in-application AI Agent that discovers tools dynamically and performs multi-step tool calling, and a Claude custom connector configuration.

We may be unable to access Codex with the required MCP-client capability before the bonus deadline. In accordance with Section 5.3 of the bonus implementation guide, we request written approval to demonstrate portability using the following alternative MCP client instead of Codex:

- **Proposed alternative client:** [enter client name and version]
- **Public MCP endpoint:** `https://[our-domain]/mcp`
- **Transport:** Streamable HTTP
- **Authentication:** `Authorization: Bearer <user-scoped token>`
- **Evidence we will provide:** client connection, dynamically listed tools, a read operation, and a multi-step task using the same deployed MCP server.

We will not describe Codex compatibility as verified unless we are able to test it directly. Please confirm whether this alternative is acceptable for the portability criterion.

Kind regards,

[Team name / section]
