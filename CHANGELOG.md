# Changelog

## 0.1.1 - 2026-12-13

### Security

- Only example env files are read (`*.example`, `*.sample`, `*.template`). Earlier versions also read `.env` and `.env.local`.
- Env values are no longer stored in the blueprint, bundle or HTML output.

### Added

- System view: a message broker used by three or more services is drawn as a bus.
- Box, group, resource and line label shapes are SVG files in `templates/shapes/`.
- Docker Compose: technology is recognised from the image name, for example PostgreSQL and Apache Kafka.
- Icon bank: brand icons from Simple Icons are included. `stackscope icons fetch aws|azure|google --accept-terms` downloads the vendor packs to `~/.stackscope`.
- System view (`draw --format system`): services, data stores, external services and cloud resources, with a key, sources and found or inferred connections. Styles are in `config/diagram.json`.
- The blueprint records the file and line of each finding, image and framework versions, ports and protocols, real Terraform resource names, and whether a relationship was found or inferred.
- A service known only from an example env file is linked to the application as an inferred call.

### Fixed

- Ports and protocols come from the address a service is configured with, not from the published port. Only host, protocol and port are read, never the value.
- An nginx config inside a service's build folder is part of that service.
- The version shown for a container comes from its image, not from `package.json`.
- A folder with a compose file is one project even without git.
- Docker Compose: the long form of `depends_on` is read, and volumes and networks are no longer listed as services.
- Cloud icons are included in the installed package.
- Installed and built folders (`node_modules`, `dist`, `venv` and others) are no longer scanned.
- Scanning a folder of several projects no longer connects them: a workflow builds only its own project, and services with the same name stay separate.

### Changed

- Scan rules moved from code to `config/scan.json`. Each source type has its own parser module.
- Source layout reorganised. The installed package is now `stackscope` (it was `src`). Run it with `stackscope` or `python3 -m stackscope`.
- The browser preview is in its own HTML, CSS and JavaScript files.
- In a scan of several projects, component ids start with the project name, and each component has a `project` field.
- Mermaid in the exported HTML: 11 to 12.4.1.
- Build requirement: setuptools 84.2.1 or newer.
- Sample app updated to current package, image and action versions.

## 0.1.0 - 2026-04-01

- First version.
