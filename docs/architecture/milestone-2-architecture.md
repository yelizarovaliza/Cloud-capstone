# Milestone 2 Architecture

## 1. Status and Scope

Milestone 2 implements a lightweight distributed key-value store with
a Coordinator and independently operating Shards.

The accepted architecture decisions are:

- ADR-004: HTTP REST with JSON and OpenAPI 3.1.
- ADR-005: SHA-256 consistent hashing with 128 virtual nodes per Shard.
- ADR-006: a single opaque partition key.

The application is implemented using Python and FastAPI. The Coordinator
manages table definitions, Shard registration, and request routing.
Each Shard stores records in its own SQLite database.

The Coordinator and two Shards have been started and tested locally.
Shard registration, record creation, and read-after-write behavior have
been verified through the running application.

A custom Java YCSB binding has been implemented and used to run
Workload D locally. The Load and Run results are recorded in
`docs/testing/concurrency-and-test-behavior.md`.

AWS deployment has not been performed. Terraform configuration,
validation, and planning do not constitute evidence of a live deployment.

## 2. Logical Architecture

The following diagram describes the application components and
communication paths.

```text
                         Client
                           |
                           | HTTP/JSON
                           v
                    +--------------+
                    | Coordinator  |
                    |              |
                    | Public API   |
                    | Table registry
                    | Shard registry
                    | Hash ring    |
                    +--------------+
                       |        ^
           Internal    |        | Shard registration
           HTTP        |        | HTTP
                       v        |
                 +-----------+  |
                 |  Shard 1  |--+
                 |           |
                 | SQLite DB |
                 +-----------+

                 +-----------+
                 |  Shard 2  |---- Shard registration
                 |           |     to Coordinator
                 | SQLite DB |
                 +-----------+
```

The Coordinator exposes the public API and forwards record operations
to the responsible Shard.

Shards register with the Coordinator at startup. The Coordinator uses
the registered Shard membership to build and maintain the hash ring.

Each Shard owns its independent SQLite database. The Coordinator does
not store authoritative record data in the normal request path.

## 3. Public API

The public API contract is defined in `docs/api/openapi.yaml`.

| Method | Endpoint                                               | Purpose                     |
| ------ | ------------------------------------------------------ | --------------------------- |
| POST   | `/v1/tables`                                           | Register a table            |
| GET    | `/v1/tables/{tableName}`                               | Retrieve a table definition |
| POST   | `/v1/tables/{tableName}/records/{partitionKey}`        | Create a record             |
| GET    | `/v1/tables/{tableName}/records/{partitionKey}`        | Read a record               |
| GET    | `/v1/tables/{tableName}/records/{partitionKey}/exists` | Check record existence      |
| DELETE | `/v1/tables/{tableName}/records/{partitionKey}`        | Delete a record             |

CREATE does not overwrite an existing record. A duplicate CREATE
returns HTTP 409.

The partition key is provided in the URL and is not duplicated
in the request body.

Errors use RFC 7807 problem details.

### Internal Shard API

Shard registration is exposed through:

- `POST /v1/internal/shards/register`

The internal record API supports:

- `POST /v1/internal/tables/{tableName}/records/{partitionKey}`
- `GET /v1/internal/tables/{tableName}/records/{partitionKey}`
- `GET /v1/internal/tables/{tableName}/records/{partitionKey}/exists`
- `DELETE /v1/internal/tables/{tableName}/records/{partitionKey}`

The Coordinator uses these endpoints to forward operations to
the responsible Shard.

## 4. Coordinator Responsibilities

The Coordinator is responsible for:

- Validating public API requests.
- Registering and retrieving table definitions.
- Managing Shard registrations.
- Maintaining the consistent-hash ring.
- Selecting the responsible Shard for a record operation.
- Forwarding CREATE, READ, EXISTS, and DELETE requests.
- Returning structured errors when a Shard is unavailable.

Table definitions are maintained in an in-memory registry.
They are not persisted across Coordinator restarts.

The Coordinator does not silently retry an operation against
a different Shard when the responsible Shard is unavailable.
A connection failure or timeout produces an HTTP 503-style
unavailable response.

## 5. Shard Responsibilities

Each Shard:

- Has a stable Shard ID.
- Registers with the Coordinator at startup.
- Maintains its own SQLite database.
- Implements internal CREATE, READ, EXISTS, and DELETE operations.
- Enforces create-only behavior for existing records.

Each Shard stores records independently. The SQLite record key
is composed of the table name and partition key.

Shard data is locally persistent according to the configured
SQLite database path. The M2 design does not provide replication
or automatic data migration between Shards.

## 6. Consistent Hashing and Partitioning

The Coordinator uses SHA-256 consistent hashing.

The ring contains 128 virtual nodes per registered Shard.

A virtual-node token is represented as:

`<shard_id>#<virtual_node_index>`

The key lookup input is:

`<table_name>#<partition_key>`

The Coordinator selects the first ring point at or after the key hash
in clockwise unsigned-byte order.

CREATE, READ, EXISTS, and DELETE use the same routing algorithm.

Adding or removing a Shard changes the ring membership and can change
the owner of affected keys. Existing records are not automatically
moved to a new Shard.

## 7. Consistency and Failure Behavior

M2 provides read-after-write visibility when a successful CREATE
is followed by a READ through the same Coordinator with unchanged
Shard membership.

The implementation does not provide:

- Replication.
- Quorum-based consistency.
- Distributed transactions.
- Global synchronization across Shards.
- Automatic conflict resolution.
- Automatic data migration after membership changes.

If the responsible Shard is unavailable, the Coordinator returns
an unavailable response rather than silently routing the operation
to another Shard.

Additional concurrency limitations and test behavior are documented
in `docs/testing/concurrency-and-test-behavior.md`.

## 8. AWS Infrastructure Design

### 8.1 Network topology

The Terraform network configuration reuses the existing AWS Academy
Default VPC.

The intended placement is:

- Coordinator: existing public subnet.
- Shards: a new private subnet.
- Coordinator and Shards: same VPC and Availability Zone.

The planned network layout is shown below.

```text
                     Client
                       |
                       | TCP 8000
                       | Allowed client CIDR
                       v
+--------------------------------------------------+
| Existing AWS Academy Default VPC                 |
| 172.31.0.0/16                                    |
|                                                  |
|  +--------------------------------------------+  |
|  | Existing public subnet                     |  |
|  | 172.31.80.0/20                              |  |
|  |                                            |  |
|  |  +----------------------+                  |  |
|  |  | Coordinator          |                  |  |
|  |  | Port 8000             |                  |  |
|  |  +----------------------+                  |  |
|  +------------------------|-------------------+  |
|                           |                      |
|                           | Internal traffic     |
|                           | TCP 8001-8002        |
|                           v                      |
|  +--------------------------------------------+  |
|  | New private subnet                         |  |
|  | 172.31.96.0/20                              |  |
|  |                                            |  |
|  |  +----------------+  +----------------+    |  |
|  |  | Shard 1        |  | Shard 2        |    |  |
|  |  | SQLite         |  | SQLite         |    |  |
|  |  +----------------+  +----------------+    |  |
|  |                                            |  |
|  +--------------------------------------------+  |
|                                                  |
|  No NAT Gateway defined                          |
+--------------------------------------------------+
```

The diagram represents the planned topology. It does not indicate
that EC2 instances or the application have been deployed.

### 8.2 Network configuration

| Component              | Configuration    |
| ---------------------- | ---------------- |
| AWS Region             | `us-east-1`      |
| Availability Zone      | `us-east-1a`     |
| Existing VPC           | `172.31.0.0/16`  |
| Existing public subnet | `172.31.80.0/20` |
| New private subnet     | `172.31.96.0/20` |
| Coordinator port       | `8000`           |
| Shard ports            | `8001-8002`      |
| NAT Gateway            | Not defined      |

### 8.3 Security Groups and traffic

The Terraform configuration defines separate Security Groups
for the Coordinator and Shards.

Inbound traffic rules:

- Client traffic to the Coordinator is allowed on TCP port 8000
  from the configured client CIDR.
- Shard registration traffic to the Coordinator is allowed
  from the Shards Security Group on TCP port 8000.
- Traffic from the Coordinator to Shards is allowed on TCP
  ports 8001-8002.

The Shards are intended to remain in private network placement
without public IP assignment.

### 8.4 Infrastructure limitations

The Terraform configuration defines the network foundation and
security rules. It does not establish that the application has
been deployed to AWS.

The current AWS Academy environment has permission and budget
constraints. The estimated monthly compute cost for three
`t2.small` instances is $50.37, exceeding the $20 budget.

No `terraform apply` or live AWS deployment is claimed.

The IAM and network prerequisites, cost considerations, and
deployment blockers must be resolved before deployment can be
approved.

## 9. CI/CD

The GitHub Actions workflow is defined in:

`.github/workflows/ci.yml`

The quality-and-build job includes:

- Terraform formatting and validation.
- Python formatting checks.
- Automated tests.
- OpenAPI specification validation.
- Docker image build.
- Local container health and OpenAPI smoke tests.
- Repository secret scanning.

The separate `deployment-verification` job is triggered manually
and uses the protected GitHub Environment named `deployment`.

The verification job checks:

- The configured deployment URL.
- The deployed `/health` endpoint.
- The deployed `/openapi.json` endpoint.
- Read-after-write behavior through the public API.

The verification job does not itself deploy the application or
provision AWS infrastructure. A successful local CI run is not
evidence of a successful live AWS deployment.

## 10. YCSB Benchmark

A custom Java binding, `CloudCapstoneYcsbClient`, integrates
YCSB 0.17.0 with the Coordinator's public HTTP API.

Workload D was executed locally with:

- 100 records.
- 100 operations.
- 1 thread.
- 95% READ operations and 5% INSERT operations in the Run phase.

The Load phase completed 100 INSERT operations successfully.
The Run phase completed 95 READ and 5 INSERT operations successfully.

Measured throughput:

- Load: 0.4133 ops/sec.
- Run: 0.4462 ops/sec.

Both phases reported zero failed operations.

Detailed runtime, latency, percentile metrics, and environment
metadata are recorded in
`docs/testing/concurrency-and-test-behavior.md`.

These results are a local M2 baseline. They are not AWS deployment
measurements or production performance guarantees.

## 11. M2 Scope Boundaries

The following capabilities are outside the M2 implementation:

- Replication between Shards.
- Quorum reads or writes.
- Distributed transactions.
- Consensus protocols.
- Automatic record migration after Shard membership changes.
- Automatic conflict resolution.
- Compound partition and sort keys.
- Production-grade concurrent-load guarantees.

Any addition of these capabilities requires an explicit
architecture and specification change in a later milestone.

## 12. References

- `docs/api/openapi.yaml`
- `docs/adr/adr-004-api-protocol-format.md`
- `docs/adr/adr-005-hash-ring.md`
- `docs/adr/adr-006-partition-key.md`
- `docs/testing/concurrency-and-test-behavior.md`
- `infrastructure/network/main.tf`
- `infrastructure/network/variables.tf`
- `.github/workflows/ci.yml`
