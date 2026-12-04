from pathlib import Path

import yaml

from app.main import app


def parameter_name(parameter, components=None):
    if "$ref" in parameter:
        component_name = parameter["$ref"].rsplit("/", 1)[-1]
        if components is not None:
            return components["parameters"][component_name]["name"]
        return component_name
    return parameter["name"]


def item_parameter_names(item, components=None):
    parameters = list(item.get("parameters", []))
    for method in ("get", "post", "put", "patch", "delete"):
        if method in item:
            parameters.extend(item[method].get("parameters", []))
    return {parameter_name(parameter, components) for parameter in parameters}


def test_runtime_openapi_uses_version_31():
    schema = app.openapi()

    assert schema["openapi"] == "3.1.0"


def test_runtime_openapi_contains_public_record_operations():
    schema = app.openapi()
    paths = schema["paths"]

    assert "/v1/tables/{tableName}/records/{partitionKey}" in paths

    operations = paths["/v1/tables/{tableName}/records/{partitionKey}"]

    assert "post" in operations
    assert "get" in operations
    assert "delete" in operations

    assert "/v1/tables/{tableName}/records/{partitionKey}/exists" in paths


def test_runtime_openapi_contains_expected_response_codes():
    schema = app.openapi()

    operations = schema["paths"]["/v1/tables/{tableName}/records/{partitionKey}"]

    assert "201" in operations["post"]["responses"]
    assert "409" in operations["post"]["responses"]
    assert "200" in operations["get"]["responses"]
    assert "404" in operations["get"]["responses"]
    assert "204" in operations["delete"]["responses"]


def test_runtime_public_paths_match_approved_yaml():
    yaml_path = Path(__file__).parents[2] / "docs" / "api" / "openapi.yaml"
    approved = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    runtime = app.openapi()
    approved_paths = approved["paths"]
    runtime_paths = runtime["paths"]

    public_paths = {
        "/v1/tables",
        "/v1/tables/{tableName}",
        "/v1/tables/{tableName}/records/{partitionKey}",
        "/v1/tables/{tableName}/records/{partitionKey}/exists",
    }

    for path in public_paths:
        assert path in approved_paths
        assert path in runtime_paths

        approved_item = approved_paths[path]
        runtime_item = runtime_paths[path]

        approved_methods = {
            method
            for method in ("get", "post", "put", "patch", "delete")
            if method in approved_item
        }
        runtime_methods = {
            method
            for method in ("get", "post", "put", "patch", "delete")
            if method in runtime_item
        }
        assert runtime_methods == approved_methods

        for method in approved_methods:
            approved_responses = set(approved_item[method]["responses"].keys())
            runtime_responses = set(runtime_item[method]["responses"].keys())
            assert runtime_responses == approved_responses

        approved_parameters = item_parameter_names(
            approved_item,
            approved["components"],
        )
        runtime_parameters = item_parameter_names(runtime_item)
        assert runtime_parameters == approved_parameters


def test_internal_replica_registration_contract_matches_implementation():
    yaml_path = Path(__file__).parents[2] / "docs" / "api" / "openapi.yaml"
    approved = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
    runtime = app.openapi()

    assert approved["info"]["description"] == (
        "REST API contract for the implemented Milestone 3 distributed key-value "
        "store, including replica registration, replication, and quorum reads."
    )

    registration = approved["components"]["schemas"]["ShardRegistration"]
    runtime_registration = runtime["components"]["schemas"]["ShardRegistration"]
    assert set(registration["required"]) == {
        "shardId",
        "replicaId",
        "role",
        "baseUrl",
    }
    assert registration["properties"]["role"]["enum"] == ["leader", "follower"]
    assert set(runtime_registration["required"]) == set(registration["required"])
    assert runtime_registration["properties"]["role"]["enum"] == (
        registration["properties"]["role"]["enum"]
    )
    assert registration["properties"]["replicaId"] == {
        "type": "string",
        "minLength": 1,
        "maxLength": 128,
    }

    path = "/v1/internal/shards/{shard_id}/replicas"
    assert path in approved["paths"]
    assert path in runtime["paths"]
    approved_operation = approved["paths"][path]["get"]
    runtime_operation = runtime["paths"][path]["get"]
    assert set(approved_operation["responses"]) == set(
        runtime_operation["responses"]
    )
    assert set(approved_operation["responses"]) == {"200", "404"}
    assert (
        approved_operation["responses"]["200"]["content"]["application/json"][
            "schema"
        ]["items"]["$ref"]
        == "#/components/schemas/ShardRegistration"
    )
    runtime_schema = runtime_operation["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert runtime_schema["type"] == "array"
    assert runtime_schema["items"]["$ref"] == (
        "#/components/schemas/ShardRegistration"
    )
