# Changelog

## 0.2.6 - 2026-12-17

### Added

- `--agent-mode discover` looks in the code for calls to a known service or topic that the map does not have, and lists each with its file and line. `full` does that and then orders the map. Nothing is added unless it is accepted with `--accept`. `--agent-report` writes the report and `--bundle-out` saves the drawn result. Offline it suggested none of about 35 missing connections on 20 projects.
- `--agent-share-code` sends the matching lines to the model, with every quoted text and unquoted value hidden except the name of the target.

### Fixed

- A Helm chart or other templated Kubernetes file no longer prints an error for every template. What is written in it is read; a name that the template fills in makes no box.
- Saying where a Compose service is built from no longer makes a line between services.
- A framework's settings file makes lines only from its standard place. One deeper down, such as a file that a configuration server hands out, says nothing about that server.

## 0.2.5 - 2026-12-17

### Added

- `draw --agent` (also `-agent`) orders the boxes of the project map to have fewer lines through boxes, fewer crossings and shorter lines. A bare `--agent` works offline. `openai`, `claude`, `gemini`, `grok` and `ollama` send only the numbered layout, the edges and the crossing count. It changes no component, connection or evidence. `--view-out` saves the order. The model providers are tested with simulated replies only.
- Every service that a Compose or Kubernetes file declares is a box, also when nothing names it.
- An nginx configuration is recognised by what it says, whatever it is called, and its `set` variables and server names are read.
- Addresses in a command, in a ConfigMap mounted as files, in a framework's own `application` settings file, and every address of one setting are read. An example settings file stands in for a missing `.env`, only for what the code reads.

### Fixed

- A Compose file is read as YAML, so its indentation does not matter. Variant names such as `docker-compose.dev.yml` are read; test and development container files are not.
- The same project could give a different map from one run to the next.
- An address told about in a sentence in code no longer makes a line.
- A setting written under `environment` wins over the example file, a test Compose file makes no line, and a ConfigMap that no container mounts makes no line.

- A scan skips symbolic links, secret files and files over the size limit, and a file that cannot be read does not stop it.
- Kubernetes workloads of one name in different namespaces stay apart, and Kubernetes files are read as YAML.
- Kafka topics and brokers of separate projects under one folder stay apart.
- A blueprint, view or declarations file that is not valid gives a clear error instead of a Python trace.
- The browser preview keeps hidden components in an exported view. `Export JSON` saves the current selection, and the new `Full bundle` the whole blueprint.

### Measured

- On five public projects no rule was written against, 34 of 48 connections were found (0.2.4: 26). One project is half of them and was already found; on the other four, 10 of 24 (0.2.4: 2). Some lines drawn there are not true.

## 0.2.4 - 2026-12-17

### Added

- The project map has a bar above the frame: a search by name, a switch that shows only the selection and what touches it, and a button that shows everything again. Its words, sizes and colours are in `config/map.json`.
- Every language is described by an extension (`language` field, no code): file types and their names, comment marks, how a file names another, which names it declares, shorthands and root markers. There are 26 new ones, and Java and Terraform describe their files in their own extensions. A user extension can add a language.
- Kafka's call patterns are the `messaging` field of the new `kafka` extension.
- The map's model is stored in the blueprint (components, `publishes`, `consumes`, `creates` and `imports` relationships, evidence of references, uses and owners), so a saved blueprint draws the same map without the project. What the model adds is marked and left out of the other views and of `query`, which look the same as before. The JSON export shows everything.
- Checks that tie the documents to the code: the model document names every kind the code uses, a saved blueprint fits `docs/blueprint.schema.json`, and every field of the extension manifest is described in `docs/extensions.md`.

### Changed

- Compose and Kubernetes settings are read as YAML, and PyYAML is now a dependency. A workload is linked to another when a setting of its own holds an address whose host is exactly that name, and its code reads the setting, or the setting is written for it, or its framework reads a setting of that name. A shared ConfigMap entry that a workload does not read makes no link. The link names the line of the code that reads the setting.
- Code that gives a client the name of its server, such as `Redis(host="redis")` or a connection string `Server=db;`, is a link, named from that line. The calls are written for each language in its extension (`address_calls`).
- The `links` of a Compose service are read, also with an alias. Like `depends_on` they say only a start order.
- A string or word is no longer taken for a file or package only because the names match: a package name counts on an import line or in a package file, a plain path has to be the path itself or, outside code or with three or more parts, end exactly one folder, and a declared class or function name counts where it is used as a type or called. The parent of a Maven module is not taken for its name. Spring view names, Laravel path, view and config helpers, Flask templates, Rust `use` lists, `__dirname` paths, class names in properties files and what a Dockerfile copies and starts are read.
- A topic whose name has a default, as in `getenv("KAFKA_TOPIC") ?: "orders"` in Kotlin, C#, Python, JavaScript or a Go function, is found; a settings file that gives the variable a value replaces the default. `listOf(topic)` is read. A constant of another repository no longer names a topic.
- Nothing is linked on a guess: a GitHub workflow builds only what it names or what its package command runs on at the repository root; a dependency or example setting of another package's folder is not the application's; a service known from an example env file is called only when the code reads its variable; a host in a sentence is not a technology.
- A second `nginx.conf` in another folder is a gateway of its own, two packages with alike names in different folders stay two, test and example folders are left out of every view, and only what runs is said to run as a Kubernetes workload.
- Also read: a host that is the default of a placeholder such as `${x.host:customer}`, a default `host` parameter in Python, a gateway configuration that a Compose service mounts or its Dockerfile copies (it is that service), the `proxy` of a `package.json`, and a JSON setting the code reads.
- An nginx upstream of several servers is no longer a part of its own: the gateway is linked to each server.
- A host of another domain, such as `api.example.com`, is no longer taken for a part called `api`.
- What runs (a Deployment, StatefulSet or similar) says what a thing is, before a Service or a volume claim of the same name.
- Comments are removed per line and string by string: a comment that follows code is not read, and a comment mark inside a quoted string, such as `"http://x"`, is kept.
- A topic name that is joined to something at run time, as in `"orders-" + region`, is reported and not guessed.
- Folders of separate repositories under one folder are separate projects. What one names in another is not a line.
- The System view lays out its boxes on the same grid as the map, in place of its own layout. A line that passes rows runs in the space between two columns, and the lines into a bus end straight above it.
- The words for kinds, links and files are one vocabulary in `config/graph.json`, and the System and Flow views use it. Texts and measures that were written in their code are in `config/diagram.json`.
- A file that declares names is read once. The scan code is in smaller modules: the model (`graph.py`), how it is built (`build.py`), where a path belongs (`grouping.py`, `placement.py`), programs and topics (`programs.py`), links (`links.py`), and the map in `map_data.py`, `map_view.py`, `map_layout.py` and `map_svg.py`.

### Removed

- `config/files.json` and `config/comments.json`: file types and comment marks are in the language extensions.
- `docs/v1-scope.md`, which described a scope long passed.

### Fixed

- The same project drawn twice could give two different pictures: two lines of one box that lead to the same column changed places. They are now ordered by name.
- The project map left out topics that only the Java reader could name, such as the topics of the bundled event-flow example. It now shows every topic of the blueprint, each once, and lists the places where a topic is named only when the program runs.
- No line of the map, System, Flow or SVG view goes through a box: a line that would is taken around the boxes by one shared router, set in `routing` in `config/style.json`.
- A call that stands in a comment after code was counted as a call in Java, Python, JavaScript, Go and C#, and gave topics that do not exist.
- Two repositories under one folder were joined by a relative import.
- A topic named in a command, as in `kafka-topics --create --topic`, was read with its quotes.

## 0.2.3 - 2026-12-14 23:02 CET

### Added

- Project map (`draw --format map`, also in `export`): the parts of any project, what they use and what passes between them, as one SVG. Folders open into their files, a click shows one part's lines, and every line has the file and line it was read from.
- One model behind the map: every thing once, with what it belongs to and whether it is the project's own or outside it. The model is checked before it is drawn.
- Kafka topics with their writers and readers, read from code and commands.
- `inventory` counts and reads every file, with a timer, and lists which folders refer to which. `supported` lists file types, package files and technologies.
- References between files in Python, JavaScript, TypeScript, Java, Kotlin, Scala, C#, Swift, Go, Rust, PHP, Ruby, C, C++, shell and Terraform, including import shorthands of `tsconfig.json` and `composer.json`.
- A part that names another by address is linked to it, and so is code that passes a configured address to a call.
- Java applications without their own reader are found from `pom.xml` and Gradle files.
- Detection of the Anthropic API, the OpenAI API and SQLite, also from text in code.

### Changed

- A service and the package in the folder its image is built from are one component, when the files show which folder that is.
- Dependencies on a repository's own npm packages are links between its applications.
- Text signals and links are not read from comment lines, or from test, documentation and example folders.

## 0.2.2 - 2026-12-14 07:30 CET

### Fixed

- Lines go around boxes that were moved by hand, in the SVG view and the browser preview.

### Changed

- The box measures of the System view and of the browser preview are read from `diagram.json` and `style.json`. Drawings look the same.
- The preview port and the icon download timeout are settings.
- The version is written in one place, `src/stackscope/__init__.py`, and the package reads it from there.
- The README describes installation with pipx, project ids, input errors and the new settings.

## 0.2.1 - 2026-12-13 23:46 CET

### Added

- Manifest-based source readers and technology detection. User extensions can supply dependency, image and environment-name rules, protocol and port defaults, and a custom SVG icon. Multiple extensions can read the same file.
- Dependency readers for Maven, Gradle, Python requirements, pyproject.toml, Composer, Go modules, Ruby gems and .NET project files.
- Detection rules for RabbitMQ, JMS, TIBCO, IBM MQ, Oracle Database, IBM Db2, MuleSoft, Apigee, Salesforce, SAP, Apache ActiveMQ, Camel, Pulsar, Cassandra and HTTP Server, WSO2, JBoss / WildFly, Keycloak, 3scale, AWS, Azure and Google Cloud. These rules identify technology use. They do not reconstruct calls or message routes.
- JSON overrides through `STACKSCOPE_CONFIG_DIR`. System and Flow drawing styles and box dimensions use `diagram.json`. Preview zoom, drag bounds and status timing use `style.json`.
- Shared icon lookup for SVG, System, Flow and browser preview, with configurable vendor, bundled, custom and extension sources.

### Fixed

- The preview no longer runs markup from a scanned project, and tokens in `package.json` URLs are not written out.
- A path that is not a directory is an error. A `k8s` folder can be scanned directly.
- Projects whose names differ only in punctuation, such as `my-app` and `my_app`, no longer overwrite each other. Ids of projects with such characters in their path changed.
- `mongo-express` and `postgres-backup` are no longer taken for databases. A workflow no longer "builds" a ready-made image.
- Every Java `topicPattern` is its own topic. Maven `dependencyManagement` is not read as use.
- SVG and preview lines go around boxes and labels no longer cover them. Flow view labels and key no longer overlap. Each cloud has its own boundary.
- Registry ports and image tags no longer cause services on the same registry to be identified as the same image.
- Unrelated folders containing an `extension.json` file remain visible to the scanner.

## 0.2.0 - 2026-12-13 21:02 CET

### Security

- Only example env files are read (`*.example`, `*.sample`, `*.template`). Earlier versions also read real `.env` and `.env.local` files.
- Env values are no longer stored in the blueprint, bundle or HTML output. Earlier versions copied them into the output, including passwords and keys. If you shared output made with 0.1.0 from a project with a real `.env`, change those secrets.

### Added

- Flow view (`draw --format flow`): how an event travels through services and Kafka topics, with numbered steps, the failure path and storage.
- System view (`draw --format system`): services, data stores, external services and cloud resources, with a key, sources, and found or inferred connections. A message broker used by three or more services is drawn as a bus.
- `stackscope.json` states what files cannot show; such lines are marked "declared". `draw --declare` names another file.
- Java source is read for Kafka producers and consumers, Spring, Kafka Streams and API paths. `query topics` lists who writes and reads each topic. Topics set at runtime are reported, not guessed.
- Icon bank: brand icons from Simple Icons are included. `stackscope icons fetch aws|azure|google --accept-terms` downloads the vendor packs to `~/.stackscope`.
- Shapes of the SVG views are files in `templates/shapes/`.
- The blueprint records the file and line of each finding, image and framework versions, ports and protocols, real Terraform resource names, and whether a relationship was found or inferred.
- A service known only from an example env file is linked to the application as an inferred call.
- `python3 -m stackscope` runs the tool.
- Example project `examples/event-flow`.

### Fixed

- Installed and built folders (`node_modules`, `dist`, `venv` and others) are no longer scanned.
- Scanning a folder of several projects no longer connects them: a workflow builds only its own project, and services with the same name stay separate.
- Docker Compose: the long form of `depends_on` is read, and volumes and networks are no longer listed as services.
- Docker Compose: technology is recognised from the image name, for example PostgreSQL and Apache Kafka.
- Ports and protocols come from the address a service is configured with, not from the published port. Only host, protocol and port are read.
- An nginx config inside a service's build folder is part of that service.
- The version shown for a container comes from its image, not from `package.json`.
- A folder with a compose file is one project even without git.
- Cloud icons and other data files are included in the installed package.
- `query topics` crashed with `KeyError: 'line'` on a project with declared connections.
- A description in `stackscope.json` now applies to any topic, not only names starting with `events.`.

### Changed

- The installed package is now `stackscope` (it was `src`). Code that imported `src.stackscope` must import `stackscope`.
- Source layout reorganised into `config`, `model`, `scan`, `render`, `templates` and `static`.
- The browser preview is in its own HTML, CSS and JavaScript files.
- In a scan of several projects, component ids start with the project name, and each component has a `project` field.
- Mermaid in the exported HTML: 11 to 12.4.1.
- Build requirement: setuptools 84.2.1 or newer.
- Sample app updated: express 5.3, pg 8.23, redis 6.4, TypeScript 7.0, PostgreSQL 18, Redis 8, actions/checkout and setup-node v7. Its saved files were regenerated.
- The evidence kind `kafka_runtime_topic` is now `runtime_topic`.

### Tests

- Tests for the env file handling, ignored folders, project separation, Java Kafka reading, the flow view, the system view and icon pack extraction.
- A browser test clicks through the preview in headless Chrome; it is skipped when Chrome is not installed.

### Documentation

- The screenshot moved to `assets/screenshot.png`, where the portfolio site reads it (2026-12-13).
- README: requirements, installation for macOS, Linux and Windows, storage, flow view, system view, secrets handling, and a new screenshot.
- `docs/v1-scope.md` and `docs/blueprint-model.md` updated.

## 0.1.0 - 2026-04-01 01:33

- First version: scan, draw, export, preview and query for Docker Compose, `package.json`, GitHub Actions, Kubernetes, Terraform, nginx and env example files.
- Later in April 2026: license and README changes, and a screenshot.
