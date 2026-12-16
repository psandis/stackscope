# Blueprint Model

Stackscope has three distinct layers in V1:

## 1. Inputs

These are source artifacts discovered in a target repo:

- YAML such as `docker-compose.yml`, Kubernetes manifests, and GitHub Actions workflows
- JSON such as `package.json`
- Terraform `.tf`
- nginx configuration
- env example files
- Java source, for Kafka producers and consumers
- `stackscope.json`, for facts that no file shows

These files are evidence. They are not the architecture diagram format.

## 2. Internal Blueprint Model

Scanners normalize evidence into one shared blueprint model. That model is the contract between discovery and output generation.

Core entities:

- `components`
- `relationships`
- `evidence`

Details are kept in `metadata`: the file and line of each finding (`sources`), ports, protocols, versions, the project when several are scanned, and for relationships a `confidence` of `found`, `inferred` or `declared`.

This means Stackscope does not draw directly from raw YAML or raw JSON. It draws from the normalized blueprint.

### What the three entities hold

The saved shape (`blueprint.schema.json`) does not change. What may stand in it is a convention, written here. Names of kinds and keys are not fixed in code. They are in `config/graph.json`, under `vocabulary`.

**Components** are the things of the project.

| `type` | What it is | Where its facts are |
| --- | --- | --- |
| `application`, `service`, `gateway`, `datastore`, `integration`, `library` | a part that runs or is used | `technology`, `source_path`, `metadata` |
| `folder` | the code and settings files of a folder that is not a part of its own | `metadata.files`, `metadata.parent` |
| `program` | one code file that is a program of its own, for example one that writes to a topic | `metadata.files`, `metadata.containers` (the names of the containers that run it) |
| `broker`, `topic` | a message server and the topics in it | `metadata.parent` of a topic is its broker |
| `technology` | a technology that is used and is not a part of the project | `technology` |

A component that stands for a node of the model has `metadata.model_kind` (which of the kinds above it is), `model_name`, `model_path`, `model_files`, `model_containers`, `model_external` (`true` when it is not the project's own: a database image, a technology, a ready-made server) and `model_parent` (the component it belongs to, empty when it belongs to the project itself). The key names are in `config/graph.json`, under `vocabulary.metadata`. A component or relationship that the readers did not find, and the model added, has `model_created`. The summary views leave those out.

**Relationships** say what passes between two components.

| `type` | Meaning |
| --- | --- |
| `publishes`, `consumes` | a program publishes to a topic, or consumes from it. Data flows from source to target. The flow view already uses these words. |
| `creates` | a part creates a topic, for example with a command |
| `imports` | a file or folder names another |
| `uses` | a part or file uses another part, or a technology |
| `depends_on` | two parts that were only said to start in order, unless `metadata.address` or `metadata.call` shows more |

A relationship carries its proof in `metadata.sources`: the files and lines it was read from. A relationship without proof is not stored. `metadata.source_path` and `metadata.line` name the file and line of the first proof. `metadata.confidence` is `found`, `inferred` or `declared`. `metadata.address` and `metadata.call` are set when an address or a call shows that the two really talk, which is what separates `depends_on` from a start order. `starts_after` is not stored: the map derives it from a `depends_on` that has neither. `connects` is the label of a `depends_on` that an address in a settings file gave.

#### Types that only the readers add

| Kind | `type` | Meaning |
| --- | --- | --- |
| component | `pipeline` | a CI workflow |
| component | `automation` | an action that a workflow uses |
| component | `cloud` | a cloud provider |
| component | `storage` | a storage resource of a cloud |
| relationship | `builds` | a workflow builds a component |
| relationship | `uses_action` | a workflow uses an action |
| relationship | `uses_library` | an application uses a library it depends on |
| relationship | `hosted_on` | a resource is hosted in a cloud |
| relationship | `proxies_to`, `routes_to` | a gateway sends traffic to a service |
| relationship | `exposes` | a service object exposes a workload |
| relationship | `calls` | an application calls a service that only an example settings file names |

**Evidence kinds.** `reference` is a text in `source_path` that names another file or folder (`details` has the target, the line, the text and whether the target is a folder). `use` is a file that uses a technology (`details` has the technology, the text and the node of the file). `owner` says which component owns a path that no component lists as a file. `notes` holds what the scan counted and left out: the number of files, folders with settings only, topic names that could not be worked out and names given only by an example settings file. These four are written by the model and only the project map reads them. `declared_external` is an external entry of `stackscope.json`, `env_reference` a name in an example settings file that refers to a component, and `runtime_topic` a topic whose name is set when the program runs.

**Identifiers.** A component made for a technology has the id prefix `tech_`, a library `pkg_`, a topic `topic_` and a topic given as a pattern `topic_pattern_`. A project of several has the folder path in front of every id.

**Evidence** holds findings that are too many to be components. `kind: "reference"` is a text in `source_path` that names another file or folder. `details` has the target, the line, the text and whether the target is a folder. A view that opens a folder reads these.

### Rules of the model

1. A thing is one component. Findings that share a key (part, folder, file, topic, technology) are the same thing, and are merged while the scan collects them, never while drawing.
2. Two components of the same kind, name and place are an error. The model is checked at the end of the scan.
3. Every code file is in exactly one component.
4. A name that cannot be worked out is reported, not guessed.

For blueprinting work after the scan, Stackscope can also use a separate `view.json` file. That file stores layout-oriented data such as node `x` and `y` positions without mutating the scan-derived blueprint.

## 3. Outputs

Outputs are generated from the blueprint model:

- system view and flow view as SVG
- browser SVG preview from blueprint plus optional view state
- Mermaid for diagrams
- markdown for architecture summaries
- JSON for machine-readable export

## Why This Matters

- scanners can evolve without rewriting renderers
- one scan can support many outputs
- query and draw stay consistent because they use the same model
- the internal representation is inspectable and testable
