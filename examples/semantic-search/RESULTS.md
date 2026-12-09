# Semantic search experiment

Semantic search put the intended tool first for **three of five** requests that shared zero words with its name or description. The two misses were reconstructing a Redis outage timeline and loading a columnar export into an existing table. Literal search and BM25 missed all five.

Tested on Linux aarch64 with a real FUSE mount. Ten tools from four AWS MCP servers supplied 2,407 description words in total, with 204–290 words per tool. Every mounted tool call returned its deterministic mock marker. [Upstream sources and licenses](SOURCES.md)

The 22 hand-authored requests and their expected tools were fixed before running the ranker. Eighteen had one intended tool. Four had no suitable tool, including two requests to change settings that the available tools could only inspect. [Queries and labels](queries.json)

## Retrieval results

Each cell gives first-place hits and top-three hits. Rows overlap where shown. BM25 uses individual words from the same catalog. The literal baseline uses the original whole-query substring match and catalog ordering. Its output agreed with the unmodified integration-branch executable on all 22 requests.

| Requests | Count | Literal first / top 3 | BM25 first / top 3 | Semantic first / top 3 |
| --- | ---: | ---: | ---: | ---: |
| All answerable | 18 | 3 / 3 | 6 / 12 | 11 / 13 |
| Verbatim | 3 | 3 / 3 | 3 / 3 | 2 / 3 |
| Close paraphrases | 4 | 0 / 0 | 3 / 4 | 3 / 4 |
| Indirect requests | 5 | 0 / 0 | 0 / 5 | 3 / 3 |
| Zero shared content words | 6 | 0 / 0 | 0 / 0 | 3 / 3 |
| Of those, zero shared words of any kind | 5 | 0 / 0 | 0 / 0 | 3 / 3 |

For the four requests outside the catalog, the number returning at least one incorrect candidate was literal **0/4**, bm25 **3/4**, semantic **4/4**. Semantic search used the default top three with no score cutoff.

Strict word overlap compares the request with the correct tool’s complete name and description after case folding and splitting identifiers. Content-word overlap additionally drops the evaluator’s fixed stopwords. Related forms such as “cache” and “caching” can count as different words. Other tools may contain a word from the query. [Evaluation code](evaluate.py)

## Similarity of the tool descriptions

These are the lowest, median, and highest cosine similarities among all 45 pairs of indexed name-and-description passages. The values describe relative similarity within this model and corpus.

| Pair | Tools | Cosine |
| --- | --- | ---: |
| Lowest | `describe-cache-engine-versions` and `import_parquet_to_table` | 0.805 |
| Median | `get_bucket_metadata_config` and `recommend` | 0.857 |
| Highest | `dynamodb_data_model_schema_validator` and `dynamodb_data_model_validation` | 0.945 |

## Per-query outcomes

Each row lists the rank of the labeled tool. A dash means the tool did not appear in that method’s output, or the query had no valid target. The semantic shortlist is in returned order.

| Case | Request | Expected tool | Literal | BM25 | Semantic | Semantic shortlist |
| --- | --- | --- | ---: | ---: | ---: | --- |
| verbatim-docs | Fetch and convert an AWS documentation page to markdown format. | `read_documentation` | 1 | 1 | 1 | `read_documentation`, `recommend`, `compute_performances_and_costs` |
| verbatim-schema | Validates a schema.json file - the structured JSON representation of your DynamoDB data model. | `dynamodb_data_model_schema_validator` | 1 | 1 | 1 | `dynamodb_data_model_schema_validator`, `dynamodb_data_model_validation`, `generate_resources` |
| verbatim-import | The tool will validate the schema before attempting to import the data. | `import_parquet_to_table` | 1 | 1 | 2 | `dynamodb_data_model_validation`, `import_parquet_to_table`, `dynamodb_data_model_schema_validator` |
| close-runtime-validation | I have finished the DynamoDB design. Please spin up DynamoDB Local, insert the sample items, and execute our access patterns so I can see which ones really work. | `dynamodb_data_model_validation` | — | 1 | 2 | `compute_performances_and_costs`, `dynamodb_data_model_validation`, `dynamodb_data_model_schema_validator` |
| close-infrastructure | Our DynamoDB model has passed validation. I need a CDK application for provisioning its tables and secondary indexes from that JSON file. | `generate_resources` | — | 2 | 1 | `generate_resources`, `dynamodb_data_model_validation`, `dynamodb_data_model_schema_validator` |
| close-bucket-config | Which S3 metadata table tracks the objects in my general purpose bucket? I need its table ARN and namespace for the reporting team. | `get_bucket_metadata_config` | — | 1 | 1 | `get_bucket_metadata_config`, `compute_performances_and_costs`, `import_parquet_to_table` |
| close-versions | Our team is planning a Redis upgrade. Please list the engine versions available for our cache parameter group family. | `describe-cache-engine-versions` | — | 1 | 1 | `describe-cache-engine-versions`, `compute_performances_and_costs`, `describe-events` |
| indirect-docs | I bookmarked the vendor's guide when we set up our first AWS account. Bring back the actual instructions from that link, including its code examples, so I can quote the procedure in a ticket. | `read_documentation` | — | 2 | 1 | `read_documentation`, `recommend`, `compute_performances_and_costs` |
| indirect-reading | A colleague just finished the AWS page I sent yesterday and wants a reading list. Starting with that link, where do people usually go next? | `recommend` | — | 2 | 1 | `recommend`, `read_documentation`, `compute_performances_and_costs` |
| indirect-cost | Our finance lead wants a number for the proposal. If each checkout performs two reads and one write and we know the traffic, how expensive will it be to keep this DynamoDB design running? | `compute_performances_and_costs` | — | 3 | 1 | `compute_performances_and_costs`, `read_documentation`, `generate_resources` |
| indirect-import | An analyst dropped a columnar extract in our object store last night. Append its contents to the Iceberg table we already maintain and tell me how many records arrived. | `import_parquet_to_table` | — | 2 | — | `compute_performances_and_costs`, `describe-events`, `read_documentation` |
| indirect-schema | A teammate mistyped a field type and might have reused an identifier. Review the model file for mistakes like those before we try to generate a repository from it. | `dynamodb_data_model_schema_validator` | — | 3 | — | `dynamodb_data_model_validation`, `generate_resources`, `compute_performances_and_costs` |
| zero-bill | Estimate recurring spend under peak load. Finance wants figures before Friday. | `compute_performances_and_costs` | — | — | 1 | `compute_performances_and_costs`, `describe-events`, `describe-cache-engine-versions` |
| zero-events | Reconstruct yesterday's outage timeline. Our managed Redis fleet blinked twice overnight. | `describe-events` | — | — | — | `compute_performances_and_costs`, `describe-cache-engine-versions`, `read_documentation` |
| zero-followup | Suggest companion tutorials. Our cloud trainees finished chapter seven. | `recommend` | — | — | 1 | `recommend`, `read_documentation`, `dynamodb_data_model_validation` |
| zero-schema | Lint this blueprint before our generator ingests it. Highlight malformed declarations. | `dynamodb_data_model_schema_validator` | — | — | — | `compute_performances_and_costs`, `read_documentation`, `generate_resources` |
| zero-versions | Enumerate installable releases. Our caching platform needs upgrade choices. | `describe-cache-engine-versions` | — | — | 1 | `describe-cache-engine-versions`, `compute_performances_and_costs`, `describe-events` |
| zero-import | Ingest our nightly columnar export. Populate our established analytics relation. | `import_parquet_to_table` | — | — | — | `compute_performances_and_costs`, `describe-events`, `generate_resources` |
| outside-calendar | Find a free hour on Priya's calendar next Tuesday and send a meeting invitation to the design team. | None | — | — | — | `compute_performances_and_costs`, `describe-events`, `recommend` |
| outside-bread | My sourdough crust tears when I score it. Diagnose the fermentation and suggest a baking temperature. | None | — | — | — | `compute_performances_and_costs`, `read_documentation`, `describe-events` |
| absent-cache-mutation | Our new Redis version is approved and the cluster is ready. Apply the engine upgrade to the production cache now. | None | — | — | — | `describe-cache-engine-versions`, `compute_performances_and_costs`, `describe-events` |
| absent-bucket-mutation | I have the current configuration for S3 Metadata. Disable metadata tracking for this bucket now so it stops receiving updates. | None | — | — | — | `get_bucket_metadata_config`, `read_documentation`, `compute_performances_and_costs` |

## Reproduction and limits

The query file SHA-256 is `a205627982ee63e26afc4d0e150f36db478bb8be4c7874eab8720eeef4f68593`. The catalog SHA-256 is `9d85adcf6f1dfe055e830c84d30808ef30bad5024b53f33cf6455d747ebd409d`. The evaluator verifies the mounted metadata before comparing the methods. [Run instructions and pinned model](README.md)

The cost-estimation tool’s 233-word passage occupied 774 WordPiece tokens with its retrieval prefix. The initial implementation kept the first 512. The final prototype encodes every passage window and combines their vectors. Across all 18 positives, the initial version had 12 first-place hits and 14 top-three hits. Full coverage produced 11 and 13 respectively. Strict zero-overlap top-three hits went from four to three on the same five cases.

This is a single English-language fixture. A top-three hit measures discovery. Successful argument construction and real service execution would require a separate test with the actual schemas and services.
