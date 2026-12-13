import org.springframework.kafka.core.KafkaTemplate;

class Producer {
    void accept(String id, String json) {
        kafkaTemplate.send(Topics.RAW, id, json);
        // kafkaTemplate.send("commented.out", json);
    }
}
