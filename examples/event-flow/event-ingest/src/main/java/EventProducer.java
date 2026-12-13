import org.springframework.stereotype.Component;

class EventProducer {
    static final String EVENTS_RAW = "events.raw";

    void accept(String id, String json) {
        kafkaTemplate.send(EVENTS_RAW, id, json);
    }
}
