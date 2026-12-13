# Changelog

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

### Changed

- The installed package is now `stackscope` (it was `src`). Code that imported `src.stackscope` must import `stackscope`.
- Source layout reorganised into `config`, `model`, `scan`, `render`, `templates` and `static`.
- Scan, diagram and icon rules moved from code to JSON files in `config/`. Each source type has its own parser module.
- The browser preview is in its own HTML, CSS and JavaScript files.
- In a scan of several projects, component ids start with the project name, and each component has a `project` field.
- Mermaid in the exported HTML: 11 to 12.4.1.
- Build requirement: setuptools 84.2.1 or newer.
- Sample app updated: express 5.3, pg 8.23, redis 6.4, TypeScript 7.0, PostgreSQL 18, Redis 8, actions/checkout and setup-node v7. Its saved files were regenerated.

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
