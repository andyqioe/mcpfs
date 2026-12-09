# Tool description provenance

The ten names and descriptions in [tools.json](tools.json) come from the AWS Labs MCP servers at commit [`376ee2b49fc4`](https://github.com/awslabs/mcp/tree/376ee2b49fc4b6e4c44efd606a9d4d197264dda0). The descriptions preserve every character of the published Python function docstrings, including indentation, parameter sections, examples and trailing whitespace. The fixture replaces each input schema with an empty-object schema. Its calls return a local marker. The descriptions document the original services.

| Advertised name | Whitespace-delimited words | Pinned function and docstring |
| --- | ---: | --- |
| `read_documentation` | 263 | [aws-documentation-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/aws-documentation-mcp-server/awslabs/aws_documentation_mcp_server/server_aws.py#L143-L206) |
| `recommend` | 262 | [aws-documentation-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/aws-documentation-mcp-server/awslabs/aws_documentation_mcp_server/server_aws.py#L646-L697) |
| `dynamodb_data_model_schema_validator` | 261 | [dynamodb-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/dynamodb-mcp-server/awslabs/dynamodb_mcp_server/server.py#L241-L294) |
| `dynamodb_data_model_validation` | 290 | [dynamodb-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/dynamodb-mcp-server/awslabs/dynamodb_mcp_server/server.py#L549-L590) |
| `compute_performances_and_costs` | 233 | [dynamodb-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/dynamodb-mcp-server/awslabs/dynamodb_mcp_server/server.py#L654-L742) |
| `generate_resources` | 205 | [dynamodb-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/dynamodb-mcp-server/awslabs/dynamodb_mcp_server/server.py#L758-L794) |
| `describe-cache-engine-versions` | 204 | [elasticache-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/elasticache-mcp-server/awslabs/elasticache_mcp_server/tools/misc/describe_cache_engine_versions.py#L26-L57) |
| `describe-events` | 219 | [elasticache-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/elasticache-mcp-server/awslabs/elasticache_mcp_server/tools/misc/describe_events.py#L27-L62) |
| `import_parquet_to_table` | 206 | [s3-tables-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/s3-tables-mcp-server/awslabs/s3_tables_mcp_server/server.py#L717-L775) |
| `get_bucket_metadata_config` | 264 | [s3-tables-mcp-server](https://github.com/awslabs/mcp/blob/376ee2b49fc4b6e4c44efd606a9d4d197264dda0/src/s3-tables-mcp-server/awslabs/s3_tables_mcp_server/server.py#L794-L847) |

## Extraction and licensing

For each decorated function, the description is Python’s `ast.get_docstring(node, clean=False)`, equivalent to its source-level `__doc__`. The names follow the decorator’s explicit `name` argument when present and otherwise use the function name. The selected tools do not set a separate decorator description. The wrapper decorators used by these functions preserve the docstring. The SDKs register `description or fn.__doc__ or ""` and pass that value into the tool catalog. [SDK 1.26.0](https://github.com/modelcontextprotocol/python-sdk/blob/v1.26.0/src/mcp/server/fastmcp/tools/base.py), [SDK 2.0.0](https://github.com/modelcontextprotocol/python-sdk/blob/v2.0.0/src/mcp/server/mcpserver/tools/base.py), [SDK 2.3.0](https://github.com/modelcontextprotocol/python-sdk/blob/v2.3.0/src/mcp/server/mcpserver/tools/base.py).

The four source packages use the Apache License, Version 2.0. [Upstream license](AWS-LICENSE) and [upstream notices](AWS-NOTICE).
