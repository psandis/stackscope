import org.springframework.kafka.core.KafkaTemplate;

class Orders {
    static final String TOPIC = "orders.created";

    void save(String id) {
        kafkaTemplate.send(TOPIC, id);
    }
}
