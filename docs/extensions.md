# Extensions: design

The first sections describe the design. The last section says what exists today.

## The model

An extension is one technology: Kafka, RabbitMQ, JMS, Apigee, Java, nginx. One technology is one folder. The core knows no product names.

Stackscope defines the connection points. An extension fills them. Most extensions are data only.

```text
project files
     |
     v
 1. read     extensions with a parser turn files into facts
     |
     v
 2. detect   every extension matches facts: is this technology used?
     |
     v
 3. connect  every extension matches code lines: who calls, writes or reads what?
     |
     v
 blueprint --> views
```

## Facts

Parsers report facts. Extensions match against them. A new extension therefore benefits from every parser that already exists.

| Fact | Example | Reported by |
| --- | --- | --- |
| dependency | `npm:amqplib`, `maven:org.springframework.kafka:spring-kafka` | package.json, pom.xml parsers |
| image | `rabbitmq:3` | Compose, Kubernetes parsers |
| env | `RABBITMQ_URL` (name, host and port; never the value) | Compose, env example parsers |
| code | a line of Java, PHP or Python with file and line number | language parsers |

## Folder

```text
extensions/rabbitmq/
  extension.json     required   the manifest
  icon.svg           required for technologies drawn in a view
  example/           required when shipped with stackscope, recommended otherwise
  expected.json      required with example/: what scanning it must produce
  parser.py          optional   only when data is not enough
  README.md          optional
```

## Manifest

```json
{
  "name": "rabbitmq",
  "title": "RabbitMQ",
  "version": "1.0.0",
  "publisher": "psandis",
  "license": "MIT",
  "requires": ">=0.3.0",
  "type": "queue",
  "detect": {
    "image": ["rabbitmq"],
    "dependency": ["npm:amqplib", "maven:org.springframework.boot:spring-boot-starter-amqp"],
    "env": ["RABBITMQ_"]
  },
  "patterns": {
    "java": {
      "publishes": ["rabbitTemplate\\.convertAndSend\\(\\s*(?P<target>[^,)]+)"],
      "consumes": ["@RabbitListener\\([^)]*queues\\s*=\\s*(?P<target>[^,)]+)"]
    }
  }
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `name` | yes | lower case, the same as the folder name |
| `title` | yes | shown in views |
| `version` | yes | version of the extension |
| `publisher`, `license` | yes | who made it and on what terms |
| `requires` | yes | stackscope versions it works with |
| `type` | yes | `queue`, `database`, `gateway`, `saas`, `language`, `runtime`, `delivery`, `infrastructure` |
| `detect` | one of `detect`, `patterns` or a parser | evidence that the technology is used |
| `patterns` | | per language: `publishes`, `consumes`, `calls`, each with a `target` group |
| `files`, `order` | with a parser | which files the parser reads, and when |
| `icon` | | relative SVG path within the extension. Defaults to `icon.svg` |
| `connection` | | optional default `protocol` and `port` |
| `facts` | | data only: each entry names a `fact` (such as `dependency`) and a `pattern` that reads it from the files in `files`, optionally inside `within` |
| `rules` | | settings that the extension's parser reads; free form, owned by the parser |
| `language` | alone, it is enough | what the extension says about the files of a language, below |
| `messaging` | alone, it is enough | how code writes to, reads from and creates the topics of a broker, below |

### The language field

A language extension is data only and has no example. Everything the scan knows about a language is here, and nowhere else.

| Key | Meaning |
| --- | --- |
| `kind` | `code`, `config`, `data` or `documentation`; with `types` |
| `types` | file ending to the name shown for it, such as `".py": "Python"` |
| `comments` | `line` marks, `block` pairs, `quotes`, `spaced`, `keep`; `suffixes` or `names` when they differ from `types` |
| `declarations` | `pattern` and `scope` (`folder` or `project`): names a file declares, so that a file using the name refers to it |
| `paths` | `pattern`, `bases`, `drop_trailing`, `names`, `separator`, `endings`: ways of naming a file that this language has, such as `mod` in Rust |
| `names` | file name to what it is called, for files known by their name, such as `Dockerfile`; with `kind` |
| `member_imports` | names imported from a package's own modules, as `use crate::{A, B}` in Rust: `pattern` (groups `root`, `path`, `names`), `declares`, `own_roots`, `source_folder`, `package_marker`, `module_files`, `root_files` |
| `aliases` | `files`, `pattern`, `replace`: shorthands a settings file declares for folders |
| `root_markers` | files that mark the root of a project of this language |
| `end_comment` | pattern of a comment that can follow code on a line |
| `constants` | patterns that give a name a fixed value: groups `name` and `value`, or `alias` for a function that returns it; `setting` for the variable whose value, if a settings file gives one, replaces the default |
| `address_calls` | patterns, with a group `host`, for the calls that give a client the name of its server |
| `env_reads` | patterns, with a group `name`, for the places where code reads a setting such as an environment variable |

### The messaging field

`uses_it` lists markers: code is searched for the broker only in a file that has one. `publishes`, `consumes` and `declares` are patterns that end where the topic argument begins. How an argument is written (quotes, constants, lists) is in `config/messaging.json`, for all brokers.

`topic_technology` is the technology that parsers give to the topic components of this broker. With it, the topics a parser finds and the ones the patterns find are the same topics on the project map.

A target that cannot be resolved to a constant or a literal is reported as set at runtime. It is never guessed.

## Parser

Only for formats that patterns cannot describe, such as XML proxies or nested YAML.

```python
def scan(blueprint, source_path: str, text: str, rules: dict) -> None:
    """Report facts or components for one file."""


def resolve(blueprint, rules: dict) -> None:
    """Optional. Runs once per project after all files are read."""
```

A parser uses only `stackscope.model` and `stackscope.utils`.

## Where extensions live

| Place | Contents | Code runs |
| --- | --- | --- |
| `src/stackscope/extensions/` | shipped with stackscope | yes |
| `~/.stackscope/extensions/` | added by the user | only with `STACKSCOPE_ALLOW_CODE=1` (later: accepted at install) |
| the scanned project | never loaded | never |

A user extension replaces a shipped one with the same name. `list` shows that it does.

More than one extension can read the same source file. Each matching extension
runs in manifest `order`, then name order.

Technology extensions can provide a `connection` object with an optional
`protocol` and `port`. These are defaults. Protocols and ports extracted
from project files take precedence. Extensions of type `queue` are eligible
for the same message-bus rendering as the built-in brokers.

Set `STACKSCOPE_CONFIG_DIR` to a directory containing overrides for
`scan.json`, `diagram.json`, `style.json`, `clouds.json`, or `icons.json`.
Override files can contain only the fields you want to change. Objects merge
by key, and arrays replace the default array.

## Loading

1. Read every manifest. No code is imported.
2. Reject an extension that fails validation or whose `requires` does not match, and say why.
3. Import a parser only when a file matches its `files` rule.
4. An error in one extension is reported with its name; the scan continues with the others.

## Commands

```bash
stackscope extensions new rabbitmq        # creates the folder with a template
stackscope extensions check ./rabbitmq    # validates it
stackscope extensions add rabbitmq.zip    # checks, then installs
stackscope extensions list
stackscope extensions disable rabbitmq
stackscope extensions remove rabbitmq
```

## Adding a technology

1. `stackscope extensions new <name>`.
2. Fill in `detect` with images, dependencies and env prefixes.
3. Add `patterns` for the languages that use it.
4. Put a small real-looking project in `example/`. Use no customer material and no secrets.
5. Scan it, check the result by hand against the files, and save it as `expected.json`.
6. Add `icon.svg` and note its licence.
7. `stackscope extensions check <folder>`.

No file outside the folder changes. If one has to, the core is missing a connection point, and that is fixed in the core first.

## How the model is enforced

`check` and the test suite run the same rules on every shipped extension:

- the folder contains all required files and no unknown ones
- the manifest has the required fields and no unknown ones
- every pattern compiles and has the `target` group
- scanning `example/` gives exactly `expected.json`; a user extension without `example/` gets a warning
- the core contains no product name and no colour code

## Today

In version 0.2.4:

- Readers are folders with `extension.json` and `parser.py`: Java, Compose, package.json, GitHub Actions, Terraform, nginx, Kubernetes and env examples. The other readers and the technology detectors are data only.
- Each language is described by an extension (`language`): file types, comment marks, declarations, ways of naming files, setting reads, client calls and default values. No language is written in the core.
- Kafka's call patterns are in the `kafka` extension (`messaging`). The Java extension also reads topics in its own way, and the two results are joined.
- Manifests are checked before any code is imported, a parser is imported only when a file needs it, user code must be allowed, and a failing extension is named and skipped.

Not built: the `patterns` field and the `extensions` commands described above, and `detect` for anything other than dependencies, images, environment names and text.
