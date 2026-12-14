const { Kafka } = require("kafkajs")
await producer.send({ topic: "payments", messages })
await consumer.subscribe({ topics: ["orders"] })
