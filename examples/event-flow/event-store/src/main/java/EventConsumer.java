import org.springframework.stereotype.Component;

class EventConsumer {
    @KafkaListener(topicPattern = ".*", groupId = "store")
    void onEvent(String event) {
    }
}
