# MCP Server

## Purpose

The system must expose the key-value store to AI agents through an MCP server with validated tools and explicit authorization boundaries.

## ADDED Requirements

### Requirement: MCP Tool Interface

The MCP server MUST expose the following tools:

- EXISTS
- CREATE
- READ
- DELETE

Each tool MUST define an input schema and documented output behavior.

The MCP server MUST communicate with the existing Coordinator API rather than accessing Shard storage directly.

#### Scenario: List available tools

- WHEN an MCP client connects to the server
- THEN the server MUST expose EXISTS, CREATE, READ, and DELETE.

### Requirement: EXISTS Tool

The MCP server MUST provide an EXISTS tool that checks whether a record exists.

#### Scenario: Check an existing record

- WHEN an authorized client invokes EXISTS with a valid table and partition key
- THEN the server MUST return the existence result from the Coordinator.

### Requirement: CREATE Tool

The MCP server MUST provide a CREATE tool that creates a record.

#### Scenario: Create a record

- WHEN an authorized client invokes CREATE with valid input
- THEN the server MUST forward the request to the Coordinator
- AND return the operation result.

### Requirement: READ Tool

The MCP server MUST provide a READ tool that retrieves a record.

#### Scenario: Read an existing record

- WHEN an authorized client invokes READ with a valid table and partition key
- THEN the server MUST return the record result from the Coordinator.

### Requirement: DELETE Tool

The MCP server MUST provide a DELETE tool that deletes a record.

#### Scenario: Delete a record

- WHEN a client with delete permission invokes DELETE with valid input
- THEN the server MUST forward the request to the Coordinator
- AND return the operation result.

### Requirement: Input Validation and Error Handling

Every MCP tool MUST validate its input against its declared schema.

The server MUST return predictable errors for invalid input, missing records, authorization failures, and Coordinator errors.

#### Scenario: Invalid tool input

- WHEN a client invokes a tool with invalid arguments
- THEN the server MUST reject the request with a validation error.

#### Scenario: Coordinator unavailable

- WHEN the Coordinator cannot process a tool request
- THEN the MCP server MUST return a controlled error
- AND MUST NOT report the operation as successful.

### Requirement: MCP Authorization

The MCP server MUST enforce authorization for operations.

Read, write, and delete permissions MUST be distinguishable.

Destructive operations MUST NOT be implicitly authorized.

#### Scenario: Read-only client

- WHEN a client has read permission but does not have write or delete permission
- THEN it MAY invoke EXISTS and READ
- AND CREATE and DELETE MUST be rejected.

#### Scenario: Client without delete permission

- WHEN a client attempts DELETE without delete permission
- THEN the server MUST reject the operation
- AND the record MUST remain unchanged.

#### Scenario: Authorized write

- WHEN a client has write permission and invokes CREATE with valid input
- THEN the operation MAY proceed through the Coordinator.

### Requirement: Untrusted Stored Content

The MCP server MUST treat stored record values as untrusted data.

Instructions contained in stored values MUST NOT change the server's authorization rules or grant additional tool permissions.

#### Scenario: Read a record containing instructions

- WHEN an agent reads a record whose value contains instruction-like text
- THEN the content MUST be returned as data
- AND MUST NOT be interpreted by the MCP server as an authorization command.

### Requirement: MCP Client Verification

The MCP server MUST be verified using an MCP-compatible client.

#### Scenario: Demonstrate the MCP interface

- WHEN an MCP client connects to the running server
- THEN the four required tools MUST be discoverable and callable according to their authorization permissions.
