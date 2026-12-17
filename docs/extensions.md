# Extensions

An extension is one technology: Kafka, RabbitMQ, JMS, Apigee, Java, nginx. One technology is one folder. Most extensions are data only; one that reads a file format has a parser.

## Facts

Extensions detect a technology from facts read from the project.

| Fact | Example |
| --- | --- |
| `dependency` | `npm:amqplib`, `maven:org.springframework.kafka:spring-kafka` |
| `image` | `rabbitmq` |
| `env` | `RABBITMQ_` (the beginning of a variable name) |
| `text` | a pattern found in a source or settings file |

## Folder

```text
extensions/rabbitmq/
  extension.json     the manifest, required
  parser.py          only when data is not enough
  icon.svg           for a technology drawn in a view
  example/           a small project the tests scan
  expected.json      what scanning example/ must produce
```

## Manifest

```json
{
  "name": "rabbitmq",
  "title": "RabbitMQ",
  "version": "1.0.0",
  "publisher": "psandis",
  "license": "MIT",
  "requires": ">=0.2.0",
  "type": "queue",
  "detect": {
    "image": ["rabbitmq"],
    "dependency": ["npm:amqplib", "maven:org.springframework.boot:spring-boot-starter-amqp"],
    "env": ["RABBITMQ_"]
  },
  "connection": {"protocol": "AMQP", "port": 5672}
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
| `detect` | one of `detect`, `facts`, `language`, `messaging` or a parser | evidence that the technology is used |
| `files`, `order` | with a parser | which files are read (`names`, `suffixes`, `name_patterns`, `name_contains`, `path_contains`, `path_excludes`), and when |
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

A topic that cannot be resolved to a constant or a literal is reported as set at runtime. It is never guessed.

## Parser

Only for formats that patterns cannot describe.

```python
def scan(blueprint, source_path: str, text: str, rules: dict) -> None:
    """Report facts or components for one file."""


def resolve(blueprint, rules: dict) -> None:
    """Optional. Runs once per project after all files are read."""
```

## Where extensions live

| Place | Contents | Code runs |
| --- | --- | --- |
| `src/stackscope/extensions/` | shipped with stackscope | yes |
| `~/.stackscope/extensions/`, or `extensions/` under `STACKSCOPE_HOME` | added by the user | only with `STACKSCOPE_ALLOW_CODE=1` |
| the scanned project | never loaded | never |

A user extension replaces a shipped one with the same name.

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

## Adding a technology

1. Make a folder named after the technology, with `extension.json`.
2. Fill in `detect` with images, dependencies and variable name beginnings.
3. Put the folder in `~/.stackscope/extensions/`.
4. Scan a project that uses the technology and check the result against its files.

A shipped extension also has `example/`, `expected.json` and, when it is drawn, `icon.svg`. Use no customer material and no secrets in an example.
