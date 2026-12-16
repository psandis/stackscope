"""Topics are found in each language a broker is used from. The projects are written here as text."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import support  # noqa: F401  puts src on the import path

from stackscope.scan.messaging import RULES, find_messaging


CASES = {
    "go": {
        "main.go": 'package main\nimport "github.com/IBM/sarama"\nfunc send() { _ = &sarama.ProducerMessage{Topic: "orders"} }\n',
        "read.go": 'package main\nimport "github.com/segmentio/kafka-go"\nfunc read() { _ = kafka.ReaderConfig{Brokers: nil, Topic: "payments"} }\n',
    },
    "csharp": {
        "Send.cs": 'using Confluent.Kafka;\nclass Send { void Run() { producer.ProduceAsync("orders", message); } }\n',
        "Read.cs": 'using Confluent.Kafka;\nclass Read { void Run() { consumer.Subscribe("payments"); } }\n',
    },
    "python": {
        "send.py": 'from kafka import KafkaProducer\nproducer.send("orders", b"x")\n',
        "read.py": 'from kafka import KafkaConsumer\nconsumer = KafkaConsumer("payments")\n',
    },
    "javascript": {
        "send.js": 'const { Kafka } = require("kafkajs")\nawait producer.send({ topic: "orders", messages })\n',
        "read.js": 'const { Kafka } = require("kafkajs")\nawait consumer.subscribe({ topics: ["payments"] })\n',
    },
}


# Calls that must not become topics. Each project has one real call, to "orders", so a wrong
# finding shows as an extra topic.
NOT_TOPICS = {
    "java": 'import org.apache.kafka.clients.producer.ProducerRecord;\nclass A { void a() { send(new ProducerRecord<>("orders", x)); // new ProducerRecord<>("audit", x)\n } }\n',
    "python": 'from kafka import KafkaProducer\nproducer.send("orders", b"x")  # producer.send("audit", b"x")\n',
    "javascript": 'const { Kafka } = require("kafkajs")\nawait producer.send({ topic: "orders", messages })  // producer.send({ topic: "audit" })\n',
    "go": 'package main\nimport "github.com/IBM/sarama"\nfunc f() { _ = &sarama.ProducerMessage{Topic: "orders"} } // &sarama.ProducerMessage{Topic: "audit"}\n',
    "csharp": 'using Confluent.Kafka;\nclass A { void a() { producer.ProduceAsync("orders", m); /* producer.ProduceAsync("audit", m); */ } }\n',
}
DYNAMIC = {
    "java": 'import org.apache.kafka.clients.producer.ProducerRecord;\nclass A { void a() { send(new ProducerRecord<>("orders-" + region, x)); } }\n',
    "python": 'from kafka import KafkaProducer\nproducer.send("orders-%s" % region, b"x")\n',
    "javascript": 'const { Kafka } = require("kafkajs")\nawait producer.send({ topic: "orders-" + region, messages })\n',
}


KOTLIN = "import org.apache.kafka.clients.consumer.KafkaConsumer\n"
# A name with a default: (language, file ending, code). Each reads or writes the topic "orders".
DEFAULTS = [
    ("kotlin, a list of one constant", "kt", KOTLIN + 'val topic = "orders"\nfun f() { consumer.subscribe(listOf(topic)) }\n'),
    ("kotlin, elvis", "kt", KOTLIN + 'val topic: String = System.getenv("KAFKA_TOPIC") ?: "orders"\nfun f() { consumer.subscribe(listOf(topic)) }\n'),
    ("csharp", "cs", 'using Confluent.Kafka;\nclass A {\n private static readonly string TopicName = Environment.GetEnvironmentVariable("KAFKA_TOPIC") ?? "orders";\n void F() { consumer.Subscribe(TopicName); } }\n'),
    ("python", "py", 'from kafka import KafkaProducer\ntopic = os.getenv("KAFKA_TOPIC", "orders")\nproducer.send(topic, b"x")\n'),
    ("javascript", "js", 'const { Kafka } = require("kafkajs")\nconst topic = process.env.KAFKA_TOPIC || "orders"\nawait producer.send({ topic: topic, messages })\n'),
    ("go, through a function", "go", 'package main\nimport "github.com/IBM/sarama"\nvar Topic = getTopic()\nfunc getTopic() string {\n\tif topic := os.Getenv("KAFKA_TOPIC"); topic != "" {\n\t\treturn topic\n\t}\n\treturn "orders"\n}\nfunc send() { _ = sarama.ProducerMessage{Topic: Topic} }\n'),
]


class TopicNames(unittest.TestCase):
    def found(self, files: dict[str, str], repositories: tuple = ()) -> set[str]:
        with tempfile.TemporaryDirectory() as temporary:
            for name, text in files.items():
                (Path(temporary) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(temporary) / name).write_text(text, encoding="utf-8")
            for name in repositories:
                (Path(temporary) / name / ".git").mkdir(parents=True)
            return {use.topic for use in find_messaging(Path(temporary), list(files))}

    def test_a_default_value_names_the_topic(self) -> None:
        for language, suffix, code in DEFAULTS:
            with self.subTest(language=language):
                self.assertEqual(self.found({f"a.{suffix}": code}), {"orders"})

    def test_what_the_settings_give_replaces_the_default(self) -> None:
        code = DEFAULTS[3][2]
        self.assertEqual(self.found({"a.py": code, "app.properties": "KAFKA_TOPIC=audit\n"}), {"audit"})

    def test_a_constant_of_another_repository_names_nothing(self) -> None:
        files = {"one/a.py": "from kafka import KafkaProducer\nproducer.send(TOPIC_NAME, b'x')\n", "two/b.py": 'TOPIC_NAME = "audit"\n'}
        self.assertNotIn("audit", self.found(files, ("one", "two")))


class TopicLanguages(unittest.TestCase):
    def topics(self, text: str, suffix: str) -> set[tuple[str, str]]:
        with tempfile.TemporaryDirectory() as temporary:
            (Path(temporary) / f"a.{suffix}").write_text(text, encoding="utf-8")
            return {(use.role, use.topic) for use in find_messaging(Path(temporary), [f"a.{suffix}"])}

    def test_a_call_in_a_comment_is_not_a_call(self) -> None:
        suffixes = {"java": "java", "python": "py", "javascript": "js", "go": "go", "csharp": "cs"}
        for language, text in NOT_TOPICS.items():
            with self.subTest(language=language):
                self.assertEqual(self.topics(text, suffixes[language]), {(RULES["write_role"], "orders")})

    def test_a_name_built_when_the_program_runs_is_not_a_name(self) -> None:
        suffixes = {"java": "java", "python": "py", "javascript": "js"}
        for language, text in DYNAMIC.items():
            with self.subTest(language=language):
                self.assertEqual(self.topics(text, suffixes[language]), {(RULES["write_role"], "")})

    def test_each_language_gives_one_writer_and_one_reader(self) -> None:
        for language, files in CASES.items():
            with self.subTest(language=language), tempfile.TemporaryDirectory() as temporary:
                for name, text in files.items():
                    (Path(temporary) / name).write_text(text, encoding="utf-8")
                found = {(use.role, use.topic) for use in find_messaging(Path(temporary), list(files))}
                self.assertEqual(found, {(RULES["write_role"], "orders"), (RULES["read_role"], "payments")})


if __name__ == "__main__":
    unittest.main()
