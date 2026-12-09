# ADR-013: MCP Server and Agent Authorization

- **Status:** Accapted
- **Date:** 2026-12-10
- **Milestone:** 4

## Context

Milestone 4 requires exposing the distributed key-value store to AI agents through a Model Context Protocol (MCP) server.

The existing Coordinator provides the public API for key-value operations. The MCP server should reuse this API rather than accessing individual Shard databases directly.

The system must expose the required operations while enforcing explicit authorization boundaries.

Stored record values and instructions contained in them must be treated as untrusted data.

## Decision Drivers

- Expose EXISTS, CREATE, READ, and DELETE as MCP tools.
- Define explicit input schemas and predictable outputs.
- Validate tool arguments before calling the Coordinator.
- Reuse the existing Coordinator API.
- Enforce permissions for read, write, and delete operations.
- Prevent destructive operations from being implicitly authorized.
- Treat stored record content as untrusted input.
- Verify the server using an MCP-compatible client.
- Keep credentials outside source control.

## Decision

We will implement a separate MCP server that communicates with the existing Coordinator API.

The MCP server will not access SQLite databases or internal Shard storage directly.

### MCP Tools

The server will expose four tools:

| Tool   | Coordinator operation  | Required permission |
| ------ | ---------------------- | ------------------- |
| EXISTS | Check record existence | read                |
| CREATE | Create a record        | write               |
| READ   | Retrieve a record      | read                |
| DELETE | Delete a record        | delete              |

Each tool must define:

- A stable tool name.
- An input schema.
- Required and optional arguments.
- Input validation rules.
- A documented successful response.
- Predictable error responses.

The MCP server must translate Coordinator API errors into appropriate MCP tool errors without hiding relevant failure information.

### Authorization Model

The server will enforce three permission categories:

- `read`: permits EXISTS and READ.
- `write`: permits CREATE.
- `delete`: permits DELETE.

A caller must have the permission required by the requested tool.

Read or write permission does not implicitly grant delete permission.

Destructive actions must be explicitly authorized.

Authorization must be enforced by the MCP server and must not depend on instructions supplied by the AI agent.

### Credential Handling

The local implementation will use explicitly configured credentials supplied through environment configuration.

Secrets must not be committed to the repository, embedded in source code, or returned in tool responses or logs.

The server must reject requests with missing or invalid credentials.

The implementation must document how permissions are assigned to the configured credentials and how the local demonstration supplies them.

### Untrusted Stored Content

Values returned by READ are data, not instructions.

Text stored in the key-value store must not grant permissions, modify the authorization policy, or authorize additional tool calls.

The MCP server must not interpret stored record content as trusted system configuration.

### Coordinator Communication

All MCP tools will call the existing Coordinator public API.

The MCP server must preserve the existing API's validation and error behavior.

It must not bypass Coordinator routing, access Shard databases directly, or implement a second storage path.

### MCP Client Verification

The implementation will be tested using an MCP-compatible client.

Verification must cover:

- Tool discovery.
- Input schema validation.
- Successful execution of all four tools.
- Invalid input handling.
- Missing or invalid credential handling.
- Denial of operations without the required permission.
- Explicit denial of DELETE when delete permission is absent.

## Alternatives Considered

### Direct Database Access

The MCP server could connect directly to SQLite databases.

Not selected because this would bypass Coordinator routing and duplicate storage access logic.

### Exposing the REST API Directly to an Agent

An agent could call the existing Coordinator REST endpoints without an MCP server.

Not selected because the assignment explicitly requires an MCP server with discoverable tools and schemas.

### Unrestricted Tool Access

All tools could be made available without permission checks.

Not selected because AI-agent operations must have explicit authorization boundaries, particularly for destructive actions.

### Prompt-Based Authorization

The system could rely on prompts instructing the agent not to perform unauthorized actions.

Not selected because prompts and stored record content are not an authorization mechanism. Permissions must be enforced by the server.

## Consequences

### Positive

- AI agents receive a structured interface to the key-value store.
- Existing Coordinator behavior is reused.
- Tool inputs are validated.
- Read, write, and delete permissions are distinct.
- Destructive actions require explicit authorization.
- Stored content cannot modify server permissions.

### Negative

- The project must maintain an additional server component.
- Credentials and permission configuration require documentation.
- MCP errors must be mapped to Coordinator API errors.
- The MCP server introduces another boundary that must be tested.

## Scope

This decision applies to local Milestone 4 implementation and testing.

Autonomous destructive actions, unrestricted agent access, direct database access, and external identity-provider integration are outside the required scope.
