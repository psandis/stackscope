# Stackscope

Stackscope is a lightweight architecture discovery and blueprinting CLI for existing engineering environments. It scans common engineering artifacts, infers components and relationships, builds a normalized blueprint model, and renders a big-picture architecture view from that model.

It is built for solution and enterprise architects who need to understand an unfamiliar setup quickly without starting in a manual diagramming tool.

<p align="center">
  <img src="assets/screenshot.png" alt="Stackscope flow view: how an event travels through services, Kafka topics and databases" width="800">
</p>

The picture is produced from the bundled example with `stackscope draw examples/event-flow --format flow`.

## Problem

Architects and technical leads often inherit repos and environments with incomplete or stale documentation. The useful signals already exist in source repos and delivery configuration, but they are distributed across many files and formats.

## Mission

Stackscope is built around one flow:

- scan engineering artifacts
- infer a normalized architecture blueprint
- preview and adjust the resulting view
- export documentation and diagram artifacts from the same model

It is not a manual diagramming canvas first. It is a scan-first discovery and blueprinting tool.

## Non-Goals

- manual diagram authoring
- full CMDB replacement
- runtime observability or RPA orchestration

## Inputs, Model, Outputs

Stackscope keeps a strict boundary between scan sources, normalized model, and rendered outputs.

- Inputs: `docker-compose.yml`, `package.json`, GitHub Actions workflows, Kubernetes YAML, Terraform, `nginx.conf`, example env files, and Java source for Kafka producers and consumers
- Internal model: a normalized blueprint containing `components`, `relationships`, and `evidence`
- Saved view state: editable node layout data with `x` and `y` positions
- Outputs: system view (SVG), browser preview, SVG, Mermaid, Markdown, blueprint JSON, view JSON, and bundle JSON

That means Stackscope does not draw directly from raw YAML or raw JSON. It scans those files, builds the blueprint, and draws from the blueprint plus optional view state.

## What It Does

- scans a repo for common architecture-relevant artifacts
- normalizes findings into components, relationships, cloud usage, pipelines, and integrations
- draws a system view of one project with sources, ports, protocols and a key
- lists which service writes and reads which Kafka topic
- supports simple model queries
- serves a browser preview with filtering, inspection, shareable URL state, and drag-to-move layout editing
- exports Mermaid, SVG, HTML, Markdown, blueprint JSON, view JSON, and bundle JSON
- ships with a sample app and checked-in saved artifacts for round-trip testing

## Stack

- Python 3.10+, stdlib only, zero runtime dependencies
- CLI via `argparse`
- `unittest` for tests
- SVG system view and flow view, built from shape templates
- Mermaid for diagram output
- Inline SVG runtime for browser preview
- Rules for scanning, styling and icons in JSON files

## Repo Structure

```text
.
├── docs/
├── examples/
│   ├── event-flow/    Kafka services for the flow view
│   └── sample-app/    mixed stack for the other views
├── src/stackscope/
│   ├── __main__.py
│   ├── cli.py
│   ├── utils.py
│   ├── config/        scan, diagram and icon rules (JSON) and loader
│   ├── extensions/    source readers and technology manifests
│   ├── model/         blueprint and saved files
│   ├── scan/          file discovery, project boundaries, queries
│   ├── render/        one module per output format
│   ├── templates/     browser preview page and SVG shapes
│   └── static/        css, js, icons
├── tests/
├── CHANGELOG.md
├── LICENSE
├── README.md
└── pyproject.toml
```

Relevant docs:

- `docs/vision.md`
- `docs/v1-scope.md`
- `docs/blueprint-model.md`
- `docs/blueprint.schema.json`
- `docs/extensions.md`

## Requirements

- Python 3.10 or newer
- Git, to download the repository
- No other packages at runtime

## Installation

Download the repository and install it into its own virtual environment.

macOS and Linux:

```bash
git clone https://github.com/psandis/stackscope.git
cd stackscope
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Windows (PowerShell):

```powershell
git clone https://github.com/psandis/stackscope.git
cd stackscope
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e .
```

Check that it works:

```bash
stackscope draw examples/event-flow --format flow --out flow.svg
```

Open `flow.svg` in a browser. In a new terminal, activate the environment again before using `stackscope`.

## Quick Start

Run these in the repository folder with the environment active.

Draw how an event travels through the bundled Kafka example, and open `flow.svg` in a browser:

```bash
stackscope draw examples/event-flow --format flow --out flow.svg
```

Scan the sample app and inspect the summary:

```bash
stackscope scan examples/sample-app
```

Generate saved artifacts:

```bash
stackscope scan examples/sample-app \
  --json-out blueprint.json \
  --view-out view.json \
  --bundle-out bundle.json
```

Preview directly from source:

```bash
stackscope preview examples/sample-app --port 5123
```

Preview from saved files:

```bash
stackscope preview blueprint.json --view view.json --port 5123
stackscope preview examples/sample-app/bundle.json --port 5123
```

Draw and export:

```bash
stackscope draw examples/sample-app --format system --out system.svg
stackscope draw examples/sample-app
stackscope draw examples/sample-app --format svg --out architecture.svg
stackscope draw blueprint.json --format html --view view.json --out architecture.html
stackscope export bundle.json --format view
```

## Configuration

| File | Holds |
| --- | --- |
| `config/scan.json` | ignored folders, project markers, protocols and default ports |
| `config/style.json`, `config/diagram.json` | colours, lanes, shapes, layout and texts of the views |
| `config/clouds.json` | cloud provider names and icons |
| `config/icons.json` | brand icons and vendor icon packs |

The paths are under `src/stackscope/`. The stylesheet of the browser preview is `static/css/preview.css`.
Set `STACKSCOPE_CONFIG_DIR` to a directory with JSON overrides. Nested objects
merge with the defaults and arrays replace the default arrays. The System and
Flow views read box dimensions and styles from `diagram.json`. Preview zoom
limits and step, drag bounds, and status timing are set in `style.json`.

## Extensions

Built-in source readers and technology definitions live under
`src/stackscope/extensions/`. Add your own by placing a folder with
`extension.json` in `~/.stackscope/extensions/` or
`$STACKSCOPE_HOME/extensions/`. A user extension with Python code requires
`STACKSCOPE_ALLOW_CODE=1`. Multiple extensions can read the same source file.
See [docs/extensions.md](docs/extensions.md).

Technologies recognised from dependencies, images and env variable names:

| Kind | Technologies |
| --- | --- |
| Messaging | RabbitMQ, JMS, TIBCO, IBM MQ, Apache ActiveMQ, Apache Pulsar |
| Databases | Oracle Database, IBM Db2, Apache Cassandra |
| Integration and gateways | MuleSoft, Apigee, Salesforce, SAP, Apache Camel, Apache HTTP Server, WSO2, JBoss / WildFly, Keycloak, 3scale |
| Cloud SDKs | AWS, Azure, Google Cloud |

This shows that a technology is used. It does not show which queues, topics or services are called.

## Storage

Stackscope reads the folder you point it at and writes only the files you name with `--out` and the `--*-out` options. `preview` uses a temporary folder that is removed when it stops. The only other place it writes is the icon folder, `~/.stackscope/icons` or `STACKSCOPE_HOME`, and only when you run `icons fetch`.

## Scanning Several Projects

A project is the nearest folder with `.git`. Without git, it is the outermost folder with a manifest such as `package.json` or `pom.xml`. Components of different projects are never merged or connected.

## Icons

Brand icons (Simple Icons, CC0) are included. Cloud vendor packs are downloaded from the vendor to `~/.stackscope/icons` (or `STACKSCOPE_HOME`):

```bash
stackscope icons fetch aws
stackscope icons fetch aws --accept-terms
```

The first command shows the vendor's terms. All drawing formats use the same
icon lookup. By default it tries downloaded vendor assets, bundled assets,
custom mappings, then the technology extension's icon. Missing files fall
through to the next source.

To supply a custom SVG for a technology, put it under `$STACKSCOPE_HOME/icons`
(by default `~/.stackscope/icons`). In the directory named by
`STACKSCOPE_CONFIG_DIR`, set a mapping in `icons.json`, for example
`{"custom":{"my_queue":"custom/my-queue.svg"}}`. An extension can also ship
an `icon.svg`, or set `"icon"` in its manifest to a relative SVG path.
The `precedence` array in `icons.json` controls lookup order.

## Saved Artifact Types

Stackscope supports three saved formats:

- `blueprint.json`: normalized scan result
- `view.json`: editable layout state with node `x` and `y`
- `bundle.json`: both blueprint and view state in one file

The sample project ships with all three:

- `examples/sample-app/blueprint.json`
- `examples/sample-app/view.json`
- `examples/sample-app/bundle.json`

That means you can test the full round-trip workflow immediately without rescanning first.

## Commands

### `scan`

Scans a target directory, builds the normalized blueprint, and prints a summary. Optional artifacts can be written in one run.

```bash
stackscope scan ./my-repo \
  --json-out blueprint.json \
  --view-out view.json \
  --bundle-out bundle.json \
  --markdown-out architecture.md \
  --mermaid-out architecture.mmd
```

### `draw`

Renders the architecture from either a live scan or a saved blueprint/bundle.

Supported formats:

- `system` (SVG system view of one project)
- `flow` (SVG event flow through Kafka topics; `--declare` names another declarations file)
- `mermaid`
- `markdown`
- `html`
- `svg`

Examples:

```bash
stackscope draw ./my-repo
stackscope draw ./my-repo --format html
stackscope draw ./my-repo --format svg --out architecture.svg
stackscope draw blueprint.json --format html --view view.json
stackscope draw bundle.json --format svg --out architecture.svg
```

### `preview`

Serves the browser architecture preview. By default it binds to `127.0.0.1:5123`.

```bash
stackscope preview ./my-repo
stackscope preview ./my-repo --host 0.0.0.0 --port 5123
stackscope preview blueprint.json --view view.json --port 5123
stackscope preview bundle.json --port 5123
```

The preview uses an explicit SVG runtime graph, not Mermaid.

Current preview features:

- component and source filters
- searchable component list
- inspector with incoming, outgoing, and evidence views
- relationship focus
- shareable URL state
- hide/show tools
- zoom
- drag-to-move node layout
- `Export View` for updated `view.json`

### `query`

Runs a simple query against the inferred blueprint.

Supported query values:

- `components`
- `relationships`
- `cloud`
- `pipelines`
- `topics` (who writes and reads each Kafka topic)
- `find:<term>`
- `type:<component-type>`

Examples:

```bash
stackscope query ./my-repo components
stackscope query ./my-repo topics
stackscope query ./my-repo type:service
stackscope query blueprint.json cloud
stackscope query bundle.json find:postgres
```

### `export`

Prints a chosen artifact format to stdout or writes it to a file with `--out`.

Supported formats:

- `system`
- `flow`
- `json`
- `view`
- `bundle`
- `markdown`
- `mermaid`
- `html`
- `svg`

Examples:

```bash
stackscope export ./my-repo --format json
stackscope export ./my-repo --format view
stackscope export ./my-repo --format bundle
stackscope export ./my-repo --format svg --out architecture.svg
stackscope export blueprint.json --format html --view view.json --out architecture.html
```

## Flow View

How an event travels: from the caller through services and Kafka topics into storage, with numbered steps and the failure path. It needs a Java project whose Kafka producers and consumers can be read.

```bash
stackscope draw examples/event-flow --format flow --out flow.svg
```

Some facts are not in any file, such as a source topic chosen at runtime. State them in `stackscope.json` at the project root. Lines that come from it are marked "declared".

```json
{
  "consumes": [{ "service": "event-engine", "topic": "events.raw" }],
  "external": [{ "name": "Producer", "to": "event-ingest", "label": "HTTP" }],
  "descriptions": { "event-engine": "Transform fields" }
}
```

`publishes` takes the same form as `consumes`. A service name that does not exist stops the run with an error.

## System View

One project, drawn for showing to others: services, data stores, external services and cloud resources. A solid line was found in configuration, a dashed line was inferred. Each element names the file and line it came from. A message broker used by three or more services is drawn as a bus.

```bash
stackscope draw ./my-repo --format system --out system.svg
```

## Privacy and Secrets

Only example env files (`*.example`, `*.sample`, `*.template`) are read. A real `.env` is never opened. Environment values are not stored, only host, protocol and port. Installed and built folders such as `node_modules` are skipped.

## Preview and Editing Workflow

The intended blueprinting flow after discovery is:

1. scan source artifacts into `blueprint.json`
2. generate `view.json`
3. open the browser preview
4. drag nodes to adjust the layout
5. export the updated `view.json`
6. redraw from `blueprint.json` plus the saved `view.json`

That keeps scan-derived architecture facts separate from human layout choices.

## Cloud Visuals

Common AWS, Azure and Google Cloud resources can use downloaded vendor icons
or bundled fallbacks. Components with no matching icon are drawn as plain
diagram nodes. The System view gives each detected provider its own boundary
and uses the blueprint's hosting relationships to place resources.
See [Icons](#icons).

## Coverage

- Docker Compose services and `depends_on`
- `package.json` app metadata and library dependencies
- GitHub Actions workflows and reused actions
- Kubernetes manifests with basic workload and service detection
- Terraform providers and resources with cloud inference
- nginx upstream and proxy relationships
- env example files with integration-oriented variables
- Java: Kafka producers and consumers, constant topic names, Kafka Streams

## Example Output

The sample app demonstrates a mixed environment with:

- application service
- Postgres
- Redis
- GitHub Actions CI
- Kubernetes resources
- Terraform cloud resources
- nginx gateway

You can preview it immediately with:

```bash
stackscope preview examples/sample-app/bundle.json --port 5123
```

Or export a static SVG:

```bash
stackscope draw examples/sample-app/blueprint.json --format svg --view examples/sample-app/view.json --out architecture.svg
```

## Development

Run tests:

With the environment from [Installation](#installation) active:

```bash
python -m unittest discover -s tests
```

## Roadmap

- Deeper Spring, Maven and Gradle analysis beyond dependency detection
- richer query language
- deeper GitHub workflow modeling
- broader cloud resource mapping coverage
- draw.io export
- YAML support for blueprint and view files
- Extension management commands

## License

MIT — see [LICENSE](LICENSE).
