# Stackscope

Stackscope is a Python CLI for discovering the architecture of an existing
repository. It scans project files, builds a blueprint of components,
relationships and evidence, and renders diagrams and reports from that
blueprint. You can adjust the browser layout and save it separately from the
scan results.

<p align="center">
  <img src="assets/screenshot.png" alt="Stackscope flow view: how an event travels through services, Kafka topics and databases" width="800">
</p>

The picture is produced from the bundled example with `stackscope draw examples/event-flow --format flow`.

Use the Project map to see how any project is put together, the System view
for the services of one project, the Flow view to trace events, and the
browser preview to filter, inspect and adjust the layout.
The [68 built-in extensions](#extensions) cover file readers, technology
recognition and the rules of each language. Findings come from repository evidence or explicit declarations.
Stackscope does not observe a running system.

[Installation](#installation) · [Quick start](#quick-start) · [Project map](#project-map) · [Extensions](#extensions) · [Commands](#commands) · [Configuration](#configuration) · [Changelog](CHANGELOG.md)

## Repo Structure

The tree lists tracked paths at the repository root and expands `examples/`
and `src/stackscope/`.

```text
.
├── .gitignore
├── CHANGELOG.md
├── LICENSE
├── README.md
├── assets/
├── docs/
├── examples/
│   ├── event-flow/    Kafka services for the flow view
│   └── sample-app/    mixed stack for the other views
├── pyproject.toml
├── src/
│   └── stackscope/
│       ├── __init__.py
│       ├── __main__.py
│       ├── agent/         optional map layout and connection discovery
│       ├── cli.py
│       ├── config/        rules and settings that belong to no one language or technology
│       ├── extensions/    one folder for each reader, technology, language and broker
│       ├── icons.py
│       ├── model/         blueprint, vocabulary and saved files
│       ├── render/        map, system, flow and other views, and the line routing
│       ├── scan/          reading files, finding links, building the project model
│       ├── static/        CSS, JavaScript and icons
│       ├── templates/     preview HTML and SVG shapes
│       └── utils.py
└── tests/
    ├── fixtures/          small projects the tests scan
    ├── truth/             hand written answers for public projects
    └── measure.py         compares a scan with those answers
```

Relevant docs:

- `docs/blueprint-model.md`
- `docs/blueprint.schema.json`
- `docs/extensions.md`

## Requirements

- Python 3.10 or newer
- Git for the clone instructions below
- A browser for the interactive preview
- One Python package at runtime, [PyYAML](https://pyyaml.org), which is
  installed with stackscope. Building from source uses the build backend
  specified in [pyproject.toml](pyproject.toml).

## Installation

Clone the repository and install Stackscope into a virtual environment.

macOS and Linux:

```bash
git clone https://github.com/psandis/stackscope.git
cd stackscope
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

Windows (PowerShell):

```powershell
git clone https://github.com/psandis/stackscope.git
cd stackscope
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .
```

In a new terminal, activate the virtual environment before running the
commands below. `python -m stackscope` also works as the CLI entry point.

To have the `stackscope` command available without activating an environment,
install it with [pipx](https://pipx.pypa.io) from the repository folder:

```text
pipx install --editable .
```

The command then runs the code in the folder. `pipx uninstall stackscope`
removes it.

## Quick Start

Run these in the repository folder with the environment active.

Draw a map of your own project and open `map.svg` in a browser:

```bash
stackscope draw ./my-repo --format map --out map.svg
```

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

Start the preview using the bundle, then open
`http://127.0.0.1:5123` in your browser. The preview runs in the foreground.
Press Ctrl+C to stop it before running another command in the same terminal.

```bash
stackscope preview bundle.json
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
| `config/scan.json` | ignored folders, project markers, protocols, default ports and the preview port |
| `config/style.json`, `config/diagram.json` | colours, lanes, shapes, layout and texts of the views; `routing` in `style.json` is how the lines of every view keep clear of boxes |
| `config/graph.json` | the words for kinds and links, and the rules of the project map |
| `config/manifest.json` | what an extension may contain |
| `config/inventory.json` | when a piece of text is a reference to another file, in any language, and secret files |
| `config/relations.json` | how addresses are recognised, and which settings of Compose and Kubernetes files make a link |
| `config/messaging.json` | how a call writes its arguments, for every broker |
| `extensions/*/extension.json` | what each language looks like (`language`), Kafka's calls (`messaging`), and each reader and detector |
| `config/map.json` | sizes, colours and texts of the project map |
| `config/clouds.json` | cloud provider names and icons |
| `config/icons.json` | brand icons, vendor icon packs and the download timeout |

The paths are under `src/stackscope/`. The stylesheet of the browser preview is `static/css/preview.css`.
Set `STACKSCOPE_CONFIG_DIR` to a directory with JSON overrides. Nested objects
merge with the defaults and arrays replace the default arrays. The System and
Flow views read box dimensions and styles from `diagram.json`. Preview zoom
limits and step, drag bounds, and status timing are set in `style.json`.

## Extensions

The [extension catalog](src/stackscope/extensions) contains **68 built-ins**:
16 source readers, 25 technology detectors, 26 language descriptions and
the Kafka call patterns. Multiple extensions can read the same file.

### Source readers

| Input | What Stackscope reads |
| --- | --- |
| Docker Compose | `docker-compose*.yml` and `compose*.yaml` files, not test or development container ones: services, images, published ports, `depends_on`, `links`, environment settings, commands and mounted configuration |
| GitHub Actions | Workflows and references to actions |
| Kubernetes | Resources and workloads in YAML under `k8s` or `kubernetes` paths; settings of workloads, including ConfigMaps |
| Terraform | Providers and resources declared in `.tf` files |
| nginx | Upstream targets, proxy routes and server names in any file that is written as an nginx configuration, whatever it is called; a configuration that a service mounts or copies belongs to it |
| Example env files | Integration clues from filenames containing `env` and ending in `.example`, `.sample` or `.template` |
| Java | Kafka producers and consumers, common topic expressions, and selected Spring and Kafka Streams signals |
| npm | Application metadata and runtime dependencies from `package.json` |
| Maven and Gradle | Dependency declarations in `pom.xml`, `build.gradle` and `build.gradle.kts` |
| Python | Dependencies from requirements text files and `pyproject.toml` |
| PHP, Go, Ruby and .NET | Dependency declarations in `composer.json`, `go.mod`, `Gemfile` and `.csproj` files |

These readers extract selected signals. They do not execute builds or resolve
transitive dependencies. The Java and Compose readers recognise Kafka as well;
the calls that write to and read from topics, in every language, are the
`messaging` rules of the `kafka` extension.

### Language descriptions

Everything the scan knows about a language is in an extension of its own,
with a `language` field and no code: the file types and their names, the
comment marks, how a file names another file, which names a file declares,
the shorthands a settings file defines, how code reads a setting, how a
client is given the name of its server, and how a name gets a default value. A language that is not listed is
added the same way, with a folder under `~/.stackscope/extensions/`:

```json
{
  "name": "lua",
  "title": "Lua",
  "version": "1.0.0",
  "publisher": "Your organization",
  "license": "MIT",
  "requires": ">=0.2.4",
  "type": "language",
  "language": {
    "kind": "code",
    "types": { ".lua": "Lua" },
    "comments": { "line": ["--"], "block": [["--[[", "]]"]], "quotes": ["\"", "'"] }
  }
}
```

Java and Terraform describe their own files in their readers. The other built-in
descriptions are for Python, JavaScript and TypeScript,
Kotlin, Scala, C#, Swift, C, C++ and Objective-C, Go, Rust, PHP, Ruby,
COBOL, SQL, shell, PowerShell, HTML, YAML, TOML, XML, properties files,
JSON, CSS, SVG, Dockerfile, Makefile and documentation files.
The fields are in the [extension notes](docs/extensions.md).

### Technology detectors

| Area | Built-in detectors |
| --- | --- |
| Messaging | Apache ActiveMQ, Apache Pulsar, IBM MQ, JMS, RabbitMQ, TIBCO |
| Databases | Apache Cassandra, IBM Db2, Oracle Database, SQLite |
| AI services | Anthropic API, OpenAI API |
| Integration and gateways | Apache Camel, Apache HTTP Server, Apigee, MuleSoft, Red Hat 3scale, WSO2 |
| Applications and identity | Keycloak, Red Hat JBoss / WildFly, Salesforce, SAP |
| Cloud | AWS, Azure, Google Cloud |

Detectors match selected dependency names, container images, environment
variable names or text in code and settings files. A match is evidence of technology use. Detailed calls,
publishers and consumers require a source reader that supports those
relationships or an explicit declaration. Each detector's exact signals
are in its `extension.json` in the [catalog](src/stackscope/extensions).

### Add your own extension

Create a folder such as `acme_queue` under `~/.stackscope/extensions/`
(or under `$STACKSCOPE_HOME/extensions/` if set). Save this example as
`acme_queue/extension.json`, then replace the example dependency with the
one you want to detect.

```json
{
  "name": "acme_queue",
  "title": "Acme Queue",
  "version": "1.0.0",
  "publisher": "Your organization",
  "license": "MIT",
  "requires": ">=0.2.1",
  "type": "queue",
  "detect": {
    "dependency": ["npm:acme-client"]
  }
}
```

Run `stackscope query ./my-repo components` against a project that declares
the dependency and look for `tech_acme_queue`. The folder name and manifest
`name` must match. A valid user extension with the same name as a built-in
replaces it. A detector like the one above needs only JSON. An extension
that includes `parser.py` requires `STACKSCOPE_ALLOW_CODE=1`, which you
should set only for code you trust. An extension is installed by putting its
folder in place. See the [extension notes](docs/extensions.md).

## Storage

CLI exports write to the paths you specify with `--out` or
`--*-out`. Existing files at those paths are overwritten. Preview serves
an HTML file from a temporary directory, and its export buttons download
files through your browser. `icons fetch` saves assets under
`$STACKSCOPE_HOME/icons`, which defaults to `~/.stackscope/icons`.

## Scanning Several Projects

A project is the nearest folder marked by `.git` within the scan root.
Without that marker, Stackscope uses the outermost directory with a
configured project manifest, or falls back to the scan root. Components
and relationships stay scoped by project. Scan a single project when
using the System or Flow view.

In a scan of several projects, component ids start with the project's folder
path, for example `shop__db`. If the path has characters that an id cannot
hold, such as `-` or `/`, a short hash of the path is added (`my-app` becomes
`my_app_431cf0`), so that two projects never share an id.

A source path that is not a directory or a saved blueprint stops the run with
an error.

## Icons

Brand icons from Simple Icons are included. The CLI can also download the
`aws`, `azure` and `google` icon packs. Vendor downloads require network
access and accepting the terms for the selected pack.

```bash
stackscope icons fetch aws
stackscope icons fetch aws --accept-terms
```

The first command prints the pack's terms information and download page
without downloading. SVG, System, Flow and the browser preview use the
same icon lookup. By default it tries downloaded vendor assets, bundled assets,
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

Renders the architecture from a local directory, a saved blueprint or a
bundle. The default format is `mermaid`. Without `--out`, the result goes
to standard output. Use `--view` to apply saved node positions to SVG or
HTML. System and Flow compute their own layouts.

When scanning a single project, `--declare FILE` selects a declarations
file in place of the project's `stackscope.json`.

Supported formats:

- `map` (SVG [project map](#project-map) of any project)
- `system` (SVG system view of one project)
- `flow` (SVG event flow through detected or declared publish/consume relationships)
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

### Optional map agent

`--agent` and `-agent` are equivalent. The default mode, `polish`, only
reorders map boxes. Use `discover` to investigate missing connections or
`full` to investigate, review and then polish the resulting map.

#### Find connections

```bash
stackscope draw ./my-repo --agent --agent-mode discover --agent-report findings.json --out map.svg
```

Open `findings.json` and check each suggestion against its `source_path`,
`line` and any assignment lines in `bindings`. The report also lists graph
issues and topics missing a publisher or consumer under `review`. Without
`--agent-report`, JSON goes to stderr.

To accept a suggestion, substitute its actual `id` for `ID` in
`stackscope draw ./my-repo --agent --agent-mode full --accept ID --bundle-out reviewed.json --out reviewed.svg`.
Repeat `--accept` for each connection you want. A changed source file invalidates
its IDs. Approval applies to this run. Replay with
`stackscope draw reviewed.json --format map --out replay.svg`. The bundle
contains the blueprint and view. A view alone cannot store new connections.

Discovery needs a project directory. It checks scanned code for calls using
URLs, host names and messaging topics that match a unique known target in
the project. Python analysis handles simple module constants, string addition
and f-strings. Other languages use single-line patterns. Dynamic routing,
indirect calls and undeclared services can be missed. A matching name can also
be incidental. Only explicitly accepted suggestions change the graph.

Measured on 20 public projects that together had about 35 connections missing
from the map: offline discovery suggested none of them. Model review has been
tested with simulated replies only.

For model review use e.g. `--agent openai:MODEL --agent-mode discover`.
By default the model sees numbered candidates with connection and match types,
and flags for variable resolution and startup dependencies. It cannot inspect
the actual call without `--agent-share-code`. That option also checks custom
calls such as `client.invoke("billing")` and shows those only with model support.
It sends the matching call and assignment lines, up to 400 characters each, with
every quoted text and unquoted `NAME=value` hidden; only the name of the target
stays. Names of functions and variables are sent, so use a trusted provider.
You can approve the resulting IDs offline. Each batch of up to 40 candidates
makes one request. Model support is advisory and never grants approval.

#### Polish the layout

```bash
stackscope draw ./my-repo --agent --out map.svg
```

With a model, write `--agent openai:MODEL`, or `--agent openai --model MODEL`,
where `MODEL` is the model identifier of that provider.

A bare `--agent` works offline, with no API key and no extra dependency. It draws
a map; with `--agent` no other format is accepted.

What happens:

1. The overview of the map is drawn, and three numbers are counted: lines that
   pass through a box, places where two lines cross, and the total length of the
   lines. Curves are sampled.
2. Another order of the boxes within their rows or columns is proposed. Offline,
   two boxes are swapped at a time, up to 100 swaps in a pass. With a model, the
   model proposes the order.
3. The proposal is drawn and kept only if it is better: no more lines through
   boxes, no more crossings, and then fewer of these or shorter lines.
4. This repeats until nothing gets better or the passes are used up.

The counts before and after are printed as JSON on stderr. Set
`--agent-iterations` from 1 to 5; the default is 3 offline and 1 with a model.

| Provider | API key variable | Default model variable |
| --- | --- | --- |
| openai | OPENAI_API_KEY | OPENAI_MODEL |
| claude | ANTHROPIC_API_KEY | CLAUDE_MODEL |
| gemini | GEMINI_API_KEY | GEMINI_MODEL |
| grok | XAI_API_KEY | GROK_MODEL |
| ollama | Local server on 127.0.0.1:11434 | OLLAMA_MODEL |

For layout, a model receives numbered rows of boxes, the lines between those numbers and the
crossing count. Project names, paths, code and evidence are not sent. Each pass
makes at most one request, and a request to a cloud provider may cost money on
your account with that provider. A reply that is not a reordering of the same
boxes stops the command with an error. The providers have been tested with
simulated replies only.

`--view-out` saves the order, and `--view` draws the map with it again. The order
applies to the map format only. Drawing without the view gives the usual map.

```bash
stackscope draw ./my-repo --agent --out map.svg --view-out map-view.json
stackscope draw ./my-repo --format map --view map-view.json --out replay.svg
```

### `preview`

Serves the browser architecture preview. By default it binds to `127.0.0.1:5123`.

```bash
stackscope preview ./my-repo
stackscope preview blueprint.json --view view.json --port 5123
stackscope preview bundle.json --port 5123
```

The interactive graph is rendered as SVG. Use `--port` if the default
port is in use, or `--host` to change the bind address.

Current preview features:

- component and source filters
- searchable component list
- inspector with incoming, outgoing, and evidence views
- relationship focus
- shareable URL state
- hide/show tools
- zoom
- drag-to-move node layout; lines go around the boxes you move
- Export View for updated `view.json`, and Export JSON for the current selection,
  and Full bundle for the complete blueprint with the current view, including hidden components
- Export Mermaid and Export HTML for the displayed diagram

### `inventory`

Counts every file, reads it and lists which folders refer to which, with the
first file and line of each link. A timer and an estimate are written to the
error stream. Secret files such as `.env` are listed but not opened.

```bash
stackscope inventory examples/sample-app
```

### `supported`

Lists the file types, package files and technologies, collected from the
settings and extensions.

```bash
stackscope supported
```

### `query`

Returns JSON for a query against a local directory, blueprint or bundle.

Supported query values:

- `components`
- `relationships`
- `cloud`
- `pipelines`
- `topics` (who writes and reads each Kafka topic)
- `find:<term>` (matches component names and IDs)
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

Exports a local directory, blueprint or bundle. The default format is
`json`. Without `--out`, the result goes to standard output.

Supported formats:

- `map`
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

## Project Map

The map shows how a project is put together: its parts, what they use and
what passes between them. It works from the files only.

```bash
stackscope draw ./my-repo --format map --out map.svg
```

Open the file in a browser:

- The frame is the project. What is outside it, such as a database or an
  external API, is below the frame.
- **open ▸** on a folder shows its folders and files and what they are related
  to outside it. **◂ back** returns.
- A click on a box selects it: its own lines stay strong and the rest fade.
  Hovering a line shows the file and line it was read from.
- The bar above the frame has a search by name, a switch for showing only the
  selection and what touches it, and a button that shows everything again.
  The words, sizes and colours of the bar are in `config/map.json`.
- With Kafka, the broker and its topics are in the middle. Writers and
  readers of each topic are beside them.
- A dashed line means only that one is started before the other.
- Folders of separate repositories under one folder are separate projects:
  what one names in another is not a line.
- An image viewer shows the first view. Opening and clicking need a browser.

Every thing is in the model once. A service and the code its image is built
from are one thing, and so is a container and the class its command runs.

File references are read in Python, JavaScript, TypeScript, Java, Kotlin,
Scala, C#, Swift, Go, Rust, PHP, Ruby, C, C++, shell, Terraform and
Dockerfiles. Comments are not read, also when they follow code on the same
line, but a comment mark inside a quoted string is kept. Kafka topics have
been read in Java, Go, C# and Kotlin projects, and in small samples in
Python and JavaScript.

A line between two services comes from an address: a setting of a Compose or
Kubernetes file, a connection string or client call in code, a gateway
configuration or a `package.json` proxy.

Limits:

- A name built at run time, such as a topic held in a variable that no file
  gives a value, or a quoted start joined to a variable as in
  `"orders-" + region`, is reported and not guessed.
- Where a name is used without an import line, as inside a Java package, a
  local variable that is called or indexed like another file's function can
  make a wrong line.
- A large project gives many lines. Its folders and the click help, but a
  dense view is still hard to follow.
- A name found only in an example env file is listed under the map and not
  drawn. An example file of a settings file that a service asks for and that is
  not in the project gives the values of the names the code reads.
- The browser preview does not show the map.

### How much it finds

A line is drawn only where a file says so: an import, a dependency, a call or
a setting that names the other side. A name that merely looks the same is not
a link. So lines can be missing, and more likely in a project that writes its
addresses or imports in a way no extension describes.

Measured on 2026-12-17 on five public projects that no rule had been written
against, picked by a fixed rule and read by hand before the scan:

| Version | Connections between services found |
| --- | --- |
| 0.2.4 | 26 of 48 |
| 0.2.5 | 34 of 48 |

One of the five projects holds half of the connections and both versions find
all of it. On the other four, 0.2.4 found 2 of 24 and 0.2.5 finds 10 of 24. Some
drawn lines are not true. So expect a starting point to complete, not a finished
picture. The method is `tests/measure.py`; the hand written answers are in
`tests/truth/`.

Known gaps:

- Settings that a configuration server hands out to other services.
- A folder built into two services: its code is given to neither.
- A topic name or address put together while the program runs.
- A language or framework that no extension describes.

## Flow View

The Flow view shows event routes inferred from publish and consume
relationships, including numbered steps and any detected failure path.
The bundled example uses Java and Kafka. A project with only dependency
or image matches does not have enough evidence for a Flow diagram.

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

The System view shows services, data stores, external services and cloud
resources for one project. Its legend distinguishes found and inferred
connections. Source locations, ports and protocols are displayed where
available. A broker can be drawn as a bus when it meets the configured
client threshold and fits the layout. Boxes stand in rows on one grid, as on
the project map, and a line that passes rows runs in the space between two
columns, never across a box.

```bash
stackscope draw ./my-repo --format system --out system.svg
```

## Privacy and Secrets

The built-in env reader selects example files matching its manifest. It
does not scan `.env` or `.env.local`. `inventory` and the project map list
secret files such as `.env` and key files without opening them. Built-in connection readers extract
details such as host, protocol and port instead of storing raw environment
values. Compose and Kubernetes files, and JSON settings that code reads, are
read to find addresses; the values are not stored. Credentials in dependency URLs of `package.json` are removed, and
names from the scanned project are escaped in the browser preview. Blueprints still contain source paths, internal names, and
architecture details, so review an export before sharing it. The ignored
directories list is configurable in `scan.json`.

The built-in local agent runs offline. Selecting a model sends layout data
or discovery metadata to that provider. Only `--agent-share-code` enables
source snippets. Keep reports and bundles private as they include project details.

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

Run the test suite from the repository root with the environment from
[Installation](#installation) active:

```bash
python -m unittest discover -s tests
```

The suite includes extension manifests and fixtures, expected scan results,
cloud boundaries, drawing checks, output redaction, and CLI examples from
this README. The README command test skips vendor downloads and the
long-running preview server. Links between files are checked for each
language with the cases in `tests/languages/cases.json`. The test of the map's
browser script runs when Node is installed. `tests/measure.py` compares a
scan of a project with the answers in `tests/truth/`.

## License

MIT. See [LICENSE](LICENSE).
