# Changelog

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
