# Milestone 2 Requirements Traceability

## 1. Purpose

This document maps the Milestone 2 assignment requirements to the
approved architecture specifications, implementation components,
and verification evidence.

It distinguishes implemented and locally verified behavior from
infrastructure and deployment activities that remain unverified
because of AWS Academy permissions and budget constraints.

## 2. Assignment Requirements

| ID  | Assignment requirement                                             | Specification / architecture reference | Implementation                                                | Verification method                                                                           | Status                                            |
| --- | ------------------------------------------------------------------ | -------------------------------------- | ------------------------------------------------------------- | --------------------------------------------------------------------------------------------- | ------------------------------------------------- |
| R1  | API specification for table registration and CRUD operations       | `kv-api`                               | `docs/api/openapi.yaml`; FastAPI routes                       | OpenAPI validation and API tests                                                              | Implemented and tested                            |
| R2  | Coordinator supports the API in single-node mode                   | `kv-api`, `coordinator`                | Coordinator application and public API routes                 | Coordinator API tests                                                                         | Implemented and tested                            |
| R3  | Shards support writes and register with the Coordinator at startup | `coordinator`, `sharding`              | Shard startup registration and internal record API            | Startup registration and distributed integration tests                                        | Implemented and tested                            |
| R4  | Shards support reads                                               | `kv-api`, `sharding`                   | Internal Shard READ operation and routing backend             | Shard record tests and read-after-write integration test                                      | Implemented and tested                            |
| R5  | Infrastructure as Code                                             | `m2-infrastructure`                    | Terraform IAM and network modules                             | `terraform fmt -check` and `terraform validate`                                               | Configuration implemented and validated; no apply |
| R6  | CI/CD pipeline for infrastructure and application changes          | `m2-cicd`                              | `.github/workflows/ci.yml`                                    | GitHub Actions CI runs for formatting, tests, OpenAPI, Terraform, Docker, and secret scanning | CI implemented; live deployment not verified      |
| R7  | YCSB benchmark with recorded results                               | `m2-benchmark`                         | Custom Java binding, workload configuration, benchmark report | Local YCSB Load and Run results                                                               | Implemented and measured locally                  |

## 3. API and Coordinator Requirements

| Requirement                                 | Specification                       | Implementation / evidence                                  | Verification                                                        |
| ------------------------------------------- | ----------------------------------- | ---------------------------------------------------------- | ------------------------------------------------------------------- |
| Register a table                            | `kv-api`                            | `POST /v1/tables`                                          | Table registration tests                                            |
| Retrieve table information                  | `kv-api`                            | `GET /v1/tables/{tableName}`                               | Existing and missing table tests                                    |
| Create a record                             | `kv-api`, `coordinator`             | `POST /v1/tables/{tableName}/records/{partitionKey}`       | CREATE integration tests                                            |
| Read a record                               | `kv-api`, `coordinator`             | `GET /v1/tables/{tableName}/records/{partitionKey}`        | READ and read-after-write tests                                     |
| Check record existence                      | `kv-api`, `coordinator`             | `GET /v1/tables/{tableName}/records/{partitionKey}/exists` | EXISTS API tests                                                    |
| Delete a record                             | `kv-api`, `coordinator`             | `DELETE /v1/tables/{tableName}/records/{partitionKey}`     | DELETE API tests                                                    |
| Reject duplicate CREATE without overwriting | `kv-api`, `coordinator`, `sharding` | Create-only record behavior                                | Duplicate CREATE returns HTTP 409; existing value remains unchanged |
| Use a partition key in the URL              | `kv-api`, ADR-006                   | Public record endpoints                                    | API contract and request validation tests                           |
| Return structured API errors                | `kv-api`                            | RFC 7807 problem details                                   | API error response tests                                            |
| Support internal Shard registration         | `coordinator`, `sharding`           | `POST /v1/internal/shards/register`                        | Shard registry API tests                                            |
| Support internal Shard CRUD operations      | `sharding`                          | Internal Shard record endpoints                            | Shard record tests                                                  |

## 4. Sharding and Data Requirements

| Requirement                                                | Specification                      | Implementation / evidence                        | Verification                                          |
| ---------------------------------------------------------- | ---------------------------------- | ------------------------------------------------ | ----------------------------------------------------- |
| Shards register at startup                                 | `coordinator`, `sharding`          | Shard startup lifecycle and registration client  | `test_shard_registers_during_startup`                 |
| Repeated registration of the same Shard is handled         | `sharding`                         | Shard registry                                   | Shard registry tests                                  |
| Use deterministic consistent hashing                       | `sharding`, ADR-005                | SHA-256 hash ring                                | Hash ring unit tests                                  |
| Support virtual nodes                                      | `sharding`, ADR-005                | 128 virtual nodes per Shard                      | Ring configuration and unit tests                     |
| Route records using table name and partition key           | `coordinator`, `sharding`, ADR-006 | Coordinator Shard router                         | Routing unit and integration tests                    |
| Use the same routing decision for record operations        | `coordinator`, `sharding`          | Shared routing implementation                    | Distributed integration tests                         |
| Support Shard membership changes                           | `sharding`                         | Hash ring membership updates                     | Add/remove membership and key movement tests          |
| Preserve unaffected key ownership after membership changes | `sharding`                         | Consistent-hash ring behavior                    | Ring ownership stability tests                        |
| Persist records locally                                    | `sharding`                         | SQLite record store                              | SQLite persistence tests                              |
| Handle unavailable Shards without fallback routing         | `coordinator`, `sharding`          | Shard HTTP client and unavailable error handling | `test_unavailable_shard_returns_503_without_fallback` |
| Provide read-after-write behavior                          | `coordinator`, `sharding`          | Coordinator routing and Shard storage            | `test_registration_routing_and_read_after_write`      |

## 5. Infrastructure Requirements

| Requirement                                    | Specification / reference    | Implementation / evidence                                   | Verification                                                                         |
| ---------------------------------------------- | ---------------------------- | ----------------------------------------------------------- | ------------------------------------------------------------------------------------ |
| Reuse the existing M1 network foundation       | `m2-infrastructure`, ADR-007 | Existing AWS Academy Default VPC                            | Terraform configuration review                                                       |
| Define Coordinator and Shard network placement | `m2-infrastructure`          | Public Coordinator subnet and private Shard subnet          | Terraform network module validation                                                  |
| Define restricted network traffic              | `m2-infrastructure`          | Coordinator and Shard Security Groups                       | Security Group configuration review and Terraform validation                         |
| Define IAM prerequisites                       | `m2-infrastructure`          | Terraform IAM module and documented AWS Academy constraints | Terraform validation and permission review                                           |
| Evaluate deployment cost                       | `m2-infrastructure`          | Budget and cost analysis documentation                      | Cost estimate review                                                                 |
| Prevent unapproved deployment                  | `m2-infrastructure`          | Deployment prerequisites and approval gate                  | Deployment must remain blocked until required approval and budget conditions are met |

### Infrastructure verification limitations

Terraform formatting and validation confirm configuration syntax and
internal consistency. They do not prove that AWS resources have been
created successfully.

No `terraform apply` or live AWS deployment is claimed for M2.

The AWS Academy environment has permission and budget constraints.
The estimated monthly compute cost for three `t2.small` instances is
$50.37, exceeding the available $20 budget.

A live deployment therefore remains a separate activity requiring
approved permissions and a budget-compliant configuration.

## 6. CI/CD Requirements

| Requirement                                       | Specification | Implementation / evidence                                   | Verification                              |
| ------------------------------------------------- | ------------- | ----------------------------------------------------------- | ----------------------------------------- |
| Run automated checks for application changes      | `m2-cicd`     | Python formatting, pytest, OpenAPI validation               | GitHub Actions CI run                     |
| Validate Terraform configuration                  | `m2-cicd`     | Terraform formatting and module validation steps            | GitHub Actions CI run                     |
| Build the application container                   | `m2-cicd`     | Docker build and local container smoke test                 | Docker build and health check             |
| Scan repository for exposed secrets               | `m2-cicd`     | Gitleaks step in CI                                         | Secret scanning result                    |
| Protect deployment verification                   | `m2-cicd`     | GitHub Environment `deployment` with required reviewers     | Environment protection configuration      |
| Keep deployment configuration outside source code | `m2-cicd`     | `DEPLOYMENT_BASE_URL` configured as an Environment Variable | Workflow configuration review             |
| Verify deployed application health                | `m2-cicd`     | Deployment health check                                     | Requires a configured live deployment URL |
| Verify deployed API behavior                      | `m2-cicd`     | OpenAPI and read-after-write smoke tests                    | Requires a configured live deployment URL |

### CI/CD verification limitations

The CI workflow validates application quality and builds the Docker
image. Its deployment-verification job is a separate manually
triggered stage protected by the `deployment` environment.

The deployment-verification job does not provision infrastructure
or deploy the application.

Live health, OpenAPI, and read-after-write verification require a
deployed Coordinator URL. These checks must not be reported as
successfully executed until a real deployment is available.

## 7. YCSB Benchmark Requirements

| Requirement                              | Specification  | Implementation / evidence                       | Verification                                               |
| ---------------------------------------- | -------------- | ----------------------------------------------- | ---------------------------------------------------------- |
| Integrate YCSB with the public API       | `m2-benchmark` | `CloudCapstoneYcsbClient` Java binding          | Local YCSB execution                                       |
| Define workload and record count         | `m2-benchmark` | `workloadD.properties`                          | Workload configuration review                              |
| Define operation count and concurrency   | `m2-benchmark` | 100 operations and one thread                   | YCSB output                                                |
| Execute Load phase                       | `m2-benchmark` | 100 INSERT operations                           | Recorded Load results                                      |
| Execute Run phase                        | `m2-benchmark` | 95 READ and 5 INSERT operations                 | Recorded Run results                                       |
| Record throughput and latency metrics    | `m2-benchmark` | Benchmark report                                | Recorded average, p95, and p99 latency                     |
| Record errors                            | `m2-benchmark` | Benchmark report                                | Zero failed operations in the recorded Load and Run phases |
| Preserve a baseline for later milestones | `m2-benchmark` | `docs/testing/concurrency-and-test-behavior.md` | Report and workload configuration review                   |

The benchmark results are local measurements against the Coordinator
and two local Shards. They are not AWS deployment measurements.

Detailed environment information and measured values are maintained
in `docs/testing/concurrency-and-test-behavior.md`.

## 8. Architecture Decision Records

| Architecture decision                             | ADR     | Related requirement               | Verification                         |
| ------------------------------------------------- | ------- | --------------------------------- | ------------------------------------ |
| REST/HTTP and JSON API protocol                   | ADR-004 | Public API contract               | OpenAPI specification and API tests  |
| SHA-256 consistent hashing and virtual-node count | ADR-005 | Deterministic Shard routing       | Hash ring unit and integration tests |
| Single partition-key strategy                     | ADR-006 | Record identification and routing | API contract and routing tests       |
| Reuse of AWS Academy Default VPC                  | ADR-007 | Infrastructure network foundation | Terraform configuration review       |

ADR approval status is maintained in the individual ADR documents.

## 9. Cross-Cutting Constraints and Explicit Scope

| Constraint or design boundary                                     | Reference                                    | Verification / evidence                     |
| ----------------------------------------------------------------- | -------------------------------------------- | ------------------------------------------- |
| No replication between Shards                                     | Architecture and `sharding` specification    | Implementation and scope review             |
| No quorum-based reads or writes                                   | Architecture and `sharding` specification    | Implementation and scope review             |
| No distributed transactions                                       | Architecture and `coordinator` specification | Implementation and scope review             |
| No automatic data migration after membership changes              | Architecture and `sharding` specification    | Membership behavior tests and documentation |
| No automatic conflict resolution                                  | Architecture and `sharding` specification    | Implementation and scope review             |
| Table definitions are held in Coordinator memory                  | Architecture and concurrency documentation   | Table registry implementation review        |
| Concurrent table registration is not guaranteed to be thread-safe | Concurrency documentation                    | Implementation review                       |
| Integration tests simulate Shard communication locally            | Concurrency documentation                    | Test implementation review                  |
| YCSB results are single-threaded local measurements               | Benchmark report                             | Workload configuration and recorded results |

These limitations are intentional M2 scope boundaries. Later
milestones may introduce additional guarantees only through
approved specification and architecture changes.

## 10. Evidence Index

| Evidence                         | Location                                                     |
| -------------------------------- | ------------------------------------------------------------ |
| Assignment implementation tasks  | `openspec/changes/milestone-2-distributed-kv-store/tasks.md` |
| API contract                     | `docs/api/openapi.yaml`                                      |
| M2 architecture                  | `docs/architecture/milestone-2-architecture.md`              |
| ADR-004                          | `docs/adr/adr-004-api-protocol-format.md`                    |
| ADR-005                          | `docs/adr/adr-005-hash-ring.md`                              |
| ADR-006                          | `docs/adr/adr-006-partition-key.md`                          |
| ADR-007                          | `docs/adr/adr-007-default-vpc-reuse.md`                      |
| Coordinator and Shard tests      | `application/tests/`                                         |
| Distributed integration tests    | `application/tests/test_distributed_integration.py`          |
| Shard startup registration tests | `application/tests/test_shard_registration.py`               |
| Concurrency and benchmark report | `docs/testing/concurrency-and-test-behavior.md`              |
| Terraform IAM module             | `infrastructure/iam/`                                        |
| Terraform network module         | `infrastructure/network/`                                    |
| CI/CD workflow                   | `.github/workflows/ci.yml`                                   |
| YCSB binding and workload        | `benchmark/ycsb-binding/`                                    |

## 11. Conclusion

The M2 application, API, Sharding, local persistence, automated tests,
Terraform configuration, and local YCSB benchmark have implementation
and verification evidence.

CI/CD quality checks and protected deployment verification are
implemented. Actual AWS deployment and live deployment verification
remain uncompleted because the required AWS permissions, budget, and
deployment approval are not available.

This traceability matrix records the implemented scope and its
verification evidence without claiming unperformed deployment
activities.
